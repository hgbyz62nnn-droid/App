# CLAUDE.md: reels-studio rules (from the owner, follow every time)

MISSION
Make 1–2 world-class travel Reels from my footage. This is my FIRST post, so it must be good enough to trend: perfect audio, sharp editing, smooth transitions, consistent color, and zero boring seconds. A viewer must never want to scroll away. Do not hand me anything until it is genuinely excellent.

First, save this whole message as CLAUDE.md in C:\reels-studio so you follow these rules every time. Then run the pipeline below step by step.

WHO I AM / CONTENT

* Short travel vlogs: my trip Bali/Indonesia → Malaysia, what I did, coming back.
* My face appears very little: POV, hands, back shots, walking, landscapes, food, transport, text and voiceover instead of talking to camera. Use MediaPipe to detect faces and keep them small, cropped out or blurred unless I say otherwise.
* Music is allowed, but NEVER songs with profanity or explicit lyrics. Prefer instrumental or "clean" versions. Before using any track, transcribe it with Whisper and reject it if it has any bad word.

FOOTAGE

* My footage is split between G:\My Drive\Reels and C:\reels-studio\raw. Treat both as ONE pool.
* First copy everything needed from both into C:\reels-studio\work, ordered by recording date from metadata. Edit only from that folder (Drive files may be online-only).

STEP 0 – SET UP THE TOOLKIT (install whatever is missing)

* ffmpeg (with vidstab), yt-dlp, Python: faster-whisper large-v3 (see HARDWARE RULES; was: openai-whisper large), PySceneDetect, librosa, mediapipe, opencv-python.
* Node + Remotion for animated captions, zooms, speed ramps and transitions.
* Download a free, copyright-safe library into C:\reels-studio\assets: whoosh/riser/impact/click sound effects (Pixabay), cinematic LUTs (.cube), and TikTok-style fonts (Arabic + English, e.g. Montserrat, Cairo, Bebas Neue from Google Fonts).
* Gemini API: I will put my key in C:\reels-studio.env as GEMINI_API_KEY. Use Gemini (video understanding) as the "eyes" that watch full drafts with motion and sound.

STEP 1 – FIND THE BEST REFERENCES YOURSELF

* With yt-dlp, search YouTube Shorts for queries like "Bali travel vlog", "Indonesia travel reel", "Kuala Lumpur travel shorts", "POV travel cinematic", "faceless travel vlog". Collect ~100 results, rank by views, download the top 30 into C:\reels-studio\references.
* These are for learning style only. Never reuse any of their footage or audio in my video.
* For each reference: detect cuts, save one frame per shot, measure shot lengths, transcribe speech, and note the hook in the first 2 seconds, text style, transitions, color grade, pacing and music mood. Also send a few top ones to Gemini for analysis.
* Write STYLE.md: average shot length, hook patterns, best transitions, caption style, color look, audio structure, what makes them addictive.

STEP 2 – UNDERSTAND MY FOOTAGE

* Scan every clip: frames every second, scene detection, Whisper transcript (Egyptian Arabic + English), motion/shake, quality score.
* Write FOOTAGE.md: each clip, what is in it, best moments (with timestamps), and which are unusable (blurry, shaky, boring).

STEP 3 – IDEAS (then STOP)

* Write IDEAS.md with 10 ideas based on STYLE.md + FOOTAGE.md. For each: title, 2-second hook, story arc, shot list (faceless), on-screen text, music mood, length (aim 15–30s).
* Mark your top 3 with one line each on why they will go viral.
* STOP and wait for me to pick.

STEP 4 – CUT PLAN (then STOP)

* For the idea I pick, write a cut plan: every shot, source file, in/out seconds, effect, transition, text, sound effect. Wait for my approval.

STEP 5 – EDIT TO PRO LEVEL

* 1080x1920, 30fps (see HARDWARE RULES), crop with smart reframing (MediaPipe, never stretch), stabilize shaky clips.
* Hook in the first 1–2 seconds: the most stunning shot + bold text.
* Cut on the beat (librosa beat detection). Shots mostly 0.5–2s; no shot longer than 3s unless it is breathtaking.
* Speed ramps, punch-in zooms, whip/zoom/match-cut transitions, light motion blur, whoosh SFX synced to every transition.
* One consistent color grade (LUT) across all clips; match exposure and white balance between clips.
* Audio: clean voice (denoise), music ducked under voice, loudness normalized to about -14 LUFS, no clipping, perfect sync.
* Animated captions in the reference style, safe from the Instagram/TikTok UI areas.
* Seamless loop ending when possible, so it replays.

STEP 6 – SELF-REVIEW LOOP (mandatory)

* Render a low-res draft. Send it to Gemini and also review frames yourself. Score 1–10 on: hook, pacing, beat sync, transitions, color, audio, captions, "would I scroll away?".
* Fix the weak points and repeat until every score is 9+. Log each round in REVIEW.md.
* Only then render the final in full quality to C:\reels-studio\final and also export a CapCut/DaVinci-friendly timeline (EDL or XML) so I can tweak by hand.

RULES

* Ask me only at the STOP points. Everything else, decide yourself and keep going.
* Never use copyrighted footage from references. Never use songs with bad words.
* Keep all files organized in C:\reels-studio.

HARDWARE RULES (owner, added later; these override anything above)

* My laptop is weak (i7-6600U, 2 cores/4 threads, no NVIDIA GPU). Use **faster-whisper large-v3** (CPU, int8) everywhere, including music lyric checks. Never use openai-whisper.
* Always export at **30fps**, never 60.
* Keep renders efficient: work at low resolution until the final render, render each shot once and reuse it, and do the final full-quality render only once, after the review loop passes.
* Delete the downloaded reference videos after STYLE.md is done. Never upload them anywhere.

---

## Notes for the session that runs this (added by the cloud session)

- **Already in this folder:** `setup/` (Windows install scripts), `docs/skills-vetting.md` (security review of community skills: skip openchatcut), `styles/` (4 base styles), and `studio/` (partly built Python pipeline: analyze, transcribe, audio/beats/SFX, plan). Reuse and finish it rather than starting over. Render, captions, inspect, export and learn-style are not built yet.
- **Gemini:** the owner explicitly approved Gemini as the reviewer, using the key in `C:\reels-studio\.env`. Never print, log or commit the key. Add `.env` to `.gitignore`.
- **Only legal, free sources:** SFX from Pixabay, LUTs that are free to use commercially (keep each one's license in `assets/LICENSES.md`), and fonts from Google Fonts (OFL).
- **References from YouTube:** keep the downloads private, use them only for analysis, never commit them, and delete them after STYLE.md is written.
