"""Everything here runs on this computer: no API key and no cost."""
import ctypes
import functools
import gc
import os
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage

SIZE = 2000
_session, _lock = None, threading.Lock()
try:
    _trim = ctypes.CDLL("libc.so.6").malloc_trim
except (OSError, AttributeError, TypeError):
    _trim = None  # not Linux


def free_memory():
    """Give the memory of finished pictures back to the server at once; Linux otherwise keeps it reserved."""
    gc.collect()
    if _trim:
        _trim(0)


_heavy = threading.Semaphore(int(os.getenv("HEAVY_JOBS", "1")))


def one_at_a_time(fn):
    """Big pictures are worked on one by one, so a small server never runs out of memory."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _heavy:
            return fn(*args, **kwargs)
    return wrapper


class LocalError(Exception):
    """A problem the seller can fix; the text is shown to them."""


def _compact():
    """Small U2-NetP model (4.5 MB) for servers with little memory; the larger model is used where it is installed."""
    if os.getenv("CUTOUT_MODEL", "").lower() == "compact" or os.getenv("RENDER", "").lower() == "true":
        return True
    try:
        import rembg  # noqa: F401
    except ImportError:
        return True
    return False


def _compact_mask(img):
    global _session
    import onnxruntime as ort
    if _session is None:
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        model = Path(__file__).resolve().parent / "assets" / "u2netp" / "u2netp.onnx"
        _session = ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])
    x = np.asarray(img.convert("RGB").resize((320, 320), Image.Resampling.LANCZOS), dtype=np.float32)
    x = (x / max(float(x.max()), 1.0) - (0.485, 0.456, 0.406)) / (0.229, 0.224, 0.225)
    out = _session.run(None, {_session.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
    out = (out - out.min()) / max(float(out.max() - out.min()), 1e-6)
    coarse = np.asarray(Image.fromarray((out * 255).astype(np.uint8)).resize(img.size, Image.Resampling.BILINEAR))
    # On a plain light backdrop the colour difference gives sharp edges and keeps nearby pieces apart;
    # the model only decides which areas are product (not shadow or dirt in a corner).
    rgb = np.asarray(img.convert("RGB")).astype(np.int16)
    rim = np.concatenate([rgb[:8].reshape(-1, 3), rgb[-8:].reshape(-1, 3), rgb[:, :8].reshape(-1, 3), rgb[:, -8:].reshape(-1, 3)])
    bg = np.median(rim, axis=0)
    if bg.min() < 170 or np.abs(rim - bg).max(axis=1).mean() > 18:
        return Image.fromarray(coarse)
    diff = np.abs(rgb - bg).max(axis=2).astype(np.float32)
    region = ndimage.binary_dilation(coarse > 60, iterations=max(4, img.width // 150))
    soft = np.clip((diff - 14) * 255 / 26, 0, 255) * region
    filled = ndimage.binary_fill_holes(soft > 128)
    return Image.fromarray(np.maximum(soft, filled * 255).astype(np.uint8))


def cutout_alpha(img):
    """Soft product mask (PIL 'L')."""
    global _session
    with _lock:
        if _compact():
            mask = _compact_mask(img)
        else:
            from rembg import new_session, remove
            if _session is None:
                _session = new_session(os.getenv("REMBG_MODEL", "isnet-general-use"), providers=["CPUExecutionProvider"])
            mask = remove(img.convert("RGB"), session=_session, only_mask=True)
    a = np.asarray(mask.convert("L")).astype(np.float32)
    a = np.clip((a - 20) * 255 / 215, 0, 255)
    keep = _components(a > 100, 0.01)
    if not keep:
        raise LocalError("The product could not be separated from the background. Use a photo on a plainer background.")
    solid = ndimage.binary_dilation(np.isin(keep[0], keep[1]), iterations=3)
    return Image.fromarray((a * solid).astype(np.uint8))


def _components(mask, min_share):
    """(label image, labels at least min_share of the largest) or None."""
    lab, n = ndimage.label(mask)
    if not n:
        return None
    sizes = ndimage.sum_labels(mask, lab, range(1, n + 1))
    if sizes.max() < mask.size * 0.002:
        return None
    return lab, [i + 1 for i, s in enumerate(sizes) if s >= sizes.max() * min_share]


def cutout(img):
    """RGBA product. Edge pixels take colour from inside the product so no old background shows."""
    alpha = cutout_alpha(img)
    rgb, a = np.asarray(img.convert("RGB")), np.asarray(alpha)
    solid = ndimage.binary_erosion(a > 240, iterations=2)
    if solid.any():
        idx = ndimage.distance_transform_edt(~solid, return_distances=False, return_indices=True)
        near = ndimage.binary_dilation(solid, iterations=8) & ~solid
        fixed = rgb.copy()
        fixed[near] = rgb[idx[0][near], idx[1][near]]
        soft = (a < 240)[..., None]
        rgb = np.where(soft, fixed, rgb)
    out = Image.fromarray(rgb).convert("RGBA")
    out.putalpha(alpha)
    return out.crop(alpha.point(lambda v: 255 if v > 25 else 0).getbbox())


def soft_shadow(alpha, pad, strength=70):
    """Contact shadow mask for a product, pad pixels larger than alpha on every side."""
    w, h = alpha.size
    strip = alpha.crop((0, int(h * .75), w, h)).resize((w, max(4, h // 16)))
    out = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    out.paste(strip, (pad, pad + h - strip.height * 2 // 3))
    return out.filter(ImageFilter.GaussianBlur(pad / 4)).point(lambda v: v * strength // 255)


def place(canvas, product, box, with_shadow=True):
    """Fit an RGBA product into box on canvas. Returns the rectangle it occupies."""
    x0, y0, x1, y1 = [int(v) for v in box]
    p = ImageOps.contain(product, (x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
    x, y = x0 + (x1 - x0 - p.width) // 2, y0 + (y1 - y0 - p.height) // 2
    if with_shadow:
        pad = max(12, p.width // 12)
        canvas.paste((60, 52, 45), (x - pad, y - pad), soft_shadow(p.getchannel("A"), pad))
    canvas.paste(p, (x, y), p)
    return x, y, x + p.width, y + p.height


def free_white(img):
    """Real photo, new white background. Only light and colour cast are corrected; dents stay."""
    p = cutout(img)
    rgb = np.asarray(p.convert("RGB")).astype(np.float32)
    inside = np.asarray(p.getchannel("A")) > 200
    lum = rgb[inside].mean(axis=1)
    lo, hi = np.percentile(lum, [0.5, 99.5])
    if hi - lo > 40:
        gain = min(1.25, 246 / max(hi, 1))
        rgb = np.clip((rgb - lo * 0.35) * gain, 0, 255)
    fixed = Image.fromarray(rgb.astype(np.uint8)).filter(ImageFilter.UnsharpMask(1.6, 60, 3)).convert("RGBA")
    fixed.putalpha(p.getchannel("A"))
    canvas = Image.new("RGB", (SIZE, SIZE), "white")
    m = int(SIZE * .08)
    place(canvas, fixed, (m, m, SIZE - m, SIZE - m))
    return canvas


def _not_white(arr, tol=14):
    return (255 - arr.min(axis=2)) > tol


def finish_white(img, fill=.86):
    """Make an AI studio photo marketplace-ready: true #FFFFFF, centred, 2000 x 2000. Its own shadow stays."""
    img = img.convert("RGB")
    arr = np.asarray(img)
    edge = max(4, arr.shape[0] // 60)
    rim = np.concatenate([arr[:edge].reshape(-1, 3), arr[-edge:].reshape(-1, 3),
                          arr[:, :edge].reshape(-1, 3), arr[:, -edge:].reshape(-1, 3)])
    base = np.median(rim, axis=0)
    # The product's own colours are never scaled: only background joined to the frame is faded to white below.
    # Background joined to the frame fades smoothly to pure white, so shadows keep a soft edge.
    low = arr.min(axis=2)
    lab, n = ndimage.label(low >= min(228, int(base.min()) - 12))
    border = np.zeros(n + 1, bool)  # which areas touch the frame
    border[np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])] = True
    border[0] = False
    border = border[lab]
    del lab
    t = np.clip((251 - low.astype(np.float32)) / 23, 0, 1)
    del low
    keep = np.where(border, t * t * (3 - 2 * t), np.float32(1)).astype(np.float32)
    del border, t
    out = np.empty_like(arr)
    for c in range(3):
        out[..., c] = 255 - ((255 - arr[..., c].astype(np.float32)) * keep).astype(np.uint8)
    del keep
    out = Image.fromarray(out)
    mask = ndimage.binary_opening(_not_white(np.asarray(out), 6), iterations=2)
    ys, xs = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    if not len(xs):
        raise LocalError("The generated image was empty.")
    crop = out.crop((int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1))
    side = int(SIZE * fill)
    crop = ImageOps.contain(crop, (side, side), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (SIZE, SIZE), "white")
    canvas.paste(crop, ((SIZE - crop.width) // 2, (SIZE - crop.height) // 2))
    return canvas


def split_sheet(sheet):
    """Four panels, one at a time, plus a flag for each one whose product reaches the centre lines (it may be cut)."""
    w, h = sheet.width // 2, sheet.height // 2
    for i in range(4):
        x, y = i % 2 * w, i // 2 * h
        panel = sheet.crop((x, y, x + w, y + h))
        dark = _not_white(np.asarray(panel), 40)
        side = dark[:, -3:] if i % 2 == 0 else dark[:, :3]
        level = dark[-3:] if i < 2 else dark[:3]
        yield panel, bool(side.sum() > 12 or level.sum() > 12)


def split_grid(sheet):
    """Four photos of a 2 x 2 grid, with the white gutters trimmed off."""
    w, h = sheet.width // 2, sheet.height // 2
    out = []
    for i in range(4):
        x, y = i % 2 * w, i // 2 * h
        panel = np.asarray(sheet.crop((x, y, x + w, y + h)).convert("RGB"))
        light = panel.min(axis=2) > 235
        limit = int(w * .08)
        rows, cols = light.mean(axis=1) > .97, light.mean(axis=0) > .97
        top = next((k for k in range(limit) if not rows[k]), limit)
        bottom = next((k for k in range(limit) if not rows[-1 - k]), limit)
        left = next((k for k in range(limit) if not cols[k]), limit)
        right = next((k for k in range(limit) if not cols[-1 - k]), limit)
        out.append(to_square(Image.fromarray(panel[top:h - bottom, left:w - right])))
    return out


def to_square(img):
    return ImageOps.fit(img.convert("RGB"), (SIZE, SIZE), Image.Resampling.LANCZOS)


def count_pieces(img):
    """How many separate pieces a photo shows (1 for a single product). Free, done on the server."""
    img = img.convert("RGB")
    img.thumbnail((900, 900), Image.Resampling.LANCZOS)
    found = _components(np.asarray(cutout(img).getchannel("A")) > 110, 0.06)
    return len(found[1]) if found else 1


def split_pieces(product, count):
    """Separate the pieces of a set, left to right."""
    a = np.asarray(product.getchannel("A"))
    found = _components(a > 110, 0.06)
    labels = found[1] if found else []
    if len(labels) != count:
        raise LocalError(f"You listed {count} items but {len(labels)} separate piece(s) are visible in the photo. "
                         "Use a photo where the pieces do not touch, or correct the item list.")
    owner = ndimage.distance_transform_edt(~np.isin(found[0], labels), return_distances=False, return_indices=True)
    nearest = found[0][owner[0], owner[1]]
    pieces = []
    for lb in labels:
        one = product.copy()
        one.putalpha(Image.fromarray(np.where(nearest == lb, a, 0).astype(np.uint8)))
        box = one.getchannel("A").point(lambda v: 255 if v > 25 else 0).getbbox()
        pieces.append((box[0] + box[2], one.crop(box)))
    return [p for _, p in sorted(pieces, key=lambda t: t[0])]


def upright(piece):
    """Stand a long, tilted piece (spoon, knife, candle stick) straight up. Others are returned unchanged."""
    ys, xs = np.where(np.asarray(piece.getchannel("A")) > 110)
    pts = np.stack([xs - xs.mean(), ys - ys.mean()])
    vals, vecs = np.linalg.eigh(np.cov(pts))
    if vals[1] < vals[0] * 6:
        return piece, False
    vx, vy = vecs[:, 1]
    if vy > 0:
        vx, vy = -vx, -vy
    tilt = float(np.degrees(np.arctan2(vx, -vy)))  # 0 = already vertical
    if 8 < abs(tilt) < 82:
        piece = piece.rotate(tilt, expand=True, resample=Image.Resampling.BICUBIC)
        piece = piece.crop(piece.getchannel("A").point(lambda v: 255 if v > 25 else 0).getbbox())
    return piece, True
