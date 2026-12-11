# Laptop 3: online centre relay. Students connect here; traffic is forwarded to the central server.
param(
  [Parameter(Mandatory = $true)][string]$CentralServer,   # e.g. 192.168.1.100:8000
  [int]$Port = 8100
)
. "$PSScriptRoot\_common.ps1"
Assert-Venv
if ($CentralServer -notmatch '^https?://') { $CentralServer = "http://$CentralServer" }
Write-Host 'Laptop 3 LAN addresses (students connect to <ip>:' $Port '):'
Get-LanIPv4 | Format-Table -AutoSize
Set-Location $BackendDir
& $VenvPython -m app.centre_node relay --upstream $CentralServer --port $Port
