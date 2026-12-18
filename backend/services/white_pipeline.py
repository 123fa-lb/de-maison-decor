"""White Background: up to four listing images per SKU, with zero Gemini calls.

  View 1   the hero: the client's own photo, cleaned and squared up on pure white.
  View 2   a second uploaded photo when it really shows another side (otherwise the next camera view).
  View 3-4 genuine new camera positions (three-quarter, side, high angle) made by the self-hosted renderer
           from the real photo. Never a crop, zoom, mirror or rotation of the same picture.

Everything on Render is light local image processing. The only heavy work (camera views and, for cluttered
photos, the high-quality cut-out) runs on the renderer on your own PC or GPU server.

Marketplace rules applied (sources in docs/WHITE_BACKGROUND.md): pure white #FFFFFF, the whole product,
product filling ~85% of the frame (Amazon main image; inside Google's 75-90% advice), 2000 x 2000 px (above
Google's 1500 px recommendation and Amazon's zoom minimum), no text, props, borders or watermarks.
"""

from dataclasses import dataclass, field
from io import BytesIO

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from backend.services import client_messages as cm
from backend.services.photo_finish import clean_incidental_specks

CANVAS = 2000
FILL = 0.85
WHITE_VIEW_LIMIT = 4
GENERATED_ORDER = ("three_quarter", "side", "high_angle")

MODE_LABELS = {
    "photo-front": "Original view",
    "photo-second": "Second uploaded view",
    "view-three-quarter": "Three-quarter view",
    "view-side": "Side view",
    "view-high-angle": "High-angle view",
}

# Client messages: one clear sentence, no technical words (checked by client_messages.is_client_safe).
MSG_INCOMPLETE = ("The product is cut off in this photo. Please upload a photo that shows the whole product "
                  "with some space around it.")
MSG_UNREADABLE = ("This photo could not be prepared automatically. Please upload a clear photo of the whole "
                  "product.")
MSG_ANGLE = {
    "three_quarter": "To add an angled view of this product, please upload a second photo taken from a front corner.",
    "side": "To add a side view of this product, please upload a second photo taken from the side.",
    "high_angle": "To add a view from above, please upload a photo of the product taken from above.",
}
MSG_UNAVAILABLE = ("Extra angles are temporarily unavailable. Please try again shortly, or upload a second photo "
                   "taken from another side.")


class WhiteFailure(Exception):
    """A White Background image cannot be made; .message is the single client-facing sentence."""

    def __init__(self, message, reason=""):
        super().__init__(reason or message)
        self.message = message
        self.reason = reason


@dataclass
class Reference:
    rgba: Image.Image                 # cleaned cut-out, cropped to the product (with a small margin)
    complete: bool
    report: dict = field(default_factory=dict)


# ----------------------------------------------------------------------------------------------------------
# Preparing a phone photo
# ----------------------------------------------------------------------------------------------------------

def _open(data):
    from backend.services.memory_guard import draft
    try:
        with Image.open(BytesIO(data)) as src:
            if src.width * src.height > 60_000_000:
                raise WhiteFailure(MSG_UNREADABLE, "image too large")
            image = ImageOps.exif_transpose(draft(src, CANVAS, always=True))
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            image = image.convert("RGBA" if has_alpha else "RGB")
    except (Image.DecompressionBombError, OSError, ValueError) as exc:
        raise WhiteFailure(MSG_UNREADABLE, type(exc).__name__) from None
    image.thumbnail((CANVAS, CANVAS), Image.Resampling.LANCZOS)
    return image


def _cutout(image, segmenter):
    """-> (RGBA, method). Busy backgrounds use the renderer's cut-out when available (kept off Render)."""
    from backend.services import dimension_local as dl
    from backend.services import view_renderer_client as vr
    if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 255:
        return image, "uploaded-transparency"
    rgb = image.convert("RGB")
    if segmenter is None and vr.configured() and not dl.light_background(rgb):
        try:
            return vr.cutout(rgb), "renderer-cutout"
        except vr.RendererUnavailable as exc:
            print(f"[MAISON WHITE] renderer cut-out unavailable: {exc}", flush=True)
    try:
        return dl.cutout(rgb, segmenter)
    except Exception as exc:
        raise WhiteFailure(MSG_UNREADABLE, f"cut-out failed ({type(exc).__name__})") from None


