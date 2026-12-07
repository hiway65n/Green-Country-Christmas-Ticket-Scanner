"""Fast, high-accuracy OCR ticket scanner tuned for Green Country Christmas tickets.

Supports perpendicular (90-degree rotated) 7-digit ticket numbers printed on the
end strip of green tickets (e.g. 0454680 -> 0-45-46-80) as well as horizontal
dashed numbers (0-32-80-46) and multi-ticket fans.
"""

from __future__ import annotations

import base64
import io
import os
import re
import time
from typing import Any

# Avoid OpenMP thread contention across Tesseract subprocess calls on small CPUs
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

from PIL import Image, ImageOps

from .ticket_utils import format_ticket_digits

try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore
    import pytesseract  # type: ignore
    from pytesseract import Output  # type: ignore

    _OCR_LIBS_IMPORTED = True
except ImportError:
    cv2 = None
    np = None
    pytesseract = None
    Output = None
    _OCR_LIBS_IMPORTED = False


TICKET_REGEXES = [
    re.compile(r"(\d)[-.\s_]{1,2}(\d{2})[-.\s_]{1,2}(\d{2})[-.\s_]{1,2}(\d{2})"),
    re.compile(r"\b(0\d{6})\b"),
]

# Common OCR misreads inside numeric/dashed ticket tokens
CHAR_FIX_MAP = str.maketrans({
    "O": "0",
    "o": "0",
    "Q": "0",
    "D": "0",
    "I": "1",
    "l": "1",
    "|": "1",
    "!": "1",
    "S": "5",
    "s": "5",
    "B": "8",
    "Z": "2",
    "z": "2",
    "—": "-",
    "–": "-",
    "~": "-",
})

STRIP_PAD = 28


def is_ocr_available() -> bool:
    """Return True if OpenCV, pytesseract, and the tesseract binary are available."""
    if not _OCR_LIBS_IMPORTED:
        return False
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def fix_ocr_numeric_token(text: str) -> str:
    """Fix common OCR character confusions in tokens that look numeric/dashed."""
    return text.translate(CHAR_FIX_MAP)


def extract_ticket_candidates_from_line(line_text: str) -> list[tuple[str, str]]:
    """Extract (7-digit canonical, X-XX-XX-XX formatted) candidates from an OCR text line."""
    if not line_text:
        return []
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()

    for variant in (line_text, fix_ocr_numeric_token(line_text)):
        for regex in TICKET_REGEXES:
            for match in regex.finditer(variant):
                digits = "".join(re.sub(r"\D", "", g) for g in match.groups())
                if len(digits) == 7 and digits not in seen:
                    seen.add(digits)
                    candidates.append((digits, format_ticket_digits(digits)))
    return candidates


