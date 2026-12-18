# CHANGELOG — De Maison Decor

## V6: White Background hybrid with zero Gemini, and automatic set close-ups (2026-12-18)

Base commit: `eabb4255117051b98725f7edc535b1fc0992bd70`. Nothing was pushed or deployed. No credentials were changed.

### White Background: no Gemini call at all
- New `backend/services/white_pipeline.py` replaces the White route (`POST /api/studio/white`, also used by the legacy `/api/maison/generate` White path). It handles:
  - the cut-out;
  - cut-off detection, preferring a complete second photo;
  - debris removal (cables, table edges);
  - tilt levelling;
  - uneven-light correction (dominant material only);
  - speck and scratch clean-up;
  - 85% fill on a pure-white 2000 px canvas.
- Images 1–2 are the real uploaded viewpoints. A second photo counts only if it shows a different side: it must not be the same picture, mirrored or rotated.
- Images 3–4 (or 2–4) are camera views (three-quarter, side, high angle) from the **new self-hosted renderer** (`renderer/`), which runs on your PC or GPU server, never on Render:
  - the default `lathe` engine rebuilds turned products (lamps, vases, candle holders) from the real photo texture, on CPU;
  - optional adapters for Hunyuan3D-2.1 and SF3D exist for GPU servers (licence notes in `renderer/README.md`; not run by the developer).
- Every generated view is checked:
  - it must not be the same picture as a real photo (identity, mirror or 90/180/270° rotation, after scale normalisation);
  - it must not touch the frame;
  - at most 8% of its visible surface may be guessed;
  - the front re-projection must match the photo.
- One client sentence for each failure:
  - cut off;
  - unreadable;
  - an angle that needs another photo (named per view);
  - extra angles temporarily unavailable.
  The sentence is shown in the failed-jobs list. Failures are not archived.
- `provider_calls=[]` and model `local-<mode>` are recorded for every White request.
- Removed `backend/services/white_views.py`, the old zoom/crop "views", which do not count as camera views.
- Frontend: White requests may take up to 240 s, failure messages come from the server, and new view labels were added.

### Close-up (still Gemini)
- Automatic set detection with no manual switch. When the local count is not certain, the Gemini analysis always runs the set check. That check now covers pieces that touch, overlap or lie on top of one another.
- The set composition follows the cutlery references:
  - tight parallel diagonals;
  - handles running out of frame;
  - light backdrop;
  - the real finish (bronze, silver, wood).

### Unchanged
- Dimension (both modes, local).
- Lifestyle and Infographic (Gemini).
- Auth, usage records, the 30-day Generated Images history (GridFS).

### New docs
- `SETUP_V6.md`
- `renderer/README.md`
- `docs/WHITE_BACKGROUND_V6.md` (marketplace research with sources)
- the V6 sections of `TEST_RESULTS.md` and `KNOWN_LIMITATIONS.md`

## V5: final production quality and memory optimisation (2026-11-28)

Base: your V4.3 project. It was compared file by file with the V4 implementation; the backup folders inside the ZIP were ignored.

- Nothing was pushed or deployed.
- No credentials were changed.
- **No real Gemini request was made.**
- Authentication, database, credits/usage accounting, history and SKU management are unchanged.

### Taken over from V4.3
- QA retry off by default.
- Light cut-out on Render.
- Frontend request timeouts.
- `infographic_text` field.
- `.gitignore`, merged without the `test_*.py` rule, which would hide the test suite.
- The local "premium composite" infographic renderer was **not** taken over, as instructed: infographics are Gemini only.

### Render 512 MB (details in MEMORY_ANALYSIS.md)
- Root cause: the rembg `isnet-general-use` model (a 179 MB ONNX file plus its runtime), loaded by:
  - multi-product dimensions;
  - the product count for Infographic and Lifestyle;
  - the White endpoints.
- Second cause: the dimension renderer's own peak, measured at 810 MB for a 4-piece set in V4.3.
- V5 never loads the model on Render (low-memory mode is automatic).
- The dimension pipeline was rewritten for memory with **byte-identical output** (28/28 golden images).
- One heavy job at a time, buffers released after each job, large JPEGs decoded at reduced scale, memory log lines, and `GET /api/maison/memory`.
- Measured (in-process, imports included): multi-product dimension **298 MB** (V4.3: 810), single **165 MB** (356), product count **177 MB** (196).
- **Not confirmed on Render.** Please verify as described in §6 of that file.

### Dimension renderer
- Styling, mapping, exact values, validation and pixels are unchanged (golden-verified).

### Infographic: exactly three Gemini designs, one image per click
- Type 1 Luxury Lifestyle → Type 2 Premium Editorial (ivory/cream) → Type 3 Luxury Studio (charcoal) → Type 1 …
- No arrows or connector lines.
- All reference photos are sent, with the rule that several photos show the same products.
- Your piece names are used in left-to-right order, with shape rules (a fork stays a fork; a flat spoon stays flat).
- Typography rules, plus no fabricated claims, ratings or dimensions. Your feature wording is used when given.
- The product plate and pixel restoration were removed: there is no blind cut-out pasting.

### Lifestyle (Gemini only)
- Identity block with names, quantity and shape rules.
- Photographic realism: neutral white balance, no yellow/orange grading, nothing floating, contents that never hide details.
- No plate or restoration. One image per click.

### Multi-product close-up (new)
- A combined diagonal close-up of the original pieces: heads and handles, intentional edge cropping, a white or neutral background, real reflections and no graphics.
- Category-aware focus: utensils, candle holders, bowls, vases, or a generic default.
- The single-product close-up is unchanged.

### White background: 4 angles, hybrid
- Angle 1 front/hero, Angle 2 three-quarter, Angle 3 side, Angle 4 top/overhead (or an elevated alternate).
- Angle 1, or any angle you uploaded by name, is made **locally from the original photo**: free, original pixels.
- New viewpoints use one Gemini request each, never fake rotation or warping. See GENERATION_BREAKDOWN.md.

### Professional client messages
- States `ready` / `review` / `failed` through `X-DeMaison-Review` and `X-DeMaison-Client-Message`.
- No technical words reach the client; the details go to the server log.
- "Quality check unsuccessful" appears only when a check actually failed. A check that was not performed gives "manual review".

