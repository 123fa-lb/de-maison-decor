# DEMAISON_INFOGRAPHIC_V5_THREE_DESIGNS
"""
ONE authoritative Gemini prompt for the Infographic category (pure functions, no API calls).

V5: exactly THREE premium designs (the nine V3/V4 compositions are retired). The seller's candle-holder
infographic is the quality benchmark - realistic setting, large grounded hero, circular detail close-ups, elegant
headline, readable headings with one short description - but WITHOUT any arrow, pointer, leader or connector line.

  TYPE 1  "lifestyle"  Luxury Lifestyle      real premium interior / tabletop, hero on the LEFT standing on a real
                                             surface, a column of 2-3 CIRCULAR detail close-ups on the RIGHT, centred
                                             serif headline + short subtitle at the top.
  TYPE 2  "editorial"  Premium Editorial     ivory / cream / beige magazine page, left-aligned masthead with a hairline
                                             rule, hero LARGE on the RIGHT, 2-3 numbered feature sections down the
                                             LEFT column with small rounded-rectangle detail crops.
  TYPE 3  "studio"     Luxury Studio         charcoal / dark neutral studio sweep, hero CENTRED in the upper part under
                                             controlled studio light, headline in light type centred BELOW the hero,
                                             a ROW of 2-3 square detail tiles with headings ALONG THE BOTTOM.

Every Generate / Regenerate click makes ONE image; the frontend sends design 0, 1, 2, ... and the family rotates
TYPE 1 -> TYPE 2 -> TYPE 3 -> TYPE 1 (starting from the type chosen in the dropdown).

Old theme values keep working: luxury -> lifestyle, story / minimal -> studio.
"""

from backend.services.photo_finish import FINISHING

DEFAULT_THEME = "lifestyle"

THEME_LABELS = {
    "lifestyle": "Luxury Lifestyle",
    "editorial": "Premium Editorial",
    "studio": "Luxury Studio",
}

FAMILY_ORDER = ("lifestyle", "editorial", "studio")

_ALIASES = {
    "lifestyle": "lifestyle", "luxury lifestyle": "lifestyle", "luxury": "lifestyle", "luxury e-commerce": "lifestyle",
    "luxury ecommerce": "lifestyle", "luxury_ecommerce": "lifestyle", "luxury-ecommerce": "lifestyle",
    "luxury product feature": "lifestyle", "type 1": "lifestyle", "type1": "lifestyle", "1": "lifestyle",
    "editorial": "editorial", "premium editorial": "editorial", "modern editorial": "editorial",
    "modern_editorial": "editorial", "modern-editorial": "editorial", "magazine": "editorial",
    "modern editorial / magazine": "editorial", "type 2": "editorial", "type2": "editorial", "2": "editorial",
    "studio": "studio", "luxury studio": "studio", "dark": "studio", "story": "studio", "storytelling": "studio",
    "visual storytelling": "studio", "detail": "studio", "product detail": "studio",
    "product detail / visual storytelling": "studio", "minimal": "studio", "minimal premium": "studio",
    "minimal_premium": "studio", "minimal-premium": "studio", "type 3": "studio", "type3": "studio", "3": "studio",
}


def resolve_theme(theme):
    """Free-form value from the form field -> one of THEME_LABELS (never raises)."""
    key = " ".join(str(theme or "").strip().lower().replace("_", " ").split())
    return _ALIASES.get(key, _ALIASES.get(key.replace(" ", "_"), DEFAULT_THEME))


