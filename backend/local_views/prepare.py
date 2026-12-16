"""Prepare a pinned, offline TripoSR installation for the local White worker."""
import hashlib
import os
import subprocess
from pathlib import Path

import httpx

ASSETS = Path(os.getenv("DEMAISON_LOCAL_WHITE_ASSETS", ".maison-models/triposr")).resolve()
REPO = "https://github.com/VAST-AI-Research/TripoSR.git"
SOURCE_REVISION = "107cefdc244c39106fa830359024f6a2f1c78871"
MODEL = "https://huggingface.co/stabilityai/TripoSR/resolve/5b521936b01fbe1890f6f9baed0254ab6351c04a"
DINO = "https://huggingface.co/facebook/dino-vitb16/resolve/f205d5d8e640a89a2b8ef0369670dfc37cc07fc2/config.json"
WEIGHTS_SHA256 = "429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee"


def patch(path, before, after):
    text = path.read_text(encoding="utf-8")
    if after in text:
        return
    if text.count(before) != 1:
        raise RuntimeError(f"Unexpected TripoSR source at {path}")
    path.write_text(text.replace(before, after, 1), encoding="utf-8")


def setup_source():
    source = ASSETS / "source"
    if not (source / ".git").exists():
        subprocess.run(["git", "init", str(source)], check=True)
    head = subprocess.run(
        ["git", "-C", str(source), "rev-parse", "--verify", "HEAD"], capture_output=True, text=True,
    ).stdout.strip()
    if not head:
        subprocess.run(["git", "-C", str(source), "fetch", "--depth", "1", REPO, SOURCE_REVISION], check=True)
        subprocess.run(["git", "-C", str(source), "checkout", "--detach", "FETCH_HEAD"], check=True)
        head = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if head != SOURCE_REVISION:
        raise RuntimeError("The model source directory contains an unexpected revision.")

    # The White worker renders the radiance field directly. Its startup does not need the mesh exporter.
    system = source / "tsr" / "system.py"
    patch(system, "from .models.isosurface import MarchingCubeHelper\n", "# Load the mesh extractor only when requested.\n")
    patch(system, "    def set_marching_cubes_resolution(self, resolution: int):\n",
          "    def set_marching_cubes_resolution(self, resolution: int):\n"
          "        from .models.isosurface import MarchingCubeHelper\n")
    patch(source / "tsr" / "models" / "tokenizers" / "image.py",
          '''                hf_hub_download(
                    repo_id=self.cfg.pretrained_model_name_or_path,
                    filename="config.json",
                )''', "                self.cfg.pretrained_model_name_or_path")


def download(client, url, path, expected_hash=None):
    if path.is_file() and expected_hash is None:
        return
    if path.is_file():
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() == expected_hash:
                return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    print(f"Downloading {path.name}...", flush=True)
    digest = hashlib.sha256()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        with temporary.open("wb") as output:
            for chunk in response.iter_bytes(1024 * 1024):
                digest.update(chunk)
                output.write(chunk)
    if expected_hash and digest.hexdigest() != expected_hash:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("TripoSR checkpoint checksum mismatch.")
    temporary.replace(path)


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    setup_source()
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        download(client, MODEL + "/config.yaml", ASSETS / "config.yaml")
        download(client, DINO, ASSETS / "dino" / "config.json")
        download(client, MODEL + "/model.ckpt", ASSETS / "model.ckpt", WEIGHTS_SHA256)
    print(f"Local White rendering assets ready at {ASSETS}.")


if __name__ == "__main__":
    main()
