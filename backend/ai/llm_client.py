"""Shared local-first LLM client for all Member 1 AI modules.

All AI modules (M1 extractor, M2 classifier, M3 QR borderline escalation, etc.)
MUST route LLM calls through :class:`LLMClient` or :func:`get_llm_client`.
No other module may contact Ollama or Groq directly.

Backends:
- ``ollama`` (default, production/local-first): Loopback-only HTTP calls to
  ``{OLLAMA_URL}/api/chat`` (default ``http://localhost:11434``) using model
  ``{OLLAMA_MODEL}`` (default ``llama3.2:3b``) and Ollama's ``format`` JSON
  schema constraint.
- ``groq`` (dev-only): OpenAI-compatible structured-output calls to
  ``https://api.groq.com/openai/v1/chat/completions``. Refuses to initialize or
  call unless ``DEV_ALLOW_CLOUD_LLM=1`` is set, logs a visible warning, reads
  ``GROQ_API_KEY`` strictly from environment (never committed or logged), and
  marks every response ``cloud_dev_only=True``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "llama3.2:3b"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
GROQ_CHAT_COMPLETIONS_URL = f"{DEFAULT_GROQ_BASE_URL}/chat/completions"
# Verified against console.groq.com/docs/structured-outputs:
# openai/gpt-oss-20b and openai/gpt-oss-120b support strict=true constrained decoding.
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"

CLOUD_DEV_WARNING = (
    "CLOUD LLM - DEV ONLY (groq): synthetic fixtures only; never send real data."
)

_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
_TRUTHY_VALUES = frozenset({"1", "true", "yes", "on"})
_MAX_RETRY_DELAY_SECONDS = 60.0
_BASE_BACKOFF_SECONDS = 1.0
_GROQ_KEY_PATTERN = re.compile(r"gsk_[A-Za-z0-9_-]+")
_SCHEMA_NAME_INVALID = re.compile(r"[^A-Za-z0-9_-]+")
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = _REPO_ROOT / "data" / "evidence" / "llm_cache"


def _load_local_env() -> None:
    """Load gitignored repo-root ``.env`` without overriding process env vars.

    Skipped under pytest (``PYTEST_CURRENT_TEST``) or when
    ``DISABLE_DOTENV=1`` so unit tests remain isolated from developer secrets.
    """
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("DISABLE_DOTENV") == "1":
        return
    env_path = _REPO_ROOT / ".env"
    if not env_path.is_file():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path, override=False)
    except ImportError:
        logger.debug("python-dotenv not installed; skipping automatic .env load.")


_load_local_env()


@dataclass
class LLMResponse:
    """Normalized result returned by :meth:`LLMClient.generate_json`."""

    ok: bool
    data: Optional[Dict[str, Any]]
    raw_text: str
    backend: str  # "ollama" | "groq" | "none"
    model: str
    latency_ms: float
    cache_hit: bool
    degraded: bool
    degradation_reason: Optional[str] = None
    attempts: int = 1
    cloud_dev_only: bool = False
    error: Optional[str] = None
    rate_limit_hits: int = 0


def _parse_bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in _TRUTHY_VALUES


def _is_groq_allowed() -> bool:
    return os.getenv("DEV_ALLOW_CLOUD_LLM", "").strip() == "1"


def _validate_loopback_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(
            f"Invalid OLLAMA_URL {cleaned!r}: must be an http(s) loopback URL."
        )
    host = parsed.hostname.lower()
    is_loopback = host in _LOOPBACK_HOSTS
    if not is_loopback:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
    if not is_loopback:
        raise ValueError(
            f"OLLAMA_URL must point to a loopback address (got host {host!r}). "
            "External Ollama endpoints are disallowed for local-first operation."
        )
    return cleaned


def mask_api_key(api_key: Optional[str]) -> str:
    """Return a redacted representation showing at most the last 4 characters."""
    if not api_key:
        return "***"
    cleaned = api_key.strip()
    if len(cleaned) <= 8:
        return "***"
    return f"***{cleaned[-4:]}"


def _resolve_groq_completions_url(raw_url: str) -> str:
    cleaned = (raw_url or DEFAULT_GROQ_BASE_URL).strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(
            f"Invalid GROQ_BASE_URL {cleaned!r}: must be a valid http(s) URL."
        )
    if cleaned.endswith("/chat/completions"):
        return cleaned
    return f"{cleaned}/chat/completions"


def _redact_secrets(text: str, api_key: Optional[str] = None) -> str:
    sanitized = str(text)
    if api_key:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
    sanitized = _GROQ_KEY_PATTERN.sub("[REDACTED]", sanitized)
    return sanitized


def _sanitize_schema_name(schema_name: str) -> str:
    cleaned = _SCHEMA_NAME_INVALID.sub("_", (schema_name or "structured_output").strip())
    cleaned = cleaned.strip("_-") or "structured_output"
    return cleaned[:64]


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _compute_cache_key(
    *,
    backend: str,
    model: str,
    system_prompt: str,
    prompt: str,
    json_schema: Dict[str, Any],
    temperature: float,
) -> str:
    payload = {
        "backend": backend,
        "model": model,
        "system_prompt": system_prompt,
        "prompt": prompt,
        "json_schema": json_schema,
        "temperature": float(temperature),
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _parse_retry_after(header_value: Optional[str]) -> Optional[float]:
    if not header_value:
        return None
    raw = header_value.strip()
    try:
        seconds = float(raw)
        if seconds >= 0:
            return min(seconds, _MAX_RETRY_DELAY_SECONDS)
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(raw)
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        delta = (target - datetime.now(timezone.utc)).total_seconds()
        return min(max(delta, 0.0), _MAX_RETRY_DELAY_SECONDS)
    except (TypeError, ValueError, OverflowError):
        return None


def _compute_backoff(attempt_index: int, retry_after_header: Optional[str]) -> float:
    parsed = _parse_retry_after(retry_after_header)
    if parsed is not None:
        return parsed
    delay = _BASE_BACKOFF_SECONDS * (2 ** max(0, attempt_index - 1))
    return min(delay, _MAX_RETRY_DELAY_SECONDS)


def _node_is_object_type(node: Dict[str, Any]) -> bool:
    schema_type = node.get("type")
    if schema_type == "object":
        return True
    if isinstance(schema_type, list) and "object" in schema_type:
        return True
    return "properties" in node


def _prepare_groq_schema(json_schema: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
    """Return a copy of ``json_schema`` and whether Groq ``strict: true`` applies.

    Groq strict constrained decoding requires ``additionalProperties: false`` and
    every key in ``properties`` to be listed in ``required``. We fill missing
    ``additionalProperties: false`` safely on a copy, and fall back to
    ``strict: false`` (best-effort JSON schema mode) only when optional
    properties are present so schema semantics are never altered silently.
    """
    cloned = copy.deepcopy(json_schema)

    def _visit(node: Any) -> bool:
        if not isinstance(node, dict):
            return True
        strict_ok = True
        if _node_is_object_type(node):
            props = node.get("properties")
            if isinstance(props, dict):
                if "additionalProperties" not in node:
                    node["additionalProperties"] = False
                if node.get("additionalProperties") is not False:
                    strict_ok = False
                required = node.get("required")
                required_set = set(required) if isinstance(required, list) else set()
                if not set(props.keys()).issubset(required_set):
                    strict_ok = False
                for child in props.values():
                    if not _visit(child):
                        strict_ok = False
            elif node.get("additionalProperties") is not False:
                strict_ok = False
        if "items" in node and not _visit(node["items"]):
            strict_ok = False
        for key in ("anyOf", "oneOf", "allOf"):
            variants = node.get(key)
            if isinstance(variants, list):
                for variant in variants:
                    if not _visit(variant):
                        strict_ok = False
        defs = node.get("$defs") or node.get("definitions")
        if isinstance(defs, dict):
            for child in defs.values():
                if not _visit(child):
                    strict_ok = False
        return strict_ok

    return cloned, _visit(cloned)


def _model_matches(requested: str, installed: str) -> bool:
    req = requested.strip()
    inst = installed.strip()
    if req == inst:
        return True
    if ":" not in req and inst == f"{req}:latest":
        return True
    if req.endswith(":latest") and inst == req[: -len(":latest")]:
        return True
    return False


class LLMClient:
    """Unified structured-JSON LLM client with caching, retries, and safe degradation."""

    def __init__(
        self,
        backend: Optional[str] = None,
        model: Optional[str] = None,
        cache_dir: Optional[str | Path] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        offline_replay: Optional[bool] = None,
        *,
        ollama_url: Optional[str] = None,
        groq_base_url: Optional[str] = None,
    ) -> None:
        resolved_backend = (
            backend if backend is not None else os.getenv("LLM_BACKEND", "ollama")
        ).strip().lower()
        if resolved_backend not in {"ollama", "groq"}:
            raise ValueError(
                f"Unsupported LLM_BACKEND {resolved_backend!r}. Expected 'ollama' or 'groq'."
            )

        self.backend: str = resolved_backend
        self.cloud_dev_only: bool = self.backend == "groq"
        self.timeout: float = float(timeout)
        self.max_retries: int = max(0, int(max_retries))
        self.total_429_hits: int = 0
        self.total_attempts: int = 0
        self.offline_replay: bool = (
            bool(offline_replay)
            if offline_replay is not None
            else _parse_bool_env("OFFLINE_REPLAY_MODE", False)
        )

        env_cache_dir = os.getenv("LLM_CACHE_DIR", "").strip()
        resolved_cache = cache_dir if cache_dir is not None else (env_cache_dir or DEFAULT_CACHE_DIR)
        self.cache_dir: Path = Path(resolved_cache)

        if self.backend == "groq":
            if not _is_groq_allowed():
                raise RuntimeError(
                    "Groq backend is dev-only and disabled. Set DEV_ALLOW_CLOUD_LLM=1 "
                    "to enable (synthetic fixtures only; never send real data)."
                )
            logger.warning(CLOUD_DEV_WARNING)
            self.model = (
                model if model is not None else os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL)
            ).strip() or DEFAULT_GROQ_MODEL
            raw_groq_url = (
                groq_base_url
                if groq_base_url is not None
                else os.getenv("GROQ_BASE_URL", DEFAULT_GROQ_BASE_URL)
            )
            self.base_url = _resolve_groq_completions_url(raw_groq_url)
        else:
            raw_url = (
                ollama_url
                if ollama_url is not None
                else os.getenv("OLLAMA_URL", DEFAULT_OLLAMA_URL)
            )
            self.base_url = _validate_loopback_url(raw_url)
            self.model = (
                model if model is not None else os.getenv("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
            ).strip() or DEFAULT_OLLAMA_MODEL

    def __repr__(self) -> str:
        return (
            f"LLMClient(backend={self.backend!r}, model={self.model!r}, "
            f"offline_replay={self.offline_replay!r}, cloud_dev_only={self.cloud_dev_only!r})"
        )

    def _cache_path(self, cache_key: str) -> Path:
        return self.cache_dir / f"{cache_key}.json"

    def _read_cache(self, cache_key: str) -> Optional[Tuple[Dict[str, Any], str]]:
        path = self._cache_path(cache_key)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Ignoring unreadable LLM cache entry %s: %s", cache_key[:12], exc)
            return None
        if not isinstance(payload, dict):
            return None
        data = payload.get("data")
        raw_text = payload.get("raw_text")
        if not isinstance(data, dict) or not isinstance(raw_text, str):
            return None
        return data, raw_text

    def _write_cache(
        self,
        cache_key: str,
        *,
        data: Dict[str, Any],
        raw_text: str,
        schema_name: str,
    ) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            entry = {
                "cache_key": cache_key,
                "backend": self.backend,
                "model": self.model,
                "schema_name": schema_name,
                "raw_text": raw_text,
                "data": data,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            serialized = json.dumps(entry, ensure_ascii=False, indent=2)
            fd, tmp_path = tempfile.mkstemp(
                prefix=f".{cache_key[:12]}_", suffix=".tmp", dir=str(self.cache_dir)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(serialized)
                os.replace(tmp_path, self._cache_path(cache_key))
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        except OSError as exc:
            logger.warning("Failed to write LLM cache entry %s: %s", cache_key[:12], exc)

    def is_available(self) -> bool:
        """Return whether the configured backend appears reachable without sending prompts."""
        if self.backend == "groq":
            if self.offline_replay or not _is_groq_allowed():
                return False
            return bool(os.getenv("GROQ_API_KEY", "").strip())
        try:
            with httpx.Client(timeout=min(self.timeout, 2.0), trust_env=False) as client:
                resp = client.get(f"{self.base_url}/api/tags")
            if resp.status_code != 200:
                return False
            body = resp.json()
            models = body.get("models")
            if not isinstance(models, list):
                return False
            return any(
                isinstance(entry, dict)
                and isinstance(entry.get("name"), str)
                and _model_matches(self.model, entry["name"])
                for entry in models
            )
        except Exception:
            return False

    def generate_json(
        self,
        prompt: str,
        json_schema: Dict[str, Any],
        *,
        system_prompt: Optional[str] = None,
        schema_name: str = "structured_output",
        temperature: float = 0.0,
        timeout: Optional[float] = None,
    ) -> LLMResponse:
        """Generate a schema-constrained JSON object.

        Never raises on malformed JSON, timeouts, connection errors, or non-200
        HTTP responses; returns a degraded :class:`LLMResponse` instead.
        Raises :class:`RuntimeError` only if a Groq call is attempted without
        ``DEV_ALLOW_CLOUD_LLM=1``.
        """
        start = time.perf_counter()
        if self.backend == "groq" and not _is_groq_allowed():
            raise RuntimeError(
                "Groq backend is dev-only and disabled. Set DEV_ALLOW_CLOUD_LLM=1 "
                "to enable (synthetic fixtures only; never send real data)."
            )

        sys_text = system_prompt or ""
        effective_timeout = float(timeout) if timeout is not None else self.timeout
        try:
            cache_key = _compute_cache_key(
                backend=self.backend,
                model=self.model,
                system_prompt=sys_text,
                prompt=prompt,
                json_schema=json_schema,
                temperature=temperature,
            )
        except (TypeError, ValueError) as exc:
            return LLMResponse(
                ok=False,
                data=None,
                raw_text="",
                backend=self.backend,
                model=self.model,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                cache_hit=False,
                degraded=True,
                degradation_reason="invalid_json_schema",
                attempts=0,
                cloud_dev_only=self.cloud_dev_only,
                error=f"Schema is not JSON-serializable: {exc}",
            )

        cached = self._read_cache(cache_key)
        if cached is not None:
            data, raw_text = cached
            return LLMResponse(
                ok=True,
                data=data,
                raw_text=raw_text,
                backend=self.backend,
                model=self.model,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                cache_hit=True,
                degraded=False,
                degradation_reason=None,
                attempts=0,
                cloud_dev_only=self.cloud_dev_only,
                error=None,
            )

        if self.backend == "groq" and self.offline_replay:
            return LLMResponse(
                ok=False,
                data=None,
                raw_text="",
                backend="groq",
                model=self.model,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                cache_hit=False,
                degraded=True,
                degradation_reason="offline_replay_mode",
                attempts=0,
                cloud_dev_only=True,
                error="Uncached cloud LLM call blocked by OFFLINE_REPLAY_MODE.",
            )

        messages: List[Dict[str, str]] = []
        if sys_text:
            messages.append({"role": "system", "content": sys_text})
        messages.append({"role": "user", "content": prompt})

        if self.backend == "ollama":
            response = self._call_ollama(
                messages=messages,
                json_schema=json_schema,
                temperature=temperature,
                timeout=effective_timeout,
                start=start,
            )
        else:
            response = self._call_groq(
                messages=messages,
                json_schema=json_schema,
                schema_name=schema_name,
                temperature=temperature,
                timeout=effective_timeout,
                start=start,
            )

        if response.ok and response.data is not None:
            self._write_cache(
                cache_key,
                data=response.data,
                raw_text=response.raw_text,
                schema_name=schema_name,
            )
        return response

    def _call_ollama(
        self,
        *,
        messages: List[Dict[str, str]],
        json_schema: Dict[str, Any],
        temperature: float,
        timeout: float,
        start: float,
    ) -> LLMResponse:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "format": json_schema,
            "stream": False,
            "options": {"temperature": float(temperature)},
        }
        return self._execute_with_retry(
            url=url,
            payload=payload,
            headers={"Content-Type": "application/json"},
            timeout=timeout,
            start=start,
            trust_env=False,
            api_key=None,
            extract_content=self._extract_ollama_content,
        )

    def _call_groq(
        self,
        *,
        messages: List[Dict[str, str]],
        json_schema: Dict[str, Any],
        schema_name: str,
        temperature: float,
        timeout: float,
        start: float,
    ) -> LLMResponse:
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if not api_key:
            return LLMResponse(
                ok=False,
                data=None,
                raw_text="",
                backend="groq",
                model=self.model,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                cache_hit=False,
                degraded=True,
                degradation_reason="missing_groq_api_key",
                attempts=0,
                cloud_dev_only=True,
                error="GROQ_API_KEY environment variable is not set.",
            )

        prepared_schema, strict_mode = _prepare_groq_schema(json_schema)
        if not strict_mode:
            logger.debug(
                "Groq schema %s has optional properties; using strict=false best-effort mode.",
                _sanitize_schema_name(schema_name),
            )
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": float(temperature),
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": _sanitize_schema_name(schema_name),
                    "strict": strict_mode,
                    "schema": prepared_schema,
                },
            },
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        return self._execute_with_retry(
            url=self.base_url,
            payload=payload,
            headers=headers,
            timeout=timeout,
            start=start,
            trust_env=True,
            api_key=api_key,
            extract_content=self._extract_groq_content,
        )

    @staticmethod
    def _extract_ollama_content(body: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        message = body.get("message")
        if not isinstance(message, dict):
            return None, "missing_message_object"
        content = message.get("content")
        if not isinstance(content, str):
            return None, "missing_message_content"
        return content, None

    @staticmethod
    def _extract_groq_content(body: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices:
            return None, "missing_choices"
        first = choices[0]
        if not isinstance(first, dict):
            return None, "invalid_choice"
        message = first.get("message")
        if not isinstance(message, dict):
            return None, "missing_message_object"
        if message.get("refusal"):
            return None, "model_refusal"
        content = message.get("content")
        if not isinstance(content, str):
            return None, "missing_message_content"
        return content, None

    def _execute_with_retry(
        self,
        *,
        url: str,
        payload: Dict[str, Any],
        headers: Dict[str, str],
        timeout: float,
        start: float,
        trust_env: bool,
        api_key: Optional[str],
        extract_content: Any,
    ) -> LLMResponse:
        max_attempts = 1 + self.max_retries
        attempts = 0
        rate_limit_hits = 0

        try:
            with httpx.Client(timeout=timeout, trust_env=trust_env) as client:
                for attempt in range(1, max_attempts + 1):
                    attempts = attempt
                    self.total_attempts += 1
                    try:
                        resp = client.post(url, json=payload, headers=headers)
                    except httpx.TimeoutException as exc:
                        logger.warning(
                            "LLM request timed out (backend=%s model=%s attempt=%d)",
                            self.backend,
                            self.model,
                            attempt,
                        )
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text="",
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="timeout",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=_redact_secrets(str(exc), api_key),
                            rate_limit_hits=rate_limit_hits,
                        )
                    except httpx.ConnectError as exc:
                        logger.warning(
                            "LLM backend unreachable (backend=%s model=%s attempt=%d)",
                            self.backend,
                            self.model,
                            attempt,
                        )
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text="",
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="connection_error",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=_redact_secrets(str(exc), api_key),
                            rate_limit_hits=rate_limit_hits,
                        )
                    except httpx.RequestError as exc:
                        logger.warning(
                            "LLM request error (backend=%s model=%s attempt=%d)",
                            self.backend,
                            self.model,
                            attempt,
                        )
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text="",
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="request_error",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=_redact_secrets(str(exc), api_key),
                            rate_limit_hits=rate_limit_hits,
                        )

                    if resp.status_code == 429:
                        rate_limit_hits += 1
                        self.total_429_hits += 1

                    if resp.status_code in _RETRYABLE_STATUS_CODES and attempt < max_attempts:
                        delay = _compute_backoff(attempt, resp.headers.get("Retry-After"))
                        logger.warning(
                            "LLM HTTP %d (backend=%s model=%s attempt=%d/%d); retrying in %.2fs",
                            resp.status_code,
                            self.backend,
                            self.model,
                            attempt,
                            max_attempts,
                            delay,
                        )
                        time.sleep(delay)
                        continue

                    if resp.status_code != 200:
                        reason = (
                            "rate_limited"
                            if resp.status_code == 429
                            else f"http_{resp.status_code}"
                        )
                        err_snippet = _redact_secrets(resp.text[:300], api_key)
                        logger.warning(
                            "LLM non-200 response (backend=%s model=%s status=%d attempts=%d)",
                            self.backend,
                            self.model,
                            resp.status_code,
                            attempts,
                        )
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text="",
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason=reason,
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=f"HTTP {resp.status_code}: {err_snippet}",
                            rate_limit_hits=rate_limit_hits,
                        )

                    try:
                        body = resp.json()
                    except ValueError as exc:
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text=_redact_secrets(resp.text[:500], api_key),
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="invalid_envelope_json",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=_redact_secrets(str(exc), api_key),
                        )

                    if not isinstance(body, dict):
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text="",
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="invalid_envelope_json",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error="Response envelope was not a JSON object.",
                        )

                    raw_text, content_err = extract_content(body)
                    if content_err is not None or raw_text is None:
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text=raw_text or "",
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason=content_err or "missing_content",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=f"Malformed response payload ({content_err}).",
                        )

                    try:
                        parsed = json.loads(raw_text)
                    except json.JSONDecodeError as exc:
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text=_redact_secrets(raw_text, api_key),
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="malformed_json",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error=_redact_secrets(str(exc), api_key),
                        )

                    if not isinstance(parsed, dict):
                        return LLMResponse(
                            ok=False,
                            data=None,
                            raw_text=_redact_secrets(raw_text, api_key),
                            backend=self.backend,
                            model=self.model,
                            latency_ms=(time.perf_counter() - start) * 1000.0,
                            cache_hit=False,
                            degraded=True,
                            degradation_reason="non_object_json",
                            attempts=attempts,
                            cloud_dev_only=self.cloud_dev_only,
                            error="Model returned JSON that is not an object.",
                        )

                    return LLMResponse(
                        ok=True,
                        data=parsed,
                        raw_text=raw_text,
                        backend=self.backend,
                        model=self.model,
                        latency_ms=(time.perf_counter() - start) * 1000.0,
                        cache_hit=False,
                        degraded=False,
                        degradation_reason=None,
                        attempts=attempts,
                        cloud_dev_only=self.cloud_dev_only,
                        error=None,
                        rate_limit_hits=rate_limit_hits,
                    )
        except Exception as exc:
            logger.warning(
                "Unexpected LLM client error (backend=%s model=%s): %s",
                self.backend,
                self.model,
                type(exc).__name__,
            )
            return LLMResponse(
                ok=False,
                data=None,
                raw_text="",
                backend=self.backend,
                model=self.model,
                latency_ms=(time.perf_counter() - start) * 1000.0,
                cache_hit=False,
                degraded=True,
                degradation_reason="unexpected_error",
                attempts=max(attempts, 1),
                cloud_dev_only=self.cloud_dev_only,
                error=_redact_secrets(str(exc), api_key),
            )

        return LLMResponse(
            ok=False,
            data=None,
            raw_text="",
            backend=self.backend,
            model=self.model,
            latency_ms=(time.perf_counter() - start) * 1000.0,
            cache_hit=False,
            degraded=True,
            degradation_reason="retries_exhausted",
            attempts=attempts,
            cloud_dev_only=self.cloud_dev_only,
            error="Retry loop exited without a valid response.",
        )


def get_llm_client(**kwargs: Any) -> LLMClient:
    """Create and return an :class:`LLMClient` configured from kwargs/env."""
    return LLMClient(**kwargs)
