<#
.SYNOPSIS
  Installiert den Agent auf einem Teams-Rooms-PC als geplante Aufgabe (jede Minute, Konto SYSTEM).
  Als Administrator ausfuehren:
    powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://10.0.0.50:8000 -Token <Schluessel>
#>
param(
  [Parameter(Mandatory)] [string]$ServerUrl,
  [Parameter(Mandatory)] [string]$Token,
  [string[]]$ExpectedPeripherals = @(),
  [int]$ExpectedDisplays = 2,
  [string]$InstallDir = 'C:\ProgramData\CrestronOnPrem'
)
$ErrorActionPreference = 'Stop'

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Force (Join-Path $PSScriptRoot 'mtr-agent.ps1') $InstallDir
@{ ServerUrl = $ServerUrl; Token = $Token; ExpectedPeripherals = $ExpectedPeripherals; ExpectedDisplays = $ExpectedDisplays } |
  ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $InstallDir 'agent-config.json')

# Nur SYSTEM und Administratoren duerfen den Ordner lesen (der Schluessel liegt darin)
icacls $InstallDir /inheritance:r /grant:r 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' | Out-Null

$action  = New-ScheduledTaskAction -Execute 'powershell.exe' `
  -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$InstallDir\mtr-agent.ps1`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName 'CrestronOnPrem-Agent' -Action $action -Trigger $trigger -Settings $settings `
  -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

Write-Host "Agent installiert. Test: powershell -File `"$InstallDir\mtr-agent.ps1`" -DryRun"