### Cost
- No automatic paid retries.
- One image request per click.
- Free local work where possible: dimension images, product count, white Angle 1.

### Tests
- New `backend/tests/test_v5_production.py`, 28 tests.
- Legacy tests updated where V5 changes a requirement:
  - 9 → 3 designs;
  - theme keys;
  - the professional error text;
  - retry off by default;
  - the QA-warnings header no longer exposed.

  Each change is commented in the test.

## v4: final production accuracy (2026-11-24)

Base: v3, tested by you with real paid Gemini runs. Your eight attachments are in `backend/tests/fixtures/` and are used by the new tests.

Nothing was pushed or deployed, no API keys were changed, and **no real Gemini request was made while building v4**. All Gemini behaviour in the tests is mocked.

### What is proven, and how

| Area | Evidence level |
|---|---|
| Dimension images (single and multi-product) | **Real pixels.** These images are made entirely on your machine, so the tests check the exact image the app will deliver. Your 4-piece set (both photos), a real clock and a real platter, plus synthetic sets of 2 to 6 pieces, all pass the audit. |
| Infographic / Lifestyle product protection | **Mocked Gemini.** The plate, the restoration and the checks run for real. Gemini's design is simulated by a texture around the plate with a small shift, scale and tint. Your real failed V3 outputs are fed in as if Gemini had returned them; every one is caught and flagged. **How the real Gemini model treats the plate is not yet proven.** |
| Infographic rotation (9 compositions) | Unchanged from v3; covered by the v3 tests plus new plate tests. |

### 1. Dimension images: hybrid renderer (new default)

You authorised local rendering for the measurements, so dimension images no longer let Gemini write any number.

- **Single product** (`services/dimension_local.py`, `services/dimension_render.py`):
  1. The product is cut out from your photo with the existing local rembg model. For a plain light background a free threshold cut-out also works, which ignores soft grey shadows.
  2. The cut-out is placed on a 2000 px white square. Its size and position are worked out from the product's real outline and from which measurements you entered.
  3. Thin black lines with arrowheads at both ends are drawn, like your clock reference:
     - **height**: vertical, on the right, reading top to bottom;
     - **length/width**: below the product;
     - **breadth/depth**: a receding diagonal from the front-left corner;
     - **diameter** (new optional field, printed as "Ø 24.5 cm"): above the product.

     Only the values you entered are drawn. Nothing is estimated.
  4. **Gemini is used only when no local cut-out is possible** (busy background and rembg unavailable). Then ONE request asks for the same product on plain white, with no text, lines or numbers; the measurements are still drawn locally. You can switch this off with `DEMAISON_DIMENSION_GEMINI_PREP=0`.
- **Multi-product sets**:
  - The existing free preflight still runs: piece detection, photo order, Piece # mapping and scale-swap check.
  - The canvas of original cut-outs is rebuilt at 2000 px, and every line and label is placed from each piece's outline (the v3 planner).
  - Everything is drawn locally in your reference style: thin black lines, **no arrowheads**, every length line on the same side, every width line across the wide end, labels rotated along their line.
  - If any stroke has no clear space, the canvas is rebuilt with more room (four spacing variants, then a 2-row grid for many compact pieces such as bowls). This is free and local.
  - **No Gemini request at all.**
- **Touching products** (your 1600 px original photo: the ladle and the serving spoon touch). Detection found 3 shapes, which v3 refused.
  - Now, **only when you have listed more items than shapes were found**, a touching shape is split along its narrow contact line.
  - The split is accepted only if it gives exactly your item count. Otherwise the request is refused as before (HTTP 422, no credits).
  - A split is also refused if a part would not look like a whole product (for example a spoon cut at its neck): it must match the other pieces' size, or, when nothing else was found, the other part's size.
  - *Preview piece numbers* now sends the item count, so the preview splits exactly as the generation will and the Piece # values match.
  - The card shows "some products touch in the photo and were separated automatically - check the numbered preview".
- **Exact numbers.**
  - The digits are printed exactly as typed ("8.5" stays "8.5"; "30.50" stays "30.50"), with a decimal comma turned into a point and the unit you chose.
  - `Measure.typed` was added; `Measure.text` is unchanged for compatibility.
- **Audit of the final pixels** (`dimension_render.audit`, free). The image is marked verified only if all of these hold:
  - exactly one line and one label per entered value, with identical strings (so no "8 m", no duplicates and no extra lines);
  - product pixels byte-identical to the canvas, and no ink touching a product;
  - no other pixel changed (no stray marks or debug overlays);
  - nothing outside the image and no overlaps;
  - labels readable in size;
  - every label nearest to its own line, and every line nearest to its own product;
  - length, height and width lines covering at least 97% of the product's extent.

  Multi-product images must also pass the independent pixel line detector from v2/v3. A failed audit gives "Measurements NOT verified", and approval stays blocked as before.
- **Fonts (Windows Application Control).**
  - The bundled Fira Sans Medium (SIL OFL, `backend/assets/fonts/`) is used first, then the Windows and Linux system fonts.
  - If Pillow's FreeType module `_imagingft` is blocked, a bundled pre-rendered glyph sheet is used, which needs no FreeType.
  - If nothing works, a clear error says what was tried and how to fix it (reinstall Pillow in the venv). Windows security never needs to be disabled.
  - `DEMAISON_LABEL_FONT` can point to another font.
- **Cost.** A dimension image now uses **0 image requests** (or 1 white-background preparation in the rare case above). The v3 verification request is gone too.
- The V3 Gemini dimension path is still in the code: `DEMAISON_DIMENSION_RENDERER=gemini`.

### 2. Infographic: exact quantity and identity (protected product plate)

New file: `services/product_plate.py`. This is an architecture change, not a prompt-only change:

1. The products are cut out locally and numbered.
   - The count is confirmed when the photo shows separate products, or when your multi-item list matches.
   - Touching pieces are split only to reach your listed count.
   - **If the count is uncertain, the photo's product group is kept as one untouched block**: never rearranged, never guessed.
