# DEMAISON_WHITE_VIEWS_V5
"""
White-background product views: four meaningfully different angles, hybrid local / Gemini.

  Angle 1  FRONT / PRIMARY HERO   the main product-facing view, entire product or set, centred
  Angle 2  THREE-QUARTER          about 45 degrees, front and side together, true depth
  Angle 3  SIDE / PROFILE         thickness, depth, structure or handle design
  Angle 4  TOP / OVERHEAD         top-down (utensils, bowls, trays, plates, sets); for products where overhead is
                                  unsuitable, a meaningful elevated rear / high alternate angle instead

The uploaded view is cleaned locally from original pixels when its cut-out is reliable.
Gemini generates views that are absent from the reference photos.
"""

from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from backend.services.photo_finish import FINISHING, clean_incidental_specks

CANVAS = 2000
FILL = 0.80                     # longest product side as a fraction of the canvas
MAX_UPSCALE = 1.6               # never enlarge the photo more than this (quality)

ANGLES = {
    1: ("FRONT / PRIMARY HERO VIEW",
        "the main product-facing view at about eye level, exactly like a premium marketplace hero shot: the entire "
        "product or complete set visible, centred, natural proportions"),
    2: ("THREE-QUARTER VIEW",
        "the camera moved about 45 degrees around the product so the front and one side are visible together, with "
        "realistic depth and perspective (for a flat set: a 45-degree elevated diagonal view)"),
    3: ("SIDE / PROFILE VIEW",
        "a true side profile (camera rotated about 90 degrees from the front) that shows the product's thickness, "
        "depth, structure or handle design; for flat items a low side angle that shows their thickness and curvature"),
    4: ("TOP / OVERHEAD VIEW",
        "a top-down overhead view looking straight down, ideal for utensils, bowls, trays, plates and sets; if an "
        "overhead view would not show this product meaningfully (for example a tall closed object), use a high "
        "elevated rear or alternate angle instead"),
}
_NAMES = {1: ("front",), 2: ("three-quarter", "three quarter", "threequarter", "45", "angle", "angled"),
          3: ("side", "profile"), 4: ("top", "overhead", "above")}


def angle_for_variation(variation):
    try:
        v = int(variation)
    except (TypeError, ValueError):
        v = 1
    return v if v in ANGLES else 1


def has_uploaded_view(variation, angle_source):
    source = str(angle_source or "").strip().lower()
    return source == "named" or (angle_for_variation(variation) == 1 and source == "primary")


def build_white_prompt(variation, identity="", note="", *, reference_angle=0):
    """ONE authoritative prompt for a Gemini white-background view."""
    title, pose = ANGLES[angle_for_variation(variation)]
    sections = [
        "You are a professional e-commerce product photographer. Produce ONE premium, photorealistic, square 1:1 "
        "catalogue photograph of the real product(s) in the attached photographs on a pure white (#FFFFFF) seamless "
        "background.",
        f"REQUIRED CAMERA VIEW - ANGLE {angle_for_variation(variation)}: {title}.",
        "COMPOSITION\n- The entire product or complete set is visible, centred, comfortably large (about 75-85% of "
        "the frame) with a clear safety margin; nothing cropped.\n- Pure #FFFFFF background, no props, no text, no "
        "border; a subtle natural contact shadow only. Soft, even studio lighting; true-to-life colours and finish.",
    ]
    viewpoint = f"The first reference is a {ANGLES[reference_angle][0].lower()}." if reference_angle in ANGLES else ""
    sections.insert(2, " ".join(part for part in [
        pose[0].upper() + pose[1:] + ".", viewpoint,
        "Render a distinct camera position showing the requested perspective and depth.",
        "For a single reference, use it as the product identity and make the new view visibly distinct from it.",
        "When an unlabelled reference already matches the target, use a distinct nearby camera position.",
        "Show the angle through changed visible surfaces, depth and foreshortening, even on a round product. "
        "Do not rotate, flip, or warp the reference photo to imitate a new angle.",
    ] if part))
    if identity:
        sections.append(identity)
    sections.append("PARTS AND UNSEEN SURFACES\n- Inspect every visible part before rendering, including its outline, "
                    "placement, and attachment. Keep handles, caps, supports, hardware and decorations exactly as "
                    "photographed. Never replace them with a more typical design for this product type. Only the "
                    "camera moves. Keep unseen surfaces plain and consistent with the photo; never invent markings, "
                    "logos, engravings, joints or parts to make an angle look different.")
    sections.append("SURFACE FINISH\n" + FINISHING)
    cleaned = " ".join(str(note or "").split())[:400]
    if cleaned:
        sections.append("SELLER NOTES (facts only, never shown as text): " + cleaned)
    return "\n\n".join(sections)


