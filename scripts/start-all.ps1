# Start exam console (8770) + pronunciation scorer (8771) from a terminal.
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads BOM-less files as ANSI).
param([switch]$NoBrowser)

$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$opPython = Join-Path $root 'venvs\openpronounce\Scripts\python.exe'

function Test-Port([int]$port) {
    $conn = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    return [bool]$conn
}

$env:PATH = "$root\tools\ffmpeg\bin;$env:PATH"
$env:HF_HOME = "$root\models\hf"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'
$env:PYTHONIOENCODING = 'utf-8'

if (Test-Port 8770) {
    Write-Host "console already running -> http://127.0.0.1:8770" -ForegroundColor DarkGray
} else {
    Start-Process -FilePath $python `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8770' `
        -WorkingDirectory $root -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root 'data\console.out.log') `
        -RedirectStandardError (Join-Path $root 'data\console.err.log')
    Write-Host "console starting       -> http://127.0.0.1:8770" -ForegroundColor Cyan
}

if (-not (Test-Path $opPython)) {
    Write-Host "OpenPronounce not installed, skipping 8771" -ForegroundColor DarkGray
} elseif (Test-Port 8771) {
    Write-Host "OpenPronounce running  -> http://127.0.0.1:8771" -ForegroundColor DarkGray
} else {
    Start-Process -FilePath $opPython `
        -ArgumentList '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '8771' `
        -WorkingDirectory (Join-Path $root 'vendor\OpenPronounce') -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root 'data\openpronounce.out.log') `
        -RedirectStandardError (Join-Path $root 'data\openpronounce.log')
    Write-Host "OpenPronounce starting -> http://127.0.0.1:8771" -ForegroundColor Cyan
}

foreach ($p in 8770, 8771) {
    $ok = $false
    for ($i = 0; $i -lt 40; $i++) {
        if (Test-Port $p) { $ok = $true; break }
        Start-Sleep -Milliseconds 500
    }
    if ($ok) { Write-Host "port $p ready" -ForegroundColor Green }
    else { Write-Host "port $p did not come up - check data\*.log" -ForegroundColor Yellow }
}

if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:8770' }
