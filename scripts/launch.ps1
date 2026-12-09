# Desktop launcher: start services if they are not running, then open the console.
# Called by the shortcut in a hidden window, so it prints nothing.
# NOTE: keep this file ASCII-only (Windows PowerShell 5.1 reads BOM-less files as ANSI).
$ErrorActionPreference = 'SilentlyContinue'

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$url = 'http://127.0.0.1:8770'

function Test-Port([int]$port) {
    $conn = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    return [bool]$conn
}

$env:PATH = "$root\tools\ffmpeg\bin;$env:PATH"
$env:HF_HOME = "$root\models\hf"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'
$env:PYTHONIOENCODING = 'utf-8'

# 1) exam console on 8770
if (-not (Test-Port 8770)) {
    Start-Process -FilePath $python `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8770' `
        -WorkingDirectory $root -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root 'data\console.out.log') `
        -RedirectStandardError (Join-Path $root 'data\console.err.log')
}

# 2) pronunciation scorer on 8771 (optional, only if installed)
$opPython = Join-Path $root 'venvs\openpronounce\Scripts\python.exe'
if ((Test-Path $opPython) -and -not (Test-Port 8771)) {
    Start-Process -FilePath $opPython `
        -ArgumentList '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '8771' `
        -WorkingDirectory (Join-Path $root 'vendor\OpenPronounce') -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $root 'data\openpronounce.out.log') `
        -RedirectStandardError (Join-Path $root 'data\openpronounce.log')
}

# 3) wait for the console (max 30s), then open the browser
for ($i = 0; $i -lt 60; $i++) {
    if (Test-Port 8770) { break }
    Start-Sleep -Milliseconds 500
}
Start-Process $url
