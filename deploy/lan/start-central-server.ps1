# Laptop 1: central FastAPI server on all interfaces. PostgreSQL (pgserver) stays bound to 127.0.0.1.
param([int]$Port = 8000)
. "$PSScriptRoot\_common.ps1"
Assert-Venv
Write-Host 'Laptop 1 LAN addresses (give one of these to the other laptops):'
Get-LanIPv4 | Format-Table -AutoSize
Write-Host "Health: http://<this-ip>:$Port/api/health"
Set-Location $BackendDir
& $VenvPython -m uvicorn app.main:app --host 0.0.0.0 --port $Port
