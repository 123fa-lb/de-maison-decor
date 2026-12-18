# TEST RESULTS (V6)

## GitHub integration verification

The final source passed 47 backend and renderer tests and 10 subtests on Linux CPU. The frontend built successfully and lint reported the three existing warnings. New coverage checks malformed photos, fallback to a usable second photo, and authorization before parsing renderer uploads.

A real local HTTP renderer generated the supplied lamp's Three-quarter and Side views. It declined the High-angle request because the top was not sufficiently visible. The cutlery set produced the original White view and required another photo for an angled view. Real Gemini Close-up output and the optional GPU engines remain unverified.

## Original package verification

Run on 2026-12-18 on a Windows 11 PC (CPU only, no GPU), Python 3.12 venv, Node 24. **No real Gemini request was made.** Gemini was either mocked (tests) or replaced by a recording stub (Studio run), so no credits were used.

## 1. Automated

| Check | Result |
|---|---|
| `python -m pytest backend/tests renderer/tests -q` | **43 passed**, 10 subtests passed (1 min 53 s) |
| New `backend/tests/test_white_pipeline.py` | 14 passed. Covers: both photos cut off; first cut off + second complete; second photo of the same view (mirrored) not counted; a different second photo counted; tilt levelled; asymmetric product keeps its pose; glued cable removed; slim stem kept; two-material product not relit; plain client messages; mirrored renderer view refused and not archived; renderer refusal message; renderer offline message; **all 4 variations × (normal + Regenerate) with `gemini_client.connect` and `google.genai.Client` set to fail the test on any call**. |
| New `renderer/tests/test_lathe.py` | 5 passed. Covers: the reconstruction matches the photo (IoU ≥ 0.90); the three-quarter view really turns the surface (striped vase); a jug with a handle is declined; the server refuses a wrong token (401) and returns a transparent PNG with the right one. |
| Updated `backend/tests/test_catalog_quality.py` | White: 4 labelled images, the second photo used as a real view, and the legacy routes never call the provider. Close-up: an overlapping set found by the Gemini analysis when the local count sees one shape (3 calls, set prompt); a single product leaves the set decision to Gemini. 30-day history keeps the white view label. |
| Frontend `npx oxlint` | 0 errors, 3 warnings (all on lines unchanged since the base commit) |
| Frontend `npx vite build` | OK |

## 2. Real pixels, the renderer and pipeline over HTTP (`renderer.server` on 127.0.0.1:8090, engine `lathe`)

The real backend pipeline (`white_pipeline.make_view`) called the real renderer. Gemini was patched to raise if touched.

| SKU (source) | #1 | #2 | #3 | #4 |
|---|---|---|---|---|
| Lamp, your studio photo (1.webp) | real photo, ready | three-quarter view, ready | side view, ready | declined: "please upload a photo … taken from above" (10% of the top unseen) |
| Lamp, crooked cluttered phone photo* | real photo, levelled 5.75°, 3 cables removed | three-quarter view, ready | declined (side 10% unseen) | declined (top) |
| Lamp, top cut off + complete second photo | complete photo used as #1 | three-quarter view | declined | declined |
| Lamp, top cut off only | "The product is cut off …" ×4 | | | |
| 4-piece spoon set (your fixture) | real photo, ready | declined: not a turned shape → asks for a second photo | declined | declined |
| Clock (your fixture) | real photo, ready | declined (not a turned shape) | declined | declined |
| Platter (your fixture) | real photo, ready | declined (not a turned shape) | declined | declined |

\* Synthetic: your lamp photo composited onto a cluttered table with cables, a mug, books and a plant; tilted 6.5°; keystone perspective; a light fall-off; dust specks. No real phone photo of the product was available.

Distinctness of the generated lamp views against the photo (outline IoU / shading NCC after scale normalisation; refused at ≥ 0.95 and ≥ 0.90):
- three-quarter: 0.942 / 0.814;
- side: 0.942 / 0.833.

Visually inspected:
- the diamond pattern continues around the shade;
- the button moves with the rotation and is not duplicated on the back;
- the gold stem keeps its finish;
- base reflections no longer turn with the product.

Defects found and fixed during these runs:
- cable debris;
- tilt not applied;
- a light correction triggered by two materials;
- a base-top reflection smear;
- a "button glow" baked into the lighting;
- a shadow under the foot read as geometry;
- vertical stripes treated as reflections.

## 3. Real Studio workflow (browser)

