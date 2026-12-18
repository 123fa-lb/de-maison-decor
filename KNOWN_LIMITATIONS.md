# Known limitations (V6 additions; the V5 notes below still apply)

## White Background V6

- **New camera views work for turned (rotationally symmetric) products on the CPU engine.** Lamps, vases, candle holders, bottles, bowls and jars are covered. For other shapes, images 2–4 come from the client's real photos:
  - a clock with feet, a platter, or a cutlery set gets image 1 from the real photo;
  - a second photo from another side becomes image 2;
  - for the remaining angles, the client is asked for another photo.
  Making views of such products needs a GPU engine (Hunyuan3D-2.1 or SF3D). Their adapters are included but **were not run** (no GPU, gated weights). Test them before enabling them.
- **High-angle views are often declined** for products photographed at eye level (lamp: 10% of the top would be guessed). The client is asked for a photo from above. The output is never invented.
- **Small artefacts can remain** on generated views of turned products, typically faint arcs on a glossy base top or a soft seam where photographed texture meets continued pattern. Review the generated angles before publishing.
- **The phone-photo tests used a synthetic photo**: the real lamp photo composited onto a cluttered scene, tilted 6.5° with keystone perspective, uneven light and dust specks. The method was confirmed on it; a real phone photo was not available.
- **Google AI-image metadata.** Google asks for IPTC `DigitalSourceType` on generative-AI images. The lathe views are geometric re-projections of the real photo. If you enable a learned GPU engine, add `trainedAlgorithmicMedia` metadata for those views; this is not implemented.
- **Renderer availability.** The extra angles exist only while your renderer PC and its tunnel are online. If either is off, the client sees *"Extra angles are temporarily unavailable…"*, and real-photo images still work.
- **Speed.** About 20–40 s per generated view on a typical PC CPU. The renderer serves one job at a time, so a bulk job of many SKUs runs sequentially.
- **Amazon rules** are cited from secondary sources, because Seller Central requires a login. Please confirm them in your account.

## Close-up

- Set detection uses the existing Gemini analysis. Its real accuracy on overlapping pieces was tested **only with a mocked Gemini**: the prompt and routing were checked, not the model's answer. Try it on 2–3 real sets after deploying (paid calls).

---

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
- **Multi-product dimension needs clearly separated products.** Render uses a compact local cut-out model for photos with busy backgrounds. If the pieces cannot be isolated reliably, use a product photo with a plain light background and space between pieces.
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
