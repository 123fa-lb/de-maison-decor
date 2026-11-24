# DEMAISON_INFOGRAPHIC_PROMPT_V5 + DEMAISON_INFOGRAPHIC_LAYOUTS_V2
"""
ONE authoritative Gemini prompt for the Infographic category (pure functions, no API calls).

V2 (layouts): the three options are now three structurally DIFFERENT compositions, not three colour
themes. Each one is defined as data (LAYOUTS: zones on the square canvas, the kind of detail element,
where the text sits, what extras exist) and the prompt's LAYOUT BLUEPRINT is generated from that data,
so the difference is explicit and testable:

  "luxury"    TYPE 1 - Luxury Product Feature: centred headline, hero in a softly blurred premium
              setting on the LEFT, a column of three CIRCULAR feature cards on the RIGHT, benefit bar.
  "editorial" TYPE 2 - Modern Editorial / Magazine: left-aligned oversized masthead, a tall
              RECTANGULAR hero frame bleeding off the right and bottom edges, ONE portrait detail crop
              and a numbered 01/02/03 feature list in the left column, paper-white page.
  "story"     TYPE 3 - Product Detail / Visual Storytelling: slim header strip, a FULL-WIDTH hero band
              across the top, a row of THREE SQUARE detail panels with information blocks underneath.

Shared, non-negotiable rules for every type: exact product fidelity, the product-set count block
(every product of a set, each exactly once - see product_count.py), detail panels are partial crops of
products already in the hero (never an extra product), NO arrows/connector/leader lines anywhere, no
invented claims or numbers.

An unknown or empty value resolves to "luxury" (the previous default), and the old value "minimal"
(V1 "Minimal Premium") now resolves to "story", so older clients keep working.
"""

DEFAULT_THEME = "luxury"

THEME_LABELS = {
    "luxury": "Luxury Product Feature",
    "editorial": "Modern Editorial / Magazine",
    "story": "Product Detail / Visual Storytelling",
}

_ALIASES = {
    "luxury": "luxury", "luxury e-commerce": "luxury", "luxury ecommerce": "luxury", "luxury_ecommerce": "luxury",
    "luxury-ecommerce": "luxury", "luxury product feature": "luxury", "type 1": "luxury", "type1": "luxury", "1": "luxury",
    "editorial": "editorial", "modern editorial": "editorial", "modern_editorial": "editorial",
    "modern-editorial": "editorial", "magazine": "editorial", "modern editorial / magazine": "editorial",
    "type 2": "editorial", "type2": "editorial", "2": "editorial",
    "story": "story", "storytelling": "story", "visual storytelling": "story", "detail": "story",
    "product detail": "story", "product detail / visual storytelling": "story", "type 3": "story", "type3": "story",
    "3": "story",
    # V1 compatibility: "Minimal Premium" was the third option before the layouts were redesigned.
    "minimal": "story", "minimal premium": "story", "minimal_premium": "story", "minimal-premium": "story",
}


def resolve_theme(theme):
    """Free-form value from the form field -> one of THEME_LABELS (never raises)."""
    key = " ".join(str(theme or "").strip().lower().split())
    return _ALIASES.get(key, DEFAULT_THEME)


# --------------------------------------------------------------------------------------
# Layout definitions (data). Zones are (left, top, right, bottom) fractions of the square canvas.
# --------------------------------------------------------------------------------------