def _clean_mask(alpha):
    """Drop specks of background left by the cut-out; keep every real piece of a set."""
    import cv2
    a = np.asarray(alpha)
    solid = (a >= 128).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, 8)
    if count <= 1:
        return alpha, 0
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = np.zeros(count, bool)
    keep[1:] = areas >= max(0.03 * areas.max(), 0.0005 * a.size)
    removed = int((~keep[1:]).sum())
    if not removed:
        return alpha, 0
    grown = cv2.dilate(keep[labels].astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    return Image.fromarray(np.where(grown, a, 0).astype(np.uint8)), removed


def _remove_thin_debris(alpha):
    """Remove cables, strings and table edges that the cut-out glued to the product in a cluttered photo.

    Only parts far thinner than the product's own typical thickness are removed, so slim handles, stems and
    cutlery (whose thickness IS the product's typical thickness) are kept.
    """
    import cv2
    a = np.asarray(alpha)
    m = (a >= 128).astype(np.uint8)
    if m.sum() < 2000:
        return alpha, 0
    ys, xs = np.nonzero(m)
    span = max(int(ys.max() - ys.min()), int(xs.max() - xs.min())) + 1
    # Cables and table edges are a few pixels wide; real product parts (stems, handles) are far wider than
    # about 1.2% of the product's own span.
    thin_limit = max(4.0, 0.012 * span)
    k = int(np.ceil(thin_limit)) | 1
    body = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    thin = (m > 0) & ~(cv2.dilate(body, np.ones((3, 3), np.uint8)) > 0)
    if thin.sum() > 0.25 * m.sum():
        return alpha, 0  # the product itself is mostly fine wire or thin strands: leave it alone
    count, labels, stats, _ = cv2.connectedComponentsWithStats(thin.astype(np.uint8), 8)
    removed = 0
    drop = np.zeros(count, bool)
    for i in range(1, count):
        w, h, area = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT], stats[i, cv2.CC_STAT_AREA]
        length = float(np.hypot(w, h))
        if length >= 6 * k and area / max(length, 1) <= thin_limit:
            drop[i] = True
            removed += 1
    if not removed:
        return alpha, 0
    dropped = drop[labels] & (m > 0)
    # Stubs where a cable met the product: near removed debris, only the solid body stays.
    near = cv2.dilate(dropped.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    stub = (near > 0) & (body == 0) & (m > 0)
    out = np.where(dropped | stub, 0, a).astype(np.uint8)
    # Re-attach nothing that only hung on by debris: keep the main product and real separate pieces.
    out_img, _ = _clean_mask(Image.fromarray(out))
    return out_img, removed


def _touches_edge(alpha):
    m = np.asarray(alpha) >= 128
    h, w = m.shape
    k = max(2, int(0.004 * max(h, w)))
    return bool(m[:k].any() or m[-k:].any() or m[:, :k].any() or m[:, -k:].any())


def _tilt_degrees(alpha):
    """Camera tilt of an upright product, from its symmetry axis; 0 when it cannot be measured reliably."""
    m = np.asarray(alpha) >= 128
    rows = np.flatnonzero(m.any(axis=1))
    if len(rows) < 120:
        return 0.0
    left = np.array([np.flatnonzero(m[y])[0] for y in rows], float)
    right = np.array([np.flatnonzero(m[y])[-1] for y in rows], float)
    width = right - left
    keep = width >= 0.15 * width.max()
    if keep.sum() < 60:
        return 0.0
    y, mid = rows[keep].astype(float), ((left + right) / 2)[keep]
    slope, icpt = np.polyfit(y, mid, 1)
    resid = mid - (slope * y + icpt)
    # A real axis is straight: the mid-points hug the fitted line.
    if np.median(np.abs(resid)) > 0.02 * width.max():
        return 0.0
    angle = float(np.degrees(np.arctan(slope)))
    return angle if 0.7 <= abs(angle) <= 12.0 else 0.0


def _mirror_iou(alpha):
    m = np.asarray(alpha) >= 128
    ys, xs = np.nonzero(m)
    if not len(xs):
        return 0.0
    crop = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return float((crop & crop[:, ::-1]).sum() / max((crop | crop[:, ::-1]).sum(), 1))


def _straighten(rgba):
    """Undo a tilted phone. Accepted only when the product becomes more symmetric (no guessing)."""
    angle = _tilt_degrees(rgba.getchannel("A"))
    if not angle:
        return rgba, 0.0
    alpha = rgba.getchannel("A")
    small = alpha.copy()
    small.thumbnail((600, 600))
    # Refine around the axis estimate: the angle that makes the outline most symmetric.
    best, best_iou = angle, -1.0
    for cand in np.arange(angle - 2.0, angle + 2.01, 0.25):
        iou = _mirror_iou(small.rotate(-cand, resample=Image.Resampling.BILINEAR, expand=True))
        if iou > best_iou:
            best, best_iou = float(cand), iou
    if not 0.7 <= abs(best) <= 12.0:
        return rgba, 0.0
    turned = rgba.rotate(-best, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(0, 0, 0, 0))
    before, after = _mirror_iou(alpha), _mirror_iou(turned.getchannel("A"))
    # Only clearly symmetric products (lamps, vases, bottles) are levelled; asymmetric ones keep their pose.
    if (after >= 0.93 and after >= before + 0.01) or (after >= 0.88 and after >= before + 0.15):
        return turned, round(best, 2)
    return rgba, 0.0


def _even_light(rgba):
    """Remove a smooth light fall-off across the product (one side darker), keeping texture and colour."""
    import cv2
    arr = np.asarray(rgba)
    a = arr[..., 3] >= 128
    if a.sum() < 5000:
        return rgba, 0.0
    lab = cv2.cvtColor(arr[..., :3], cv2.COLOR_RGB2LAB).astype(np.float32)
    L = lab[..., 0]
    ys, xs = np.nonzero(a)
    step = max(1, int(np.sqrt(len(xs) / 40000)))
    ys, xs = ys[::step], xs[::step]
    vals = L[ys, xs]
    # Fit the fall-off on the dominant material only (similar hue), so a product made of two materials
    # (dark wood handles and bright metal bowls) is never mistaken for one material lit unevenly.
    ab = lab[ys, xs, 1:3]
    centre = np.median(ab, axis=0)
    same = np.hypot(ab[:, 0] - centre[0], ab[:, 1] - centre[1]) <= 6.0
    if same.mean() < 0.6:
        return rgba, 0.0
    lo, hi = np.percentile(vals[same], [10, 90])
    use = same & (vals >= lo) & (vals <= hi)
    if use.sum() < 500:
        return rgba, 0.0
    A = np.column_stack([xs[use], ys[use], np.ones(use.sum())]).astype(np.float64)
    coef, *_ = np.linalg.lstsq(A, vals[use], rcond=None)
    fitted = A @ coef
    resid = vals[use] - fitted
    r2 = 1.0 - float(resid.var() / max(vals[use].var(), 1e-6))
    # Mixed materials (dark handles, light bowls) are not a lighting gradient: leave them alone.
    if r2 < 0.35:
        return rgba, 0.0
    h, w = L.shape
    span = float(np.hypot(coef[0] * (xs.max() - xs.min()), coef[1] * (ys.max() - ys.min())))
    # Only a clear one-sided fall-off (more than ~6 L units across the product) is treated as uneven light.
    if span < 6.0 * 255 / 100:
        return rgba, 0.0
    gx, gy = np.meshgrid(np.arange(w), np.arange(h))
    plane = coef[0] * gx + coef[1] * gy
    plane -= float(np.mean(coef[0] * xs + coef[1] * ys))
    L2 = np.clip(L - np.clip(0.75 * plane, -26.0, 26.0), 0, 255)       # at most ~10 L units either way
    lab[..., 0] = np.where(a, L2, L)
    rgb = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB)
    out = Image.fromarray(rgb)
    out.putalpha(rgba.getchannel("A"))
    return out, round(span * 100 / 255, 1)


