"""Dimension image, drawn by code: exact numbers, no AI cost."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .local_tools import SIZE, LocalError, split_pieces, upright

FONTS = Path(__file__).parent / "fonts"
INK, GOLD, IVORY, MUTED = (43, 38, 33), (163, 122, 62), (247, 243, 235), (112, 102, 91)


def font(name, size):
    file = {"serif": "PlayfairDisplay_400Regular", "serif-bold": "PlayfairDisplay_600SemiBold", "sans": "Poppins_400Regular",
            "sans-mid": "Poppins_500Medium", "sans-bold": "Poppins_600SemiBold"}[name]
    return ImageFont.truetype(str(FONTS / f"{file}.ttf"), int(size))


def wrap(text, f, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and f.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines


def fit(text, name, size, width, max_lines, smallest=30):
    """Largest size at which text fits; never cuts the seller's words."""
    while True:
        f = font(name, size)
        lines = wrap(text, f, width)
        if (len(lines) <= max_lines and all(f.getlength(s) <= width for s in lines)) or size <= smallest:
            return f, lines
        size -= 3


def write(d, xy, lines, f, fill, anchor="la", gap=1.22):
    x, y = xy
    for s in lines:
        d.text((x, y), s, font=f, fill=fill, anchor=anchor)
        y += f.size * gap
    return y


# ---------------------------------------------------------------- dimensions

def number(v):
    try:
        n = float(str(v).strip().replace(",", "."))
    except ValueError:
        return None
    return n if 0 < n < 100000 else None


def label(v, unit, prefix=""):
    """'30 cm' with '11.8 in' below it (or the reverse for inches)."""
    main = f"{prefix}{v:g} {unit}"
    if unit == "in":
        return main, f"{v * 2.54:.1f}".rstrip("0").rstrip(".") + " cm"
    inches = v / 2.54 if unit == "cm" else v / 25.4
    return main, f"{inches:.1f}".rstrip("0").rstrip(".") + " in"


def measure(d, a, b, text, side, big):
    """A line with end bars between two points and its label on one side: below, left, above or right."""
    d.line([a, b], fill=INK, width=4)
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = max(1, (dx * dx + dy * dy) ** .5)
    ox, oy = -dy / n * 17, dx / n * 17
    for x, y in (a, b):
        d.line([(x - ox, y - oy), (x + ox, y + oy)], fill=INK, width=4)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    f1, f2 = font("sans-bold", big), font("sans", big * .72)
    if side == "below":
        d.text((mx, my + 24), text[0], font=f1, fill=INK, anchor="mt")
        d.text((mx, my + 24 + big * 1.12), text[1], font=f2, fill=MUTED, anchor="mt")
    elif side == "above":
        d.text((mx, my - 24 - big * .95), text[0], font=f1, fill=INK, anchor="mb")
        d.text((mx, my - 24), text[1], font=f2, fill=MUTED, anchor="mb")
    else:
        x, anchor = (mx - 28, "rm") if side == "left" else (max(a[0], b[0]) + 30, "lm")
        my = my if side == "left" else b[1]
        d.text((x, my - big * .5), text[0], font=f1, fill=INK, anchor=anchor)
        d.text((x, my + big * .55), text[1], font=f2, fill=MUTED, anchor=anchor)


def _plan(dims, long_piece, tall):
    """Which value goes on which line."""
    unit = dims.get("unit") if dims.get("unit") in ("cm", "mm", "in") else "cm"
    length, breadth, height, dia = (number(dims.get(k)) for k in ("length", "breadth", "height", "diameter"))
    if not any((length, breadth, height, dia)):
        raise LocalError("Enter at least one real measurement for the dimension image.")
    lines = {}
    if height:
        lines["v"] = label(height, unit)
    if long_piece and tall and length and not height:  # spoon, knife: length runs along the piece
        lines["v"], length = label(length, unit), None
        if breadth:
            lines["h"], breadth = label(breadth, unit), None
    if dia:
        lines["top" if (length or "h" in lines) else "h"] = label(dia, unit, "Ø ")
    if length:
        lines["h"] = label(length, unit)
    if breadth:
        lines["depth" if "h" in lines else "h"] = label(breadth, unit)
    return lines


