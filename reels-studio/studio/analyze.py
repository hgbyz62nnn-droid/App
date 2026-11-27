"""Step: watch every clip. Probe metadata, split into shots, score each shot, find faces/subjects.

Output: work/<project>/analysis.json and contact_sheet.jpg (Claude looks at it before planning).
"""
from __future__ import annotations

import math
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from .common import ASSETS, log, probe, project_clips, work_dir, write_json

MODELS = ASSETS / "models"
FACE_MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/"
                  "blaze_face_short_range/float16/latest/blaze_face_short_range.tflite")
SAMPLE_FPS = 4
SHOT_WINDOW = 3.0  # long takes without scene changes are scored in windows of this length


def model_path(name: str, url: str) -> Path:
    MODELS.mkdir(parents=True, exist_ok=True)
    p = MODELS / name
    if not p.exists():
        log.info("Downloading %s", name)
        urllib.request.urlretrieve(url, p)
    return p


class FaceFinder:
    def __init__(self):
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
            opts = vision.FaceDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(model_path("face_short.tflite", FACE_MODEL_URL))),
                min_detection_confidence=0.5)
            self._det = vision.FaceDetector.create_from_options(opts)
            self._mp = mp
        except Exception as exc:  # keep working without faces (saliency fallback)
            log.warning("Face detection unavailable (%s); using saliency only", exc)
            self._det = None
        self._sal = cv2.saliency.StaticSaliencyFineGrained_create() if hasattr(cv2, "saliency") else None

    def find(self, bgr: np.ndarray) -> dict | None:
        h, w = bgr.shape[:2]
        if self._det is not None:
            img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            faces = self._det.detect(img).detections
            if faces:
                b = max(faces, key=lambda d: d.bounding_box.width * d.bounding_box.height).bounding_box
                return {"kind": "face", "x": (b.origin_x + b.width / 2) / w, "y": (b.origin_y + b.height / 2) / h,
                        "size": b.height / h}
        if self._sal is not None:
            ok, sal = self._sal.computeSaliency(bgr)
            if ok:
                m = cv2.moments((sal * 255).astype(np.uint8))
                if m["m00"] > 0:
                    return {"kind": "saliency", "x": m["m10"] / m["m00"] / w, "y": m["m01"] / m["m00"] / h, "size": 0}
        return None


def clip_info(path: Path) -> dict:
    meta = probe(path)
    v = next(s for s in meta["streams"] if s["codec_type"] == "video")
    a = next((s for s in meta["streams"] if s["codec_type"] == "audio"), None)
    w, h = int(v["width"]), int(v["height"])
    rot = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            rot = int(sd["rotation"])
    rot = int(v.get("tags", {}).get("rotate", rot))
    if abs(rot) % 180 == 90:
        w, h = h, w
    num, den = (int(x) for x in v.get("avg_frame_rate", "30/1").split("/"))
    tags = {k.lower(): str(val) for k, val in {**meta["format"].get("tags", {}), **v.get("tags", {})}.items()}
    blob = " ".join([path.name.lower(), *tags.values()]).lower()
    transfer = v.get("color_transfer", "")
    camera = "iphone" if "apple" in blob or "iphone" in blob else "dji" if "dji" in blob else "unknown"
    return {
        "file": path.name, "path": str(path), "duration": float(meta["format"]["duration"]),
        "width": w, "height": h, "fps": round(num / den, 3) if den else 30.0, "codec": v.get("codec_name"),
        "pix_fmt": v.get("pix_fmt"), "bit10": "10" in (v.get("pix_fmt") or ""), "color_transfer": transfer,
        "color_primaries": v.get("color_primaries", ""), "camera": camera, "has_audio": a is not None,
        "hdr": transfer in ("arib-std-b67", "smpte2084"),
    }