def prepare(data, segmenter=None):
    """Photo bytes -> Reference (cleaned, upright product cut-out). Raises WhiteFailure."""
    image = _open(data)
    rgba, method = _cutout(image, segmenter)
    rgba = rgba.convert("RGBA")
    alpha, specks = _clean_mask(rgba.getchannel("A"))
    from backend.services import dimension_local as dl
    debris = 0
    if method != "uploaded-transparency" and not dl.light_background(image.convert("RGB")):
        alpha, debris = _remove_thin_debris(alpha)
    rgba.putalpha(alpha)
    report = {"cutout": method, "background_specks_removed": specks, "thin_debris_removed": debris}
    m = np.asarray(alpha) >= 128
    area = float(m.mean())
    if area < 0.01:
        raise WhiteFailure(MSG_UNREADABLE, "no product found")
    complete = not _touches_edge(alpha) and area <= 0.9
    report["area"] = round(area, 4)
    report["complete"] = complete
    rgba, tilt = _straighten(rgba)
    report["tilt_corrected_degrees"] = tilt
    rgba, light = _even_light(rgba)
    report["uneven_light_corrected"] = light
    bbox = rgba.getchannel("A").point(lambda v: 255 if v >= 24 else 0).getbbox()
    pad = max(6, int(0.012 * max(rgba.size)))
    rgba = rgba.crop((max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                      min(rgba.width, bbox[2] + pad), min(rgba.height, bbox[3] + pad)))
    cleaned, removed = clean_incidental_specks(rgba, rgba.getchannel("A"), minor_scratches=True)
    report["dust_and_scratches_cleaned"] = removed
    return Reference(cleaned.convert("RGBA"), complete, report)


