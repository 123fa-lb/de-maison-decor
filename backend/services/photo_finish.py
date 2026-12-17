"""Conservative photographic cleanup for White Background and Close-up images."""

from io import BytesIO

import numpy as np
from PIL import Image, ImageOps

from backend.services import memory_guard


FINISHING = (
    "Clean incidental dust, lint, fingerprints, smudges and isolated photographic specks on the product and backdrop. "
    "Use even studio lighting and control glare while keeping real highlights and shadow detail. Preserve actual "
    "grain, patina, glaze, stitching, engravings, markings, colour and manufacturing details. Keep visible damage "
    "and intentional marks. Never blur, polish away texture, repaint, or change the material."
)

STUDIO_BACKDROP = (
    "Use a seamless pure white studio background with only a soft, faint contact shadow. Remove the reference room "
    "and staging completely, including furniture, corners, counter edges, packaging and loose demonstration props. "
    "Keep items shown for sale, including parts that belong to the product or set."
)


def clean_incidental_specks(image, alpha=None):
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
    small = (widths <= 2 * radius) & (heights <= 2 * radius) & (areas <= radius * radius)
    small[0] = False
    count = int(small.sum())
    if not 1 <= count <= 12:
        return image, 0

    replace = small[labels]
    cleaned = rgb.copy()
    cleaned[replace] = cv2.medianBlur(rgb, window)[replace]
    result = Image.fromarray(cleaned)
    if alpha is not None:
        result.putalpha(alpha)
    return result, count


def polish_jpeg(data):
    """Apply the same finishing before review on both the first result and a corrective retry."""
    with memory_guard.heavy_section("photo-finishing"):
        with Image.open(BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        finished, removed = clean_incidental_specks(image)
        if not removed:
            return data
        output = BytesIO()
        finished.save(output, "JPEG", quality=96, subsampling=0)
        return output.getvalue()
