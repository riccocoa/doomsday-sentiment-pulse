# Starter script: sets up a virtual environment, installs dependencies,
# and runs a Python script (fetch_bios.py unless you name another).
# Run from VS Code (Terminal > Run Task) or from a terminal:
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -Script doomsday.py [bios|youtube|analyze]

param([string]$Script = "fetch_bios.py")

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

foreach ($f in @("requirements.txt", $Script)) {
    if (-not (Test-Path $f)) {
        Write-Host "Missing $f in $PSScriptRoot - add it, then run this again." -ForegroundColor Red
        exit 1
    }
}

# Create a local virtual environment the first time
if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment (.venv)..." -ForegroundColor Cyan
    python -m venv .venv
}

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

Write-Host "Installing requirements..." -ForegroundColor Cyan
& $py -m pip install --upgrade pip --quiet
& $py -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed." -ForegroundColor Red; exit $LASTEXITCODE }
if (Test-Path "requirements-slides.txt") { & $py -m pip install -r requirements-slides.txt --quiet }

Write-Host "Running $Script..." -ForegroundColor Cyan
& $py $Script @args
exit $LASTEXITCODE
