<#
  Laptop 4: offline centre node.
    .\offline-centre.ps1 init
    .\offline-centre.ps1 provision -Server 192.168.1.100:8000 -ExamId 1 -DeviceUid <uid>
    .\offline-centre.ps1 unlock                (paste the capsule; needs centre admin + invigilator)
    .\offline-centre.ps1 control open|pause|resume|end
    .\offline-centre.ps1 serve [-Port 8200]
    .\offline-centre.ps1 status
    .\offline-centre.ps1 sync -Server 192.168.1.100:8000
#>
param(
  [Parameter(Mandatory = $true, Position = 0)]
  [ValidateSet('init', 'provision', 'unlock', 'control', 'serve', 'status', 'sync')][string]$Command,
  [Parameter(Position = 1)][string]$Action,
  [string]$Server,
  [int]$ExamId,
  [string]$DeviceUid,
  [string]$Capsule,
  [int]$Port = 8200
)
. "$PSScriptRoot\_common.ps1"
Assert-Venv
if ($Server -and $Server -notmatch '^https?://') { $Server = "http://$Server" }
Set-Location $BackendDir
$a = @('-m', 'app.centre_node', $Command)
switch ($Command) {
  'provision' { $a += @('--server', $Server, '--exam-id', $ExamId, '--device-uid', $DeviceUid) }
  'unlock'    { if ($Capsule) { $a += @('--capsule', $Capsule) } }
  'control'   { $a += @($Action) }
  'serve'     { $a += @('--port', $Port); Write-Host 'Laptop 4 LAN addresses:'; Get-LanIPv4 | Format-Table -AutoSize }
  'sync'      { $a += @('--server', $Server) }
}
& $VenvPython @a
