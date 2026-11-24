# TEST RESULTS (v4)

Run on 2026-11-24 in the build sandbox (Linux, Python 3.13, Pillow 12.3, OpenCV 5.0). No network, no API key, **no real Gemini request**.

## 1. Summary

| Check | Result |
|---|---|
| Full backend suite, pytest | **348 passed, 2 skipped**, 199 subtests passed (5 min 38 s) |
| Full backend suite, unittest | **Ran 350 tests: OK (skipped=2)** |
| Same suite from a fresh extraction of the delivered ZIP | **348 passed, 2 skipped** |
| Of these, new V4 tests (`test_v4_accuracy.py`) | 74 tests, all passed |
| V1–V3 tests | 274 passed, 2 skipped, the same as v3. **No assertion was changed.** `tests/__init__.py` keeps them on the renderer they were written for (see §3). |
| Frontend bundle (esbuild, substitute for `npm run build`) | exit 0 |
| eslint `no-undef` on `App.jsx` | exit 0 |
| `App.jsx` line endings | CRLF kept (447 of 448 lines; the one original LF line unchanged) |

The two skipped tests are the optional comparison against an original project folder, as in v3.

## 2. What each kind of evidence means

| Kind | Meaning |
|---|---|
| **Deterministic local result** | The exact image the app delivers, made and audited in the test. This covers all dimension images. |
| **Real photo / real failed output** | Your own attachments, in `backend/tests/fixtures/`. |
| **Mocked Gemini** | The Gemini answer is simulated. The Infographic and Lifestyle design is simulated as a texture around the plate, with a small shift, scale and tint. |
| **Not tested here** | Real Gemini, rembg, Windows, `npm run build` / `npm run lint`. |

## 3. New V4 tests (`backend/tests/test_v4_accuracy.py`)

**Multi-product dimensions on your real set** (deterministic, real photo)
- 1024 px photo, your values (30 × 8.5, 27 × 7.5, 26 × 8, 28 × 7 cm):
  - exactly **4 products, 8 lines, 8 labels**, with the exact strings;
  - no "8 m", "30 cm" once, "27 cm" once;
  - each value on its own piece in photo order;
  - every length line covers ≥ 97% of its piece, including the middle two (measured 99.4–99.8%);
  - no arrowheads, neutral ink, no magenta;
  - product pixels byte-identical;
  - no stray pixels;
  - the independent line detector agrees;
  - 2000 × 2000 output.
- 1600 px original, where the ladle and the serving spoon touch:
  - split into 4 because 4 items are listed, and the audit passes;
  - **not** split without the item count;
  - refused (HTTP 422, no credits) when the count cannot be reached;
  - a single utensil is never cut at its neck, even when one item too many is listed;
  - the numbered preview splits the same way when the item count is sent.

**Other sets**
- 2, 3, 5 and 6 elongated pieces.
- 3 candle holders with heights.
- 6 bowls in mm (rearranged into 2 rows automatically).
- Horizontal pieces stacked vertically.

All pass the audit with the exact labels and line counts.

**Exact values**
- "30.50" and "8,5" print as "30.50" and "8.5"; "0.75 in", "12.25 mm" and "7.0 cm" print exactly.
- The single-product spec keeps the typed digits.
- The rendered label is exactly the spec string.

**Single product**
- 6 shapes: round, tall vase, wide tray, irregular, tilted, glass.
- × 6 measurement combinations: H; W; H + W; H + W + D; Ø + H; W + D in inches.

All 36 pass the audit with the exact labels. The tests also check:
- arrowheads at both ends;
- missing values never drawn;
- placement follows the outline (different products give different line positions, and the height line spans the product top to bottom within 4 px);
- the real clock and platter photos;
- a white dial inside a chrome ring stays part of the product;
- the product stays large (more than 55% of the canvas).

**The audit catches every defect class from your V3 images.** Each defect is injected and must be rejected:
- "8 m" instead of "8 cm";
- a duplicate label;
- an extra line;
- stray marks;
- a line across the product;
- an incomplete line;
- a measurement attached to the wrong piece.

