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
