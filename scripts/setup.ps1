# One-shot setup for Windows: python venv, dependencies, piper voice, model warm-up.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== 1/5 python =="
$py = "python"
try { & $py --version } catch { throw "python not found in PATH" }

Write-Host "== 2/5 virtualenv =="
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $py -m venv .venv
}
$vpy = Join-Path $root ".venv\Scripts\python.exe"

Write-Host "== 3/5 dependencies =="
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r requirements.txt

Write-Host "== 4/5 .env =="
if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "!! .env created - put your DEEPSEEK_API_KEY in it"
}

Write-Host "== 5/5 piper voice (offline TTS) =="
$model = "models\piper\en_US-lessac-medium.onnx"
if (-not (Test-Path $model)) {
    New-Item -ItemType Directory -Force -Path "models\piper" | Out-Null
    & $vpy -m piper_tts.download_voices en_US-lessac-medium --download-dir (Join-Path $root "models\piper")
}

Write-Host "== warm-up: whisper (downloads ~480 MB on first run) =="
& $vpy -c "from app import asr; asr.warmup(); print('whisper ok')"

Write-Host ""
Write-Host "done. start with:  powershell -ExecutionPolicy Bypass -File scripts\start-console.ps1"
Write-Host "ffmpeg is required for audio import and wav->mp3; put it in tools\ffmpeg\bin or on PATH."
