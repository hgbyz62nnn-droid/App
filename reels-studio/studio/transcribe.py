"""Step: transcribe speech with word-level timestamps (faster-whisper, Egyptian Arabic + English)."""
from __future__ import annotations

import re

from .common import ffmpeg, log, read_json, work_dir, write_json

# Biases the decoder toward Egyptian dialect spelling and keeps English words in Latin script.
PROMPT = "ريلز بالعامية المصرية وفيها كلمات English زي travel و vlog و reel. يعني كده، بص، تعالى نشوف."

FILLERS_AR = {"اه", "آه", "ااه", "اا", "ام", "امم", "اممم", "ممم", "مم", "ايه", "إيه", "يعني", "اوكي"}
FILLERS_EN = {"um", "umm", "uh", "uhh", "er", "erm", "ah", "hmm", "like"}
# "يعني", "ايه", "اوكي" and "like" are only fillers when they stand alone between pauses (checked in plan.py).
SOFT_FILLERS = {"يعني", "ايه", "إيه", "اوكي", "like"}


def norm(word: str) -> str:
    w = re.sub(r"[^\w؀-ۿ']", "", word.strip().lower())
    return re.sub("[ًٌٍَُِّْـ]", "", w)  # drop tashkeel and tatweel


def device():
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() > 0:
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


def transcribe(project: str, model: str = "large-v3", language: str | None = None) -> dict:
    from faster_whisper import WhisperModel

    wd = work_dir(project)
    analysis = read_json(wd / "analysis.json")
    if not analysis:
        raise SystemExit("Run analyze first.")
    dev, ctype = device()
    log.info("Loading faster-whisper %s on %s (%s)", model, dev, ctype)
    wm = WhisperModel(model, device=dev, compute_type=ctype)
    out = {"model": model, "clips": {}}
    for clip in analysis["clips"]:
        if not clip["has_audio"]:
            continue
        wav = wd / f"{clip['id']}.wav"
        ffmpeg(["-i", clip["path"], "-vn", "-ac", "1", "-ar", "16000", "-af", "highpass=f=80", wav])
        # pass samples, not a path: faster-whisper's own decoder (PyAV) breaks on newer `av` releases
        import soundfile as sf
        samples, _ = sf.read(str(wav), dtype="float32")
        segments, info = wm.transcribe(samples, language=language, word_timestamps=True, vad_filter=True,
                                       vad_parameters={"min_silence_duration_ms": 250}, initial_prompt=PROMPT,
                                       condition_on_previous_text=False, beam_size=5)
        words = []
        for seg in segments:
            for w in seg.words or []:
                n = norm(w.word)
                if not n:
                    continue
                is_ar = bool(re.search(r"[؀-ۿ]", n))
                words.append({"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word.strip(),
                              "norm": n, "prob": round(w.probability, 3), "rtl": is_ar,
                              "filler": n in (FILLERS_AR | FILLERS_EN) and n not in SOFT_FILLERS,
                              "soft_filler": n in SOFT_FILLERS})
        out["clips"][clip["id"]] = {"language": info.language, "lang_prob": round(info.language_probability, 3),
                                    "words": words, "text": " ".join(w["word"] for w in words)}
        log.info("%s: %s (%.0f%%), %d words", clip["file"], info.language, 100 * info.language_probability, len(words))
        wav.unlink(missing_ok=True)
    write_json(wd / "transcript.json", out)
    return out
