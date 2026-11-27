# reels-studio

استوديو مونتاج ريلز 9:16 بـ Claude Code. كل الأدوات مجانية ومفتوحة المصدر.

| المرحلة | الحالة |
|---|---|
| Step 1: تسطيب الأدوات | `setup/install-windows.ps1` جاهز، ولازم يشتغل على جهازك |
| Step 2: الـ skills | اتراجعوا كلهم، والتفاصيل في `docs/skills-vetting.md`. السكريبت: `setup/install-skills.ps1` |
| Step 3: `nafe3-reels` | لسه |
| Step 4: تجربة + دليل | لسه |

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
