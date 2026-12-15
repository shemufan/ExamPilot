"""Use native PDF text where possible and run local OCR for scans."""

import logging
from functools import cache
from pathlib import Path
from threading import Lock
from unicodedata import category

import numpy as np
import pymupdf

logger = logging.getLogger(__name__)
_inference_lock = Lock()


@cache
def _engine():
    import rapidocr

    # Explicit wheel paths prevent a model download during an upload. The ONNX
    # recognition model also contains its own character dictionary.
    models = Path(rapidocr.__file__).parent / "models"
    return rapidocr.RapidOCR(
        params={
            "Det.model_path": str(models / "PP-OCRv6_det_small.onnx"),
            "Rec.model_path": str(models / "PP-OCRv6_rec_small.onnx"),
            "Cls.model_path": str(models / "ch_ppocr_mobile_v2.0_cls_mobile.onnx"),
            "Det.limit_type": "max",
            "Det.limit_side_len": 1440,
            "Global.max_side_len": 2200,
            "Global.log_level": "error",
            "EngineConfig.onnxruntime.intra_op_num_threads": 4,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )


def _damaged(text: str) -> bool:
    glyphs = "".join(text.split())
    if not glyphs:
        return True
    bad = sum(c == "\ufffd" or category(c) in {"Co", "Cc", "Cs"} for c in glyphs)
    return bad > 0 and bad * 20 >= len(glyphs)


def _possible_scan(page: pymupdf.Page, text: str) -> bool:
    # Some scans only expose a page number or running header to get_text().
    if len("".join(text.split())) >= 100:
        return False
    area = page.rect.get_area()
    try:
        return any(
            pymupdf.Rect(info["bbox"]).get_area() >= area * 0.45 for info in page.get_image_info()
        )
    except (RuntimeError, ValueError):
        return False


def _recognize(page: pymupdf.Page) -> str:
    # Bound the raster before allocating memory, including oversized slides.
    scale = min(3.5, 2200 / max(page.rect.width, page.rect.height, 1))
    with _inference_lock:
        pix = page.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False
        )
        rgb = np.frombuffer(pix.samples_mv, np.uint8).reshape(pix.height, pix.width, 3)
        result = _engine()(np.ascontiguousarray(rgb[:, :, ::-1]))
        return "\n".join(result.txts or ()).replace("\x00", "").strip()


def extract_page_text(page: pymupdf.Page) -> str:
    try:
        native = page.get_text(sort=True).strip()
    except (RuntimeError, ValueError):
        native = ""
    damaged = _damaged(native)
    native = native.replace("\x00", "").strip()
    if not damaged and not _possible_scan(page, native):
        return native

    try:
        recognized = _recognize(page)
    except Exception as exc:
        # Do not log the page content or paths. Keep the previous fallback
        # available if inference fails on one unusual page.
        logger.warning("page_ocr_failed error_type=%s", type(exc).__name__)
        try:
            layer = page.get_textpage_ocr(language="chi_sim+eng", dpi=160, full=True)
            recognized = page.get_text(textpage=layer, sort=True).replace("\x00", "").strip()
        except (RuntimeError, ValueError):
            recognized = ""

    if _damaged(recognized):
        return "" if damaged else native
    if not damaged and len(recognized) <= len(native):
        return native
    return recognized