LAYOUTS = {
    "lifestyle": {
        "type": 1,
        "name": "LUXURY LIFESTYLE",
        "variant": "A",
        "backdrop": "a real, calm, premium interior or tabletop setting that suits THIS product (for example a dining "
                    "table, sideboard or console), photographed like a high-end catalogue: soft natural window light, "
                    "the room softly blurred behind the product, true reflections and soft contact shadows. The mood is "
                    "warm but natural - NOT dramatic, NOT dark, NOT orange or golden-graded",
        "title": {"zone": (0.06, 0.03, 0.94, 0.17), "align": "centred",
                  "content": "an elegant serif headline (2-5 words) centred at the top, and directly below it one short "
                             "letter-spaced subtitle line (3-7 words)"},
        "hero": {"zone": (0.03, 0.19, 0.66, 0.97),
                 "content": "the product(s) LARGE and sharp, physically standing or lying on the real surface with "
                            "natural contact shadows - never floating; the hero group fills most of this zone"},
        "details": {"zone": (0.69, 0.19, 0.97, 0.95), "shape": "circle", "count": "two or three",
                    "arrangement": "stacked in one vertical column, evenly spaced",
                    "content": "each a round photographic magnifier with a thin light ring, showing one real feature; "
                               "under each circle a bold heading (1-3 words) and one short description line (3-7 words)"},
        "text": {"zone": (0.69, 0.19, 0.97, 0.95), "content": "the headings and descriptions belong to the circles"},
        "extras": {"zone": None, "content": "none"},
        "palette": "the product's own colours with soft warm-neutral surroundings",
        "avoid": "No white or plain catalogue background, no arrows or lines from the circles to the product, no icon "
                 "row, no badges.",
    },
    "editorial": {
        "type": 2,
        "name": "PREMIUM EDITORIAL",
        "variant": "A",
        "backdrop": "a refined ivory, cream or soft beige page colour chosen to flatter THIS product (a light "
                    "neutral, never pure white, never a busy scene), with a subtle real surface or soft shadow under "
                    "the product so it is grounded - a luxury magazine or premium catalogue spread",
        "title": {"zone": (0.05, 0.05, 0.47, 0.25), "align": "left-aligned",
                  "content": "an elegant serif masthead headline (2-5 words) left-aligned in the upper-left, a thin "
                             "hairline rule under it and one short subtitle line (3-7 words)"},
        "hero": {"zone": (0.49, 0.04, 0.98, 0.97),
                 "content": "the product(s) VERY LARGE on the right half, grounded with a soft shadow, filling most of "
                            "this zone; the hero is by far the largest element of the page"},
        "details": {"zone": (0.05, 0.29, 0.46, 0.96), "shape": "rounded rectangle", "count": "two or three",
                    "arrangement": "stacked in the left column, each beside its own numbered text block",
                    "content": "each feature section = a small rounded-rectangle close-up of one real feature, an index "
                               "numeral (01, 02, 03), a bold heading (1-3 words) and one short description line "
                               "(3-7 words); sections separated by hairline rules"},
        "text": {"zone": (0.05, 0.29, 0.46, 0.96), "content": "the numbered feature text sits beside each close-up"},
        "extras": {"zone": None, "content": "none"},
        "palette": "ivory / cream / beige with charcoal type and one muted accent taken from the product",
        "avoid": "No large empty areas, no small product, no arrows or pointer lines, no icon row, no badges.",
    },
    "studio": {
        "type": 3,
        "name": "LUXURY STUDIO",
        "variant": "A",
        "backdrop": "a seamless premium studio sweep in deep charcoal or another dark neutral that suits THIS product "
                    "(choose a lighter warm grey if the product itself is very dark), controlled softbox key light, "
                    "a subtle rim light and a soft floor reflection or contact shadow - true-to-life colours with a "
                    "neutral white balance, NO yellow or orange colour grading",
        "title": {"zone": (0.08, 0.64, 0.92, 0.75), "align": "centred below the hero",
                  "content": "a refined headline (2-5 words) in light, high-contrast type centred directly BELOW the "
                             "hero, with one short letter-spaced subtitle line (3-7 words) under it"},
        "hero": {"zone": (0.10, 0.04, 0.90, 0.62),
                 "content": "the product(s) LARGE and centred in the upper part of the frame, grounded on the studio "
                            "floor, lit to show the real material and finish; the hero group fills most of this zone"},
        "details": {"zone": (0.05, 0.77, 0.95, 0.97), "shape": "square tile with softly rounded corners",
                    "count": "two or three",
                    "arrangement": "side by side in ONE horizontal row along the bottom",
                    "content": "each tile a close-up of one real feature; directly under or beside each tile a bold "
                               "light heading (1-3 words) and one short description line (3-7 words)"},
        "text": {"zone": (0.05, 0.77, 0.95, 0.97), "content": "the headings and descriptions sit with their tiles"},
        "extras": {"zone": None, "content": "none"},
        "palette": "charcoal / dark neutral with light type; the product keeps its exact original colours",
        "avoid": "No arrows or pointer lines, no icon row, no badges, no neon or coloured gels.",
    },
}

