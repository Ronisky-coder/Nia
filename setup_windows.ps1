# Nia setup and self-test for Windows. Run from this folder:
#   powershell -ExecutionPolicy Bypass -File .\setup_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Fail($msg) { Write-Host "`nSTOP: $msg" -ForegroundColor Red; exit 1 }

# 1. find Python 3.11 or newer
$py = $null
foreach ($cand in @("py", "python")) {
    if (Get-Command $cand -ErrorAction SilentlyContinue) {
        $ok = & $cand -c "import sys; print(sys.version_info >= (3, 11))" 2>$null
        if ($ok -eq "True") { $py = $cand; break }
    }
}
if (-not $py) { Fail "Python 3.11 or newer was not found. Install it from https://www.python.org/downloads/ and tick 'Add python.exe to PATH', then run this script again." }
Write-Host "Using $py ($(& $py --version))"

# 2. virtual environment
if (-not (Test-Path ".venv")) { & $py -m venv .venv; if ($LASTEXITCODE -ne 0) { Fail "could not create the virtual environment" } }
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

# 3. install (needs internet)
Write-Host "`nInstalling Nia and its test tools (needs internet, a few minutes)..."
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { Fail "pip install failed. Check your internet connection and run this script again; paste the red error to get help." }

# 4. tests
Write-Host "`nRunning the automated tests..."
& $venvPy scripts\dev.py test
if ($LASTEXITCODE -ne 0) { Fail "some tests failed. Paste the output to get help." }

# 5. end-to-end demo
Write-Host "`nTrying Nia end to end..."
& $venvPy scripts\try_it.py
if ($LASTEXITCODE -ne 0) { Fail "a demo step failed. Paste the output to get help." }

Write-Host "`nAll good. Next time, open PowerShell in this folder and run:  .\.venv\Scripts\Activate.ps1" -ForegroundColor Green

Read-Host 'Press Enter to close'
