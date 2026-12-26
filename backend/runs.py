"""A run = all images for a set of products. AI requests go to Google as one batch (half price) or one by one.

Requests per product with the default plan (2 white, 2 lifestyle, 2 close-up, 2 infographics = 8 images):
  1. one 2 x 2 sheet with the white-background angles (up to four)
  2. one 2 x 2 sheet with two lifestyle and two close-up photos
  3. two infographics, one request each
The run is saved to disk after every step, so a paid batch is never lost when the app is closed."""
import json
import os
import threading
import time
import uuid
from io import BytesIO
from itertools import islice

from PIL import Image

from . import gemini, layouts, local_tools as local, prompts, store

QUALITY = {  # image size Google makes for each request type
    "economy": {"white": "2K", "scenes": "2K", "single": "2K", "infographic": "2K"},
    "balanced": {"white": "4K", "scenes": "2K", "single": "2K", "infographic": "2K"},
    "best": {"white": "4K", "scenes": "4K", "single": "2K", "infographic": "2K"},
}
REDO_SIZE = "2K"
NAMES = {"lifestyle": "Lifestyle", "closeup": "Close-up"}
MAX_REFS, BATCH_BYTES, POLL = 4, 14_000_000, 20
# One batch comes back in one piece, so it is kept small: about 3 products. The price per image is the same.
WEIGHT, BATCH_WEIGHT = {"1K": 1, "2K": 1, "4K": 4}, 21
_collecting = threading.Lock()  # one finished batch in memory at a time
_lock, _runs = threading.Lock(), {}


def _save(run):
    store.save_run(run)


def get(rid):
    rid = store.uid(rid)
    with _lock:
        if rid in _runs:
            return _runs[rid]
    return store.load_run(rid) if rid else None


def _open(path):
    with Image.open(path) as im:
        return im.convert("RGB")


# ---------------------------------------------------------------- planning

def size_text(items):
    if len(items) > 1:
        return "; ".join(f"{i.get('name') or 'piece'}: {size_text([i])}" for i in items if size_text([i]))
    it = items[0] if items else {}
    return ", ".join(f"{k} {it[k]} {it.get('unit', 'cm')}" for k in ("length", "breadth", "height", "diameter")
                     if layouts.number(it.get(k)))


def tasks_for(pid, sku, plan, settings):
    """The work for one product. Every task becomes one AI request, except the free local ones."""
    q = QUALITY[settings["quality"]]
    common = dict(product=pid, sku=sku, status="pending", error="", images=[], usd=0.0, job="")
    shared = {k: plan[k] for k in ("scene", "note", "heading", "points", "items", "title", "dim_style", "auto_text")}
    shared["retouch"] = settings["retouch"]
    out = []

    def add(kind, category, **extra):
        out.append(dict(common, key=str(uuid.uuid4()), kind=kind, category=category, plan=shared, **extra))

    if plan["white"]:
        if plan["white_mode"] == "free":
            for n in range(1, plan["white"] + 1):
                add("free_white", "white", number=n, size="")
        else:
            for start in range(0, plan["white"], 4):
                left = plan["white"] - start
                if start and left == 1:  # one view over: its own request
                    add("white_single", "white", number=start + 1, size=q["single"])
                else:
                    add("white_sheet", "white", start=start, count=min(4, left), size=q["white"])
    panels = ([{"kind": "lifestyle", "number": n} for n in range(1, plan["lifestyle"] + 1)] +
              [{"kind": "closeup", "number": n} for n in range(1, plan["closeup"] + 1)])
    extra_life = plan["lifestyle"]
    for i in range(0, len(panels), 4):
        group = panels[i:i + 4]
        if len(group) == 1:
            add("single", group[0]["kind"], panel=group[0], size=q["single"])
            continue
        while len(group) < 4:  # a sheet always has four photos; the spare ones come as free extras
            extra_life += 1
            group.append({"kind": "lifestyle", "number": extra_life, "extra": True})
        add("scene_sheet", "scenes", panels=group, size=q["scenes"])
    for n, template in enumerate(plan["infographics"], 1):
        add("infographic", "infographic", number=n, template=template, size=q["infographic"])
    for n in range(1, plan["dimension"] + 1):
        add("dimension", "dimension", number=n, size="")
    return out


