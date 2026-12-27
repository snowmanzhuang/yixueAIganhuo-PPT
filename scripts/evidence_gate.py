"""Validate source provenance and planned and measured image rectangles."""

from pathlib import Path
from functools import lru_cache
from hashlib import sha256
import math


def digest(path):
    with Path(path).open("rb") as f:
        h = sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


@lru_cache(maxsize=32)
def pdf_pages(source):
    import fitz

    with fitz.open(source) as doc:
        return len(doc)


def check_boxes(boxes, size):
    width, height = size
    for i, (x, y, r, b) in enumerate(boxes):
        if not (0 <= x < r <= width and 0 <= y < b <= height):
            raise ValueError(f"Invalid or out-of-bounds evidence box {i + 1}")
        if any(x < u and y < v and r > l and b > t for l, t, u, v in boxes[:i]):
            raise ValueError(f"Overlapping evidence box {i + 1}")


def review(slide):
    review = slide.get("evidence_review") or {}
    figures = slide.get("asset_bindings", [])
    for key in ("reason", "alternatives"):
        if not review.get(key) or not str(review[key]).strip():
            raise ValueError(
                f"Slide {slide['slide_number']}: missing evidence_review.{key}"
            )
    if not isinstance(review.get("required"), bool):
        raise ValueError("evidence_review.required must be true or false")
    if not figures:
        if (
            review["required"]
            or slide.get("evidence_required")
            or slide.get("assets", {}).get("required")
            or slide.get("asset_binding")
        ):
            raise ValueError(
                "Required evidence missing. Supply asset_bindings, never generate a substitute."
            )
        return
    if not str(slide.get("footer_citation") or "").strip():
        raise ValueError("Evidence requires a visible citation")
    from PIL import Image

    regions = []
    for f in figures:
        for key in ("path", "citation", "locator", "bbox_pct"):
            if not f.get(key):
                raise ValueError("Missing evidence field " + key)
        if f.get("source_pdf"):
            page = f.get("source_page")
            if not isinstance(page, int) or not 1 <= page <= pdf_pages(f["source_pdf"]):
                raise ValueError("Invalid or missing source PDF page")
        elif not (f.get("source_file") and Path(f["source_file"]).is_file()):
            raise ValueError(
                "Supply source_pdf + source_page or source_file for non-PDF material"
            )
        x, y, w, h = map(float, f["bbox_pct"])
        if w <= 0 or h <= 0 or not all(map(math.isfinite, (x, y, w, h))):
            raise ValueError("Invalid figure dimensions")
        regions.append((x, y, x + w, y + h))
        with Image.open(f["path"]) as img:
            ratio = img.width / img.height
            img.verify()
        fit = ratio / (16 * w / (9 * h))
        if min(fit, 1 / fit) < 0.75:
            raise ValueError(
                "Over 25% unused space inside figure frame. Fit to the source aspect ratio."
            )
    check_boxes(regions, (100, 100))
