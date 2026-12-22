"""All wording sent to the image model lives here. Edit this file to change the look."""

PHOTO_LOOK = """
PHOTOGRAPHIC LOOK (most important): this must look like a real photograph taken by a professional Indian product
photographer for an Indian home-decor brand, not an AI image or a 3D render. Full-frame camera, 50-100mm lens, f/8,
ISO 100, tripod, neutral white balance. Real light falloff, believable reflections of a real room or softbox, true
contact shadows, natural micro-texture and tiny real-world imperfections. Avoid: plastic or waxy smoothness, glow,
bloom, HDR look, over-sharpening, oversaturated colour, fantasy lighting, perfect symmetry, floating objects,
watermark, logos, and any text that is not asked for.
"""

FIDELITY = """
PRODUCT FIDELITY: the attached photos show the seller's real product and are the only source of truth. Keep the exact
shape, proportions, number of pieces, colours, material, pattern, motifs, joints and any printed text or branding.
Do not redesign it, add parts, remove parts or swap it for a similar product. Surfaces not visible in the photos are
the plain, logical continuation of the design, without new decoration.
The product is always one whole, solid object: never cut it, slice it, punch holes or openings through it, or let the
background show through any part that is solid in the photos.
Props that suit the scene (a hot drink in a cup, flowers in a vase, a lit candle in a holder) may be used, but only
where they really belong: steam rises softly only from the surface of a hot drink inside an open cup or pot, smoke
only from a lit incense stick or wick, water only inside a vessel. Never let steam, smoke, liquid or light come out
of the product's body, walls, handle, base or any solid part, and never make the product look broken or leaking.
COLOUR MATCH: the product's colours, tones and finish must match the photos exactly (same hue, same depth, same
gloss or matte). Correct only an obvious phone colour cast; never recolour, tint, warm up or brighten the product
itself to suit the scene.
"""

STRAIGHTEN = """
THE UPLOADED PHOTOS MAY BE POOR: tilted, rotated, shot at an odd angle, badly lit, on a messy background or with a
phone shadow. Ignore all of that. Show the product straight, level and correctly upright, in good light, exactly as
the real object is, as if it had been photographed properly in a studio.
"""

RETOUCH = """
RETOUCH like a professional photo retoucher: remove dents, dings, scratches, dust, fingerprints, water spots, stains
(dhabbe), rust spots, glue marks, uneven polish, tarnish, colour patches and harsh phone-flash glare, and give the
finish an even, factory-new look. Keep deliberate handmade character
(hammered metal, wood grain, hand-painted strokes, carving, glaze variation): that is the design, not a defect.
"""

WHITE_SET = """
SETTING: seamless pure white (#FFFFFF) studio background, no props, no horizon line, no grey cast. Large softbox from
the left, fill card on the right, a small soft contact shadow directly under the product. The whole product is
visible and nothing is cropped.
"""

ANGLES = [
    ("front", "straight front view at product height"),
    ("three-quarter", "three-quarter view, camera moved about 40 degrees to the right and slightly above"),
    ("side", "true side profile, camera moved 90 degrees, at product height"),
    ("high angle", "high-angle view looking down at about 50 degrees, showing the top and inside"),
    ("back", "straight back view at product height"),
    ("three-quarter left", "three-quarter view, camera moved about 40 degrees to the left and slightly above"),
    ("other side", "true side profile from the opposite side, camera moved 90 degrees to the left, at product height"),
    ("back three-quarter", "back three-quarter view, camera moved about 140 degrees to the right and slightly above"),
    ("top", "straight down from above, looking at the top"),
    ("low angle", "low-angle front view, camera a little below the product's middle, looking slightly up"),
    ("raised front", "front view with the camera raised about 25 degrees"),
    ("slight turn", "product turned about 20 degrees to the right, camera at product height"),
]