2. A **layout plate** is built for the chosen design, at the size Gemini returns:
   - the original product pixels are arranged in that composition's hero zone, using rotation and translation only, with one common scale (diagonal row, fan, upright row and cascade for elongated sets; height row and original layout for other sets);
   - **genuine detail crops** are cut from your photo into the composition's circle, square or tile frames (at most 2 for sets of 4 or more).
3. Gemini receives **only the plate** (not the original photo, which invited it to draw the products again), plus the existing design prompt and a PROTECTED PRODUCT PLATE block. That block says: exactly N products, keep each one where it is, never draw another product, design only the grey placeholder, no text over products. It is still ONE paid request.
4. **Free post-processing:**
   - finds where Gemini left the plate (scale and shift search, refined to 1 px);
   - scores every piece;
   - re-aligns on the pieces Gemini kept;
   - pastes the **original product and detail-crop pixels back**, with mild colour harmonisation of at most ±8% gain and no geometry change. Gemini's shadows and scene stay.
5. **Checks:**
   - **Plate not found** (Gemini moved or re-drew the products), for example your real 5-utensil outputs: **nothing is pasted** (that would create duplicates), and the image is flagged "Products NOT verified" with approval blocked.
   - **A piece Gemini re-drew**, such as the fork turned into a spoon: the original is put back and a warning asks you to check its edges.
   - **A copy of a product elsewhere in the image**: a template search with a colour check flags it and blocks approval.
6. The nine compositions, their order and the one-image-per-click rule are unchanged.
7. Header: `X-DeMaison-Product-Protection` = `restored[;flags]`, `failed;...`, `unavailable` or `off`. Switch: `DEMAISON_PRODUCT_PROTECTION=0`.

### 3. Lifestyle: original product protection

- The same plate is used when the lifestyle analysis plans **no contents** for the product. Your utensils are an example. The products sit low in the frame and Gemini builds the surface, light and shadows around them, then the original pixels are restored.
- When the analysis plans contents (water in a jug, flowers in a vase, food in a bowl), the plate is **skipped**. Pasting the empty original over the contents would erase them. The v3 behaviour is kept, with its identity check.
- The existing contents logic, lighting and backgrounds are otherwise unchanged.

### 4. Product count (shared)

- When rembg is unavailable, counting falls back to the free light-background cut-out instead of giving up.
- Touching products are split only when your item count confirms it.

### 5. Frontend (`App.jsx`, CRLF kept, design unchanged)

- Optional **Diameter (Ø)** field in the existing single-product dimension row. A dimension now needs at least one measurement of any kind; before, Length and Height were both required.
- `X-DeMaison-Product-Protection: failed` marks the card "✖ Products NOT verified against the original photo" and disables Approve, the same mechanism as failed dimension checks.
- The multi-item help text now describes local rendering and no image credits.

### 6. Other changes

- `main.py`: CORS exposes `X-DeMaison-Product-Protection`.
- `multi_item_canvas.build_canvas(..., min_gap=None)`, `multi_item_gemini.preflight(..., canvas_size=None)` and `Layout.source` were added. All are backward compatible.
- `multi_item_guides._frame`: compact (round or square) pieces are measured level, with the cross line spanning the whole piece, instead of along an arbitrary diagonal.
- `spread_pieces` no longer carries an edge of a neighbouring (touching) piece along with a piece.
- `tests/__init__.py` pins the V1–V3 test modules to the renderer they were written for: `DEMAISON_DIMENSION_RENDERER=gemini` and `DEMAISON_PRODUCT_PROTECTION=0`, via `setdefault`. No assertion in an existing test was changed. The new V4 module sets the new defaults explicitly.
- New tools: `backend/tools/render_v4_examples.py` and `backend/tools/build_label_glyph_sheet.py`.
- New docs images: `docs/v4_dimension_real_set.jpg`, `docs/v4_dimension_single_clock.jpg` and `docs/v4_infographic_plates.jpg`.

### Files

New:
- `services/dimension_local.py`
- `services/dimension_render.py`
- `services/label_text.py`
- `services/product_plate.py`
- `assets/fonts/` (FiraSans-Medium.ttf, OFL.txt, label_glyphs.png/.json)
- `tests/test_v4_accuracy.py`
- 10 new fixtures
- the 2 tools
- 3 docs images

Changed:
- `services/studio_generator.py`
- `services/multi_item_dimensions.py`
- `services/multi_item_gemini.py`
- `services/multi_item_canvas.py`
- `services/multi_item_guides.py`
- `services/product_count.py`
- `main.py`
- `tests/__init__.py`
- `frontend/src/App.jsx`

---

## v3: production fixes from your real test (2026-11-24)

Base: v2, tested by you with the real 4-piece gold and black serving set.

No real Gemini calls were made, nothing was pushed or deployed, and no API keys were changed. Each image still uses exactly the same number of paid requests as in v2, and nothing retries automatically.

### Offline evidence versus real Gemini output

| Claim | Evidence |
|---|---|
| The v2 failure is understood | **Real.** Your Gemini output (from the screenshot) was re-checked offline against a canvas rebuilt from your photo. It lines up within 6 px. The checker finds exactly what your screen showed: pieces 2 and 3 have **no** length line, while pieces 1 and 4 have complete ones (98% and 94% coverage). This is now a regression test with your two images as fixtures. See `docs/real_dimension_failure_reproduced.jpg`. |
| v3 places every line correctly | **Offline only.** The layout plan for your set places 8 strokes, one length and one width line per piece including the middle two, with no conflicts. A stand-in that follows the guides passes every check. **Whether real Gemini follows the guides is not proven** until you run it. See `docs/dimension_layout_guides.jpg`. |
| Infographic regeneration changes the design | **Offline (prompt level).** Tests show that consecutive regenerations send structurally different layout instructions. How closely Gemini follows them needs real runs. |

### 1. Multi-product dimensions: middle pieces had no length lines

**Cause found in the real image.** Gemini drew complete length lines only where there was open space outside the set (pieces 1 and 4). For the two middle pieces it drew only the short line under the head, and on piece 3 it wrote the length (26 cm) on that short line. The v2 prompt already said "span the complete item", "same side", "do not skip the middle pieces". Text alone did not get the model to find room between neighbouring products. There was also too little room: the gap at the heads was about 6% of the canvas.