LAYOUTS = {
    "luxury": {
        "type": 1,
        "name": "LUXURY PRODUCT FEATURE",
        "backdrop": "a rich, softly blurred premium home setting that suits THIS product, warm natural directional "
                    "light, realistic depth of field, true reflections and contact shadows",
        "title": {"zone": (0.08, 0.03, 0.92, 0.15), "align": "centred",
                  "content": "an elegant serif headline (max 5 words) centred at the top, with one short letter-spaced "
                             "descriptor line below it"},
        "hero": {"zone": (0.02, 0.16, 0.65, 0.98), "frame": "none (the products stand physically in the scene)",
                 "content": "the product(s), large, sharp and fully visible on a real surface"},
        "details": {"zone": (0.68, 0.18, 0.97, 0.94), "shape": "circle", "count": "three",
                    "arrangement": "stacked vertically in one column, evenly spaced",
                    "content": "each a round photographic magnifier with a thin light border showing one real feature, "
                               "with a short bold feature heading directly below it; each card stands on its own"},
        "text": {"zone": (0.68, 0.18, 0.97, 0.94), "content": "the feature headings belong to the circular cards "
                 "(no separate text column)"},
        "extras": {"zone": None, "content": "none - no icon row, no benefit bar, no small print"},
        "palette": "warm, rich and premium, taken from the product and the setting",
        "avoid": "NO white or plain catalogue background, NO white side panel, NO flat template look.",
    },
    "editorial": {
        "type": 2,
        "name": "MODERN EDITORIAL / MAGAZINE",
        "backdrop": "a calm, solid paper-white or warm greige PAGE (not a room scene); the only photography sits "
                    "inside the hero frame and the detail crop, shot on a refined tonal set such as a softly lit "
                    "plaster wall, stone plinth or matte paper sweep",
        "title": {"zone": (0.05, 0.04, 0.62, 0.20), "align": "left-aligned",
                  "content": "a small uppercase kicker line, then an OVERSIZED high-contrast serif headline set over two "
                             "lines and aligned to the left margin, then one thin horizontal rule"},
        "hero": {"zone": (0.46, 0.22, 1.00, 1.00), "frame": "a tall RECTANGULAR photograph frame that bleeds off the "
                 "right and bottom edges of the canvas (no border, no rounded corners)",
                 "content": "the product(s) on the tonal set, large and sharp, filling the frame"},
        "details": {"zone": (0.05, 0.25, 0.40, 0.56), "shape": "rectangle", "count": "one",
                    "arrangement": "a single portrait (4:5) photograph in the left column, aligned to the left margin",
                    "content": "one crisp, tightly cropped detail photograph of the most distinctive real feature"},
        "text": {"zone": (0.05, 0.60, 0.42, 0.96),
                 "content": "a numbered feature list: two or three entries, each a large serif numeral (01, 02, 03) and "
                            "a short bold heading, separated by hairline rules"},
        "extras": {"zone": None, "content": "none - generous empty page space between the columns is part of the design"},
        "palette": "two or three restrained tones: the page colour, near-black type and one accent from the product",
        "avoid": "Do NOT use a centred title, do NOT use circles or round magnifiers, do NOT use an icon row, do NOT use "
                 "a blurred room scene, and do NOT put the product on the left. This must read as a magazine page.",
    },
    "story": {
        "type": 3,
        "name": "PRODUCT DETAIL / VISUAL STORYTELLING",
        "backdrop": "a clean light-neutral seamless studio sweep (warm white to pale stone) with a soft realistic "
                    "contact shadow; no room scene and no props",
        "title": {"zone": (0.05, 0.03, 0.95, 0.11), "align": "left-aligned header strip",
                  "content": "a header strip: the product name in a clean bold sans-serif on the left, a short "
                             "two-to-four-word theme line on the right, one hairline rule underneath"},
        "hero": {"zone": (0.00, 0.12, 1.00, 0.60), "frame": "a FULL-WIDTH horizontal hero band across the canvas",
                 "content": "the product(s) centred in the band, large, sharp and fully visible"},
        "details": {"zone": (0.04, 0.63, 0.96, 0.86), "shape": "square panel", "count": "three",
                    "arrangement": "one horizontal ROW of three equal square panels with small rounded corners and even "
                                   "gutters, ordered left to right as a short story (material, craftsmanship, finish or use)",
                    "content": "each a sharp macro photograph of a DIFFERENT real feature"},
        "text": {"zone": (0.04, 0.87, 0.96, 0.98),
                 "content": "one short bold heading under each panel, aligned to that panel, with hairline vertical "
                            "dividers between the three headings"},
        "extras": {"zone": None, "content": "none - no icons, no badges"},
        "palette": "light and neutral with one accent colour taken from the product",
        "avoid": "Do NOT put the hero on the left, do NOT use a right-hand column, do NOT use circles or round "
                 "magnifiers, do NOT use an icon row and do NOT use a blurred room scene.",
    },
}

# --------------------------------------------------------------------------------------
# DEMAISON_INFOGRAPHIC_DESIGNS_V3: the three types are STARTING design FAMILIES. Each family has three
# structurally different compositions (A = the LAYOUTS entry above, then B and C), so consecutive
# regenerations never repeat a composition: the family changes on every click and, when the cycle comes
# back to a family, its next composition and a different product arrangement are used.
# --------------------------------------------------------------------------------------

FAMILY_ORDER = ("luxury", "editorial", "story")

