# ROLLBACK INSTRUCTIONS (V5 → V4.3)

V5 changes **source files and docs only**. It makes no database, usage-table, history, credentials or `.env` changes. Usage rows have the same format; local white views are recorded as `local-white-background` with 0 tokens.

## Option A: switch individual behaviour off (`.env` or Render Environment)

| To undo | Setting |
|---|---|
| Local white Angle 1 (always use Gemini) | `DEMAISON_WHITE_HYBRID=0` |
| Low-memory mode (only with 2 GB+ RAM and rembg installed) | `DEMAISON_LOW_MEMORY=0` |
| Skipping the independent dimension detector | `DEMAISON_DIMENSION_INDEPENDENT_CHECK=1` |
| One heavy job at a time | `DEMAISON_HEAVY_JOBS=2` (or more) |
| No automatic QA retry | `DEMAISON_QA_RETRY=1`; this re-allows one paid retry |
| Memory log lines | `DEMAISON_MEMORY_LOG=0` |

The following have no switch:
- the three infographic designs;
- the multi-product close-up;
- the four white-angle prompts;
- the professional messages.

## Option B: full rollback

The simplest way is to return to your untouched `D:\DE-MAISON-V43` folder. On Render, redeploy the previous commit, and you can leave the new environment variables in place because they are harmless.

To roll back inside the V5 folder instead:

1. Stop the backend and the frontend.
2. Restore these from your V4.3 project:

```
backend\main.py
backend\services\studio_generator.py
backend\services\dimension_local.py
backend\services\dimension_render.py
backend\services\generation_qa.py
backend\services\infographic_prompt.py
backend\services\lifestyle_scale.py
backend\services\multi_item_canvas.py
backend\services\multi_item_dimensions.py
backend\services\multi_item_gemini.py
backend\services\product_count.py
backend\services\white_background.py
backend\services\product_plate.py
backend\tests\  (whole folder)
frontend\src\App.jsx
.gitignore
```

3. Delete the files V5 added:

```
backend\services\memory_guard.py
backend\services\client_messages.py
backend\services\closeup_multi.py
backend\services\product_identity.py
backend\services\white_views.py
backend\requirements-render.txt
backend\tools\render_v5_examples.py
docs\v5_white_angle1_local.jpg
MEMORY_ANALYSIS.md  RENDER_ENVIRONMENT.md  GENERATION_BREAKDOWN.md
```

4. Run `Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force`, then restart.

Restore `studio_generator.py`, `main.py` and the services together, because they import each other.
