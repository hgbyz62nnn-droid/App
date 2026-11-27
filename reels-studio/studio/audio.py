"""Music library (royalty-free only), beat detection, and self-generated SFX."""
from __future__ import annotations

import shutil
import wave
from pathlib import Path

import numpy as np

from .common import MUSIC, SFX, log, read_json, write_json

LIBRARY = MUSIC / "library.json"
SR = 48000


# ------------------------------------------------------------------ music library
def add_track(file: Path, license_: str, source: str, moods: list[str], title: str | None = None) -> dict:
    """Register a track. A license and source are mandatory: no unlicensed music in the studio."""
    if not license_.strip() or not source.strip():
        raise SystemExit("Every track needs --license and --source (where it came from).")
    MUSIC.mkdir(parents=True, exist_ok=True)
    dst = MUSIC / file.name
    if file.resolve() != dst.resolve():
        shutil.copy2(file, dst)
    info = beats(dst)
    lib = read_json(LIBRARY, [])
    lib = [t for t in lib if t["file"] != dst.name]
    track = {"file": dst.name, "title": title or dst.stem, "license": license_, "source": source,
             "moods": [m.lower() for m in moods], "bpm": info["bpm"], "duration": info["duration"]}
    lib.append(track)
    write_json(LIBRARY, lib)
    log.info("Added %s (%.0f BPM, %s)", dst.name, info["bpm"], license_)
    return track


def pick_track(moods: list[str], min_duration: float, exclude: set[str] = frozenset()) -> dict | None:
    lib = [t for t in read_json(LIBRARY, []) if t.get("license") and (MUSIC / t["file"]).exists()
           and t["file"] not in exclude]
    if not lib:
        return None
    def rank(t):
        return (len(set(t["moods"]) & set(moods)), t["duration"] >= min_duration)
    return max(lib, key=rank)


def beats(path: Path) -> dict:
    """Beat + downbeat grid, cached next to the file. Downbeats assume 4/4 (true for almost all reel music)."""
    cache = path.with_suffix(path.suffix + ".beats.json")
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        return read_json(cache)
    import librosa
    y, sr = librosa.load(str(path), sr=22050, mono=True)
    tempo, frames = librosa.beat.beat_track(y=y, sr=sr, units="frames")
    times = librosa.frames_to_time(frames, sr=sr)
    onset = librosa.onset.onset_strength(y=y, sr=sr)
    strength = onset[np.clip(frames, 0, len(onset) - 1)] if len(frames) else np.array([])
    # pick the downbeat phase (0..3) whose beats are strongest on average
    phase = int(np.argmax([strength[p::4].mean() if len(strength[p::4]) else 0 for p in range(4)])) if len(strength) else 0
    rms = librosa.feature.rms(y=y)[0]
    rt = librosa.frames_to_time(np.arange(len(rms)), sr=sr)
    # "drop" = first point where loudness jumps well above the intro level
    drop = None
    if len(rms) > 10:
        base = np.median(rms[: max(5, len(rms) // 8)])
        idx = np.where(rms > base * 2.2)[0]
        drop = float(rt[idx[0]]) if len(idx) else None
    info = {"bpm": float(np.atleast_1d(tempo)[0]), "beats": [round(float(t), 3) for t in times],
            "downbeats": [round(float(t), 3) for t in times[phase::4]], "drop": drop,
            "duration": round(float(len(y) / sr), 2)}
    write_json(cache, info)
    return info


# ------------------------------------------------------------------ SFX (synthesised, no third-party samples)
def _env(n, attack, decay):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(attack, 1e-4)) * np.exp(-np.maximum(0, t - attack) / max(decay, 1e-4))


def _noise(n, seed):
    return np.random.default_rng(seed).standard_normal(n)


def _bandsweep(x, f0, f1):
    """Cheap swept band-pass: one-pole low-pass minus a lower low-pass, cutoff gliding f0 -> f1."""
    n = len(x); f = np.geomspace(f0, f1, n)
    a = np.exp(-2 * np.pi * f / SR)
    lo = np.zeros(n); lo2 = np.zeros(n); y = np.zeros(n)
    for i in range(1, n):
        lo[i] = (1 - a[i]) * x[i] + a[i] * lo[i - 1]
        lo2[i] = (1 - a[i] ** 0.5) * lo[i] + a[i] ** 0.5 * lo2[i - 1]
        y[i] = lo[i] - lo2[i]
    return y


def synth(name: str) -> np.ndarray:
    if name in ("whoosh", "whoosh_soft"):
        d = 0.45 if name == "whoosh" else 0.6
        n = int(d * SR); x = _bandsweep(_noise(n, 1), 300, 6000)
        e = np.sin(np.linspace(0, np.pi, n)) ** (1.5 if name == "whoosh" else 2.5)
        return x * e * (1.0 if name == "whoosh" else 0.6)
    if name == "pop":
        n = int(0.12 * SR); t = np.arange(n) / SR
        return np.sin(2 * np.pi * (900 - 2500 * t) * t) * _env(n, 0.002, 0.03)
    if name == "impact":
        n = int(0.9 * SR); t = np.arange(n) / SR
        boom = np.sin(2 * np.pi * (70 - 30 * t) * t) * _env(n, 0.003, 0.25)
        crack = _noise(n, 3) * _env(n, 0.001, 0.02) * 0.5
        return boom + crack
    if name == "riser":
        n = int(1.6 * SR); t = np.arange(n) / SR
        x = _bandsweep(_noise(n, 4), 200, 9000) * (t / t[-1]) ** 2
        tone = np.sin(2 * np.pi * (200 + 600 * (t / t[-1]) ** 2) * t) * 0.2 * (t / t[-1])
        return x + tone
    if name == "shimmer":
        n = int(1.2 * SR); t = np.arange(n) / SR
        return sum(np.sin(2 * np.pi * f * t) * _env(n, 0.01 + k * 0.03, 0.5) / (k + 1)
                   for k, f in enumerate([1568, 2093, 2637, 3136]))
    if name == "click":
        n = int(0.03 * SR)
        return _noise(n, 5) * _env(n, 0.0005, 0.004)
    raise ValueError(f"unknown sfx {name}")


SFX_NAMES = ["whoosh", "whoosh_soft", "pop", "impact", "riser", "shimmer", "click"]


def ensure_sfx() -> dict[str, Path]:
    d = SFX / "generated"; d.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name in SFX_NAMES:
        p = d / f"{name}.wav"
        if not p.exists():
            s = synth(name); s = s / (np.max(np.abs(s)) + 1e-9) * 0.8
            with wave.open(str(p), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
                w.writeframes((s * 32767).astype(np.int16).tobytes())
        paths[name] = p
    # a user file assets/sfx/<name>.wav (royalty-free) overrides the generated one
    for name in SFX_NAMES:
        user = SFX / f"{name}.wav"
        if user.exists():
            paths[name] = user
    return paths
