# SETUP V6: White Background hybrid (zero Gemini) + Close-up set detection

Check out the V6 revision before starting the renderer. The existing Studio backend remains on Render and the frontend remains on Vercel.

## 1. Self-hosted renderer (your PC or GPU server)

Follow `renderer/README.md`. In short:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r renderer\requirements.txt
$env:RENDERER_TOKEN = "<40 random characters, keep secret>"
$env:RENDERER_ENGINES = "lathe"
$env:RENDERER_CUTOUT = "1"
uvicorn renderer.server:app --host 127.0.0.1 --port 8090
```

For a temporary smoke test, run this in a second window:

```powershell
cloudflared tunnel --url http://127.0.0.1:8090
```

Use the temporary address for that test. For production, use a stable HTTPS hostname on a named tunnel or your existing reverse proxy. Keep the renderer running while clients request new views.

## 2. Render (backend)

Add these environment variables to the existing service (Dashboard → Environment):

| Key | Value |
|---|---|
| `DEMAISON_VIEW_RENDERER_URL` | the HTTPS tunnel address, e.g. `https://renderer.yourdomain.com` (no trailing slash) |
| `DEMAISON_VIEW_RENDERER_TOKEN` | exactly the same value as `RENDERER_TOKEN` (mark it as secret) |
| `DEMAISON_VIEW_RENDERER_TIMEOUT` | `200` (optional; seconds per view) |
| `DEMAISON_RENDERER_CUTOUT` | `1` (optional, default; set `0` to keep every cut-out on Render) |

Everything else stays as it is: `MONGODB_URI`, `MONGODB_DB_NAME`, `JWT_SECRET`, `GEMINI_API_KEY`, `FRONTEND_ORIGINS`, cookie settings, `DEMAISON_LOW_MEMORY` / `RENDER`.

There are no new Python dependencies on Render: the backend talks to the renderer with `httpx`, which is already installed. Heavy inference never runs on Render. Render only does:
- the light cut-out (u2netp, low-memory mode);
- straightening, clean-up and the white canvas;
- the call to the renderer.

Redeploy. Then check the logs while making one White image: you should see a line like `[MAISON STUDIO] SKU/white #2: ok=True mode=view-three-quarter`.

**If the renderer is not configured or is offline:**
- Image 1 (and image 2 when a second photo is uploaded) still works: it comes from the real photo.
- Generated angles return one clear client message instead of an image.
- Gemini is never used as a fallback.

## 3. Vercel (frontend)

No new environment variables. `VITE_API_URL` stays the Render URL. Redeploy the frontend from the same commit as the backend, so both run the same revision:
- White requests now wait up to 240 s;
- White failures show the server's one-sentence message.

## 4. Smoke test after deploy

1. One SKU, one clear photo of a lamp or vase → White Background 4:
   - #1 is the real photo on white;
   - #2 is a three-quarter view;
   - #3 is a side view;
   - #4 is either a high-angle view or the sentence asking for a photo taken from above.
2. Check the Render logs: **no** `gemini` / `generate_content` line for White.
3. Check the usage report: White requests are recorded with model `local-…` and no provider calls.
4. Generated Images: the White results appear with their view label and expire after 30 days (unchanged).
5. Close-up on a multi-piece set: Gemini is still used (set analysis, image, quality review), as before.
