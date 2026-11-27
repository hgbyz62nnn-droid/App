<#
  install-windows.ps1 — Step 1 of the reels studio: checks the PC, then installs and verifies the tools.
  Safe to re-run: anything already installed is skipped. Free/open-source only; nothing here needs an account.

  Run from the studio folder (no admin needed for most steps; winget may show a UAC prompt for some apps):
      powershell -ExecutionPolicy Bypass -File .\setup\install-windows.ps1
#>
param(
    [switch]$SkipModels,     # skip the big downloads (whisper large-v3 ~3GB, Ollama vision model)
    [switch]$SkipResolve
)

$ErrorActionPreference = "Stop"
$Studio = Split-Path -Parent $PSScriptRoot
$Log = Join-Path $PSScriptRoot "install.log"
Start-Transcript -Path $Log -Append | Out-Null
$results = [ordered]@{}

function Step($t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }
function Ok($k, $v) { $results[$k] = "OK   $v"; Write-Host "  OK   $k  $v" -ForegroundColor Green }
function Bad($k, $v) { $results[$k] = "FAIL $v"; Write-Host "  FAIL $k  $v" -ForegroundColor Yellow }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Winget-Install($id, $cmd, $path) {
    if ($cmd -and (Has $cmd)) { Write-Host "  - $id already installed"; return }
    if ($path -and (Test-Path $path)) { Write-Host "  - $id already installed"; return }
    Write-Host "  - installing $id ..."
    winget install --id $id -e --silent --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Host
    Refresh-Path
}

# ---------------------------------------------------------------- 1. hardware
Step "1. Hardware"
$os = Get-CimInstance Win32_OperatingSystem
$cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1)
$ramGB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
$drive = (Get-Item $Studio).PSDrive
$freeGB = [math]::Round((Get-PSDrive $drive.Name).Free / 1GB, 0)
$gpus = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })
$vramGB = 0; $nvidia = $false
if (Has "nvidia-smi") {
    $nvidia = $true
    $vramMB = (nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | Select-Object -First 1).Trim()
    $vramGB = [math]::Round([double]$vramMB / 1024, 1)
}
$hw = [ordered]@{
    os = "$($os.Caption) $($os.Version)"; cpu = $cpu.Name.Trim(); cores = $cpu.NumberOfLogicalProcessors
    ram_gb = $ramGB; free_disk_gb = $freeGB; gpus = $gpus; nvidia = $nvidia; vram_gb = $vramGB
}
$hw | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $Studio "docs\hardware.json")
$hw.GetEnumerator() | ForEach-Object { Write-Host ("  {0,-13} {1}" -f $_.Key, ($_.Value -join ", ")) }
if ($freeGB -lt 40) { Write-Host "  ! less than 40GB free; models + renders need room" -ForegroundColor Yellow }

# ---------------------------------------------------------------- 2. apps (winget)
Step "2. Apps"
if (-not (Has "winget")) { throw "winget not found. Install 'App Installer' from the Microsoft Store, then re-run." }
Winget-Install "Git.Git" "git"
Winget-Install "OpenJS.NodeJS.LTS" "node"
$py312 = $null; try { $py312 = (& py -3.12 -c "import sys; print(sys.executable)" 2>$null) } catch {}
Winget-Install "Python.Python.3.12" $null $py312   # skipped when the py launcher already finds 3.12
Winget-Install "Gyan.FFmpeg" "ffmpeg"          # full build (libass, x265, zimg, ...)
# Chrome: skipped when already installed (re-running the MSI asked for admin rights for nothing)
Winget-Install "Google.Chrome" $null "C:\Program Files\Google\Chrome\Application\chrome.exe"
Winget-Install "yt-dlp.yt-dlp" "yt-dlp"
Winget-Install "Ollama.Ollama" "ollama"
Refresh-Path

# ---------------------------------------------------------------- 3. python venv
Step "3. Python packages"
$venv = Join-Path $Studio ".venv"
$py = Join-Path $venv "Scripts\python.exe"
if (-not (Test-Path $py)) { py -3.12 -m venv $venv }
& $py -m pip install -q --upgrade pip
& $py -m pip install -q -r (Join-Path $PSScriptRoot "requirements.txt")
& $py -m pip uninstall -y -q opencv-python 2>$null
& $py -m pip install -q --force-reinstall --no-deps (Select-String -Path (Join-Path $PSScriptRoot "requirements.txt") -Pattern '^opencv-contrib-python==').Line
if ($nvidia) {
    # faster-whisper (CTranslate2 4.x) needs CUDA 12 cuBLAS + cuDNN 9 on Windows
    & $py -m pip install -q "nvidia-cublas-cu12" "nvidia-cudnn-cu12==9.*"
}

# ---------------------------------------------------------------- 4. fonts
Step "4. Arabic fonts"
$fontDir = Join-Path $env:LOCALAPPDATA "Microsoft\Windows\Fonts"
New-Item -ItemType Directory -Force $fontDir | Out-Null
$base = "https://raw.githubusercontent.com/google/fonts/main/ofl"
$fonts = @("cairo/Cairo[slnt,wght].ttf") +
    (@("Regular", "Medium", "Bold", "ExtraBold", "Black") | ForEach-Object { "tajawal/Tajawal-$_.ttf" }) +
    (@("Regular", "Medium", "SemiBold", "Bold") | ForEach-Object { "ibmplexsansarabic/IBMPlexSansArabic-$_.ttf" })
