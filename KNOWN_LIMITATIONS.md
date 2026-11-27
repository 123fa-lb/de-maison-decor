# Known limitations and pending real-world tests (V5)

## What has been verified, and how

| Area | Evidence |
|---|---|
| Dimension images (single and multi-product) | **Real pixels, offline.** All 28 golden cases are byte-identical to V4, and low-memory mode equals normal mode. |
| Memory of local jobs | **Real measurements** in a fresh Linux process (MEMORY_ANALYSIS.md). **Render itself was not measured.** |
| White Angle 1, local | **Real pixels** on your 4-piece set, the clock and the platter: all pieces kept, pure white canvas. See `docs/v5_white_angle1_local.jpg`. |
| Infographic, Lifestyle, Close-up, White angles 2–4 | **Mocked Gemini only.** The tests check what is sent: prompt, references, number of requests and headers. **No real Gemini image was generated or reviewed for V5.** Visual quality, spelling inside images, exact piece count and no-arrows compliance are therefore **not verified**. |
| Frontend | `App.jsx` syntax was checked with esbuild, and ESLint reports 0 errors. **A full `npm run build` was not run here** (no network to install Vite), so please run it on Windows. |

## Pending real-world tests (please run; each is one paid click unless noted)

1. **Render memory**, free. Follow steps 1–3 in MEMORY_ANALYSIS.md §6. The Render issue counts as fixed only after this.
2. **Infographic ×3** for the 4-piece spoon set. Click Generate, then Regenerate twice. Check the following:
   - three different designs (Lifestyle, Editorial, Studio);
   - exactly 4 pieces, with the fork still a fork and the flat spoon still flat;
   - no arrows or lines;
   - correct spelling and no repeated words.
3. **Multi-product close-up** for the set (bronze/silver reference style). Check the diagonal arrangement, heads and handles, white background, and no text.
4. **Lifestyle** for the set. Check the count, the scale, a neutral white balance, and that the pieces rest on a surface rather than floating.
5. **White angles 1–4**. Angle 1 should be instant and free. Angles 2–4 should show genuinely different views.

## Known limitations

- **Gemini follows instructions approximately.** Prompts now:
  - give exact counts and your piece names in left-to-right order;
  - state that several photos show the same products;
  - include shape rules (a fork stays a fork);
  - forbid arrows and fabricated claims.

  Gemini can still occasionally add, merge or re-shape a piece, or misspell a word. **That is why every infographic is marked "Manual review recommended".** V5 does not paste cut-outs back, as you asked.
- **No automatic retry.** A poor result needs a deliberate Regenerate click, which is one paid request.
- **Multi-product dimension on Render needs a plain light background.** The heavy segmentation model is not used on Render, and a busy background gets "Please use a product photo on a plain light background." On Windows with rembg (`DEMAISON_LOW_MEMORY=0`) the V4 behaviour is unchanged.
- **The independent second detector** for dimension images is skipped on Render to save about 210 MB. The exact pixel audit (lines, labels, stray pixels, product coverage) still runs on every image.
- **White Angle 1, local**:
  - It uses the photo's own camera angle. If your main photo is not a front view, upload a photo named for the angle you want (see GENERATION_BREAKDOWN.md).
  - It keeps the photo's own soft lighting.
  - Neutral grey shadows are removed; dark or coloured shadows may stay.
  - It falls back to one Gemini request when the product touches the photo edge or the background is busy.
- **White Angles 2–4** are new camera positions created by Gemini, so they are marked for manual review.
- **Category detection for the multi close-up** uses words in your note or item names: utensils, candle holders, bowls and vases. Other sets get a generic "signature details" focus.
- **Server memory baseline unknown.** The FastAPI, google-genai and pymongo footprint on Render could not be measured here. The worst job is estimated at about 370–440 MB in total, which may exceed the 400 MB headroom target. See MEMORY_ANALYSIS.md §7 for options.
- **Very large JPEGs** (more than twice the working size) are decoded at a reduced scale. On Render this also applies to dimension inputs, so a 24 MP photo can differ by a fraction of a pixel at the edges compared with Windows. The values and styling are the same.
- `requirements-render.txt` was not install-tested here.
- The V4 dimension limitations still apply (see the V4 notes in CHANGELOG.md):
  - the depth line is drawn as a diagonal;
  - hidden overlaps between touching pieces cannot be recovered.