def shake_and_motion(prev: np.ndarray, cur: np.ndarray) -> tuple[float, float, float]:
    a, b = np.float32(prev), np.float32(cur)
    (dx, dy), _ = cv2.phaseCorrelate(a, b)
    diff = float(np.mean(cv2.absdiff(prev, cur))) / 255.0
    return dx, dy, diff


def sample_clip(info: dict, faces: FaceFinder) -> list[dict]:
    cap = cv2.VideoCapture(info["path"])
    step = max(1, round(info["fps"] / SAMPLE_FPS))
    samples, prev, idx = [], None, 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            t = idx / info["fps"]
            small = cv2.resize(frame, (320, int(320 * frame.shape[0] / frame.shape[1])), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
            s = {"t": round(t, 3),
                 "sharp": float(cv2.Laplacian(gray, cv2.CV_64F).var()),
                 "luma": float(gray.mean()) / 255.0,
                 "clip_hi": float((gray > 250).mean()), "clip_lo": float((gray < 5).mean()),
                 "p01": float(np.percentile(gray, 1)) / 255.0, "p99": float(np.percentile(gray, 99)) / 255.0,
                 "sat": float(hsv[..., 1].mean()) / 255.0}
            if prev is not None:
                s["dx"], s["dy"], s["motion"] = shake_and_motion(prev, gray)
            if len(samples) % 2 == 0:  # faces at 2 fps is plenty for tracking
                f = faces.find(small)
                if f:
                    s["subject"] = f
            samples.append(s)
            prev = gray
        idx += 1
    cap.release()
    return samples


def detect_shots(info: dict) -> list[tuple[float, float]]:
    try:
        from scenedetect import ContentDetector, detect
        scenes = [(a.get_seconds(), b.get_seconds()) for a, b in detect(info["path"], ContentDetector(threshold=27))]
    except Exception as exc:
        log.warning("Scene detection failed on %s (%s); using fixed windows", info["file"], exc)
        scenes = []
    if not scenes:
        scenes = [(0.0, info["duration"])]
    shots = []
    for a, b in scenes:  # split long takes so we can pick the best part of them
        n = max(1, math.floor((b - a) / SHOT_WINDOW))
        for i in range(n):
            s, e = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
            shots.append((round(s, 3), round(e, 3)))
    return shots


def score_shot(samples: list[dict]) -> dict:
    if not samples:
        return {"score": 0, "flags": ["empty"]}
    sharp = float(np.median([s["sharp"] for s in samples]))
    luma = float(np.mean([s["luma"] for s in samples]))
    clip_hi = float(np.mean([s["clip_hi"] for s in samples]))
    clip_lo = float(np.mean([s["clip_lo"] for s in samples]))
    moves = [s for s in samples if "dx" in s]
    jitter = 0.0
    motion = 0.0
    if len(moves) >= 3:
        dx = np.array([s["dx"] for s in moves]); dy = np.array([s["dy"] for s in moves])
        # shake = frame-to-frame change in camera translation (smooth pans have small second differences)
        jitter = float(np.sqrt(np.mean(np.diff(dx) ** 2 + np.diff(dy) ** 2)))
        motion = float(np.mean([s["motion"] for s in moves]))
    face_share = sum(1 for s in samples if s.get("subject", {}).get("kind") == "face") / max(1, len(samples[::2]))
    sharp_n = min(1.0, math.log10(1 + sharp) / 3.0)          # ~1000 Laplacian var -> 1.0
    expo = 1.0 - min(1.0, abs(luma - 0.45) * 1.6) - clip_hi * 2 - clip_lo * 2
    shake_n = min(1.0, jitter / 6.0)
    score = 100 * (0.45 * sharp_n + 0.25 * max(0.0, expo) + 0.2 * (1 - shake_n) + 0.1 * min(1.0, face_share))
    flags = []
    if sharp_n < 0.45: flags.append("blurry")
    if shake_n > 0.6: flags.append("shaky")
    if luma < 0.12: flags.append("too_dark")
    if clip_hi > 0.15: flags.append("blown_out")
    return {"score": round(score, 1), "sharpness": round(sharp_n, 3), "exposure": round(expo, 3),
            "shake": round(shake_n, 3), "motion": round(motion, 4), "face_share": round(face_share, 2),
            "flags": flags, "drop": bool(flags and score < 55)}


def guess_dlog(info: dict, samples: list[dict]) -> bool:
    """D-Log M looks flat: lifted blacks, compressed highlights, low saturation. Only meaningful for DJI 10-bit."""
    if info["camera"] != "dji" or not samples:
        return False
    p01 = np.median([s["p01"] for s in samples]); p99 = np.median([s["p99"] for s in samples])
    sat = np.median([s["sat"] for s in samples])
    return bool(p01 > 0.06 and p99 < 0.92 and sat < 0.28)


def subject_track(samples: list[dict], start: float, end: float) -> list[dict]:
    return [{"t": round(s["t"] - start, 3), "x": round(s["subject"]["x"], 4), "y": round(s["subject"]["y"], 4),
             "kind": s["subject"]["kind"]}
            for s in samples if start <= s["t"] < end and "subject" in s]


def contact_sheet(clips: list[dict], out: Path) -> None:
    tiles = []
    for c in clips:
        cap = cv2.VideoCapture(c["path"])
        for i, sh in enumerate(c["shots"]):
            cap.set(cv2.CAP_PROP_POS_MSEC, (sh["start"] + sh["end"]) / 2 * 1000)
            ok, frame = cap.read()
            if not ok:
                continue
            th = cv2.resize(frame, (240, int(240 * frame.shape[0] / frame.shape[1])))
            th = cv2.copyMakeBorder(th, 0, 46, 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 20))
            color = (60, 60, 230) if sh["drop"] else (90, 220, 90)
            label = f'{c["id"]}.{i} {sh["score"]:.0f}' + (" X" if sh["drop"] else "")
            cv2.putText(th, label, (6, th.shape[0] - 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
            cv2.putText(th, ",".join(sh["flags"])[:28], (6, th.shape[0] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)
            tiles.append(th)
        cap.release()
    if not tiles:
        return
    hmax = max(t.shape[0] for t in tiles)
    tiles = [cv2.copyMakeBorder(t, 0, hmax - t.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(20, 20, 20)) for t in tiles]
    cols = 6
    rows = [np.hstack(tiles[i:i + cols] + [np.zeros_like(tiles[0])] * (cols - len(tiles[i:i + cols])))
            for i in range(0, len(tiles), cols)]
    cv2.imwrite(str(out), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 82])


def analyze(project: str, dlog: str = "auto") -> dict:
    wd = work_dir(project)
    faces = FaceFinder()
    clips = []
    for n, path in enumerate(project_clips(project)):
        info = clip_info(path)
        info["id"] = f"c{n + 1}"
        log.info("Analyzing %s (%.1fs, %dx%d, %s)", path.name, info["duration"], info["width"], info["height"], info["camera"])
        samples = sample_clip(info, faces)
        info["dlog"] = {"auto": guess_dlog(info, samples), "on": True, "off": False}[dlog]
        info["source"] = "dlog" if info["dlog"] else "hdr" if info["hdr"] else "sdr"
        info["shots"] = []
        for s, e in detect_shots(info):
            ss = [x for x in samples if s <= x["t"] < e]
            sh = {"start": s, "end": e, **score_shot(ss), "track": subject_track(samples, s, e)}
            info["shots"].append(sh)
        clips.append(info)
    data = {"project": project, "clips": clips}
    write_json(wd / "analysis.json", data)
    contact_sheet(clips, wd / "contact_sheet.jpg")
    kept = sum(1 for c in clips for s in c["shots"] if not s["drop"])
    total = sum(len(c["shots"]) for c in clips)
    log.info("Analysis done: %d clips, %d/%d shots usable -> %s", len(clips), kept, total, wd / "analysis.json")
    return data
