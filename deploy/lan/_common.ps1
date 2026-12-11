# Shared helpers for VAYRON LAN scripts.
$ErrorActionPreference = 'Stop'
$RepoRoot   = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$BackendDir = Join-Path $RepoRoot 'backend'
$VenvPython = Join-Path $RepoRoot '.venv\Scripts\python.exe'

function Assert-Venv {
  if (-not (Test-Path $VenvPython)) {
    throw "Python virtual environment not found at $VenvPython. Run deploy\lan\setup-python.ps1 first."
  }
}

function Get-LanIPv4 {
  Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } |
    Select-Object InterfaceAlias, IPAddress, PrefixLength
}
