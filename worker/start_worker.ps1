$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "Agent_Eva - Alienware Windows Worker" -ForegroundColor Cyan
$serverIp = Read-Host "Enter HP server LAN IP (example: 192.168.1.12)"
if ([string]::IsNullOrWhiteSpace($serverIp)) { throw "HP server IP is required." }
$serverUrl = "http://$($serverIp.Trim()):8765"

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python launcher 'py' was not found. Install Python 3.10+ and enable the Python launcher."
}
$pythonVersion = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$versionParts = $pythonVersion.Trim().Split(".")
if ([int]$versionParts[0] -lt 3 -or ([int]$versionParts[0] -eq 3 -and [int]$versionParts[1] -lt 10)) {
    throw "Python 3.10 or newer is required. Detected: $pythonVersion"
}

$workspace = Join-Path $HOME "Agent_Eva_Projects"
New-Item -ItemType Directory -Force -Path $workspace | Out-Null
if (-not (Test-Path (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"))) {
    Write-Host "First-time setup: installing worker dependencies..." -ForegroundColor Yellow
    & "$PSScriptRoot\setup.ps1"
}
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$tokenSecure = Read-Host "Paste the SAME shared token generated on HP (input is hidden)" -AsSecureString
$tokenPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($tokenSecure)
try { $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPtr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPtr) }
if ([string]::IsNullOrWhiteSpace($token)) { throw "No token entered. Worker was not started." }

$env:AGENT_EVA_SERVER_URL = $serverUrl
$env:AGENT_EVA_SHARED_TOKEN = $token
$env:AGENT_EVA_WORKER_ID = "alienware-windows"
$env:AGENT_EVA_WORKER_NAME = "Alienware Windows Worker"
$env:AGENT_EVA_WORKSPACE_ROOTS = $workspace

Write-Host "Starting worker against $serverUrl" -ForegroundColor Green
Write-Host "Workspace: $workspace"
Write-Host "Press Ctrl+C to stop."
& $venvPython -m agent_eva_worker
