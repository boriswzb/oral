# 启动 ChatterPal（情境对话练习）—— 浏览器打开 http://127.0.0.1:7860
# 需要先在 vendor\ChatterPal\.env 里填 OPENAI_API_KEY（DeepSeek 的 sk- key）
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$env:UV_CACHE_DIR = "$root\.uvcache"
$env:UV_PYTHON_INSTALL_DIR = "$root\pythons"
$env:HF_HOME = "$root\models\hf"
$env:TOKENIZERS_PARALLELISM = 'false'

Set-Location "$root\vendor\ChatterPal"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Write-Host "ChatterPal -> http://127.0.0.1:7860" -ForegroundColor Cyan
uv run --frozen chatterpal-run --mode web
