"""Shared helpers: studio paths, ffmpeg/ffprobe wrappers, JSON IO, logging."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUT, OUTPUT, WORK = ROOT / "input", ROOT / "output", ROOT / "work"
ASSETS, STYLES, REFS = ROOT / "assets", ROOT / "styles", ROOT / "references"
FONTS, MUSIC, SFX, LUTS = ASSETS / "fonts", ASSETS / "music", ASSETS / "sfx", ASSETS / "luts"
LESSONS = ROOT / "lessons.md"

W, H, FPS = 1080, 1920, 30
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts"}

log = logging.getLogger("studio")


def setup_logging(project: str | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if project:
        d = work_dir(project)
        handlers.append(logging.FileHandler(d / "studio.log", encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers, force=True)


def work_dir(project: str) -> Path:
    d = WORK / project
    d.mkdir(parents=True, exist_ok=True)
    return d


def out_dir(project: str) -> Path:
    d = OUTPUT / project
    d.mkdir(parents=True, exist_ok=True)
    return d


def project_clips(project: str) -> list[Path]:
    d = INPUT / project
    if not d.is_dir():
        raise SystemExit(f"Put the clips in {d} (one folder per reel).")
    clips = sorted(p for p in d.iterdir() if p.suffix.lower() in VIDEO_EXT)
    if not clips:
        raise SystemExit(f"No video files in {d}")
    return clips


def tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"{name} not found in PATH - run setup/install-windows.ps1")
    return path


def run(cmd: list, cwd: Path | None = None, quiet: bool = True) -> subprocess.CompletedProcess:
    cmd = [str(c) for c in cmd]
    log.info("$ %s", " ".join(cmd if len(cmd) < 40 else cmd[:40] + ["..."]))
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-25:])
        raise RuntimeError(f"command failed ({p.returncode}): {cmd[0]}\n{tail}")
    return p


def ffmpeg(args: list, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return run([tool("ffmpeg"), "-hide_banner", "-y", "-loglevel", "error", *args], cwd=cwd)


def probe(path: Path) -> dict:
    p = run([tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    return json.loads(p.stdout)


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def load_style(name: str) -> dict:
    path = STYLES / f"{name}.json"
    if not path.exists():
        names = ", ".join(sorted(p.stem for p in STYLES.glob("*.json")))
        raise SystemExit(f"Unknown style '{name}'. Available: {names}")
    style = read_json(path)
    base = style.get("base")
    if base:  # learned styles inherit from a built-in one and override only what was measured
        merged = load_style(base)
        deep_update(merged, style)
        return merged
    return style


def deep_update(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_update(dst[k], v)
        else:
            dst[k] = v
    return dst


def relpath(target: Path, start: Path) -> str:
    """Relative path with forward slashes: keeps Windows drive letters out of ffmpeg filter strings."""
    return os.path.relpath(target, start).replace("\\", "/")
