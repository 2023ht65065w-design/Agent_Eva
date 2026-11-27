$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv")) { throw "Run .\setup.ps1 first." }
. .\.venv\Scripts\Activate.ps1
if (-not $env:AGENT_EVA_HOST) { $env:AGENT_EVA_HOST = "127.0.0.1" }
if (-not $env:AGENT_EVA_PORT) { $env:AGENT_EVA_PORT = "8765" }
python -m uvicorn agent_eva_server.main:app --host $env:AGENT_EVA_HOST --port $env:AGENT_EVA_PORT
