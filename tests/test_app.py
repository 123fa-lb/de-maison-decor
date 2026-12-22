"""Runs the real app and SDK against a stand-in Gemini server. No key, internet or cost needed.
   .venv\\Scripts\\python tests\\test_app.py"""
import base64
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
seen, batches, mode = [], {}, {"status": 200, "pending": 0}
TOKENS = {"1K": 1120, "2K": 1680, "4K": 3780}


def drawing(side, panels=1, tint=250):
    im = Image.new("RGB", (side, side), (tint,) * 3)
    d, c = ImageDraw.Draw(im), side // panels
    for i in range(panels * panels):
        x, y = i % panels * c, i // panels * c
        d.ellipse((x + c * .3, y + c * .2, x + c * .7, y + c * .8), fill=(150 + i * 15, 90, 40))
    return im


def jpeg(im):
    b = BytesIO()
    im.save(b, "JPEG", quality=95)
    return b.getvalue()


def reply(req):
    """A generateContent reply for one request."""
    size = req["generationConfig"]["imageConfig"]["imageSize"]
    text = req["contents"][0]["parts"][0]["text"]
    grid = "2 x 2" in text
    pic = base64.b64encode(jpeg(drawing(1024, 2 if grid else 1))).decode()
    return {"candidates": [{"content": {"role": "model", "parts": [{"inlineData": {"mimeType": "image/jpeg", "data": pic}}]}}],
            "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": TOKENS[size],
                              "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": TOKENS[size]}]}}


class Fake(BaseHTTPRequestHandler):
    def send(self, out, code=200):
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if mode["status"] != 200:
            seen.append(("fail", body))
            return self.send({"error": {"code": mode["status"], "message": "no", "status": "X"}}, mode["status"])
        if self.path.endswith(":generateContent"):
            seen.append(("instant", body))
            return self.send(reply(body))
        reqs = body["batch"]["inputConfig"]["requests"]["requests"]
        seen.append(("batch", reqs))
        name = f"batches/{len(batches) + 1}"
        out = [{"response": reply(r["request"]), "metadata": r.get("metadata", {})} for r in reqs]
        for o in out[:mode.get("drop", 0)]:  # this many images fail inside the batch
            o.pop("response")
            o["error"] = {"code": 13, "message": "internal"}
        batches[name] = {"polls": 0, "out": out}
        self.send({"name": name, "metadata": {"name": name, "state": "BATCH_STATE_PENDING"}})

    def do_GET(self):
        name = re.search(r"(batches/\d+)", self.path).group(1)
        job = batches[name]
        job["polls"] += 1
        if job["polls"] <= mode["pending"]:
            return self.send({"name": name, "metadata": {"name": name, "state": "BATCH_STATE_RUNNING"}})
        self.send({"name": name, "metadata": {"name": name, "state": "BATCH_STATE_SUCCEEDED",
                                              "output": {"inlinedResponses": {"inlinedResponses": job["out"]}}}})

    def log_message(self, *a):
        pass


server = HTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ.update(GEMINI_API_KEY="test", GOOGLE_GEMINI_BASE_URL=f"http://127.0.0.1:{server.server_port}", DEMO_MODE="0",
                  DATA_DIR=tempfile.mkdtemp(), MONGODB_URI="mongomock://test", JWT_SECRET="x" * 40, RETRY_WAIT="0")
import bcrypt  # noqa: E402
import shutil  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend import main, runs, store  # noqa: E402
from backend.db import database  # noqa: E402

runs.POLL = 0.2
database().users.insert_one({"username": "maison", "active": True, "role": "client",
                             "password_hash": bcrypt.hashpw(b"secret", bcrypt.gensalt(4)).decode()})
