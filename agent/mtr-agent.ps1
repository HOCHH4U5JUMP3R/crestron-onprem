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
# HTTPS zum Server: Windows PowerShell 5.1 bietet TLS 1.2 nicht immer von selbst an
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Save-Config {
  $config | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 -Path $ConfigPath
}

# --- Selbstanmeldung mit dem gemeinsamen Registrierungsschluessel ---
# Hat der Agent noch keinen eigenen Schluessel, meldet er sich mit EnrollKey an. Der Server legt den PC
# anhand des Hostnamens an (oder findet ihn wieder) und gibt einen eigenen Schluessel zurueck.
function Get-PcSerial {
  # Seriennummer vom Crestron-Typenschild (Registry), sonst die des PC-Herstellers (BIOS)
  foreach ($key in 'HKLM:\SOFTWARE\Crestron Electronics Inc.\ImageSettings',
                   'HKLM:\SOFTWARE\WOW6432Node\Crestron Electronics Inc.\ImageSettings',
                   'HKLM:\SOFTWARE\Crestron Electronics\ImageSettings') {
    try {
      $v = "$((Get-ItemProperty -Path $key -Name SerialNumber -ErrorAction Stop).SerialNumber)".Trim()
      if ($v) { return $v }
    } catch { }
  }
  try { return "$((Get-CimInstance Win32_BIOS -ErrorAction Stop).SerialNumber)".Trim() } catch { return '' }
}

if (-not $config.Token -and $config.EnrollKey) {
  $enrollBody = @{ hostname = $env:COMPUTERNAME; serial = (Get-PcSerial) } | ConvertTo-Json
  $enrolled = Invoke-RestMethod -Method Post -Uri "$($config.ServerUrl.TrimEnd('/'))/api/agent/enroll" `
    -Body ([Text.Encoding]::UTF8.GetBytes($enrollBody)) -ContentType 'application/json; charset=utf-8' `
    -Headers @{ 'X-Enroll-Key' = $config.EnrollKey } -TimeoutSec 20
  $config | Add-Member -NotePropertyName Token -NotePropertyValue $enrolled.token -Force
  if (-not $DryRun) { Save-Config }
}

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
# Die Teams-Rooms-App protokolliert jeden Wechsel ihres Anrufstatus in TeamsUWP_*.txt, z. B.
#   2026-12-16T15:11:36.88+01:00,INFO,[...] TeamsCallState updated to InACall
# Werte: InACall = im Meeting/Anruf, PostCall und Idle = kein Meeting. Der Agent liest die
# Wechsel seit seinem letzten Lauf, damit auch kurze Meetings zwischen zwei Laeufen zaehlen.
$statePath = Join-Path (Split-Path -Parent $ConfigPath) 'agent-state.json'
$agentState = $null
try { $agentState = Get-Content -Raw -Path $statePath -ErrorAction Stop | ConvertFrom-Json } catch { }
$lastCallTs = if ($agentState -and $agentState.last_call_ts) { [DateTimeOffset]::Parse($agentState.last_call_ts) } else { [DateTimeOffset]::MinValue }
$callState = if ($agentState -and $agentState.call_state) { "$($agentState.call_state)" } else { $null }
$callEvents = @()

function Read-FileTail([string]$Path, [int]$Bytes = 4MB) {
  $fs = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
  try {
    if ($fs.Length -gt $Bytes) { [void]$fs.Seek(-$Bytes, [IO.SeekOrigin]::End) }
    (New-Object IO.StreamReader($fs)).ReadToEnd()
  } finally { $fs.Close() }
}