def _mask_report(alpha):
    m = alpha >= 128
    h, w = m.shape
    area = float(m.mean())
    if not m.any():
        return {"area": 0.0, "touches_edge": False}
    ys, xs = np.nonzero(m)
    margin = max(2, int(0.004 * max(h, w)))
    touches = bool(xs.min() < margin or ys.min() < margin or xs.max() >= w - margin or ys.max() >= h - margin)
    return {"area": round(area, 4), "touches_edge": touches, "box": (int(xs.min()), int(ys.min()),
                                                                     int(xs.max()) + 1, int(ys.max()) + 1)}


def local_white(image_bytes, segmenter=None):
    """
    -> (JPEG bytes, report) of the uploaded photo's product on pure white, or (None, report) when the local
    cut-out is not reliable enough. Original product pixels are preserved.
    """
    from backend.services import dimension_local as dl
    report = {"mode": "local", "reliable": False}
    with Image.open(BytesIO(image_bytes)) as src:
        if src.width * src.height > 50_000_000:
            report["reason"] = "image too large"
            return None, report
        from backend.services.memory_guard import draft
        image = ImageOps.exif_transpose(draft(src, CANVAS, always=True))
        image = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
    image.thumbnail((CANVAS, CANVAS), Image.Resampling.LANCZOS)
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 255:
        rgba, method = image, "uploaded-alpha"
    else:
        try:
            rgba, method = dl.cutout(image.convert("RGB"), segmenter)
        except Exception as exc:
            report["reason"] = f"cut-out unavailable ({type(exc).__name__})"
            return None, report
    report["method"] = method
    alpha = np.asarray(rgba.getchannel("A"))
    rep = _mask_report(alpha)
    report.update(rep)
    if not (0.02 <= rep["area"] <= 0.85):
        report["reason"] = f"product area {rep['area']:.0%} outside the reliable range"
        return None, report
    if rep["touches_edge"]:
        report["reason"] = "the product touches the photo edge (it may be cropped)"
        return None, report
    x0, y0, x1, y1 = rep["box"]
    pad = max(4, int(0.01 * max(image.size)))
    box = (max(0, x0 - pad), max(0, y0 - pad), min(image.width, x1 + pad), min(image.height, y1 + pad))
    cut = rgba.crop(box)
    cut, removed = clean_incidental_specks(cut, cut.getchannel("A"))
    del rgba, alpha
    bw, bh = x1 - x0, y1 - y0
    scale = min(FILL * CANVAS / max(bw, bh), MAX_UPSCALE)
    nw, nh = max(1, round(cut.width * scale)), max(1, round(cut.height * scale))
    cut = cut.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (CANVAS, CANVAS), (255, 255, 255))
    ox, oy = (CANVAS - nw) // 2, (CANVAS - nh) // 2
    # subtle soft shadow: the product silhouette, offset slightly down, blurred, very light
    a = cut.getchannel("A")
    shadow_alpha = a.filter(ImageFilter.GaussianBlur(max(6, int(0.012 * CANVAS)))).point(lambda v: int(v * 0.14))
    shadow = Image.new("RGB", (nw, nh), (60, 60, 60))
    canvas.paste(shadow, (ox, oy + max(4, int(0.006 * CANVAS))), shadow_alpha)
    canvas.paste(cut.convert("RGB"), (ox, oy), a)
    report.update(reliable=True, scale=round(scale, 3), fill=round(max(nw, nh) / CANVAS, 3), specks_cleaned=removed)
    buf = BytesIO()
    canvas.save(buf, "JPEG", quality=95, subsampling=0)
    return buf.getvalue(), report


def finish_generated(image):
    """Fit the complete generated frame on a square canvas without cropping or upscaling."""
    size = min(max(image.size), CANVAS)
    return ImageOps.pad(image, (size, size), method=Image.Resampling.LANCZOS, color="white")
