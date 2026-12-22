# Build JobHuntAgent for Windows (one-folder app + Inno Setup installer).
# Requires: Python 3.10+, Node 18+, Inno Setup 6 (iscc on PATH). Run from PowerShell in the repo root:
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

if (-not (Test-Path "backend\.venv")) { python -m venv backend\.venv; Check "venv" }
$py = Join-Path $root "backend\.venv\Scripts\python.exe"

& $py -m pip install -q --upgrade pip; Check "pip upgrade"
& $py -m pip install -q -e "backend[dev]" pillow windows-toasts; Check "pip install"

if (Test-Path package-lock.json) { npm ci } else { npm install }; Check "npm install"
npm run build; Check "UI build"
& $py packaging\make_icons.py; Check "icons"

Push-Location backend
try { & $py -m pytest -q; Check "tests" } finally { Pop-Location }

if (Test-Path build) { Remove-Item -Recurse -Force build }
if (Test-Path dist) { Remove-Item -Recurse -Force dist }
& $py -m PyInstaller packaging\jobagent.spec --noconfirm --distpath dist --workpath build; Check "PyInstaller"

iscc packaging\installer.iss; Check "Inno Setup"
Write-Host "Built: dist\JobHuntAgent-Windows-x64-Setup.exe"