def is_ai(task):
    return task["kind"] in ("white_sheet", "scene_sheet", "single", "infographic", "white_single")


def refs(pid, with_master=False):
    path = store.product_dir(pid)
    if not path:
        raise local.LocalError("This product is no longer on the server. Upload it again.")
    photos = [_open(p) for p in sorted(path.glob("ref*.jpg"))][:MAX_REFS]
    master = path / "master.jpg"
    return ([_open(master)] if with_master and master.exists() else []) + photos


def prompt(task):
    p = task["plan"]
    dims = size_text(p["items"])
    if task["kind"] == "white_sheet":
        return prompts.white_sheet(p["retouch"], p["note"], task.get("start", 0))
    if task["kind"] == "white_single":
        return prompts.white_single(task["number"] - 1, p["retouch"], p["note"], task.get("master", False))
    if task["kind"] == "scene_sheet":
        return prompts.scene_sheet(task["panels"], p["scene"], p["retouch"], p["note"], dims)
    if task["kind"] == "single":
        return prompts.single(task["panel"], p["scene"], p["retouch"], p["note"], dims)
    return prompts.infographic(task["template"], p["heading"], p["points"], p["retouch"], p["note"], dims,
                               task["sku"], p.get("auto_text", False))


def request(task):
    images = refs(task["product"], task.get("master", False))
    return dict(key=task["key"], prompt=prompt(task), images=images, size=task["size"],
                grid=task["kind"] in ("white_sheet", "scene_sheet"))


# ---------------------------------------------------------------- turning replies into images

def _spec(task, **extra):
    """What is needed to make this one image again."""
    keep = {k: task[k] for k in ("product", "plan", "template") if k in task}
    return dict(keep, **extra)


@local.one_at_a_time
def finish(task, picture, rid):
    """Save the images inside one reply, each as soon as it is ready. Returns the saved rows."""
    path, rows, kind = store.product_dir(task["product"]), [], task["kind"]
    for img, cat, n, label, warn, spec in _pieces(task, picture):
        if not rows and ((kind == "white_sheet" and not task.get("start")) or (kind == "white_single" and task["number"] == 1)):
            img.save(path / "master.jpg", "JPEG", quality=95, subsampling=0)
            store.keep(task["product"], "master.jpg")
        rows.append(store.save_image(img, rid, task["product"], task["sku"], cat, n, label, warn, spec))
        img = None
    return rows


def _pieces(task, picture):
    """(image, category, number, label, warning, spec) for each image in a reply, one at a time."""
    kind = task["kind"]
    if kind == "white_sheet":
        for i, (panel, touching) in enumerate(islice(local.split_sheet(picture), task["count"]), task.get("start", 0)):
            try:
                img = local.finish_white(panel)
            except local.LocalError:
                continue
            yield (img, "white", i + 1, prompts.ANGLES[i % len(prompts.ANGLES)][0],
                   "Product may be cut at the edge. Check before approving." if touching else "",
                   _spec(task, kind="white_single", number=i + 1))
    elif kind == "white_single":
        yield (local.finish_white(picture), "white", task["number"], prompts.ANGLES[(task["number"] - 1) % len(prompts.ANGLES)][0],
               "", _spec(task, kind="white_single", number=task["number"]))
    elif kind == "scene_sheet":
        for panel, img in zip(task["panels"], local.split_grid(picture)):
            label = "Extra lifestyle" if panel.get("extra") else f"{NAMES[panel['kind']]} {panel['number']}"
            yield img, panel["kind"], panel["number"], label, "", _spec(task, kind="single", panel={**panel, "extra": False})
    elif kind == "single":
        pn = task["panel"]
        yield (local.to_square(picture), pn["kind"], pn["number"], f"{NAMES[pn['kind']]} {pn['number']}", "",
               _spec(task, kind="single", panel=pn))
    elif kind == "infographic":
        name = prompts.TEMPLATES[task["template"]]["name"]
        yield (local.to_square(picture), "infographic", task.get("number", 1), name, "Check the spelling before approving.",
               _spec(task, kind="infographic", number=task.get("number", 1)))


