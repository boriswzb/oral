# Push this repository to GitHub using a token read from a local file.
# The token is never written into .git/config or the shell history.
#
# Usage:
#   1) save your fine-grained PAT (repo "oral", Contents: Read and write) to a file, e.g. C:\Users\Admin\oral.token
#   2) powershell -ExecutionPolicy Bypass -File scripts\push-to-github.ps1 -TokenFile C:\Users\Admin\oral.token
#
# The script creates the repository (private) if it does not exist yet.

param(
    [Parameter(Mandatory = $true)][string]$TokenFile,
    [string]$Owner = "boriswzb",
    [string]$Repo = "oral",
    [switch]$Public
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path $TokenFile)) { throw "token file not found: $TokenFile" }
$token = (Get-Content $TokenFile -Raw).Trim()
if ($token.Length -lt 20) { throw "token looks too short" }

$headers = @{
    Authorization          = "Bearer $token"
    "User-Agent"           = "oral-exam-deploy"
    Accept                 = "application/vnd.github+json"
    "X-GitHub-Api-Version" = "2022-11-28"
}

Write-Host "== 1/3 check repository =="
$exists = $false
try {
    $r = Invoke-WebRequest "https://api.github.com/repos/$Owner/$Repo" -Headers $headers -UseBasicParsing -TimeoutSec 20
    $exists = ($r.StatusCode -eq 200)
    Write-Host "repository already exists"
} catch {
    if ($_.Exception.Response.StatusCode.value__ -eq 404) { Write-Host "repository not found, will create" }
    else { throw }
}

Write-Host "== 2/3 create repository if needed =="
if (-not $exists) {
    $body = @{
        name        = $Repo
        description = "Oral Exam Console - 45 minute English exam trainer (retell / pitch / client Q&A)"
        private     = (-not $Public)
        has_issues  = $true
    } | ConvertTo-Json
    $resp = Invoke-RestMethod "https://api.github.com/user/repos" -Method Post -Headers $headers -Body $body -ContentType "application/json"
    Write-Host "created: $($resp.full_name) (private=$($resp.private))"
}

Write-Host "== 3/3 push =="
git remote remove origin 2>$null
git remote add origin "https://github.com/$Owner/$Repo.git"
$env:GIT_TERMINAL_PROMPT = "0"
# token goes in the command line for this one push only; it is not stored in .git/config
git -c credential.helper= push "https://x-access-token:$token@github.com/$Owner/$Repo.git" "HEAD:main"
$code = $LASTEXITCODE

Write-Host ""
if ($code -eq 0) {
    Write-Host "pushed. https://github.com/$Owner/$Repo"
    Write-Host "you can now delete the token file: $TokenFile"
} else {
    Write-Host "push failed with exit code $code"
}
exit $code
