"""Camera views offered for White Background images, shared by every engine.

The real uploaded photo is always the front/hero view; engines only create the other camera positions.
Elevations are relative to the photo's own camera height, so every view looks shot on the same stand.
"""

VIEWS = {
    # name: (azimuth degrees, elevation added to the photo's camera height, degrees)
    "three_quarter": (40.0, 0.0),
    "side": (90.0, 0.0),
    "high_angle": (30.0, 22.0),
}

ORDER = ("three_quarter", "side", "high_angle")


def azimuth_for(name, pattern_period=0.0):
    """Azimuth for a view, nudged so a repeating pattern does not land exactly on itself.

    Turning a lamp shade with a 20-degree motif by exactly 40 degrees would show the same picture again, which
    is not a new view. The nudge keeps the camera within 10 degrees of the nominal position.
    """
    az, _ = VIEWS[name]
    if pattern_period and pattern_period > 2.0:
        best, score = az, -1.0
        for delta in range(-10, 11):
            cand = az + delta
            phase = (cand / pattern_period) % 1.0
            off = min(phase, 1.0 - phase)          # 0 = same picture, 0.5 = half a motif away
            s = off - 0.002 * abs(delta)
            if s > score:
                best, score = cand, s
        return float(best)
    return az