def _angled(pid, items):
    """Set lying as in the photo. The cleaned AI front view is used when it shows every piece apart, else the photo."""
    path = store.product_dir(pid)
    if (path / "master.jpg").exists():
        try:
            return layouts.angled(_cutout(pid, "master.jpg"), items)
        except local.LocalError:
            pass
    return layouts.angled(_cutout(pid, "ref0.jpg"), items)


def _variant(items, style, n):
    """A second dimension image is not a copy: it shows the other unit (cm / inch), and for a set the other style too."""
    if n % 2 == 0:
        def other(i):
            to, by = ("cm", 2.54) if i.get("unit") == "in" else ("in", 1 / 25.4 if i.get("unit") == "mm" else 1 / 2.54)
            sizes = {k: str(round(layouts.number(i.get(k)) * by, 1) or 0.1) for k in ("length", "breadth", "height", "diameter")
                     if layouts.number(i.get(k))}
            return dict(i, unit=to, **sizes)
        items = [other(i) for i in items]
    if (n - 1) // 2 % 2:
        style = "upright" if style == "angled" else "angled"
    return items, style


def _cutout(pid, name=None):
    path = store.product_dir(pid)
    name = name or ("master.jpg" if (path / "master.jpg").exists() else "ref0.jpg")
    source = path / name
    cached = path / f"cutout-{name}.png"
    if cached.exists() and cached.stat().st_mtime >= source.stat().st_mtime:
        with Image.open(cached) as im:
            return im.convert("RGBA")
    cut = local.cutout(_open(source))
    cut.save(cached, compress_level=1)
    return cut


@local.one_at_a_time
def local_task(task, rid):
    """Free images made on this computer."""
    path = store.product_dir(task["product"])
    if not path:
        raise local.LocalError("This product is no longer on the server. Upload it again.")
    p = task["plan"]
    if task["kind"] == "free_white":
        photos = sorted(path.glob("ref*.jpg"))
        if task["number"] > len(photos):
            raise local.LocalError("Free white background needs one uploaded photo per image.")
        img = local.free_white(_open(photos[task["number"] - 1]))
        if task["number"] == 1:
            img.save(path / "master.jpg", "JPEG", quality=95, subsampling=0)
            store.keep(task["product"], "master.jpg")
        return [store.save_image(img, rid, task["product"], task["sku"], "white", task["number"], f"Photo {task['number']}",
                                 "", _spec(task, kind="free_white", number=task["number"]))]
    items = [i for i in p["items"] if any(layouts.number(i.get(k)) for k in ("length", "breadth", "height", "diameter"))]
    if not items:
        raise local.LocalError("Enter the product measurements first.")
    n = task.get("number", 1)
    items, style = _variant(items, p.get("dim_style", "angled"), n)
    if len(items) > 1 and style == "angled":
        img = _angled(task["product"], items)
    else:
        img = layouts.dimension(_cutout(task["product"]), items, p["title"])
    return [store.save_image(img, rid, task["product"], task["sku"], "dimension", n, "", "", _spec(task, kind="dimension", number=n))]


# ---------------------------------------------------------------- running

def _done(task, rows, usd, error=""):
    task.update(status="failed" if error else "done", error=error, images=[r["id"] for r in rows], usd=usd)
    paid = int(is_ai(task) and (usd > 0 or not error))
    store.record(task["sku"], task["category"], len(rows), not error, paid, usd, is_ai(task) and task["job"] != "instant")


RETRIES = int(os.getenv("AUTO_RETRIES", "2"))  # extra tries for an AI image that failed, made at once


def _retry(run):
    """A failed AI image is made again by itself (instantly), so the seller rarely has to press Make again.
    Not retried: a stopped run (key, credit or quota) or a request that could not be built."""
    for _ in range(RETRIES):
        again = [t for t in run["tasks"] if t["status"] == "failed" and is_ai(t) and not t.get("final")]
        if not again or run.get("stopped"):
            return
        for t in again:
            t.update(spent=t.get("spent", 0.0) + t["usd"], usd=0.0, status="pending", error="",
                     tries=t.get("tries", 0) + 1)
        _save(run)
        print(f"[run] {run['id']} retrying {len(again)} failed image(s)", flush=True)
        _instant(run)