def _crop_base64(rgb_img: Any, bbox: tuple[int, int, int, int]) -> str:
    h, w = rgb_img.shape[:2]
    x1, y1, x2, y2 = bbox
    pad_x = max(16, int((x2 - x1) * 0.2))
    pad_y = max(12, int((y2 - y1) * 0.45))
    cx1 = max(0, x1 - pad_x)
    cy1 = max(0, y1 - pad_y)
    cx2 = min(w, x2 + pad_x)
    cy2 = min(h, y2 + pad_y)
    crop = rgb_img[cy1:cy2, cx1:cx2]
    if crop.size == 0:
        return ""
    pil_crop = Image.fromarray(crop)
    buf = io.BytesIO()
    pil_crop.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _extract_from_ocr_data(
    processed_img: Any,
    rgb_img: Any,
    psm: int,
    whitelist_digits: bool = False,
    pad_offset: int = 0,
    scale_factor: float = 1.0,
    crop_origin: tuple[int, int] = (0, 0),
    oem: int = 1,
) -> list[dict[str, Any]]:
    config = f"--oem {oem} --psm {psm}"
    if whitelist_digits:
        config += " -c tessedit_char_whitelist=0123456789-"

    data = pytesseract.image_to_data(processed_img, config=config, output_type=Output.DICT)

    lines: dict[tuple[int, int, int], list[dict[str, Any]]] = {}
    n_boxes = len(data.get("text", []))
    for i in range(n_boxes):
        word = (data["text"][i] or "").strip()
        if not word:
            continue
        conf = float(data["conf"][i]) if str(data["conf"][i]) != "-1" else -1.0
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append({
            "text": word,
            "conf": conf,
            "x": int(data["left"][i]),
            "y": int(data["top"][i]),
            "w": int(data["width"][i]),
            "h": int(data["height"][i]),
        })

    found: list[dict[str, Any]] = []
    rh, rw = rgb_img.shape[:2]
    ox, oy = crop_origin

    for words in lines.values():
        line_str = " ".join(w["text"] for w in words)
        cands = extract_ticket_candidates_from_line(line_str)
        if not cands:
            compact_str = "".join(w["text"] for w in words)
            cands = extract_ticket_candidates_from_line(compact_str)
        if not cands:
            continue

        x1 = max(0, int((ox + min(w["x"] for w in words) - pad_offset) / scale_factor))
        y1 = max(0, int((oy + min(w["y"] for w in words) - pad_offset) / scale_factor))
        x2 = min(rw, int((ox + max(w["x"] + w["w"] for w in words) - pad_offset) / scale_factor))
        y2 = min(rh, int((oy + max(w["y"] + w["h"] for w in words) - pad_offset) / scale_factor))
        if x2 <= x1 or y2 <= y1:
            x1, y1, x2, y2 = 0, 0, rw, rh

        valid = [(w["conf"], max(1, len(w["text"]))) for w in words if w["conf"] >= 0]
        if valid:
            total_w = sum(ln for _, ln in valid)
            avg_conf = round(sum(c * ln for c, ln in valid) / total_w, 1)
        else:
            avg_conf = 55.0

        crop_b64 = _crop_base64(rgb_img, (x1, y1, x2, y2))

        for digits, formatted in cands:
            found.append({
                "digits": digits,
                "formatted": formatted,
                "confidence": avg_conf,
                "bbox": [x1, y1, x2, y2],
                "crop_base64": crop_b64,
                "raw_line": line_str,
            })
    return found


def _find_green_ticket_rois(rgb_img: Any) -> list[tuple[Any, Any]]:
    """Detect pale mint-green ticket regions and return deskewed (rgb, eroded_mask) pairs."""
    h, w = rgb_img.shape[:2]
    img_area = float(h * w)

    r = rgb_img[:, :, 0].astype(np.int16)
    g = rgb_img[:, :, 1].astype(np.int16)
    hsv = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2HSV)

    mask = (
        (g - r >= 12)
        & (hsv[:, :, 0] >= 25)
        & (hsv[:, :, 0] <= 110)
        & (hsv[:, :, 1] >= 16)
        & (hsv[:, :, 2] >= 60)
    ).astype(np.uint8) * 255

    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15)))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9)))

    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cnts = sorted(cnts, key=cv2.contourArea, reverse=True)

    rois: list[tuple[Any, Any]] = []
    for c in cnts[:6]:
        if cv2.contourArea(c) < img_area * 0.015:
            continue
        rect = cv2.minAreaRect(c)
        (cx, cy), (rw, rh), angle = rect
        if rw < 30 or rh < 30:
            continue

        # Build eroded contour mask to strip perforated edge notches and background bleed
        c_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.drawContours(c_mask, [c], -1, 255, thickness=-1)
        erode_k = max(5, int(min(rw, rh) * 0.025))
        if erode_k % 2 == 0:
            erode_k += 1
        eroded = cv2.erode(
            c_mask,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (erode_k, erode_k)),
        )
        if np.count_nonzero(eroded) > 200:
            c_mask = eroded

        # Orient long edge horizontally
        if rw < rh:
            rw, rh = rh, rw
            angle += 90.0

        # Lossless fast paths for axis-aligned or 90-degree tickets
        if abs(angle) <= 2.5:
            bx, by, bw, bh = cv2.boundingRect(c)
            crop = rgb_img[by : by + bh, bx : bx + bw]
            crop_m = c_mask[by : by + bh, bx : bx + bw]
        elif abs(abs(angle) - 90.0) <= 2.5:
            bx, by, bw, bh = cv2.boundingRect(c)
            crop = rgb_img[by : by + bh, bx : bx + bw]
            crop_m = c_mask[by : by + bh, bx : bx + bw]
            if crop.shape[0] > crop.shape[1]:
                crop = cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE)
                crop_m = cv2.rotate(crop_m, cv2.ROTATE_90_CLOCKWISE)
        else:
            rot_mat = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
            warped = cv2.warpAffine(
                rgb_img,
                rot_mat,
                (w, h),
                flags=cv2.INTER_LINEAR,
                borderValue=(255, 255, 255),
            )
            warped_m = cv2.warpAffine(
                c_mask,
                rot_mat,
                (w, h),
                flags=cv2.INTER_NEAREST,
                borderValue=0,
            )
            pad = 6
            x1 = max(0, int(cx - rw / 2) - pad)
            y1 = max(0, int(cy - rh / 2) - pad)
            x2 = min(w, int(cx + rw / 2) + pad)
            y2 = min(h, int(cy + rh / 2) + pad)
            crop = warped[y1:y2, x1:x2]
            crop_m = warped_m[y1:y2, x1:x2]

        if crop.size > 0 and crop.shape[0] >= 30 and crop.shape[1] >= 30:
            rois.append((crop, crop_m))

    return rois


