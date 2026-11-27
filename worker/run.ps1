$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv")) { throw "Run .\setup.ps1 first." }
. .\.venv\Scripts\Activate.ps1
python -m agent_eva_worker