def _real_height(it, lines):
    """Millimetres of the value on the vertical line, if there is one."""
    if "v" not in lines:
        return None
    return (number(it.get("height")) or number(it.get("length"))) * {"cm": 10, "in": 25.4}.get(it.get("unit"), 1 if it.get("unit") == "mm" else 10)


def dimension(product, items, title=""):
    """product: RGBA cut-out. items: one dict per piece, left to right (name, length, breadth, height, diameter, unit)."""
    pieces = [product] if len(items) == 1 else split_pieces(product, len(items))
    ready = []
    for piece, it in zip(pieces, items):
        piece, long_piece = upright(piece)
        ready.append((piece, it, _plan(it, long_piece, piece.height > piece.width)))

    n = len(ready)
    real = [_real_height(it, p[2]) for p, it in zip(ready, items)]
    if n > 1 and all(real):  # draw a 30 cm ladle taller than a 28 cm spoon even if the photo's perspective says otherwise
        unit_px = max(p[0].height / r for p, r in zip(ready, real))
        ready = [(p.resize((max(1, round(p.width * r * unit_px / p.height)), max(1, round(r * unit_px))),
                           Image.Resampling.LANCZOS), it, ln) for (p, it, ln), r in zip(ready, real)]
    rows = 1 if n <= 4 else 2
    per_row = -(-n // rows)
    big = {1: 58, 2: 50, 3: 44, 4: 38}.get(per_row, 34)
    canvas = Image.new("RGB", (SIZE, SIZE), "white")
    d = ImageDraw.Draw(canvas)
    top = 90
    if title:
        f, lines = fit(title, "serif", 74, SIZE - 300, 2)
        top = write(d, (SIZE // 2, 84), lines, f, INK, "ma") + 30
    cell_w, cell_h = (SIZE - 80) / per_row, (SIZE - top - 60) / rows
    left = big * 4.6 if any("v" in p[2] for p in ready) else 40
    right = big * 5.2 if any("depth" in p[2] for p in ready) else 40
    head = big * 3 if any("top" in p[2] for p in ready) else 20
    foot = big * 4.4 + (big * 1.6 if n > 1 else 0)
    room_w, room_h = cell_w - left - right, cell_h - head - foot
    scale = min(min(room_w / p[0].width, room_h / p[0].height) for p in ready)  # one scale keeps relative sizes true
    if room_w < 60 or room_h < 60:
        raise LocalError("Too many items for one clear dimension image. Use up to 8 items.")

    for i, (piece, it, lines) in enumerate(ready):
        row, col = divmod(i, per_row)
        in_row = min(per_row, n - row * per_row)
        x0 = 40 + (per_row - in_row) * cell_w / 2 + col * cell_w + left
        y0 = top + row * cell_h + head
        w, h = max(1, round(piece.width * scale)), max(1, round(piece.height * scale))
        x = round(x0 + (room_w - w) / 2)
        tallest = max(q[0].height for q in ready) * scale
        y = round(y0 + (room_h - tallest) / 2 + (0 if n == 1 else tallest - h))
        p = piece.resize((w, h), Image.Resampling.LANCZOS)
        canvas.paste(p, (x, y), p)
        gap = 42
        if "v" in lines:
            measure(d, (x - gap, y), (x - gap, y + h), lines["v"], "left", big)
        if "h" in lines:
            measure(d, (x, y + h + gap), (x + w, y + h + gap), lines["h"], "below", big)
        if "top" in lines:
            measure(d, (x, y - gap), (x + w, y - gap), lines["top"], "above", big)
        if "depth" in lines:
            run = min(max(w * .22, 90), 200)
            measure(d, (x + w + 26, y + h + 4), (x + w + 26 + run, y + h - run * .75), lines["depth"], "right", big)
        name = str(it.get("name") or "").strip()
        if n > 1 and name:
            f, s = fit(name, "sans-mid", big * .95, cell_w - 30, 1, 20)
            d.text((x + w / 2, y + h + gap + big * 2.7), s[0], font=f, fill=GOLD, anchor="mt")
    return canvas


# ---------------------------------------------------------------- set lying as in the photo

def _rotated_text(canvas, text, f, centre, angle, knockout=False):
    """Text turned to run along a line, centred on a point. knockout puts it on a white patch that breaks the line."""
    box = f.getbbox(text)
    pad = 14 if knockout else 4
    w, h = box[2] - box[0] + 2 * pad, box[3] - box[1] + 2 * pad
    ink, back = Image.new("L", (w, h), 0), Image.new("L", (w, h), 255 if knockout else 0)
    ImageDraw.Draw(ink).text((pad - box[0], pad - box[1]), text, font=f, fill=255)
    ink, back = (im.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC) for im in (ink, back))
    xy = (int(centre[0] - ink.width / 2), int(centre[1] - ink.height / 2))
    canvas.paste((255, 255, 255), xy, back)
    canvas.paste(INK, xy, ink)


def _unit_label(v, unit):
    return f"{v:g} {unit}"


def angled(product, items):
    """Every piece stays where it lies in the photo. A line along each piece gives its length and a line across its
    wider end gives its breadth, with the numbers written along the lines."""
    import numpy as np
    from scipy import ndimage

    side = SIZE - 2 * 300
    small = ImageOps_contain(product, side)
    canvas = Image.new("RGB", (SIZE, SIZE), "white")
    ox, oy = (SIZE - small.width) // 2, (SIZE - small.height) // 2
    canvas.paste(small, (ox, oy), small)
    alpha = np.asarray(small.getchannel("A")) > 110
    lab, n = ndimage.label(alpha)
    sizes = ndimage.sum_labels(alpha, lab, range(1, n + 1)) if n else []
    keep = [i + 1 for i, s in enumerate(sizes) if s >= max(sizes) * .06] if n else []
    if len(keep) != len(items):
        raise LocalError(f"You listed {len(items)} items but {len(keep)} separate piece(s) are visible in the photo. "
                         "Use a photo where the pieces do not touch, or correct the item list.")
    centres = ndimage.center_of_mass(alpha, lab, keep)
    order = [lb for _, lb in sorted(zip([c[1] for c in centres], keep))]
    d = ImageDraw.Draw(canvas)
    f = font("sans-bold", 50)
    gap, pad = 30, 48
    for lb, it in zip(order, items):
        ys, xs = np.where(lab == lb)
        pts = np.stack([xs + ox, ys + oy]).astype(float)
        mid = pts.mean(axis=1, keepdims=True)
        vals, vecs = np.linalg.eigh(np.cov(pts - mid))
        u = vecs[:, 1]
        v = np.array([-u[1], u[0]])
        if v.sum() < 0:  # lines go on the lower-right side of the piece
            v = -v
        t, s = u @ (pts - mid), v @ (pts - mid)
        lo, hi = t.min(), t.max()
        q = (hi - lo) * .25
        if np.ptp(s[t < lo + q]) > np.ptp(s[t > hi - q]):  # make t grow towards the wider end (bowl, head)
            u, t = -u, -t
            lo, hi = t.min(), t.max()
        m = mid[:, 0]
        point = lambda tt, ss: m + u * tt + v * ss  # noqa: E731
        angle = lambda w: (np.degrees(np.arctan2(-w[1], w[0])) + 90) % 180 - 90  # noqa: E731
        unit = it.get("unit") if it.get("unit") in ("cm", "mm", "in") else "cm"
        length = number(it.get("length")) or number(it.get("height"))
        breadth = number(it.get("breadth")) or number(it.get("diameter"))
        if length:
            off = s.max() + gap
            a, b = point(lo, off), point(hi, off)
            d.line([tuple(a), tuple(b)], fill=INK, width=4)
            _rotated_text(canvas, _unit_label(length, unit), f, point(lo + (hi - lo) * .6, off), angle(u), True)
        if breadth:
            head = t > hi - q
            at = hi + gap * .7
            a, b = point(at, s[head].min()), point(at, s[head].max())
            d.line([tuple(a), tuple(b)], fill=INK, width=4)
            _rotated_text(canvas, _unit_label(breadth, unit), f, point(at + pad, (s[head].min() + s[head].max()) / 2), angle(v))
    return canvas


def ImageOps_contain(img, side):  # noqa: N802
    k = min(side / img.width, side / img.height)
    return img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.Resampling.LANCZOS)
