# From any laptop: check a VAYRON server/centre is reachable.
#   .\check-server.ps1 192.168.1.100:8000   (central)   | :8100 (online centre) | :8200 (offline centre)
param([Parameter(Mandatory = $true)][string]$Address)
$ErrorActionPreference = 'Continue'
if ($Address -notmatch '^https?://') { $Address = "http://$Address" }
$u = [Uri]$Address
$tcp = Test-NetConnection -ComputerName $u.Host -Port $u.Port -WarningAction SilentlyContinue
Write-Host "TCP $($u.Host):$($u.Port) reachable: $($tcp.TcpTestSucceeded)"
try { Invoke-RestMethod "$Address/api/health" -TimeoutSec 5 | Format-List } catch { Write-Host "Health check failed: $($_.Exception.Message)" }
try { Invoke-RestMethod "$Address/api/node/status" -TimeoutSec 5 | ConvertTo-Json -Depth 4 } catch { Write-Host '(no /api/node/status: this is the central server)' }
