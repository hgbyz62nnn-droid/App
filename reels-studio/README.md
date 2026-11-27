# reels-studio

استوديو مونتاج ريلز 9:16 بـ Claude Code. كل الأدوات مجانية ومفتوحة المصدر.

| المرحلة | الحالة |
|---|---|
| Step 1: تسطيب الأدوات | ✅ اشتغل على الجهاز يوم 2026-11-27. السجل في `docs/setup-log.md` |
| Step 2: الـ skills | ✅ اتسطّبوا (من غير openchatcut). المراجعة في `docs/skills-vetting.md` |
| Step 3: `nafe3-reels` | ✅ `skills/nafe3-reels/SKILL.md` + `studio/render.py` و `qc.py` و `doctor.py` |
| Step 4: تجربة + دليل | ✅ ريلين تجربة عدّوا الـ QC. الدليل في `docs/GUIDE-ar.md` |

## التشغيل (PowerShell على جهازك)
```powershell
git clone -b claude/dazzling-hypatia-37n22l https://github.com/hgbyz62nnn-droid/App.git $env:TEMP\studio
Copy-Item -Recurse $env:TEMP\studio\reels-studio C:\reels-studio
cd C:\reels-studio
powershell -ExecutionPolicy Bypass -File .\setup\install-windows.ps1
powershell -ExecutionPolicy Bypass -File .\setup\install-skills.ps1
```

## الفولدرات
- `input/`: الكليبات الخام.
- `output/`: الريلز الجاهزة.
- `assets/`: الخطوط، والموسيقى (royalty-free بس)، والـ SFX، والـ LUTs.
- `styles/`: الستايلات.
- `references/`: ريلز بتحب ستايلها.
