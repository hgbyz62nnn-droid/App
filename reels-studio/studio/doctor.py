"""Health check: tools, ffmpeg filters, fonts, music library, and that paid APIs stay switched off."""
from __future__ import annotations

import os
import shutil
import subprocess

from .common import FONTS, MUSIC, read_json

LOCKED_KEYS = ["FAL_KEY", "FAL_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "ELEVENLABS_API_KEY"]


def doctor() -> int:
    bad = 0

    def line(ok, k, v):
        nonlocal bad
        bad += 0 if ok else 1
        print(f"{'OK  ' if ok else 'FAIL'} {k:14} {v}")

    for t in ["ffmpeg", "ffprobe", "node", "git"]:
        line(bool(shutil.which(t)), t, shutil.which(t) or "not in PATH")
    if shutil.which("ffmpeg"):
        f = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        need = ["subtitles", "loudnorm", "zscale", "lut3d", "xfade", "sidechaincompress", "afftdn", "tpad"]
        miss = [n for n in need if f" {n} " not in f]
        line(not miss, "ffmpeg filters", "missing: " + ", ".join(miss) if miss else "all present")
    fonts = sorted(p.name for p in FONTS.glob("*.ttf"))
    line(any("Tajawal-ExtraBold" in n for n in fonts), "fonts", f"{len(fonts)} in assets/fonts")
    lib = read_json(MUSIC / "library.json", [])
    good = [t for t in lib if t.get("license") and (MUSIC / t["file"]).exists()]
    print(f"{'OK  ' if good else 'WARN'} {'music':14} {len(good)} licensed track(s): " + ", ".join(t["file"] for t in good))
    for mod in ["faster_whisper", "librosa", "scenedetect", "cv2", "mediapipe"]:
        try:
            __import__(mod); line(True, mod, "import ok")
        except Exception as exc:
            line(False, mod, str(exc)[:80])
    found = [k for k in LOCKED_KEYS if os.environ.get(k)]
    print(f"{'WARN' if found else 'OK  '} {'paid APIs':14} " +
          (f"keys present in env: {', '.join(found)} - still locked, never used without asking" if found
           else "no paid-API keys set (fal.run / Gemini stay off)"))
    return 1 if bad else 0
