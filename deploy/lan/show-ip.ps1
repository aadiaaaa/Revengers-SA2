# Prints this laptop's LAN IPv4 address(es) and network profile.
. "$PSScriptRoot\_common.ps1"
Get-LanIPv4 | Format-Table -AutoSize
Get-NetConnectionProfile | Select-Object InterfaceAlias, Name, NetworkCategory | Format-Table -AutoSize