def _fail_rest(run, message):
    for t in run["tasks"]:
        if t["status"] in ("pending", "waiting"):
            t.update(status="failed", error=message)


def _apply(run, task, picture, usd, error):
    if picture is None:
        _done(task, [], usd, error or "The AI server returned no image.")
        return
    try:
        _done(task, finish(task, picture, run["id"]), usd)
    except Exception as exc:  # a paid image that could not be cut up: keep it whole so nothing is lost
        print(f"[run] finishing {task['kind']} failed: {exc}", flush=True)
        row = store.save_image(local.to_square(picture), run["id"], task["product"], task["sku"], task["category"], 1,
                               "Uncut sheet", "This image could not be split automatically.", {})
        _done(task, [row], usd)


def _work(rid):
    run = get(rid)
    try:
        for t in run["tasks"]:
            if t["status"] == "pending" and not is_ai(t):
                try:
                    _done(t, local_task(t, rid), 0.0)
                except Exception as exc:
                    _done(t, [], 0.0, str(exc) if isinstance(exc, local.LocalError) else "Could not make this image.")
                _save(run)
        if run["speed"] == "instant":
            _instant(run)
        else:
            _batch(run)
        _retry(run)
    except Exception as exc:  # never leave a run stuck
        print(f"[run] {rid} stopped: {exc}", flush=True)
        _fail_rest(run, "The app hit an error. Use Make again for this image.")
    run["status"] = "done"
    _save(run)
    with _lock:
        _runs.pop(rid, None)


def _instant(run):
    for t in run["tasks"]:
        if t["status"] != "pending" or not is_ai(t):
            continue
        t.update(status="sending", job="instant")
        _save(run)
        try:
            r = request(t)
            picture, usd = gemini.generate(r["prompt"], r["images"], r["size"], r["grid"])
            _apply(run, t, picture, usd, "")
        except gemini.AIError as exc:
            _done(t, [], exc.cost, str(exc))
            if exc.stop:
                t["final"] = run["stopped"] = True
                _fail_rest(run, str(exc))
        except local.LocalError as exc:
            t.update(status="failed", error=str(exc), final=True)
        _save(run)


def _batch(run):
    unsent = [t for t in run["tasks"] if t["status"] == "pending" and is_ai(t)]
    group, size, reply = [], 0, 0
    for i, t in enumerate(unsent):
        try:
            r = request(t)
        except local.LocalError as exc:
            t.update(status="failed", error=str(exc), final=True)
            r = None
        if r:
            weight = len(r["prompt"]) + sum(len(_jpeg(im)) for im in r["images"]) * 4 // 3
            if group and (size + weight > BATCH_BYTES or reply + WEIGHT[t["size"]] > BATCH_WEIGHT):
                _send(run, group)
                group, size, reply = [], 0, 0
            group.append((t, r))
            size += weight
            reply += WEIGHT[t["size"]]
        if i == len(unsent) - 1 and group:
            _send(run, group)
        if run.get("stopped"):
            return
    while True:
        jobs = sorted({t["job"] for t in run["tasks"] if t["status"] == "waiting"})
        if not jobs:
            return
        for job in jobs:
            waiting = {t["key"]: t for t in run["tasks"] if t["status"] == "waiting" and t["job"] == job}
            with _collecting:
                results = gemini.check(job, {k: t["size"] for k, t in waiting.items()})
                if results is None:
                    continue
                for key, picture, usd, error in results:
                    if key in waiting:
                        _apply(run, waiting.pop(key), picture, usd, error)
                        _save(run)  # after a restart only the images still missing are collected
                    picture = None
                    local.free_memory()
                for t in waiting.values():
                    _done(t, [], 0.0, "The AI server sent no reply for this image.")
                _save(run)
        if any(t["status"] == "waiting" for t in run["tasks"]):
            time.sleep(1 if gemini.demo_mode() else POLL)


