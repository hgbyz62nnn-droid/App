"""Step: build the edit plan (plan.json + plan.md). Nothing is rendered here; the user approves the plan first.

Timeline model: a list of segments, each a slice [start, end) of one clip played at a speed (constant, or a
linear ramp in output time). Segment k starts at out_start[k] = out_start[k-1] + dur[k-1] - overlap[k], where
overlap is the length of the transition into segment k (0 for a hard cut).
"""
from __future__ import annotations

import difflib
import math
from datetime import datetime

from .audio import beats, pick_track
from .common import FPS, LESSONS, MUSIC, load_style, log, read_json, work_dir, write_json

WORDS_HOOK = 7


# ------------------------------------------------------------------ timeline math (shared with render.py)
def seg_speed(seg) -> tuple[float, float]:
    sp = seg.get("speed", 1.0)
    return (sp["from"], sp["to"]) if isinstance(sp, dict) else (float(sp), float(sp))


def seg_out_duration(seg) -> float:
    s0, s1 = seg_speed(seg)
    return (seg["end"] - seg["start"]) * 2 / (s0 + s1)


def map_into(seg, t_src: float) -> float:
    """Source time inside the segment -> output time relative to the segment start."""
    s0, s1 = seg_speed(seg)
    T = t_src - seg["start"]
    if abs(s1 - s0) < 1e-6:
        return T / s0
    k = (s1 - s0) / seg_out_duration(seg)
    return (-s0 + math.sqrt(max(0.0, s0 * s0 + 2 * k * T))) / k


def layout(segments) -> tuple[list[float], float]:
    starts, t = [], 0.0
    for i, seg in enumerate(segments):
        if i:
            t -= seg.get("trans_dur", 0.0) if seg.get("transition", "cut") != "cut" else 0.0
        starts.append(round(t, 4))
        t += seg_out_duration(seg)
    return starts, round(t, 4)


# ------------------------------------------------------------------ talking mode
def clean_words(words: list[dict]) -> tuple[list[dict], list[str]]:
    """Drop fillers and earlier takes of repeated sentences. Returns kept words + human notes."""
    notes = []
    kept = []
    for i, w in enumerate(words):
        if w["filler"]:
            notes.append(f"شلت كلمة حشو: «{w['word']}» عند {w['start']:.1f}s")
            continue
        if w["soft_filler"]:
            gap_b = w["start"] - words[i - 1]["end"] if i else 1
            gap_a = words[i + 1]["start"] - w["end"] if i + 1 < len(words) else 1
            if gap_b > 0.25 and gap_a > 0.25:
                notes.append(f"شلت «{w['word']}» لوحدها بين سكتتين عند {w['start']:.1f}s")
                continue
        kept.append(w)
    # sentences = runs separated by pauses > 0.6s
    sents, cur = [], []
    for w in kept:
        if cur and w["start"] - cur[-1]["end"] > 0.6:
            sents.append(cur); cur = []
        cur.append(w)
    if cur:
        sents.append(cur)
    final = []
    for i, s in enumerate(sents):
        nxt = sents[i + 1] if i + 1 < len(sents) else None
        if nxt:
            a = [w["norm"] for w in s[:6]]; b = [w["norm"] for w in nxt[:6]]
            if len(a) >= 2 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.6:
                notes.append(f"إعادة (retake): شلت «{' '.join(w['word'] for w in s)[:50]}» وسبت الأخيرة")
                continue
        final.extend(s)
    return final, notes


def talking_segments(clip, words, style) -> list[dict]:
    e = style["edit"]
    segs, run = [], []
    for w in words:
        if run and w["start"] - run[-1]["end"] > e["talking_max_gap"]:
            segs.append(run); run = []
        run.append(w)
    if run:
        segs.append(run)
    out = []
    for r in segs:
        s = max(0.0, r[0]["start"] - e["pad"]); t = min(clip["duration"], r[-1]["end"] + e["pad"])
        if out and s < out[-1]["end"]:
            out[-1]["end"] = t
            out[-1]["words"] += r
        else:
            out.append({"clip": clip["id"], "start": round(s, 3), "end": round(t, 3), "words": r})
    return out


