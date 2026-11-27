# مراجعة أمان الـ Skills (Step 2)

اتراجعت يوم 2026-11-27. لكل repo: قريت الـ README والسكريبتات والـ hooks، وراجعت الترخيص، والـ security grade في [awesome-claude-video-skills](https://github.com/zhuyansen/awesome-claude-video-skills) (البيانات بتاريخ 2026-11-26). وكمان دوّرت في الكود على الحاجات الخطرة: `curl | sh`، و`eval`/`exec`، والـ base64، وقراية مفاتيح SSH والـ credentials، والـ webhooks، وسكريبتات التسطيب.

> الـ commit اللي اتراجع موجود جنب كل repo. لو عملت update بعد كده، الكود الجديد ماتراجعش.

| # | Repo | الترخيص | الـ grade | القرار | ملاحظات |
|---|---|---|---|---|---|
| 1 | heygen-com/hyperframes @8a6e87f | Apache-2.0 | safe (90k⭐) | ✅ يتسطّب | المحرك الأساسي. من HeyGen. |
| 2 | remotion-dev/claude-code-plugin @f96c742 | ترخيص Remotion | مش موجود (لكن `remotion-dev/skills` safe) | ✅ يتسطّب | من Remotion الرسمي. **الترخيص:** مجاني للأفراد والشركات لحد 3 موظفين، حتى للاستخدام التجاري. لو بقيت شركة أكبر من كده، هتحتاج Company License. |
| 3 | Mereyani/claude-reel-editor @494036d | MIT | مش موجود | ✅ يتسطّب | 16 ملف بس. مفيش اتصال بأي سيرفر برّه. الـ preflight بيفحص الأدوات بس. |
| 4 | 7mxd/arabic-video-editor @255567a | MIT | مش موجود | ✅ يتسطّب، مع **قفل ميزتين** | فيه `exec()` بيعيد استخدام كود توليد SFX من نفس الـ repo، و base64 لقالب CapCut من غير أي روابط، وده كله سليم. الـ setup بيتأكد من الـ checksum قبل ما يشغّل أي ملف بينزّله. ⚠️ `17_gen_scenes.py` و`21_avatar_scene.py` بيبعتوا لـ **fal.run، ودي API مدفوعة**، فمش هنستخدمهم من غير ما أسألك. |
| 5 | bradautomates/claude-video @03ceb42 | MIT | مش موجود | ✅ يتسطّب، على المحرك **local** بس | فيه SessionStart hook بيفحص الـ Python بس، وبيطبع سطر لو فيه حاجة ناقصة. محرك Gemini محتاج `GEMINI_API_KEY` وحساب Google، فمش هنفعّله من غير إذنك. |
| 6 | openchatcut music-intelligence | AGPL-3.0 | OpenChatCut: safe | ❌ **مش هيتسطّب** | ده مش skill لوحده. هو ملف تعليمات بيستخدم أدوات جوه تطبيق OpenChatCut (`analyze_music` وغيرها)، فبرّه التطبيق مش هيعمل حاجة. وأمر التسطيب بيستخدم `@skills-hub-ai/cli`، وده CLI من طرف تالت (tinh2/skills-hub) مش من OpenChatCut. **البديل:** تقطيع على الـ beat محليًا بـ librosa جوه `nafe3-reels`. |
| 7 | andrebrito16/skill-reels-editor @de35ba5 | MIT | مش موجود | ✅ يتسطّب | الـ install.sh بينسخ للـ `~/.claude/skills` بس. مفيش اتصال بأي سيرفر برّه. |
| 8 | Barty-Bart/motion-graphics @3d83d98 | MIT (القائمة بتقول NOASSERTION، بس فيه ملف LICENSE MIT) | safe (1.5k⭐) | ✅ يتسطّب | بينزّل SAM2 من HuggingFace وPlaywright Chromium أول مرة يشتغل. |
| 9 | Murtadha-Najem/claude-reel @cbaedcd | MIT | مش موجود | ⚠️ **يتسطّب بس مش هيشتغل من غير مفتاح** | تحليل الكلام بيعتمد على **Gemini API**، ومحتاج مفتاح وحساب Google. بينزّل موديل PANNs من zenodo. هسألك قبل ما نفعّله. |
| 10 | MakeMyClip/editor @e090b42 | MIT | safe | ✅ يتسطّب | كل الـ spawn بـ args array ومن غير shell. |
| 11 | iart-ai/kinetic-typography-skills @2b79c81 | MIT | safe | ✅ يتسطّب | 13 ملف، كلهم تعليمات وسكريبتات ffprobe. |

## إضافة بعد أول تسطيب على الجهاز (2026-11-27)

- **claude-reel (رقم 9):** اكتشفنا حاجتين:
  - الـ requirements بتاعته بتسطّب `opencv-python-headless`، وده كان بيبوّظ الـ `cv2` بتاع الاستوديو. عشان كده بقى ليه **venv لوحده** في `%USERPROFILE%\.claude\skills\reel\.venv`، وماينفعش يتسطّب في `.venv` بتاع الاستوديو.
  - بيستخدم مكتبة **`shazamio`**، ودي مكتبة مش رسمية بتبعت **حتت صوت من الفيديو لسيرفرات Shazam** عشان تعرف اسم الأغنية. معنى كده إن فيه صوت بيطلع برّه الجهاز. ده سبب زيادة إنه يفضل مقفول لحد ما توافق.
- **openchatcut:** ماتسطّبش، زي القرار.
- **fal.run و Gemini:** مقفولين، ومفيش أي مفتاح API متسجّل على الجهاز.

## تحديث 2026-11-27: Gemini اتفعّل لتحليل الفيديو بس

- إنت حطّيت `GEMINI_API_KEY` وطلبت إنه يشتغل في **تحليل الفيديو بس وعلى الخطة المجانية**: الريلز المرجعية واختيار أحسن اللقطات.
- **اللي اتعمل:** `studio\gemini.py`، وهو standard library بس، يعني ماتسطّبش أي مكتبة جديدة في الـ venv. وفيه أمرين:
  - `gemini shots`: بيقيّم اللقطات.
  - `gemini ref`: بيحلّل الريل المرجعي.
- **الحمايات:**
  - موديلات Flash بس، وده متعمل في الكود نفسه.
  - مفيش توليد أي حاجة.
  - اللي بيترفع نسخة 480p بس، وبتتمسح من عند Google بعد الإجابة.
  - الحد الأقصى 40 طلب في اليوم.
  - الكليبات اللي بتبيّن مكان السكن من بره بتتشال بـ `--skip`.
- **claude-video (watch):** محرك Gemini بتاعه بقى مسموح للريلز المرجعية.
- **claude-reel:** **لسه مقفول**، لأنه بيستخدم Gemini لكتابة الكلام وبيبعت صوت لـ Shazam، وده برّه اللي إنت وافقت عليه.
- **fal.run وباقي الـ APIs المدفوعة:** لسه مقفولين.

## اقتراحات أحدث أو أقوى من القائمة (كلهم safe)

- **kurbaitaev/ghost-editor** (MIT, 788⭐): بياخد talking-head خام ويطلّع reel جاهز. ينفع للريلز اللي بتتكلم فيها.
- **nexu-io/openmotion** (Apache-2.0, 16k⭐): بيحوّل reference video لمشروع تقدر تعدّله. ينفع لـ "اعمل زي الريل ده".
- **0xpratzyy/subtle** (NOASSERTION ⚠️، يعني الترخيص مش واضح، 157⭐): captions متحركة و26 ستايل. **مش هسطّبه** غير لو الترخيص اتوضّح.
- **iart-ai/tiktok-video-skills** (MIT): من نفس صاحب رقم 11، ومخصوص للريلز والتيك توك.

دول مش هيتسطّبوا أوتوماتيك. قولّي لو عايز أي واحد منهم، وأنا أراجع الكود بتاعه الأول.
