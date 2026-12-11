# Creates the backend Python environment (needed on Laptop 1, 3 and 4). Run once per laptop.
. "$PSScriptRoot\_common.ps1"
if (-not (Test-Path $VenvPython)) {
  py -3.12 -m venv (Join-Path $RepoRoot '.venv')
}
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -r (Join-Path $BackendDir 'requirements.txt')
Write-Host "Python environment ready: $VenvPython"
