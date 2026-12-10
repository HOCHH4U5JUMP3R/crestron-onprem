<#
  Port-Test fuer den Testraum (Crestron On-Premise)
  Auf dem Win11-Rechner im Konferenz-VLAN ausfuehren:
    powershell -ExecutionPolicy Bypass -File .\port-test.ps1
  Vorher unten die IP-Adressen des Testraums eintragen.
#>

$geraete = @(
  @{ Name = "Touchpanel TS-1080";  IP = "10.0.0.11"; Ports = @(443, 80, 22, 41794, 41795, 41796) },
  @{ Name = "AirMedia AM-3200";    IP = "10.0.0.12"; Ports = @(443, 80, 22, 41794, 41795, 41796) },
  @{ Name = "Teams-Rooms-PC";      IP = "10.0.0.13"; Ports = @(3389, 5985, 5986) },
  @{ Name = "Samsung QM links";    IP = "10.0.0.14"; Ports = @(1515) },
  @{ Name = "Samsung QM rechts";   IP = "10.0.0.15"; Ports = @(1515) }
)

$ergebnis = foreach ($g in $geraete) {
  $ping = Test-Connection -ComputerName $g.IP -Count 1 -Quiet -ErrorAction SilentlyContinue
  foreach ($p in $g.Ports) {
    $offen = (Test-NetConnection -ComputerName $g.IP -Port $p -WarningAction SilentlyContinue).TcpTestSucceeded
    [pscustomobject]@{ Geraet = $g.Name; IP = $g.IP; Ping = $ping; Port = $p; Offen = $offen }
  }
}

$ergebnis | Format-Table -AutoSize
$datei = Join-Path $PSScriptRoot "port-test-ergebnis.csv"
$ergebnis | Export-Csv -Path $datei -NoTypeInformation -Encoding UTF8
Write-Host "Ergebnis gespeichert: $datei"