SCENES = {
    "living": "a lived-in upper-middle-class Indian living room in a Mumbai or Bengaluru flat: teak or sheesham "
              "console, off-white wall, cotton or handloom textiles, one potted plant, daylight through sheer curtains",
    "entry": "the entrance console of an Indian home: sheesham wood table, warm lime-plaster wall, kota-stone or "
             "vitrified tile floor, a small brass bowl nearby, soft morning side light",
    "dining": "an Indian family dining space: solid wood dining table, handloom runner, a brass tumbler in the "
              "background, late-morning window light",
    "heritage": "a restrained Rajasthani heritage home: jharokha-style niche, lime-washed wall, carved wooden "
                "furniture, block-print fabric, clear daylight",
    "festive": "an Indian home on Diwali evening: a few lit clay diyas, a small marigold arrangement, warm lamps, "
               "elegant and uncluttered",
    "pooja": "a clean pooja corner in an Indian home: marble or wooden shelf, brass diya, a few fresh flowers, calm "
             "morning light",
    "bedroom": "an Indian bedroom: wooden bedside table, white cotton bedding with a kantha or block-print throw, soft "
               "window light",
    "balcony": "an Indian apartment balcony: cane chair, terracotta pots, money plant, patterned cement tiles, open "
               "shade daylight",
    "office": "a modern Indian home office or study: wooden desk, bookshelf, laptop pushed aside, soft daylight",
}
IN_USE = ("IN USE: first work out what this product is made to hold, carry or show, and style it the way a real "
          "Indian customer uses it: a vase with fresh flowers, a planter with a live green plant, a cup or mug with "
          "tea or coffee, a bowl or platter with fruit, dry fruits or sweets, a tray with cups or glasses, a jar or "
          "canister with its contents, a candle holder or diya with a lit candle or wick, a photo frame with a family "
          "photo, a bottle or jug with water, a basket with towels or fruit, a lamp switched on, a clock on a wall or "
          "shelf. The contents sit naturally inside or on the product and never cover its main design, change its "
          "shape or colour, or spill out of it. If it is purely decorative (a figurine, a showpiece, wall art), show it "
          "as it is with nothing added. ")
# "Auto": the model picks the place from the photos. One line per photo, so the photos of one product differ.
AUTO_RULE = ("SETTING: study the photos first (what the product is, its use, size, material, colours), then choose the place "
             "in a real, lived-in Indian home where a buyer would truly keep it: serveware on a dining table or kitchen "
             "counter, lamps on a bedside, study or console table, clocks and wall art hung on a wall, planters by a window or "
             "balcony, pooja items in a mandir corner, bath items by a basin, showpieces on a console or shelf. Never an "
             "unnatural place. Choose wall, surface and light that suit its style and contrast with its colours. ")
AUTO_SHOTS = [
    "the most natural place for this product, chosen by the SETTING rule",
    "a second fitting place, clearly different in surface, wall colour, camera angle and time of day",
    "a small real-life Indian moment that suits it (evening tea, guests coming, a festive evening), without people",
    "another fitting corner, seen from a new angle and a little further back",
    "a different room of the same home, with another wall colour and surface",
    "an early-morning view near a window, seen from the side",
    "a calm evening view with warm lamps, seen from slightly above",
    "a wider view that shows more of the room, the product still the clear hero",
]
CLOSEUP_LOOK = ("CLOSE-UP LOOK: tight studio detail shot on seamless pure white, camera close and slightly above, soft even light, "
                "100mm macro, crisp focus. The product fills the frame and runs off the edges on purpose, like a premium "
                "catalogue. Show only detail that really exists in the photos. A set: two to four pieces side by side at "
                "the same diagonal angle, running off the frame. ")
# (single product, set)
CLOSEUPS = [
    ("the KEY HIGHLIGHT: the one feature in the photos that would make a buyer choose it (carving, cut pattern, dial, "
     "motif, rim, handle or finish), sharp and filling most of the frame",
     "the working ends (bowls, heads, blades or tops) with their key highlight, and the start of the handles"),
    ("the second-best highlight, on a different part, with its texture and finish clear",
     "the handles or bodies, their pattern and finish clear"),
    ("the finest craftsmanship (joint, engraving, rim or motif)", "the finest craftsmanship detail"),
    ("the edge and material thickness, from a low angle", "the edges and thickness, from a low angle"),
    ("the base or lower part and how it stands", "the lower ends of the pieces"),
    ("the top, opening or upper part, from above", "all the pieces from above, their outlines clear"),
    ("the surface texture alone, very close", "the surface texture of one piece, very close"),
    ("the side outline and curve", "the side outlines and curves"),
]
# Any number of photos can be ordered. When the lists above are used up they start again, seen in a new way.
AGAIN = ["camera moved clearly to the left", "camera moved clearly to the right", "camera higher, looking down",
         "camera lower and closer"]


def _again(n, choices):
    """n: which photo of its kind (0 = first); choices: how many different ones there are before they repeat."""
    turn = n // choices
    return f" A new composition, different from the earlier photos: {AGAIN[(turn - 1) % len(AGAIN)]}." if turn else ""