VARIANTS = {key: [LAYOUTS[key]] for key in FAMILY_ORDER}           # one composition per type (V5)

# Product arrangement inside the hero, adapted to the product shape (from the free local product count).
ARRANGEMENTS = {
    "lifestyle": {
        "elongated_set": "laid naturally on the surface side by side in a gentle diagonal row, evenly spaced",
        "set": "grouped naturally on the surface, taller pieces behind, every piece fully visible",
        "tall": "standing upright on the surface, slightly off-centre, in a three-quarter view",
        "wide": "resting on the surface in a three-quarter view angled across the hero",
        "single": "on the surface in a three-quarter view",
        "unknown": "in the same arrangement as the reference photograph",
    },
    "editorial": {
        "elongated_set": "in a neat parallel diagonal row, evenly spaced, seen slightly from above",
        "set": "in one neat row ordered by height",
        "tall": "upright and centred in the hero zone, straight-on",
        "wide": "straight-on, centred and low in the hero zone",
        "single": "centred, seen slightly from above",
        "unknown": "in the same arrangement as the reference photograph",
    },
    "studio": {
        "elongated_set": "in a parallel row across the hero, evenly spaced, all pointing the same way",
        "set": "in a balanced, centred row, every piece fully visible",
        "tall": "upright and centred, straight-on",
        "wide": "centred, seen from a slightly elevated angle",
        "single": "centred, straight-on, slightly elevated",
        "unknown": "in the same arrangement as the reference photograph",
    },
}


def shape_class(count_result):
    """Product shape class from a product_count.CountResult (None/uncertain -> 'unknown')."""
    if count_result is None or not getattr(count_result, "confident", False) or not count_result.count:
        return "unknown"
    pieces = count_result.pieces or []
    elong = [float(p.get("elongation") or 0) for p in pieces]
    if count_result.count >= 2:
        return "elongated_set" if elong and min(elong) >= 2.5 else "set"
    box = (pieces[0].get("box") if pieces else None) or [0, 0, 1, 1]
    w, h = box[2] - box[0], box[3] - box[1]
    if h >= 1.4 * w:
        return "tall"
    if w >= 1.4 * h:
        return "wide"
    return "single"


def design_recipe(theme=None, design_index=0, count_result=None):
    """
    Deterministic design for one generation: family = FAMILY_ORDER[(start + index) % 3], so every Regenerate click
    moves to the next type (1 -> 2 -> 3 -> 1) and design 0 is the type chosen in the dropdown.
    """
    try:
        index = max(0, int(design_index or 0))
    except (TypeError, ValueError):
        index = 0
    start = FAMILY_ORDER.index(resolve_theme(theme))
    family = FAMILY_ORDER[(start + index) % 3]
    layout = LAYOUTS[family]
    cls = shape_class(count_result)
    return {"index": index, "family": family, "type": layout["type"], "variant": layout["variant"],
            "layout": layout, "shape_class": cls, "arrangement": ARRANGEMENTS[family][cls],
            "label": f"Type {layout['type']} {THEME_LABELS[family]}"}


def _pct(zone):
    l, t, r, b = zone
    return f"x {round(l * 100)}-{round(r * 100)}%, y {round(t * 100)}-{round(b * 100)}%"