# ----------------------------------------------------------------------------------------------------------
# Comparing views (a new view must really be new)
# ----------------------------------------------------------------------------------------------------------

def _norm(rgba, size=192):
    a = np.asarray(rgba.getchannel("A")) >= 128
    ys, xs = np.nonzero(a)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    crop = rgba.crop(box)
    side = max(crop.size)
    sq = Image.new("RGBA", (side, side), (255, 255, 255, 0))
    sq.paste(crop, ((side - crop.width) // 2, (side - crop.height) // 2))
    sq = sq.resize((size, size), Image.Resampling.BILINEAR)
    arr = np.asarray(sq).astype(np.float32)
    mask = arr[..., 3] >= 128
    gray = arr[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32)
    return mask, gray


def _similarity(a, b):
    ma, ga = a
    mb, gb = b
    union = ma | mb
    iou = float((ma & mb).sum() / max(union.sum(), 1))
    both = ma & mb
    if both.sum() < 50:
        return iou, 0.0
    x, y = ga[both] - ga[both].mean(), gb[both] - gb[both].mean()
    ncc = float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-6))
    return iou, ncc


def same_picture(a_rgba, b_rgba):
    """True when b is a, or a crop/zoom/mirror/rotation of a (not a genuinely different camera view)."""
    base = _norm(a_rgba)
    candidates = [b_rgba, b_rgba.transpose(Image.Transpose.FLIP_LEFT_RIGHT)]
    for angle in (90, 180, 270):
        candidates.append(b_rgba.rotate(angle, expand=True))
    best = (0.0, 0.0)
    for cand in candidates:
        iou, ncc = _similarity(base, _norm(cand))
        if ncc > best[1]:
            best = (iou, ncc)
        if iou >= 0.95 and ncc >= 0.90:
            return True, {"iou": round(iou, 3), "ncc": round(ncc, 3)}
    return False, {"iou": round(best[0], 3), "ncc": round(best[1], 3)}


def match_colour(view, ref):
    """Keep the finish consistent across views: pull the view's average colour to the real photo's."""
    import cv2

    def stats(img):
        arr = np.asarray(img)
        m = arr[..., 3] >= 200
        lab = cv2.cvtColor(arr[..., :3], cv2.COLOR_RGB2LAB).astype(np.float32)
        return lab, m, np.median(lab[m], axis=0)

    lab_v, m_v, med_v = stats(view)
    _, _, med_r = stats(ref)
    delta = med_r - med_v
    de = float(np.linalg.norm(delta))
    if de < 4.0:
        return view, round(de, 1)
    lab_v[m_v] += np.clip(delta, -18, 18)
    rgb = cv2.cvtColor(np.clip(lab_v, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
    out = Image.fromarray(rgb)
    out.putalpha(view.getchannel("A"))
    return out, round(de, 1)


# ----------------------------------------------------------------------------------------------------------
# Final listing image
# ----------------------------------------------------------------------------------------------------------

def compose(rgba, fill=FILL):
    """Product on a 2000 x 2000 pure white square, centred, filling ~85% of the frame. -> JPEG bytes."""
    a = rgba.getchannel("A")
    bbox = a.point(lambda v: 255 if v >= 24 else 0).getbbox()
    cut = rgba.crop(bbox)
    bw, bh = cut.size
    scale = min(fill * CANVAS / max(bw, bh), 4.0)
    nw, nh = max(1, round(bw * scale)), max(1, round(bh * scale))
    cut = cut.resize((nw, nh), Image.Resampling.LANCZOS)
    if scale > 1.3:
        rgb = cut.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.2, percent=45, threshold=3))
        rgb.putalpha(cut.getchannel("A"))
        cut = rgb
    canvas = Image.new("RGB", (CANVAS, CANVAS), (255, 255, 255))
    ox, oy = (CANVAS - nw) // 2, (CANVAS - nh) // 2
    alpha = cut.getchannel("A")
    # A faint contact shadow only (allowed on Amazon and Google main images); the background stays #FFFFFF.
    shadow_alpha = alpha.filter(ImageFilter.GaussianBlur(max(6, int(0.012 * CANVAS)))).point(lambda v: int(v * 0.12))
    canvas.paste(Image.new("RGB", (nw, nh), (70, 70, 70)), (ox, oy + max(4, int(0.006 * CANVAS))), shadow_alpha)
    canvas.paste(cut.convert("RGB"), (ox, oy), alpha)
    buf = BytesIO()
    canvas.save(buf, "JPEG", quality=95, subsampling=0)
    # Over 2.2x enlargement the photo is too small for sharp zoom: still delivered, but marked for review.
    return buf.getvalue(), {"fill": round(max(nw, nh) / CANVAS, 3), "scale": round(scale, 3),
                            "low_resolution": scale > 2.2}