# Infographic templates. "structure" is shown to the seller in the app; "layout" is what the model is told.
TEMPLATES = {
    "callouts": dict(
        name="Feature callouts", points=(3, 5), hint="One feature per line, e.g. Solid brass handle",
        structure="Heading on top · product large in the centre · 3-5 labels with thin pointer lines to the parts",
        layout="Heading across the top. The product large in the centre on a soft light studio backdrop. Each point is "
               "a short label placed around the product, joined to the matching part of the product by a thin elegant "
               "pointer line ending in a small dot."),
    "benefits": dict(
        name="Benefits with icons", points=(3, 6), hint="One benefit per line, e.g. Rust-free finish",
        structure="Heading on top · product on the left half · right half: one row per point with a small line icon",
        layout="Heading across the top. The product on the left half. On the right half, one row per point, each row a "
               "small simple line icon that matches the meaning followed by the point text, rows evenly spaced."),
    "zoom": dict(
        name="Detail zoom circles", points=(2, 4), hint="One detail per line, e.g. Hand-engraved motif",
        structure="Heading on top · product large · 2-4 round magnified circles of real details, each with a caption",
        layout="Heading across the top. The product large on one side. Round magnified circles with a thin gold ring "
               "show real close-up details of the product (taken from what is visible in the photos), each with its "
               "point as a caption under the circle, joined to the spot on the product by a thin line."),
    "lifestyle_text": dict(
        name="Lifestyle with text", points=(2, 4), hint="Short benefit per line",
        structure="Real Indian room photo with the product · heading and points on a soft panel at one side",
        layout="A real photograph of the product in a tasteful Indian home interior, product clearly the hero. On one "
               "side a soft semi-transparent ivory panel holds the heading and the points as a short list."),
    "comparison": dict(
        name="Comparison (ours vs ordinary)", points=(3, 5), hint="One advantage of your product per line",
        structure="Heading · two columns: 'Our product' with ticks vs 'Ordinary' with crosses · one row per point",
        layout="Heading across the top. Below it a clean two-column comparison table. The left column header is "
               "'OUR PRODUCT' with a small photo of the product; the right column header is 'ORDINARY' with a plain "
               "grey silhouette, not a real brand. One row per point: the point text, a gold tick under OUR PRODUCT "
               "and a grey cross under ORDINARY."),
    "in_the_box": dict(
        name="What's in the box", points=(1, 8), hint="One item per line, e.g. 4 x Serving spoon",
        structure="Heading 'What's in the box' · every piece laid out neatly from above · a label under each piece",
        layout="Heading across the top. Every piece of the product laid out neatly in a top-down flat lay on a light "
               "linen or ivory surface, evenly spaced, each with its point as a small label underneath."),
    "how_to_use": dict(
        name="How to use / care steps", points=(3, 4), hint="One step per line, e.g. Wipe with a dry cloth",
        structure="Heading on top · 3-4 numbered panels in a row · each panel a small photo and one line of text",
        layout="Heading across the top. Below it 3 or 4 equal panels in a row (2 x 2 if 4), each with a large step "
               "number, a small realistic photo showing the product in that step, and the point text below."),
    "gifting": dict(
        name="Gifting banner", points=(2, 3), hint="Occasions or gift benefits, e.g. Ideal Diwali gift",
        structure="Festive banner · product with a gift box and ribbon · heading and 2-3 short points",
        layout="An elegant Indian festive gifting composition: the product beside an open premium gift box with a "
               "satin ribbon, a few marigold petals or a diya, warm light. Heading in large elegant type and the "
               "points as a short list on a clean area of the image."),
    "material": dict(
        name="Material & craftsmanship", points=(3, 4), hint="Material, finish, care, e.g. Pure brass, lacquer coated",
        structure="Split layout · large texture close-up on the left · heading and material points on the right",
        layout="Split layout. The left half is a large, sharp macro photo of the product's real surface texture. The "
               "right half is plain ivory with the heading and the points, each point with a thin gold divider."),
    "where_to_use": dict(
        name="Where to use", points=(3, 4), hint="One place per line, e.g. Living room",
        structure="Heading on top · product in the centre · 3-4 small room photos around it, each with its label",
        layout="Heading across the top. The product in the centre. Around it 3 or 4 small rounded-corner photos of "
               "the product in different Indian rooms, each matching one point, with the point as its label."),
}


def _extra(note, dims):
    out = f"\nREAL SIZE of the product: {dims}. Keep it believable next to everything around it.\n" if dims else ""
    return out + (f"\nSELLER'S INSTRUCTIONS (these win over anything above): {note}\n" if note else "")


def _base(retouch):
    return FIDELITY + STRAIGHTEN + (RETOUCH if retouch else "")


def white_sheet(retouch, note, start=0):
    cells = ["top-left", "top-right", "bottom-left", "bottom-right"]
    panels = "\n".join(f"- {c}: {ANGLES[(start + i) % len(ANGLES)][1]}" for i, c in enumerate(cells))
    return ("Create ONE square contact sheet of four studio photographs of the attached product, in a clean 2 x 2 "
            "arrangement of four equal squares on one continuous pure white background.\n" + panels +
            "\nEach view is centred in its own quarter with a generous empty white margin, so nothing touches or "
            "crosses the centre lines. No borders, dividing lines, captions or numbers. It is the same physical "
            "product in the same light at the same scale in all four views, with every piece of a set present in each "
            "view.\n" + _base(retouch) + WHITE_SET + PHOTO_LOOK + _extra(note, ""))


