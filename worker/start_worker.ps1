$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "Agent_Eva - Windows Worker" -ForegroundColor Cyan
Write-Host "Server: http://192.168.1.12:8765"
Write-Host ""

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python launcher 'py' was not found. Install Python 3.10+ and enable the Python launcher, then run this script again."
}

$pythonVersion = & py -3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$versionParts = $pythonVersion.Trim().Split(".")
if ([int]$versionParts[0] -lt 3 -or ([int]$versionParts[0] -eq 3 -and [int]$versionParts[1] -lt 10)) {
    throw "Python 3.10 or newer is required. Detected: $pythonVersion"
}
Write-Host "Python $pythonVersion detected." -ForegroundColor Green

$workspace = Join-Path $HOME "Agent_Eva_Projects"
New-Item -ItemType Directory -Force -Path $workspace | Out-Null

if (-not (Test-Path (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"))) {
    Write-Host "First-time setup: creating the worker environment..."
    & "$PSScriptRoot\setup.ps1"
}
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Worker virtual environment was not created. Check the setup output."
}

$tokenSecure = Read-Host "Paste the SAME shared token generated on HP (input is hidden)" -AsSecureString
$tokenPtr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($tokenSecure)
try {
    $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPtr)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPtr)
}
if ([string]::IsNullOrWhiteSpace($token)) {
    throw "No token entered. Worker was not started."
}

$env:AGENT_EVA_SERVER_URL = "http://192.168.1.12:8765"
$env:AGENT_EVA_SHARED_TOKEN = $token
$env:AGENT_EVA_WORKER_ID = "alienware-windows"
$env:AGENT_EVA_WORKER_NAME = "Alienware Windows Worker"
$env:AGENT_EVA_WORKSPACE_ROOTS = $workspace

Write-Host ""
Write-Host "Starting Alienware Windows worker..." -ForegroundColor Green
Write-Host "Workspace: $workspace"
Write-Host "Press Ctrl+C to stop the worker."
& $venvPython -m agent_eva_worker