_VARIANTS_EXTRA = {
    "luxury": [
        {"variant": "B", "name": "LUXURY PRODUCT FEATURE - mirrored feature cards",
         "backdrop": "a warm, softly blurred premium interior that suits THIS product (a different room and light "
                     "direction from a plain centred scene), realistic depth of field and contact shadows",
         "title": {"zone": (0.04, 0.03, 0.66, 0.15), "align": "left-aligned over the scene",
                   "content": "a bold serif headline (max 5 words) aligned to the left margin, one short descriptor line "
                              "below it"},
         "hero": {"zone": (0.34, 0.16, 1.00, 1.00), "frame": "none (the products stand in the scene, bleeding off the "
                  "right edge is allowed for the background only, never for a product)",
                  "content": "the product(s) large and sharp on a real surface, occupying the right two thirds"},
         "details": {"zone": (0.03, 0.20, 0.31, 0.94), "shape": "rounded card", "count": "two or three",
                     "arrangement": "stacked vertically in a LEFT column, each a softly translucent rounded card",
                     "content": "each card holds a small square detail crop on top and a bold heading underneath"},
         "text": {"zone": (0.03, 0.20, 0.31, 0.94), "content": "the headings inside the cards"},
         "extras": {"zone": None, "content": "none"},
         "palette": "deep, warm tones from the setting with the product's own metal or colour as the accent",
         "avoid": "Do NOT put the hero on the left, do NOT use round magnifiers, do NOT centre the title."},
        {"variant": "C", "name": "LUXURY PRODUCT FEATURE - full-bleed hero with feature band",
         "backdrop": "a full-bleed premium scene filling the whole upper canvas, dramatic but natural light, soft "
                     "dark gradient at the lower edge of the photograph",
         "title": {"zone": (0.05, 0.58, 0.70, 0.76), "align": "left-aligned, overlaid low on the photograph",
                   "content": "a large light-coloured serif headline (max 4 words) on the dark gradient, one short "
                              "descriptor line under it"},
         "hero": {"zone": (0.00, 0.00, 1.00, 0.57), "frame": "a full-bleed photograph across the top of the canvas",
                  "content": "the product(s) large and sharp in the upper scene"},
         "details": {"zone": None, "shape": "none", "count": "zero",
                     "arrangement": "no detail images - the features are text only",
                     "content": "-"},
         "text": {"zone": (0.03, 0.80, 0.97, 0.98),
                  "content": "a solid dark feature band with three short bold feature headings side by side, separated "
                             "by thin vertical dividers, light text on the dark band"},
         "extras": {"zone": None, "content": "none"},
         "palette": "dark and warm with light type",
         "avoid": "Do NOT use circles, crops or panels, do NOT add a right-hand column, do NOT add icons."},
    ],
    "editorial": [
        {"variant": "B", "name": "MODERN EDITORIAL / MAGAZINE - landscape spread",
         "backdrop": "a paper-white page; the photograph sits in a wide landscape frame across the top",
         "title": {"zone": (0.05, 0.64, 0.52, 0.84), "align": "left-aligned below the photograph",
                   "content": "a small uppercase kicker, then an oversized two-line serif headline"},
         "hero": {"zone": (0.00, 0.00, 1.00, 0.60), "frame": "a wide LANDSCAPE photograph frame bleeding off the top, "
                  "left and right edges",
                  "content": "the product(s) on a tonal stone or plaster set, large and sharp"},
         "details": {"zone": None, "shape": "none", "count": "zero",
                     "arrangement": "no detail images", "content": "-"},
         "text": {"zone": (0.56, 0.64, 0.96, 0.96),
                  "content": "a right-hand numbered list: three entries, each a large serif numeral (01, 02, 03) and a "
                             "short bold heading, separated by hairline rules"},
         "extras": {"zone": None, "content": "none - the white page below the photograph is part of the design"},
         "palette": "paper white, near-black type, one accent from the product",
         "avoid": "Do NOT use circles, do NOT use a blurred room scene, do NOT centre the headline."},
        {"variant": "C", "name": "MODERN EDITORIAL / MAGAZINE - cover page",
         "backdrop": "a warm greige page like a magazine cover",
         "title": {"zone": (0.04, 0.02, 0.96, 0.17), "align": "centred masthead across the full width",
                   "content": "one very large high-contrast serif word or short phrase (max 3 words) as a masthead, "
                              "a thin rule and a small uppercase line below it"},
         "hero": {"zone": (0.10, 0.19, 0.90, 0.86), "frame": "a large framed photograph with a thin inset border",
                  "content": "the product(s) centred, large and sharp on a tonal set"},
         "details": {"zone": None, "shape": "none", "count": "zero", "arrangement": "no detail images", "content": "-"},
         "text": {"zone": (0.04, 0.88, 0.96, 0.98),
                  "content": "three short bold feature headings in three columns along the bottom, each preceded by a "
                             "small serif numeral"},
         "extras": {"zone": None, "content": "none"},
         "palette": "greige, near-black and one accent from the product",
         "avoid": "Do NOT use circles or panels, do NOT use a left-hand text column, do NOT use a room scene."},
    ],
    "story": [
        {"variant": "B", "name": "PRODUCT DETAIL / VISUAL STORYTELLING - feature spotlight above the hero",
         "backdrop": "a light seamless studio sweep, soft contact shadow, no props",
         "title": {"zone": (0.04, 0.02, 0.96, 0.10), "align": "header strip",
                   "content": "the product name in a bold sans-serif on the left and a two-to-four-word theme line on "
                              "the right, one hairline rule underneath"},
         "hero": {"zone": (0.00, 0.52, 1.00, 1.00), "frame": "open studio space across the whole lower half",
                  "content": "the product(s) large and sharp, standing on the sweep, filling the width"},
         "details": {"zone": (0.52, 0.12, 0.97, 0.50), "shape": "large square tile", "count": "one",
                     "arrangement": "ONE large square spotlight tile in the upper right, square corners",
                     "content": "a dramatic macro photograph of the single most distinctive real feature"},
         "text": {"zone": (0.04, 0.14, 0.48, 0.48),
                  "content": "two or three large bold feature headings stacked on the left, each with a short coloured "
                             "accent bar before it"},
         "extras": {"zone": None, "content": "none"},
         "palette": "light neutral with one accent colour taken from the product",
         "avoid": "Do NOT use circles, do NOT put the hero at the top or in a side column, do NOT use a row of small "
                  "panels, do NOT use a room scene."},
        {"variant": "C", "name": "PRODUCT DETAIL / VISUAL STORYTELLING - details first, hero below",
         "backdrop": "a pale stone background with tiles separated by even white gutters, softly lit studio surfaces",
         "title": {"zone": (0.04, 0.88, 0.96, 0.98), "align": "bottom band, left-aligned",
                   "content": "the product name in a bold sans-serif on the left and two short feature headings on the "
                              "right separated by a thin divider"},
         "hero": {"zone": (0.03, 0.36, 0.97, 0.86), "frame": "a wide landscape tile across the lower-middle of the "
                  "canvas, softly rounded corners",
                  "content": "the product(s) large and sharp on a light studio surface, filling the tile's width"},
         "details": {"zone": (0.03, 0.03, 0.97, 0.33), "shape": "landscape tile", "count": "two",
                     "arrangement": "two equal LANDSCAPE tiles side by side across the TOP of the canvas, softly rounded "
                                    "corners - the story opens with the details, then reveals the whole product",
                     "content": "each a macro photograph of a DIFFERENT real feature, no text inside the tile"},
         "text": {"zone": (0.04, 0.88, 0.96, 0.98), "content": "all text in the bottom band"},
         "extras": {"zone": None, "content": "none"},
         "palette": "pale stone, white gutters, near-black type",
         "avoid": "Do NOT use circles, do NOT put the title at the top, do NOT use a side column, do NOT use a room "
                  "scene."},
    ],
}

