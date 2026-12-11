# Start the DeckLog Relate demo at http://127.0.0.1:8000 (Ctrl+C to stop).
# The first start copies demo\decklog-demo.rl to data\decklog.rl; your work stays in data\.
# Demo sign-in is ON by default: the sign-in screen lists the synthetic personas and shows the shared
# demo password (demo\demo-credentials.json). Use -NoDemoLogin to hide the list and sign in only with
# passwords an operator set via `python -m decklog.cli set-password <user_id>`.
param([int]$Port = 8000, [string]$BindHost = "127.0.0.1", [switch]$NoDemoLogin)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv\Scripts\python.exe)) { throw "Run .\setup.ps1 first." }
$serverArgs = @("-m", "decklog.server", "--host", $BindHost, "--port", $Port)
if (-not $NoDemoLogin) { $serverArgs += "--demo-login" }
& .venv\Scripts\python.exe @serverArgs