$assetFonts = Join-Path $Studio "assets\fonts"
New-Item -ItemType Directory -Force $assetFonts | Out-Null
foreach ($f in $fonts) {
    # "Cairo[slnt,wght].ttf": PowerShell treats [..] as a wildcard in -OutFile/Test-Path/Copy-Item, so the
    # local copy gets a plain name and every path call is literal.
    $name = (Split-Path $f -Leaf) -replace '\[.*\]', '-Variable'
    $dst = Join-Path $fontDir $name
    if (-not (Test-Path -LiteralPath $dst)) {
        $url = "$base/" + ($f -replace '\[', '%5B' -replace '\]', '%5D' -replace ',', '%2C')
        $tmp = Join-Path $env:TEMP $name
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $tmp
        Move-Item -LiteralPath $tmp -Destination $dst -Force
        New-ItemProperty -Path "HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Fonts" `
            -Name ([IO.Path]::GetFileNameWithoutExtension($name) + " (TrueType)") -Value $dst -PropertyType String -Force | Out-Null
    }
    Copy-Item -LiteralPath $dst -Destination $assetFonts -Force    # renderers (ffmpeg/libass, HyperFrames) read them from here too
}

# ---------------------------------------------------------------- 5. models
if (-not $SkipModels) {
    Step "5. Models"
    $device = if ($nvidia) { "cuda" } else { "cpu" }
    $ctype = if ($nvidia) { "float16" } else { "int8" }
    Write-Host "  - faster-whisper large-v3 on $device ($ctype), ~3GB download ..."
    & $py -c "from faster_whisper import WhisperModel; WhisperModel('large-v3', device='$device', compute_type='$ctype'); print('whisper ready')"

    # Vision model sized to the hardware; skipped on weak machines.
    $vision = if ($vramGB -ge 8) { "qwen2.5vl:7b" } elseif ($vramGB -ge 4 -or $ramGB -ge 16) { "qwen2.5vl:3b" } else { $null }
    if ($vision) {
        Write-Host "  - ollama pull $vision ..."
        ollama pull $vision
        Set-Content -Encoding UTF8 (Join-Path $Studio "docs\vision-model.txt") $vision
    } else { Write-Host "  - skipping the local vision model (not enough RAM/VRAM); frames will be checked by Claude directly" }
}

# ---------------------------------------------------------------- 6. DaVinci Resolve (free)
if (-not $SkipResolve) {
    Step "6. DaVinci Resolve"
    $resolve = Test-Path "C:\Program Files\Blackmagic Design\DaVinci Resolve\Resolve.exe"
    if (-not $resolve) {
        winget install --id Blackmagic.DaVinciResolve -e --silent --accept-package-agreements --accept-source-agreements 2>$null | Out-Host
        $resolve = Test-Path "C:\Program Files\Blackmagic Design\DaVinci Resolve\Resolve.exe"
    }
    if (-not $resolve) {
        Write-Host "  Resolve is not on winget for this PC. Download the FREE version (not Studio) manually:" -ForegroundColor Yellow
        Write-Host "  https://www.blackmagicdesign.com/products/davinciresolve  -> 'Free Download Now' -> DaVinci Resolve (free)"
        Write-Host "  The form asks for a name/email; you can skip registration with 'Download only' at the bottom."
    }
}

# ---------------------------------------------------------------- 7. verify
Step "7. Verify"
function Try-Version($k, [scriptblock]$b) { try { Ok $k ((& $b) | Select-Object -First 1) } catch { Bad $k $_.Exception.Message } }
Try-Version "git" { git --version }
Try-Version "node" { $v = node --version; if ([int]($v.TrimStart('v').Split('.')[0]) -lt 22) { throw "need 22+, have $v" }; $v }
Try-Version "python" { & $py --version }
Try-Version "ffmpeg" { (ffmpeg -hide_banner -version)[0] }
Try-Version "ffmpeg filters" {
    $f = ffmpeg -hide_banner -filters 2>$null | Out-String
    $miss = @("ass", "subtitles", "loudnorm", "zscale", "lut3d", "vidstabdetect", "sidechaincompress") | Where-Object { $f -notmatch "\s$_\s" }
    if ($miss) { throw "missing: $($miss -join ', ')" }; "ass subtitles loudnorm zscale lut3d vidstab sidechain"
}
Try-Version "chrome" { if (Test-Path "C:\Program Files\Google\Chrome\Application\chrome.exe") { "installed" } else { throw "not found" } }
Try-Version "yt-dlp" { yt-dlp --version }
Try-Version "ollama" { ollama --version }
Try-Version "python libs" { & $py -c "import faster_whisper, librosa, scenedetect, cv2, mediapipe; print('faster-whisper', faster_whisper.__version__, '| cv2', cv2.__version__, '| mediapipe', mediapipe.__version__)" }
Try-Version "auto-editor" { & (Join-Path $venv "Scripts\auto-editor.exe") --version }
Try-Version "fonts" { $n = (Get-ChildItem $assetFonts -Filter *.ttf).Count; if ($n -lt 10) { throw "only $n" }; "$n files (Cairo, Tajawal, IBM Plex Sans Arabic)" }
Try-Version "whisper gpu" { if ($nvidia) { & $py -c "import ctranslate2; print('CUDA devices:', ctranslate2.get_cuda_device_count())" } else { "CPU mode (no NVIDIA GPU)" } }

Step "Summary"
$results.GetEnumerator() | ForEach-Object { Write-Host ("  {0,-15} {1}" -f $_.Key, $_.Value) }
$results | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $PSScriptRoot "verify.json")
Stop-Transcript | Out-Null
if ($results.Values -match '^FAIL') { Write-Host "`nSome checks failed - send Claude setup\install.log" -ForegroundColor Yellow; exit 1 }
Write-Host "`nStep 1 done." -ForegroundColor Green
