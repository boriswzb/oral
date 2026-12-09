# 启动 OpenPronounce（发音打分）—— 浏览器打开 http://127.0.0.1:8771
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:PATH = "$root\tools\ffmpeg\bin;$env:PATH"
$env:HF_HOME = "$root\models\hf"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'
$env:PYTHONIOENCODING = 'utf-8'

Set-Location "$root\vendor\OpenPronounce"
Write-Host "OpenPronounce -> http://127.0.0.1:8771" -ForegroundColor Cyan
& "$root\venvs\openpronounce\Scripts\python.exe" -m uvicorn server:app --host 127.0.0.1 --port 8771
