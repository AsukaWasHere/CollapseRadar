<#
.SYNOPSIS
    Starts the CollapseRadar FastAPI backend (port 8000) and Next.js frontend (port 3000).
#>
$ErrorActionPreference = "Stop"

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$VenvExe = Join-Path $RepoRoot ".venv\Scripts\collapseradar.exe"
$WebDir = Join-Path $RepoRoot "web"

if (-not (Test-Path $VenvExe)) {
    throw "Backend executable not found at $VenvExe. Run CR-000/CR-004 setup first."
}
if (-not (Test-Path (Join-Path $WebDir "package.json"))) {
    throw "Frontend directory not found at $WebDir."
}

Write-Host "Starting CollapseRadar FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $VenvExe -ArgumentList @("serve", "--host", "127.0.0.1", "--port", "8000") -WorkingDirectory $RepoRoot -PassThru

try {
    Write-Host "Starting CollapseRadar Next.js frontend on http://localhost:3000 ..." -ForegroundColor Cyan
    Push-Location $WebDir
    npm run dev
}
finally {
    Pop-Location -ErrorAction SilentlyContinue
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "Stopping CollapseRadar FastAPI backend (PID $($BackendProc.Id))..." -ForegroundColor Yellow
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
