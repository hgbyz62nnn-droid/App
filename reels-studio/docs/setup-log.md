# Setup log: first Windows run (2026-11-27)

PC: Windows 11 Pro 22000, i7-6600U (2 cores / 4 threads), 15.9 GB RAM, AMD R7 M360 + Intel HD 520 (no NVIDIA), 72 GB free on C:, Windows PowerShell 5.1.
Raw output kept next to the scripts: `setup\run1.txt`, `setup\run2.txt`, `setup\skills_run1.txt`, `setup\skills_run2.txt`, `setup\install.log` (transcript), `setup\verify.json`.

## Getting the code
- `git` was not installed, so branch `claude/dazzling-hypatia-37n22l` was downloaded as a GitHub zip and `reels-studio\` copied to `C:\reels-studio`. git is now installed (step 2), so later updates can use `git clone`/`git pull`.

## install-windows.ps1: 2 runs, PASS

| step | result | notes / fixes |
|---|---|---|
| 1 hardware | OK | `docs\hardware.json`. RAM 15.9 GB < 16 → local vision model skipped (by design). |
| 2 apps | OK | Git 2.56.1 and Node.js LTS 26.13.1 installed (UAC "Yes" by the user). Python 3.12.10, FFmpeg 9.0.2, yt-dlp already there. Ollama 0.40.18 installed. **Fix:** Chrome (and Python) were reinstalled even when present because the check had no command to look for → `Winget-Install` got a third `$path` argument and skips when the file exists (the user answered No to the useless Chrome UAC prompt). |
| 3 python | OK | `.venv` with all pinned packages; opencv-python removed, opencv-contrib kept. |
| 4 fonts | **FAIL → fixed** | `Cairo[slnt,wght].ttf`: PowerShell treats `[..]` as a wildcard in `-OutFile`/`Test-Path`/`Copy-Item` ("did not resolve to a file"). Now saved as `Cairo-Variable.ttf`, URL-encoded download, `-LiteralPath` everywhere. 10 fonts installed. |
| 5 models | OK | faster-whisper large-v3 (CPU int8) was already in the HF cache. No Ollama model (RAM). |
| 6 Resolve | skipped | `Blackmagic.DaVinciResolve` is not on winget → manual download only, optional (the pipeline doesn't need it). |
| 7 verify | **all OK** | git, node 26, python 3.12, ffmpeg + filters, chrome, yt-dlp, ollama, python libs, auto-editor, fonts, CPU mode. |

## install-skills.ps1: 2 runs, PASS

Run 1 exit 0: HyperFrames (9 skills), Remotion, reel-editor, arabic-video-editor, claude-video (watch), reels-editor, motion-graphics (6 skills), claude-reel, MakeMyClip editor, kinetic-typography. **openchatcut not installed** (vetting decision).

**Problem found after run 1:** step 9 installed claude-reel's `requirements.txt` into the studio `.venv`. It pulls `opencv-python-headless`, which took over the `cv2` module → `studio analyze` crashed (`cv2.saliency` has no `StaticSaliencyFineGrained_create`). It also added torch, google-genai, shazamio. And it was pointless: claude-reel's SKILL.md runs plain `python`, not the studio venv.
**Fix:** claude-reel gets its own venv `%USERPROFILE%\.claude\skills\reel\.venv`; its packages were removed from the studio venv and opencv-contrib reinstalled (onnxruntime kept, faster-whisper needs it).
Added step 12: copies our `skills\nafe3-reels` to `%USERPROFILE%\.claude\skills\nafe3-reels`.
Run 2 exit 0, every step OK, studio `cv2` still correct afterwards.

## Fixes in the studio code found while testing (Step 4)

| problem | fix |
|---|---|
| `render.py`, `qc.py`, `doctor.py`, `__main__.py` did not exist (plan.py referred to them) | written; CLI `python -m studio ...` |
| plan 11.4 s instead of 15 s: transition overlaps not counted | `plan.py` counts the average overlap when choosing the number of shots |
| xfade failed: "timebase do not match" | `fps` resets the timebase → `settb=AVTB` after fps and after every concat/xfade |
| style "dissolve" rendered as xfade's noisy pixel dissolve | mapped to xfade `fade` (soft crossfade) |
| dissolve between two moments of the same take looked like a glitch | same clip → hard cut |
| faster-whisper crashed: `av.open() got an unexpected keyword argument 'metadata_errors'` (PyAV 19) | studio decodes to WAV with ffmpeg and passes samples (soundfile), PyAV not used |
| punctuation invisible on the clean-minimal white box | punctuation run colour = base colour nudged by 1 (still splits the bidi run) |
| caption box drawn per colour run (notches) | BorderStyle 4 (one box per line), stroke in box colour |
| D-Log detector flagged a normal DJI selfie clip | not changed (heuristic); the plan notes it and the skill tells Claude to confirm / `--dlog off` |

Paid APIs: no keys in the environment; fal.run / Gemini scripts untouched and locked.