c = TestClient(main.app, base_url="http://localhost")
assert c.get("/api/status").status_code == 401, "sign-in needed"
assert c.post("/api/auth/login", json={"username": "maison", "password": "bad"}).status_code == 401
assert c.post("/api/auth/login", json={"username": "maison", "password": "secret"}).status_code == 200
assert c.get("/api/auth/me").json()["username"] == "maison"
assert c.post("/api/runs", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
os.environ.update(LOGIN_USERNAME="owner", LOGIN_PASSWORD="env-pass")  # the earlier studio's single account
other = TestClient(main.app, base_url="http://localhost")
assert other.post("/api/auth/login", json={"username": "owner", "password": "nope"}).status_code == 401
assert other.post("/api/auth/login", json={"username": "owner", "password": "env-pass"}).status_code == 200
assert other.get("/api/status").status_code == 200
pid = c.post("/api/products", data={"sku": "Vase"}, files=[("files", ("a.jpg", jpeg(drawing(900)), "image/jpeg"))]).json()["id"]
OPTION_A = dict(white=4, lifestyle=2, closeup=2, infographics=["callouts"], heading="Brass Vase",
                points=["Solid brass", "Hand engraved", "Gift ready"])


def run(plan, **settings):
    r = c.post("/api/runs", json={"settings": settings, "products": [{"id": pid, "plan": plan}]})
    assert r.status_code == 200, r.text
    for _ in range(300):
        s = c.get(f"/api/runs/{r.json()['id']}").json()
        if s["status"] == "done":
            return s
        time.sleep(.05)
    raise AssertionError("run did not finish")


# Option A: 9 images from 3 requests sent as one half-price batch
mode["pending"] = 2
s = run(OPTION_A)
assert len(s["images"]) == 9 and not s["errors"], s
assert len(seen) == 1 and seen[0][0] == "batch" and len(seen[0][1]) == 3, "three requests in one batch"
sizes = [r["request"]["generationConfig"]["imageConfig"]["imageSize"] for r in seen[0][1]]
assert sizes == ["2K", "2K", "2K"], sizes
cats = sorted(i["category"] for i in s["images"])
assert cats == ["closeup"] * 2 + ["infographic"] + ["lifestyle"] * 2 + ["white"] * 4, cats
expected = (3 * 1680 * 30 + 3 * 1000 * 1.5) / 1e6 * .5
assert abs(s["usd"] - expected) < 1e-9, (s["usd"], expected)
for i in s["images"]:
    im = Image.open(BytesIO(c.get(f"/api/images/{i['id']}").content))
    assert im.size == (2000, 2000), (i, im.size)
sheet = seen[0][1][1]["request"]["contents"][0]["parts"][0]["text"]
assert "IN USE" in sheet and "flowers" in sheet, "lifestyle photos show the product in use"
assert "SETTING: study the photos" in sheet and "KEY HIGHLIGHT" in sheet, "auto setting and highlight come from the photo"
from backend import prompts  # noqa: E402
fixed = prompts.single({"kind": "lifestyle", "number": 1}, "pooja", True, "", "")
assert prompts.SCENES["pooja"] in fixed and "SETTING: study" not in fixed, "a room the seller picks is kept"
assert "IN USE" not in seen[0][1][0]["request"]["contents"][0]["parts"][0]["text"], "white photos stay plain"
text = seen[0][1][2]["request"]["contents"][0]["parts"][0]["text"]
assert '"Brass Vase"' in text and '"Hand engraved"' in text and "Feature callouts" in text

# AI writes the infographic text that is left empty, in the same single request
seen.clear()
s = run(dict(white=0, lifestyle=0, closeup=0, infographics=["callouts"], auto_text=True))
assert len(seen[0][1]) == 1 and len(s["images"]) == 1, s
text = seen[0][1][0]["request"]["contents"][0]["parts"][0]["text"]
assert "write one yourself" in text and "Vase" in text, text
assert c.post("/api/runs", json={"settings": {}, "products": [{"id": pid, "plan": dict(white=0, lifestyle=0, closeup=0,
              infographics=["callouts"])}]}).status_code == 422, "without AI text a heading is needed"

# balanced quality makes the white sheet at 4K; instant mode sends requests one by one
seen.clear()
s = run(dict(OPTION_A, lifestyle=1, closeup=0, infographics=[]), quality="balanced", speed="instant")
assert [k for k, _ in seen] == ["instant", "instant"] and len(s["images"]) == 5
assert seen[0][1]["generationConfig"]["imageConfig"]["imageSize"] == "4K"

# free images never call Gemini
seen.clear()
s = run(dict(white=1, white_mode="free", lifestyle=0, closeup=0, dimension=1, title="Vase",
             items=[{"length": "12", "height": "20"}]))
assert len(s["images"]) == 2 and not seen and s["usd"] == 0, s

# a set lying diagonally: two pieces, lines along each
two = Image.new("RGB", (900, 900), "white")
dr = ImageDraw.Draw(two)
for x in (250, 520):
    dr.line((x, 650, x + 200, 250), fill=(160, 110, 40), width=40)
    dr.ellipse((x - 70, 600, x + 40, 720), fill=(160, 110, 40))
pid2 = c.post("/api/products", data={"sku": "Set"}, files=[("files", ("s.jpg", jpeg(two), "image/jpeg"))]).json()["id"]
r = c.post("/api/runs", json={"settings": {}, "products": [{"id": pid2, "plan": dict(white=0, lifestyle=0, closeup=0, dimension=1,
           items=[{"length": "30", "breadth": "8.5"}, {"length": "27", "breadth": "7.5"}])}]})
for _ in range(400):
    st = c.get(f"/api/runs/{r.json()['id']}").json()
    if st["status"] == "done":
        break
    time.sleep(.05)
assert len(st["images"]) == 1 and not st["errors"], st

# checks before anything is spent
bad = [dict(OPTION_A, points=["one"]), dict(OPTION_A, heading=""), dict(OPTION_A, infographics=["nope"]),
       dict(white=2, white_mode="free", lifestyle=0, closeup=0), dict(white=0, lifestyle=0, closeup=0, dimension=1)]
for plan in bad:
    assert c.post("/api/runs", json={"settings": {}, "products": [{"id": pid, "plan": plan}]}).status_code == 422, plan
assert not seen

# make one image again: one instant request at 2K
white = next(i for i in run(OPTION_A)["images"] if i["category"] == "white" and i["number"] == 3)
seen.clear()
r = c.post(f"/api/images/{white['id']}/redo")
assert r.status_code == 200 and len(seen) == 1 and seen[0][0] == "instant", r.text
assert len(seen[0][1]["contents"][0]["parts"]) == 3, "redo sends the approved front view and the photo"
ids = [i["id"] for i in c.get(f"/api/runs/{white['run']}").json()["images"]]
assert r.json()["image"]["id"] in ids and white["id"] not in ids, "the run shows the new image"

# Option B: 13 images from 6 requests
seen.clear()
s = run(dict(OPTION_A, white=5, lifestyle=4, infographics=["callouts", "benefits"]))
assert len(seen[0][1]) == 6 and len([i for i in s["images"] if "Extra" not in i["label"]]) == 13, s["images"]

# any number of images: 9 white, 9 lifestyle, 11 infographics, 2 dimension images
seen.clear()
size = [dict(length="25.4", height="10", unit="cm")]
s = run(dict(OPTION_A, white=9, lifestyle=9, closeup=0, infographics=(list(main.prompts.TEMPLATES) + ["callouts"]), dimension=2,
             items=size, points=["One", "Two", "Three"]))
asked = [i for i in s["images"] if "Extra" not in i["label"]]
got = {k: sorted(i["number"] for i in asked if i["category"] == k) for k in ("white", "lifestyle", "infographic", "dimension")}
assert got == dict(white=list(range(1, 10)), lifestyle=list(range(1, 10)), infographic=list(range(1, 12)), dimension=[1, 2]), got
assert s["total"] == s["made"] == 31, s["total"]
assert len(seen[0][1]) == 3 + 3 + 11, "9 white = 2 sheets + 1; 9 lifestyle = 2 sheets + 1"
assert len({i["label"] for i in asked if i["category"] == "white"}) == 9, "nine different angles"
assert main.runs._variant(size, "angled", 2)[0][0] == dict(length="10.0", height="3.9", unit="in")
dim = next(i for i in asked if i["category"] == "dimension" and i["number"] == 2)
again = c.post(f"/api/images/{dim['id']}/redo").json()["image"]
listed = {i["id"]: i for i in c.get("/api/images?limit=500").json()}
assert again["number"] == 2 and listed[dim["id"]]["old"] and "old" not in listed[again["id"]], "the old version is kept and marked"

# credit: typed in by hand, then every image takes its own cost off
assert c.get("/api/usage").json()["credits"] is None
assert c.post("/api/credits", json={"amount": 500, "how": "add"}).json() == {"left": 500, "added": 500, "used": 0}
old = c.get("/api/usage").json()["total"]["usd"]
run(OPTION_A)
c.post(f"/api/images/{white['id']}/redo")
now = c.get("/api/usage").json()
spent = (now["total"]["usd"] - old) * store.USD_INR
assert spent > 0 and abs(now["credits"]["left"] - (500 - spent)) < 0.01 and abs(now["credits"]["used"] - spent) < 0.01, now["credits"]
last, before = now["recent"][0], now["recent"][1]
assert last["batch"] == 0 and before["batch"] == 1 and abs(last["left"] - now["credits"]["left"]) < 0.01
assert abs(before["left"] - last["left"] - last["usd"] * store.USD_INR) < 0.01, "each row shows what was left after it"
assert abs(c.post("/api/credits", json={"amount": 100, "how": "add"}).json()["left"] - (600 - spent)) < 0.01
assert c.post("/api/credits", json={"amount": 34, "how": "set"}).json() == {"left": 34, "added": 34, "used": 0}
assert c.post("/api/credits", json={"amount": -5, "how": "add"}).status_code == 422

# the server's disk is wiped on restart: product photos and images come back from the database
shutil.rmtree(store.DATA / "products")
shutil.rmtree(store.DATA / "cache", ignore_errors=True)
seen.clear()
r = c.post(f"/api/images/{white['id']}/redo")
assert r.status_code == 200 and len(seen[0][1]["contents"][0]["parts"]) == 3, r.text
full, thumb = c.get(f"/api/images/{r.json()['image']['id']}"), c.get(f"/api/images/{r.json()['image']['id']}?thumb=1")
assert Image.open(io.BytesIO(full.content)).size == (2000, 2000) and Image.open(io.BytesIO(thumb.content)).size == (520, 520)
assert "immutable" in full.headers["cache-control"]

# a failed image is made again by itself, at once, and the run ends with all images
mode["drop"], n = 1, len(seen)
s = run(OPTION_A)
assert len(s["images"]) == 9 and not s["errors"], s
assert [k for k, _ in seen[n:]] == ["batch", "instant"], [k for k, _ in seen[n:]]
mode["drop"] = 0

# a photo of a set is recognised on its own (free, no AI request)
two = Image.new("RGB", (900, 600), "white")
ImageDraw.Draw(two).ellipse((80, 150, 380, 450), fill=(40, 40, 40))
ImageDraw.Draw(two).ellipse((520, 150, 820, 450), fill=(150, 90, 40))
n = len(seen)
assert c.post("/api/pieces", files={"file": ("s.jpg", jpeg(two), "image/jpeg")}).json()["pieces"] == 2
assert c.post("/api/pieces", files={"file": ("v.jpg", jpeg(drawing(900)), "image/jpeg")}).json()["pieces"] == 1
assert len(seen) == n, "counting pieces must not call the AI server"
status = c.get("/api/status").text.lower()
assert "gemini" not in status and "google" not in status, status

# errors: quota stops at once; a busy Google is tried once more, never more
for code, stop, tries in ((429, True, 1), (503, False, 2)):
    mode["status"], n = code, len(seen)
    r = c.post(f"/api/images/{white['id']}/redo")
    assert r.status_code == 502 and r.json()["detail"]["stop"] is stop and len(seen) == n + tries, r.text
mode["status"] = 429
s = run(OPTION_A)
assert len(s["errors"]) == 3 and not s["images"] and len(seen) == n + 3, s
mode["status"] = 200

assert c.get("/api/usage").json()["total"]["images"] >= 25
every = c.get("/api/images?limit=500").json()
assert [r["id"] for r in c.get("/api/images?limit=2&skip=1").json()] == [r["id"] for r in every[1:3]], "load more continues the list"
sku = every[0]["sku"]
assert {r["id"] for r in c.get("/api/images", params={"q": sku.lower(), "limit": 500}).json()} == {r["id"] for r in every if sku.lower() in r["sku"].lower()}
assert c.get("/api/images", params={"q": ".*"}).json() == [], "a search is plain text, not a pattern"
assert c.get("/api/images/..%2F..%2Fstudio").status_code == 404
assert TestClient(main.app, base_url="http://localhost").get("/api/images").status_code == 401, "no cookie, no images"
c.post("/api/auth/logout")
assert c.get("/api/images").status_code == 401
print("ALL PASSED")
