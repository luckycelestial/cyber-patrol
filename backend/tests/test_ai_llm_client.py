"""Level 1 unit tests for backend.ai.llm_client (zero live network or Ollama)."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import httpx
import pytest

from backend.ai import llm_client as llm_mod
from backend.ai.llm_client import LLMClient, LLMResponse, get_llm_client


SIMPLE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
    "additionalProperties": False,
}


def _mock_http_response(
    status_code: int = 200,
    json_body: Any = None,
    text: str = "",
    headers: Dict[str, str] | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = text if text else (json.dumps(json_body) if json_body is not None else "")
    if json_body is not None:
        resp.json.return_value = json_body
    else:
        resp.json.side_effect = ValueError("No JSON")
    return resp


def _make_fake_client_cls(*, post=None, get=None):
    class _FakeClient:
        def __init__(self, *args, **kwargs):
            self.init_kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, json=None, headers=None):
            if callable(post) and not isinstance(post, MagicMock):
                return post(url, json=json, headers=headers)
            return post

        def get(self, url, headers=None):
            if callable(get) and not isinstance(get, MagicMock):
                return get(url, headers=headers)
            return get

    return _FakeClient


def _make_ollama_chat_body(content: str) -> Dict[str, Any]:
    return {"message": {"role": "assistant", "content": content}, "done": True}


def _make_groq_chat_body(content: str) -> Dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def test_llm_response_defaults():
    r = LLMResponse(
        ok=True,
        data={"answer": "ok"},
        raw_text='{"answer":"ok"}',
        backend="ollama",
        model="llama3.2:3b",
        latency_ms=12.3,
        cache_hit=False,
        degraded=False,
    )
    assert r.attempts == 1
    assert r.cloud_dev_only is False
    assert r.degradation_reason is None
    assert r.error is None


def test_ollama_structured_json_call_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_BACKEND", "ollama")
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:11434")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("LLM_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("OFFLINE_REPLAY_MODE", raising=False)

    captured_calls: List[Dict[str, Any]] = []

    def fake_post(url, json=None, headers=None):
        captured_calls.append({"url": url, "json": json, "headers": headers})
        return _mock_http_response(200, _make_ollama_chat_body('{"answer":"hello"}'))

    client = get_llm_client()
    assert client.backend == "ollama"
    assert client.model == "llama3.2:3b"

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=fake_post)):
        r1 = client.generate_json(
            "Say hello",
            SIMPLE_SCHEMA,
            system_prompt="Be concise",
            schema_name="hello_schema",
            temperature=0.0,
        )
        assert r1.ok is True
        assert r1.data == {"answer": "hello"}
        assert r1.backend == "ollama"
        assert r1.model == "llama3.2:3b"
        assert r1.cache_hit is False
        assert r1.degraded is False
        assert r1.cloud_dev_only is False
        assert r1.latency_ms >= 0.0
        assert len(captured_calls) == 1

        req = captured_calls[0]
        assert req["url"].endswith("/api/chat")
        assert req["url"].startswith("http://127.0.0.1:11434")
        assert req["json"]["format"] == SIMPLE_SCHEMA
        assert req["json"]["stream"] is False
        assert req["json"]["options"]["temperature"] == 0.0

        # Identical second call must hit prompt-hash cache
        r2 = client.generate_json(
            "Say hello",
            SIMPLE_SCHEMA,
            system_prompt="Be concise",
            schema_name="hello_schema",
            temperature=0.0,
        )
        assert r2.ok is True
        assert r2.data == {"answer": "hello"}
        assert r2.cache_hit is True
        assert len(captured_calls) == 1

        # Changing prompt or temperature must produce a cache miss
        r3 = client.generate_json(
            "Say goodbye",
            SIMPLE_SCHEMA,
            system_prompt="Be concise",
            schema_name="hello_schema",
            temperature=0.0,
        )
        assert r3.cache_hit is False
        assert len(captured_calls) == 2

        r4 = client.generate_json(
            "Say hello",
            SIMPLE_SCHEMA,
            system_prompt="Be concise",
            schema_name="hello_schema",
            temperature=0.5,
        )
        assert r4.cache_hit is False
        assert len(captured_calls) == 3


def test_ollama_malformed_json_degrades_without_raising(tmp_path):
    client = LLMClient(backend="ollama", model="llama3.2:3b", cache_dir=str(tmp_path / "cache"))
    resp = _mock_http_response(200, _make_ollama_chat_body("not valid json {{{"))
    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=resp)):
        res = client.generate_json("prompt", SIMPLE_SCHEMA)
        assert res.ok is False
        assert res.data is None
        assert res.degraded is True
        assert res.degradation_reason
        assert res.backend == "ollama"


def test_ollama_timeout_and_connection_error_degrade(tmp_path):
    client = LLMClient(
        backend="ollama", model="llama3.2:3b", cache_dir=str(tmp_path / "cache"), max_retries=1
    )

    def raise_timeout(url, json=None, headers=None):
        raise httpx.TimeoutException("timed out")

    def raise_conn(url, json=None, headers=None):
        raise httpx.ConnectError("refused")

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=raise_timeout)):
        r_timeout = client.generate_json("timeout prompt", SIMPLE_SCHEMA)
        assert r_timeout.ok is False
        assert r_timeout.data is None
        assert r_timeout.degraded is True
        assert r_timeout.degradation_reason == "timeout"

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=raise_conn)):
        r_conn = client.generate_json("conn prompt", SIMPLE_SCHEMA)
        assert r_conn.ok is False
        assert r_conn.data is None
        assert r_conn.degraded is True
        assert r_conn.degradation_reason == "connection_error"


def test_ollama_is_available(tmp_path):
    client = LLMClient(backend="ollama", model="llama3.2:3b", cache_dir=str(tmp_path / "cache"))
    ok_tags = _mock_http_response(200, {"models": [{"name": "llama3.2:3b"}]})
    missing_model_tags = _mock_http_response(200, {"models": [{"name": "other:1b"}]})

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(get=ok_tags)):
        assert client.is_available() is True

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(get=missing_model_tags)):
        assert client.is_available() is False

    def raise_down(url, headers=None):
        raise httpx.ConnectError("down")

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(get=raise_down)):
        assert client.is_available() is False


def test_groq_refused_without_dev_allow_flag(tmp_path, monkeypatch):
    monkeypatch.delenv("DEV_ALLOW_CLOUD_LLM", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fake_test_secret_123456")
    with pytest.raises(RuntimeError):
        LLMClient(backend="groq", cache_dir=str(tmp_path / "cache"))


def test_groq_warning_secret_safety_and_retry_429(tmp_path, monkeypatch, caplog):
    fake_secret = "gsk_super_secret_should_never_leak_999"
    monkeypatch.setenv("DEV_ALLOW_CLOUD_LLM", "1")
    monkeypatch.setenv("GROQ_API_KEY", fake_secret)
    monkeypatch.delenv("OFFLINE_REPLAY_MODE", raising=False)

    caplog.set_level(logging.WARNING)
    client = LLMClient(
        backend="groq",
        cache_dir=str(tmp_path / "cache"),
        max_retries=3,
    )
    assert any("CLOUD LLM - DEV ONLY" in rec.message for rec in caplog.records)
    assert fake_secret not in caplog.text

    seq = iter(
        [
            _mock_http_response(429, {"error": "rate_limit"}, headers={"Retry-After": "0.01"}),
            _mock_http_response(503, {"error": "unavailable"}),
            _mock_http_response(200, _make_groq_chat_body('{"answer":"groq_ok"}')),
        ]
    )

    with (
        patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=lambda *a, **kw: next(seq))),
        patch.object(llm_mod.time, "sleep") as mock_sleep,
    ):
        res = client.generate_json("groq test", SIMPLE_SCHEMA, schema_name="test_schema")
        assert res.ok is True
        assert res.data == {"answer": "groq_ok"}
        assert res.backend == "groq"
        assert res.cloud_dev_only is True
        assert res.attempts == 3
        assert mock_sleep.call_count >= 2
        assert fake_secret not in caplog.text
        assert fake_secret not in (res.error or "")

    # Secret must never be written into cache files
    for p in (tmp_path / "cache").rglob("*"):
        if p.is_file():
            assert fake_secret not in p.read_text(encoding="utf-8", errors="ignore")


def test_offline_replay_mode_groq_cache_hit_and_miss(tmp_path, monkeypatch):
    monkeypatch.setenv("DEV_ALLOW_CLOUD_LLM", "1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fake_replay_key")
    cache_dir = tmp_path / "cache"

    # Prime cache online (mocked)
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "false")
    online_client = LLMClient(backend="groq", cache_dir=str(cache_dir))
    ok_resp = _mock_http_response(200, _make_groq_chat_body('{"answer":"cached_value"}'))
    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=ok_resp)):
        r_prime = online_client.generate_json("replay prompt", SIMPLE_SCHEMA)
        assert r_prime.ok is True

    # Offline replay: cached prompt MUST succeed without calling HTTP
    monkeypatch.setenv("OFFLINE_REPLAY_MODE", "true")
    offline_client = LLMClient(backend="groq", cache_dir=str(cache_dir), offline_replay=True)
    call_count = {"n": 0}

    def fail_if_called(*a, **kw):
        call_count["n"] += 1
        raise AssertionError("HTTP must not be called in offline_replay_mode for Groq")

    with patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=fail_if_called)):
        r_hit = offline_client.generate_json("replay prompt", SIMPLE_SCHEMA)
        assert r_hit.ok is True
        assert r_hit.cache_hit is True
        assert r_hit.data == {"answer": "cached_value"}
        assert call_count["n"] == 0

        # Uncached prompt MUST NOT hit network; must degrade cleanly
        r_miss = offline_client.generate_json("brand new uncached prompt", SIMPLE_SCHEMA)
        assert r_miss.ok is False
        assert r_miss.degraded is True
        assert r_miss.degradation_reason == "offline_replay_mode"
        assert call_count["n"] == 0


def test_groq_429_exhausted_returns_degraded_without_raising(tmp_path, monkeypatch):
    monkeypatch.setenv("DEV_ALLOW_CLOUD_LLM", "1")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fake_exhaust_key")
    client = LLMClient(backend="groq", cache_dir=str(tmp_path / "cache"), max_retries=2)
    resp_429 = _mock_http_response(429, {"error": "rate_limit"}, headers={"Retry-After": "0"})
    with (
        patch.object(llm_mod.httpx, "Client", _make_fake_client_cls(post=resp_429)),
        patch.object(llm_mod.time, "sleep"),
    ):
        res = client.generate_json("always 429", SIMPLE_SCHEMA)
        assert res.ok is False
        assert res.degraded is True
        assert res.cloud_dev_only is True
        assert res.degradation_reason == "rate_limited"
        assert res.attempts >= 2
