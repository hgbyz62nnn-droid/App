"""Step: quality control of a rendered reel. Writes work/<p>/qc.json and a review sheet Claude MUST look at.

Automatic: resolution, fps, duration vs edit, loudness (-14 LUFS +-1, true peak <= -1 dBTP), audio present.
Manual (Claude, frame by frame): content rules in SKILL.md (modesty, strangers, privacy, screens, place names).
"""
from __future__ import annotations

import json

import cv2
import numpy as np

from .common import FPS, H, W, log, out_dir, read_json, run, tool, work_dir, write_json


def loudness(path) -> dict:
    r = run([tool("ffmpeg"), "-hide_banner", "-i", path, "-af", "loudnorm=I=-14:TP=-1.5:print_format=json",
             "-f", "null", "-"])
    js = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return {"lufs": float(js["input_i"]), "true_peak": float(js["input_tp"])}


def review_sheet(path, out, every=0.5, cols=8) -> int:
    cap = cv2.VideoCapture(str(path))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); fps = cap.get(cv2.CAP_PROP_FPS) or FPS
    tiles = []
    t = 0.0
    while t * fps < n:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, fr = cap.read()
        if not ok:
            break
        th = cv2.resize(fr, (216, 384), interpolation=cv2.INTER_AREA)
        # safe-zone guides: red lines at top 8%, bottom 22%, right 13%
        cv2.line(th, (0, int(384 * .08)), (216, int(384 * .08)), (0, 0, 255), 1)
        cv2.line(th, (0, int(384 * .78)), (216, int(384 * .78)), (0, 0, 255), 1)
        cv2.line(th, (int(216 * .87), 0), (int(216 * .87), 384), (0, 0, 255), 1)
        cv2.putText(th, f"{t:.1f}s", (5, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)
        tiles.append(th); t += every
    cap.release()
    if not tiles:
        return 0
    rows = [np.hstack(tiles[i:i + cols] + [np.zeros_like(tiles[0])] * (cols - len(tiles[i:i + cols])))
            for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
    return len(tiles)


def qc(project: str) -> int:
    wd = work_dir(project)
    rj = read_json(wd / "render.json")
    if not rj:
        raise SystemExit("Nothing rendered yet.")
    path = rj["output"]
    meta = json.loads(run([tool("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path]).stdout)
    v = next(s for s in meta["streams"] if s["codec_type"] == "video")
    a = next((s for s in meta["streams"] if s["codec_type"] == "audio"), None)
    dur = float(meta["format"]["duration"])
    num, den = (int(x) for x in v["r_frame_rate"].split("/"))
    checks = {
        "size": (int(v["width"]) == W and int(v["height"]) == H, f"{v['width']}x{v['height']}"),
        "fps": (abs(num / den - FPS) < 0.01, f"{num / den:.2f}"),
        "duration": (abs(dur - rj["duration"]) <= 0.1, f"{dur:.2f}s (edit {rj['duration']:.2f}s)"),
        "audio": (a is not None, a["codec_name"] if a else "none"),
        "codec": (v["codec_name"] == "h264" and v.get("pix_fmt") == "yuv420p", f"{v['codec_name']} {v.get('pix_fmt')}"),
    }
    if a is not None:
        L = loudness(path)
        checks["loudness"] = (abs(L["lufs"] + 14) <= 1.0, f"{L['lufs']:.1f} LUFS")
        checks["true_peak"] = (L["true_peak"] <= -1.0, f"{L['true_peak']:.1f} dBTP")
    sheet = wd / "review_sheet.jpg"
    frames = review_sheet(path, sheet)
    ok = all(v[0] for v in checks.values())
    report = {"output": path, "ok": ok, "checks": {k: {"pass": p, "value": val} for k, (p, val) in checks.items()},
              "review_sheet": str(sheet), "frames_on_sheet": frames,
              "manual": "Claude: open review_sheet.jpg (and full-size frames for anything unclear) and check every "
                        "content rule in SKILL.md before delivery."}
    write_json(wd / "qc.json", report)
    for k, (p, val) in checks.items():
        print(f"{'PASS' if p else 'FAIL'}  {k:10} {val}")
    print(f"review sheet: {sheet} ({frames} frames)")
    log.info("QC %s: %s", project, "pass" if ok else "FAIL")
    return 0 if ok else 1