def _clean_digit_components(binary_img: Any) -> tuple[Any, tuple[int, int, int, int]] | None:
    """Keep digit-sized dark blobs, discard box borders/edge notches/specks, and crop tightly."""
    bh, bw = binary_img.shape[:2]
    inv = 255 - binary_img
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)

    min_area = max(12, int(bh * bh * 0.0008))
    kept_mask = np.zeros_like(inv)
    digit_like = 0
    ux1, uy1, ux2, uy2 = bw, bh, 0, 0

    for idx in range(1, num_labels):
        x = int(stats[idx, cv2.CC_STAT_LEFT])
        y = int(stats[idx, cv2.CC_STAT_TOP])
        cw = int(stats[idx, cv2.CC_STAT_WIDTH])
        ch = int(stats[idx, cv2.CC_STAT_HEIGHT])
        area = int(stats[idx, cv2.CC_STAT_AREA])

        if area < min_area:
            continue
        # Reject full-width horizontal lines or tall full-height vertical lines
        if cw > bw * 0.45 or ch > bh * 0.88:
            continue
        if cw > bh * 1.4 and ch < bh * 0.15:
            continue
        if ch > bh * 0.75 and cw < 10:
            continue

        kept_mask[labels == idx] = 255
        if ch >= bh * 0.14 and cw >= 4:
            digit_like += 1
        ux1 = min(ux1, x)
        uy1 = min(uy1, y)
        ux2 = max(ux2, x + cw)
        uy2 = max(uy2, y + ch)

    if digit_like < 4 or ux2 <= ux1 or uy2 <= uy1:
        return None

    cropped_inv = kept_mask[uy1:uy2, ux1:ux2]
    cleaned = 255 - cropped_inv
    padded = cv2.copyMakeBorder(
        cleaned,
        STRIP_PAD,
        STRIP_PAD,
        STRIP_PAD,
        STRIP_PAD,
        cv2.BORDER_CONSTANT,
        value=255,
    )
    return padded, (ux1, uy1, ux2, uy2)


