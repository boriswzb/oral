# 启动口试训练台（8770）—— 浏览器打开 http://127.0.0.1:8770
param([switch]$NoBrowser)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$data = Join-Path $root 'data'
New-Item -ItemType Directory -Force -Path $data | Out-Null

if (Get-NetTCPConnection -State Listen -LocalPort 8770 -ErrorAction SilentlyContinue) {
    Write-Host "训练台已在运行 -> http://127.0.0.1:8770" -ForegroundColor DarkGray
} else {
    $env:PATH = "$root\tools\ffmpeg\bin;$env:PATH"
    $env:HF_HOME = "$root\models\hf"
    $env:PYTHONIOENCODING = 'utf-8'
    $env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'
    Start-Process -FilePath "$root\.venv\Scripts\python.exe" `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8770' `
        -WorkingDirectory $root `
        -RedirectStandardOutput "$data\console.out.log" `
        -RedirectStandardError "$data\console.err.log" `
        -WindowStyle Hidden
    Write-Host "训练台启动中 -> http://127.0.0.1:8770（首次加载模型约 5 秒）" -ForegroundColor Cyan
    $n = 0
    while (-not (Get-NetTCPConnection -State Listen -LocalPort 8770 -ErrorAction SilentlyContinue) -and $n -lt 40) {
        Start-Sleep -Milliseconds 500; $n++
    }
}

if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:8770' }
