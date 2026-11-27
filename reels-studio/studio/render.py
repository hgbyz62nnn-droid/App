"""Step: render an APPROVED plan.json to output/<project>/<project>.mp4 (+ cover.jpg).

Pipeline (all originals are only read, never written):
  1. each segment -> work/<p>/seg/<hash>.mp4  (HDR/D-Log to Rec.709, speed/ramp, 9:16 reframe on the subject,
     Ken Burns + punch-ins, grade, privacy blur boxes). Cached by a hash of its spec.
  2. audio mix -> clip sound + music (ducked under speech) + SFX, two-pass loudnorm to -14 LUFS / -1.5 dBTP.
  3. captions.ass -> Arabic-safe captions and titles (see rtl()).
  4. one final pass: segments joined with cuts / xfade transitions, captions burned, H.264 high, AAC.
"""
from __future__ import annotations

import hashlib
import json
import re

from .audio import ensure_sfx
from .common import (FONTS, FPS, H, LUTS, MUSIC, W, ffmpeg, log, out_dir, read_json, relpath, run, tool,
                     work_dir, write_json)
from .plan import layout, seg_out_duration, seg_speed

ARABIC = re.compile(r"[؀-ۿ]")
# TikTok/Reels UI safe zone on 1080x1920: keep text out of the top 8%, bottom 22%, right 13%.
SAFE = {"top": 154, "bottom": 422, "right": 140, "left": 60}


# ------------------------------------------------------------------ video
def _colour_in(clip: dict) -> str:
    """Filters that bring the source to Rec.709 SDR before any grading."""
    tr = clip.get("color_transfer", "")
    if tr in ("arib-std-b67", "smpte2084"):
        tin = "arib-std-b67" if tr == "arib-std-b67" else "smpte2084"
        return (f"zscale=tin={tin}:min=bt2020nc:pin=bt2020:t=linear:npl=203,format=gbrpf32le,"
                "zscale=p=bt709,tonemap=hable:desat=0:peak=4,zscale=t=bt709:m=bt709:r=tv,format=yuv420p10le,"
                "eq=brightness=0.02:saturation=1.05,")
    if clip.get("dlog"):
        luts = sorted(LUTS.glob("*.cube"))
        lut = next((p for p in luts if "dlog" in p.name.lower()), None)
        if lut:
            return f"lut3d=file='{relpath(lut, work_dir_cache['cwd'])}',"
        # no LUT in assets/luts: an approximate D-Log M -> Rec.709 normalisation
        return "eq=contrast=1.28:saturation=1.38:gamma=0.92:brightness=-0.03,"
    return ""


work_dir_cache: dict = {}


