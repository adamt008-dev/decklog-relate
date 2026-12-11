# DeckLog Relate one-time setup (Windows PowerShell 5.1+ or PowerShell 7).
# Creates .venv, installs pinned dependencies, and checks the seeded judge store.
param([string]$Python = $env:DECKLOG_PYTHON, [switch]$Dev)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$started = Get-Date

function Find-Python {
    if ($Python) { return ,@($Python) }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in "3.12", "3.13", "3.14") {
            # Probe through cmd so a missing version's stderr is not a PowerShell error.
            cmd /c "py -$v -c ""import sys"" >nul 2>nul"
            if ($LASTEXITCODE -eq 0) { return ,@("py", "-$v") }
        }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) { return ,@("python") }
    throw "Python 3.12-3.14 not found. Install it from python.org, then rerun .\setup.ps1"
}

function Assert-PythonVersion($exe, $rest) {
    $ver = (& $exe @rest -c "import sys; print('%d.%d' % sys.version_info[:2])") | Select-Object -First 1
    if ($LASTEXITCODE -ne 0 -or $ver -notmatch '^3\.(12|13|14)$') {
        throw "Python 3.12 to 3.14 is required (found $ver)."
    }
}

if (-not (Test-Path .venv\Scripts\python.exe)) {
    $py = Find-Python
    Write-Host "Creating .venv with $($py -join ' ')"
    $exe = $py[0]; $rest = @($py | Select-Object -Skip 1)
    Assert-PythonVersion $exe $rest
    & $exe @rest -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
}
Assert-PythonVersion ".venv\Scripts\python.exe" @()
$req = if ($Dev) { "requirements-dev.txt" } else { "requirements.txt" }
& .venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r $req
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
if (-not (Test-Path demo\decklog-demo.rl)) { & .venv\Scripts\python.exe -m decklog.cli build-demo }
& .venv\Scripts\python.exe -c "import relate, reportlab, fastapi; print('relate-db', relate.__version__ if hasattr(relate, '__version__') else 'ok')"
Write-Host ("Setup finished in {0:N0} s. Start the demo with .\run.ps1 and open http://127.0.0.1:8000" -f ((Get-Date) - $started).TotalSeconds)