# ----------------------------------------------------------------------------------------------------------
# Planning the four images of a SKU
# ----------------------------------------------------------------------------------------------------------

def plan(refs):
    """-> (hero index, list of real view indices, list of camera views to generate)."""
    complete = [i for i, r in enumerate(refs) if r.complete]
    if not complete:
        raise WhiteFailure(MSG_INCOMPLETE, "no complete reference")
    hero = complete[0]
    real = [hero]
    for i in complete[1:]:
        dup, scores = same_picture(refs[hero].rgba, refs[i].rgba)
        refs[i].report["same_view_as_hero"] = dup
        refs[i].report["similarity"] = scores
        if not dup:
            real.append(i)
    generated = list(GENERATED_ORDER[: max(0, WHITE_VIEW_LIMIT - len(real))])
    return hero, real, generated


def make_view(files_bytes, variation, segmenter=None):
    """-> (JPEG bytes, mode, review_state, report). Raises WhiteFailure with a client message.

    Zero Gemini calls: nothing in this module (or the renderer) imports or calls a Gemini client.
    """
    if not 1 <= variation <= WHITE_VIEW_LIMIT:
        raise WhiteFailure(MSG_UNREADABLE, "variation out of range")
    usable = []
    last_error = WhiteFailure(MSG_UNREADABLE, "no reference supplied")
    for data in files_bytes[:2]:
        try:
            usable.append(prepare(data, segmenter))
        except WhiteFailure as exc:
            last_error = exc
    if not usable:
        raise last_error
    hero_i, real, generated = plan(usable)
    report = {"references": [r.report for r in usable], "real_views": len(real), "generated": generated}
    if variation <= len(real):
        ref = usable[real[variation - 1]]
        jpeg, info = compose(ref.rgba)
        report.update(info)
        mode = "photo-front" if variation == 1 else "photo-second"
        return jpeg, mode, "review" if info["low_resolution"] else "ready", report

    name = generated[variation - len(real) - 1]
    hero = usable[hero_i]
    from backend.services import view_renderer_client as vr
    try:
        views, declined, engine, rrep = vr.render_views(hero.rgba, [name])
    except vr.RendererUnavailable as exc:
        raise WhiteFailure(MSG_UNAVAILABLE, str(exc)) from None
    report.update(engine=engine, renderer=rrep)
    if name not in views:
        raise WhiteFailure(MSG_ANGLE[name], f"renderer declined {name}: {declined.get(name, '')}")
    view, info = views[name]
    report["view"] = info
    # Quality checks on the new view (the renderer refuses views that do not fit its frame; it sends a tight crop).
    if view.getchannel("A").getbbox() is None:
        raise WhiteFailure(MSG_ANGLE[name], "rendered view is empty")
    for i in real:
        dup, scores = same_picture(usable[i].rgba, view)
        report.setdefault("distinct_check", []).append(scores)
        if dup:
            raise WhiteFailure(MSG_ANGLE[name], f"rendered view repeats an existing picture {scores}")
    hb = hero.rgba.getchannel("A").getbbox()
    vb = view.getchannel("A").getbbox()
    ratio = ((vb[2] - vb[0]) / max(vb[3] - vb[1], 1)) / max((hb[2] - hb[0]) / max(hb[3] - hb[1], 1), 1e-6)
    if not 0.4 <= ratio <= 2.5:
        raise WhiteFailure(MSG_ANGLE[name], f"rendered proportions implausible ({ratio:.2f})")
    view, colour_shift = match_colour(view, hero.rgba)
    view, cleaned = clean_incidental_specks(view, view.getchannel("A"), minor_scratches=True)
    report.update(colour_delta=colour_shift, view_specks_cleaned=cleaned)
    jpeg, comp = compose(view.convert("RGBA"))
    report.update(comp)
    state = "review" if info.get("review") or comp["low_resolution"] else "ready"
    return jpeg, "view-" + name.replace("_", "-"), state, report


assert all(cm.is_client_safe(m) for m in (MSG_INCOMPLETE, MSG_UNREADABLE, MSG_UNAVAILABLE, *MSG_ANGLE.values()))
