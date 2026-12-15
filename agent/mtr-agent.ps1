<#
.SYNOPSIS
  Agent fuer Microsoft-Teams-Rooms-PCs (Crestron UC-Engine, CCC-110-T, CCC-120-T).
  Sammelt Zustand, Inventar und angeschlossene USB-Peripherie und meldet sie an den
  Crestron-On-Premise-Server. Laeuft als geplante Aufgabe unter SYSTEM (siehe install-agent.ps1).

.NOTES
  Laeuft mit Windows PowerShell 5.1, keine Zusatzmodule noetig.
  Konfiguration in agent-config.json neben diesem Skript:
    { "ServerUrl": "http://10.0.0.50", "Token": "...", "ExpectedPeripherals": [], "ExpectedDisplays": 2 }
  ExpectedDisplays 0 schaltet die Display-Pruefung ab (z. B. fuer Tests am Arbeitsplatz).
#>
[CmdletBinding()]
param(
  [string]$ConfigPath = '',
  [switch]$DryRun   # nur anzeigen, was gesendet wuerde
)

$ErrorActionPreference = 'Stop'

# $PSScriptRoot ist in Windows PowerShell 5.1 im param-Block leer, daher hier ermitteln
if (-not $ConfigPath) {
  $ConfigPath = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'agent-config.json'
}
$errors = New-Object System.Collections.Generic.List[string]

function Try-Get([scriptblock]$Block, $Default = $null) {
  try { & $Block } catch { $errors.Add($_.Exception.Message); $Default }
}

$config = Get-Content -Raw -Path $ConfigPath | ConvertFrom-Json

# --- Inventar ---
$cs   = Try-Get { Get-CimInstance Win32_ComputerSystem }
$bios = Try-Get { Get-CimInstance Win32_BIOS }
$os   = Try-Get { Get-CimInstance Win32_OperatingSystem }
$uptime = if ($os) { [int]((Get-Date) - $os.LastBootUpTime).TotalSeconds } else { $null }
$disk = Try-Get { Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'" }

# --- Teams-Rooms-App ---
$mtrRunning = [bool](Get-Process -Name 'Microsoft.SkypeRoomSystem' -ErrorAction SilentlyContinue)
$mtrVersion = Try-Get { (Get-AppxPackage -AllUsers -Name 'Microsoft.SkypeRoomSystem' | Select-Object -First 1).Version } ''

# --- Meeting aktiv? ---
# Naeherung: Mikrofon oder Kamera werden gerade von einer App benutzt (Windows-Datenschutz-Protokoll).
# Im Testraum pruefen, ob das zuverlaessig mit laufenden Meetings uebereinstimmt.
function Test-CapabilityInUse([string]$Capability) {
  $roots = @("HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\$Capability")
  if (-not (Get-PSDrive -Name HKU -ErrorAction SilentlyContinue)) {
    New-PSDrive -Name HKU -PSProvider Registry -Root HKEY_USERS | Out-Null
  }
  Get-ChildItem 'HKU:\' -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -match '^S-1-5-21-[\d-]+$' } | ForEach-Object {
    $roots += "HKU:\$($_.PSChildName)\SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\$Capability"
  }
  foreach ($root in $roots) {
    if (-not (Test-Path $root)) { continue }
    $keys = Get-ChildItem -Path $root -Recurse -ErrorAction SilentlyContinue
    foreach ($k in $keys) {
      $p = Get-ItemProperty -Path $k.PSPath -ErrorAction SilentlyContinue
      if ($p -and $p.LastUsedTimeStart -gt 0 -and $p.LastUsedTimeStop -eq 0) { return $true }
    }
  }
  return $false
}
$inMeeting = Try-Get { (Test-CapabilityInUse 'microphone') -or (Test-CapabilityInUse 'webcam') }

