<#
.SYNOPSIS
  Diagnose fuer die Meeting-Erkennung. Schreibt 10 Minuten lang alle 20 Sekunden auf, welche Apps
  laut Windows gerade Kamera oder Mikrofon benutzen, und welche Teams-Prozesse laufen.
  Laeuft als SYSTEM im Hintergrund, damit man waehrenddessen ein Meeting am Geraet starten kann.

  Starten (PowerShell als Administrator, im Ordner tools):
    powershell -ExecutionPolicy Bypass -File .\meeting-debug.ps1 -Install
  Dann Meeting starten, ein paar Minuten laufen lassen, beenden. Ergebnis:
    C:\ProgramData\CrestronOnPrem\meeting-debug.log
#>
param(
  [switch]$Install,
  [int]$Minutes = 10,
  [string]$LogPath = 'C:\ProgramData\CrestronOnPrem\meeting-debug.log'
)

if ($Install) {
  $target = 'C:\ProgramData\CrestronOnPrem\meeting-debug.ps1'
  New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
  Copy-Item -Force $MyInvocation.MyCommand.Path $target
  $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$target`" -Minutes $Minutes"
  Register-ScheduledTask -TaskName 'CrestronOnPrem-MeetingDebug' -Action $action -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
  Start-ScheduledTask -TaskName 'CrestronOnPrem-MeetingDebug'
  Write-Host "Diagnose laeuft $Minutes Minuten. Jetzt Meeting starten. Ergebnis: $LogPath"
  return
}

if (-not (Get-PSDrive -Name HKU -ErrorAction SilentlyContinue)) {
  New-PSDrive -Name HKU -PSProvider Registry -Root HKEY_USERS | Out-Null
}

function Format-FileTime($v) {
  if (-not $v -or $v -eq 0) { return '0' }
  try { [DateTime]::FromFileTime([int64]$v).ToString('HH:mm:ss') } catch { "$v" }
}

"=== Start $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Out-File -FilePath $LogPath -Encoding UTF8
$end = (Get-Date).AddMinutes($Minutes)
while ((Get-Date) -lt $end) {
  $lines = @("--- $(Get-Date -Format 'HH:mm:ss') ---")
  $roots = @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore')
  Get-ChildItem 'HKU:\' -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^S-1-5-21-[\d-]+$' } |
    ForEach-Object { $roots += "HKU:\$($_.PSChildName)\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore" }
  foreach ($root in $roots) {
    foreach ($cap in 'webcam', 'microphone') {
      $base = Join-Path $root $cap
      if (-not (Test-Path $base)) { $lines += "  [fehlt] $base"; continue }
      Get-ChildItem -Path $base -Recurse -ErrorAction SilentlyContinue | ForEach-Object {
        $p = Get-ItemProperty -Path $_.PSPath -ErrorAction SilentlyContinue
        if ($p -and $null -ne $p.LastUsedTimeStart) {
          $inUse = ($p.LastUsedTimeStart -gt 0 -and $p.LastUsedTimeStop -eq 0)
          $who = ($root -replace '^HKU:\\', '' -replace '\\SOFTWARE.*$', '' -replace '^HKLM:.*$', 'HKLM')
          $lines += "  {0,-5} {1,-10} {2} start={3} stop={4} app={5}" -f $(if ($inUse) { 'AKTIV' } else { '' }),
            $cap, $who, (Format-FileTime $p.LastUsedTimeStart), (Format-FileTime $p.LastUsedTimeStop), $_.PSChildName
        }
      }
    }
  }
  $procs = Get-Process -ErrorAction SilentlyContinue |
    Where-Object { $_.ProcessName -match 'Teams|SkypeRoom|msedgewebview' } |
    ForEach-Object { "$($_.ProcessName)($($_.Id))" }
  $lines += "  Prozesse: $($procs -join ', ')"
  $lines | Out-File -FilePath $LogPath -Append -Encoding UTF8
  Start-Sleep -Seconds 20
}
"=== Ende $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Out-File -FilePath $LogPath -Append -Encoding UTF8
Unregister-ScheduledTask -TaskName 'CrestronOnPrem-MeetingDebug' -Confirm:$false -ErrorAction SilentlyContinue
