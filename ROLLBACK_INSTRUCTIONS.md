# ROLLBACK INSTRUCTIONS (v4 → v3)

v4 changes **source files only**, plus bundled font assets. It makes no database, usage-table, history, `.env` or dependency changes.

## Option A: switch the new behaviour off (no file changes)

| To undo | Setting in `.env` |
|---|---|
| Local dimension rendering (Gemini draws the measurements again, exactly as in V3) | `DEMAISON_DIMENSION_RENDERER=gemini` |
| The one-request white-background preparation for busy backgrounds | `DEMAISON_DIMENSION_GEMINI_PREP=0` |
| Product plate and restoration for Infographic and Lifestyle | `DEMAISON_PRODUCT_PROTECTION=0` |

Restart the backend after changing `.env`.

Some changes have no switch:
- the Diameter field;
- splitting touching pieces when your item list says so;
- typed digits being kept;
- level measuring of round pieces in the planner.

For those, use Option B.

## Option B: full rollback to v3

The simplest way is to return to your untouched `D:\DE-MAISON-V3` folder, or to re-extract `DeMaison-V3-PRODUCTION-FIXES-FULL-PROJECT.zip`.

To roll back inside the v4 folder instead:

1. Stop the backend and the frontend.
2. From the v3 ZIP, overwrite:

```
backend\main.py
backend\services\studio_generator.py
backend\services\multi_item_dimensions.py
backend\services\multi_item_gemini.py
backend\services\multi_item_canvas.py
backend\services\multi_item_guides.py
backend\services\product_count.py
backend\tests\__init__.py
frontend\src\App.jsx
CHANGELOG.md  TEST_RESULTS.md  KNOWN_LIMITATIONS.md  INSTALL_INSTRUCTIONS.md  ROLLBACK_INSTRUCTIONS.md
```

3. Delete the files v4 added:

```
backend\services\dimension_local.py
backend\services\dimension_render.py
backend\services\label_text.py
backend\services\product_plate.py
backend\assets\                       (whole folder)
backend\tests\test_v4_accuracy.py
backend\tools\render_v4_examples.py
backend\tools\build_label_glyph_sheet.py
backend\tests\fixtures\real_4piece_original_photo_touching.jpg, real_clock_three_quarter_photo.jpg,
    real_platter_photo.jpg, real_v3_*.jpg
docs\v4_*.jpg
```

4. Remove stale bytecode and restart:

```powershell
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
```

5. Check: `python -m pytest backend\tests -q` should report **274 passed, 2 skipped** (the v3 result).

Restore these files together: `studio_generator.py` (v4) imports `dimension_local` and `product_plate`.

## Data written while v4 was active

- Usage rows have the same format. Local dimension images are recorded with model `local-dimension-renderer` and 0 tokens.
- Generated images stay in the history folder as before.
