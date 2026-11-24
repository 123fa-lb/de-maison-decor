# INSTALL INSTRUCTIONS (v4)

Install into an **isolated copy** first. Your V3 project is at `D:\DE-MAISON-V3`.

## 1. Make a test copy

```powershell
Copy-Item D:\DE-MAISON-V3 D:\DE-MAISON-V4 -Recurse
```

Extract this ZIP **over** `D:\DE-MAISON-V4`. Your `.env`, `node_modules`, virtual environment, usage database and `backend\data\generated_history` are not in the ZIP and are not touched.

Make sure the new folder `backend\assets\fonts\` was extracted; it holds four files.

## 2. Dependencies

Nothing new to install. v4 uses Pillow, numpy, OpenCV, scikit-image and rembg, which are already in `backend\requirements.txt`.

**Windows Application Control / Pillow `_imagingft`.** The measurement labels need no change to Windows security:

- If FreeType loads, the bundled font `backend\assets\fonts\FiraSans-Medium.ttf` is used.
- If `_imagingft` is blocked, the bundled glyph sheet is used automatically. The backend console says so once: `label font: FreeType fonts unavailable ... using the bundled glyph sheet`.
- If even that fails, the error names what was tried. The fix is `python -m pip install --force-reinstall pillow` inside the venv.

Check which font is active (prints `truetype:FiraSans-Medium.ttf` or `glyph-sheet`):

```powershell
cd D:\DE-MAISON-V4
.\venv\Scripts\python -c "from backend.services import label_text; print(label_text.diagnostics())"
```

Adjust `.\venv` to your environment's folder.

## 3. Offline tests (free: no API key, no credits)

```powershell
cd D:\DE-MAISON-V4
python -m pytest backend\tests -q          # expected: 348 passed, 2 skipped
python -m pytest backend\tests\test_v4_accuracy.py -q    # the new V4 tests only
cd frontend; npm run build; npm run lint; cd ..
```

The full suite takes about 5 minutes; the dimension tests render real 2000 px images.

## 4. Start the test copy

Use the same `.env`; nothing new is required.

```powershell
uvicorn backend.main:app --port 8001
cd frontend; $env:VITE_API_URL="http://localhost:8001"; npm run dev
```

## 5. Settings (all optional; defaults shown)

```
DEMAISON_DIMENSION_RENDERER=local      # gemini = V3 behaviour (Gemini draws the measurements)
DEMAISON_DIMENSION_GEMINI_PREP=1       # 0 = never use Gemini for the white-background preparation
DEMAISON_PRODUCT_PROTECTION=1          # 0 = V3 infographic / lifestyle behaviour (no product plate)
DEMAISON_LABEL_FONT=                   # optional path to another .ttf for the measurement labels
DEMAISON_LABEL_FONT_MODE=              # glyph-sheet = force the FreeType-free label renderer
```

When you are satisfied, copy the same files into your main project, keeping your `.env` and data folders.
