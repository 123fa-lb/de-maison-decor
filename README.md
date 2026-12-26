# Product Studio

Product photo to marketplace images: white background, lifestyle, infographic, dimension and close-up.

## Start on this computer
1. Double-click `start.bat`. It opens http://localhost:8000 and creates a `.env` file the first time.
2. Put your key in `.env` (`GEMINI_API_KEY=...`), close the black window and run `start.bat` again.

`DEMO_MODE=1` in `.env` lets you click through everything without a key.

## What costs money
Each product's AI images are grouped into as few Gemini requests as possible:

| Package | Images | Gemini requests |
|---|---|---|
| Option A (default): 2 white, 2 lifestyle, 2 close-up, 2 infographics | 8 | 4 |
| Option B: 5 white, 4 lifestyle, 2 close-up, 2 infographics | 13 (+2 free extra lifestyle) | 6 |

Up to four white views come from one 2 x 2 sheet, and lifestyle and close-up photos come four to a sheet.
**Batch** (default) sends the requests to Google together at half price; it usually takes minutes, at most 24 hours.
**Instant** costs double. Google list price per request (batch / instant):

| Size | Batch | Instant |
|---|---|---|
| 2K (each photo in a sheet is about 1024 px) | $0.0252 | $0.0504 |
| 4K (each photo in a sheet is about 2048 px) | $0.0567 | $0.113 |

Quality "Economy" makes everything at 2K: Option A is about $0.08 (about ₹8) per product in batch, including the
uploaded photos. "Balanced" makes the white sheet at 4K (about ₹10.5). "Make again" is one instant 2K request
(about ₹4.80). Dimension images and the free white-background mode cost nothing. When Google is busy (it charges
nothing then) an instant request is tried once more; nothing else is retried.

## Where to change things
- `backend/prompts.py`: photo style, Indian scenes, retouching rules
- `backend/prompts.py` also holds the ten infographic templates
- `backend/layouts.py`: the free dimension image
- `frontend/src/`: screens. After editing, run `npm install` once and then `npm run build` in `frontend`.

## Online (Render + Vercel)
- Backend on Render: build `pip install -r backend/requirements.txt`, start
  `uvicorn backend.main:app --host 0.0.0.0 --port $PORT --proxy-headers`. Environment: the values in `.env.example`.
  On Render the small built-in cut-out model is used, so 512 MB is enough.
- Frontend on Vercel: root `frontend`, build `npm run build`. `frontend/vercel.json` forwards `/api` to the Render
  address, so change it there if the server moves. `VITE_API_URL` is no longer used.
- Sign-in uses the existing accounts in MongoDB. Images, runs and the cost report are kept in MongoDB for 7 days,
  because Render's own disk is wiped on every restart.
- Render Free sleeps after 15 minutes without visits; the first sign-in after that waits about a minute.

Test: `.venv\Scripts\python tests\test_app.py`
