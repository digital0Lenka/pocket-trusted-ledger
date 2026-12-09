<#
  Windows helper for the prototype. Usage:  .\scripts\run.ps1 <command>
  Commands: up | down | logs | unit | test | reset | smoke-real
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("up", "down", "logs", "unit", "test", "reset", "smoke-real")]
    [string]$Command = "up"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker is not installed or not on PATH. Install Docker Desktop first: https://www.docker.com/products/docker-desktop/"
}
if (-not (Test-Path ".env")) {
    Copy-Item ".env.tmpl" ".env"
    Write-Host "Created .env from .env.tmpl - edit it to add GEMINI_API_KEY / JEV_* if you want the AI features." -ForegroundColor Yellow
}

switch ($Command) {
    "up" {
        docker compose up --build -d
        Write-Host "`nWeb:  http://localhost:3000`nAPI:  http://localhost:8000/docs`nBank: http://localhost:8081/docs" -ForegroundColor Green
        Write-Host "Pipeline logs:  .\scripts\run.ps1 logs"
    }
    "down" { docker compose down }
    "logs" { docker compose logs -f api bank }
    "unit" { docker compose run --rm --no-deps api pytest -v }
    "test" {
        docker compose --profile test build e2e api-test bank-test ai-stub
        docker compose --profile test run --rm e2e
        $code = $LASTEXITCODE
        docker compose --profile test rm -sfv e2e api-test bank-test ai-stub db-test | Out-Null
        exit $code
    }
    "reset" { Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/demo/reset" | ConvertTo-Json }
    "smoke-real" {
        docker compose run --rm --no-deps -v "${root}/scripts:/scripts:ro" api python /scripts/smoke_real.py
    }
}