try {
  $logs = @(Get-ChildItem -Path 'C:\Users\*\AppData\Local\Packages\Microsoft.SkypeRoomSystem_8wekyb3d8bbwe\LocalState\Tracing\TeamsUWP_*.txt' -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending | Select-Object -First 2)
  [array]::Reverse($logs)   # aeltere Datei zuerst, damit die Wechsel in zeitlicher Reihenfolge kommen
  foreach ($log in $logs) {
    $text = Read-FileTail $log.FullName
    foreach ($m in [regex]::Matches($text, '(?m)^(\d{4}-\d\d-\d\dT[\d:.]+[+-]\d\d:\d\d),[A-Z]+,.*?TeamsCallState updated to (\w+)')) {
      $ts = [DateTimeOffset]::Parse($m.Groups[1].Value)
      $state = $m.Groups[2].Value
      if ($ts -gt $lastCallTs) {
        $callEvents += [pscustomobject]@{ ts = $ts.ToString('o'); state = $state }
        $lastCallTs = $ts
        $callState = $state
      }
    }
  }
} catch {
  $errors.Add("Anrufstatus: $($_.Exception.Message)")
}
$inMeeting = if ($callState) { $callState -eq 'InACall' } else { $null }
if (-not $DryRun -and $callEvents.Count) {
  try {
    @{ last_call_ts = $lastCallTs.ToString('o'); call_state = $callState } | ConvertTo-Json |
      Set-Content -Encoding UTF8 -Path $statePath
  } catch { }
}