**Fix.** Placement is now planned locally and shown to Gemini, and Gemini still draws every line and label. The planner is `services/multi_item_guides.py` (new).

- `plan_annotations()` uses the exact product outlines on the canvas, at no cost.
  - Each **length line** is parallel to its piece, runs tip to tip and sits in the free space beside it. All length lines go on the same side when possible, like your reference.
  - Each **width line** goes across the wide end. Height and depth lines go beyond the other end.
  - Each label gets a box next to its line.
  - Strokes and labels are checked so nothing touches a product, another stroke, another label or the canvas edge. Anything that cannot be placed is reported, never hidden.
- `render_guides()`: Gemini receives a copy of the canvas with thin **magenta** guide lines and label boxes in exactly those places. The prompt has a LAYOUT GUIDES list: one black line on each guide, the listed value in each box, then remove all magenta. The product pixels in that copy are byte-identical to the clean canvas, which a test confirms.
- **Checks:**
  - any magenta left in the image is a **critical failure**, so a guide can never reach an approved image;
  - a stroke far from its planned place is a warning;
  - all the existing checks still apply: every length line must cover at least 85% of its piece, plus count, shape, phantom objects and white background.
- **More room:**
  - spacing between neighbouring pieces is 15% of the group size (was 11%);
  - the products fill 68% of the canvas (was 64%), and the margins stay above 15%.
- The AI label review now gets the **clean** canvas as its reference, not the copy with guides.
- **"Verification could not be completed".** The review used to fail silently. It now reads JSON inside code fences or a one-item list, and **logs the real cause** (for example `finish_reason=MAX_TOKENS`) in the backend console, so a real failure can be diagnosed.

**Your rules:**
- The lines and labels in the delivered image are drawn by Gemini.
- Local code only marks where they go on the copy sent to Gemini; leftover marks fail the image.
- No thresholds were relaxed and verification was not disabled.
- To use the v2 behaviour, set `DEMAISON_MULTI_DIM_GUIDES=0`.

### 2. Product count was "uncertain" for 4 separate utensils

**Cause.** A rule flagged any shape filling less than 55% of its outline as "several touching products". A ladle or spoon with a long thin handle naturally fills about 60% (your photos measure 0.59–0.65), so a slightly thinner cut-out handle tipped a single utensil under the limit.

**Fix (`product_count.py`).**
- In a set, a shape is suspect only when it stands out from the others:
  - much bigger **and** clearly less solid than them; or
  - much bigger while no longer than them, which is what two pieces lying side by side look like.

  Identical hollow pieces now count as evidence of a set. A single shape keeps the old strict rule.
- The number of items in your multi-item list is sent as corroboration (`set_count`). The count is confident only when photo and list agree. When they disagree, for example because two touching utensils show as 3 shapes but you listed 4, it stays **uncertain**.
- Results on your 21 approved photos: the separated sets count 4 (confirmed). Touching or stacked sets stay uncertain. No photo gets a wrong confident count.

### 3. Infographic: bigger products, readable text, a new design on every Regenerate

**Regenerate, confirmed from the code.** In v2, Regenerate sent the **same** layout type every time, which is why your three infographics were all the same type. It now cycles Type 1 → Type 2 → Type 3 → Type 1, sending **one** image request per click.

**Design families instead of fixed templates** (`infographic_prompt.py`).
- Each type is now a family of three structurally different compositions, so nine compositions in total. `docs/infographic_layout_types.png` shows them in the order Regenerate goes through them.
  - Clicks 1 and 2: the other two types (composition A).
  - Clicks 3–5: composition B of each type.
  - Clicks 6–8: composition C of each type.
  - Then the cycle repeats.
- The product arrangement also changes on every click, and it is chosen from the product's real shape:
  - an elongated set (your utensils) gets a diagonal row, a fan, a flat row or a cascade;
  - a set of compact pieces gets a cluster, a height-ordered line or a triangle;
  - a single tall, wide or compact product gets suitable views.
- When the product count is uncertain, the arrangement is left as in the photo, so products are never rearranged without a confident count.
- Tests guarantee:
  - consecutive designs share less than 62% of their layout;
  - a family's own compositions share less than 75%;
  - no two of the nine share more than 80%;
  - each step changes both the family and the product arrangement.
- Generate starts at the type you chose in the dropdown. Image N of a batch starts at design N, so several infographics in one run differ too.
- Each card shows "Design N: Type X …", and the Regenerate tooltip says it makes a new design.

**Product-to-text balance (every composition).**
- The products fill at least 80% of the hero area, which is 40% or more of the canvas in every composition.
- Headline letters are at least 6% of the image height, and feature headings are bold and at least 3.5%.
- No descriptions under headings, no small captions, no icon bar. The Type 1 benefit bar from your screenshot is removed.
- At most 3 features, and at most 2 detail images when the set has 4 or more products.
- At most 18 words on the image, and every word double-checked for spelling. Your outputs had misspellings such as "CONTEMPRAARY" and "ERGROIOMIC"; fewer words means fewer chances for this.

### Files changed in v3 (relative to v2)

```
backend/services/multi_item_guides.py        NEW: layout plan, guide image, guide prompt, residue/adherence checks
backend/services/multi_item_canvas.py        spacing 0.15, fill 0.68 (call-time settings), guide checks in validate_output
backend/services/multi_item_gemini.py        Layout.plan, preflight plans the guides, guide prompt, tolerant + logged review
backend/services/studio_generator.py         sends the guide image, clean canvas to the review, infographic_design + set_count fields
backend/services/product_count.py            set-aware merge rules, seller item count, piece elongation
backend/services/infographic_prompt.py       9 compositions in 3 families, product-adaptive arrangements, readability rules
backend/main.py                              CORS: expose X-DeMaison-Infographic-Design
frontend/src/App.jsx                         Regenerate sends the next design; set count; design label on the card
backend/tests/test_production_fixes.py       NEW: 42 regression tests, 20 of them on your real photo and real Gemini output
backend/tests/fixtures/                      NEW: your source photo + the real v2 Gemini output
backend/tests/fake_gemini.py                 follows guides (test stand-in only)
backend/tools/render_infographic_wireframes.py   draws all nine compositions
docs/infographic_layout_types.png, docs/real_dimension_failure_reproduced.jpg, docs/dimension_layout_guides.jpg
```

