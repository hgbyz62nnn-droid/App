# Lessons (one line each: what went wrong → the fix). Claude reads this before every plan.

- 2026-11-27 Style "dissolve" came out as a noisy pixel effect → render maps it to xfade `fade`.
- 2026-11-27 Dissolve between two moments of the same take looked like a glitch → same clip = hard cut.
- 2026-11-27 Arabic punctuation invisible on the white caption box → punctuation colour = base colour ±1.
- 2026-11-27 Whisper heard "بادانج بادانج" as «شاط يسمو بدنج بدنج» → place names always checked against GPS/signs and fixed in transcript.json before the plan.
- 2026-11-27 A normal DJI selfie clip was flagged as D-Log → always look at the contact sheet; pass `--dlog off` when the colours look normal.
- 2026-11-27 claude-reel's pip install broke the studio's cv2 → helpers never share `.venv`.
- 2026-11-27 Gemini flagged the creator's own fitted shirt as revealing → prompt says the person talking to camera is the creator; only shirtless/bare thighs count.
- 2026-11-27 One Gemini flag dropped a whole take that had 2.3 s of clean footage → plan trims the shot to its clean part instead.
- 2026-11-27 gemini-3.7-flash answered 503 "high demand" all day → default is gemini-3.6-flash, others are fallbacks.
- (Bali project) Letter spacing > 0 breaks Arabic joining; colour runs inside Arabic must go through rtl_runs().
- (Bali project) Short phone clips can run out of frames → tpad clone + sync guard (duration = edit ±0.1 s).
- (Bali project) Background swimmers / plates / the area where the user stays slipped into wide crops → check every shot at full width before the final render.