# --- Geraetezustand aus Sicht der Teams-Rooms-App ---
# Die App prueft regelmaessig ihre Hardware und schreibt das Ergebnis ins Ereignisprotokoll
# "Skype Room System" (OperationName HardwareCheck), z. B. "Camera status : Healthy. Conference
# Speaker status : Unhealthy." Das ist genauer als jede eigene Geraetesuche.
$mtrHardware = $null
$mtrHardwareAt = $null
$mtrAccount = ''
$mtrDisplayName = ''
try {
  $mtrEvents = @(Get-WinEvent -LogName 'Skype Room System' -MaxEvents 300 -ErrorAction Stop)
  # Heartbeat enthaelt das Ressourcenkonto des Raums ("Alias") und seinen Anzeigenamen
  $hb = $mtrEvents | Where-Object { $_.Message -match '"OperationName"\s*:\s*"Heartbeat"' } | Select-Object -First 1
  if ($hb) {
    $hbData = $hb.Message | ConvertFrom-Json
    $mtrAccount = "$($hbData.Alias)".Trim()
    $mtrDisplayName = "$($hbData.DisplayName)".Trim()
  }
  $hw = $mtrEvents |
    Where-Object { $_.Message -match '"OperationName"\s*:\s*"HardwareCheck"' } | Select-Object -First 1
  if ($hw) {
    $desc = ($hw.Message | ConvertFrom-Json).Description
    $mtrHardware = [ordered]@{}
    foreach ($m in [regex]::Matches($desc, '([^.]+?) status : (\w+)')) {
      $mtrHardware[$m.Groups[1].Value.Trim()] = $m.Groups[2].Value
    }
    $mtrHardwareAt = ([DateTimeOffset]$hw.TimeCreated).ToString('o')
  }
} catch { }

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
  # Virtuelle Bildschirme (z. B. "CrestVirtual" der Crestron-Software) zaehlen nicht als Display
  Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorID | Where-Object {
    (ConvertFrom-EdidString $_.UserFriendlyName) -notmatch 'Virtual'
  } | ForEach-Object {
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

# --- Kamera, Mikrofon, Lautsprecher ---
# Was Windows gerade als vorhanden und funktionsfaehig kennt. Kameras nur per USB (die "Intel AVStream
# Camera" des PCs ist keine echte Kamera), Audio ohne HDMI-/Display-Ausgaenge.
# Audio-Endpunkte: {0.0.0.…} = Wiedergabe (Lautsprecher), {0.0.1.…} = Aufnahme (Mikrofon).
$cameras = @(Try-Get {
  Get-PnpDevice -PresentOnly -Class Camera, Image -ErrorAction SilentlyContinue |
    Where-Object { $_.Status -eq 'OK' -and $_.InstanceId -like 'USB\*' } | ForEach-Object { $_.FriendlyName }
} @())
$audio = @(Try-Get {
  Get-PnpDevice -PresentOnly -Class AudioEndpoint -ErrorAction SilentlyContinue | Where-Object {
    $_.Status -eq 'OK' -and $_.FriendlyName -notmatch 'HDMI|Display Audio|SPDIF|S/PDIF|NVIDIA|Intel\(R\) Display'
  }
} @())
$microphones = @($audio | Where-Object { $_.InstanceId -match '\{0\.0\.1\.' } | ForEach-Object { $_.FriendlyName })
$speakers    = @($audio | Where-Object { $_.InstanceId -match '\{0\.0\.0\.' } | ForEach-Object { $_.FriendlyName })
$expectAudioVideo = if ($null -ne $config.ExpectAudioVideo) { [bool]$config.ExpectAudioVideo } else { $true }

# --- Crestron-Geraete im Netz des Raums (Touchpanel, AirMedia) ---
# Der Agent steht im selben Subnetz wie die Geraete seines Raums. Er findet sie per Crestron-
# Autodiscovery (UDP 41794) und fragt sie ueber die lokale CresNext-API ab. So muss der Server
# weder Broadcasts noch Verbindungen in jedes Subnetz bekommen, und wechselnde IPs sind egal.
$serverBase = $config.ServerUrl.TrimEnd('/')
$agentHeaders = @{ 'X-Agent-Token' = $config.Token }

# Zentrale Einstellungen vom Server: Crestron-Admin-Konto und die Geraete dieses Raums
$serverConfig = Try-Get {
  Invoke-RestMethod -Method Get -Uri "$serverBase/api/agent/config" -Headers $agentHeaders -TimeoutSec 15
}
$roomMacs = @()
if ($serverConfig -and $serverConfig.room_macs) { $roomMacs = @($serverConfig.room_macs) }

function ConvertTo-Mac([string]$Text) {
  $hex = ($Text.ToLower() -replace '[^0-9a-f]', '')
  if ($hex.Length -ne 12) { return '' }
  (0..5 | ForEach-Object { $hex.Substring($_ * 2, 2) }) -join ':'
}

function Find-CrestronDevices([int]$TimeoutMs = 3000) {
  # Anfrage: 0x14 00 00 00 01 04 00 03 00 00 + eigener Hostname, aufgefuellt auf 266 Bytes.
  # Antwort: 0x15 ..., Hostname ab Byte 10, Beschreibung ab Byte 266, z. B.
  # "TS-1080-UC-B [v3.001.0024 (...), #ABCD1234] @E-00107fabcdef"
  $packet = New-Object byte[] 266
  [byte[]]$head = 0x14, 0x00, 0x00, 0x00, 0x01, 0x04, 0x00, 0x03, 0x00, 0x00
  [Array]::Copy($head, $packet, $head.Length)
  $name = [Text.Encoding]::ASCII.GetBytes($env:COMPUTERNAME)
  [Array]::Copy($name, 0, $packet, 10, [Math]::Min($name.Length, 250))

  $ownIps = @()
  $sockets = @()
  # Auch 169.254.x.x: Das Touchpanel haengt oft direkt am PoE-Port des PCs, ein eigenes
  # Netz nur zwischen PC und Panel, das ohne DHCP eine Link-Local-Adresse bekommt.
  $addresses = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {
    $_.IPAddress -notlike '127.*' -and $_.AddressState -eq 'Preferred'
  }
  foreach ($a in $addresses) {
    $ownIps += $a.IPAddress
    $ip = [Net.IPAddress]::Parse($a.IPAddress)
    $bytes = $ip.GetAddressBytes()
    $broadcast = New-Object byte[] 4
    for ($i = 0; $i -lt 4; $i++) {
      $bits = [Math]::Max(0, [Math]::Min(8, $a.PrefixLength - 8 * $i))
      $mask = (0xFF -shl (8 - $bits)) -band 0xFF
      $broadcast[$i] = $bytes[$i] -bor (0xFF -bxor $mask)
    }
    $targets = @([Net.IPAddress]::new($broadcast), [Net.IPAddress]::Broadcast)
    # Geraete antworten teils an Port 41794; falls der schon belegt ist, zusaetzlich ein freier Port
    foreach ($port in 41794, 0) {
      $udp = $null
      try {
        $udp = New-Object Net.Sockets.UdpClient
        $udp.EnableBroadcast = $true
        $udp.Client.Bind([Net.IPEndPoint]::new($ip, $port))
        foreach ($t in $targets) { [void]$udp.Send($packet, $packet.Length, [Net.IPEndPoint]::new($t, 41794)) }
        $sockets += $udp
      } catch {
        if ($udp) { $udp.Close() }
      }
    }
  }
  if (-not $sockets) { throw 'Autodiscovery: kein Netzwerkanschluss zum Senden gefunden' }
  Write-Verbose ("Autodiscovery gesendet ueber: " + (($sockets | ForEach-Object { $_.Client.LocalEndPoint.ToString() }) -join ', '))

  $found = @{}
  $deadline = (Get-Date).AddMilliseconds($TimeoutMs)
  while ((Get-Date) -lt $deadline) {
    foreach ($udp in $sockets) {
      while ($udp.Available -gt 0) {
        $ep = [Net.IPEndPoint]::new([Net.IPAddress]::Any, 0)
        try { $data = $udp.Receive([ref]$ep) } catch { break }
        $from = $ep.Address.ToString()
        if ($data.Length -lt 11 -or $data[0] -ne 0x15 -or $ownIps -contains $from -or $found.ContainsKey($from)) { continue }
        $text = [Text.Encoding]::ASCII.GetString($data)
        $hostname = ($text.Substring(10).Split([char]0))[0].Trim()
        $desc = if ($data.Length -gt 266) { ($text.Substring(266).Split([char]0))[0].Trim() } else { '' }
        $mac = if ($desc -match '@E-([0-9A-Fa-f]{12})') { ConvertTo-Mac $Matches[1] } else { '' }
        $firmware = if ($desc -match '\[v([^\s\]]+)') { $Matches[1] } else { '' }
        $model = ($desc -split '\s*\[')[0].Trim()
        $found[$from] = [pscustomobject]@{ ip = $from; hostname = $hostname; mac = $mac; model = $model;
                                          firmware = $firmware; discovery = $desc }
      }
    }
    Start-Sleep -Milliseconds 100
  }
  foreach ($udp in $sockets) { $udp.Close() }
  Write-Verbose "Autodiscovery: $($found.Count) Antwort(en)"
  @($found.Values)
}

# Crestron-Geraete nutzen selbstsignierte Zertifikate; die Pruefung wird nur fuer diese Abfragen ausgesetzt
if (-not ('CrestronTls' -as [type])) {
  Add-Type @'
using System.Net;
public static class CrestronTls {
  public static void TrustAll() { ServicePointManager.ServerCertificateValidationCallback = delegate { return true; }; }
  public static void Reset() { ServicePointManager.ServerCertificateValidationCallback = null; }
}
'@
}

function Get-FirstValue($Object, [string[]]$Names) {
  foreach ($n in $Names) {
    $v = $Object.$n
    if ($null -ne $v -and "$v" -ne '') { return "$v" }
  }
  ''
}

# Formular selbst kodieren: Die Kodierung von PowerShell 5.1 fuer Hashtables laesst Sonderzeichen im
# Passwort teilweise unkodiert, die Panels lehnen die Anmeldung dann mit 403 ab.
function ConvertTo-FormBody([System.Collections.Specialized.OrderedDictionary]$Fields) {
  ($Fields.GetEnumerator() | ForEach-Object { [Uri]::EscapeDataString("$($_.Key)") + '=' + [Uri]::EscapeDataString("$($_.Value)") }) -join '&'
}

# Fuehrt eine Anfrage aus und liefert auch bei 3xx/4xx die Antwort (Status, Header) statt nur eines Fehlers.
function Invoke-CresNextRequest([string]$Uri, $Session, [hashtable]$Headers, [string]$Method = 'Get', $Body = $null, [switch]$NoRedirect) {
  $p = @{ Uri = $Uri; WebSession = $Session; Headers = $Headers; Method = $Method; UseBasicParsing = $true; TimeoutSec = 8; ErrorAction = 'Stop' }
  if ($Body) { $p.Body = $Body; $p.ContentType = 'application/x-www-form-urlencoded' }
  if ($NoRedirect) { $p.MaximumRedirection = 0 }
  try {
    $r = Invoke-WebRequest @p
    return [pscustomobject]@{ Status = [int]$r.StatusCode; Headers = $r.Headers; Content = $r.Content }
  } catch {
    $resp = $_.Exception.Response
    if (-not $resp) { throw }
    $hdr = @{}
    foreach ($k in $resp.Headers.AllKeys) { $hdr[$k] = $resp.Headers[$k] }
    # Cookies aus Fehler-/Weiterleitungsantworten in die Sitzung uebernehmen
    if ($resp.Cookies) { foreach ($c in $resp.Cookies) { $Session.Cookies.Add($c) } }
    $sc = $resp.Headers['Set-Cookie']
    if ($sc) { try { $Session.Cookies.SetCookies([Uri]$Uri, ($sc -replace '(?i),\s*(?=[^;,=\s]+=)', ',')) } catch { } }
    return [pscustomobject]@{ Status = [int]$resp.StatusCode; Headers = $hdr; Content = '' }
  }
}

function Get-XsrfToken($Response) {
  if (-not $Response -or -not $Response.Headers) { return '' }
  foreach ($k in @($Response.Headers.Keys)) {
    if ("$k" -ieq 'CREST-XSRF-TOKEN') { return "$($Response.Headers[$k])" }
  }
  ''
}

function Get-CresNextInfo([string]$Ip, [string]$User, [string]$Pass) {
  $base = "https://$Ip"
  $session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
  $h = @{ Origin = $base; Referer = "$base/userlogin.html" }
  $r0 = Invoke-CresNextRequest "$base/userlogin.html" $session $h
  if ($r0.Status -ge 400) { throw "Anmeldeseite: HTTP $($r0.Status)" }
  $r = Invoke-CresNextRequest "$base/userlogin.html" $session $h 'Post' (ConvertTo-FormBody ([ordered]@{ login = $User; passwd = $Pass })) -NoRedirect
  $cookies = @($session.Cookies.GetCookies($base) | ForEach-Object { $_.Name })
  if (-not ($cookies -contains 'userstr' -or $cookies -contains 'AuthByPasswd')) {
    if ($r.Status -eq 403) { throw 'Anmeldung abgelehnt (HTTP 403): Passwort falsch oder Konto nach Fehlversuchen gesperrt' }
    throw "Anmeldung fehlgeschlagen (HTTP $($r.Status), Benutzer oder Passwort falsch?)"
  }
  # Das Token steht je nach Firmware in der Login-Antwort oder erst in der naechsten Seite
  $token = Get-XsrfToken $r
  if (-not $token) { $token = Get-XsrfToken (Invoke-CresNextRequest "$base/" $session $h) }
  if ($token) { $h['X-CREST-XSRF-TOKEN'] = $token }
  try {
    $d = Invoke-CresNextRequest "$base/Device/DeviceInfo" $session $h
    if ($d.Status -ge 400) {
      $hint = if ($d.Status -eq 403) { if ($token) { ' (Konto ohne Administratorrechte?)' } else { ' (kein XSRF-Token erhalten)' } } else { '' }
      throw "Geraeteinfo: HTTP $($d.Status)$hint"
    }
    $info = ($d.Content | ConvertFrom-Json).Device.DeviceInfo
    $hostname = ''
    try {
      $eth = Invoke-CresNextRequest "$base/Device/Ethernet/HostName" $session $h
      if ($eth.Status -lt 400) { $hostname = "$((($eth.Content | ConvertFrom-Json).Device.Ethernet.HostName))" }
    } catch { }
    [pscustomobject]@{
      model    = Get-FirstValue $info 'Model', 'ModelName', 'Name'
      serial   = Get-FirstValue $info 'SerialNumber', 'Serial'
      mac      = ConvertTo-Mac (Get-FirstValue $info 'MacAddress', 'MACAddress')
      firmware = Get-FirstValue $info 'DeviceVersion', 'PufVersion', 'FirmwareVersion', 'Version'
      hostname = $hostname
    }
  } finally {
    try { Invoke-CresNextRequest "$base/logout" $session $h -NoRedirect | Out-Null } catch { }
  }
}

$crestronRan = $false
$crestronDevices = @()
$discovered = @()
try {
  $discovered = @(Find-CrestronDevices)
  $crestronRan = $true
} catch {
  $errors.Add("Autodiscovery: $($_.Exception.Message)")
}
if ($crestronRan) {
  # Mit diesem PC verbundene Geraete (z. B. das Touchpanel des Raums) gehoeren sicher zum Raum
  $peers = @(Try-Get {
    Get-NetTCPConnection -State Established -ErrorAction SilentlyContinue | ForEach-Object { $_.RemoteAddress }
  } @())
  $user = if ($serverConfig) { "$($serverConfig.crestron_username)" } else { '' }
  $pass = if ($serverConfig) { "$($serverConfig.crestron_password)" } else { '' }
  $verifyTls = $serverConfig -and $serverConfig.crestron_verify_tls
  # Geraete mit eigenen Zugangsdaten (im Webinterface auf der Geraeteseite gepflegt), nach MAC-Adresse
  $deviceCreds = @{}
  if ($serverConfig -and $serverConfig.device_credentials) {
    foreach ($dc in @($serverConfig.device_credentials)) { $deviceCreds["$($dc.mac)"] = $dc }
  }
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  if (-not $verifyTls) { [CrestronTls]::TrustAll() }
  # Fehlgeschlagene Anmeldungen merken: Crestron-Geraete sperren das Konto nach mehreren Fehlversuchen.
  # Mit denselben Zugangsdaten wird es erst nach 30 Minuten wieder versucht; neue Zugangsdaten sofort.
  $loginFailPath = Join-Path (Split-Path -Parent $ConfigPath) 'crestron-login-failures.json'
  $loginFails = @{}
  try {
    if (Test-Path $loginFailPath) {
      (Get-Content -Raw $loginFailPath | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $loginFails[$_.Name] = $_.Value }
    }
  } catch { }
  $sha = [Security.Cryptography.SHA256]::Create()
  try {
    foreach ($d in @($discovered | Select-Object -First 50)) {
      $paired = $peers -contains $d.ip
      $item = [ordered]@{ ip = $d.ip; hostname = $d.hostname; mac = $d.mac; model = $d.model; serial = '';
                          firmware = $d.firmware; discovery = $d.discovery; api_ok = $null; api_error = '';
                          paired = $paired }
      # Per API nur die Geraete dieses Raums abfragen, nicht die der Nachbarraeume im selben Subnetz
      $mine = $paired -or ($d.mac -and $roomMacs -contains $d.mac)
      $u = $user; $pw = $pass
      if ($d.mac -and $deviceCreds.ContainsKey($d.mac)) { $u = "$($deviceCreds[$d.mac].username)"; $pw = "$($deviceCreds[$d.mac].password)" }
      $credKey = "$($d.mac)|$($d.ip)"
      $credHash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("$u`n$pw"))).Replace('-', '')
      $fail = $loginFails[$credKey]
      $retryAt = if ($fail -and $fail.hash -eq $credHash) { ([datetime]$fail.time).AddMinutes(30) } else { $null }
      if ($mine -and $u -and $retryAt -and $retryAt -gt (Get-Date)) {
        $item.api_ok = $false
        $item.api_error = "$($fail.error) - neuer Versuch ab $($retryAt.ToString('HH:mm')) oder sofort nach Aenderung der Zugangsdaten"
      } elseif ($mine -and $u) {
        try {
          $api = Get-CresNextInfo -Ip $d.ip -User $u -Pass $pw
          $loginFails.Remove($credKey)
          foreach ($k in 'model', 'serial', 'mac', 'firmware', 'hostname') { if ($api.$k) { $item[$k] = $api.$k } }
          $item.api_ok = $true
        } catch {
          $item.api_ok = $false
          $item.api_error = "$($_.Exception.Message)"
          if ($item.api_error -like 'Anmeldung*') {
            $loginFails[$credKey] = @{ hash = $credHash; time = (Get-Date).ToString('o'); error = $item.api_error }
          }
        }
      }
      $crestronDevices += [pscustomobject]$item
    }
  } finally {
    if (-not $verifyTls) { [CrestronTls]::Reset() }
    try { $loginFails | ConvertTo-Json -Depth 3 | Set-Content -Encoding UTF8 -Path $loginFailPath } catch { }
  }
}