Not changed: White-background, Close-up, Lifestyle (other than receiving the item count), single-product dimensions, login, MongoDB, history, downloads, usage recording, the input UI.

### New environment switch

| Variable | Default | Effect |
|---|---|---|
| `DEMAISON_MULTI_DIM_GUIDES` | `1` | `0` = send the clean canvas with no layout guides (v2 behaviour) |

---

## v2: final quality refinement (2026-11-23)

Base: the v1 upgrade you tested locally (183 passed, 2 skipped).

No real Gemini calls were made, nothing was pushed or deployed, and no API keys were changed. The number of paid image requests per image is unchanged for every category.

### Summary

| # | Issue you reported | Cause found in the code | Fix | Files |
|---|---|---|---|---|
| 1 | The three infographic options looked almost identical | All three shared one composition (hero left, circles right). Only the colour and backdrop text differed. | Three layouts defined as data, with different zones, detail-element shapes, text placement and hero position. The prompt's LAYOUT BLUEPRINT is generated from that data. | `services/infographic_prompt.py`, `frontend/src/App.jsx` |
| 1 | No arrows in infographics | — | One strict NO ARROWS block in every type: no arrows, leader lines, connector lines or callout lines. Divider rules between text blocks are allowed. Also added: no star ratings, reviews, badges or stickers. | `infographic_prompt.py` |
| 2 | Multi-product infographic must show every product | Gemini was never told how many products the photo contains | Free local product count of the first photo, using the existing segmentation. A confident count of 2 or more adds a mandatory "EXACTLY N PRODUCTS" block, with left-to-right order and relative heights. An uncertain count is flagged to you instead of guessed. Detail panels must never show a complete extra product. | `services/product_count.py` (new), `infographic_prompt.py`, `studio_generator.py` |
| 3 | Incomplete or misplaced lines, phantom shapes, altered products | (a) Your raw photo went to Gemini with "add padding if needed", so Gemini re-composed the whole picture. (b) Pieces often nearly touch, leaving no room for a line and label between them. (c) The piece axis and end points sent to Gemini came from a principal-axis fit that a heavy spoon or fork head pulls off the tip-to-tip line. (d) Nothing measured the result: only an AI transcription of the labels. | (a) Products are cut out with the existing segmentation and placed unchanged on a pure-white square canvas with margins, so Gemini only has to add lines. (b) Pieces that nearly touch are moved apart along their row, by translation only. (c) The axis and end points now use the real tips. (d) Free checks of the result: background, product count, phantom objects, each product's shape, each length line's coverage and direction, width lines, labels and marks over products. A critical failure means the image is never marked verified. The original product pixels are restored when the result is well aligned. | `services/multi_item_canvas.py` (new), `services/multi_item_gemini.py`, `studio_generator.py` |
| 4 | Lifestyle should show natural contents (water, flowers, candle…) | The analysis only produced "props". Nothing decided what the product is designed to hold, or whether contents are safe. | The existing analysis request (no extra call) now also returns the product's function and suggested contents. A fixed safety filter accepts or rejects them. The prompt gets a PRODUCT CONTENTS section, or "keep it empty" when uncertain. The reviewer also reports contents that hide details or don't suit the product. | `services/lifestyle_scale.py`, `studio_generator.py` |

### Details

#### 1. Infographic: three structurally different layouts

The wireframes in `docs/infographic_layout_types.png` are generated from the same data the prompts use.

| | Type 1: Luxury Product Feature (`luxury`, default) | Type 2: Modern Editorial / Magazine (`editorial`) | Type 3: Product Detail / Visual Storytelling (`story`) |
|---|---|---|---|
| Title | Centred serif headline, plus a descriptor line | Left-aligned oversized two-line masthead with a kicker and a rule | Slim header strip: name on the left, theme line on the right |
| Hero | Left 3–64%, standing in a blurred premium room | Rectangular frame bleeding off the right and bottom edges (x 46–100%) | Full-width band across the top half |
| Detail elements | 3 **circles** stacked in a right column | 1 **portrait crop** in the left column | 3 **square panels** in a row under the hero |
| Feature text | Under each circle | Numbered 01/02/03 list with hairline rules | Information blocks under each panel |
| Extras | Benefit bar with line icons | None (white space is the design) | None |
| Background | Lifestyle room | Paper-white or greige page | Light seamless studio |

Each type also lists what it must *not* do. For example, Type 2 must not use a centred title, circles, an icon row or a room scene. This stops Gemini drifting back to the Type 1 look.

- Old values still work: "minimal" (the v1 "Minimal Premium" option) maps to `story`, and an empty or unknown value maps to `luxury`.
- UI: the existing dropdown is relabelled "Infographic Layout", with options Type 1, Type 2 and Type 3. Nothing else in the UI changed.
- Optional blind check (`DEMAISON_INFOGRAPHIC_VERIFY=1`, **off by default**): one text request that counts the products in the hero and in the detail elements and checks for arrows. It never regenerates.

#### 2. Every product of a set (Infographic and Lifestyle)

`product_count.analyse()` runs locally on the first reference photo, using the same rembg segmentation as "Preview piece numbers". It costs nothing.

A count is **confident** only when all of these hold:
- the background is plain and light;
- no piece touches the photo edge;
- no piece is a tiny fragment;
- no shape looks like several touching products;
- the count agrees with any number in your notes ("set of 3", "4 pcs", "4-piece", "pair").

Otherwise the count is **uncertain**. The prompt then says "keep exactly the products of the reference photo", and the response carries a warning in `X-DeMaison-QA-Warnings`. Response header: `X-DeMaison-Product-Count: N:confirmed|uncertain`.