VARIANTS = {key: [dict(LAYOUTS[key], variant="A")] + _VARIANTS_EXTRA[key] for key in FAMILY_ORDER}
for _key in FAMILY_ORDER:
    for _v in VARIANTS[_key][1:]:
        _v.setdefault("type", LAYOUTS[_key]["type"])

# Product arrangements, chosen from the product's real shape (product_count result). Rearranging is a
# composition choice only: every product keeps its exact design, and the count never changes.
ARRANGEMENTS = {
    "elongated_set": [
        "parallel diagonal row, evenly spaced, all pieces at the same angle, filling the hero",
        "fanned out in a gentle arc from a common point near the bottom of the hero, never overlapping",
        "laid flat side by side in a straight vertical row, seen from slightly above",
        "staggered diagonal cascade, each piece slightly offset from the last, never overlapping",
    ],
    "set": [
        "grouped in a natural cluster, the tallest piece at the back, every piece fully visible",
        "lined up left to right in order of height, evenly spaced",
        "staggered triangle composition, one piece in front and two behind, every piece fully visible",
    ],
    "tall": ["upright, slightly off-centre, three-quarter view", "upright and centred, straight-on view",
             "upright, seen from a slightly lower angle that emphasises its height"],
    "wide": ["three-quarter view angled across the hero", "straight-on view, centred and low in the hero",
             "seen from slightly above at about 30 degrees"],
    "single": ["three-quarter view, centred", "seen from slightly above at about 30 degrees",
               "straight-on view with generous space around it"],
    "unknown": ["the same arrangement and viewing angle as in the reference photograph"],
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
    Deterministic design for one generation.
      family      = FAMILY_ORDER[(start + index) % 3]  -> changes on EVERY regeneration
      composition = VARIANTS[family][((start + index) // 3) % 3] -> a new composition each time a family returns
      arrangement = ARRANGEMENTS[shape class][index % k], never the same as the previous index when k > 1
    """
    try:
        index = max(0, int(design_index or 0))
    except (TypeError, ValueError):
        index = 0
    start = FAMILY_ORDER.index(resolve_theme(theme))
    step = start + index
    family = FAMILY_ORDER[step % 3]
    variants = VARIANTS[family]
    layout = variants[(step // 3) % len(variants)]
    cls = shape_class(count_result)
    options = ARRANGEMENTS[cls]
    arrangement = options[index % len(options)]
    return {"index": index, "family": family, "type": LAYOUTS[family]["type"], "variant": layout["variant"],
            "layout": layout, "shape_class": cls, "arrangement": arrangement,
            "label": f"Type {LAYOUTS[family]['type']} {THEME_LABELS[family]} - composition {layout['variant']}"}


def _pct(zone):
    if not zone:
        return "-"
    l, t, r, b = zone
    return f"x {round(l * 100)}-{round(r * 100)}%, y {round(t * 100)}-{round(b * 100)}%"


def _blueprint(key):
    lay = key if isinstance(key, dict) else LAYOUTS[key]
    lines = [f"LAYOUT BLUEPRINT - TYPE {lay['type']}: {lay['name']} (positions are percent of the square canvas, "
             "x from the left edge, y from the top edge; follow this structure closely)",
             f"- Page / background: {lay['backdrop']}.",
             f"- Title ({lay['title']['align']}, {_pct(lay['title']['zone'])}): {lay['title']['content']}.",
             f"- Hero ({_pct(lay['hero']['zone'])}, {lay['hero']['frame']}): {lay['hero']['content']}.",
             (f"- Detail elements ({_pct(lay['details']['zone'])}): {lay['details']['count']} "
              f"{lay['details']['shape']} element(s), {lay['details']['arrangement']}; {lay['details']['content']}."
              if lay['details']['zone'] else "- Detail elements: none in this composition (no circles, crops or panels)."),
             f"- Feature text ({_pct(lay['text']['zone'])}): {lay['text']['content']}.",
             f"- Extras ({_pct(lay['extras']['zone'])}): {lay['extras']['content']}.",
             f"- Palette: {lay['palette']}."]
    if lay["avoid"]:
        lines.append("- " + lay["avoid"])
    return "\n".join(lines)


_INTRO = ("You are an art director producing ONE finished, premium, photorealistic e-commerce INFOGRAPHIC for the real "
          "product shown in the attached photographs. The photographs are the only source of truth for what the "
          "product looks like.")

_FIDELITY = """PRODUCT FIDELITY
- Keep the exact silhouette, proportions, colours, materials, finish, number of parts, patterns and engravings of every real product. Do not redesign, simplify or idealise them and do not invent parts.
- Show exactly as many products/pieces as the photographs show, never a duplicate copy of a product."""

_DETAIL_RULES = """DETAIL ELEMENTS (circles, crops or panels)
- Each detail element is a PARTIAL close view of a DIFFERENT real, clearly visible physical feature of a product that is already shown in the hero (same shape, same pattern, same colours, same part). It must never show a complete product, a second copy of a product, or any product that is not in the set - the detail elements never change the product count.
- Prefer genuinely distinctive features (pattern, cutwork, engraving, dial, texture, hardware, joinery, edge, finish) over plain surfaces. Use fewer detail elements if fewer genuine features exist.
- Detail elements, text and the hero never overlap each other. Each heading names the exact detail shown."""

_NO_ARROWS = """NO ARROWS OR CONNECTORS (strict, all infographic types)
- Do NOT draw any connector lines, leader lines, pointer lines, arrows, dots or endpoints anywhere - also no arrowheads, callout lines or lines running from a detail element or text to the product (the reference style with thin white lines from circles to the product is NOT allowed). Detail elements and text are associated with the product only by their position, grouping and headings. Hairline rules and dividers that separate text blocks are allowed; nothing may point at the product."""

_READABILITY = """MOBILE READABILITY AND PRODUCT PROMINENCE (shoppers see this image on a phone, about 400 pixels wide)
- The products are the hero: the product group fills at least 80 percent of the hero zone's width or height and is by far the largest, sharpest element on the canvas. Never shrink the products to make room for text or detail elements.
- Text is short and LARGE: the headline letters are at least 6 percent of the canvas height; every feature heading is bold, at least 3.5 percent of the canvas height and high-contrast against a calm background. No paragraphs, no descriptions under the headings, no small captions, no fine print, no icon row with captions.
- At most three features in total, and at most two detail elements when the set has four or more products. At most 18 visible words on the whole image."""

_TYPOGRAPHY = """TYPOGRAPHY
- Use the seller-provided product name only if one is given below; otherwise a short, truthful generic title for the product type.
- Headline max 5 words; each feature heading max 3 simple, common words. Every word correctly spelled letter by letter (double-check long words), no garbled, cropped or overlapping text, all text inside safe margins, one consistent type system."""

_TRUTH = """TRUTHFULNESS
- Never invent materials, certifications, performance or marketing claims (for example waterproof, durable, handcrafted, BPA-free, perfect for gifting) unless the seller notes below state them; otherwise describe only what is visibly true. If unsure, omit the words.
- No star ratings, reviews, testimonials, seals, "best seller" or other badges and no promotional stickers or prices: marketplace image rules forbid them and they cheapen a premium page.
- Never print dimensions, sizes, weights, capacities, prices, quantities or any other numbers unless they appear in the seller notes below, and then copy them exactly with a period as the decimal separator. Index numerals such as 01/02/03 are allowed in the editorial layout."""

_END = "Output: one square 1:1 image, one complete composition only - no collage of alternatives, no multi-page sheet, no border around the canvas."


def _arrangement_block(recipe):
    if recipe["shape_class"] == "unknown":
        return ("PRODUCT ARRANGEMENT\n- Keep the products in " + recipe["arrangement"] + ", seen clearly and large.")
    return ("PRODUCT ARRANGEMENT (this design)\n- Arrange the products in the hero as follows: " + recipe["arrangement"] +
            ". Every product keeps its exact design and size relative to the others; the number of products never "
            "changes and no product is cropped by the frame.")


def _compose(key, count_block="", recipe=None):
    recipe = recipe or design_recipe(key, 0, None)
    sections = [_INTRO,
                f"DESIGN {recipe['index'] + 1}: {recipe['label']}. Follow THIS composition exactly; it is deliberately "
                "different from the other designs of this product.",
                _blueprint(recipe["layout"]), _arrangement_block(recipe), _FIDELITY]
    if count_block:
        sections.append(count_block)
    sections += [_DETAIL_RULES, _NO_ARROWS, _READABILITY, _TYPOGRAPHY, _TRUTH, _END]
    return "\n\n".join(sections)


THEME_PROMPTS = {key: _compose(key) for key in THEME_LABELS}
# Backward-compatible name: the default prompt.
_PROMPT = THEME_PROMPTS[DEFAULT_THEME]


def build_infographic_prompt(note="", theme=None, count_result=None, design_index=0):
    """
    `count_result` (optional) is a product_count.CountResult for the first reference photo: its PRODUCT SET /
    PRODUCT COUNT block is inserted and it drives the product arrangement. `design_index` 0 = the first design
    of the chosen family; every regeneration passes the next index (see design_recipe).
    """
    key = resolve_theme(theme)
    recipe = design_recipe(key, design_index, count_result)
    block = ""
    if count_result is not None:
        from backend.services.product_count import set_block
        block = set_block(count_result, purpose="hero photograph")
    if not block and recipe["index"] == 0 and recipe["shape_class"] == "unknown":
        prompt = THEME_PROMPTS[key]
    else:
        prompt = _compose(key, block, recipe)
    cleaned = " ".join(str(note or "").split())[:600]
    if cleaned:
        prompt += ("\n\nSELLER NOTES (verified facts only; may be used for the title and headings; "
                   "do not add claims beyond them): " + cleaned)
    return prompt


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
