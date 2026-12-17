"""Measure Close-up framing, correct clearly wide set shots, and square the canvas."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps

_TILE = 32
_FG_DISTANCE = 30.0  # RGB distance from background colour to count as subject


def _to_rgb(image: Image.Image) -> Image.Image:
    return ImageOps.exif_transpose(image).convert("RGB")


def _border_color(arr: np.ndarray) -> np.ndarray:
    h, w = arr.shape[:2]
    t = max(2, int(min(h, w) * 0.02))
    ring = np.concatenate(
        [
            arr[:t].reshape(-1, 3),
            arr[-t:].reshape(-1, 3),
            arr[:, :t].reshape(-1, 3),
            arr[:, -t:].reshape(-1, 3),
        ]
    )
    return np.median(ring, axis=0)


def finalize_closeup(image: Image.Image):
    """Return (square_rgb_image, report). Never crops; pads only when not square."""
    im = _to_rgb(image)
    w, h = im.size
    report = {"action": "none", "input_size": [w, h], "output_size": [w, h]}

    if w == h:
        return im, report

    side = max(w, h)
    left = (side - w) // 2
    right = side - w - left
    top = (side - h) // 2
    bottom = side - h - top

    arr = np.asarray(im)
    padded = np.pad(arr, ((top, bottom), (left, right), (0, 0)), mode="edge")
    out = Image.fromarray(padded, "RGB")
    report.update(action="padded_to_square", output_size=[side, side])
    return out, report


def _enclosed_set(image: Image.Image):
    """Find separate, fully in-frame pieces against a reliable white margin."""
    import cv2

    sample = np.asarray(ImageOps.contain(image.convert("RGB"), (384, 384)))
    h, w = sample.shape[:2]
    border = np.concatenate((sample[:4].reshape(-1, 3), sample[-4:].reshape(-1, 3),
                             sample[:, :4].reshape(-1, 3), sample[:, -4:].reshape(-1, 3)))
    if (border.min(axis=-1) >= 231).mean() < 0.96:
        return None, ()
    foreground = (sample.min(axis=-1) < 210).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
    indices = np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] >= max(140, round(0.003 * w * h))) + 1
    pieces = stats[indices]
    if len(pieces) < 2:
        return None, ()
    x, y, width, height, _ = pieces.T
    if not ((x >= 5) & (y >= 5) & (x + width <= w - 5) & (y + height <= h - 5)).all():
        return None, ()
    return labels, indices


def is_uncropped_white_set(image: Image.Image):
    """Identify a studio set shot with open margins around every piece."""
    labels, _ = _enclosed_set(image)
    return labels is not None


def reframe_white_set(image: Image.Image):
    """Tighten a wide studio shot only when the crop retains detail from every detected piece."""
    import cv2

    labels, indices = _enclosed_set(image)
    if labels is None or len(indices) > 8:
        return None

    h, w = labels.shape
    distance = cv2.distanceTransform((labels > 0).astype(np.uint8), cv2.DIST_L2, 5)
    areas, cores = [], []
    for index in indices:
        piece = labels == index
        # The broad interior of each piece is a safer subject anchor than thin tips or reflections.
        core = piece & (distance >= 0.55 * distance[piece].max())
        areas.append(cv2.integral(piece.astype(np.uint8)))
        cores.append(cv2.integral(core.astype(np.uint8)))

    def fraction(table, x, y, side, inset=0):
        left, top, right, bottom = x + inset, y + inset, x + side - inset, y + side - inset
        return (table[bottom, right] - table[top, right] - table[bottom, left] + table[top, left]) / table[-1, -1]

    best = None
    best_score = -1.0
    short_side = min(h, w)
    for scale in (0.68, 0.74, 0.80, 0.86):
        side = round(short_side * scale)
        x, y = np.meshgrid(np.linspace(0, w - side, 13, dtype=int), np.linspace(0, h - side, 13, dtype=int))
        retained = np.stack([fraction(table, x, y, side) for table in areas])
        focus = np.stack([fraction(table, x, y, side, inset=3) for table in cores])
        min_retained = retained.min(axis=0)
        min_focus = focus.min(axis=0)
        # Keep recognizable regions and show the cut on at least one piece. Leave wide shots otherwise.
        valid = (min_retained >= 0.50) & (min_retained <= 0.91) & (min_focus >= 0.80)
        score = np.where(valid, min_focus + focus.mean(axis=0) - 0.8 * scale, -1.0)
        iy, ix = np.unravel_index(score.argmax(), score.shape)
        if score[iy, ix] > best_score:
            best_score = score[iy, ix]
            best = (int(x[iy, ix]), int(y[iy, ix]), side)

    if best is None:
        return None
    x, y, side = best
    ow, oh = image.size
    edge = min(ow, oh)
    crop_side = min(edge, round(side * edge / short_side))
    left, top = min(ow - crop_side, round(x * ow / w)), min(oh - crop_side, round(y * oh / h))
    crop = image.crop((left, top, left + crop_side, top + crop_side))
    return crop.resize((edge, edge), Image.Resampling.LANCZOS)


def _tile_stat(values: np.ndarray, fn) -> np.ndarray:
    h, w = values.shape
    th, tw = h // _TILE, w // _TILE
    if th == 0 or tw == 0:
        return np.zeros((0, 0), dtype=np.float32)
    v = values[: th * _TILE, : tw * _TILE].reshape(th, _TILE, tw, _TILE)
    return fn(v)


def assess_closeup(image: Image.Image, analysis_size: int = 768) -> dict:
    """Advisory heuristics only. Thresholds are conservative starting values."""
    im = _to_rgb(image)
    w, h = im.size
    scale = analysis_size / float(max(w, h))
    if scale < 1.0:
        im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)

    arr = np.asarray(im, dtype=np.float32)
    gray = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)

    bg = _border_color(arr)
    # The prompt asks for a light studio backdrop. If most of the frame border is
    # dark, the subject is running off the edges (normal for a macro) and the
    # border median would wrongly be the product colour: use the light pixels instead.
    if float(bg @ np.array([0.299, 0.587, 0.114])) < 120.0:
        light = gray > 170.0
        if float(light.mean()) >= 0.03:
            bg = np.median(arr[light], axis=0)
        else:
            bg = None  # no visible backdrop: the whole frame is subject
    if bg is None:
        fg = np.ones(gray.shape, dtype=bool)
    else:
        dist = np.sqrt(((arr - bg) ** 2).sum(axis=2))
        fg = dist > _FG_DISTANCE
    fg_fraction = float(fg.mean())

    # Laplacian (edge-replicated so it matches the image shape).
    g = np.pad(gray, 1, mode="edge")
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]

    fg_tiles = _tile_stat(fg.astype(np.float32), lambda v: v.mean(axis=(1, 3))) > 0.5
    lap_var = _tile_stat(lap, lambda v: v.var(axis=(1, 3)))
    gray_std = _tile_stat(gray, lambda v: v.std(axis=(1, 3)))

    if fg_tiles.size and fg_tiles.any():
        sharp_p90 = float(np.percentile(lap_var[fg_tiles], 90))
        plain_ratio = float((gray_std[fg_tiles] < 3.0).mean())
    else:
        sharp_p90 = float(lap.var())
        plain_ratio = 1.0

    ring = max(2, int(min(arr.shape[:2]) * 0.02))
    sides = {
        "top": float(fg[:ring].mean()),
        "bottom": float(fg[-ring:].mean()),
        "left": float(fg[:, :ring].mean()),
        "right": float(fg[:, -ring:].mean()),
    }
    touching = [name for name, frac in sides.items() if frac > 0.35]

    # Subject margins (empty backdrop bands) and backdrop brightness.
    rows = fg.mean(axis=1) > 0.02
    cols = fg.mean(axis=0) > 0.02
    if rows.any() and cols.any():
        ys, xs = np.where(rows)[0], np.where(cols)[0]
        hh, ww = fg.shape
        margins = {
            "top": float(ys.min()) / hh,
            "bottom": float(hh - 1 - ys.max()) / hh,
            "left": float(xs.min()) / ww,
            "right": float(ww - 1 - xs.max()) / ww,
        }
    else:
        margins = {"top": 0.0, "bottom": 0.0, "left": 0.0, "right": 0.0}
    backdrop = ~fg
    backdrop_luma = (
        float(np.median(gray[backdrop])) if backdrop.sum() > 0.03 * backdrop.size else None
    )

    flags = []
    if sharp_p90 < 25.0:
        flags.append("low_sharpness")
    if plain_ratio > 0.65:
        flags.append("mostly_plain_surface")
    if fg_fraction < 0.40:
        flags.append("weak_macro_framing")
    if max(margins.values()) > 0.22:
        flags.append("large_empty_margin")
    if backdrop_luma is not None and backdrop_luma < 215.0:
        flags.append("backdrop_not_white")
    # A macro detail normally runs off at least one edge; a floating, fully
    # enclosed subject with empty margins usually means a whole-product portrait.
    if not touching and fg_fraction < 0.55:
        flags.append("full_product_view_suspected")

    return {
        "sharpness_p90": round(sharp_p90, 1),
        "plain_surface_ratio": round(plain_ratio, 3),
        "subject_fraction": round(fg_fraction, 3),
        "edges_touched": touching,
        "max_empty_margin": round(max(margins.values()), 3),
        "backdrop_luma": None if backdrop_luma is None else round(backdrop_luma, 1),
        "flags": flags,
    }


def crop_closeup(image: Image.Image) -> Image.Image:
    """
    Backward-compatible name. It NO LONGER CROPS. Kept so any stray import of the
    old helper keeps working and cannot cut off the feature.
    """
    return finalize_closeup(image)[0]