Results on your approved photos (rembg replaced by a simple white-threshold cut-out, because rembg can't be installed here):

| Photo | Result |
|---|---|
| 4/1, 4/3: four separated utensils | **4, confirmed** |
| 4/2: stacked spoons; 4/4: touching pieces | **uncertain**: touching products are not guessed |
| Clock 5/1–5/4; platter with attached bowl 6/1–6/4 | **1, confirmed** (the bowl is part of the platter, correctly) |
| Lifestyle or infographic photos with a coloured background | **uncertain**: "not on a plain light background" |

#### 3. Multi-product dimensions

In `multi_item_canvas.py`:

- **`build_canvas()`**
  - Cuts the products out with the existing segmentation and places them **unchanged** (uniform scale only) on a 1536×1536 pure-white canvas. The product group fills 64% of it, leaving margins for lines and labels.
  - Piece positions and long-axis tips are computed on this canvas and written into the prompt.
  - Gemini is told not to zoom, crop, reframe, pad or move anything, and is asked for a 1:1 output.
- **`spread_pieces()`** (new this pass)
  - When neighbouring pieces are closer than 11% of the group's size, they are moved apart **along their row only**. Order, angle, size and pixels stay the same.
  - It is skipped for grids and for well-spaced photos.
  - Switch off with `DEMAISON_MULTI_DIM_SPREAD=0`.
- **`validate_output()`**: deterministic checks of Gemini's result. Critical issues (`failed`):
  - background not white;
  - a product missing or moved away;
  - a product's shape changed (shape match below 62%);
  - an unexpected object or shape;
  - no length line;
  - a length line covering less than 85% of its product;
  - for round or square items, only one complete line.

  Warnings: products shifted, a slight shape change, no width line, no label near a line, marks drawn over a product, colour change.
- **`restore_products()`**: when the result is aligned and every product's shape is intact, the **original product pixels** are composited back over Gemini's rendering. Lines and labels are not touched, and nothing is drawn locally. Switch off with `DEMAISON_MULTI_DIM_RESTORE_PRODUCTS=0`.
- **Verdict**: a local `failed` always wins over a passing AI review. If the local checks cannot run, the status is `unavailable`, never `passed`. Headers: `X-DeMaison-Dimension-Verified` (as before) and `X-DeMaison-Dimension-Checks: passed|failed|unavailable[;restored]`.
- **Prompt**:
  - The reference style is kept: thin black straight lines, **no arrowheads**, no end ticks.
  - Each length line must be "one unbroken straight line from the first end tip to the last end tip".
  - The end points are now the real tips, from the new `tip_axis()` helper.
- **Fixed this pass from your real images**:
  - A line drawn across a product split that product in two, so it was reported "missing". It is now treated as a mark over the product.
  - Lines are judged against each product **as rendered**, the way a customer sees it.
  - The direction tolerance went from 8° to 13°, because Gemini draws lines a few degrees off.
  - Without these fixes, your approved image `4/6.jpg` was wrongly reported as having no line for piece 2. The overlay in `docs/real_check_approved_dimension_overlay.jpg` shows each line now matched to its own piece.
- **Paid requests**: unchanged. One image request plus the existing blind label review. No retries.

#### 4. Lifestyle contents

- `PLAN_PROMPT` asks the analysis request you already pay for to also return:
  - `contents.function`: one of holds_liquid, holds_food, holds_flowers, holds_candle, holds_items, decorative_only, not_a_container or uncertain;
  - a `suggestion`;
  - a `placement`;
  - a `confidence`.
- `select_contents()` is a fixed, testable safety filter. It rejects:
  - decorative objects (clock, figurine, frame, lamp…) and non-containers;
  - uncertain uses, or confidence below 0.6;
  - contents that don't fit the function: liquid in a non-liquid product, food in a vase, a flame outside a candle holder, and so on.
- The prompt adds a PRODUCT CONTENTS section with realism rules for each function. For example:
  - liquid: flat surface, realistic fill level, never to the brim;
  - candle: upright, correctly seated, with the cutwork still visible;
  - food: stays inside the rim, with the rim and details visible.
- When the contents are rejected or uncertain, the prompt says "show it empty". Props that would sit in or on the product are then removed too.
- A confident set count from section 2 is also added to the Lifestyle prompt.
- Everything else in Lifestyle (scene, lighting, scale planning, hero framing) is unchanged.

### Files changed in v2 (relative to v1)

```
backend/main.py                                 CORS: expose X-DeMaison-Infographic-Check, X-DeMaison-Product-Count, X-DeMaison-Dimension-Checks
backend/services/studio_generator.py            canvas sent to Gemini (1:1), local checks + restore + verdict, product count, optional infographic check, headers
backend/services/infographic_prompt.py          three layout types (data + blueprint), set-count block, no-badges rule, optional blind check
backend/services/multi_item_gemini.py           canvas in preflight, tip_axis(), canvas-aware prompt, complete-line wording
backend/services/lifestyle_scale.py             contents analysis + select_contents() + PRODUCT CONTENTS block, set-count block
backend/services/multi_item_canvas.py           NEW: canvas, spreading, validation, restore
backend/services/product_count.py               NEW: local product count of the first photo
backend/tools/check_dimension_image.py          NEW: free offline checker for any multi-item dimension image (old or new)
backend/tools/render_infographic_wireframes.py  NEW: regenerates docs/infographic_layout_types.png
backend/tests/test_refinement.py                NEW: 49 tests
backend/tests/fake_gemini.py                    NEW: offline stand-in that "edits" the canvas like Gemini (tests only)
backend/tests/test_multi_item_pipeline.py       fixture only (see TEST_RESULTS.md §3)
backend/tests/test_quality_upgrade.py           3 v1 tests updated for the renamed third layout (see TEST_RESULTS.md §3)
frontend/src/App.jsx                            dropdown label and options (Type 1 / 2 / 3)
docs/infographic_layout_types.png, docs/real_check_approved_dimension_overlay.jpg, docs/canvas_spread_example.jpg   NEW
```

Not changed: White-background, Close-up, single-product dimensions, login and authentication, MongoDB, history, downloads, usage recording, the multi-item input UI.

### New environment switches (all optional; the defaults are shown)

| Variable | Default | Effect |
|---|---|---|
| `DEMAISON_MULTI_DIM_CANVAS` | `1` | `0` = send the raw photo as in v1 (disables the canvas, local checks and restore) |
| `DEMAISON_MULTI_DIM_SPREAD` | `1` | `0` = keep the original spacing between pieces |
| `DEMAISON_MULTI_DIM_RESTORE_PRODUCTS` | `1` | `0` = deliver Gemini's pixels unchanged |
| `DEMAISON_PRODUCT_COUNT` | `1` | `0` = no local product count for Infographic or Lifestyle |
| `DEMAISON_INFOGRAPHIC_VERIFY` | `0` | `1` = one extra blind text request per infographic (count and arrows) |

---

## v1: full-project repair and image-quality upgrade

Date: 2026-11-21. Base: `DeMaison-EXISTING-FULL-PROJECT.zip` (the current source and tests were treated as authoritative).

No real Gemini calls were made, nothing was pushed to GitHub and nothing was deployed.

### Summary

| Area | What changed | Files |
|---|---|---|
| Single-product dimensions | One authoritative prompt replaces 11 stacked, contradictory blocks. Axes now named explicitly. Values validated before any paid call. Optional blind check. | `backend/services/dimension_prompt.py` (new), `backend/services/studio_generator.py` |
| Multi-product dimensions | Free local geometry hints for each piece (long-axis ends, wide end). Free cross-piece scale check that blocks a confidently swapped item order. All interfaces kept. | `backend/services/multi_item_gemini.py` |
| Infographic | Three themes: Minimal Premium, Modern Editorial and Luxury E-commerce (default, unchanged look). All three share the same fidelity and no-invented-claims rules. Added a rule against invented numbers. Minimal theme selector in the UI. | `backend/services/infographic_prompt.py`, `studio_generator.py`, `frontend/src/App.jsx` |
| Lifestyle | Explicit rules for exact product count, no duplicates, no floating and real placement. The reviewer now also reports duplicate and floating products, as warnings only (no paid retry). | `backend/services/lifestyle_scale.py` |
| Close-up | Lighting guidance by material (polished metal, glass, wood, textiles) in every close-up mode | `backend/services/closeup_prompt.py` |
| Bug: verification hidden from UI | `X-DeMaison-Dimension-Verified` was missing from CORS `expose_headers`, so the browser hid it. A multi-item image that failed verification could still be approved. | `backend/main.py` |
| Bug: usage under-counted | Tokens from text-only analysis and verification requests (Lifestyle and Close-up) were never recorded. Tokens spent before a failure were dropped. | `backend/services/studio_generator.py` |
| Bug: misleading cost text | The confirm dialog said "No automatic paid retries". Close-up can make 1 corrective retry (existing, tested default). The text is now accurate. | `frontend/src/App.jsx` |
| Bug: Pillow 14 removal | `Image.getdata()` (removed in Pillow 14) replaced with an equivalent NumPy read | `backend/services/closeup_analysis.py` |
| UX | A seller-correctable HTTP 422 (for example an invalid dimension value) now shows the server's message instead of "Check backend logs" | `frontend/src/App.jsx` |
| Tests | 43 new offline tests | `backend/tests/test_quality_upgrade.py` (new) |

### Details

#### 1. Single-product dimensions (`dimension_prompt.py`, new)

**Problem found in the audit.** `generate()` built the single-product dimension prompt by appending V8, V13, V14, V15, V17, V18, V22, `DIMENSION_ONLY` and `ARROWS_V2`. Several blocks contradicted each other:

- V8 and V13 told Gemini *"Do not add any text, rulers, arrows or numbers — the server will add ONLY the user-supplied measurements"* and *"DIMENSION … composited locally"*. The server has not drawn measurements for several versions.
- Other blocks told Gemini to draw arrows and labels.
- Values were sent as `width / height / depth` while later blocks described `LENGTH / BREADTH / HEIGHT`. The UI labels `width` as "Length (L)" and `depth` as "Breadth (B)", so the model had to guess the mapping. This caused axis swaps.
- Each value was sent twice: once raw (possibly with a comma) and once with comma → dot.

**Fix.** The stacked text is still assembled, unchanged (no other category is affected), but for a single-product dimension it is **replaced** by `build_dimension_prompt()`. This is the same pattern Close-up (V40) and Infographic (V4) already use. The new prompt follows the silver-clock reference:

- One product, pure white background, original camera angle kept.
- Height: a vertical line on the right. Length/width: a line below, parallel to the front base edge. Breadth/depth: a short receding line at the lower left.
- Thin black lines with arrowheads at **both** ends. Labels are only "value unit", with no H/W/L/B letters.
- A label inventory (exact list, each value once) and explicit "no value supplied → no line" handling.
- A period decimal separator. Values are kept exactly as typed ("4.50" stays "4.50"); only "," becomes "." and ".5" becomes "0.5".

**Validation before any paid call.** A non-numeric, zero, negative or out-of-range value, or an unsupported unit, returns HTTP 422 and makes no Gemini call. The existing message for "no values" is unchanged.

**Optional blind check** (`DEMAISON_DIMENSION_VERIFY=1`, off by default so single-product dimensions still make exactly one request). One text-only transcription, never told the expected numbers, followed by an exact Python comparison: value, unit, decimal comma, axis direction, extra or missing labels, product count. The result goes in `X-DeMaison-Dimension-Verified`, which the existing UI already uses to block approval. It never regenerates.

New response header: `X-DeMaison-Dimension-Mode: gemini-single`.

#### 2. Multi-product dimensions (`multi_item_gemini.py`)

The test-required interfaces are preserved unchanged: `measurement_spec`, `parse_label`, `build_prompt`, `build_verify_prompt`, `preflight`, `verify`, `compare_observation`, `check_mapping`, `review`, `warning_text`, `source_positions`, `style_reference_bytes`, `Layout`, `Verdict`. A test now checks that they exist.

- **Per-piece geometry (free, local).** `preflight()` now fills an optional `Layout.geometry` (default `{}`, so old callers still work). For each detected piece it records the two long-axis end points (as photo percentages), which end is wider (for example a spoon bowl or fork head), and the pixel length. `build_prompt()` adds one clause to that piece's own instruction line, for example: *"its long axis runs from its end at about (23% across, 51% down) to its other end at about (35% across, 28% down); its widest part is at the end near (35%, 28%)"*. Gemini is told where each length line must run and where the width line belongs, which helps with diagonal layouts like the cutlery reference. Compact (round or square) pieces get a "longest visible extent" hint instead.
- **Swapped-order guard (free, local).** In a flat-lay photo, `pixel length ÷ entered length` is about the same for every piece. If the set is clearly inconsistent (spread ≥ 1.8×) and swapping two rows would make it consistent (spread ≤ 1.35× and at least 1.6× better), the request is rejected with HTTP 422 `item_order_suspect` before any paid call. Milder inconsistencies become a warning in `X-DeMaison-QA-Warnings`. Control it with `DEMAISON_MULTI_DIM_SCALE_CHECK=strict|advisory|off` (default `strict`).
- The input UI, the item JSON format, the one-image-plus-one-blind-review flow, the "no automatic retry" rule and usage accounting are unchanged.

**Two-stage Gemini investigation.** A two-image-stage pipeline (Gemini draws lines, then Gemini adds labels) was evaluated and **not adopted**:

1. It doubles the paid image cost.
2. Each Gemini edit re-renders the whole photo, so product drift compounds across two edits.
3. The previous attempt broke 39 tests by replacing this module.

The adopted design is effectively two-stage with a **free** first stage. Local code detects, orders, validates and plans the geometry of every piece. Gemini then makes one image edit, and Gemini plus Python make one blind verification.

#### 3. Infographic themes (`infographic_prompt.py`)

- `build_infographic_prompt(note="", theme=None)` and `resolve_theme()`. Unknown or empty values resolve to **`luxury`**, which is the previous art direction, so old clients behave the same.
- `minimal`: calm off-white seamless studio, lots of negative space, a single type family, no icon row.
- `editorial`: tonal set on a visible grid, a three-level type hierarchy, numbered captions (01/02/03).
- All three themes share the product-fidelity rules, the "different real feature per inset" rule, the single NO ARROWS rule and the truthfulness rules. New in all themes: "never print dimensions, sizes, weights, capacities, prices or numbers unless they are in the seller notes", and "never a duplicate copy of the product".
- Backend: new optional form field `infographic_theme` (default `""`). Response header `X-DeMaison-Infographic-Theme`.
- Frontend: one "Infographic Theme" `<select>` in the existing *Product Customization* box, using the existing control styling. Per SKU, default Luxury.

#### 4. Lifestyle (`lifestyle_scale.py`)

- New prompt section **PRODUCT COUNT AND PLACEMENT**: show the product exactly once (or exactly the pieces of a set), no look-alike or mirrored duplicate, resting on or mounted to a real surface with a contact shadow, never floating, placed where such a product is really used.
- The result reviewer also answers `duplicate_product` and `floating`. Either one is reported as a fidelity warning. With the default `DEMAISON_LIFESTYLE_RETRY=0` this never triggers a second paid image.
- Everything else (scale planning, anchors, hero framing, identity extraction) is unchanged. All existing Lifestyle tests pass unmodified.

#### 5. Close-up (`closeup_prompt.py`)

The feature-analysis and crop pipeline is unchanged. Each of the three prompt modes gains one material-aware lighting line:

- Polished or plated metal: large diffused light and gradient reflections so engravings and cut-outs read clearly, with no blown highlights and no black mirror patches.
- Glass: transparency.
- Wood, stone, ceramic, leather and textiles: raking light to reveal real grain, glaze or weave.

#### 6. Bug fixes

- **CORS (`main.py`)**: added `X-DeMaison-Dimension-Verified` (the critical one), `X-Closeup-QA`, `X-Closeup-Mode` and `X-DeMaison-Infographic-Theme` to `expose_headers`. Without this, `r.headers.get('X-DeMaison-Dimension-Verified')` returned `null` in the browser (frontend on :5173, API on :8000), so the "✖ Measurements NOT verified — do not approve" lock never appeared.
- **Usage metering (`studio_generator.py`)**: `_UsageMeter` wraps the Gemini client for one `/generate` call and adds up the usage of every request. That includes the image, Lifestyle plan and review, Close-up analysis and verification, multi-item mapping and review, and any retry. It is still **one usage row per image**, as before. Multi-item numbers are identical to before (the existing tests prove this). Lifestyle and Close-up rows now include their text requests, which were missing. Failed generations now keep tokens already spent.
- **Confirm dialog text** now states the real behaviour: one paid image request per image, small text requests for some categories, and at most one automatic corrective Close-up image. Disable it with `DEMAISON_QA_RETRY=0`.
- **Pillow 14**: `Image.getdata()` removed from `closeup_analysis.py` (the result is the same).

### Files changed

```
backend/main.py                          CORS expose_headers (+4 lines)
backend/services/studio_generator.py     dimension prompt hook, validation, optional review, usage meter, theme field
backend/services/dimension_prompt.py     NEW
backend/services/multi_item_gemini.py    geometry hints, scale/swap guard (interfaces unchanged)
backend/services/infographic_prompt.py   three themes (default = previous look)
backend/services/lifestyle_scale.py      count/placement rules, duplicate/floating review fields
backend/services/closeup_prompt.py       material-aware light line
backend/services/closeup_analysis.py     Pillow 14-safe pixel read
backend/tests/test_quality_upgrade.py    NEW (43 tests)
frontend/src/App.jsx                     theme select + form field, accurate dialog text, 422 message
CHANGELOG.md, TEST_RESULTS.md, INSTALL_INSTRUCTIONS.md, ROLLBACK_INSTRUCTIONS.md, KNOWN_LIMITATIONS.md   NEW
```

No existing test was deleted, weakened, skipped or edited. Original Windows (CRLF) line endings were kept in the edited files.

### New optional environment variables (all have safe defaults)

| Variable | Default | Effect |
|---|---|---|
| `DEMAISON_DIMENSION_VERIFY` | `0` | `1` = one extra blind text request after a single-product dimension image |
| `GEMINI_DIMENSION_VERIFY_MODEL` | (`GEMINI_ANALYSIS_MODEL`) | Model for that check |
| `DEMAISON_MULTI_DIM_SCALE_CHECK` | `strict` | `advisory` = warn only; `off` = disable the swapped-order guard |
