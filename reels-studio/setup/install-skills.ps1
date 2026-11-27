<#
  install-skills.ps1 — Step 2: installs ONLY the skills that passed the review in docs\skills-vetting.md.
  Not installed: openchatcut music-intelligence (only works inside the OpenChatCut app; the installer is a third-party CLI).
  Paid / account features stay off: 7mxd fal.run scenes/avatars, claude-video's Gemini engine, claude-reel's Gemini speech.

  Run from the studio folder after install-windows.ps1:
      powershell -ExecutionPolicy Bypass -File .\setup\install-skills.ps1
#>
$ErrorActionPreference = "Continue"
$Studio = Split-Path -Parent $PSScriptRoot
Set-Location $Studio
if (-not (Get-Command claude -ErrorAction SilentlyContinue)) { throw "Claude Code CLI ('claude') not found in PATH." }
if (-not (Get-Command npx -ErrorAction SilentlyContinue)) { throw "npx not found - run install-windows.ps1 first." }
$failed = @()
function Run($label, [scriptblock]$b) {
    Write-Host "`n--- $label" -ForegroundColor Cyan
    & $b
    if ($LASTEXITCODE -ne 0) { $script:failed += $label; Write-Host "    failed (exit $LASTEXITCODE)" -ForegroundColor Yellow }
}

Run "1 HyperFrames"          { npx -y skills add heygen-com/hyperframes -g -y -a claude-code }
Run "1b HyperFrames chrome"  { npx -y hyperframes browser ensure }
Run "2 Remotion (market)"    { claude plugin marketplace add remotion-dev/claude-code-plugin }
Run "2 Remotion (install)"   { claude plugin install remotion@remotion }
Run "3 claude-reel-editor"   { claude plugin marketplace add Mereyani/claude-reel-editor; claude plugin install reel-editor@claude-reel-editor }
Run "4 arabic-video-editor"  { claude plugin marketplace add 7mxd/arabic-video-editor; claude plugin install arabic-video-editor@7mxd-plugins }
Run "5 claude-video (watch)" { claude plugin marketplace add bradautomates/claude-video; claude plugin install watch@claude-video }
Run "7 skill-reels-editor"   { npx -y skills add andrebrito16/skill-reels-editor -g -y -a claude-code }
Run "8 motion-graphics"      { npx -y skills add Barty-Bart/motion-graphics -g -y -a claude-code }
Run "9 claude-reel"          {
    $dst = Join-Path $env:USERPROFILE ".claude\skills\reel"
    if (-not (Test-Path $dst)) { git clone --depth 1 https://github.com/Murtadha-Najem/claude-reel $dst }
    # Own venv: its requirements pull opencv-python-headless, which takes over the cv2 module of the studio venv
    # (opencv-contrib, needed for saliency) and breaks `studio analyze`. Never install it into .venv.
    $rv = Join-Path $dst ".venv"
    if (-not (Test-Path (Join-Path $rv "Scripts\python.exe"))) { py -3.12 -m venv $rv }
    & (Join-Path $rv "Scripts\python.exe") -m pip install -q -r (Join-Path $dst "requirements.txt")
}
Run "10 MakeMyClip editor"   { npx -y skills add MakeMyClip/editor -g -y -a claude-code }
Run "11 kinetic-typography"  { npx -y skills add iart-ai/kinetic-typography-skills -g -y -a claude-code }
Run "12 nafe3-reels (master)" {
    # our own skill, kept in this repo: copied (not linked) so the studio folder can move without breaking it
    $dst = Join-Path $env:USERPROFILE ".claude\skills\nafe3-reels"
    New-Item -ItemType Directory -Force $dst | Out-Null
    Copy-Item (Join-Path $Studio "skills\nafe3-reels\*") $dst -Recurse -Force
    $global:LASTEXITCODE = [int](-not (Test-Path (Join-Path $dst "SKILL.md")))
}

Write-Host "`n--- installed plugins" -ForegroundColor Cyan
claude plugin list
if ($failed) { Write-Host "`nFailed: $($failed -join ', ')  - send Claude this output." -ForegroundColor Yellow; exit 1 }
Write-Host "`nStep 2 done. Restart Claude Code so the new skills load." -ForegroundColor Green