# Eigene IP und MAC: der Netzwerkanschluss mit Standardgateway (ueber den der Server erreicht wird)
$ownIp = ''; $ownMac = ''
try {
  $nic = Get-NetIPConfiguration -ErrorAction Stop | Where-Object { $_.IPv4DefaultGateway -and $_.IPv4Address } |
    Select-Object -First 1
  if ($nic) {
    $ownIp = "$(@($nic.IPv4Address)[0].IPAddress)"
    $ownMac = ConvertTo-Mac "$((Get-NetAdapter -InterfaceIndex $nic.InterfaceIndex -ErrorAction Stop).MacAddress)"
  }
} catch {
  $errors.Add("Netzwerkanschluss: $($_.Exception.Message)")
}

# Seriennummer vom Crestron-Typenschild steht in der Registry; im BIOS steht die des PC-Herstellers
$serial = Get-PcSerial

$report = [ordered]@{
  hostname        = $env:COMPUTERNAME
  ip              = $ownIp
  mac             = $ownMac
  manufacturer    = if ($cs) { "$($cs.Manufacturer)" } else { '' }
  model           = if ($cs) { "$($cs.Model)" } else { '' }
  serial          = $serial
  os_version      = if ($os) { "$($os.Caption) $($os.Version)" } else { '' }
  uptime_seconds  = $uptime
  mtr_app_running = $mtrRunning
  mtr_app_version = "$mtrVersion"
  in_meeting      = $inMeeting
  call_state      = $callState
  call_events     = @($callEvents)
  mtr_hardware    = $mtrHardware
  mtr_hardware_at = $mtrHardwareAt
  mtr_account     = $mtrAccount
  mtr_display_name = $mtrDisplayName
  pending_reboot  = $pendingReboot
  disk_free_gb    = if ($disk) { [math]::Round($disk.FreeSpace / 1GB, 1) } else { $null }
  peripherals     = @($peripherals)
  displays        = @($displays)
  expected_displays = $expectedDisplays
  cameras         = @($cameras)
  microphones     = @($microphones)
  speakers        = @($speakers)
  expect_audio_video = $expectAudioVideo
  crestron_discovery_ran = $crestronRan
  crestron_devices = @($crestronDevices)
  errors          = @($errors)
}

