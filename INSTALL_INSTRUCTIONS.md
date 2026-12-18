# INSTALL INSTRUCTIONS (V5), Windows PowerShell

Install into an **isolated copy** first. These steps assume your current V4.3 project is at `D:\DE-MAISON-V43`; adjust the paths if yours differ.

## 1. Make a test copy

```powershell
Copy-Item D:\DE-MAISON-V43 D:\DE-MAISON-V5 -Recurse
```

Extract `DeMaison-V5-FINAL-PRODUCTION-FULL-PROJECT.zip` **over** `D:\DE-MAISON-V5`, choosing "Replace the files in the destination".

The ZIP contains no `.env`, `node_modules`, virtual environment, database, history or backup folders, so yours are not touched.

V5 **deletes one file** that V4/V4.3 had. Remove it from the test copy:

```powershell
cd D:\DE-MAISON-V5
Remove-Item backend\services\product_plate.py, backend\tools\render_v4_examples.py, docs\v4_infographic_plates.jpg -ErrorAction SilentlyContinue
Remove-Item backend\services\premium_composite.py -ErrorAction SilentlyContinue   # unused V4.3 experiment
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
```

## 2. Dependencies

Nothing new. On Windows, keep using `backend\requirements.txt`; rembg stays available there. `psutil` is optional and only used for the memory log on Windows.

```powershell
.\venv\Scripts\Activate.ps1           # your existing environment
```

## 3. Offline tests (free: no API key, no credits)

```powershell
cd D:\DE-MAISON-V5
python -m pytest backend\tests -q                               # expected: 349 passed, 2 skipped
python -m pytest backend\tests\test_v5_production.py -q         # the 28 new V5 tests
cd frontend; npm run build; npm run lint; cd ..
```

The full suite takes about 5 minutes.

`MeasuredPeakMemory` is skipped on Windows, because it reads Linux `/proc`; that shows up as 1 extra skip on Windows. Every Gemini call in the tests is mocked.

## 4. Start the test copy (same `.env`)

```powershell
uvicorn backend.main:app --port 8001
# second window:
cd frontend; $env:VITE_API_URL="http://localhost:8001"; npm run dev
```

To try the Render behaviour on Windows, start the backend with `$env:DEMAISON_LOW_MEMORY="1"` first.

## 5. First real checks (paid, a few clicks)

Follow "Pending real-world tests" in `KNOWN_LIMITATIONS.md`.

## 6. Render

1. Add the variables in `RENDER_ENVIRONMENT.md`.
2. Deploy yourself; nothing was pushed or deployed for you.
3. Verify memory as described in `MEMORY_ANALYSIS.md` §6.


## Studio workflow fixes on the existing deployment

Keep the Render backend and Vercel frontend on the same revision. The backend uses
the existing `MONGODB_URI` and `MONGODB_DB_NAME` for sign-in, generated images
and usage. Its MongoDB user needs read/write and index access for that database.
New images are stored in the `generated_images` GridFS bucket for 30 days.
Existing disk history is readable while the files are present. Copy any files
you need to retain before redeploying a Free Render instance.

Use `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) as a secret on Render. Set
`GEMINI_IMAGE_MODEL` only when using a different image-capable model. Provider
usage is recorded in `image_usage`. The report displays usage from generation
responses, and links to AI Studio for the actual prepaid balance.


### Gemini generation and Render

White Background, Lifestyle, Infographic and Close-up run through Gemini. Both Dimension modes render on the backend using the supplied measurements. Keep `GEMINI_API_KEY` in Render's environment. The default White model is `gemini-3.1-flash-image` and its default resolution is 2K. `GEMINI_WHITE_IMAGE_MODEL` and `DEMAISON_WHITE_IMAGE_SIZE` allow per-deployment overrides. The PC-renderer settings from V6 are no longer read.

Deploy the Render backend and Vercel frontend from the same revision. Run one paid White image first to confirm the production Gemini project can generate output. Check the label and the image in Generated Images. Use a complete lamp photo to check the camera views and the cutlery reference to check the grouped Close-up.

### Estimated credits

In Credits, enter the current prepaid balance and your INR-per-USD rate to start an estimate as of that moment. The Studio deducts subsequent recorded usage, including analysis and retries. Per-SKU spending uses the selected report period. Reset the starting balance against Google AI Studio after top-ups or spending outside the Studio. The actual prepaid balance remains in Google AI Studio. Estimates use [Gemini standard API pricing](https://ai.google.dev/gemini-api/docs/pricing).


### Close-ups of product sets

Choose Close-up for the SKU holding the reference photos. The studio checks
whether the photos show a set and uses a grouped macro composition when
several pieces are visible together. The multi-item measurements checkbox
controls Dimension images.
