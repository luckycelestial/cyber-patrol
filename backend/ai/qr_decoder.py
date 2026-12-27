"""M3: Robust multi-attempt QR decoding & UPI beneficiary mismatch detection.

Order of operations (offline, passive, deterministic-first):
1. Local image loading (zero network calls; refuses URLs).
2. Multi-decoder, multi-preprocessing QR decoding:
   - pyzbar (guarded cleanly if package or Windows ZBar DLL is unavailable)
   - OpenCV QRCodeDetector (detectAndDecode, detectAndDecodeMulti, detectAndDecodeCurved)
   - OpenCV wechat_qrcode_WeChatQRCode (guarded cleanly if unavailable / model files absent)
   Stops immediately on the first valid non-empty payload; records every attempt.
3. Case-insensitive `upi://pay` URI parsing via `urllib.parse`.
4. Deterministic payee-vs-claimed-brand matching loaded from `contracts/qr_config.json`
   using `rapidfuzz` (`token_set_ratio`, `partial_ratio`, `ratio`) with alias/noise normalisation.
5. Borderline-only escalation to the shared `backend.ai.llm_client.get_llm_client()` using
   `backend/ai/prompts/qr_borderline_v1.txt` and strict JSON-schema structured output.

All outputs are red flags / recommendations for human officer review — never proof of fraud.
Note: UPI payee-vs-claimed-brand matching is Cyber-Patrol's own heuristic design
contribution, unvalidated beyond synthetic fixtures (see docs/design/M3.md).
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import unquote, unquote_plus, urlsplit

import cv2
import numpy as np
from PIL import Image, ImageOps
from rapidfuzz import fuzz

from contracts.schemas import QRResult

logger = logging.getLogger(__name__)

_MODULE_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _MODULE_DIR.parents[1]
_DEFAULT_CONFIG_PATH = _REPO_ROOT / "contracts" / "qr_config.json"
_PROMPT_PATH = _MODULE_DIR / "prompts" / "qr_borderline_v1.txt"
_DEFAULT_WECHAT_MODEL_DIR = _REPO_ROOT / "data" / "evidence" / "wechat_qrcode"

_MAX_IMAGE_BYTES = 50 * 1024 * 1024
_MAX_WORKING_SIDE = 2400
_MAX_UPSCALE_SIDE = 1600

# Sub-score blend weights (recorded transparently in `reasons`).
_WEIGHT_TOKEN_SET = 0.50
_WEIGHT_PARTIAL = 0.30
_WEIGHT_RATIO = 0.20

_MINIMAL_DEFAULT_CONFIG: Dict[str, Any] = {
    "version": "fallback",
    "thresholds": {
        "match_min_score": 82.0,
        "borderline_low": 55.0,
        "borderline_high": 81.99,
    },
    "handle_suffixes_to_strip": [
        "@okaxis", "@okhdfcbank", "@okicici", "@oksbi", "@okdemo",
        "@okexample", "@ybl", "@ibl", "@axl", "@paytm", "@upi", "@fbl", "@apl",
    ],
    "noise_tokens": [
        "official", "private", "limited", "pvt", "ltd", "llp", "india",
        "services", "service", "payments", "payment", "pay", "online",
        "store", "mart", "enterprises", "enterprise", "helpdesk",
        "support", "care", "the", "and",
    ],
    "transliteration_aliases": {},
}

_QR_BORDERLINE_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["verdict", "reason", "confidence"],
    "properties": {
        "verdict": {"type": "string", "enum": ["match", "mismatch", "borderline"]},
        "reason": {"type": "string", "minLength": 1, "maxLength": 600},
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    },
}

_PUNCT_RE = re.compile(r"[^\w\s]+", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+")
_AMOUNT_STRICT_RE = re.compile(r"^(?:(?:inr|rs\.?|₹)\s*)?(\d+(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)$", flags=re.IGNORECASE)
_PROMPT_PLACEHOLDER_RE = re.compile(r"\{([a-z_]+)\}")
_NON_LOCAL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_RED_FLAG_DISCLAIMER = "Red flag for officer review, not proof of fraud."


# ---------------------------------------------------------------------------
# Configuration & Entity Normalisation
# ---------------------------------------------------------------------------

def load_qr_config(config_path: Optional[str] = None) -> Tuple[Dict[str, Any], Optional[str]]:
    """Load thresholds, handle suffixes, noise tokens, and aliases from `qr_config.json`."""
    path = Path(config_path) if config_path else _DEFAULT_CONFIG_PATH
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("qr_config.json root must be a JSON object")
        thresholds = raw.get("thresholds") or {}
        merged = {
            "version": str(raw.get("version", "1.0")),
            "thresholds": {
                "match_min_score": float(thresholds.get("match_min_score", 82.0)),
                "borderline_low": float(thresholds.get("borderline_low", 55.0)),
                "borderline_high": float(thresholds.get("borderline_high", 81.99)),
            },
            "handle_suffixes_to_strip": [
                str(s).lower().strip()
                for s in raw.get("handle_suffixes_to_strip", [])
                if str(s).strip()
            ],
            "noise_tokens": [
                str(t).lower().strip()
                for t in raw.get("noise_tokens", [])
                if str(t).strip()
            ],
            "transliteration_aliases": {
                str(k).lower().strip(): [str(v).lower().strip() for v in vals if str(v).strip()]
                for k, vals in (raw.get("transliteration_aliases") or {}).items()
                if str(k).strip() and isinstance(vals, list)
            },
        }
        return merged, None
    except Exception as exc:
        warning = f"Failed to load qr_config from {path}: {type(exc).__name__}: {exc}; using defaults."
        logger.warning(warning)
        return dict(_MINIMAL_DEFAULT_CONFIG), warning


def _clean_text_basic(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text or "").lower()
    norm = _PUNCT_RE.sub(" ", norm)
    norm = norm.replace("_", " ")
    return _WS_RE.sub(" ", norm).strip()


def _build_alias_map(transliteration_aliases: Dict[str, List[str]]) -> List[Tuple[re.Pattern[str], str]]:
    """Build longest-first canonical phrase replacement rules using union-find."""
    parent: Dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        # Deterministic canonical form: shortest cleaned phrase, then lexicographical.
        if (len(ra), ra) <= (len(rb), rb):
            parent[rb] = ra
        else:
            parent[ra] = rb

    groups: List[str] = []
    for key, values in transliteration_aliases.items():
        ck = _clean_text_basic(key)
        if not ck:
            continue
        groups.append(ck)
        for v in values:
            cv = _clean_text_basic(v)
            if cv:
                groups.append(cv)
                union(ck, cv)

    rules: List[Tuple[str, str]] = []
    seen: set[str] = set()
    for phrase in groups:
        if phrase in seen:
            continue
        seen.add(phrase)
        canonical = find(phrase)
        if phrase != canonical:
            rules.append((phrase, canonical))

    # Longest phrases first so "tamil nadu electricity board" beats "tamil nadu".
    rules.sort(key=lambda pair: (-len(pair[0]), pair[0]))
    return [
        (re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)"), canonical)
        for phrase, canonical in rules
    ]


def normalise_entity(
    text: str,
    config: Dict[str, Any],
    *,
    is_upi_handle: bool = False,
) -> str:
    """Normalise a payee name, UPI handle local part, or claimed brand name."""
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).strip().lower()

    if is_upi_handle:
        suffixes = sorted(config.get("handle_suffixes_to_strip", []), key=len, reverse=True)
        stripped = False
        for suffix in suffixes:
            if suffix and value.endswith(suffix):
                value = value[: -len(suffix)]
                stripped = True
                break
        if not stripped and "@" in value:
            value = value.split("@", 1)[0]

    cleaned = _clean_text_basic(value)
    if not cleaned:
        return ""

    # Apply transliteration aliases BEFORE stripping noise tokens so multi-word
    # aliases such as "state bank of india" are not broken by removing "india".
    alias_rules = _build_alias_map(config.get("transliteration_aliases", {}))
    aliased = cleaned
    for pattern, canonical in alias_rules:
        aliased = pattern.sub(canonical, aliased)
    aliased = _WS_RE.sub(" ", aliased).strip()

    noise = set(config.get("noise_tokens", []))
    tokens = [tok for tok in aliased.split() if tok not in noise]
    if tokens:
        return " ".join(tokens)
    # Fallback: preserve pre-noise-stripped text if every token was a noise word.
    return aliased or cleaned


def _compute_fuzzy_scores(a: str, b: str) -> Dict[str, float]:
    if not a or not b:
        return {
            "token_set_ratio": 0.0,
            "partial_ratio": 0.0,
            "ratio": 0.0,
            "weighted": 0.0,
        }
    ts = float(fuzz.token_set_ratio(a, b))
    pr = float(fuzz.partial_ratio(a, b))
    r = float(fuzz.ratio(a, b))
    weighted = _WEIGHT_TOKEN_SET * ts + _WEIGHT_PARTIAL * pr + _WEIGHT_RATIO * r
    return {
        "token_set_ratio": round(ts, 2),
        "partial_ratio": round(pr, 2),
        "ratio": round(r, 2),
        "weighted": round(weighted, 2),
    }


def score_payee_brand(
    pn: Optional[str],
    pa: Optional[str],
    claimed_brand: str,
    config: Dict[str, Any],
) -> Dict[str, Any]:
    """Deterministically score UPI payee identity (`pn`, secondary `pa`) against `claimed_brand`."""
    norm_brand = normalise_entity(claimed_brand, config, is_upi_handle=False)
    norm_pn = normalise_entity(pn or "", config, is_upi_handle=False)
    norm_pa = normalise_entity(pa or "", config, is_upi_handle=True)

    pn_scores = _compute_fuzzy_scores(norm_pn, norm_brand) if norm_pn else None
    pa_scores = _compute_fuzzy_scores(norm_pa, norm_brand) if norm_pa else None

    if pn_scores is not None:
        primary_source = "pn"
        primary_payee = norm_pn
        primary_scores = pn_scores
    elif pa_scores is not None:
        primary_source = "pa"
        primary_payee = norm_pa
        primary_scores = pa_scores
    else:
        primary_source = "none"
        primary_payee = ""
        primary_scores = _compute_fuzzy_scores("", norm_brand)

    brand_tokens = set(norm_brand.split())
    payee_tokens = set(primary_payee.split())
    extra_payee_tokens = sorted(payee_tokens - brand_tokens)

    return {
        "normalised_brand": norm_brand,
        "normalised_payee": primary_payee,
        "normalised_pn": norm_pn,
        "normalised_pa": norm_pa,
        "primary_source": primary_source,
        "primary_scores": primary_scores,
        "pn_scores": pn_scores,
        "pa_scores": pa_scores,
        "score": primary_scores["weighted"],
        "extra_payee_tokens": extra_payee_tokens,
    }


# ---------------------------------------------------------------------------
# UPI URI Parsing
# ---------------------------------------------------------------------------

def parse_upi_uri(payload: str) -> Dict[str, Any]:
    """Parse a `upi://pay` URI case-insensitively using `urllib.parse`."""
    text = (payload or "").strip()
    out: Dict[str, Any] = {
        "is_upi": False,
        "pa": None,
        "pn": None,
        "am": None,
        "amount_inr": None,
        "cu": None,
        "warnings": [],
    }
    if not text:
        return out

    try:
        parts = urlsplit(text)
    except ValueError as exc:
        out["warnings"].append(f"Malformed URI syntax: {exc}")
        return out

    if parts.scheme.lower() != "upi" or parts.netloc.lower() != "pay":
        return out

    out["is_upi"] = True
    # Decode each query param exactly once (`unquote` for `pa` to preserve '+',
    # `unquote_plus` for `pn`/`am`/`cu` so '%20' and '+' become spaces).
    params: Dict[str, str] = {}
    if parts.query:
        for chunk in parts.query.split("&"):
            if "=" not in chunk:
                continue
            rk, rv = chunk.split("=", 1)
            lk = unquote_plus(rk).strip().lower()
            if not lk:
                continue
            val = unquote(rv).strip() if lk == "pa" else unquote_plus(rv).strip()
            if not val:
                continue
            if lk in params:
                if lk in {"pa", "pn", "am", "cu"} and val != params[lk]:
                    out["warnings"].append(
                        f"Duplicate UPI parameter '{lk}' detected with conflicting value "
                        f"({val!r} ignored; kept first value {params[lk]!r})."
                    )
                continue
            params[lk] = val

    out["pa"] = params.get("pa") or None
    out["pn"] = params.get("pn") or None
    out["am"] = params.get("am") or None
    out["cu"] = params.get("cu") or None

    if out["am"] is not None:
        m = _AMOUNT_STRICT_RE.match(out["am"].strip())
        if not m:
            out["warnings"].append(f"Could not parse valid non-negative numeric UPI amount from {out['am']!r}")
        else:
            try:
                amt = float(m.group(1).replace(",", ""))
                if math.isfinite(amt) and amt >= 0.0:
                    out["amount_inr"] = amt
                else:
                    out["warnings"].append(f"Invalid non-finite or negative UPI amount: {out['am']!r}")
            except ValueError:
                out["warnings"].append(f"Could not parse numeric UPI amount from {out['am']!r}")

    return out


# ---------------------------------------------------------------------------
# Image Loading & Preprocessing Variants
# ---------------------------------------------------------------------------

def _composite_alpha_on_white(img: np.ndarray) -> np.ndarray:
    """Convert BGRA/GRAY+ALPHA images to BGR by compositing onto a white background."""
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255.0
        bgr = img[:, :, :3].astype(np.float32)
        white = np.full_like(bgr, 255.0)
        return np.clip(bgr * alpha + white * (1.0 - alpha), 0, 255).astype(np.uint8)
    if img.ndim == 3 and img.shape[2] == 2:
        alpha = img[:, :, 1:2].astype(np.float32) / 255.0
        gray = img[:, :, 0:1].astype(np.float32)
        white = np.full_like(gray, 255.0)
        g = np.clip(gray * alpha + white * (1.0 - alpha), 0, 255).astype(np.uint8)
        return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    return img


def _load_local_image(image_path: str) -> Tuple[Optional[np.ndarray], Optional[str]]:
    """Safely load a local image file with zero network access."""
    if not image_path or not isinstance(image_path, (str, os.PathLike)):
        return None, "Invalid image_path: expected a non-empty local file path."
    path_str = str(image_path).strip()
    if not path_str:
        return None, "Invalid image_path: empty string."
    if _NON_LOCAL_SCHEME_RE.match(path_str):
        return None, f"Refusing non-local image URI (offline passive mode): {path_str[:80]}"

    path = Path(path_str)
    if not path.exists():
        return None, f"Image file not found: {path}"
    if not path.is_file():
        return None, f"Image path is not a regular file: {path}"

    try:
        size_bytes = path.stat().st_size
    except OSError as exc:
        return None, f"Unable to stat image file: {exc}"
    if size_bytes == 0:
        return None, f"Image file is empty (0 bytes): {path}"
    if size_bytes > _MAX_IMAGE_BYTES:
        return None, f"Image file exceeds {_MAX_IMAGE_BYTES // (1024 * 1024)} MB safety limit."

    # Primary: OpenCV via numpy.fromfile (supports Windows Unicode paths).
    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        if buf.size > 0:
            img = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
            if img is not None and img.size > 0:
                img = _composite_alpha_on_white(img)
                return _cap_working_size(img), None
    except Exception as exc:
        logger.debug("OpenCV image load failed for %s: %s", path, exc)

    # Fallback: Pillow (handles EXIF orientation, WebP, palette PNGs, etc.).
    try:
        with Image.open(path) as pil_img:
            pil_img = ImageOps.exif_transpose(pil_img)
            if pil_img.mode in ("RGBA", "LA") or (
                pil_img.mode == "P" and "transparency" in pil_img.info
            ):
                rgba = pil_img.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[3])
                rgb = np.array(bg)
            else:
                rgb = np.array(pil_img.convert("RGB"))
            if rgb.size == 0:
                return None, "Decoded image array is empty."
            bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            return _cap_working_size(bgr), None
    except Exception as exc:
        return None, f"Failed to decode image file (corrupted or unsupported): {type(exc).__name__}: {exc}"


def _cap_working_size(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    max_side = max(h, w)
    if max_side <= _MAX_WORKING_SIDE:
        return img
    scale = _MAX_WORKING_SIDE / float(max_side)
    return cv2.resize(
        img,
        (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
        interpolation=cv2.INTER_AREA,
    )


def _to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _pad_white(img: np.ndarray, fraction: float = 0.08, min_px: int = 24) -> np.ndarray:
    h, w = img.shape[:2]
    pad = max(min_px, int(round(max(h, w) * fraction)))
    val: Any = (255, 255, 255) if img.ndim == 3 else 255
    return cv2.copyMakeBorder(img, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=val)


def _apply_clahe(gray: np.ndarray, clip_limit: float = 3.0) -> np.ndarray:
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    return clahe.apply(gray)


def _apply_otsu(gray: np.ndarray, blur_ksize: int = 3) -> np.ndarray:
    src = cv2.GaussianBlur(gray, (blur_ksize, blur_ksize), 0) if blur_ksize > 1 else gray
    _, th = cv2.threshold(src, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return th


def _apply_adaptive(gray: np.ndarray) -> np.ndarray:
    min_dim = min(gray.shape[:2])
    block = max(11, min(51, (min_dim // 12) | 1))
    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 8
    )


def _apply_sharpen(gray: np.ndarray) -> np.ndarray:
    blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=1.5)
    return cv2.addWeighted(gray, 1.8, blurred, -0.8, 0)


def _upscale(img: np.ndarray, factor: int) -> Optional[np.ndarray]:
    h, w = img.shape[:2]
    if max(h, w) * factor > _MAX_UPSCALE_SIDE * 2:
        return None
    if max(h, w) > _MAX_UPSCALE_SIDE:
        return None
    return cv2.resize(img, (w * factor, h * factor), interpolation=cv2.INTER_CUBIC)


def _rotate_bound(img: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image without cropping corners, filling borders with light/white background."""
    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    cos = abs(mat[0, 0])
    sin = abs(mat[0, 1])
    new_w = int(round((h * sin) + (w * cos)))
    new_h = int(round((h * cos) + (w * sin)))
    mat[0, 2] += (new_w / 2.0) - center[0]
    mat[1, 2] += (new_h / 2.0) - center[1]
    border_val: Any = (255, 255, 255) if img.ndim == 3 else 255
    return cv2.warpAffine(
        img,
        mat,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )


def _auto_crop_dark_region(gray: np.ndarray) -> Optional[np.ndarray]:
    """Crop tightly around dark foreground / QR contours with quiet-zone padding."""
    th = _apply_otsu(gray, blur_ksize=5)
    inv = cv2.bitwise_not(th)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    closed = cv2.morphologyEx(inv, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    h, w = gray.shape[:2]
    total_area = float(h * w)
    # Pick largest plausible contour (not a speck, not the entire noisy border).
    valid = [
        c for c in contours
        if 0.02 * total_area <= cv2.contourArea(c) <= 0.96 * total_area
    ]
    if not valid:
        coords = cv2.findNonZero(inv)
        if coords is None:
            return None
        x, y, bw, bh = cv2.boundingRect(coords)
    else:
        best = max(valid, key=cv2.contourArea)
        x, y, bw, bh = cv2.boundingRect(best)

    if bw < 20 or bh < 20:
        return None
    # Skip if crop changes almost nothing.
    if bw >= 0.96 * w and bh >= 0.96 * h:
        return None
    margin = max(12, int(round(0.08 * max(bw, bh))))
    x0, y0 = max(0, x - margin), max(0, y - margin)
    x1, y1 = min(w, x + bw + margin), min(h, y + bh + margin)
    return _pad_white(gray[y0:y1, x0:x1], fraction=0.10, min_px=24)


def _estimate_skew_angle(gray: np.ndarray) -> Optional[float]:
    """Estimate dominant QR block skew angle using minAreaRect on the largest dark contour."""
    th = _apply_otsu(_apply_clahe(gray, 2.5), blur_ksize=5)
    inv = cv2.bitwise_not(th)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    closed = cv2.morphologyEx(inv, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    h, w = gray.shape[:2]
    total_area = float(h * w)
    candidates = [c for c in contours if 0.05 * total_area <= cv2.contourArea(c) <= 0.95 * total_area]
    if not candidates:
        return None
    largest = max(candidates, key=cv2.contourArea)
    rect = cv2.minAreaRect(largest)
    angle = float(rect[2])
    # OpenCV minAreaRect angle lies in [-90, 0) or (0, 90] depending on version.
    while angle > 45.0:
        angle -= 90.0
    while angle < -45.0:
        angle += 90.0
    if abs(angle) < 1.5:
        return None
    return angle


def _build_preprocessing_variants(bgr: np.ndarray) -> Iterable[Tuple[str, np.ndarray]]:
    """Yield `(variant_name, image)` pairs ordered fast-to-heavy."""
    gray = _to_gray(bgr)
    yield ("original", bgr)
    yield ("grayscale", gray)

    padded = _pad_white(gray)
    yield ("padded_quiet_zone", padded)

    clahe = _apply_clahe(padded)
    yield ("clahe", clahe)

    otsu_raw = _apply_otsu(padded, blur_ksize=1)
    yield ("otsu", otsu_raw)

    otsu_blur = _apply_otsu(clahe, blur_ksize=3)
    yield ("clahe_otsu", otsu_blur)

    adaptive = _apply_adaptive(clahe)
    yield ("adaptive_thresh", adaptive)

    sharpened = _apply_sharpen(clahe)
    yield ("sharpened", sharpened)
    yield ("sharpened_otsu", _apply_otsu(sharpened, blur_ksize=1))

    denoised = cv2.GaussianBlur(gray, (3, 3), 0)
    den_clahe = _apply_clahe(_pad_white(denoised))
    yield ("denoised_clahe", den_clahe)
    yield ("denoised_otsu", _apply_otsu(den_clahe, blur_ksize=1))

    # Upscaling (cubic interpolation)
    up2 = _upscale(padded, 2)
    if up2 is not None:
        yield ("upscaled_2x", up2)
        up2_clahe = _apply_clahe(up2)
        yield ("upscaled_2x_clahe", up2_clahe)
        yield ("upscaled_2x_otsu", _apply_otsu(up2_clahe, blur_ksize=3))
        yield ("upscaled_2x_adaptive", _apply_adaptive(up2_clahe))

    up3 = _upscale(padded, 3)
    if up3 is not None:
        yield ("upscaled_3x", up3)
        yield ("upscaled_3x_otsu", _apply_otsu(_apply_clahe(up3), blur_ksize=3))

    # Auto-crop around dark/QR contours
    cropped = _auto_crop_dark_region(gray)
    if cropped is not None:
        crop_clahe = _apply_clahe(cropped)
        yield ("auto_crop", cropped)
        yield ("auto_crop_clahe", crop_clahe)
        yield ("auto_crop_otsu", _apply_otsu(crop_clahe, blur_ksize=3))
        yield ("auto_crop_adaptive", _apply_adaptive(crop_clahe))
        crop_up2 = _upscale(crop_clahe, 2)
        if crop_up2 is not None:
            yield ("auto_crop_2x_otsu", _apply_otsu(crop_up2, blur_ksize=3))

    # Orthogonal rotations (90 / 180 / 270)
    for label, rot_code in (
        ("rot_90", cv2.ROTATE_90_CLOCKWISE),
        ("rot_180", cv2.ROTATE_180),
        ("rot_270", cv2.ROTATE_90_COUNTERCLOCKWISE),
    ):
        rot_img = cv2.rotate(clahe, rot_code)
        yield (label, rot_img)
        yield (f"{label}_otsu", _apply_otsu(rot_img, blur_ksize=3))

    # Deskew using dominant contour orientation
    skew = _estimate_skew_angle(gray)
    if skew is not None:
        deskewed = _rotate_bound(padded, skew)
        dk_clahe = _apply_clahe(deskewed)
        yield (f"deskew_{skew:+.1f}deg", deskewed)
        yield (f"deskew_{skew:+.1f}deg_clahe", dk_clahe)
        yield (f"deskew_{skew:+.1f}deg_otsu", _apply_otsu(dk_clahe, blur_ksize=3))
        yield (f"deskew_{skew:+.1f}deg_adaptive", _apply_adaptive(dk_clahe))
        dk_blur = cv2.GaussianBlur(dk_clahe, (3, 3), 0)
        yield (f"deskew_{skew:+.1f}deg_denoise_otsu", _apply_otsu(dk_blur, blur_ksize=1))
        dk_up2 = _upscale(dk_clahe, 2)
        if dk_up2 is not None:
            yield (f"deskew_{skew:+.1f}deg_2x_otsu", _apply_otsu(dk_up2, blur_ksize=3))

    # Tilt-angle sweep (covers rotated captures when contour deskew misses)
    for angle in (-15, 15, -17, 17, -20, 20):
        rot = _rotate_bound(clahe, float(angle))
        yield (f"tilt_{angle:+d}deg_clahe", rot)
        yield (f"tilt_{angle:+d}deg_otsu", _apply_otsu(rot, blur_ksize=3))


# ---------------------------------------------------------------------------
# Decoder Backends (pyzbar -> OpenCV QRCodeDetector -> WeChatQRCode)
# ---------------------------------------------------------------------------

def _pick_best_payload(candidates: Sequence[str]) -> Tuple[Optional[str], int]:
    """Prefer a `upi://` payload when multiple QRs are present; otherwise first non-empty."""
    cleaned = [c.strip() for c in candidates if isinstance(c, str) and c.strip()]
    if not cleaned:
        return None, 0
    for c in cleaned:
        if c.lower().startswith("upi://"):
            return c, len(cleaned)
    return cleaned[0], len(cleaned)


def _init_pyzbar() -> Tuple[Optional[Callable[..., Any]], Optional[str]]:
    """Safely import `pyzbar.pyzbar.decode`, handling missing package or Windows ZBar DLL."""
    try:
        from pyzbar.pyzbar import decode as zbar_decode  # type: ignore
        return zbar_decode, None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _decode_with_pyzbar(zbar_decode: Callable[..., Any], img: np.ndarray) -> Tuple[Optional[str], int]:
    try:
        results = zbar_decode(img)
    except Exception:
        return None, 0
    payloads: List[str] = []
    for item in results or []:
        data = getattr(item, "data", b"")
        if isinstance(data, (bytes, bytearray)):
            payloads.append(data.decode("utf-8", errors="replace"))
        elif isinstance(data, str):
            payloads.append(data)
    return _pick_best_payload(payloads)


def _decode_with_opencv(detector: cv2.QRCodeDetector, img: np.ndarray) -> Tuple[Optional[str], str, int]:
    """Try detectAndDecode, detectAndDecodeMulti, and detectAndDecodeCurved."""
    try:
        data, _, _ = detector.detectAndDecode(img)
        if data and data.strip():
            return data.strip(), "single", 1
    except cv2.error:
        pass

    if hasattr(detector, "detectAndDecodeMulti"):
        try:
            ok, decoded_info, _, _ = detector.detectAndDecodeMulti(img)
            if ok and decoded_info:
                best, count = _pick_best_payload(list(decoded_info))
                if best:
                    return best, "multi", count
        except cv2.error:
            pass

    if hasattr(detector, "detectAndDecodeCurved"):
        try:
            gray = _to_gray(img)
            data, _, _ = detector.detectAndDecodeCurved(gray)
            if data and data.strip():
                return data.strip(), "curved", 1
        except cv2.error:
            pass

    return None, "", 0


def _init_wechat_detector() -> Tuple[Optional[Any], Optional[str]]:
    """Safely initialize OpenCV WeChatQRCode using local model files only (no downloads)."""
    if not hasattr(cv2, "wechat_qrcode_WeChatQRCode"):
        return None, "cv2.wechat_qrcode_WeChatQRCode not available in this OpenCV build"

    env_dir = os.environ.get("WECHAT_QRCODE_DIR", "").strip()
    model_dir = Path(env_dir) if env_dir else _DEFAULT_WECHAT_MODEL_DIR
    model_files = (
        model_dir / "detect.prototxt",
        model_dir / "detect.caffemodel",
        model_dir / "sr.prototxt",
        model_dir / "sr.caffemodel",
    )
    try:
        if all(p.is_file() for p in model_files):
            det = cv2.wechat_qrcode_WeChatQRCode(*[str(p) for p in model_files])
            return det, None
        # Some OpenCV builds allow parameterless init; guard cleanly if unsupported.
        det = cv2.wechat_qrcode_WeChatQRCode()
        return det, None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _decode_with_wechat(detector: Any, img: np.ndarray) -> Tuple[Optional[str], int]:
    try:
        # WeChatQRCode expects 3-channel BGR or grayscale uint8.
        work = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img
        res, _ = detector.detectAndDecode(work)
        return _pick_best_payload(list(res or []))
    except Exception:
        return None, 0


def _run_multi_attempt_decode(bgr: np.ndarray) -> Tuple[Optional[str], Optional[str], List[str], int]:
    """Run pyzbar -> OpenCV QRCodeDetector -> WeChatQRCode across preprocessing variants."""
    attempts: List[str] = []
    # Materialize lazily only when advancing past an unavailable/failed decoder.
    variants_cache: List[Tuple[str, np.ndarray]] = []
    variants_iter = iter(_build_preprocessing_variants(bgr))

    def iter_variants() -> Iterable[Tuple[str, np.ndarray]]:
        idx = 0
        while True:
            if idx < len(variants_cache):
                yield variants_cache[idx]
            else:
                try:
                    item = next(variants_iter)
                except StopIteration:
                    return
                variants_cache.append(item)
                yield item
            idx += 1

    # 1. pyzbar (guarded cleanly for missing package / Windows ZBar DLL)
    zbar_decode, zbar_err = _init_pyzbar()
    if zbar_decode is None:
        attempts.append(f"pyzbar:skipped ({zbar_err})")
    else:
        for vname, img in iter_variants():
            payload, count = _decode_with_pyzbar(zbar_decode, img)
            if payload:
                method = f"pyzbar:{vname}"
                attempts.append(f"{method} -> decoded")
                return payload, method, attempts, count
            attempts.append(f"pyzbar:{vname} -> miss")

    # 2. OpenCV QRCodeDetector (single + multi + curved)
    cv_det = cv2.QRCodeDetector()
    for vname, img in iter_variants():
        payload, mode, count = _decode_with_opencv(cv_det, img)
        if payload:
            method = f"opencv_qr:{mode}:{vname}"
            attempts.append(f"{method} -> decoded")
            return payload, method, attempts, count
        attempts.append(f"opencv_qr:{vname} -> miss")

    # 3. OpenCV wechat_qrcode_WeChatQRCode (guarded cleanly)
    wechat_det, wechat_err = _init_wechat_detector()
    if wechat_det is None:
        attempts.append(f"wechat_qrcode:skipped ({wechat_err})")
    else:
        for vname, img in iter_variants():
            payload, count = _decode_with_wechat(wechat_det, img)
            if payload:
                method = f"wechat_qrcode:{vname}"
                attempts.append(f"{method} -> decoded")
                return payload, method, attempts, count
            attempts.append(f"wechat_qrcode:{vname} -> miss")

    return None, None, attempts, 0


# ---------------------------------------------------------------------------
# Borderline-Only LLM Escalation
# ---------------------------------------------------------------------------

def _load_borderline_prompt() -> str:
    try:
        return _PROMPT_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        logger.warning("Prompt template %s missing (%s); using inline fallback.", _PROMPT_PATH, exc)
        return (
            "Review this borderline UPI payee vs claimed brand comparison and return JSON "
            "{verdict: match|mismatch|borderline, reason: string, confidence: 0..1}. "
            "Always note output is a red flag for officer review, not proof of fraud.\n"
            "claimed_brand={claimed_brand}, normalised_brand={normalised_brand}, "
            "payee_name={payee_name}, upi_id={upi_id}, amount_inr={amount_inr}, "
            "normalised_payee={normalised_payee}, fuzzy_score={fuzzy_score}, "
            "sub_scores={sub_scores}, band=[{borderline_low},{borderline_high}], "
            "match_min={match_min_score}"
        )


def _inline_field(value: str) -> str:
    """Collapse newlines/control whitespace so untrusted QR fields stay single-line in prompts."""
    return _WS_RE.sub(" ", (value or "").replace("\r", " ").replace("\n", " ")).strip()


def _render_prompt_template(template: str, values: Dict[str, str]) -> str:
    """Single-pass safe placeholder substitution (immune to JSON braces and injected `{...}`)."""
    return _PROMPT_PLACEHOLDER_RE.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def _escalate_borderline_to_llm(
    *,
    claimed_brand: str,
    pn: Optional[str],
    pa: Optional[str],
    amount_inr: Optional[float],
    match_info: Dict[str, Any],
    thresholds: Dict[str, float],
    llm_client: Any = None,
) -> Dict[str, Any]:
    """Escalate ONLY borderline scores to the shared LLM client."""
    template = _load_borderline_prompt()
    sub_scores_text = json.dumps(
        {
            "primary_source": match_info["primary_source"],
            "pn_scores": match_info["pn_scores"],
            "pa_scores": match_info["pa_scores"],
        },
        ensure_ascii=False,
    )
    prompt = _render_prompt_template(
        template,
        {
            "claimed_brand": _inline_field(claimed_brand),
            "normalised_brand": _inline_field(match_info["normalised_brand"]),
            "payee_name": _inline_field(pn or "(empty)"),
            "upi_id": _inline_field(pa or "(empty)"),
            "amount_inr": f"{amount_inr:.2f}" if amount_inr is not None else "(not specified)",
            "normalised_payee": _inline_field(match_info["normalised_payee"] or "(empty)"),
            "fuzzy_score": str(match_info["score"]),
            "sub_scores": sub_scores_text,
            "borderline_low": str(thresholds["borderline_low"]),
            "borderline_high": str(thresholds["borderline_high"]),
            "match_min_score": str(thresholds["match_min_score"]),
        },
    )

    try:
        if llm_client is None:
            from backend.ai.llm_client import get_llm_client

            client = get_llm_client()
        else:
            client = llm_client
        resp = client.generate_json(
            prompt,
            _QR_BORDERLINE_SCHEMA,
            system_prompt=(
                "You assist Tamil Nadu Police cybercrime officers with UPI payee-vs-brand "
                "triage. Output strictly JSON matching the schema. Never claim proof of fraud."
            ),
            schema_name="qr_borderline_verdict",
            temperature=0.0,
        )
    except Exception as exc:
        return {
            "ok": False,
            "degraded": True,
            "degradation_reason": f"llm_client_error:{type(exc).__name__}",
            "llm_used": False,
            "llm_model": None,
            "error": f"{type(exc).__name__}: {exc}",
        }

    backend = str(getattr(resp, "backend", "none") or "none")
    model = str(getattr(resp, "model", "") or "")
    llm_model = f"{backend}:{model}" if backend != "none" and model else (backend if backend != "none" else None)

    if not getattr(resp, "ok", False) or not isinstance(getattr(resp, "data", None), dict):
        reason = getattr(resp, "degradation_reason", None) or getattr(resp, "error", None) or "llm_unavailable"
        return {
            "ok": False,
            "degraded": True,
            "degradation_reason": str(reason),
            "llm_used": False,
            "llm_model": llm_model,
            "error": str(getattr(resp, "error", None) or reason),
        }

    data = resp.data
    verdict = str(data.get("verdict", "")).strip().lower()
    llm_reason = str(data.get("reason", "")).strip()
    raw_conf = data.get("confidence", None)
    try:
        conf = float(raw_conf)
    except (TypeError, ValueError):
        conf = -1.0

    if verdict not in {"match", "mismatch", "borderline"} or not llm_reason or not (0.0 <= conf <= 1.0) or not math.isfinite(conf):
        return {
            "ok": False,
            "degraded": True,
            "degradation_reason": "invalid_llm_schema_response",
            "llm_used": False,
            "llm_model": llm_model,
            "error": "LLM returned verdict/reason/confidence outside required schema.",
        }

    return {
        "ok": True,
        "verdict": verdict,
        "reason": llm_reason,
        "confidence": round(conf, 3),
        "llm_used": True,
        "llm_model": llm_model,
        "degraded": bool(getattr(resp, "degraded", False)),
        "degradation_reason": getattr(resp, "degradation_reason", None),
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def decode_qr_detailed(
    image_path: str,
    claimed_brand: Optional[str] = None,
    *,
    config_path: Optional[str] = None,
    use_llm: bool = True,
    llm_client: Any = None,
) -> QRResult:
    """Decode a QR image, parse `upi://pay`, and run deterministic-first payee mismatch triage."""
    config, config_warning = load_qr_config(config_path)
    thresholds = config["thresholds"]
    reasons: List[str] = []
    if config_warning:
        reasons.append(config_warning)

    bgr, load_err = _load_local_image(image_path)
    if bgr is None:
        return QRResult(
            decoded=False,
            is_upi=False,
            claimed_brand=claimed_brand,
            verdict="decode_failed",
            mismatch=None,
            red_flag=False,
            attempts=[f"load_image -> failed ({load_err})"],
            confidence=0.0,
            reasons=reasons + [load_err or "Unable to load QR image."],
            is_recommendation=True,
        )

    payload, decode_method, attempts, qr_count = _run_multi_attempt_decode(bgr)
    if not payload:
        return QRResult(
            decoded=False,
            is_upi=False,
            claimed_brand=claimed_brand,
            verdict="decode_failed",
            mismatch=None,
            red_flag=False,
            decode_method=None,
            attempts=attempts,
            confidence=0.0,
            reasons=reasons + [
                "No readable QR code found after pyzbar, OpenCV QRCodeDetector, and WeChatQRCode retries."
            ],
            is_recommendation=True,
        )

    if qr_count > 1:
        reasons.append(f"Multiple QR codes ({qr_count}) detected; selected highest-priority payload.")

    parsed = parse_upi_uri(payload)
    reasons.extend(parsed["warnings"])

    if not parsed["is_upi"]:
        return QRResult(
            decoded=True,
            is_upi=False,
            raw_payload=payload,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            verdict="not_upi",
            mismatch=None,
            red_flag=False,
            confidence=1.0,
            reasons=reasons + [
                f"Decoded non-UPI QR payload via {decode_method}; UPI beneficiary mismatch check is not applicable."
            ],
            is_recommendation=True,
        )

    pa = parsed["pa"]
    pn = parsed["pn"]
    am = parsed["am"]
    amount_inr = parsed["amount_inr"]

    if not claimed_brand or not claimed_brand.strip():
        return QRResult(
            decoded=True,
            is_upi=True,
            raw_payload=payload,
            pa=pa,
            pn=pn,
            am=am,
            amount_inr=amount_inr,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            verdict="no_claimed_brand",
            mismatch=None,
            red_flag=False,
            confidence=0.0,
            reasons=reasons + [
                f"Decoded UPI QR via {decode_method} (pa={pa}, pn={pn}). "
                "No claimed_brand provided; cannot assess beneficiary mismatch. "
                "Officer review required."
            ],
            is_recommendation=True,
        )

    match_info = score_payee_brand(pn, pa, claimed_brand, config)
    if match_info["primary_source"] == "none":
        return QRResult(
            decoded=True,
            is_upi=True,
            raw_payload=payload,
            pa=pa,
            pn=pn,
            am=am,
            amount_inr=amount_inr,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            normalised_payee="",
            normalised_brand=match_info["normalised_brand"],
            fuzzy_score=None,
            mismatch=None,
            verdict="missing_payee",
            red_flag=True,
            llm_used=False,
            confidence=0.0,
            reasons=reasons + [
                "Both UPI beneficiary name (pn) and VPA handle (pa) are missing; "
                f"cannot compare against claimed brand '{claimed_brand}'. {_RED_FLAG_DISCLAIMER}"
            ],
            is_recommendation=True,
        )

    score = match_info["score"]
    ps = match_info["primary_scores"]
    reasons.append(
        f"Deterministic match ({match_info['primary_source']}): "
        f"'{match_info['normalised_payee']}' vs '{match_info['normalised_brand']}' -> "
        f"weighted={score:.2f} (token_set_ratio={ps['token_set_ratio']:.2f}, "
        f"partial_ratio={ps['partial_ratio']:.2f}, ratio={ps['ratio']:.2f}; "
        f"config v{config['version']})."
    )
    if match_info["pn_scores"] is not None and match_info["pa_scores"] is not None:
        pa_s = match_info["pa_scores"]
        reasons.append(
            f"Secondary VPA handle check (pa='{match_info['normalised_pa']}'): "
            f"weighted={pa_s['weighted']:.2f} (token_set_ratio={pa_s['token_set_ratio']:.2f}, "
            f"partial_ratio={pa_s['partial_ratio']:.2f}, ratio={pa_s['ratio']:.2f})."
        )
    if not pn and pa:
        reasons.append("Beneficiary name (pn) is missing; scored using VPA handle local part (pa) only.")

    match_min = thresholds["match_min_score"]
    borderline_low = thresholds["borderline_low"]
    borderline_high = thresholds["borderline_high"]

    # Case 1: Clear deterministic match
    if score >= match_min:
        if match_info["extra_payee_tokens"]:
            reasons.append(
                f"Note: extra payee tokens beyond claimed brand ({', '.join(match_info['extra_payee_tokens'])}); "
                "verify merchant identity manually."
            )
        if (
            match_info["primary_source"] == "pn"
            and match_info["pa_scores"] is not None
            and match_info["pa_scores"]["weighted"] < borderline_low
        ):
            reasons.append(
                "Informational: static QR payee name (pn) is editable by the QR creator; "
                "confirm the VPA handle (pa) independently before trusting the recipient."
            )
        reasons.append(
            f"Score {score:.2f} >= match_min_score ({match_min:.2f}): payee aligns with claimed brand. "
            "Recommendation only — officer should still confirm recipient identity before ruling out fraud."
        )
        return QRResult(
            decoded=True,
            is_upi=True,
            raw_payload=payload,
            pa=pa,
            pn=pn,
            am=am,
            amount_inr=amount_inr,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            normalised_payee=match_info["normalised_payee"],
            normalised_brand=match_info["normalised_brand"],
            fuzzy_score=score,
            mismatch=False,
            verdict="match",
            red_flag=False,
            llm_used=False,
            confidence=min(0.99, round(score / 100.0, 3)),
            reasons=reasons,
            is_recommendation=True,
        )

    # Case 2: Clear deterministic mismatch
    if score < borderline_low:
        if (
            match_info["pn_scores"] is not None
            and match_info["pa_scores"] is not None
            and match_info["pa_scores"]["weighted"] >= match_min
        ):
            reasons.append(
                "Warning: VPA handle local part (pa) resembles the claimed brand while beneficiary name (pn) "
                "does not — possible deceptive VPA handle."
            )
        reasons.append(
            f"Score {score:.2f} < borderline_low ({borderline_low:.2f}): beneficiary name differs from claimed brand. "
            f"{_RED_FLAG_DISCLAIMER}"
        )
        return QRResult(
            decoded=True,
            is_upi=True,
            raw_payload=payload,
            pa=pa,
            pn=pn,
            am=am,
            amount_inr=amount_inr,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            normalised_payee=match_info["normalised_payee"],
            normalised_brand=match_info["normalised_brand"],
            fuzzy_score=score,
            mismatch=True,
            verdict="mismatch",
            red_flag=True,
            llm_used=False,
            confidence=min(0.99, round((100.0 - score) / 100.0, 3)),
            reasons=reasons,
            is_recommendation=True,
        )

    # Case 3: Borderline band [borderline_low, borderline_high] (and any sub-0.01 gap to match_min)
    reasons.append(
        f"Score {score:.2f} lies in borderline band [{borderline_low:.2f}, {borderline_high:.2f}]."
    )
    if not use_llm:
        reasons.append(
            f"LLM escalation disabled (use_llm=False); keeping borderline verdict. {_RED_FLAG_DISCLAIMER}"
        )
        return QRResult(
            decoded=True,
            is_upi=True,
            raw_payload=payload,
            pa=pa,
            pn=pn,
            am=am,
            amount_inr=amount_inr,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            normalised_payee=match_info["normalised_payee"],
            normalised_brand=match_info["normalised_brand"],
            fuzzy_score=score,
            mismatch=None,
            verdict="borderline",
            red_flag=False,
            llm_used=False,
            degraded=True,
            degradation_reason="llm_disabled",
            confidence=0.4,
            reasons=reasons,
            is_recommendation=True,
        )

    llm_out = _escalate_borderline_to_llm(
        claimed_brand=claimed_brand,
        pn=pn,
        pa=pa,
        amount_inr=amount_inr,
        match_info=match_info,
        thresholds=thresholds,
        llm_client=llm_client,
    )
    if not llm_out["ok"]:
        reasons.append(
            f"LLM escalation unavailable ({llm_out['degradation_reason']}); "
            f"keeping borderline verdict without guessing. {_RED_FLAG_DISCLAIMER}"
        )
        return QRResult(
            decoded=True,
            is_upi=True,
            raw_payload=payload,
            pa=pa,
            pn=pn,
            am=am,
            amount_inr=amount_inr,
            decode_method=decode_method,
            attempts=attempts,
            claimed_brand=claimed_brand,
            normalised_payee=match_info["normalised_payee"],
            normalised_brand=match_info["normalised_brand"],
            fuzzy_score=score,
            mismatch=None,
            verdict="borderline",
            red_flag=False,
            llm_used=False,
            llm_model=llm_out.get("llm_model"),
            degraded=True,
            degradation_reason=llm_out["degradation_reason"],
            confidence=0.4,
            reasons=reasons,
            is_recommendation=True,
        )

    llm_verdict = llm_out["verdict"]
    if llm_verdict == "match":
        mismatch_val: Optional[bool] = False
        red_flag_val = False
        suffix = "LLM borderline review recommended match; still verify recipient identity manually."
    elif llm_verdict == "mismatch":
        mismatch_val = True
        red_flag_val = True
        suffix = _RED_FLAG_DISCLAIMER
    else:
        mismatch_val = None
        red_flag_val = False
        suffix = f"Borderline verdict retained after LLM review. {_RED_FLAG_DISCLAIMER}"

    reasons.append(f"LLM borderline review ({llm_out.get('llm_model') or 'unknown'}): {llm_out['reason']} {suffix}")

    return QRResult(
        decoded=True,
        is_upi=True,
        raw_payload=payload,
        pa=pa,
        pn=pn,
        am=am,
        amount_inr=amount_inr,
        decode_method=decode_method,
        attempts=attempts,
        claimed_brand=claimed_brand,
        normalised_payee=match_info["normalised_payee"],
        normalised_brand=match_info["normalised_brand"],
        fuzzy_score=score,
        mismatch=mismatch_val,
        verdict=llm_verdict,
        red_flag=red_flag_val,
        llm_used=True,
        llm_model=llm_out.get("llm_model"),
        degraded=bool(llm_out.get("degraded", False)),
        degradation_reason=llm_out.get("degradation_reason"),
        confidence=llm_out["confidence"],
        reasons=reasons,
        is_recommendation=True,
    )


def decode_qr(
    image_path: str,
    claimed_brand: Optional[str] = None,
) -> Dict[str, Any]:
    """Backward-compatible wrapper returning real bool/None `mismatch` plus all QRResult fields."""
    result = decode_qr_detailed(image_path, claimed_brand=claimed_brand)
    data = result.model_dump()
    data["upi_id"] = result.pa or ""
    data["beneficiary_name"] = result.pn or ""
    # Explicitly guarantee real bool | None (never string "false").
    data["mismatch"] = result.mismatch
    return data