def _blueprint(lay):
    return "\n".join([
        f"LAYOUT - TYPE {lay['type']}: {lay['name']} (positions are percent of the square canvas, x from the left, "
        "y from the top; follow this structure closely)",
        f"- Setting / background: {lay['backdrop']}.",
        f"- Title ({lay['title']['align']}, {_pct(lay['title']['zone'])}): {lay['title']['content']}.",
        f"- Hero ({_pct(lay['hero']['zone'])}): {lay['hero']['content']}.",
        f"- Detail close-ups ({_pct(lay['details']['zone'])}): {lay['details']['count']} {lay['details']['shape']} "
        f"element(s), {lay['details']['arrangement']}; {lay['details']['content']}.",
        f"- Palette: {lay['palette']}.",
        f"- {lay['avoid']}",
    ])


_INTRO = ("You are an art director producing ONE finished, photorealistic, premium e-commerce INFOGRAPHIC for a "
          "luxury home-decor brand, showing the real product(s) in the attached photographs. Quality target: a "
          "professionally art-directed catalogue page - realistic photography, a large hero, elegant typography, "
          "generous but not empty spacing.")

_DETAILS = """DETAIL CLOSE-UPS
- Each close-up is a PARTIAL, magnified view of a DIFFERENT real, clearly visible physical feature of a product that is already in the hero (pattern, cutwork, engraving, texture, rim, edge, joint, handle, finish). It is clearly an inset: it must never show a complete product, a second copy, or a product that is not in the set - close-ups never change the product count.
- Prefer genuinely distinctive features over plain surfaces; use two close-ups when only two genuine features exist.
- The hero shows every product exactly once - never a duplicate copy of a product anywhere in the image."""

_NO_ARROWS = """NO ARROWS OR CONNECTORS (strict)
- Do NOT draw any connector lines, leader lines, pointer lines, arrows, dots or endpoints anywhere - also no arrowheads, callout lines or dot-and-line marks running from a close-up or text to the product (the thin white lines from circles to the product in the benchmark reference are NOT allowed). Close-ups and text relate to the product only by position, grouping and headings. Hairline rules that separate text blocks are allowed; nothing may point at the product."""

_TYPOGRAPHY = """TYPOGRAPHY AND TEXT
- By default, use a short product title and at most three short feature labels, typically 1-3 words each. Skip marketing subtitles and extra descriptions. This rule overrides any blueprint suggestion to add copy; seller-supplied wording still takes priority.
- Set text large enough to read on a phone. Use a clean, clearly spaced typeface and safe margins.
- Decide the wording before rendering. Proofread every visible letter, including brand names, plural endings and compound words. Never abbreviate or partially spell words to squeeze text into a space. Use fewer words when space is tight."""

_TRUTH = """TRUTHFULNESS
- Use the seller's product name and feature wording below when given, character for character, without spelling changes or paraphrasing. Otherwise use a short neutral product name and clearly visible features. Omit angle, facet and side counts unless the original views establish them unambiguously. Never guess a named geometric shape from an oblique view.
- Never invent materials, certifications, specifications, durability, safety, food-safety, manufacturing or performance claims.
- Never print dimensions, sizes, weights, capacities, prices or any other numbers unless they appear in the seller's wording, and then copy them exactly.
- No star ratings, reviews, testimonials, seals, "best seller" or other badges, no promotional stickers and no icon rows.
- Index numerals 01/02/03 are allowed in the editorial layout."""

_QUALITY = """PRODUCT PROMINENCE AND REALISM
- The products are the hero: the hero group fills at least 80% of the hero zone's width or height and is by far the largest, sharpest element. Never shrink the products to make room for text.
- The products rest naturally on a real surface with believable contact shadows and reflections - never floating, never pasted-looking, true relative scale between the pieces and against the surroundings.
- Keep the original product colours and finish: neutral, true-to-life white balance; no heavy yellow, orange or teal grading; no oversaturated or cinematic backgrounds."""

_END = "Output: one square 1:1 image, one complete composition - no collage of alternatives, no multi-panel sheet, no border around the canvas."