def _reframe(clip: dict, seg: dict) -> str:
    w, h = clip["width"], clip["height"]
    if abs(w / h - W / H) < 0.01:
        return ""
    xs = sorted(p["x"] for p in seg.get("track", []))
    cx = seg.get("cx", xs[len(xs) // 2] if xs else 0.5)
    if w / h > W / H:  # wider than 9:16 -> crop a 9:16 window around the subject
        cw = int(h * W / H) // 2 * 2
        x = int(min(max(cx * w - cw / 2, 0), w - cw))
        return f"crop={cw}:{h}:{x}:0,"
    ch = int(w * H / W) // 2 * 2  # taller than 9:16
    y = int(min(max(seg.get("cy", 0.45) * h - ch / 2, 0), h - ch))
    return f"crop={w}:{ch}:0:{y},"


def _speed(seg: dict) -> str:
    s0, s1 = seg_speed(seg)
    if abs(s1 - s0) < 1e-6:
        return f"setpts=(PTS-STARTPTS)/{s0}"
    k = (s1 - s0) / seg_out_duration(seg)  # linear ramp in output time: src = s0*t + k*t^2/2
    return f"setpts='(sqrt({s0}*{s0}+2*{k:.6f}*(PTS-STARTPTS)*TB)-{s0})/{k:.6f}/TB'"


def _grade(g: dict) -> str:
    warm, to = g.get("warmth", 0), g.get("teal_orange", 0)
    f = [f"eq=contrast={g.get('contrast', 1)}:saturation={g.get('saturation', 1)}:gamma={g.get('gamma', 1)}"
         f":brightness={g.get('brightness', 0) + g.get('lift_blacks', 0) * 0.5}"]
    if warm or to:
        f.append(f"colorbalance=rs={-0.04 * to:.3f}:bs={0.06 * to:.3f}:rm={0.5 * warm:.3f}:bm={-0.5 * warm:.3f}"
                 f":rh={0.05 * to + 0.3 * warm:.3f}:bh={-0.05 * to - 0.3 * warm:.3f}")
    if g.get("sharpen"):
        f.append(f"unsharp=5:5:{g['sharpen']}")
    if g.get("vignette"):
        f.append(f"vignette=angle={0.2 + 0.5 * g['vignette']:.3f}")
    if g.get("grain"):
        f.append(f"noise=alls={int(g['grain'])}:allf=t")
    return ",".join(f)


def _zoom_expr(seg: dict, st: float, d: float, punches: list, kenburns: bool) -> str:
    z = f"(1+0.05*t/{d:.3f})" if kenburns else "1"
    for p in punches:
        a = p["t"] - st
        if -p["dur"] < a < d:
            ramp = f"min(1\\,max(0\\,(t-{a:.3f})/0.12))*lt(t\\,{a + p['dur']:.3f})"
            z += f"+{p['zoom'] - 1:.3f}*{ramp}"
    return z


def segment_vf(clip, seg, st, d, style, punches, mode) -> str:
    z = _zoom_expr(seg, st, d, punches, kenburns=(mode == "travel" and seg_speed(seg)[0] == seg_speed(seg)[1]))
    vf = (f"{_speed(seg)},fps={FPS},{_reframe(clip, seg)}"
          f"scale={W}:{H}:flags=lanczos,{_colour_in(clip)}format=yuv420p,"
          f"scale=w='2*trunc({W}*({z})/2)':h='2*trunc({H}*({z})/2)':eval=frame:flags=bicubic,"
          f"crop={W}:{H}:(iw-{W})/2:(ih-{H})/2,{_grade(style['grade'])}")
    for n, (bx, by, bw, bh) in enumerate(seg.get("blur", [])):  # privacy: plates, strangers, building names
        vf += (f",split[m{n}][c{n}];[c{n}]crop={bw}:{bh}:{bx}:{by},boxblur=28:3[b{n}];"
               f"[m{n}][b{n}]overlay={bx}:{by}")
    return vf + f",tpad=stop_mode=clone:stop_duration=1,setsar=1,format=yuv420p"


def render_segments(plan, analysis, style, wd) -> list:
    clips = {c["id"]: c for c in analysis["clips"]}
    starts, _ = layout(plan["segments"])
    sd = wd / "seg"; sd.mkdir(exist_ok=True)
    work_dir_cache["cwd"] = sd
    files = []
    for seg, st in zip(plan["segments"], starts):
        clip = clips[seg["clip"]]
        d = seg_out_duration(seg)
        vf = segment_vf(clip, seg, st, d, style, plan.get("punch_ins", []), plan["mode"])
        key = hashlib.md5(json.dumps([clip["path"], seg["start"], seg["end"], vf], sort_keys=True).encode()).hexdigest()[:12]
        out = sd / f"{seg['id']}_{key}.mp4"
        files.append(out)
        if out.exists():
            continue
        for old in sd.glob(f"{seg['id']}_*.mp4"):
            old.unlink()
        src = seg["end"] - seg["start"]
        (sd / f"{seg['id']}.vf.txt").write_text(f"[0:v]{vf}[v]", encoding="utf-8")
        log.info("segment %s  %s [%.2f-%.2f] -> %.2fs", seg["id"], clip["file"], seg["start"], seg["end"], d)
        ffmpeg(["-ss", f"{seg['start']:.3f}", "-t", f"{src + 0.3:.3f}", "-i", clip["path"],
                "-/filter_complex", f"{seg['id']}.vf.txt", "-map", "[v]", "-an",
                "-frames:v", str(round(d * FPS)), "-r", str(FPS),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", out.name], cwd=sd)
    return files


# ------------------------------------------------------------------ audio
def _atempo(sp: float) -> str:
    parts = []
    while sp > 2.0:
        parts.append("atempo=2.0"); sp /= 2.0
    while sp < 0.5:
        parts.append("atempo=0.5"); sp /= 0.5
    if abs(sp - 1) > 1e-3:
        parts.append(f"atempo={sp:.4f}")
    return ",".join(parts) + "," if parts else ""


def render_audio(plan, analysis, style, wd, total) -> str:
    clips = {c["id"]: c for c in analysis["clips"]}
    starts, _ = layout(plan["segments"])
    a = style["audio"]
    inputs, parts, dia, amb = [], [], [], []

    def add(*args):
        inputs.extend(args); return inputs.count("-i") - 1

    talking = plan["mode"] == "talking"
    for k, (seg, st) in enumerate(zip(plan["segments"], starts)):
        clip = clips[seg["clip"]]
        s0, s1 = seg_speed(seg)
        if not clip["has_audio"] or abs(s1 - s0) > 1e-6:
            continue  # ramped segments carry music/SFX only
        d = seg_out_duration(seg)
        i = add("-ss", f"{seg['start']:.3f}", "-t", f"{seg['end'] - seg['start'] + 0.05:.3f}", "-i", clip["path"])
        fin = max(0.03, seg.get("trans_dur", 0.0) if seg.get("transition", "cut") != "cut" else 0.03)
        nxt = plan["segments"][k + 1] if k + 1 < len(plan["segments"]) else None
        fout = nxt.get("trans_dur", 0.0) if nxt and nxt.get("transition", "cut") != "cut" else 0.04
        gain = 0 if talking else seg.get("ambience_db", -12)
        lbl = f"d{k}" if talking else f"b{k}"
        parts.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"{'highpass=f=80,afftdn=nf=-25,' if talking else ''}{_atempo(s0)}atrim=0:{d:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={fin:.3f},afade=t=out:st={max(0, d - fout):.3f}:d={max(fout, 0.03):.3f},"
                     f"volume={gain}dB,adelay={int(st * 1000)}:all=1[{lbl}]")
        (dia if talking else amb).append(f"[{lbl}]")
    bus = []
    if dia:
        parts.append(f"{''.join(dia)}amix=inputs={len(dia)}:normalize=0,"
                     "acompressor=threshold=-20dB:ratio=3:attack=5:release=120,asplit=2[dia][side]")
        bus.append("[dia]")
    m = plan.get("music")
    if m:
        i = add("-i", str(MUSIC / m["file"]))
        off = m.get("start", 0.0)
        parts.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim={off:.3f}:{off + total:.3f},"
                     f"asetpts=PTS-STARTPTS,afade=t=in:d=0.25,afade=t=out:st={max(0, total - 1.4):.3f}:d=1.4,"
                     f"volume={m.get('db', a['music_db'])}dB[mus]")
        if dia:
            ratio = max(2, min(20, 10 ** (abs(a.get("duck_db", -9)) / 20) * 2))
            parts.append(f"[mus][side]sidechaincompress=threshold=0.02:ratio={ratio:.1f}:attack=15:release=350[musd]")
            bus.append("[musd]")
        else:
            bus.append("[mus]")
    elif dia:
        parts.append("[side]anullsink")
    lib = ensure_sfx()
    for j, fx in enumerate(plan.get("sfx", [])):
        if fx["name"] not in lib:
            continue
        i = add("-i", str(lib[fx["name"]]))
        parts.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={fx['db']}dB,"
                     f"adelay={int(max(0, fx['t']) * 1000)}:all=1[x{j}]")
        bus.append(f"[x{j}]")
    bus += amb
    if not bus:
        i = add("-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=stereo")
        bus.append(f"[{i}:a]")
    parts.append(f"{''.join(bus)}amix=inputs={len(bus)}:normalize=0,atrim=0:{total:.3f},apad=whole_dur={total:.3f}[mix]")
    (wd / "audio_fc.txt").write_text(";\n".join(parts), encoding="utf-8")
    ffmpeg([*inputs, "-/filter_complex", "audio_fc.txt", "-map", "[mix]", "-c:a", "pcm_s24le", "mix_raw.wav"], cwd=wd)
    r = run([tool("ffmpeg"), "-hide_banner", "-i", wd / "mix_raw.wav", "-af",
             "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
    js = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    if float(js["input_i"]) < -60:  # silent reel (no sound, no music): skip normalisation
        ffmpeg(["-i", "mix_raw.wav", "-ar", "48000", "mix.wav"], cwd=wd)
    else:
        ffmpeg(["-i", "mix_raw.wav", "-af",
                f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
                f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true",
                "-ar", "48000", "mix.wav"], cwd=wd)
    return "mix.wav"


# ------------------------------------------------------------------ captions
PUNCT = "…!؟?.,،:؛"


def punct_colour(base: str) -> str:
    """Punctuation needs its own run (different tag) but must LOOK like the base text: nudge the base by 1 step.
    (A fixed near-white run was invisible on light caption boxes, and on white text it's identical anyway.)"""
    b = int(base[:2], 16)
    return f"{b + 1 if b < 255 else b - 1:02X}{base[2:]}"


def bgr(ass_colour: str) -> str:
    return ass_colour.replace("&H", "").replace("&", "")[-6:]


def clean(t: str) -> str:
    return re.sub(r"[{}\\]", "", t).strip()


def rtl_runs(words: list[tuple[str, str]], base: str = "FFFFFF") -> str:
    """[(word, colour_bgr)] in logical order -> ASS text that renders right-to-left.

    Pixel-tested on this libass build (Bali project, 2026-11-15): separate {\\c} override runs are laid out
    LEFT-TO-RIGHT in text order and bidi works only inside one run; a trailing '…'/'!' inside a run lands on the
    wrong side. So same-colour neighbours form one run, punctuation becomes its own near-white run, and runs are
    emitted in reversed (visual) order. Never hand-write colour tags inside Arabic text: always come through here.
    """
    segs = []  # [colour, [words], is_punct]
    for w, col in words:
        w = clean(w); tail = ""
        while w and w[-1] in PUNCT:
            tail = w[-1] + tail; w = w[:-1]
        if w:
            if segs and segs[-1][0] == col and not segs[-1][2]:
                segs[-1][1].append(w)
            else:
                segs.append([col, [w], False])
        if tail:
            segs.append([punct_colour(base), [tail], True])
    vis = segs[::-1]
    out = ""
    for i, (col, ws, p) in enumerate(vis):
        sep = "" if i == 0 or vis[i - 1][2] else " "
        out += sep + f"{{\\c&H{col}&}}" + " ".join(ws)
    return out


def line_text(words: list[tuple[str, str]], base: str) -> str:
    if any(ARABIC.search(w) for w, _ in words):
        return rtl_runs(words, base) + f"{{\\c&H{base}&}}"
    return " ".join(f"{{\\c&H{c}&}}{clean(w)}" for w, c in words) + f"{{\\c&H{base}&}}"


def ts(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def style_line(name, font, size, colour, outline_col, back, bold, border, outline, shadow, align, ml, mr, mv, spacing=0):
    return (f"Style: {name},{font},{size},{colour},{colour},{outline_col},{back},{-1 if bold else 0},0,0,0,100,100,"
            f"{spacing},0,{border},{outline},{shadow},{align},{ml},{mr},{mv},1")


def write_captions(plan, style, wd, total) -> str:
    c, t = style["captions"], style["titles"]
    box = c.get("box")
    cap_mv = max(SAFE["bottom"], int(H * (1 - c.get("y", 0.7))))
    styles = [
        # box: BorderStyle 4 = one libass box behind the whole line (style 3 boxes every colour run separately)
        # (libass still strokes the glyphs with OutlineColour in style 4, so the stroke takes the box colour)
        style_line("Cap", c["font"], c["size"], c["color"],
                   c.get("box_color", "&H18FFFFFF") if box else "&H00000000",
                   c.get("box_color", "&H18FFFFFF") if box else "&H64000000", c.get("bold"),
                   4 if box else 1, 18 if box else c.get("outline", 3), 0 if box else c.get("shadow", 2),
                   2, SAFE["left"] + 30, SAFE["right"] + 30, cap_mv),
        style_line("Hook", t["font"], t["size"], t["color"], "&H00000000", "&H64000000", True, 1, 6, 3, 8,
                   SAFE["left"] + 30, SAFE["right"] + 30, 360),
        style_line("Loc", t["font"], int(t["size"] * 0.62), t.get("accent", t["color"]), "&H00000000", "&H64000000", True, 1, 4, 2, 8,
                   SAFE["left"] + 30, SAFE["right"] + 30, 560),
    ]
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
            "MarginR, MarginV, Encoding\n" + "\n".join(styles) +
            "\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    base, hi = bgr(c["color"]), bgr(c["highlight"])
    pop = c.get("pop", 1.0)
    anim = (f"{{\\fscx{int(100 / pop)}\\fscy{int(100 / pop)}\\t(0,110,\\fscx100\\fscy100)}}" if pop > 1.001
            else "{\\fad(80,60)}")
    ev = []
    for ln in plan.get("captions", []):
        words = [(w["w"], hi if w.get("key") else base) for w in ln["words"]]
        ev.append(f"Dialogue: 1,{ts(ln['start'])},{ts(min(ln['end'], total))},Cap,,0,0,0,,{anim}{line_text(words, base)}")
    for tl in plan.get("titles", []):
        st = "Hook" if tl["kind"] == "hook" else "Loc"
        txt = clean(tl["text"])
        sp = t.get("letter_spacing", 0)
        # letter spacing breaks Arabic joining in libass: only Latin titles get it
        tag = f"{{\\fsp{sp}}}" if sp and not ARABIC.search(txt) else ""
        words = [(w, bgr(t["color"] if st == "Hook" else t.get("accent", t["color"]))) for w in txt.split()]
        ev.append(f"Dialogue: 2,{ts(tl['start'])},{ts(min(tl['end'], total))},{st},,0,0,0,,"
                  f"{{\\fad(220,220)}}{tag}{line_text(words, words[0][1] if words else 'FFFFFF')}")
    (wd / "captions.ass").write_text(head + "\n".join(ev) + "\n", encoding="utf-8-sig")
    return "captions.ass"


# ------------------------------------------------------------------ final
def render(project: str, draft: bool = False):
    wd = work_dir(project)
    plan = read_json(wd / "plan.json")
    if not plan:
        raise SystemExit("No plan.json - run plan first.")
    if not plan.get("approved"):
        raise SystemExit("The plan is not approved yet. Show plan.md to the user; after a clear yes run: approve " + project)
    analysis = read_json(wd / "analysis.json")
    from .common import load_style
    style = load_style(plan["style"])
    starts, total = layout(plan["segments"])

    seg_files = render_segments(plan, analysis, style, wd)
    mix = render_audio(plan, analysis, style, wd, total)
    subs = write_captions(plan, style, wd, total)

    inputs, fc = [], []
    for f in seg_files:
        inputs += ["-i", relpath(f, wd)]
    for k in range(len(seg_files)):
        # fps resets the timebase to 1/FPS, so settb must come last; xfade needs identical timebases on both inputs
        fc.append(f"[{k}:v]fps={FPS},setpts=PTS-STARTPTS,settb=AVTB[s{k}]")
    cur = "[s0]"
    for k in range(1, len(seg_files)):
        seg = plan["segments"][k]
        nxt = f"[j{k}]"
        if seg.get("transition", "cut") == "cut":
            fc.append(f"{cur}[s{k}]concat=n=2:v=1:a=0,settb=AVTB{nxt}")
        else:
            # styles say "dissolve" meaning a soft crossfade; xfade's own "dissolve" is a noisy pixel effect
            xf = {"dissolve": "fade"}.get(seg["transition"], seg["transition"])
            fc.append(f"{cur}[s{k}]xfade=transition={xf}:duration={seg['trans_dur']:.3f}"
                      f":offset={starts[k]:.3f},settb=AVTB{nxt}")
        cur = nxt
    fonts = relpath(FONTS, wd)
    fc.append(f"{cur}trim=0:{total:.3f},subtitles={subs}:fontsdir={fonts},format=yuv420p[vout]")
    (wd / "final_fc.txt").write_text(";\n".join(fc), encoding="utf-8")

    od = out_dir(project)
    final = od / f"{project}{'_draft' if draft else ''}.mp4"
    br = style.get("export", {}).get("bitrate", "20M")
    enc = (["-preset", "veryfast", "-crf", "23"] if draft else
           ["-preset", "slow", "-crf", "17", "-maxrate", br, "-bufsize", str(int(br.rstrip("M")) * 2) + "M"])
    ffmpeg([*inputs, "-i", mix, "-/filter_complex", "final_fc.txt", "-map", "[vout]", "-map", f"{len(seg_files)}:a",
            "-c:v", "libx264", *enc, "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart", "-map_metadata", "-1",
            "-t", f"{total:.3f}", relpath(final, wd)], cwd=wd)

    # sync guard: the video must be exactly as long as the edit
    vd = float(json.loads(run([tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "format=duration", "-of", "json", final]).stdout)["format"]["duration"])
    if abs(vd - total) > 0.1:
        raise SystemExit(f"Sync guard: video {vd:.2f}s vs edit {total:.2f}s - a segment ran out of footage.")
    cover_t = min(1.2, total / 2)
    ffmpeg(["-ss", f"{cover_t:.2f}", "-i", final, "-frames:v", "1", "-q:v", "2", od / f"{project}_cover.jpg"])
    write_json(wd / "render.json", {"output": str(final), "duration": total, "segments": [f.name for f in seg_files]})
    log.info("Rendered %s (%.2fs)", final, total)
    return final
