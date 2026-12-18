"""Lathe engine: genuine camera moves for rotationally symmetric products, from one real photo, on a CPU.

Lamps, vases, candle holders, bottles, bowls and many other home-decor pieces are surfaces of revolution. For
those, the silhouette gives the true 3D shape (a profile turned about the vertical axis), and the photo gives
the real surface texture of the visible half. The engine:

1. checks that the cut-out really is mirror-symmetric about a vertical axis (and has no holes such as a loop
   handle), otherwise it declines and another engine or a real photo is needed;
2. builds the profile and samples the photo onto the surface (real pixels, not a generated texture);
3. removes the photo's left-to-right light fall-off, so that the studio light can stay with the camera;
4. fills the far side only where it can be done honestly: repeating patterns are continued with their own
   measured period, plain surfaces keep their colour, and anything else is left out of the view (the view is
   declined if too much of it would be unknown);
5. renders each requested camera (azimuth and elevation) with real perspective and a depth test.

No learned model is used, so there is no licence or GPU requirement for this engine.
"""

from dataclasses import dataclass, field

import numpy as np
import cv2

from renderer.splat import Camera, SplatTarget


class Declined(Exception):
    """The product is not suitable for this engine (the message is for the log, not the client)."""


@dataclass
class LatheModel:
    rgb: np.ndarray                 # source photo, float32 RGB
    cx: float                       # symmetry axis (x, source pixels)
    y_top: int
    y_bottom: int
    prof_r: np.ndarray              # profile samples: radius
    prof_c: np.ndarray              # profile samples: local axis x in the photo
    prof_s: np.ndarray              # profile samples: sine of the photo's camera elevation at that height
    prof_y: np.ndarray              # profile samples: y
    prof_nr: np.ndarray             # outward normal, radial component
    prof_ny: np.ndarray             # outward normal, vertical component (negative = facing up)
    band_of: np.ndarray             # per profile sample: band number
    band_kind: np.ndarray           # per band: 0 unknown texture, 1 plain, 2 repeating pattern, 3 light-only
    band_period: np.ndarray         # per band: pattern repeat, degrees around the axis (repeating bands)
    band_shift: np.ndarray          # per band: pattern repeat, profile samples along the surface (staggered)
    band_brick: np.ndarray          # per band: the stagger also works mirrored (brick-like pattern)
    band_vperiod: np.ndarray        # per band: vertical repeat of the pattern in profile samples (0 = none)
    seg_lo: np.ndarray              # per profile sample: first sample of its repeating surface
    seg_hi: np.ndarray              # per profile sample: last sample of its repeating surface
    band_color: np.ndarray          # per band: mean colour (float RGB)
    band_light: np.ndarray          # per band: (len(GAIN_ANGLES), 3) studio light by camera azimuth
    view_distance: float = 0.0       # estimated distance of the photo's camera (source pixels)
    view_elevation: float = 0.0      # its elevation at the product's centre (degrees)
    photo_depth: np.ndarray = None   # nearest-surface depth per photo pixel (visibility test)
    report: dict = field(default_factory=dict)


GOOD_ANGLE = 58.0        # photo texture is used up to this azimuth (beyond it the photo is too foreshortened)
BLEND = 8.0              # soft transition into the filled region


def _mask_from_rgba(rgba):
    alpha = rgba[..., 3]
    mask = (alpha >= 128).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count <= 1:
        raise Declined("empty cut-out")
    keep = np.zeros(count, dtype=bool)
    biggest = stats[1:, cv2.CC_STAT_AREA].max()
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= 0.01 * biggest
    return keep[labels]


