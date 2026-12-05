param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$ClientRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$ClientVenv = Join-Path $ClientRoot '.client-venv'
$ClientExecutable = Join-Path $ClientVenv 'Scripts/python.exe'
$ClientRequirements = Join-Path $ClientRoot 'backend/hospital-client/requirements.txt'

if (-not (Test-Path -LiteralPath $ClientExecutable)) {
    & $Python -c 'import sys; assert sys.version_info >= (3,12), "Python 3.12 or later is required"'
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12+ and enable its PATH option, then run setup again.' }
    & $Python -m venv $ClientVenv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the client virtual environment.' }
}
& $ClientExecutable -m pip install --requirement $ClientRequirements
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the internet connection and run setup again.' }
& $ClientExecutable -c 'import sys,httpx,numpy,pandas,sklearn; assert sys.version_info >= (3,12)'
if ($LASTEXITCODE -ne 0) { throw 'Client dependency validation failed.' }
Write-Output 'Hospital client ready. Open START_CLIENT.cmd in the extracted client kit, or scripts/start-hospital-client.cmd in the project.'
Write-Output 'Setup did not open a CSV, request a session key, or contact the coordinator.'
