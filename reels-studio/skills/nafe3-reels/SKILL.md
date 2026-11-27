---
name: nafe3-reels
description: Nafe3's master reel workflow. Use whenever the user wants a 9:16 reel/TikTok/Short made or edited from their own clips (travel, talking, vlog), wants a reel "in the style of" a reference, or mentions reels-studio, C:\reels-studio, a reel style (cinematic-travel, viral-energetic, clean-minimal, luxury-calm), or Egyptian-Arabic captions. Runs analyze -> transcribe -> plan -> (user approval) -> render -> QC with the local free pipeline, enforces Nafe3's content, music and privacy rules, and routes to the vetted helper skills only when they add something.
---

# nafe3-reels: master reel workflow

Studio: `C:\reels-studio` · Python: `C:\reels-studio\.venv\Scripts\python.exe` · CLI: `python -m studio <cmd>` (run from the studio folder).
Talk to the user in **Egyptian Arabic**, short and clear. Code, file names and commands stay in English.

## 0. Hard rules (never break, never "just this once")

1. **Originals are read-only.** Copy clips into `input\<project>\`; never move, rename, re-encode or delete the user's footage (DJI/OsmoPocket, GoPro, phone, Drive).
2. **Approval gates.** Show `work\<project>\plan.md` and wait for a clear yes before `approve` + `render`. A new reel style or a big change = new plan, new approval.
3. **Music = halal only.** Only tracks in `assets\music\library.json`, which holds only tracks the user approved (Aswati vocals/daff that passed the instrument check, e.g. *Morning Serenity*). Never download, suggest or add instrumental music. If nothing fits, render with no music and rely on natural sound + SFX. The style files' `music_mood` words (piano, trap...) are only for ranking the approved library.
4. **Content.** No revealing clothing (also background swimmers, bare legs): cut or crop it. No alcohol, bars, or lines about them. No close-up faces of strangers (blur or cut). No passports, tickets, boarding passes or phone screens. No rude words (e.g. «فشخ»).
5. **Privacy.** Never show where the user stays: no building name, gate, entrance, street, nearby shop front, or a view that identifies the place. Inside the room only is OK. Blur licence plates of strangers' cars (`"blur": [[x,y,w,h]]` on the segment, 1080x1920 coords).
6. **Place names** only from GPS, a visible sign, or an official source. Unsure = city name only. Never guess.
7. **Endings** are neutral (a question to viewers or a calm last shot). Never announce the next destination.
8. **Stories with risk** (scooter, no helmet, wrong way...) only as a funny lesson learned, never bragging or encouraging.
9. **Paid / account features stay OFF** unless the user says yes in chat for that exact use: fal.run (arabic-video-editor `17_gen_scenes.py`, `21_avatar_scene.py`), claude-reel (Gemini speech + Shazam), any other paid API. `python -m studio doctor` reports keys found in the environment; finding one is not permission.
   **Gemini exception (user enabled 2026-11-27): video ANALYSIS only, free tier.** Allowed: `studio gemini shots` (rate moments + flag rule problems), `studio gemini ref` (reference-reel style breakdown), and the claude-video `watch` Gemini engine for reference reels. Flash models only (enforced in `studio\gemini.py`), daily cap 40 calls. Not allowed: generating images/video/voice/music, Pro models, raising the cap, or claude-reel, without a new yes. Before `gemini shots`, look at the contact sheet: clips showing where the user stays (outside the room) are excluded with `--skip c3,...` so they never leave the laptop.
10. **Not installed by decision:** openchatcut music-intelligence (see `docs\skills-vetting.md`). Beat-sync is done locally with librosa (`studio\audio.py`). Unvetted skills from the "suggestions" list are not installed without a code review and the user's OK.
11. **Review before delivery.** Look at the QC review sheet frame by frame (and full-size frames for anything unclear) against rules 4-6. One shot is never reused across two published reels.

## 1. Workflow

```powershell
cd C:\reels-studio
$py = ".\.venv\Scripts\python.exe"
& $py -m studio doctor                       # once per session: tools, fonts, music, paid keys
```

1. **Intake.** Ask (in one message): which clips, what the reel is about, style, length (default 15-25 s), hook/title, location (verified), music yes/no. Copy the clips into `input\<project>\` (project = short ascii name, e.g. `padang-monkeys`).
2. **Analyze** `& $py -m studio analyze <project>` → `work\<project>\analysis.json` + `contact_sheet.jpg`. **Open the contact sheet** and note rule-4/5 problems per shot (`c2.3` = clip 2, shot 3). DJI flat footage is auto-detected as D-Log; confirm with the user or pass `--dlog off`.
   **Optional, travel reels:** `& $py -m studio gemini shots <project> [--skip c2]` → `gemini_shots.json` (1 call, ~6k tokens for 40 s of footage; uploads a 480p proxy and deletes it after). `plan` then blends Gemini's 1-10 score into the shot score, centres each window on the best moment, prefers Gemini's `hook` moments, trims a shot to its clean part when only part of it breaks a content rule (or drops it), and notes plates to blur. Gemini is a second pair of eyes, not the judge: it caught a shirtless swimmer at c4 4.6 s in the first test; you still check every frame (rule 11). On 503 "high demand" it falls back to the next Flash model automatically.
3. **Transcribe** (only if someone talks) `& $py -m studio transcribe <project>` (faster-whisper large-v3, CPU int8 on this laptop: ~1-2x realtime; use `--model medium` for a quick draft). Re-listen to unclear words; never caption a line you could not confirm, cut it instead.
4. **Plan** (read `C:\reels-studio\lessons.md` first) `& $py -m studio plan <project> --style <name> [--duration 18] [--title "..."] [--location "..."] [--music "Morning Serenity.mp3"]`.
   Then fix what needs fixing:
   - **wrong or unclear words / trimming speech** → edit `work\<project>\transcript.json` (fix `word`, delete words you want cut, e.g. camera-setup chatter or an unclear ending) and **re-run `plan`**. This keeps caption timing right; don't hand-edit caption times.
   - **shots** → edit `plan.json`: remove/replace segments that break rules; `"cx"` (0-1) to reframe, `"blur": [[x,y,w,h]]` for plates/faces/signs; set `"key": true` on the one word per caption line to highlight.
   - check the hook: first 1.5 s must make people stay (strongest visual + a curiosity line).
   Hand edits to plan.json don't update plan.md: list them for the user next to plan.md. Re-running `plan` resets `approved`.
5. **Approval.** Send plan.md (shots, timings, captions, music + licence, notes) and wait. On a clear yes: `& $py -m studio approve <project>`.
6. **Render** `& $py -m studio render <project> --draft` for a fast preview if the user wants one, then `render <project>`. Output: `output\<project>\<project>.mp4` + `_cover.jpg`. Segments are cached, so re-renders after small fixes are fast.
7. **QC** `& $py -m studio qc <project>` → must be all PASS (1080x1920, 30 fps, duration = edit ±0.1 s, -14 LUFS ±1, true peak ≤ -1 dBTP). Open `work\<project>\review_sheet.jpg` (frame every 0.5 s with safe-zone lines) and check rules 4-6 and that no caption touches the red lines.
8. **Deliver** in Egyptian Arabic: the file path, cover, a ready caption (+ 3-5 hashtags), and what you checked. Then add one line per real lesson to `C:\reels-studio\lessons.md` (what went wrong → the fix).

## 2. Styles (`styles\*.json`, `python -m studio styles`)

| style | use for |
|---|---|
| `cinematic-travel` | places, beaches, drives: held wide shots on downbeats, teal-orange, dissolves |
| `viral-energetic` | hooks, trends, fast montage: beat cuts, punch-ins, big pop captions |
| `clean-minimal` | talking/tips: natural colour, clean cuts, small captions on a soft box |
| `luxury-calm` | hotels, food, slow mood: gentle dissolves, soft warm grade |

A learned style may set `"base": "<style>"` and override only what was measured from a reference.

## 3. Arabic captions: verified rules

- All caption/title text goes through `render.rtl_runs()` / `line_text()`. **Never hand-write `{\c...}` tags inside Arabic text**: this libass lays override runs left-to-right and misplaces trailing punctuation (pixel-tested).
- Punctuation (`، … ؟ !`) is split into its own run in a colour 1 step off the base, so it is visible on any background (a fixed near-white run vanished on the white box style). Boxed captions use BorderStyle 4 (one box per line).
- **Letter spacing must be 0 for Arabic** (`Spacing`/`\fsp` > 0 breaks letter joining). Latin titles may keep `letter_spacing`.
- Fonts live in `assets\fonts` (Tajawal ExtraBold is the safest heavy Arabic face; Cairo, IBM Plex Sans Arabic also installed).
- Safe zone 1080x1920: nothing in the top 154 px, bottom 422 px, right 140 px.
- Egyptian spelling, short lines (2-4 words), one highlighted keyword max. A «حرامية» joke must play over the animals on screen and name them, never people.

## 4. Helper skills (vetted, installed by `setup\install-skills.ps1`)

Use the studio pipeline by default. Reach for a helper only when it adds something the pipeline can't:

| need | skill | notes |
|---|---|---|
| animated title cards, lower thirds, intro/outro (HTML → video) | **hyperframes** | render to a 1080x1920 clip, then add it as a segment |
| programmatic/data animations | **remotion** | free for individuals and companies ≤3 staff |
| tracked/masked motion graphics (text behind subject) | **motion-graphics** | first run downloads SAM2 + Chromium |
| kinetic typography | **kinetic-typography** | instructions + ffprobe only |
| break down a reference reel's style | **`studio gemini ref <file\|url> --name x`** | → `references\x\ref.md` + `gemini_ref.json` (cuts, hook, captions, grade, takeaways). Build a learned style from it (`"base": ...` + measured overrides) and show the user before using it. Instagram links download with yt-dlp; music is never copied |
| watch a reference reel / long video, ask questions | **claude-video (watch)** | Gemini engine allowed for reference reels (`--engine gemini`); use `--engine local` for anything private |
| Arabic-specific editing tricks, SFX recipes | **arabic-video-editor** | never run `17_gen_scenes.py` / `21_avatar_scene.py` (fal.run, paid) |
| alternative reel cutters | **reel-editor**, **skill-reels-editor**, **MakeMyClip editor** | for comparison only; output still passes §0 and QC |
| understand an Instagram link | **claude-reel** | **locked** (the Gemini OK was for video analysis only; this one uses Gemini for speech and its `shazamio` step sends audio to Shazam) → ask first. For a reference reel use `studio gemini ref <url>` instead. If unlocked, run it with its own venv: `%USERPROFILE%\.claude\skills\reel\.venv\Scripts\python.exe`, never the studio venv |

Any helper output that ends up in a reel still goes through approval (§1.5), QC (§1.7) and the content review.

## 5. This PC

i7-6600U (2 cores / 4 threads), 16 GB RAM, no NVIDIA GPU → whisper on CPU int8, no local vision model; frames are checked by Claude directly (plus optional Gemini, §1.2). `gemini shots` ≈ 2-4 min for 40 s of footage (proxy encode + upload + answer). Measured 2026-11-27: analyze ≈ 4 min for 37 s of 4K/3K footage, transcribe ≈ 6x realtime (85 s for 15 s), render ≈ 2 min for a 15-17 s reel. Tell the user before long jobs and run them in the background. Keep ≥40 GB free on C:. Never `pip install` another tool's requirements into `.venv` (it broke `cv2` once): helpers get their own venv.

## 6. Troubleshooting

- `doctor` FAIL → re-run `setup\install-windows.ps1` (safe to re-run) and read `setup\install.log`.
- "plan is not approved" → that's the gate working; get the user's yes first.
- "Sync guard" error → a segment ran past the end of its clip: shorten it or move `start` earlier in plan.json.
- Captions in the wrong order → text bypassed `line_text()`, or a style has Spacing > 0.
- Install log of the first Windows setup: `docs\setup-log.md`.