def _arrangement_block(recipe):
    if recipe["shape_class"] == "unknown":
        return "PRODUCT ARRANGEMENT\n- Keep the products " + recipe["arrangement"] + ", large and clearly visible."
    return ("PRODUCT ARRANGEMENT (this design)\n- Arrange the products in the hero " + recipe["arrangement"] +
            ". Every product keeps its exact design and its true size relative to the others; the number of products "
            "never changes and no product is cropped.")


def build_infographic_prompt(note="", theme=None, count_result=None, design_index=0, item_names=None, n_refs=1,
                             wording=""):
    """
    One prompt for one design. `count_result` = product_count.CountResult of the first photo (or None);
    `item_names` = the seller's piece names (multi-item list); `n_refs` = number of reference photos attached;
    `wording` = the seller's own infographic text (used verbatim).
    """
    from backend.services.product_identity import identity_block
    recipe = design_recipe(theme, design_index, count_result)
    sections = [_INTRO,
                f"DESIGN: {recipe['label']}. Follow THIS layout; it is deliberately different from the other two types.",
                _blueprint(recipe["layout"]),
                _arrangement_block(recipe),
                identity_block(count_result, item_names, n_refs, purpose="hero photograph"),
                _DETAILS, _NO_ARROWS, _QUALITY, _TYPOGRAPHY, _TRUTH,
                "PRODUCT FINISH IN THE HERO AND DETAIL INSETS\n" + FINISHING]
    words = str(wording or "").strip()[:600]
    if words:
        sections.append("SELLER'S INFOGRAPHIC WORDING (copy verbatim; this is all the editorial text):\n" + words)
    cleaned = " ".join(str(note or "").split())[:600]
    if cleaned:
        sections.append("SELLER NOTES (verified facts; may be used for the title and features, add nothing beyond "
                        "them): " + cleaned)
    sections.append(_END)
    return "\n\n".join(sections)


# --------------------------------------------------------------------------------------
# Optional blind check of the finished infographic (DEMAISON_INFOGRAPHIC_VERIFY=1, off by default)
# --------------------------------------------------------------------------------------

def build_infographic_verify_prompt():
    return ("Review the FINAL image (the last image attached), an e-commerce infographic made from the ORIGINAL product "
            "photo (the first image). You are NOT told how many products to expect. Count what you actually see.\n"
            "Return JSON only: {\"original_product_count\": 0, \"hero_product_count\": 0, "
            "\"complete_products_in_detail_elements\": 0, \"products_match_original\": true, "
            "\"arrows_or_connector_lines\": false, \"issues\": [\"short notes\"]}\n"
            "hero_product_count = complete products in the main product photograph; "
            "complete_products_in_detail_elements = complete (not partial) products shown inside any circle, crop or "
            "panel; arrows_or_connector_lines = any arrow, pointer, leader or connector line.")


def compare_infographic(observed, expected_count=0):
    """-> list of issues (empty = passed). expected_count 0 = compare with the verifier's own original count."""
    if not isinstance(observed, dict):
        return ["The verifier did not return a readable answer"]
    issues = []
    try:
        original = int(observed.get("original_product_count"))
        hero = int(observed.get("hero_product_count"))
        extra = int(observed.get("complete_products_in_detail_elements") or 0)
    except (TypeError, ValueError):
        return ["The verifier did not return product counts"]
    want = expected_count or original
    if hero != want:
        issues.append(f"the main photograph shows {hero} product(s); {want} expected")
    if expected_count and original != expected_count:
        issues.append(f"the verifier counted {original} product(s) in the original photo; {expected_count} detected locally")
    if extra:
        issues.append(f"{extra} complete extra product(s) appear inside detail elements")
    if observed.get("products_match_original") is not True:
        issues.append("the products do not match the original photo")
    if observed.get("arrows_or_connector_lines") is not False:
        issues.append("arrows or connector lines are present")
    return issues


# Backward-compatible names: one prompt per type (design 0, no product count).
THEME_PROMPTS = {key: build_infographic_prompt("", key) for key in THEME_LABELS}
_PROMPT = THEME_PROMPTS[DEFAULT_THEME]
