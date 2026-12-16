<#
.SYNOPSIS
  Installiert den Agent auf einem Teams-Rooms-PC als geplante Aufgabe "CrestronOnPrem-Agent"
  (jede Minute, Konto SYSTEM). Erneutes Ausfuehren aktualisiert Agent, Konfiguration und Aufgabe.
  Als Administrator ausfuehren, mit dem gemeinsamen Registrierungsschluessel (AGENT_ENROLL_KEY aus .env):
    powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://server -EnrollKey <Registrierungsschluessel>
  oder mit einem im Webinterface erzeugten Schluessel fuer genau diesen PC:
    powershell -ExecutionPolicy Bypass -File .\install-agent.ps1 -ServerUrl http://server -Token <Schluessel>
#>
param(
  [Parameter(Mandatory)] [string]$ServerUrl,
  [string]$Token = '',
  [string]$EnrollKey = '',
  [string[]]$ExpectedPeripherals = @(),
  [int]$ExpectedDisplays = 2,
  # Ohne diesen Schalter muessen Kamera, Mikrofon und Lautsprecher angeschlossen sein (sonst Warnung)
  [switch]$NoAudioVideoCheck,
  [string]$InstallDir = 'C:\ProgramData\CrestronOnPrem'
)
$ErrorActionPreference = 'Stop'
if (-not $Token -and -not $EnrollKey) { throw 'Bitte -EnrollKey (Registrierungsschluessel) oder -Token angeben.' }

$scriptDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$agentPath  = Join-Path $InstallDir 'mtr-agent.ps1'
$configPath = Join-Path $InstallDir 'agent-config.json'

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Force (Join-Path $scriptDir 'mtr-agent.ps1') $agentPath
@{ ServerUrl = $ServerUrl; Token = $Token; EnrollKey = $EnrollKey; ExpectedPeripherals = $ExpectedPeripherals; ExpectedDisplays = $ExpectedDisplays;
   ExpectAudioVideo = (-not $NoAudioVideoCheck) } |
  ConvertTo-Json | Set-Content -Encoding UTF8 $configPath

# Nur SYSTEM und Administratoren duerfen den Ordner lesen (der Schluessel liegt darin).
# Kennungen statt Gruppennamen, damit es auch auf deutschem Windows ("Administratoren") klappt:
# S-1-5-18 = SYSTEM, S-1-5-32-544 = Administratoren
icacls $InstallDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
if ($LASTEXITCODE -ne 0) {
  throw "icacls ist fehlgeschlagen (Exitcode $LASTEXITCODE). Der Ordner $InstallDir ist nicht geschuetzt."
}

$action  = New-ScheduledTaskAction -Execute 'powershell.exe' `
  -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$agentPath`" -ConfigPath `"$configPath`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances IgnoreNew -StartWhenAvailable
Register-ScheduledTask -TaskName 'CrestronOnPrem-Agent' -Action $action -Trigger $trigger -Settings $settings `
  -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

Write-Host "Agent installiert, geplante Aufgabe 'CrestronOnPrem-Agent' laeuft jede Minute."
Write-Host "Test ohne Senden:"
Write-Host "  powershell -ExecutionPolicy Bypass -File `"$agentPath`" -DryRun"
Write-Host "Status der Aufgabe (LastTaskResult 0 = ok, 267009 = laeuft gerade):"
Write-Host "  Get-ScheduledTaskInfo -TaskName 'CrestronOnPrem-Agent' | Format-List LastRunTime, LastTaskResult"