def _jpeg(im):
    buf = BytesIO()
    im.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def _send(run, group):
    if run.get("stopped"):
        return
    try:
        name = gemini.submit([r for _, r in group])
    except gemini.AIError as exc:
        for t, _ in group:
            t.update(status="failed", error=str(exc))
        if exc.stop:
            _fail_rest(run, str(exc))
            run["stopped"] = True
        _save(run)
        return
    for t, _ in group:
        t.update(status="waiting", job=name)
    _save(run)  # saved at once, so this paid batch is collected even after a restart


def start(tasks, speed):
    run = dict(id=str(uuid.uuid4()), created=time.time(), speed=speed, status="running", tasks=tasks)
    _save(run)
    with _lock:
        _runs[run["id"]] = run
    threading.Thread(target=_work, args=(run["id"],), daemon=True).start()
    return run


def resume():
    """After a restart: collect batches already paid for. Instant requests that were in flight are not resent."""
    for run in store.running_runs():
        for t in run["tasks"]:
            if t["status"] == "sending":  # cut off by a server restart: make it again, but only once, as each try is paid
                t["cut"] = t.get("cut", 0) + 1
                if t["cut"] > 1:
                    t.update(status="failed", final=True, error="The server restarted while making this image. Please use Make again.")
                else:
                    t.update(status="pending")
        _save(run)
        with _lock:
            _runs[run["id"]] = run
        threading.Thread(target=_work, args=(run["id"],), daemon=True).start()


def _asked(task):
    """Images the seller ordered in this request; the spare photos on a sheet are extras."""
    if task["kind"] == "white_sheet":
        return task["count"]
    return sum(not p.get("extra") for p in task["panels"]) if task["kind"] == "scene_sheet" else 1


def summary(run):
    tasks = run["tasks"]

    def count(want):
        return sum(_asked(t) for t in tasks if want(t))

    ids = [i for t in tasks for i in t["images"]]
    rows = {r["id"]: r for r in store.images(ids)} if ids else {}
    return dict(id=run["id"], status=run["status"], speed=run["speed"], created=run["created"],
                total=count(lambda t: True), finished=count(lambda t: t["status"] in ("done", "failed")),
                waiting=count(lambda t: t["status"] == "waiting"), made=count(lambda t: t["status"] == "done"),
                failed=count(lambda t: t["status"] == "failed"),
                retrying=count(lambda t: t["status"] in ("pending", "sending") and t.get("tries", 0) > 0),
                usd=sum(t["usd"] + t.get("spent", 0.0) for t in tasks),
                errors=[f"{t['sku']}, {t['category']}: {t['error']}" for t in tasks if t["error"]],
                images=[rows[i] for i in ids if i in rows])


def redo(row):
    """Make one image again, instantly. Returns the new row."""
    spec = json.loads(row["spec"] or "{}")
    if not spec.get("kind"):
        raise local.LocalError("This image cannot be made again. Create it from the start.")
    task = dict(spec, key=str(uuid.uuid4()), sku=row["sku"], category=row["category"], size=REDO_SIZE, job="instant",
                status="pending", error="", images=[], usd=0.0, count=1)
    if task["kind"] == "white_single":  # angles 2-4 copy the finish of the approved front view
        path = store.product_dir(task["product"])
        task["master"] = bool(path and (path / "master.jpg").exists() and task["number"] != 1)
    if not is_ai(task):
        return local_task(task, row["run"])[0], 0.0
    r = request(task)
    try:
        picture, usd = gemini.generate(r["prompt"], r["images"], r["size"])
    except gemini.AIError as exc:
        store.record(row["sku"], row["category"], 0, False, int(exc.cost > 0), exc.cost)
        raise
    new = finish(task, picture, row["run"])
    store.record(row["sku"], row["category"], len(new), True, 1, usd)
    return new[0], usd


def replace(rid, old, new):
    """Show the new image in the run instead of the one it replaces."""
    run = get(rid)
    if not run:
        return
    with _lock:
        for t in run["tasks"]:
            t["images"] = [new if i == old else i for i in t["images"]]
        _save(run)
