<#
  Minimal Windows Defender Firewall rule for one VAYRON service port.
  Private profile only, local subnet only, inbound TCP. Firewall stays ON.
  Run in an elevated PowerShell (Run as administrator).

  Laptop 1 (central server):  .\firewall.ps1 -Action Add -Port 8000
  Laptop 3 (online centre):   .\firewall.ps1 -Action Add -Port 8100
  Laptop 4 (offline centre):  .\firewall.ps1 -Action Add -Port 8200
  Remove after the demo:      .\firewall.ps1 -Action Remove -Port 8000
  Optionally mark the current Wi-Fi/Ethernet network Private:  -SetPrivate
#>
param(
  [ValidateSet('Add', 'Remove', 'Show')][string]$Action = 'Show',
  [Parameter(Mandatory = $true)][int]$Port,
  [switch]$SetPrivate
)
$ErrorActionPreference = 'Stop'
$name = "VAYRON TCP $Port (Private LAN)"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($Action -ne 'Show' -and -not $admin) { throw 'Run this script in an elevated PowerShell (Run as administrator).' }

if ($SetPrivate) {
  Get-NetConnectionProfile | Where-Object { $_.IPv4Connectivity -ne 'Disconnected' } | ForEach-Object {
    Set-NetConnectionProfile -InterfaceIndex $_.InterfaceIndex -NetworkCategory Private
    Write-Host "Network '$($_.Name)' on $($_.InterfaceAlias) set to Private."
  }
}

switch ($Action) {
  'Add' {
    Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName $name -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
      -Profile Private -RemoteAddress LocalSubnet | Out-Null
    Write-Host "Added: $name (inbound TCP $Port, Private profile, LocalSubnet only)."
  }
  'Remove' {
    Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Write-Host "Removed: $name"
  }
}
Get-NetFirewallRule -DisplayName 'VAYRON*' -ErrorAction SilentlyContinue |
  Select-Object DisplayName, Enabled, Profile, Direction, Action | Format-Table -AutoSize
Get-NetConnectionProfile | Select-Object InterfaceAlias, Name, NetworkCategory | Format-Table -AutoSize
