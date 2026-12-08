# One-shot Windows bootstrap for Voicer (clones deps, syncs CUDA worker, builds C++ & UI, verifies Voice Bank)
param(
    [switch]$Launch
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Ensure-Repo([string]$Url, [string]$Dest) {
    if (-not (Test-Path $Dest)) {
        Write-Host "Cloning $Url -> $Dest..."
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Dest) | Out-Null
        git -c http.sslBackend=openssl clone --depth 1 $Url $Dest
        if ($LASTEXITCODE -ne 0) { throw "Failed cloning $Url" }
    }
}

Write-Host "=== 1/5 Cloning open-source runtime dependencies ==="
Ensure-Repo "https://github.com/Plachtaa/seed-vc.git" "worker/vendor/seed-vc"
Ensure-Repo "https://github.com/resemble-ai/chatterbox.git" "worker/vendor/chatterbox"
Ensure-Repo "https://github.com/mackron/miniaudio.git" "audio-engine/third_party/miniaudio"
Ensure-Repo "https://github.com/breakfastquay/rubberband.git" "audio-engine/third_party/rubberband"
Ensure-Repo "https://github.com/nlohmann/json.git" "audio-engine/third_party/json"

Write-Host "=== 2/5 Provisioning Python 3.12 CUDA worker ==="
uv --project worker sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed" }
$VenvPy = "worker/.venv/Scripts/python.exe"
uv pip install --python $VenvPy --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0 torchvision==0.26.0 torchaudio==2.11.0
if ($LASTEXITCODE -ne 0) { throw "PyTorch cu128 install failed" }
uv pip install --python $VenvPy truststore descript-audiotools
uv pip install --python $VenvPy --no-deps chatterbox-tts==0.1.7 descript-audio-codec==1.0.0

Write-Host "=== 3/5 Building C++ Audio Host (voicer-audio.exe) ==="
$CmakeExe = (Get-Command cmake -ErrorAction SilentlyContinue).Source
if (-not $CmakeExe) {
    $VsCmake = "C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"
    if (Test-Path $VsCmake) { $CmakeExe = $VsCmake }
}
if (-not $CmakeExe) { throw "CMake not found on PATH or Visual Studio 2022 default directory" }
& $CmakeExe -S audio-engine -B audio-engine/build
if ($LASTEXITCODE -ne 0) { throw "CMake configure failed" }
& $CmakeExe --build audio-engine/build --config Release
if ($LASTEXITCODE -ne 0) { throw "CMake build failed" }

Write-Host "=== 4/5 Installing & building Electron + React UI ==="
Set-Location ui
npm install
if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
if (-not (Test-Path "node_modules/electron/dist/electron.exe")) {
    node node_modules/esbuild/install.js
    node node_modules/electron/install.js
}
npm run build
if ($LASTEXITCODE -ne 0) { throw "UI build failed" }
Set-Location $Root

Write-Host "=== 5/5 Verifying built-in Voice Bank ==="
$env:PYTHONPATH = Join-Path $Root "worker"
uv --project worker run python -c "from src.voice_bank import VoiceBankRegistry; voices = VoiceBankRegistry().list_voices(); assert len(voices) > 0, 'No voices found in voice-bank/'; print(f'Verified {len(voices)} Voice Bank personas.')"
if ($LASTEXITCODE -ne 0) { throw "Voice Bank verification failed" }

Write-Host "`nVoicer Studio is ready! Launch anytime with: npm --prefix ui run start"
if ($Launch) {
    npm --prefix ui run start
}
