"""Tesseract eng+tam OCR helper with auto tessdata detection, CER, and benchmark hook.

Zero network calls. Degrades cleanly from ``eng+tam`` to ``eng`` when Tamil
traineddata (``tam.traineddata``) is unavailable on the host.
"""
from __future__ import annotations

import io
import logging
import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FALLBACK_TESSDATA_DIR = _REPO_ROOT / "data" / "evidence" / "tessdata"
_TESSDATA_ENV_LOCK = threading.Lock()

_COMMON_WINDOWS_TESSERACT_PATHS = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)

_COMMON_TESSDATA_DIRS = (
    Path(r"C:\Program Files\Tesseract-OCR\tessdata"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tessdata"),
    Path("/usr/share/tesseract-ocr/5/tessdata"),
    Path("/usr/share/tesseract-ocr/4.00/tessdata"),
    Path("/usr/share/tessdata"),
)


@dataclass
class OCRResult:
    """Structured outcome from an OCR or PDF text-extraction attempt."""

    ok: bool
    text: str = ""
    engine: str = "none"
    languages_used: str = ""
    tessdata_dir: Optional[str] = None
    degraded: bool = False
    degradation_reason: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
    confidence: Optional[float] = None
    latency_ms: float = 0.0
    error: Optional[str] = None


def _find_tesseract_cmd() -> Optional[str]:
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in _COMMON_WINDOWS_TESSERACT_PATHS:
        if candidate.exists():
            return str(candidate)
    return None


def _list_traineddata_langs(tessdata_dir: Path) -> set[str]:
    if not tessdata_dir.is_dir():
        return set()
    return {p.stem for p in tessdata_dir.glob("*.traineddata") if p.is_file()}


def _candidate_tessdata_dirs(
    explicit_dir: Optional[Union[str, Path]] = None,
    tesseract_cmd: Optional[str] = None,
) -> List[Path]:
    dirs: List[Path] = []
    if explicit_dir:
        dirs.append(Path(explicit_dir))
    env_prefix = os.environ.get("TESSDATA_PREFIX")
    if env_prefix:
        p = Path(env_prefix)
        dirs.append(p)
        if p.name.lower() != "tessdata" and (p / "tessdata").is_dir():
            dirs.append(p / "tessdata")
    if tesseract_cmd:
        cmd_tessdata = Path(tesseract_cmd).resolve().parent / "tessdata"
        dirs.append(cmd_tessdata)
    dirs.extend(_COMMON_TESSDATA_DIRS)
    dirs.append(_FALLBACK_TESSDATA_DIR)

    # Deduplicate while preserving priority order.
    seen: set[str] = set()
    unique: List[Path] = []
    for d in dirs:
        key = str(d.resolve()) if d.exists() else str(d)
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def resolve_tessdata_and_langs(
    requested_langs: str = "eng+tam",
    *,
    tessdata_dir: Optional[Union[str, Path]] = None,
    tesseract_cmd: Optional[str] = None,
) -> Tuple[Optional[Path], str, bool, Optional[str], List[str]]:
    """Locate the best ``tessdata`` directory and usable language string.

    Priority:
    1. First candidate dir containing ALL requested languages (checks env and
       default Tesseract install first, then ``data/evidence/tessdata`` fallback).
    2. Otherwise, first candidate dir containing ``eng`` (degrades cleanly to
       ``eng`` with warning if ``tam`` is requested but unavailable).
    """
    req = [part.strip() for part in requested_langs.split("+") if part.strip()]
    if not req:
        req = ["eng"]
    warnings: List[str] = []
    candidates = _candidate_tessdata_dirs(tessdata_dir, tesseract_cmd)

    # Pass 1: find a directory providing all requested languages.
    for d in candidates:
        langs = _list_traineddata_langs(d)
        if langs and all(lang in langs for lang in req):
            return d, "+".join(req), False, None, warnings

    # Pass 2: if a fallback/candidate dir has some requested languages, report partial.
    best_partial: Optional[Tuple[Path, List[str], List[str]]] = None
    for d in candidates:
        langs = _list_traineddata_langs(d)
        if not langs:
            continue
        present = [lang for lang in req if lang in langs]
        missing = [lang for lang in req if lang not in langs]
        if present and (best_partial is None or len(present) > len(best_partial[1])):
            best_partial = (d, present, missing)

    if best_partial is not None:
        d, present, missing = best_partial
        chosen = "+".join(present)
        reason = f"missing_traineddata:{','.join(missing)}"
        msg = (
            f"Tesseract language data missing ({', '.join(missing)}); "
            f"degraded from '{requested_langs}' to '{chosen}' using {d}."
        )
        warnings.append(msg)
        logger.warning(msg)
        return d, chosen, True, reason, warnings

    # Pass 3: no matching traineddata found at all; report degradation cleanly.
    reason = f"missing_traineddata:{','.join(req)}"
    msg = f"No Tesseract traineddata found for '{requested_langs}' in candidate directories."
    warnings.append(msg)
    logger.warning(msg)
    return None, "", True, reason, warnings


def _preprocess_for_ocr(pil_image: Any) -> Any:
    """Gentle grayscale + upscale preprocessing suited for eng+tam text lines."""
    from PIL import Image, ImageOps

    img = pil_image.convert("L")
    img = ImageOps.autocontrast(img, cutoff=1)
    width, height = img.size
    if height < 500 or width < 1200:
        scale = 2 if max(width, height) >= 300 else 3
        resample = getattr(Image, "Resampling", Image).BICUBIC
        img = img.resize((width * scale, height * scale), resample=resample)
    return img


def _run_pytesseract_with_tessdata(
    image: Any,
    *,
    pytesseract_mod: Any,
    lang: str,
    tessdata_dir: Optional[Path],
    config: str,
) -> Tuple[str, Optional[float]]:
    """Invoke pytesseract safely without permanently mutating global env."""
    with _TESSDATA_ENV_LOCK:
        old_prefix = os.environ.get("TESSDATA_PREFIX")
        if tessdata_dir is not None:
            os.environ["TESSDATA_PREFIX"] = str(tessdata_dir)
        try:
            text = pytesseract_mod.image_to_string(image, lang=lang, config=config)
            avg_conf: Optional[float] = None
            try:
                data = pytesseract_mod.image_to_data(
                    image,
                    lang=lang,
                    config=config,
                    output_type=pytesseract_mod.Output.DICT,
                )
                confs = []
                for raw_conf, word in zip(data.get("conf", []), data.get("text", [])):
                    if not str(word).strip():
                        continue
                    try:
                        val = float(raw_conf)
                    except (TypeError, ValueError):
                        continue
                    if val >= 0:
                        confs.append(val)
                if confs:
                    avg_conf = round(sum(confs) / (len(confs) * 100.0), 4)
            except Exception:
                avg_conf = None
            return text or "", avg_conf
        finally:
            if tessdata_dir is not None:
                if old_prefix is None:
                    os.environ.pop("TESSDATA_PREFIX", None)
                else:
                    os.environ["TESSDATA_PREFIX"] = old_prefix


def extract_text_from_image(
    image_input: Union[str, Path, Any],
    *,
    langs: str = "eng+tam",
    tessdata_dir: Optional[Union[str, Path]] = None,
    preprocess: bool = True,
    psm: int = 6,
) -> OCRResult:
    """Extract text from an image path or PIL Image using Tesseract (eng+tam).

    Automatically checks ``data/evidence/tessdata`` if ``tam.traineddata`` is
    absent from the default Tesseract tessdata directory, and degrades cleanly
    to ``eng`` (with warning) if Tamil data is unavailable.
    """
    t0 = time.perf_counter()
    try:
        import pytesseract
    except ImportError as exc:
        return OCRResult(
            ok=False,
            engine="none",
            degraded=True,
            degradation_reason="pytesseract_not_installed",
            warnings=["pytesseract is not installed; OCR unavailable."],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error=str(exc),
        )

    try:
        from PIL import Image
    except ImportError as exc:
        return OCRResult(
            ok=False,
            engine="none",
            degraded=True,
            degradation_reason="pillow_not_installed",
            warnings=["Pillow is not installed; OCR unavailable."],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error=str(exc),
        )

    tesseract_cmd = _find_tesseract_cmd()
    if not tesseract_cmd:
        return OCRResult(
            ok=False,
            engine="none",
            degraded=True,
            degradation_reason="tesseract_binary_not_found",
            warnings=["Tesseract executable not found on PATH or standard install paths."],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error="Tesseract binary not found.",
        )
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    chosen_dir, chosen_langs, degraded, degradation_reason, warnings = resolve_tessdata_and_langs(
        langs,
        tessdata_dir=tessdata_dir,
        tesseract_cmd=tesseract_cmd,
    )
    if not chosen_langs:
        return OCRResult(
            ok=False,
            engine="none",
            tessdata_dir=str(chosen_dir) if chosen_dir else None,
            degraded=True,
            degradation_reason=degradation_reason,
            warnings=warnings,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error="No usable Tesseract language data found.",
        )

    try:
        if isinstance(image_input, (str, Path)):
            path = Path(image_input)
            if not path.is_file():
                return OCRResult(
                    ok=False,
                    engine="none",
                    degraded=True,
                    degradation_reason="image_file_not_found",
                    warnings=[f"Image file not found: {path}"],
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                    error=f"File not found: {path}",
                )
            with Image.open(path) as raw_img:
                pil_img = raw_img.copy()
        else:
            pil_img = image_input

        processed = _preprocess_for_ocr(pil_img) if preprocess else pil_img
        config = f"--psm {int(psm)}"
        text, avg_conf = _run_pytesseract_with_tessdata(
            processed,
            pytesseract_mod=pytesseract,
            lang=chosen_langs,
            tessdata_dir=chosen_dir,
            config=config,
        )
        return OCRResult(
            ok=True,
            text=text.strip(),
            engine=f"tesseract:{chosen_langs}",
            languages_used=chosen_langs,
            tessdata_dir=str(chosen_dir) if chosen_dir else None,
            degraded=degraded,
            degradation_reason=degradation_reason,
            warnings=warnings,
            confidence=avg_conf,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    except Exception as exc:
        msg = f"Tesseract OCR failed ({type(exc).__name__}): {exc}"
        logger.warning(msg)
        warnings.append(msg)
        return OCRResult(
            ok=False,
            engine=f"tesseract:{chosen_langs}",
            languages_used=chosen_langs,
            tessdata_dir=str(chosen_dir) if chosen_dir else None,
            degraded=True,
            degradation_reason="ocr_runtime_error",
            warnings=warnings,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error=msg,
        )


def extract_text_from_pdf(
    pdf_path: Union[str, Path],
    *,
    langs: str = "eng+tam",
    tessdata_dir: Optional[Union[str, Path]] = None,
    min_embedded_chars: int = 20,
) -> OCRResult:
    """Extract text from a PDF via ``pypdf``, falling back to OCR on embedded images."""
    t0 = time.perf_counter()
    path = Path(pdf_path)
    if not path.is_file():
        return OCRResult(
            ok=False,
            engine="none",
            degraded=True,
            degradation_reason="pdf_file_not_found",
            warnings=[f"PDF file not found: {path}"],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error=f"File not found: {path}",
        )

    try:
        from pypdf import PdfReader
    except ImportError as exc:
        return OCRResult(
            ok=False,
            engine="none",
            degraded=True,
            degradation_reason="pypdf_not_installed",
            warnings=["pypdf is not installed; PDF extraction unavailable."],
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error=str(exc),
        )

    warnings: List[str] = []
    try:
        reader = PdfReader(str(path))
        embedded_parts: List[str] = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text.strip():
                embedded_parts.append(page_text.strip())
        embedded_text = "\n".join(embedded_parts).strip()
        if len(embedded_text) >= min_embedded_chars:
            return OCRResult(
                ok=True,
                text=embedded_text,
                engine="pypdf",
                languages_used="embedded",
                degraded=False,
                warnings=warnings,
                confidence=1.0,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        # Fallback: OCR embedded page images if the PDF appears scanned.
        from PIL import Image

        ocr_chunks: List[str] = []
        if embedded_text:
            ocr_chunks.append(embedded_text)
        engines_seen: List[str] = []
        confs: List[float] = []
        degraded = False
        degradation_reason: Optional[str] = None
        tess_dir_used: Optional[str] = None
        langs_used = ""

        for page in reader.pages:
            images = getattr(page, "images", []) or []
            for img_file in images:
                data = getattr(img_file, "data", None)
                if not data:
                    continue
                with Image.open(io.BytesIO(data)) as pil_img:
                    res = extract_text_from_image(
                        pil_img.copy(),
                        langs=langs,
                        tessdata_dir=tessdata_dir,
                    )
                warnings.extend(res.warnings)
                if res.ok and res.text:
                    ocr_chunks.append(res.text)
                if res.engine and res.engine != "none" and res.engine not in engines_seen:
                    engines_seen.append(res.engine)
                if res.confidence is not None:
                    confs.append(res.confidence)
                if res.degraded:
                    degraded = True
                    degradation_reason = degradation_reason or res.degradation_reason
                if res.tessdata_dir:
                    tess_dir_used = res.tessdata_dir
                if res.languages_used:
                    langs_used = res.languages_used

        combined = "\n".join(ocr_chunks).strip()
        if not engines_seen:
            if embedded_text:
                return OCRResult(
                    ok=True,
                    text=embedded_text,
                    engine="pypdf",
                    languages_used="embedded",
                    degraded=False,
                    warnings=warnings,
                    confidence=0.8,
                    latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                )
            warnings.append("PDF had no extractable text or embedded images for OCR fallback.")
            return OCRResult(
                ok=True,
                text="",
                engine="pypdf+ocr_none",
                languages_used="",
                degraded=True,
                degradation_reason="pdf_empty_no_embedded_images",
                warnings=warnings,
                latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        engine_label = f"pypdf+{engines_seen[0]}"
        avg_conf = round(sum(confs) / len(confs), 4) if confs else None
        return OCRResult(
            ok=True,
            text=combined,
            engine=engine_label,
            languages_used=langs_used,
            tessdata_dir=tess_dir_used,
            degraded=degraded,
            degradation_reason=degradation_reason,
            warnings=warnings,
            confidence=avg_conf,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
    except Exception as exc:
        msg = f"PDF extraction failed ({type(exc).__name__}): {exc}"
        logger.warning(msg)
        warnings.append(msg)
        return OCRResult(
            ok=False,
            engine="pypdf",
            degraded=True,
            degradation_reason="pdf_runtime_error",
            warnings=warnings,
            latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            error=msg,
        )


def levenshtein_distance(a: str, b: str) -> int:
    """Compute exact character-level Levenshtein edit distance in O(min(len(a), len(b))) memory."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i] + [0] * len(b)
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr[j] = min(
                prev[j] + 1,      # deletion
                curr[j - 1] + 1,  # insertion
                prev[j - 1] + cost,  # substitution
            )
        prev = curr
    return prev[-1]


def compute_cer(
    reference: str,
    hypothesis: str,
    *,
    normalize_whitespace: bool = True,
) -> float:
    """Compute Character Error Rate (CER = edit_distance(ref, hyp) / len(ref))."""
    ref = " ".join(reference.split()) if normalize_whitespace else reference
    hyp = " ".join(hypothesis.split()) if normalize_whitespace else hypothesis
    if not ref:
        return 0.0 if not hyp else 1.0
    return round(levenshtein_distance(ref, hyp) / len(ref), 6)


def benchmark_ocr_engines(
    image_path: Union[str, Path],
    reference_text: str,
    *,
    langs: str = "eng+tam",
    tessdata_dir: Optional[Union[str, Path]] = None,
    alternative_fn: Optional[Callable[[Union[str, Path]], str]] = None,
    alternative_name: str = "tamil_ocr_alternative",
) -> Dict[str, Any]:
    """Measure real CER and latency for Tesseract and an optional alternative OCR hook.

    Never fabricates benchmark numbers: if ``alternative_fn`` is not supplied,
    the alternative entry is marked ``not_run_no_alternative_configured``.
    """
    tess_res = extract_text_from_image(image_path, langs=langs, tessdata_dir=tessdata_dir)
    report: Dict[str, Any] = {
        "image_path": str(image_path),
        "tesseract": {
            "ok": tess_res.ok,
            "engine": tess_res.engine,
            "languages_used": tess_res.languages_used,
            "degraded": tess_res.degraded,
            "degradation_reason": tess_res.degradation_reason,
            "latency_ms": tess_res.latency_ms,
            "cer": compute_cer(reference_text, tess_res.text) if tess_res.ok else None,
            "text": tess_res.text,
            "warnings": tess_res.warnings,
        },
        "alternative": {
            "name": alternative_name,
            "status": "not_run_no_alternative_configured",
            "cer": None,
            "latency_ms": None,
        },
    }
    if alternative_fn is not None:
        t0 = time.perf_counter()
        try:
            alt_text = alternative_fn(image_path) or ""
            alt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            report["alternative"] = {
                "name": alternative_name,
                "status": "ok",
                "cer": compute_cer(reference_text, alt_text),
                "latency_ms": alt_ms,
                "text": alt_text,
            }
        except Exception as exc:
            report["alternative"] = {
                "name": alternative_name,
                "status": "error",
                "cer": None,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "error": f"{type(exc).__name__}: {exc}",
            }
    return report