def _prepare_clean_digit_strips(
    upright_rgb: Any,
    upright_mask: Any,
) -> tuple[list[tuple[str, Any, tuple[int, int, int, int]]], float]:
    """Shadow-normalize an upright end strip and produce cleaned Otsu + fixed binaries."""
    sh = upright_rgb.shape[0]
    scale = 2.0 if sh < 140 else 1.0
    if scale > 1.0:
        work_rgb = cv2.resize(upright_rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        work_mask = cv2.resize(upright_mask, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    else:
        work_rgb = upright_rgb
        work_mask = upright_mask

    green = work_rgb[:, :, 1]
    k = max(31, (min(green.shape[0], green.shape[1]) // 3) | 1)
    bg = cv2.GaussianBlur(green, (k, k), 0)
    norm = cv2.divide(green, np.maximum(bg, 1), scale=255)

    # Erase exterior background/notches outside eroded ticket interior mask
    if work_mask.shape == norm.shape and np.count_nonzero(work_mask) > 100:
        norm = np.where(work_mask > 0, norm, 255).astype(np.uint8)

    _, otsu = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    _, fixed = cv2.threshold(norm, 205, 255, cv2.THRESH_BINARY)

    prepared: list[tuple[str, Any, tuple[int, int, int, int]]] = []
    for name, binary in (("otsu", otsu), ("fixed", fixed)):
        res = _clean_digit_components(binary)
        if res is not None:
            padded_img, union_box = res
            prepared.append((name, padded_img, union_box))
    return prepared, scale


def _preprocess_green_clahe_otsu(rgb_img: Any) -> Any:
    green = rgb_img[:, :, 1]
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enhanced = clahe.apply(green)
    blurred = cv2.GaussianBlur(enhanced, (3, 3), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return thresh


def _preprocess_adaptive_gray(rgb_img: Any) -> Any:
    gray = cv2.cvtColor(rgb_img, cv2.COLOR_RGB2GRAY)
    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    return cv2.adaptiveThreshold(
        blurred, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
    )


def _scan_ticket_roi(
    ticket_rgb: Any,
    ticket_mask: Any,
    fast_mode: bool = False,
) -> list[dict[str, Any]]:
    """Scan a single deskewed ticket ROI for perpendicular strip numbers or horizontal numbers."""
    th, tw = ticket_rgb.shape[:2]
    votes: dict[str, int] = {}
    best_by_digits: dict[str, dict[str, Any]] = {}

    def _record(hits: list[dict[str, Any]]) -> bool:
        for h in hits:
            d = h["digits"]
            votes[d] = votes.get(d, 0) + 1
            prev = best_by_digits.get(d)
            if prev is None or h["confidence"] > prev["confidence"]:
                best_by_digits[d] = h
            if votes[d] >= 2:
                best_by_digits[d]["confidence"] = min(
                    99.0, round(best_by_digits[d]["confidence"] + 10.0, 1)
                )
                return True
        return False

    # 1. End strips (right 27% and left 27%), rotated 90° CCW & CW
    strips = [
        (ticket_rgb[:, int(tw * 0.73) :], ticket_mask[:, int(tw * 0.73) :]),
        (ticket_rgb[:, : int(tw * 0.27)], ticket_mask[:, : int(tw * 0.27)]),
    ]

    for raw_strip, raw_mask in strips:
        if raw_strip.size == 0 or raw_strip.shape[1] < 12:
            continue
        for rot_code in (cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE):
            upright = cv2.rotate(raw_strip, rot_code)
            upright_m = cv2.rotate(raw_mask, rot_code)
            prepared, scale = _prepare_clean_digit_strips(upright, upright_m)
            if not prepared:
                continue

            # Pass A: Otsu PSM 7 (fastest & usually 90%+ confidence)
            otsu_entry = next((p for p in prepared if p[0] == "otsu"), prepared[0])
            hits = _extract_from_ocr_data(
                otsu_entry[1],
                upright,
                psm=7,
                whitelist_digits=True,
                pad_offset=STRIP_PAD,
                scale_factor=scale,
                crop_origin=(otsu_entry[2][0], otsu_entry[2][1]),
            )
            agreed = _record(hits)
            if agreed or any(h["confidence"] >= 82.0 for h in hits):
                return list(best_by_digits.values())

            # Pass B: Fixed threshold PSM 7 + Otsu PSM 6 for agreement voting
            fixed_entry = next((p for p in prepared if p[0] == "fixed"), None)
            if fixed_entry is not None:
                hits_f = _extract_from_ocr_data(
                    fixed_entry[1],
                    upright,
                    psm=7,
                    whitelist_digits=True,
                    pad_offset=STRIP_PAD,
                    scale_factor=scale,
                    crop_origin=(fixed_entry[2][0], fixed_entry[2][1]),
                )
                if _record(hits_f):
                    return list(best_by_digits.values())

            hits_6 = _extract_from_ocr_data(
                otsu_entry[1],
                upright,
                psm=6,
                whitelist_digits=True,
                pad_offset=STRIP_PAD,
                scale_factor=scale,
                crop_origin=(otsu_entry[2][0], otsu_entry[2][1]),
            )
            if _record(hits_6):
                return list(best_by_digits.values())

            if best_by_digits:
                # Found candidate on this upright orientation; no need to test opposite 180° flip
                break

    if best_by_digits:
        return list(best_by_digits.values())

    # 2. Wide multi-ticket roll strip or non-fast fallback: rotate full ROI 90° CCW & CW (PSM 11)
    if not fast_mode or (tw / max(1, th)) > 2.6:
        for rot_code in (cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE):
            rot_rgb = cv2.rotate(ticket_rgb, rot_code)
            adap = _preprocess_adaptive_gray(rot_rgb)
            _record(_extract_from_ocr_data(adap, rot_rgb, psm=11, whitelist_digits=True))
        if best_by_digits:
            return list(best_by_digits.values())

    # 3. Horizontal fallback on the ticket ROI (e.g. horizontal printed/synthetic tickets)
    for rot_rgb in (ticket_rgb, cv2.rotate(ticket_rgb, cv2.ROTATE_180)):
        green_otsu = _preprocess_green_clahe_otsu(rot_rgb)
        _record(_extract_from_ocr_data(green_otsu, rot_rgb, psm=6))
        if best_by_digits:
            break

    return list(best_by_digits.values())


def scan_ticket_image(image_bytes: bytes, fast_mode: bool = False) -> dict[str, Any]:
    """Run green-ticket and perpendicular-strip OCR on an uploaded ticket photo."""
    t0 = time.perf_counter()
    if not is_ocr_available():
        raise RuntimeError(
            "OCR engine (OpenCV + Tesseract) is not installed in this environment. "
            "Run inside the Docker container or install tesseract-ocr, opencv-python-headless, and pytesseract."
        )

    pil_img = Image.open(io.BytesIO(image_bytes))
    pil_img = ImageOps.exif_transpose(pil_img).convert("RGB")

    max_dim = 1200 if fast_mode else 1400
    w, h = pil_img.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        pil_img = pil_img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    rgb_img = np.array(pil_img)
    best_by_digits: dict[str, dict[str, Any]] = {}

    def _merge(items: list[dict[str, Any]]) -> None:
        for item in items:
            d = item["digits"]
            prev = best_by_digits.get(d)
            if prev is None or item["confidence"] > prev["confidence"]:
                best_by_digits[d] = item

    rois = _find_green_ticket_rois(rgb_img)

    if fast_mode:
        if not rois:
            return {
                "candidates": [],
                "count": 0,
                "processing_ms": int((time.perf_counter() - t0) * 1000),
                "skipped_reason": "no_ticket",
            }
        gray_roi = cv2.cvtColor(rois[0][0], cv2.COLOR_RGB2GRAY)
        sharpness = float(cv2.Laplacian(gray_roi, cv2.CV_64F).var())
        if sharpness < 20.0:
            return {
                "candidates": [],
                "count": 0,
                "processing_ms": int((time.perf_counter() - t0) * 1000),
                "skipped_reason": "blurry",
            }

    for roi_rgb, roi_mask in rois:
        _merge(_scan_ticket_roi(roi_rgb, roi_mask, fast_mode=fast_mode))

    # Stage 3: Whole-image fallback only for manual/upload scans (non-green or extreme lighting)
    if not best_by_digits and not fast_mode:
        orientations = [
            rgb_img,
            cv2.rotate(rgb_img, cv2.ROTATE_90_COUNTERCLOCKWISE),
            cv2.rotate(rgb_img, cv2.ROTATE_90_CLOCKWISE),
            cv2.rotate(rgb_img, cv2.ROTATE_180),
        ]
        for idx, orient_rgb in enumerate(orientations):
            green_otsu = _preprocess_green_clahe_otsu(orient_rgb)
            adap_gray = _preprocess_adaptive_gray(orient_rgb)

            if idx == 0:
                _merge(_extract_from_ocr_data(green_otsu, orient_rgb, psm=6))
                _merge(_extract_from_ocr_data(adap_gray, orient_rgb, psm=6))

            _merge(_extract_from_ocr_data(adap_gray, orient_rgb, psm=11, whitelist_digits=True))
            if any(c["confidence"] >= 70.0 for c in best_by_digits.values()):
                break

    candidates = sorted(
        best_by_digits.values(),
        key=lambda c: (-c["confidence"], c["digits"]),
    )
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    return {
        "candidates": candidates,
        "count": len(candidates),
        "processing_ms": elapsed_ms,
        "skipped_reason": None,
    }