# ------------------------------------------------------------------ travel mode
def best_window(shot, length: float, focus: float | None = None) -> tuple[float, float]:
    span = shot["end"] - shot["start"]
    if span <= length:
        return shot["start"], shot["end"]
    mid = (shot["start"] + shot["end"]) / 2  # stable middle avoids the start/stop wobble of handheld takes
    if focus is not None:  # centre on Gemini's best moment, kept inside the shot
        mid = min(max(focus, shot["start"] + length / 2), shot["end"] - length / 2)
    return round(mid - length / 2, 3), round(mid + length / 2, 3)


GEMINI_BLOCKING = {"revealing_clothing", "alcohol_or_bar", "stranger_face_closeup", "residence_identifiable",
                   "passport_ticket_or_screen", "rude_gesture_or_word"}


def clean_range(start: float, end: float, bad: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Longest part of [start, end) that overlaps none of the bad intervals (0.2 s margin)."""
    cuts = sorted((max(start, a - 0.2), min(end, b + 0.2)) for a, b in bad)
    best, t = None, start
    for a, b in cuts + [(end, end)]:
        if a - t > 0 and (best is None or a - t > best[1] - best[0]):
            best = (round(t, 3), round(a, 3))
        t = max(t, b)
    return best


def apply_gemini(analysis, gem, notes) -> None:
    """Blend Gemini's moment ratings into the local shot scores and drop shots it flagged for content rules.
    licence_plate is not a drop: the shot stays and gets a note to blur the plate."""
    from .gemini import moments_for
    for c in analysis["clips"]:
        for i, sh in enumerate(c["shots"]):
            ms = moments_for(gem, c["id"], sh["start"], sh["end"])
            if not ms:
                sh["gemini"] = None
                continue
            best = max(ms, key=lambda m: m["score"])
            sh["gemini"] = best
            sh["focus"] = (best["start"] + best["end"]) / 2
            sh["score"] = round(0.5 * sh["score"] + 0.5 * best["score"] * 10, 1)
            flagged = [m for m in ms if set(m["issues"]) & GEMINI_BLOCKING]
            if flagged and not sh["drop"]:
                bad = ", ".join(sorted({x for m in flagged for x in m["issues"]} & GEMINI_BLOCKING))
                clean = clean_range(sh["start"], sh["end"], [(m["start"], m["end"]) for m in flagged])
                if clean and clean[1] - clean[0] >= 1.0:  # keep the clean part of the take
                    notes.append(f"Gemini: قصّيت {c['id']}.{i} لـ [{clean[0]:.1f}–{clean[1]:.1f}s] عشان ({bad}) في الباقي. راجعها")
                    sh["start"], sh["end"] = clean
                    good = [m for m in ms if m not in flagged]
                    sh["gemini"] = max(good, key=lambda m: m["score"]) if good else None
                    sh["focus"] = None
                else:
                    sh["drop"] = True
                    sh["flags"] = sh["flags"] + ["gemini"]
                    sh["gemini_note"] = True
                    notes.append(f"Gemini: استبعدت {c['id']}.{i} ({bad}): «{best['what'][:60]}». راجعها في الـ contact sheet")
            if any("licence_plate" in m["issues"] for m in ms) and not sh["drop"]:
                notes.append(f"Gemini: {c['id']}.{i} فيها نمرة عربية، لازم blur لو اتاخدت")


def travel_segments(analysis, style, music, target: float, gem=None) -> tuple[list[dict], list[str]]:
    e = style["edit"]
    notes = []
    if gem:
        apply_gemini(analysis, gem, notes)
    beat = 60.0 / music["bpm"] if music else 0.5
    shot_len = min(e["max_shot"], max(e["min_shot"], beat * e["beats_per_shot"]))
    if music:  # snap to a whole number of beats so every cut lands on a beat
        shot_len = max(beat, round(shot_len / beat) * beat)
    cands = []
    for c in analysis["clips"]:
        for i, sh in enumerate(c["shots"]):
            if sh["drop"]:
                if not sh.get("gemini_note"):  # Gemini drops already have their own note
                    notes.append(f"استبعدت {c['id']}.{i} ({', '.join(sh['flags'])}, score {sh['score']:.0f})")
                continue
            cands.append((c, i, sh))
    if not cands:
        raise SystemExit("Every shot was dropped as shaky/blurry/dark. Check contact_sheet.jpg or lower the bar.")
    # transitions overlap neighbouring shots, so each shot adds less than shot_len to the total
    tr = e.get("transitions", ["cut"])
    overlap = e.get("transition_dur", 0.0) * sum(1 for t in tr if t != "cut") / max(1, len(tr))
    need = max(1, math.ceil(target / max(0.3, shot_len - overlap)))
    per_clip = {}
    chosen = []
    cap = max(2, math.ceil(need / max(1, len(analysis["clips"]))) + 1)
    ranked = sorted(cands, key=lambda x: -x[2]["score"])
    for relax in (False, True):  # second pass: if the per-clip cap left us short, fill from any clip
        for c, i, sh in ranked:
            if len(chosen) >= need:
                break
            if any(x[2] is sh for x in chosen) or (not relax and per_clip.get(c["id"], 0) >= cap):
                continue
            chosen.append((c, i, sh)); per_clip[c["id"]] = per_clip.get(c["id"], 0) + 1
    # story: strongest + most dynamic shot as the hook, the rest in shooting order
    hook = max(chosen, key=lambda x: x[2]["score"] * (1 + 4 * x[2]["motion"])
               * (1.5 if (x[2].get("gemini") or {}).get("hook") else 1.0))
    rest = sorted([x for x in chosen if x is not hook], key=lambda x: (x[0]["id"], x[2]["start"]))
    segs = []
    for n, (c, i, sh) in enumerate([hook] + rest):
        length = min(shot_len, e["hook_max"]) if n == 0 else shot_len
        speed = 1.0
        if e["speed_ramps"] and n % 3 == 2 and sh["end"] - sh["start"] >= length * 1.6:
            speed = {"from": 1.0, "to": 2.2}  # ramp into the next cut
        src_len = length * ((speed["from"] + speed["to"]) / 2 if isinstance(speed, dict) else 1.0)
        s, t = best_window(sh, src_len, sh.get("focus"))
        g = sh.get("gemini")
        why = "hook (أقوى لقطة)" if n == 0 else f"score {sh['score']:.0f}"
        if g:
            why += f" · Gemini {g['score']}/10: {g['what'][:50]}"
        segs.append({"clip": c["id"], "start": s, "end": t, "speed": speed, "shot": f"{c['id']}.{i}",
                     "score": sh["score"], "reason": why})
    return segs, notes


# ------------------------------------------------------------------ captions, effects
def build_captions(segments, starts, words_per_line: int) -> list[dict]:
    lines = []
    for seg, st in zip(segments, starts):
        ws = []
        for w in seg.get("words", []):
            if seg["start"] <= w["start"] < seg["end"]:
                a = st + map_into(seg, w["start"]); b = st + map_into(seg, min(w["end"], seg["end"]))
                ws.append({"w": w["word"], "start": round(a, 3), "end": round(max(b, a + 0.08), 3),
                           "rtl": w["rtl"], "key": False})
        for i in range(0, len(ws), words_per_line):
            chunk = ws[i:i + words_per_line]
            lines.append({"start": chunk[0]["start"], "end": chunk[-1]["end"], "words": chunk})
    for a, b in zip(lines, lines[1:]):  # hold each line until the next one starts (no flicker)
        if b["start"] - a["end"] < 0.4:
            a["end"] = b["start"]
    # keyword guess: numbers, English words and long words, max one per line; Claude refines in plan.json
    for ln in lines:
        cand = [w for w in ln["words"] if any(ch.isdigit() for ch in w["w"]) or not w["rtl"] or len(w["w"]) >= 6]
        if cand:
            max(cand, key=lambda w: len(w["w"]))["key"] = True
    return lines


def effects(segments, starts, captions, style, mode) -> tuple[list[dict], list[dict]]:
    e, a = style["edit"], style["audio"]
    sfx = []
    if a["sfx"].get("hook"):
        sfx.append({"name": a["sfx"]["hook"], "t": 0.0, "db": a["sfx_db"]})
    for k in range(1, len(segments)):
        tr = segments[k].get("transition", "cut")
        if a["sfx"].get("cut") and (tr != "cut" or (mode == "travel" and k % 2 == 0)):
            sfx.append({"name": a["sfx"]["cut"], "t": round(max(0, starts[k] - 0.18), 3), "db": a["sfx_db"] - 3})
    if a["sfx"].get("keyword"):
        last = -9
        for ln in captions:
            for w in ln["words"]:
                if w["key"] and w["start"] - last > 2.0:
                    sfx.append({"name": a["sfx"]["keyword"], "t": w["start"], "db": a["sfx_db"] - 6}); last = w["start"]
    punches = []
    if e["punch_in_every"] and mode == "talking":
        count = 0
        for ln in captions:
            for w in ln["words"]:
                count += 1
                if w["key"] or count % e["punch_in_every"] == 0:
                    if not punches or w["start"] - punches[-1]["t"] > 2.5:
                        punches.append({"t": w["start"], "zoom": e["punch_in_zoom"], "dur": 1.2})
    return sfx, punches


# ------------------------------------------------------------------ main
def make_plan(project: str, style_name: str, mode: str = "auto", duration: float | None = None,
              title: str | None = None, location: str | None = None, music_file: str | None = None) -> dict:
    wd = work_dir(project)
    analysis = read_json(wd / "analysis.json")
    if not analysis:
        raise SystemExit("Run analyze first.")
    transcript = read_json(wd / "transcript.json", {"clips": {}})
    style = load_style(style_name)
    clips = {c["id"]: c for c in analysis["clips"]}
    speech = sum(len(v["words"]) for v in transcript["clips"].values())
    footage = sum(c["duration"] for c in analysis["clips"])
    if mode == "auto":
        mode = "talking" if speech / max(1.0, footage) > 0.8 else "travel"  # >0.8 words/s = someone is talking
    notes = []

    music = None
    if music_file:
        lib = {t["file"]: t for t in read_json(MUSIC / "library.json", [])}
        if music_file not in lib:
            raise SystemExit(f"{music_file} is not in assets/music/library.json (use: music add ... --license ...)")
        music = lib[music_file]
    else:
        music = pick_track(style["music_mood"], duration or 15)
    if music:
        grid = beats(MUSIC / music["file"])
        music = {**music, "start": grid["downbeats"][0] if grid["downbeats"] else 0.0, "db": style["audio"]["music_db"]}
    else:
        notes.append("⚠️ مفيش موسيقى royalty-free في assets/music لسه، فالريل هيطلع من غير مزيكا. ضيف واحدة بـ: python -m studio music add ...")

    if mode == "talking":
        segments = []
        for cid, tr in transcript["clips"].items():
            words, n = clean_words(tr["words"]); notes += n
            segments += talking_segments(clips[cid], words, style)
        if not segments:
            raise SystemExit("No speech found; try --mode travel")
        for s in segments:
            s["speed"] = 1.0; s["reason"] = "كلام"
    else:
        gem = read_json(wd / "gemini_shots.json")
        if gem:
            notes.append(f"🤖 ترتيب اللقطات اتساعد بـ Gemini ({gem['model']}). الحكم النهائي بعد المراجعة بعيني.")
        segments, n = travel_segments(analysis, style, music, duration or 18.0, gem); notes += n

    trans = style["edit"]["transitions"]
    for k, seg in enumerate(segments):
        if k == 0:
            seg["transition"] = "cut"
        elif mode == "talking":
            seg["transition"] = "cut" if seg["clip"] == segments[k - 1]["clip"] else trans[k % len(trans)]
        elif seg["clip"] == segments[k - 1]["clip"]:
            seg["transition"] = "cut"  # dissolving between two moments of the same take looks like a glitch
        else:
            seg["transition"] = trans[k % len(trans)]
        seg["trans_dur"] = style["edit"]["transition_dur"] if seg["transition"] != "cut" else 0.0
        seg["track"] = [p for sh in clips[seg["clip"]]["shots"] for p in
                        [{**q, "t": round(q["t"] + sh["start"], 3)} for q in sh["track"]]
                        if seg["start"] - 0.5 <= p["t"] <= seg["end"] + 0.5]
        seg["id"] = f"s{k + 1}"
    starts, total = layout(segments)
    if mode == "travel" and total < (duration or 18.0) * 0.9:
        notes.insert(0, f"⚠️ الريل طلع {total:.1f} ثانية بس بدل {duration or 18.0:.0f}: مفيش لقطات سليمة كفاية. ضيف كليبات أو قلّل المدة.")
    captions = build_captions(segments, starts, style["captions"]["words_per_line"])
    sfx, punches = effects(segments, starts, captions, style, mode)

    titles = []
    hook_text = title
    if not hook_text and captions:
        hook_text = " ".join(w["w"] for ln in captions for w in ln["words"])[:60].rsplit(" ", 1)[0] if mode == "travel" else None
    if title:
        titles.append({"kind": "hook", "text": title, "start": 0.0, "end": min(2.2, total)})
    if location:
        titles.append({"kind": "location", "text": location, "start": 0.25 if not title else 2.0,
                       "end": min(total, (0.25 if not title else 2.0) + 2.6)})

    for c in analysis["clips"]:
        if c["source"] == "dlog":
            notes.append(f"🎨 {c['file']}: اتعرف إنه D-Log M. أكّد ده، ولو مش D-Log استخدم --dlog off.")
        if c["source"] == "hdr":
            notes.append(f"🎨 {c['file']}: HDR (HLG/Dolby Vision) هيتحوّل لـ SDR Rec.709 بـ tonemap.")

    plan = {"project": project, "style": style_name, "mode": mode, "created": datetime.now().isoformat(timespec="seconds"),
            "fps": FPS, "duration": total, "music": music, "segments": segments, "captions": captions,
            "titles": titles, "sfx": sfx, "punch_ins": punches, "notes": notes, "approved": False}
    write_json(wd / "plan.json", plan)
    (wd / "plan.md").write_text(plan_markdown(plan, clips), encoding="utf-8")
    log.info("Plan: %s, %d segments, %.1fs -> %s", mode, len(segments), total, wd / "plan.md")
    return plan


def plan_markdown(plan, clips) -> str:
    starts, total = layout(plan["segments"])
    L = [f"# خطة المونتاج: {plan['project']}", "",
         f"- **الستايل:** {plan['style']} · **النوع:** {plan['mode']} · **المدة:** {total:.1f} ثانية · 1080×1920",
         f"- **الموسيقى:** " + (f"{plan['music']['title']} ({plan['music']['bpm']:.0f} BPM). الرخصة: {plan['music']['license']}"
                              if plan["music"] else "مفيش"), "", "## اللقطات", "",
         "| # | من | إلى | الكليب | السرعة | الانتقال | ليه |", "|---|---|---|---|---|---|---|"]
    for seg, st in zip(plan["segments"], starts):
        sp = seg["speed"]; sp = f"{sp['from']}→{sp['to']}x" if isinstance(sp, dict) else f"{sp}x"
        L.append(f"| {seg['id']} | {st:.2f}s | {st + seg_out_duration(seg):.2f}s | {clips[seg['clip']]['file']} "
                 f"[{seg['start']:.1f}–{seg['end']:.1f}] | {sp} | {seg['transition']} | {seg.get('reason', '')} |")
    if plan["captions"]:
        L += ["", "## الكابشن", ""]
        for ln in plan["captions"]:
            txt = " ".join(f"**{w['w']}**" if w["key"] else w["w"] for w in ln["words"])
            L.append(f"- {ln['start']:.1f}s: {txt}")
    if plan["titles"]:
        L += ["", "## العناوين", ""] + [f"- {t['kind']}: «{t['text']}» ({t['start']:.1f}–{t['end']:.1f}s)" for t in plan["titles"]]
    L += ["", f"## مؤثرات: {len(plan['sfx'])} SFX · {len(plan['punch_ins'])} punch-in"]
    if plan["notes"]:
        L += ["", "## ملاحظات", ""] + [f"- {n}" for n in plan["notes"][:40]]
    if LESSONS.exists():
        L += ["", "_اتراجعت مع lessons.md._"]
    L += ["", "**وافق على الخطة دي، أو قولّي تغيّر إيه، قبل الـ render.**"]
    return "\n".join(L) + "\n"