def white_single(angle, retouch, note, has_master):
    ref = ("The first attached image is the approved studio photo: match its finish, colour and light exactly. "
           if has_master else "")
    return (f"Create one studio packshot of the attached product: {ANGLES[angle % len(ANGLES)][1]}. {ref}The product fills "
            "about 80% of the frame.\n" + _base(retouch) + WHITE_SET + PHOTO_LOOK + _extra(note, ""))


def panel_text(panel, scene):
    n = panel["number"] - 1
    if panel["kind"] == "lifestyle":
        place = SCENES.get(scene) or AUTO_SHOTS[n % len(AUTO_SHOTS)]
        return f"LIFESTYLE photo: {place}." + _again(n, 4 if scene in SCENES else len(AUTO_SHOTS))
    one, many = CLOSEUPS[n % len(CLOSEUPS)]
    return f"CLOSE-UP photo of {one}. If it is a set: {many}." + _again(n, len(CLOSEUPS))


def _rules(panels, scene):
    """The rules for the kinds of photo asked for, written once however many photos there are."""
    kinds = {p["kind"] for p in panels}
    out = ""
    if "lifestyle" in kinds:
        out += ("" if scene in SCENES else AUTO_RULE) + (
            "LIFESTYLE LOOK: the product is the clear hero, in sharp focus, 35-50% of the frame, on a real surface with "
            "correct perspective, scale and contact shadow; few props, no people, background gently out of focus, "
            "available light; the room slightly imperfect, never a showroom render. A set: every piece is in the "
            "photo. ") + IN_USE
    if "closeup" in kinds:
        out += CLOSEUP_LOOK + "Nothing is added to close-ups. "
    return out + "\n"


def scene_sheet(panels, scene, retouch, note, dims):
    cells = ["top-left", "top-right", "bottom-left", "bottom-right"]
    lines = "\n".join(f"- {c}: {panel_text(p, scene)}" for c, p in zip(cells, panels))
    return ("Create ONE square image made of four separate photographs of the attached product in a 2 x 2 grid. "
            "The four photos are separated by thin straight pure white gutters (about 1% of the width) and there is no "
            "outer border; each photo fills its quarter edge to edge. No captions, numbers or text.\n" + lines +
            "\nEvery photo shows the same physical product, for an Amazon.in / Flipkart home-decor listing.\n" +
            _rules(panels, scene) + _base(retouch) + PHOTO_LOOK + _extra(note, dims))


def single(panel, scene, retouch, note, dims):
    return ("Create one photograph of the attached product for an Amazon.in / Flipkart home-decor listing. "
            + panel_text(panel, scene) + "\n" + _rules([panel], scene) + _base(retouch) + PHOTO_LOOK + _extra(note, dims))


def _ai_text(t, heading, points, sku):
    """Text the seller left empty is written by the model in the same request, so it costs nothing extra."""
    low, high = t["points"]
    count = min(max(low, 3), high)
    parts = [f'Heading: use exactly "{heading}".' if heading else "Heading: write one yourself, 2 to 5 words."]
    if points:
        parts.append("Points: use exactly these, spelled as written: " + "; ".join(f'"{p}"' for p in points) + ".")
    else:
        parts.append(f"Points: write exactly {count} yourself, each 2 to 5 words.")
    return ("TEXT: " + " ".join(parts) + f" The product is called \"{sku}\". Text you write must be simple English "
            "selling points based only on what is clearly visible in the photos (shape, finish, look, use, gifting). "
            "Never invent numbers, sizes, materials you cannot see, certifications, warranty or claims. Spell every "
            "word correctly. No other words, logos or watermarks.\n")


def infographic(template, heading, points, retouch, note, dims, sku="", auto=False):
    t = TEMPLATES[template]
    lines = "\n".join(f'  {i + 1}. "{p}"' for i, p in enumerate(points))
    text = (_ai_text(t, heading, points, sku) if auto else
            "TEXT: use exactly these words, spelled exactly as written, and no other words, numbers, logos or "
            f'watermarks:\n  Heading: "{heading}"\n{lines}\n')
    return ("Design one square e-commerce infographic for an Amazon.in / Flipkart listing of the attached product.\n"
            f"TEMPLATE: {t['name']}.\nLAYOUT: {t['layout']}\n" + text +
            "TYPOGRAPHY: an elegant serif for the heading and a clean sans-serif for the points, high contrast, large "
            "enough to read on a phone, all text inside a 6% safe margin, nothing cut off.\n"
            "STYLE: premium Indian home-decor brand; warm ivory, charcoal and muted gold unless the product colours call "
            "for something else; generous white space; the product itself is a real photograph, not an illustration.\n"
            + _base(retouch) + PHOTO_LOOK.replace("and any text that is not asked for", "and any text not listed above")
            + _extra(note, dims))