def _median1d(values, k):
    values = np.asarray(values, dtype=np.float32)
    if len(values) <= k:
        return values
    padded = np.pad(values, k // 2, mode="edge")
    return np.median(np.lib.stride_tricks.sliding_window_view(padded, k), axis=1).astype(np.float32)


def _row_extents(mask):
    rows = np.where(mask.any(axis=1))[0]
    left = np.full(mask.shape[0], -1)
    right = np.full(mask.shape[0], -1)
    segments = np.zeros(mask.shape[0], dtype=int)
    for y in rows:
        xs = np.flatnonzero(mask[y])
        left[y], right[y] = xs[0], xs[-1]
        gaps = np.diff(xs)
        segments[y] = 1 + int((gaps > max(3, 0.01 * mask.shape[1])).sum())
    return rows, left, right, segments


def analyse_symmetry(rgba):
    """-> (mask, rows, cx, half-width per row, centre per row, report). Raises Declined."""
    mask = _mask_from_rgba(rgba)
    rows, left, right, segments = _row_extents(mask)
    if len(rows) < 80:
        raise Declined("product too small")
    if rows[-1] - rows[0] + 1 != len(rows):
        raise Declined("separate parts above each other")
    widths = (right[rows] - left[rows] + 1).astype(float)
    mids = (left[rows] + right[rows]) / 2.0
    cx = float(np.average(mids, weights=widths))
    # Mirror IoU of the whole silhouette about the axis.
    h, w = mask.shape
    shift = int(round(2 * cx - (w - 1)))
    mirrored = np.zeros_like(mask)
    flipped = mask[:, ::-1]
    if shift >= 0:
        mirrored[:, shift:] = flipped[:, :w - shift]
    else:
        mirrored[:, :w + shift] = flipped[:, -shift:]
    union = (mask | mirrored).sum()
    iou = float((mask & mirrored).sum() / max(union, 1))
    half = widths / 2.0
    # A part may sit a few pixels off the main axis (a thin stem, a slightly turned shade): accept offsets
    # that are tiny compared with the product, so phone photos still qualify.
    tol = np.maximum(np.maximum(3.0, 0.02 * half.max()), 0.05 * half)
    balanced = float((np.abs(mids - cx) <= tol).mean())
    single = float((segments[rows] == 1).mean())
    axis_slope = float(np.polyfit(rows, mids, 1, w=widths)[0])
    report = {"mirror_iou": round(iou, 4), "balanced_rows": round(balanced, 4), "single_segment_rows":
              round(single, 4), "axis_slope": round(axis_slope, 4)}
    if iou < 0.92 or balanced < 0.88:
        raise Declined(f"not rotationally symmetric {report}")
    if single < 0.97:
        raise Declined(f"open or hollow shape (handles, loops) {report}")
    if abs(axis_slope) > 0.02:
        raise Declined(f"axis not vertical {report}")
    centres = _median1d(mids, 9)
    # A one-sided bump (a cable stub, a fleck of background left by the cut-out) cannot belong to a turned
    # shape: where one side sticks out past the other, the side that agrees with the long-run axis wins.
    axis = _median1d(mids, 61)
    lw = axis - left[rows]
    rw = right[rows] - axis
    lopsided = np.abs(lw - rw) > tol
    if lopsided.any():
        half = np.where(lopsided, np.minimum(lw, rw) + 0.5, half)
        centres = np.where(lopsided, axis, centres).astype(np.float32)
        report["one_sided_rows_ignored"] = int(lopsided.sum())
    return mask, rows, cx, half, centres, report


def _source_tilt(half):
    """Sine of the photo camera's elevation at the bottom and top of the product.

    A phone usually looks slightly down, so a round foot shows as the lower half of an ellipse whose depth is
    radius x sin(elevation). Returns (s_top, s_bottom); 0 where nothing reliable is visible.
    """
    n = len(half)
    tail0 = int(0.75 * n)
    tail = half[tail0:]
    rb = float(tail.max())
    last = tail0 + int(np.flatnonzero(tail >= 0.99 * rb).max())
    d = n - 1 - last
    s_b = d / max(rb, 1.0)
    if d >= 4:
        ratio = half[last + d // 2] / max(rb, 1.0)
        if not 0.70 <= ratio <= 0.96:          # not an elliptical rim: a rounded or tapered foot
            s_b = 0.0
    s_b = float(np.clip(s_b, 0.0, 0.4))
    # Second opinion from the upper rim of the widest part (the top edge of a base): a contact shadow or a
    # bit of table under the foot cannot reach it. half grows along the rim's upper half-ellipse, from 0.5 to
    # 0.95 of the radius over 0.554 x the ellipse depth.
    s_sh = 0.0
    first = tail0 + int(np.flatnonzero(tail >= 0.97 * rb).min())
    above = half[:first]
    y95 = np.flatnonzero(above < 0.95 * rb)
    y50 = np.flatnonzero(above < 0.50 * rb)
    if len(y95) and len(y50):
        y95, y50 = int(y95.max()), int(y50.max())
        grows = np.all(np.diff(half[y50:first + 1]) >= -1.0)
        if y50 < y95 and grows and first - y50 < 0.25 * n:
            s_sh = (y95 - y50) / 0.554 / max(rb, 1.0)
            if not 0.03 <= s_sh <= 0.4:
                s_sh = 0.0
    trim_to_widest = False
    if s_sh and (s_b == 0.0 or s_b - s_sh > 0.08):
        s_b, trim_to_widest = float(s_sh), True
    s_t = 0.0
    big = np.flatnonzero(half[: max(2, n // 4)] >= 0.35 * half.max())
    if len(big):
        i = int(big[0])
        start = i
        while i + 1 < n and half[i + 1] - half[i] > 2.0:
            i += 1
        if i > start:
            s_t = float(np.clip(1.25 * (i - start) / max(half[i], 1.0), 0.0, 0.4))
    # When the foot's lower rim was unreliable (shadow under it), the product ends at its widest row.
    cut = (n - 1 - last) if trim_to_widest else None
    return s_t, s_b, cut


def _erode(half, s_rows):
    """Largest radius per row whose projected circle (an ellipse in the photo) fits inside the silhouette."""
    n = len(half)
    r = half.astype(np.float64).copy()
    for _ in range(3):
        out = r.copy()
        for i in range(n):
            s = s_rows[i]
            k = int(np.ceil(r[i] * s))
            if s < 0.02 or k < 1:
                continue
            dys = np.arange(-k, k + 1)
            j = i + dys
            h = np.where((j >= 0) & (j < n), half[np.clip(j, 0, n - 1)], 0.0)
            inside = np.abs(dys) <= r[i] * s
            out[i] = min(r[i], float(np.sqrt(h[inside] ** 2 + (dys[inside] / s) ** 2).min()))
        r = out
    return r.astype(np.float32)


def _square_rims(eroded, half):
    """Turn the chamfers left by the erosion into flat steps.

    Where a wide part sits on a narrow one (a shade over a stem), the photo shows the wide part's rim as an
    ellipse below its true edge. Erosion fits that with a cone; real products have a flat edge there.
    """
    r = eroded.copy()
    n = len(r)
    shrunk = r < 0.97 * half - 1.0
    i = 0
    while i < n:
        if not shrunk[i]:
            i += 1
            continue
        j = i
        while j < n and shrunk[j]:
            j += 1
        if j - i >= 4:
            run = r[i:j]
            if run[-1] < run[0]:                 # narrowing downwards: underside rim of the part above
                r[i:j] = r[j] if j < n else 0.0
            elif run[-1] > run[0]:               # widening downwards: top rim of the part below
                r[i:j] = r[i - 1] if i > 0 else 0.0
        i = j
    return r


def _profile(rows, half, step):
    """Outer profile polyline (top centre -> outer wall -> bottom centre), resampled by arclength."""
    r = _median1d(half, 5)
    r = np.maximum(r, 0.5)
    ys = rows.astype(float)
    pr = np.concatenate([[0.0], r, [0.0]])
    py = np.concatenate([[ys[0] - 0.5], ys, [ys[-1] + 0.5]])
    pr[1] = r[0]
    seg = np.hypot(np.diff(pr), np.diff(py))
    s = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(2, int(s[-1] / step))
    t = np.linspace(0, s[-1], n)
    R = np.interp(t, s, pr)
    Y = np.interp(t, s, py)
    # Tangent and outward normal in the (r, y) half-plane.
    dr = np.gradient(R)
    dy = np.gradient(Y)
    norm = np.hypot(dr, dy) + 1e-9
    nr, ny = dy / norm, -dr / norm
    return R, Y, nr, ny


def _sample(rgb, x, y):
    """Bilinear sample of the photo at float positions (any shape) -> (..., 3)."""
    h, w = rgb.shape[:2]
    x = np.clip(np.asarray(x, dtype=np.float32), 0, w - 1.001)
    y = np.clip(np.asarray(y, dtype=np.float32), 0, h - 1.001)
    x0 = x.astype(np.int32)
    y0 = y.astype(np.int32)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    a = rgb[y0, x0]
    b = rgb[y0, x0 + 1]
    c = rgb[y0 + 1, x0]
    d = rgb[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _luma(c):
    return c[..., 0] * 0.299 + c[..., 1] * 0.587 + c[..., 2] * 0.114


GAIN_ANGLES = np.arange(-88.0, 88.5, 0.5)


def _robust_profile(cols):
    """Per-angle colour of a band without its one-off features (a button, a badge, a label).

    The light across a plain surface changes smoothly with angle; angles whose brightness leaves a smooth fit
    are a feature, not light, and take the fitted value instead.
    """
    med = np.median(cols, axis=0)                               # angles x 3
    lum = _luma(med)
    x = GAIN_ANGLES / 90.0
    ok = np.ones_like(lum, bool)
    for _ in range(3):
        coef = np.polyfit(x[ok], lum[ok], 4)
        fit = np.polyval(coef, x)
        dev = np.abs(lum - fit)
        ok = dev <= max(6.0, 2.5 * float(np.median(dev[ok])))
    if ok.all():
        return med
    out = med.copy()
    tint = np.median(med[ok], axis=0) / max(float(_luma(np.median(med[ok], axis=0))), 1.0)
    out[~ok] = tint[None, :] * np.maximum(fit, 1.0)[~ok, None]
    return out


BAND = 40


def _smooth_circ(values, width_deg, step=0.5):
    """Moving average along axis 0 (angle), edge-padded."""
    k = max(1, int(round(width_deg / step)) | 1)
    pad = k // 2
    padded = np.pad(values, ((pad, pad),) + ((0, 0),) * (values.ndim - 1), mode="edge")
    csum = np.cumsum(padded, axis=0, dtype=np.float64)
    csum = np.concatenate([np.zeros((1,) + values.shape[1:]), csum], axis=0)
    return ((csum[k:] - csum[:-k]) / k).astype(np.float32)


def _repeat(lum_all, start, stop, wall):
    """Find how a surface pattern repeats around the axis: (degrees, profile-sample offset, score) or None.

    Staggered patterns (brickwork, diamonds, scales) repeat with a vertical offset, so the search is 2-D.
    lum_all: luminance, profile samples x GAIN_ANGLES, light fall-off removed and lightly smoothed.
    """
    centre = np.flatnonzero((GAIN_ANGLES >= -30) & (GAIN_ANGLES <= 8))
    rows = np.arange(start, stop)
    if len(rows) < 8:
        return None
    a = lum_all[rows][:, centre]
    a = a - a.mean()
    na = np.sqrt((a * a).sum())
    if na < 1e-6:
        return None
    best = (0.0, 0, 0)
    n = lum_all.shape[0]
    for dy in range(-90, 91, 3):
        r2 = rows + dy
        if r2[0] < 0 or r2[-1] >= n or wall[r2].mean() < 0.8:
            continue
        block = lum_all[r2]
        for k in range(12, 91):                 # 6 to 45 degrees in 0.5 degree steps
            b = block[:, centre + k]
            b = b - b.mean()
            score = float((a * b).sum() / (na * np.sqrt((b * b).sum()) + 1e-9))
            if score > best[0]:
                best = (score, k, dy)
    if best[0] < 0.40:
        return None
    k, dy = best[1], best[2]
    brick = dy == 0
    r2 = rows - dy
    if not brick and r2[0] >= 0 and r2[-1] < n:
        b = lum_all[r2][:, centre + k]
        b = b - b.mean()
        brick = float((a * b).sum() / (na * np.sqrt((b * b).sum()) + 1e-9)) >= 0.8 * best[0]
    vertical = 0
    if not brick:
        # How far down the same pattern comes back at the same angle (the pattern's vertical repeat).
        top = (0.0, 0)
        for v in range(15, 201, 2):
            r3 = rows + v
            if r3[-1] >= n or wall[r3].mean() < 0.8:
                break
            b = lum_all[r3][:, centre]
            b = b - b.mean()
            score = float((a * b).sum() / (na * np.sqrt((b * b).sum()) + 1e-9))
            if score > top[0]:
                top = (score, v)
        if top[0] >= 0.40:
            vertical = top[1]
    return k * 0.5, dy, best[0], bool(brick), vertical


def _angular_period(lum_rows):
    """Regular repeat (degrees) of a pattern that changes with angle only (ribs, flutes, vertical stripes).

    Needs at least three repeats inside the photographed front (+-50 degrees) and a clear match; else None.
    """
    centre = np.flatnonzero(np.abs(GAIN_ANGLES) <= 50)
    prof = lum_rows.mean(axis=0)
    best_k, best = 0, 0.0
    for k in range(12, 67):                     # 6 to 33 degrees
        a = prof[centre[:-k]] if k < len(centre) else None
        if a is None or len(a) < 2 * k:
            continue
        b = prof[centre[:-k] + k]
        a, b = a - a.mean(), b - b.mean()
        score = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9))
        if score > best:
            best_k, best = k, score
    if best < 0.6:
        return None
    # The best lag may be a multiple of the true repeat: take the smallest lag that matches almost as well.
    for k in range(12, best_k):
        if best_k % k == 0 or abs(best_k / k - round(best_k / k)) < 0.08:
            a = prof[centre[:-k]]
            b = prof[centre[:-k] + k]
            a, b = a - a.mean(), b - b.mean()
            if float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-9)) >= 0.9 * best:
                return k * 0.5
    return best_k * 0.5


def build(rgba):
    """Analyse the cut-out and build the textured lathe model. Raises Declined."""
    rgba = np.asarray(rgba)
    mask, rows, cx, half, centres, report = analyse_symmetry(rgba)
    rgb = rgba[..., :3].astype(np.float32)
    s_t, s_b, cut_rows = _source_tilt(half)
    frac_rows = (rows - rows[0]) / max(rows[-1] - rows[0], 1)
    s_rows = s_t + (s_b - s_t) * frac_rows
    eroded = _square_rims(_erode(half, s_rows), half) if max(s_t, s_b) >= 0.02 else half
    if s_b >= 0.03:
        # The flat underside's front rim is not part of the profile: the true foot ends higher.
        rim = int(round(float(half[int(0.75 * len(half)):].max()) * s_b))
        if cut_rows is not None:
            report["foot_shadow_rows_ignored"] = int(max(0, cut_rows - rim))
            rim = cut_rows
        if 0 < rim < len(rows) // 4:
            rows, eroded, centres, s_rows = rows[:-rim], eroded[:-rim], centres[:-rim], s_rows[:-rim]
    report.update(view_elevation_top=round(float(np.degrees(np.arcsin(s_t))), 1),
                  view_elevation_bottom=round(float(np.degrees(np.arcsin(s_b))), 1))
    R, Y, nr, ny = _profile(rows, eroded, 1.0)
    C = np.interp(Y, rows.astype(float), centres).astype(np.float32)
    S = np.interp(Y, rows.astype(float), s_rows).astype(np.float32)
    n = len(R)
    band_of = (np.arange(n) // BAND).astype(np.int32)
    nb = int(band_of[-1]) + 1
    kind = np.zeros(nb, dtype=np.int8)
    period = np.zeros(nb, dtype=np.float32)
    color = np.zeros((nb, 3), dtype=np.float32)
    shift = np.zeros(nb, dtype=np.int32)
    brick = np.zeros(nb, dtype=bool)
    vper = np.zeros(nb, dtype=np.int32)
    light = np.ones((nb, len(GAIN_ANGLES), 3), dtype=np.float32)
    rad = np.radians(GAIN_ANGLES)
    wall = (np.abs(ny) < 0.35) & (R > 6)
    lum_all = np.zeros((n, len(GAIN_ANGLES)), dtype=np.float32)
    for b0 in range(0, n, 256):
        sl = slice(b0, min(n, b0 + 256))
        cols = _sample(rgb, C[sl, None] + R[sl, None] * np.sin(rad)[None, :],
                       Y[sl, None] + (R[sl] * S[sl])[:, None] * np.cos(rad)[None, :])
        lum = _luma(cols)
        trend = _smooth_circ(lum.T, 30.0).T
        lum_all[sl] = _smooth_circ((lum / np.maximum(trend, 4.0)).T, 1.5).T
    for b in range(nb):
        sl = slice(b * BAND, min(n, (b + 1) * BAND))
        rr, yy, cc = R[sl], Y[sl], C[sl]
        cols = _sample(rgb, cc[:, None] + rr[:, None] * np.sin(rad)[None, :],
                       yy[:, None] + (rr * S[sl])[:, None] * np.cos(rad)[None, :])   # rows x angles x 3
        lum = _luma(cols)
        central = np.abs(GAIN_ANGLES) <= 50
        color[b] = np.median(cols[:, central].reshape(-1, 3), axis=0)
        if rr.max() < 3 or np.percentile(lum[:, central], 95) - np.percentile(lum[:, central], 5) < 22:
            kind[b] = 1
            light[b] = _smooth_circ(_robust_profile(cols), 5.0) / np.maximum(color[b], 4.0)
            continue
        colmean = cols.mean(axis=0)
        resid = lum - _luma(colmean)[None, :]
        explained = 1.0 - float(resid[:, central].var() / max(lum[:, central].var(), 1e-6))
        if explained >= 0.80:
            # Variation follows the angle only: either reflections on plain metal or glaze, or vertical
            # ribs/flutes/stripes. Only a regular repeat seen at least three times over the photographed front
            # is a pattern (it turns with the product); anything else is a reflection (it stays with the camera).
            per = _angular_period(lum_all[sl])
            if per and np.radians(per) * float(rr.mean()) >= 8.0:
                kind[b] = 2
                period[b], shift[b], brick[b], vper[b] = per, 0, True, 0
                light[b] = _smooth_circ(cols.mean(axis=0), 2 * per) / np.maximum(color[b], 4.0)
                continue
            kind[b] = 3
            light[b] = _smooth_circ(colmean, 3.0) / np.maximum(color[b], 4.0)
            continue
        found = _repeat(lum_all, sl.start, sl.stop, wall) if wall[sl].mean() > 0.8 else None
        # A real pattern element is at least a few pixels wide on the surface (not specular noise).
        if found and np.radians(found[0]) * float(rr.mean()) >= 8.0:
            kind[b] = 2
            period[b], shift[b], brick[b], vper[b] = found[0], found[1], found[3], found[4]
            light[b] = _smooth_circ(cols.mean(axis=0), 2 * found[0]) / np.maximum(color[b], 4.0)
            continue
        light[b] = _smooth_circ(_robust_profile(cols), 25.0) / np.maximum(color[b], 4.0)
        # A single feature at the front (a switch, a badge) on an otherwise plain surface: the flanks tell
        # what the rest of the band looks like.
        flanks = (np.abs(GAIN_ANGLES) >= 30) & (np.abs(GAIN_ANGLES) <= GOOD_ANGLE)
        flat = cols[:, flanks] / np.maximum(light[b][flanks], 0.15)[None]
        if np.percentile(_luma(flat), 95) - np.percentile(_luma(flat), 5) < 22:
            kind[b] = 4
            color[b] = np.median(flat.reshape(-1, 3), axis=0)
    # A pattern found above and below a short run of bands continues through it.
    b = 1
    while b < nb - 1:
        if kind[b] != 0 or kind[b - 1] != 2:
            b += 1
            continue
        e = b
        while e < nb and kind[e] == 0:
            e += 1
        if e < nb and kind[e] == 2 and e - b <= 3 and \
                abs(period[b - 1] - period[e]) <= 0.2 * max(period[b - 1], period[e]):
            kind[b:e] = 2
            period[b:e] = (period[b - 1] + period[e]) / 2
            shift[b:e] = shift[b - 1]
            brick[b:e] = brick[b - 1] and brick[e]
            vper[b:e] = vper[b - 1]
        b = e + 1
    # The edge band of a patterned surface (just under a rim) is often too mixed to measure on its own; it
    # takes its neighbour's repeat only where that repeat demonstrably explains its own photographed texture.
    def _explains(b, per, sh):
        rows_b = np.arange(b * BAND, min(n, (b + 1) * BAND))
        src = rows_b - int(sh)
        ok = (src >= 0) & (src < n)
        if ok.sum() < 8 or per <= 0:
            return False
        k = int(round(per / 0.5))
        centre = np.flatnonzero((GAIN_ANGLES >= -30) & (GAIN_ANGLES <= 30))
        centre = centre[(centre - k >= 0)]
        if len(centre) < 20:
            return False
        x = lum_all[rows_b[ok]][:, centre]
        y = lum_all[src[ok]][:, centre - k]
        x, y = x - x.mean(), y - y.mean()
        score = float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-6))
        return score >= 0.22
    for _ in range(2):
        for b in range(nb):
            if kind[b] != 0 or wall[b * BAND:min(n, (b + 1) * BAND)].mean() <= 0.8:
                continue
            for nbh in (b + 1, b - 1):
                if 0 <= nbh < nb and kind[nbh] == 2 and _explains(b, period[nbh], shift[nbh]):
                    kind[b], period[b], shift[b] = 2, period[nbh], shift[nbh]
                    brick[b], vper[b] = brick[nbh], vper[nbh]
                    break
    # One consistent repeat per continuous patterned surface (no seams between bands).
    seg_lo = np.arange(n, dtype=np.int32)
    seg_hi = np.arange(n, dtype=np.int32)
    b = 0
    while b < nb:
        if kind[b] != 2:
            b += 1
            continue
        e = b
        while e < nb and kind[e] == 2:
            e += 1
        period[b:e] = float(np.median(period[b:e]))
        mags = np.abs(shift[b:e])
        sign = 1 if (shift[b:e] >= 0).sum() * 2 >= (e - b) else -1
        shift[b:e] = sign * int(np.median(mags))
        brick[b:e] = bool(brick[b:e].mean() >= 0.5)
        vs = vper[b:e][vper[b:e] > 0]
        vper[b:e] = int(np.median(vs)) if len(vs) else 0
        lo, hi = b * BAND, min(n, e * BAND) - 1
        seg_lo[lo:hi + 1] = lo
        seg_hi[lo:hi + 1] = hi
        b = e
    # Soften light steps between neighbouring bands of the same surface (no horizontal banding).
    smoothed = light.copy()
    for b in range(1, nb - 1):
        if kind[b - 1] == kind[b] == kind[b + 1]:
            smoothed[b] = 0.25 * light[b - 1] + 0.5 * light[b] + 0.25 * light[b + 1]
    light = np.clip(smoothed, 0.15, 4.0)
    # Camera distance from perspective: the photo looks down more at the foot than at the top.
    height = float(rows[-1] - rows[0] + 1)
    t_t, t_b = np.tan(np.arcsin(s_t)), np.tan(np.arcsin(s_b))
    if t_b - t_t > 0.02:
        distance = float(np.clip(height / (t_b - t_t), 3.0 * height, 20.0 * height))
    else:
        distance = 9.0 * height
    el_centre = float(np.degrees(np.arctan((t_t + t_b) / 2.0)))
    report.update(view_distance_heights=round(distance / height, 2), view_elevation=round(el_centre, 1))
    report.update(bands=nb, plain=int(np.isin(kind, (1, 4)).sum()), repeating=int((kind == 2).sum()),
                  reflective=int((kind == 3).sum()), unknown=int((kind == 0).sum()))
    depth = _photo_depth(rgb.shape[:2], R, C, Y, S)
    return LatheModel(rgb, cx, int(rows[0]), int(rows[-1]), R, C, S, Y, nr, ny, band_of, kind, period, shift,
                      brick, vper, seg_lo, seg_hi, color, light, distance, el_centre, depth, report)


def _photo_depth(shape, R, C, Y, S):
    """Depth of the nearest surface for every photo pixel (smaller = nearer the photo's camera).

    Used like a shadow map: a texture lookup is only trusted when that photo pixel really shows the
    surface point being textured, and not a part in front of it (a stem in front of a base, for example).
    """
    h, w = shape
    depth = np.full(h * w, np.inf, dtype=np.float32)
    phi = np.radians(np.arange(-180.0, 180.0, 0.25))
    for start in range(0, len(R), 256):
        sl = slice(start, min(len(R), start + 256))
        r, c, y, sv = R[sl, None], C[sl, None], Y[sl, None], S[sl, None]
        x = c + r * np.sin(phi)[None, :]
        yy = y + r * sv * np.cos(phi)[None, :]
        d = -r * np.cos(phi)[None, :] * np.sqrt(1 - sv ** 2) + y * sv
        xi = np.round(x).astype(np.int64).ravel()
        yi = np.round(yy).astype(np.int64).ravel()
        ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
        np.minimum.at(depth, yi[ok] * w + xi[ok], np.broadcast_to(d, x.shape).ravel()[ok].astype(np.float32))
    return depth.reshape(h, w)


def _visible_in_photo(model, idx, phi_deg, tolerance=6.0):
    r, c, y, sv = model.prof_r[idx], model.prof_c[idx], model.prof_y[idx], model.prof_s[idx]
    p = np.radians(phi_deg)
    x = np.clip(np.round(c + r * np.sin(p)).astype(np.int64), 0, model.photo_depth.shape[1] - 1)
    yy = np.clip(np.round(y + r * sv * np.cos(p)).astype(np.int64), 0, model.photo_depth.shape[0] - 1)
    d = -r * np.cos(p) * np.sqrt(1 - sv ** 2) + y * sv
    return d <= model.photo_depth[yy, x] + tolerance


def _light(model, bands, phi_cam_deg):
    """Studio light (per band) seen at camera azimuth -> (..., 3)."""
    pos = (np.clip(phi_cam_deg, GAIN_ANGLES[0], GAIN_ANGLES[-1]) - GAIN_ANGLES[0]) / 0.5
    i0 = np.floor(pos).astype(np.int32)
    i1 = np.minimum(i0 + 1, len(GAIN_ANGLES) - 1)
    f = (pos - i0)[..., None]
    return model.band_light[bands, i0] * (1 - f) + model.band_light[bands, i1] * f


def _cap_ring_colour(model, idx):
    """Median photographed colour of each ring of an upward cap (the top of a base), cached per profile row."""
    cache = model.__dict__.setdefault("_cap_cache", {})  # kept off the JSON report
    need = [int(v) for v in np.unique(idx) if int(v) not in cache]
    if need:
        rows = np.array(need)
        phis = np.radians(np.arange(-80, 81, 5, dtype=np.float64))
        pr, pc, ps, py = (model.prof_r[rows][:, None], model.prof_c[rows][:, None],
                          model.prof_s[rows][:, None], model.prof_y[rows][:, None])
        ring = _sample(model.rgb, (pc + pr * np.sin(phis)).ravel(), (py + pr * ps * np.cos(phis)).ravel())
        ring = ring.reshape(len(rows), len(phis), 3)
        vis = _visible_in_photo(model, np.repeat(rows, len(phis)), np.tile(np.degrees(phis), len(rows)))
        vis = vis.reshape(len(rows), len(phis))
        for k, row in enumerate(need):
            pts = ring[k][vis[k]] if vis[k].sum() >= 5 else ring[k]
            cache[row] = np.median(pts, axis=0)
    return np.array([cache[int(v)] for v in idx])


def _drop_cap_reflections(model, idx, top):
    """A glossy top reflects the parts standing on it; a reflection belongs to the camera, not the surface,
    so it must not turn with the product. Bright outliers on a ring are replaced by that ring's own colour."""
    med = _cap_ring_colour(model, idx)
    bright = _luma(top) > _luma(med) + 22.0
    return np.where(bright[:, None], med, top)


def _surface_colour(model, idx, phi_obj, phi_cam):
    """Colour of profile samples idx at object azimuth phi_obj, seen at camera azimuth phi_cam (degrees).

    -> (RGB, known) where known is False where the photo cannot tell what is there.
    """
    bands = model.band_of[idx]
    kind = model.band_kind[bands]
    r = model.prof_r[idx]
    c = model.prof_c[idx]
    y = model.prof_y[idx]
    a = np.abs(phi_obj)
    lit_cam = _light(model, bands, phi_cam)
    # Real texture where the photo saw it well: remove the photo's light, apply the new camera's light.
    lit_obj = _light(model, bands, phi_obj)
    sv = model.prof_s[idx]
    po = np.radians(np.clip(phi_obj, -89, 89))
    direct = _sample(model.rgb, c + r * np.sin(po), y + r * sv * np.cos(po))
    direct = direct / np.maximum(lit_obj, 0.15) * lit_cam
    # Far side: continue a repeating pattern with its own measured repeat, inside the same surface.
    per = np.maximum(model.band_period[bands], 1e-3)
    turns = np.round(phi_obj / per)                      # whole repeats back to the photographed centre
    wrapped = phi_obj - turns * per
    step = model.band_shift[bands].astype(np.int64)
    brick = model.band_brick[bands]
    odd = (np.abs(turns) % 2).astype(np.int64)
    straight = idx - turns.astype(np.int64) * step
    vp = model.band_vperiod[bands].astype(np.int64)
    # Bring the source back next to the original height with whole vertical repeats of the pattern.
    straight = np.where(vp > 0, straight + np.round((idx - straight) / np.maximum(vp, 1)).astype(np.int64) * vp,
                        straight)
    up_src = np.where(brick, idx - odd * step, straight)
    down_src = np.where(brick, idx + odd * step, straight)
    lo, hi = model.seg_lo[idx], model.seg_hi[idx]
    inside = lambda v: (v >= lo) & (v <= hi)
    src = np.where(inside(up_src), up_src, down_src)
    for alt in (straight - vp, straight + vp):
        src = np.where(~inside(src) & (vp > 0) & inside(alt), alt, src)
    rep_ok = inside(src)
    src = np.clip(src, 0, len(model.prof_r) - 1)
    pw = np.radians(wrapped)
    rep = _sample(model.rgb, model.prof_c[src] + model.prof_r[src] * np.sin(pw),
                  model.prof_y[src] + model.prof_r[src] * model.prof_s[src] * np.cos(pw))
    rep = rep / np.maximum(_light(model, bands, wrapped), 0.15) * lit_cam
    plain = model.band_color[bands] * lit_cam
    # No pattern, not plain: assume the back mirrors the front (counted as inferred, not as photographed).
    pm = np.radians(np.sign(phi_obj) * np.clip(180.0 - a, 0, 89))
    mirror = _sample(model.rgb, c + r * np.sin(pm), y + r * sv * np.cos(pm))
    mirror = mirror / np.maximum(_light(model, bands, np.degrees(pm)), 0.15) * lit_cam
    # Mirroring keeps the general finish of the back, but never copies a one-off feature (a button, a logo,
    # a label) to the side the photo did not see: strong departures from the band's own colour are dropped.
    odd_feature = np.abs(_luma(mirror) - _luma(plain)) > 28.0
    mirror = np.where(odd_feature[:, None], plain, mirror)
    # Near the side the mirrored source is seen edge-on in the photo (stretched to streaks): fade to the band's
    # own plain finish there instead of copying streaks.
    graze = np.clip(((180.0 - a) - GOOD_ANGLE) / BLEND, 0.0, 1.0)[:, None]
    mirror = mirror * (1 - graze) + plain * graze
    far = np.where(((kind == 2) & rep_ok)[:, None], rep, np.where((kind == 0)[:, None], mirror, plain))
    w = np.clip((a - GOOD_ANGLE) / BLEND, 0.0, 1.0)[:, None]
    out = direct * (1 - w) + far * w
    # A surface facing up that the photo looked down onto (the top of a base) was seen all the way round.
    seen_top = (model.prof_ny[idx] < -0.6) & (sv >= 0.10)
    if seen_top.any():
        # Only where nothing stood in front of it in the photo.
        seen_top[seen_top] = _visible_in_photo(model, idx[seen_top], phi_obj[seen_top])
    if seen_top.any():
        pt = np.radians(phi_obj[seen_top])
        i = idx[seen_top]
        top = _sample(model.rgb, model.prof_c[i] + model.prof_r[i] * np.sin(pt),
                      model.prof_y[i] + model.prof_r[i] * model.prof_s[i] * np.cos(pt))
        top = _drop_cap_reflections(model, i, top)
        out[seen_top] = top / np.maximum(lit_obj[seen_top], 0.15) * lit_cam[seen_top]
    far_known = (kind != 0) & ((kind != 2) | rep_ok)
    known = far_known | (a <= GOOD_ANGLE + BLEND)
    seen_top_known = seen_top.copy()
    known = known | seen_top_known
    inferred = ~known
    known = known | (kind == 0)
    # A top facing up (a lampshade opening, a vase mouth) is only known when the photo looked down onto it.
    # Solid shoulders low on a product (the top of a base or plinth) are the exception.
    low = model.prof_y[idx] > model.y_top + 0.7 * (model.y_bottom - model.y_top)
    up = (model.prof_ny[idx] < -0.6) & (r > 0.15 * model.prof_r.max()) & (sv < 0.10) \
        & ~(low & np.isin(kind, (1, 3, 4)))
    known &= ~up
    # 1 = photographed or measured repeat, 0.35 = inferred by mirroring, 0 = unknown.
    certainty = np.where(~known, 0.0, np.where(inferred, 0.35, 1.0))
    return np.clip(out, 0, 255), certainty


def render(model, azimuth, elevation=None, *, density=1.25, supersample=1.5, max_unknown=0.08,
           mark_unknown=False):
    """-> (RGBA uint8 array cropped to the product, info). Raises Declined when too much would be unknown.

    elevation: camera elevation at the product's centre (degrees); None = the photo's own camera height.
    The camera keeps the photo's estimated distance, so perspective matches the real photo.
    """
    height = model.y_bottom - model.y_top + 1
    rmax = float(model.prof_r.max())
    if elevation is None:
        elevation = model.view_elevation
    distance = model.view_distance or 9.0 * max(height, 2 * rmax)
    cam = Camera(azimuth, elevation, distance)
    yc = (model.y_top + model.y_bottom) / 2.0
    span = 1.25 * max(height, 2 * rmax) + 40
    target = SplatTarget(span, span, 1.0, 0.0, 0.0, supersample)
    n = len(model.prof_r)
    sub = max(1, int(np.ceil(density * supersample)))
    full_phi = int(np.ceil(2 * np.pi * max(rmax, 1.0) * density * supersample))
    el = np.radians(elevation)
    unknown_w = total_w = 0.0
    for start in range(0, n, 48):
        idx = np.arange(start, min(n, start + 48))
        fi = (idx[:, None] + np.arange(sub)[None, :] / sub).ravel()
        fi = fi[fi <= n - 1]
        base = np.floor(fi).astype(int)
        frac = fi - base
        nxt = np.minimum(base + 1, n - 1)
        r = model.prof_r[base] * (1 - frac) + model.prof_r[nxt] * frac
        yv = model.prof_y[base] * (1 - frac) + model.prof_y[nxt] * frac - yc
        nr = model.prof_nr[base]
        ny = model.prof_ny[base]
        level = np.ceil(np.clip(r / max(rmax, 1.0), 0.02, 1.0) * 8) / 8
        for lv in np.unique(level):
            sel = np.flatnonzero(level == lv)
            m = max(64, int(full_phi * lv))
            pc = np.linspace(-np.pi, np.pi, m, endpoint=False)
            facing = nr[sel, None] * np.cos(pc)[None, :] * np.cos(el) - ny[sel, None] * np.sin(el)
            vis = facing > -0.02
            if not vis.any():
                continue
            ri, ci = np.nonzero(vis)
            pcv = pc[ci]
            rs = r[sel][ri]
            pts_cam = np.stack([rs * np.sin(pcv), yv[sel][ri], rs * np.cos(pcv)], axis=1)
            phi_cam = np.degrees(pcv)
            phi_obj = (phi_cam + azimuth + 180.0) % 360.0 - 180.0
            col, cert = _surface_colour(model, base[sel][ri], phi_obj, phi_cam)
            if mark_unknown:
                col[cert == 0] = (255, 0, 255)
                col[(cert > 0) & (cert < 1)] = (0, 200, 255)
            u, v, depth, _ = cam.to_camera(pts_cam @ cam.yaw)
            target.add(u, v, depth, col.astype(np.float32), distance)
            wgt = np.maximum(facing[ri, ci], 0) * rs
            unknown_w += float((wgt * (1.0 - cert)).sum())
            total_w += float(wgt.sum())
    out_size = int(round(span))
    rgba = target.finish(out_size, out_size)
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    if not len(xs):
        raise Declined("empty render")
    if ys.min() == 0 or xs.min() == 0 or ys.max() == rgba.shape[0] - 1 or xs.max() == rgba.shape[1] - 1:
        raise Declined("the view does not fit the frame")
    crop = rgba[max(0, ys.min() - 4): ys.max() + 5, max(0, xs.min() - 4): xs.max() + 5]
    unknown = unknown_w / max(total_w, 1e-6)
    info = {"azimuth": azimuth, "elevation": elevation, "unknown_fraction": round(unknown, 4)}
    if unknown > max_unknown:
        raise Declined(f"too much of this side is not visible in the photo ({unknown:.0%})")
    return crop, info


def source_elevation(model):
    """Camera elevation of the photo at the product's centre (degrees)."""
    return model.view_elevation


def self_check(model, rgba):
    """Re-render the photographed view and compare silhouettes: proves the reconstruction matches the photo."""
    crop, _ = render(model, 0.0, None, density=0.8, supersample=1.0, max_unknown=1.0)
    mask = np.asarray(rgba)[..., 3] >= 128
    ys, xs = np.nonzero(mask)
    # Rows of shadow that build() recognised under the foot are not product: leave them out of the comparison.
    bottom = ys.max() + 1 - int(model.report.get("foot_shadow_rows_ignored", 0))
    mask = mask[:bottom]
    ys, xs = np.nonzero(mask)
    ref = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8)
    got = (crop[..., 3] >= 128).astype(np.uint8)
    ys2, xs2 = np.nonzero(got)
    got = got[ys2.min():ys2.max() + 1, xs2.min():xs2.max() + 1]
    got = cv2.resize(got, (ref.shape[1], ref.shape[0]), interpolation=cv2.INTER_NEAREST)
    return float((ref & got).sum() / max((ref | got).sum(), 1))


def render_view(model, name):
    """Render one named view (see renderer.views). -> (RGBA array, info). Raises Declined."""
    from renderer import views
    if name not in views.VIEWS:
        raise Declined(f"unknown view {name}")
    reps = model.band_period[model.band_kind == 2]
    period = float(np.median(reps)) if len(reps) else 0.0
    az = views.azimuth_for(name, period)
    _, lift = views.VIEWS[name]
    img, info = render(model, az, model.view_elevation + lift)
    info.update(view=name, engine="lathe", pattern_period=round(period, 2))
    return img, info