# --- Neustart ausstehend? ---
$pendingReboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
                 (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')

# --- USB-Peripherie (Kamera, Soundbar, Audio-Pod usw.) ---
$pattern = 'Crestron|UC-|SB1|Audio Pod|AUDIO-POD|AirMedia|Camera|Kamera'
$peripherals = @(Try-Get {
  Get-PnpDevice -PresentOnly | Where-Object {
    $_.FriendlyName -match $pattern -or $_.Manufacturer -match 'Crestron'
  } | ForEach-Object {
    [pscustomobject]@{ name = $_.FriendlyName; status = "$($_.Status)"; device_class = "$($_.Class)"; instance_id = $_.InstanceId }
  }
} @())

# Erwartete Geraete, die fehlen, als Fehler melden
foreach ($expected in @($config.ExpectedPeripherals)) {
  if (-not $expected) { continue }
  if (-not ($peripherals | Where-Object { $_.name -match [regex]::Escape($expected) })) {
    $peripherals += [pscustomobject]@{ name = $expected; status = 'MISSING'; device_class = ''; instance_id = '' }
  }
}

# --- Displays ueber HDMI (EDID) ---
# Die Samsung-Displays haengen nicht im Netz. Windows liest aber Hersteller, Modell und Seriennummer
# ueber das HDMI-Kabel aus. Ein fehlendes Display = Kabel ab, Display stromlos oder defekt.
# Ein Display im Standby wird je nach Modell weiter als verbunden gemeldet.
function ConvertFrom-EdidString($codes) {
  if (-not $codes) { return '' }
  (($codes | Where-Object { $_ -ne 0 } | ForEach-Object { [char]$_ }) -join '').Trim()
}
function Get-OutputName([int64]$Code) {
  switch ($Code) { 0 { 'VGA' } 4 { 'DVI' } 5 { 'HDMI' } 10 { 'DisplayPort' } 11 { 'DisplayPort' } 2147483648 { 'Intern' } default { "Typ $Code" } }
}
$connections = @{}
Try-Get {
  Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorConnectionParams | ForEach-Object {
    $connections[$_.InstanceName] = Get-OutputName ([int64]$_.VideoOutputTechnology)
  }
} | Out-Null
$displays = @(Try-Get {
  Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorID | ForEach-Object {
    [pscustomobject]@{
      manufacturer = ConvertFrom-EdidString $_.ManufacturerName
      model        = ConvertFrom-EdidString $_.UserFriendlyName
      serial       = ConvertFrom-EdidString $_.SerialNumberID
      active       = [bool]$_.Active
      connection   = "$($connections[$_.InstanceName])"
    }
  }
} @())
$expectedDisplays = if ($config.ExpectedDisplays) { [int]$config.ExpectedDisplays } else { $null }

$report = [ordered]@{
  hostname        = $env:COMPUTERNAME
  manufacturer    = if ($cs) { "$($cs.Manufacturer)" } else { '' }
  model           = if ($cs) { "$($cs.Model)" } else { '' }
  serial          = if ($bios) { "$($bios.SerialNumber)" } else { '' }
  os_version      = if ($os) { "$($os.Caption) $($os.Version)" } else { '' }
  uptime_seconds  = $uptime
  mtr_app_running = $mtrRunning
  mtr_app_version = "$mtrVersion"
  in_meeting      = $inMeeting
  pending_reboot  = $pendingReboot
  disk_free_gb    = if ($disk) { [math]::Round($disk.FreeSpace / 1GB, 1) } else { $null }
  peripherals     = @($peripherals)
  displays        = @($displays)
  expected_displays = $expectedDisplays
  errors          = @($errors)
}

$json = $report | ConvertTo-Json -Depth 5
if ($DryRun) { $json; return }

$uri = ($config.ServerUrl.TrimEnd('/')) + '/api/agent/report'
Invoke-RestMethod -Method Post -Uri $uri -Body ([Text.Encoding]::UTF8.GetBytes($json)) `
  -ContentType 'application/json; charset=utf-8' -Headers @{ 'X-Agent-Token' = $config.Token } -TimeoutSec 20 | Out-Null