$json = $report | ConvertTo-Json -Depth 5
if ($DryRun) { $json; return }

# Letzte Meldung zum Nachlesen (z. B. nach einem Meeting, wenn am Geraet keine Konsole offen ist)
try {
  $json | Set-Content -Encoding UTF8 -Path (Join-Path (Split-Path -Parent $ConfigPath) 'last-report.json')
} catch { }

try {
  Invoke-RestMethod -Method Post -Uri "$serverBase/api/agent/report" -Body ([Text.Encoding]::UTF8.GetBytes($json)) `
    -ContentType 'application/json; charset=utf-8' -Headers $agentHeaders -TimeoutSec 20 | Out-Null
} catch {
  # 401: Schluessel ungueltig (z. B. PC im Webinterface geloescht)
  # 409: Schluessel gehoert zu einem anderen PC (z. B. agent-config.json kopiert oder -Token vertauscht)
  # In beiden Faellen beim naechsten Lauf mit dem Registrierungsschluessel neu anmelden.
  $code = try { [int]$_.Exception.Response.StatusCode } catch { 0 }
  if ($code -eq 409 -and -not $config.EnrollKey) {
    throw "Der Agent-Schluessel gehoert zu einem anderen PC. Agent mit -EnrollKey neu installieren."
  }
  if (($code -in @(401, 409)) -and $config.EnrollKey) {
    $config | Add-Member -NotePropertyName Token -NotePropertyValue '' -Force
    Save-Config
  }
  throw
}
