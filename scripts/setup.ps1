# Windows setup script. ASCII only, so no UTF-8 BOM issue.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "python not found in PATH. Install Python 3.11+ first."
    exit 1
}

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Error "Virtual environment creation failed: $py not found."
    exit 1
}

& $py -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    Write-Error "pip upgrade failed."
    exit 1
}

& $py -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) {
    Write-Error "Dependency installation failed."
    exit 1
}

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env. Fill in LLM_BASE_URL, LLM_API_KEY and LLM_MODEL."
}

& $py "scripts\check_env.py"
exit $LASTEXITCODE