**Fonts**
- The bundled font is used.
- With FreeType blocked (simulated `_imagingft` failure), the glyph sheet renders the same text size and the full pipeline still passes.
- When nothing works, a clear message ("reinstall Pillow… does not need to be disabled") is shown.
- The assets are present.

**Endpoint, dimensions**
- The default makes **0 Gemini requests** and creates **no client**; the usage row shows success and 0 tokens.
- The diameter field works, and invalid input gives 422.
- No API key is needed.
- The multi-item set makes 0 requests.
- A busy background without rembg makes **exactly 1** white-background request. That prompt contains no measurements and forbids text, numbers and lines.
- With `DEMAISON_DIMENSION_GEMINI_PREP=0` the request is refused with 422 and 0 requests.
- The Gemini renderer is still selectable.

**Infographic plates** (real photo; plate is deterministic)
- The count is confirmed via the item list.
- Each of the 9 designs holds exactly 4 non-overlapping original pieces inside its hero zone, filling ≥ 80% of it.
- Piece area ratios are preserved.
- Detail crops: ≤ 2 for a 4-piece set.
- Consecutive designs use different arrangements (overlap < 50%).
- The nine composition labels are unchanged.
- The prompt states "exactly FOUR" and forbids new products.
- An uncertain count (seller says 5, photo shows 4) keeps the photo group untouched.

**Restoration** (mocked Gemini design)
- Shift and scale are recovered exactly (1.02, +9, −6 px), and the originals are restored (correlation > 0.99).
- A fork replaced by a spoon is put back and flagged.
- An extra copy of any of the 4 pieces at 2 sizes is flagged (8 cases).
- A clean design gives no false extra-product flag.
- A design that moved the products is not restored.
- **All four real failed V3 outputs are flagged, and nothing is pasted over them**: the two five-utensil infographics, the fork-replaced infographic, and the round-spoon lifestyle image.

**Endpoints, Infographic and Lifestyle** (mocked Gemini)
- The infographic sends **one** request containing **only the plate**, and the result is restored.
- A real failed output gives `Product-Protection: failed`, `Infographic-Check: failed` and a warning, with no retry.
- Three clicks make three requests, with types 1 → 2 → 3.
- Lifestyle without contents is protected.
- Lifestyle with contents keeps its V3 behaviour and the contents.
- The round-spoon output is flagged.
- The protection switch works.
- Close-up is untouched.

**Frontend**
- Diameter is sent.
- A protection failure blocks approval.
- Regenerate still makes one request with the next design.
- The new header is exposed in CORS.
- The preview sends the item count.
- CRLF is kept.

### About `tests/__init__.py`

V4 changes two defaults: dimensions are local, and infographic / lifestyle use the plate. The V1–V3 test modules were written for the Gemini dimension renderer and the Gemini-only image path, and their fake Gemini returns flat test images.

`tests/__init__.py` therefore sets `DEMAISON_DIMENSION_RENDERER=gemini` and `DEMAISON_PRODUCT_PROTECTION=0` with `setdefault` (only if not already set). Those 274 tests keep testing the code paths they were written for, which still ship and can be selected. The V4 module sets the new defaults explicitly.

No existing assertion was edited, weakened or skipped.

## 4. Acceptance test on your machine (needs real Gemini for the last two)

1. `python -m pytest backend\tests -q` → 348 passed, 2 skipped. Then run `npm run build` and `npm run lint`.
2. **Multi-item dimension** with your 4-piece photo and values. Expect:
   - **no** image credits used (the usage row shows 0 tokens);
   - 4 products, 8 lines, 8 correct labels;
   - "✓" (not "NOT verified").

   Try the 1600 px photo where the pieces touch too: after *Preview piece numbers* you should see 4 numbers.
3. **Single dimension** (for example a clock) with L/B/H, and a round item with Diameter + Height. Expect no credits and arrowheads at both ends.
4. **Infographic** (paid): click Generate, then Regenerate twice. Each image should show **exactly your 4 original utensils**: the real fork and the real flat spoon. The backend console prints `product protection: restored`. If a card says "Products NOT verified", Gemini moved or re-drew the products. Send me the console line `product protection: failed ... metrics=...`.
5. **Lifestyle** (paid), on the utensil set: the flat serving spoon must stay flat. The console shows `product plate: 4 product(s)` and `product protection: restored`.
