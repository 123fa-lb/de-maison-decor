"""Shared photographic finishing guidance and conservative pixel cleanup."""

from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from backend.services import memory_guard


FINISHING = (
    "Re-light the real product as a professional photograph. Correct uneven exposure, lighting colour casts, "
    "harsh glare and background spill from the reference, while preserving the product's real colour and normal "
    "highlights and shadows. Remove temporary dust, lint, fingerprints, smudges, isolated camera artifacts and "
    "small superficial hairline scratches on otherwise intact surfaces. "
    "Match the surface to what is visible in the references, including grain, weave, glaze, patina, stitchwork "
    "and markings. Use light and contrast appropriate to its sheen and transparency. Preserve structural wear "
    "and marks that may be part of the material. Never blur away texture, repaint, invent missing detail, or "
    "make one finish resemble a different material."
)

STUDIO_BACKDROP = (
    "Use a seamless pure white studio background with only a soft, faint contact shadow. Remove the reference room "
    "and staging completely, including furniture, corners, counter edges, packaging and loose demonstration props. "
    "Keep items shown for sale, including parts that belong to the product or set."
)


def clean_incidental_specks(image, alpha=None, *, minor_scratches=False):
    """Replace sparse, tiny outliers on flat pixels. Leave contours, texture and larger marks alone."""
    import cv2

    if min(image.size) < 96:
        return image, 0
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    radius = 3 if max(image.size) <= 1600 else 4
    window = 2 * radius + 1
    median = cv2.medianBlur(gray, window)
    neighbourhood = cv2.getStructuringElement(cv2.MORPH_RECT, (window + 2, window + 2))
    flat = cv2.dilate(median, neighbourhood) - cv2.erode(median, neighbourhood) <= 8
    suspects = (cv2.absdiff(gray, median) >= 26) & flat
    if alpha is not None:
        interior = cv2.erode(np.asarray(alpha), neighbourhood) >= 250
        suspects &= interior
    suspects[:window, :] = suspects[-window:, :] = False
    suspects[:, :window] = suspects[:, -window:] = False
    if not suspects.any():
        return image, 0

    _, labels, stats, _ = cv2.connectedComponentsWithStats(suspects.astype(np.uint8), connectivity=8)
    widths, heights, areas = (stats[:, i] for i in (cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT, cv2.CC_STAT_AREA))
    fixable = (widths <= 2 * radius) & (heights <= 2 * radius) & (areas <= radius * radius)
    if minor_scratches:
        length = np.maximum(widths, heights)
        # Limit scratch retouching to short highlights across an otherwise flat surface.
        bright = np.bincount(labels[suspects], weights=(gray[suspects] > median[suspects]), minlength=len(stats))
        fixable |= ((length > 2 * radius) & (length <= 5 * radius)
                    & (areas >= length) & (areas <= 2 * length) & (bright >= areas))
    fixable[0] = False
    count = int(fixable.sum())
    if not 1 <= count <= 12:
        return image, 0

    replace = fixable[labels]
    cleaned = rgb.copy()
    cleaned[replace] = cv2.medianBlur(rgb, window)[replace]
    result = Image.fromarray(cleaned)
    if alpha is not None:
        result.putalpha(alpha)
    return result, count


def polish_jpeg(data, *, reframe=None):
    """Apply the same finishing before review on both the first result and a corrective retry."""
    with memory_guard.heavy_section("photo-finishing"):
        with Image.open(BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        finished, removed = clean_incidental_specks(image, minor_scratches=True)
        reframed = reframe(finished) if reframe is not None else None
        if reframed is None and not removed:
            return data
        output = BytesIO()
        (finished if reframed is None else reframed).save(output, "JPEG", quality=96, subsampling=0)
        return output.getvalue()