Setup:
- backend `backend.main` with an in-memory MongoDB (mongomock) and an in-memory GridFS stand-in (mongomock's GridFS does not work with pymongo 4.19);
- a Gemini stand-in that logs every call;
- the Vite dev frontend;
- the renderer;
- signed in through the normal login page.

Input: one **mixed bulk ZIP** with folders LAMP-STUDIO, LAMP-PHONE, LAMP-CROPPED-ONLY, LAMP-CROPPED-PLUS (2 photos), SPOON-SET and CLOCK. Requested: White × 4 for every SKU, and Close-up for SPOON-SET and LAMP-STUDIO (26 images).

| Check | Result |
|---|---|
| Folder → SKU grouping | 6 SKUs, LAMP-CROPPED-PLUS with 2 photos |
| Created / refused | **11 created, 15 refused**. Each refusal is listed under "Images to retry" with its own sentence (cut off; side view needs a photo from the side; view from above needs a photo from above; angled view needs a photo from a front corner). |
| White labels | Original view / Three-quarter view / Side view |
| **Gemini calls during the whole run** | **6, all from the 2 Close-ups** (set analysis, image, review each). **0 from the 24 White requests.** |
| Multi-product Close-up | SPOON-SET: local count 4 → set path; the analysis call carries the set check and the image call follows |
| Generated Images (30 days) | 11 entries with view labels. Failed requests were not archived. |

Close-up images in this run were stub images (crops marked "TEST STUB"): **real Close-up quality was not tested**, because that needs paid Gemini calls.

## 4. Not tested

- Render deployment and Render memory with V6;
- the Vercel deployment;
- the Cloudflare tunnel;
- the GPU engines (Hunyuan3D-2.1, SF3D: no GPU, gated weights);
- a real phone photo (a synthetic one was used);
- real Gemini Close-up quality on overlapping sets.

---

# TEST RESULTS (V5)

Run on 2026-11-28 in the build sandbox: Linux, Python 3.13, no network, no API key, **no real Gemini request**.

## 1. Summary

| Check | Result |
|---|---|
| Full backend suite, pytest, run from a **fresh extraction of the delivered ZIP** | **349 passed, 2 skipped**, 135 subtests passed (4 min 28 s) |
| Full backend suite, unittest, fresh extraction | **Ran 351 tests: OK (skipped=2)** |
| New V5 tests (`backend/tests/test_v5_production.py`) | 28 passed |
| Dimension golden comparison with V4 (28 cases, md5 of each delivered JPEG plus the audit) | **28/28 byte-identical** |
| Frontend: esbuild syntax check of all `.jsx` files | exit 0 |
| Frontend: ESLint (`no-undef` and recommended rules) | 0 errors |
| Frontend: `npm run build` / `npm run lint` (Vite, oxlint) | **not run here** (no network to install them); please run on Windows |
| Secrets scan of the ZIP (API keys, Mongo URIs, `.env`) | none found |

The two skips are the optional comparison against an original project folder, as in V3 and V4.

## 2. Kinds of evidence

| Kind | Covers |
|---|---|
| **Real, local pixels** | Dimension images, white Angle 1 local views, product counts, and low-memory vs normal mode, all on your real photos in `backend/tests/fixtures/`. |
| **Real measurement** | Peak memory in a fresh Linux process (`MeasuredPeakMemory`): multi 298 MB, single 165 MB, white local 150 MB, product count 178 MB, all under the 360 MB test limit. **Not measured on Render.** |
| **Mocked Gemini** | Infographic, Lifestyle, Close-up and White angles 2–4. The tests check the prompt, the references, the request count and the headers, **not the image Gemini would return**. |
| **Not tested** | Real Gemini output quality, Render, Windows, rembg, `npm run build`. |

## 3. New V5 tests

| Group | What is checked |
|---|---|
| LowMemoryMode | Automatic on Render with an explicit override. The heavy model is never loaded or imported. A busy background gets a professional refusal. Heavy jobs run one at a time. Memory log line. The independent detector is skipped only in low-memory mode while the audit still passes. |
| MeasuredPeakMemory | The four local jobs stay under 360 MB in a fresh process (Linux only). |
| DimensionRendererUnchanged | Identical pixels in low-memory and normal mode. Single and multi stay local with 0 Gemini calls and the "ready" state. Busy multi-product photo → 422 with the professional message. |
| ThreeInfographicDesigns / InfographicEndpoint | Rotation 1→2→3→1. Each design's brief. No arrows. Typography and truth rules. Names, references and wording reach the prompt. One image request per click. No plate. Professional 502 message. |
| LifestyleIdentity | Names, shape rules, realism, quantity and props in the prompt. Exactly one image request. |
| MultiProductCloseup | One combined request with no analysis. Diagonal arrangement, cropping, white background, reflections, no text. Category focus. The single close-up is unchanged. |
| WhiteViews | Four distinct angle prompts. Local rules. Angle 1 local is free, 2000 px with pure white margins, and all 4 pieces are kept. Angles 2–4 make one request each and are marked "review". An unreliable cut-out falls back to one request. |
| ClientMessages / IdentityHelpers | No technical words in any client message or UI string. "Failed" appears only for an actual failed check. Name parsing. |

## 4. Legacy tests changed because the requirement changed

Each change is commented in the test file.
- **9 → 3 infographic designs and new theme keys**: `test_production_fixes`, `test_quality_upgrade`, `test_refinement`.
- **Close-up/QA retry is off by default**: `test_lifestyle_fidelity`. `tests/__init__.py` sets `DEMAISON_QA_RETRY=1` only for the legacy retry tests.
- **Professional error text** instead of "Generation failed: …": `test_generate_flows`.
- **Product plate removed**: plate sections were removed from `test_v4_accuracy`, and the frontend contract was updated for the review headers.
