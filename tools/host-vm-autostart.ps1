<#
.SYNOPSIS
  Richtet auf dem Win11-Rechner ein, dass die VM mit dem Server
  - beim Hochfahren automatisch und ohne Fenster (headless) startet und
  - beim Herunterfahren oder Neustart von Windows sauber heruntergefahren wird.

  VirtualBox-VMs gehoeren einem Windows-Benutzer. Die Aufgaben laufen deshalb unter dem Konto,
  das die VM angelegt hat; dessen Passwort wird einmal abgefragt und von der Aufgabenplanung gespeichert.

  Als Administrator ausfuehren:
    powershell -ExecutionPolicy Bypass -File .\host-vm-autostart.ps1 -VmName crestron-onprem

  Entfernen:
    powershell -ExecutionPolicy Bypass -File .\host-vm-autostart.ps1 -Remove
#>
param(
  [string]$VmName = 'crestron-onprem',
  [string]$VBoxManage = "$env:ProgramFiles\Oracle\VirtualBox\VBoxManage.exe",
  [switch]$Remove
)
$ErrorActionPreference = 'Stop'
$startTask = 'CrestronOnPrem-VM-Start'
$stopTask  = 'CrestronOnPrem-VM-Stop'

if ($Remove) {
  foreach ($t in $startTask, $stopTask) { Unregister-ScheduledTask -TaskName $t -Confirm:$false -ErrorAction SilentlyContinue }
  Write-Host 'Aufgaben entfernt.'
  return
}

if (-not (Test-Path $VBoxManage)) { throw "VBoxManage nicht gefunden: $VBoxManage" }
$vms = & $VBoxManage list vms
if (-not ($vms -match [regex]::Escape("`"$VmName`""))) {
  throw "VM '$VmName' nicht gefunden. Vorhanden: $($vms -join '; ')  (als der Benutzer ausfuehren, dem die VM gehoert)"
}

$cred = Get-Credential -UserName "$env:USERDOMAIN\$env:USERNAME" -Message 'Konto, dem die VM gehoert (Passwort wird fuer die Aufgaben gespeichert)'
$user = $cred.UserName
$pass = $cred.GetNetworkCredential().Password

# Skript fuer das saubere Herunterfahren: Ein/Aus-Knopf der VM druecken und bis zu 90 s warten
$dir = Join-Path $env:ProgramData 'CrestronOnPrem'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$stopScript = Join-Path $dir 'vm-stop.ps1'
@"
`$vbox = '$VBoxManage'
if (-not ((& `$vbox list runningvms) -match '"$VmName"')) { return }
& `$vbox controlvm '$VmName' acpipowerbutton
for (`$i = 0; `$i -lt 45; `$i++) {
  Start-Sleep -Seconds 2
  if (-not ((& `$vbox list runningvms) -match '"$VmName"')) { return }
}
& `$vbox controlvm '$VmName' savestate
"@ | Set-Content -Encoding UTF8 -Path $stopScript

# 1) Start beim Hochfahren, eine Minute verzoegert (Netzwerk und VirtualBox-Dienste sind dann bereit)
$startTrigger = New-ScheduledTaskTrigger -AtStartup
$startTrigger.Delay = 'PT1M'
$startAction = New-ScheduledTaskAction -Execute $VBoxManage -Argument "startvm `"$VmName`" --type headless"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $startTask -Trigger $startTrigger -Action $startAction -Settings $settings `
  -User $user -Password $pass -RunLevel Highest -Force | Out-Null

# 2) Herunterfahren, sobald Windows einen Neustart oder das Ausschalten einleitet (Ereignis User32 / 1074)
$cls = Get-CimClass -ClassName MSFT_TaskEventTrigger -Namespace Root/Microsoft/Windows/TaskScheduler
$stopTrigger = New-CimInstance -CimClass $cls -ClientOnly
$stopTrigger.Enabled = $true
$stopTrigger.Subscription = '<QueryList><Query Id="0" Path="System"><Select Path="System">*[System[Provider[@Name=''User32''] and EventID=1074]]</Select></Query></QueryList>'
$stopAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$stopScript`""
Register-ScheduledTask -TaskName $stopTask -Trigger $stopTrigger -Action $stopAction -Settings $settings `
  -User $user -Password $pass -RunLevel Highest -Force | Out-Null

Write-Host "Eingerichtet fuer VM '$VmName' unter ${user}:"
Write-Host "  $startTask : startet die VM beim Hochfahren (headless, nach 1 Minute)"
Write-Host "  $stopTask  : faehrt die VM herunter, wenn Windows neu startet oder ausgeschaltet wird"
Write-Host 'Test: Start-ScheduledTask -TaskName CrestronOnPrem-VM-Start'
