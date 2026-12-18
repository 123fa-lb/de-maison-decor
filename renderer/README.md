# De Maison view renderer (self-hosted)

A small private web service that runs on **your own PC or GPU server** and makes the extra White Background
camera views (three-quarter, side, high angle). The Render backend calls it over HTTPS with a shared token.
It never calls Gemini or any other paid service, keeps no photos on disk, and keeps at most a few recent
models in memory.

```
Browser (Vercel) ──> Render backend ──HTTPS + token──> this renderer (your PC / GPU box)
                    (cut-out, framing,               (new camera views; optional
                     white canvas, history)            high-quality cut-out)
```

## Engines

| Engine | Hardware | What it can do | Licence |
|---|---|---|---|
| `lathe` (default, included) | Any CPU, about 0.5 GB RAM, 20–40 s per view | Rotationally symmetric products: lamps, vases, candle holders, bottles, bowls, jars. It rebuilds the turned shape from the outline and wraps the **real photo texture** around it. Where the photo cannot show a surface, it continues a measured repeating pattern or the plain finish, and declines the view if more than 8% would be guessed. | Our own code (no third-party model) |
| `hunyuan3d` (optional adapter) | NVIDIA GPU, about 10 GB VRAM for shape, 29 GB with texture | Any product shape: image → textured 3D mesh → views. The front is re-projected from the real photo. | Tencent Hunyuan 3D 2.1 Community License. **Not valid in the EU, UK or South Korea.** Above 1M monthly active users, a Tencent licence is needed. |
| `sf3d` (optional adapter) | NVIDIA GPU, about 6 GB VRAM (CPU possible but slow) | Any product shape; faster and lower quality than Hunyuan3D. | Stability AI Community License. Free commercial use **under USD 1M annual revenue**. Requires registration with Stability AI and showing "Powered by Stability AI". |

**Rejected on licence grounds:**
- Zero123++ weights: CC-BY-NC, non-commercial.
- TRELLIS: MIT weights, but it needs the non-commercial `diffoctreerast` and `diff-gaussian-rasterization`.
- Anything that needs NVIDIA `nvdiffrast`: its licence is non-commercial for third parties.

The GPU adapters (`renderer/engines/*.py`) **were not run by the developer**: no GPU was available and the weights are gated. Treat them as a starting point and test them on your GPU before enabling them. Before deploying, check the licence of every dependency inside those repositories yourself.

## Setup on Windows (CPU, lathe engine)

Use Python 3.12 or newer. Run from the project root (the folder that contains `renderer\` and `backend\`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r renderer\requirements.txt
```

Create a long random token. Keep it secret, and do not commit it.

```powershell
$env:RENDERER_TOKEN = python -c "import secrets; print(secrets.token_hex(24))"
$env:RENDERER_TOKEN        # copy this value; Render needs the same value
$env:RENDERER_ENGINES = "lathe"
$env:RENDERER_CUTOUT = "1"   # optional: better cut-outs for cluttered phone photos (downloads ~180 MB once)
uvicorn renderer.server:app --host 127.0.0.1 --port 8090
```

Check it:

```powershell
curl.exe http://127.0.0.1:8090/health
```

You should see `{"ok":true,"engines":["lathe"],...}`.

### Make it reachable from Render (HTTPS)

Render must reach the renderer over the internet. The simplest safe way is a **Cloudflare Tunnel**: no open router ports, HTTPS included.

```powershell
winget install --id Cloudflare.cloudflared
cloudflared tunnel --url http://127.0.0.1:8090
```

It prints a temporary `https://<random>.trycloudflare.com` address for testing from Render.

For a permanent address, create a named tunnel on your own domain (`cloudflared tunnel login`, `cloudflared tunnel create demaison-renderer`, `cloudflared tunnel route dns ...`) and run it as a service.

Every upload requires `Authorization: Bearer <RENDERER_TOKEN>`. The health endpoint is available without a token.

### Keep it running

Run both commands (uvicorn and cloudflared) at log-on with Task Scheduler, or install them as services with NSSM. If the PC is off, White Background still makes the real-photo views. For extra angles, clients see: *"Extra angles are temporarily unavailable. Please try again shortly, or upload a second photo of the product from another side."*

## Optional GPU engines (Linux GPU server recommended)

1. Install the CUDA build of PyTorch that matches your driver, plus `pip install trimesh`.
2. Hunyuan3D-2.1:
   - `git clone https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1`
   - follow its README (custom rasterizer, DifferentiableRenderer);
   - `export HUNYUAN3D_REPO=/path/to/Hunyuan3D-2.1`.
3. SF3D:
   - accept the licence on Hugging Face (`stabilityai/stable-fast-3d`) and `huggingface-cli login`;
   - `git clone https://github.com/Stability-AI/stable-fast-3d`;
   - install it;
   - `export SF3D_REPO=/path/to/stable-fast-3d`.
4. Set the engine order, for example `export RENDERER_ENGINES=lathe,hunyuan3d`. The lathe stays first: it uses real photo texture for symmetric products. The GPU engine handles the rest.

Every mesh view goes through the same checks as the lathe:
- the front re-projection must match the photo;
- the view must not touch the frame;
- the backend refuses views that are the same picture as the photo, mirrored, rotated or zoomed.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `RENDERER_TOKEN` | (required) | Shared secret, 16+ characters. Must equal `DEMAISON_VIEW_RENDERER_TOKEN` on Render. |
| `RENDERER_ENGINES` | `lathe` | Engines to try in order. |
| `RENDERER_CUTOUT` | `1` | `0` disables `POST /v1/cutout` (rembg isnet-general-use) for busy backgrounds. |
| `RENDERER_CACHE` | `6` | Recent models kept in memory (by image hash). |
| `HUNYUAN3D_REPO`, `SF3D_REPO` | – | Paths to the optional engines. |

## API

- `GET /health` returns the engines and views.
- `POST /v1/views`:
  - multipart `image` (PNG with transparency, the cleaned cut-out) and form `views_json` (`["three_quarter","side","high_angle"]`);
  - Bearer token;
  - returns `{views: {name: {png_base64, info}}, declined: {name: reason}, engine, report, seconds}`.
- `POST /v1/cutout`: multipart `image`, Bearer token. Returns a PNG with transparency.

## Tests

```powershell
python -m pytest renderer\tests -q
```
