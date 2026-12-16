<#
.SYNOPSIS
  Diagnose fuer die Meeting-Erkennung. Schreibt 10 Minuten lang alle 20 Sekunden auf, welche Apps
  laut Windows gerade Kamera oder Mikrofon benutzen, welche Teams-Prozesse laufen, was die
  Teams-Rooms-App ins Ereignisprotokoll "Skype Room System" schreibt und welche Zeilen ihrer
  Protokolldateien nach Anruf-/Meetingstatus aussehen. Daraus wird die Meeting-Erkennung abgeleitet.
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
$since = (Get-Date).AddMinutes(-1)
$seenLines = New-Object 'System.Collections.Generic.HashSet[string]'
$callPattern = 'callState|CallState|call_state|meetingState|MeetingState|InCall|inCall|isInCall|callStarted|callEnded|CallStarted|CallEnded|joinMeeting|leaveMeeting|hangUp|HangUp'
# Wo die Teams-Rooms-App ihre Protokolle schreibt (neue und alte App-Version)
$logDirs = @()
foreach ($userDir in Get-ChildItem 'C:\Users' -Directory -ErrorAction SilentlyContinue) {
  foreach ($pkg in 'MSTeamsRooms_8wekyb3d8bbwe', 'Microsoft.SkypeRoomSystem_8wekyb3d8bbwe', 'MSTeams_8wekyb3d8bbwe') {
    foreach ($sub in 'LocalCache\Microsoft\MSTeams', 'LocalState\Tracing', 'LocalState') {
      $d = Join-Path $userDir.FullName "AppData\Local\Packages\$pkg\$sub"
      if (Test-Path $d) { $logDirs += $d }
    }
  }
}
"Protokollordner: $($logDirs -join '; ')" | Out-File -FilePath $LogPath -Append -Encoding UTF8
"Ereignisprotokolle: $((Get-WinEvent -ListLog *Skype*, *Teams* -ErrorAction SilentlyContinue | ForEach-Object { "$($_.LogName) ($($_.RecordCount))" }) -join ', ')" |
  Out-File -FilePath $LogPath -Append -Encoding UTF8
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

  # Ereignisprotokoll der Teams-Rooms-App: alles seit dem letzten Durchlauf
  try {
    Get-WinEvent -FilterHashtable @{ LogName = 'Skype Room System'; StartTime = $since } -ErrorAction Stop |
      Sort-Object TimeCreated | ForEach-Object {
        $msg = ($_.Message -replace '\s+', ' ')
        if ($msg.Length -gt 400) { $msg = $msg.Substring(0, 400) + ' ...' }
        $lines += "  EVENT {0} Id={1} {2}: {3}" -f $_.TimeCreated.ToString('HH:mm:ss'), $_.Id, $_.LevelDisplayName, $msg
      }
  } catch {
    if ($_.Exception.Message -notmatch 'No events|Es wurden keine') { $lines += "  EVENT-Fehler: $($_.Exception.Message)" }
  }

  # Protokolldateien der App: neue Zeilen, die nach Anruf-/Meetingstatus aussehen
  foreach ($dir in $logDirs) {
    Get-ChildItem -Path $dir -Recurse -File -ErrorAction SilentlyContinue |
      Where-Object { $_.LastWriteTime -gt $since -and $_.Length -lt 200MB } | ForEach-Object {
        $file = $_
        Select-String -Path $file.FullName -Pattern $callPattern -ErrorAction SilentlyContinue |
          Select-Object -Last 15 | ForEach-Object {
            $t = $_.Line.Trim(); if ($t.Length -gt 300) { $t = $t.Substring(0, 300) + ' ...' }
            $key = "$($file.FullName)|$t"
            if (-not $seenLines.Contains($key)) {
              [void]$seenLines.Add($key)
              $lines += "  LOG $($file.Name): $t"
            }
          }
      }
  }
  $since = Get-Date
  $lines | Out-File -FilePath $LogPath -Append -Encoding UTF8
  Start-Sleep -Seconds 20
}
"=== Ende $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') ===" | Out-File -FilePath $LogPath -Append -Encoding UTF8
Unregister-ScheduledTask -TaskName 'CrestronOnPrem-MeetingDebug' -Confirm:$false -ErrorAction SilentlyContinue
