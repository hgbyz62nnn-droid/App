"""Optional Gemini video analysis. Enabled by the user on 2026-11-27 for ANALYSIS ONLY, free tier:

  shots <project>   Gemini watches the project's clips and rates moments + flags content-rule problems
                    -> work/<project>/gemini_shots.json (plan.py uses it when present)
  ref <file|url>    Gemini breaks down a reference reel's editing style -> references/<name>/gemini_ref.json + ref.md

Guards (do not loosen without the user's yes in chat):
- Only Flash / Flash-Lite text-output models. No generation of images, video, speech or music.
- A small proxy (480p, 10 fps, mono 48k) is uploaded, never the original file. The upload is deleted after the answer
  (Google expires it within 48 h anyway).
- A daily call cap (STUDIO_GEMINI_DAILY_CAP, default 40) so a loop can never run up a bill or burn the free quota.
- Standard library only: nothing is pip-installed into the studio venv.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .common import REFS, WORK, ffmpeg, log, probe, project_clips, read_json, work_dir, write_json

API = "https://generativelanguage.googleapis.com"
MODEL = os.environ.get("STUDIO_GEMINI_MODEL") or "gemini-3.6-flash"  # 3.7 answered 503 "high demand" all day on 2026-11-27
ALLOWED = re.compile(r"^gemini-(\d+(\.\d+)?-flash(-lite)?|flash-latest|flash-lite-latest)$")
DAILY_CAP = int(os.environ.get("STUDIO_GEMINI_DAILY_CAP") or 40)
USAGE = WORK / "gemini_usage.json"
MAX_UPLOAD_SECONDS = 15 * 60  # one request per project; more footage than this = pick the clips first

CONTENT_ISSUES = ["revealing_clothing", "alcohol_or_bar", "stranger_face_closeup", "licence_plate",
                  "residence_identifiable", "passport_ticket_or_screen", "rude_gesture_or_word"]
QUALITY_ISSUES = ["shaky", "blurry", "too_dark", "overexposed", "boring"]


class GeminiError(SystemExit):
    pass


# ------------------------------------------------------------------ key, guards, HTTP
def api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key and os.name == "nt":  # set with setx / System settings: new shells see it, old ones don't
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = str(winreg.QueryValueEx(k, "GEMINI_API_KEY")[0]).strip()
        except OSError:
            key = ""
    if not key:
        raise GeminiError("GEMINI_API_KEY is not set. Gemini analysis is optional; the local pipeline works without it.")
    return key


def check_model(model: str) -> str:
    if not ALLOWED.match(model):
        raise GeminiError(f"Model '{model}' is not allowed: the user enabled Gemini for free-tier Flash analysis only.")
    return model


def count_call() -> None:
    usage = read_json(USAGE, {})
    today = date.today().isoformat()
    n = usage.get(today, 0)
    if n >= DAILY_CAP:
        raise GeminiError(f"Daily Gemini cap reached ({DAILY_CAP} calls on {today}). It resets tomorrow; "
                          "raise STUDIO_GEMINI_DAILY_CAP only if the user asks.")
    write_json(USAGE, {today: n + 1})


def _call(method: str, url: str, key: str, data=None, headers=None, timeout: float = 120.0):
    req = Request(url, data=data, method=method, headers={"x-goog-api-key": key, **(headers or {})})
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            msg = body[:300]
        msg = msg.replace(key, "[key]")
        if e.code == 429:
            raise GeminiError(f"Gemini quota/rate limit (429): {msg[:300]}. Free tier: wait a minute, or it resets tomorrow.")
        raise GeminiError(f"Gemini HTTP {e.code}: {msg[:300]}")
    except (URLError, TimeoutError, OSError) as e:
        raise GeminiError(f"Could not reach Gemini: {getattr(e, 'reason', e)}")


# ------------------------------------------------------------------ files
def make_proxy(src: Path, dst: Path) -> Path:
    """Small upload copy: short side 480 px, 10 fps, SDR 8-bit, mono audio. The original is only read."""
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    has_audio = any(s.get("codec_type") == "audio" for s in probe(src).get("streams", []))
    args = ["-i", src, "-vf", "scale='if(gt(iw,ih),-2,480)':'if(gt(iw,ih),480,-2)',fps=10,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-map_metadata", "-1"]
    args += ["-c:a", "aac", "-ac", "1", "-b:a", "48k"] if has_audio else ["-an"]
    ffmpeg(args + [dst])
    return dst


def upload(path: Path, key: str) -> dict:
    size = path.stat().st_size
    _, h, _ = _call("POST", f"{API}/upload/v1beta/files", key,
                    data=json.dumps({"file": {"display_name": "studio-proxy"}}).encode(),
                    headers={"X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                             "X-Goog-Upload-Header-Content-Length": str(size),
                             "X-Goog-Upload-Header-Content-Type": "video/mp4", "Content-Type": "application/json"})
    session = h.get("x-goog-upload-url")
    if not session:
        raise GeminiError("Files API gave no upload URL")
    with path.open("rb") as f:
        _, _, body = _call("POST", session, key, data=f, timeout=1800,
                           headers={"Content-Length": str(size), "X-Goog-Upload-Offset": "0",
                                    "X-Goog-Upload-Command": "upload, finalize"})
    info = json.loads(body)["file"]
    waited = 0
    while info.get("state") == "PROCESSING":
        if waited > 600:
            delete(info["name"], key)
            raise GeminiError("Gemini is still processing the upload after 10 min")
        time.sleep(3); waited += 3
        info = json.loads(_call("GET", f"{API}/v1beta/{info['name']}", key)[2])
    if info.get("state") != "ACTIVE":
        delete(info["name"], key)
        raise GeminiError(f"Upload state {info.get('state')}")
    return {"name": info["name"], "uri": info["uri"]}


def delete(name: str, key: str) -> None:
    try:
        _call("DELETE", f"{API}/v1beta/{name}", key)
    except SystemExit as e:
        log.warning("could not delete %s from Google (%s); it expires within 48 h", name, e)


FALLBACKS = ["gemini-3.7-flash", "gemini-2.5-flash"]  # used only when the chosen model is overloaded (5xx)


def generate(parts: list, schema: dict, key: str, model: str) -> tuple[dict, int, str]:
    payload = {"contents": [{"role": "user", "parts": parts}],
               "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema,
                                    "temperature": 0.2}}
    body, last = None, None
    for m in [model] + [f for f in FALLBACKS if f != model]:
        for attempt in range(2):
            count_call()
            try:
                _, _, body = _call("POST", f"{API}/v1beta/models/{check_model(m)}:generateContent", key,
                                   data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"},
                                   timeout=900)
                model = m
                break
            except GeminiError as e:
                if "HTTP 5" not in str(e):
                    raise
                last = e
                log.warning("Gemini %s busy (%s); retrying", m, str(e)[:60])
                time.sleep(8 * (attempt + 1))
        if body is not None:
            break
    if body is None:
        raise last
    data = json.loads(body)
    try:
        text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        return json.loads(text), int(data.get("usageMetadata", {}).get("totalTokenCount", 0)), model
    except (KeyError, IndexError, ValueError) as e:
        raise GeminiError(f"Unreadable Gemini answer ({e}): {str(data)[:300]}")


def _with_uploads(files: list[tuple[str, Path]], build, key: str):
    """Upload each (label, path), call build(parts) and always delete the uploads afterwards."""
    done = []
    try:
        parts = []
        for label, path in files:
            up = upload(path, key); done.append(up["name"])
            parts += [{"text": label}, {"file_data": {"mime_type": "video/mp4", "file_uri": up["uri"]}}]
        return build(parts)
    finally:
        for name in done:
            delete(name, key)


# ------------------------------------------------------------------ shots
S = lambda t, **kw: {"type": t, **kw}  # noqa: E731
SHOTS_SCHEMA = S("OBJECT", properties={"clips": S("ARRAY", items=S("OBJECT", properties={
    "clip": S("STRING"),
    "moments": S("ARRAY", items=S("OBJECT", properties={
        "start": S("NUMBER"), "end": S("NUMBER"), "score": S("INTEGER"),
        "hook": S("BOOLEAN"), "what": S("STRING"),
        "issues": S("ARRAY", items=S("STRING", enum=CONTENT_ISSUES + QUALITY_ISSUES)),
    }, required=["start", "end", "score", "hook", "what", "issues"]))},
    required=["clip", "moments"]))}, required=["clips"])

SHOTS_PROMPT = """You are a short-form video editor picking shots for a 9:16 travel/vlog reel.
For EACH clip above, list its usable moments (1.5 to 6 seconds each, non-overlapping, times in seconds from the
start of THAT clip, within its duration). Include weak moments too, with a low score, so every second is judged.
score 1-10 = how strong the moment is as reel footage (composition, light, motion, emotion, steadiness).
hook = true only for the 1-2 moments in the whole set that would stop a viewer scrolling in the first 1.5 s.
what = a short plain-English description of what is visible (no guessing place names).
issues = every problem visible in the moment, from the allowed list. Be strict on content issues:
- revealing_clothing: swimwear, bare legs/shoulders, anyone (also far in the background)
- alcohol_or_bar: drinks that look alcoholic, bars, beer signs
- stranger_face_closeup: a recognisable face of a stranger, large in frame
- licence_plate: a readable car or scooter plate
- residence_identifiable: a building entrance, gate, street sign, house number or view that could identify where someone stays
- passport_ticket_or_screen: passports, tickets, boarding passes, readable phone/laptop screens
- rude_gesture_or_word
The person who talks to the camera or holds it (selfie shots) is the creator. Do not flag the creator for
stranger_face_closeup, and flag their clothing only if they are shirtless or show bare thighs.
Use [] when there is no issue. Answer with JSON only."""


def shots(project: str, model: str = MODEL, skip: list[str] | None = None) -> Path:
    key = api_key(); check_model(model)
    wd = work_dir(project)
    analysis = read_json(wd / "analysis.json")
    if not analysis:
        raise SystemExit("Run analyze first (clip ids come from analysis.json).")
    skip = set(skip or [])
    clips = [c for c in analysis["clips"] if c["id"] not in skip]
    total = sum(c["duration"] for c in clips)
    if total > MAX_UPLOAD_SECONDS:
        raise SystemExit(f"{total / 60:.0f} min of footage; pick clips first (--skip) to stay under "
                         f"{MAX_UPLOAD_SECONDS // 60} min per request.")
    files = []
    for c in clips:
        proxy = make_proxy(Path(c["path"]), wd / "gemini" / f"{c['id']}.mp4")
        files.append((f"Clip {c['id']} ({c['duration']:.1f} s):", proxy))
    log.info("Gemini %s: rating %d clips (%.0f s of footage)", model, len(files), total)
    answer, tokens, model = _with_uploads(
        files, lambda parts: generate(parts + [{"text": SHOTS_PROMPT}], SHOTS_SCHEMA, key, model), key)
    known = {c["id"]: c["duration"] for c in clips}
    for c in answer.get("clips", []):  # clamp to the real clip length; drop clips Gemini invented
        dur = known.get(c.get("clip"))
        c["moments"] = [] if dur is None else [
            {**m, "start": round(max(0.0, min(m["start"], dur)), 2), "end": round(max(0.0, min(m["end"], dur)), 2),
             "score": max(1, min(10, int(m["score"])))}
            for m in c.get("moments", []) if m["end"] > m["start"]]
    out = {"model": model, "tokens": tokens, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "skipped": sorted(skip), "clips": [c for c in answer.get("clips", []) if c.get("clip") in known]}
    write_json(wd / "gemini_shots.json", out)
    log.info("Gemini shots: %d moments, %d tokens -> %s", sum(len(c["moments"]) for c in out["clips"]), tokens,
             wd / "gemini_shots.json")
    return wd / "gemini_shots.json"


def moments_for(gem: dict | None, clip_id: str, start: float, end: float) -> list[dict]:
    if not gem:
        return []
    for c in gem["clips"]:
        if c["clip"] == clip_id:
            return [m for m in c["moments"] if min(end, m["end"]) - max(start, m["start"]) > 0.3]
    return []


# ------------------------------------------------------------------ reference reels
REF_SCHEMA = S("OBJECT", properties={
    "summary": S("STRING"),
    "hook": S("OBJECT", properties={"seconds": S("NUMBER"), "what": S("STRING"), "technique": S("STRING")}),
    "cut_times": S("ARRAY", items=S("NUMBER")),
    "avg_shot_seconds": S("NUMBER"),
    "structure": S("ARRAY", items=S("OBJECT", properties={"start": S("NUMBER"), "end": S("NUMBER"), "part": S("STRING")})),
    "captions": S("OBJECT", properties={"position": S("STRING"), "size": S("STRING"), "look": S("STRING"),
                                        "words_per_line": S("INTEGER"), "animation": S("STRING"),
                                        "highlight": S("STRING")}),
    "transitions": S("ARRAY", items=S("STRING")),
    "camera_moves": S("ARRAY", items=S("STRING")),
    "color_grade": S("STRING"),
    "audio": S("OBJECT", properties={"music_mood": S("STRING"), "voice": S("STRING"), "sfx": S("ARRAY", items=S("STRING")),
                                     "cuts_on_beat": S("BOOLEAN")}),
    "ending": S("STRING"),
    "takeaways": S("ARRAY", items=S("STRING")),
}, required=["summary", "hook", "cut_times", "avg_shot_seconds", "captions", "transitions", "color_grade", "audio",
             "ending", "takeaways"])

REF_PROMPT = """Break down the EDITING STYLE of this short-form reel so another editor can copy the style
(not the content) with their own footage. Times in seconds from the start.
cut_times = every hard cut or transition, in order. structure = hook / build / payoff / ending parts.
captions = where on screen, size, font look, box/outline, words per line, how they animate, how keywords are highlighted.
takeaways = 5-8 concrete, copyable rules (e.g. "cut every 0.8 s on the beat", "zoom punch-in on every keyword").
Describe the music only by mood/tempo; do not name or transcribe songs. Answer with JSON only."""


def _download(url: str, folder: Path) -> Path:
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        raise SystemExit("yt-dlp not found; download the reel yourself and pass the file path.")
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run([ytdlp, "-q", "--no-playlist", "-f", "mp4/best", "-o", str(folder / "source.%(ext)s"), url],
                   check=True)
    got = sorted(folder.glob("source.*"))
    if not got:
        raise SystemExit("yt-dlp downloaded nothing (private post or login needed?)")
    return got[0]


def ref(source: str, name: str | None = None, model: str = MODEL) -> Path:
    key = api_key(); check_model(model)
    is_url = source.startswith(("http://", "https://"))
    name = name or (re.sub(r"[^a-z0-9]+", "-", source.lower().rstrip("/").split("/")[-1])[:40].strip("-")
                    if is_url else Path(source).stem)
    folder = REFS / name
    src = _download(source, folder) if is_url else Path(source)
    if not src.exists():
        raise SystemExit(f"{src} not found")
    proxy = make_proxy(src, folder / "gemini_proxy.mp4")
    log.info("Gemini %s: breaking down reference %s", model, src.name)
    answer, tokens, model = _with_uploads([("Reference reel:", proxy)],
                                   lambda parts: generate(parts + [{"text": REF_PROMPT}], REF_SCHEMA, key, model), key)
    answer.update({"source": source, "model": model, "tokens": tokens})
    write_json(folder / "gemini_ref.json", answer)
    (folder / "ref.md").write_text(ref_markdown(name, answer), encoding="utf-8")
    log.info("Reference breakdown (%d tokens) -> %s", tokens, folder / "ref.md")
    return folder / "ref.md"


def ref_markdown(name: str, r: dict) -> str:
    c, a, h = r.get("captions", {}), r.get("audio", {}), r.get("hook", {})
    L = [f"# Reference: {name}", "", r.get("summary", ""), "",
         f"- **Hook ({h.get('seconds', '?')} s):** {h.get('what', '')}; {h.get('technique', '')}",
         f"- **Cuts:** {len(r.get('cut_times', []))} · avg shot {r.get('avg_shot_seconds', 0):.2f} s"
         f" · on beat: {a.get('cuts_on_beat')}",
         f"- **Transitions:** {', '.join(r.get('transitions', []))}",
         f"- **Camera:** {', '.join(r.get('camera_moves', []))}",
         f"- **Grade:** {r.get('color_grade', '')}",
         f"- **Captions:** {c.get('position', '')}, {c.get('size', '')}, {c.get('look', '')}, "
         f"{c.get('words_per_line', '?')} words/line, {c.get('animation', '')}; highlight: {c.get('highlight', '')}",
         f"- **Audio:** music {a.get('music_mood', '')}; voice {a.get('voice', '')}; sfx {', '.join(a.get('sfx', []))}",
         f"- **Ending:** {r.get('ending', '')}", "", "## Takeaways", ""]
    L += [f"- {t}" for t in r.get("takeaways", [])]
    L += ["", f"_Gemini {r.get('model')} · {r.get('tokens')} tokens. Music in the reference is never copied: "
              "our reels use only the approved library._"]
    return "\n".join(L) + "\n"
