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


### Local White angles and Dimension

The full set uses one photo per SKU. The uploaded White angle is cleaned
locally. The other White views are rendered by a self-hosted TripoSR
worker. Unseen surfaces are inferred from the photo. Both Dimension modes
use the existing local renderer and entered measurements. White and
Dimension cannot use Gemini, even on older endpoints or failed cut-outs.
Gemini is used for Lifestyle, Infographic and Close-up.

Run the White worker on a computer with enough memory for PyTorch and the
1.7 GB MIT-licensed TripoSR checkpoint. The worker runs in its own process
so the Render web service does not load model weights. The CPU build can
run on a workstation without a GPU. On Windows, from the repo root:

```powershell
.\.venv\Scripts\python -m pip install -r backend\requirements.txt -r backend\local_views\requirements.txt
.\.venv\Scripts\python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.7.1 torchvision==0.22.1
.\.venv\Scripts\python -m backend.local_views.prepare
.\.venv\Scripts\python -m uvicorn backend.local_views.worker:app --host 127.0.0.1 --port 8781
```

The assets setup downloads a pinned TripoSR revision and verifies its
checkpoint checksum. Rendering uses the downloaded model and does not
require an external inference service. To use a compatible NVIDIA GPU,
install the matching PyTorch and torchvision CUDA builds. The worker
selects CUDA when available and defaults to CPU otherwise.

With the worker and the FastAPI app on the same host, the default worker
URL is `http://127.0.0.1:8781`. For a backend still hosted on Render, run
the worker on your own machine or a separate host with a reachable HTTPS
endpoint. Set `DEMAISON_WHITE_WORKER_URL` on Render to that HTTPS endpoint
and set the same private `DEMAISON_WHITE_WORKER_TOKEN` on Render and the
worker. The worker process reads its settings from its environment.
