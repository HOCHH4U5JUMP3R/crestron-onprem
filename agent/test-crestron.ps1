<#
  Einmaliger Test der Web-Schnittstelle eines Crestron-Geraets (Touchpanel, AirMedia).
  Zeigt Schritt fuer Schritt, wo die Abfrage scheitert. Aendert nichts und bleibt nicht installiert.
  Passwoerter und Token werden nicht angezeigt.

  Aufruf (PowerShell als Administrator auf dem Teams-Rooms-PC):
    powershell -ExecutionPolicy Bypass -File .\test-crestron.ps1 -Ip 169.254.x.x -User admin
#>
param(
  [Parameter(Mandatory = $true)][string]$Ip,
  [string]$User = 'admin'
)
$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if (-not ('TrustAllCerts' -as [type])) {
  Add-Type @'
using System.Net; using System.Security.Cryptography.X509Certificates;
public class TrustAllCerts : ICertificatePolicy {
  public bool CheckValidationResult(ServicePoint s, X509Certificate c, WebRequest r, int p) { return true; }
}
'@
}
[Net.ServicePointManager]::CertificatePolicy = New-Object TrustAllCerts

$sec = Read-Host "Passwort fuer $User" -AsSecureString
$Pass = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))

$base = "https://$Ip"
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$h = @{ Origin = $base; Referer = "$base/userlogin.html" }

# Formular selbst kodieren: Die Kodierung von PowerShell 5.1 fuer Hashtables laesst Sonderzeichen im
# Passwort teilweise unkodiert, die Panels lehnen die Anmeldung dann mit 403 ab.
function ConvertTo-FormBody([System.Collections.Specialized.OrderedDictionary]$Fields) {
  ($Fields.GetEnumerator() | ForEach-Object { [Uri]::EscapeDataString("$($_.Key)") + '=' + [Uri]::EscapeDataString("$($_.Value)") }) -join '&'
}

function Step([string]$Name, [string]$Uri, [string]$Method = 'Get', $Body = $null, [switch]$NoRedirect) {
  $p = @{ Uri = $Uri; WebSession = $session; Headers = $h; Method = $Method; UseBasicParsing = $true; TimeoutSec = 8; ErrorAction = 'Stop' }
  if ($Body) { $p.Body = $Body; $p.ContentType = 'application/x-www-form-urlencoded' }
  if ($NoRedirect) { $p.MaximumRedirection = 0 }
  $status = 0; $headers = @{}; $content = ''
  try {
    $r = Invoke-WebRequest @p
    $status = [int]$r.StatusCode; $headers = $r.Headers; $content = $r.Content
  } catch {
    $resp = $_.Exception.Response
    if (-not $resp) { Write-Host "[$Name] keine Antwort: $($_.Exception.Message)" -ForegroundColor Red; return $null }
    $status = [int]$resp.StatusCode
    foreach ($k in $resp.Headers.AllKeys) { $headers[$k] = $resp.Headers[$k] }
    if ($resp.Cookies) { foreach ($c in $resp.Cookies) { $session.Cookies.Add($c) } }
    $sc = $resp.Headers['Set-Cookie']
    if ($sc) { try { $session.Cookies.SetCookies([Uri]$Uri, ($sc -replace '(?i),\s*(?=[^;,=\s]+=)', ',')) } catch { } }
    try { $content = (New-Object IO.StreamReader($resp.GetResponseStream())).ReadToEnd() } catch { }
  }
  $color = if ($status -ge 400) { 'Red' } elseif ($status -ge 300) { 'Yellow' } else { 'Green' }
  Write-Host ("[{0}] HTTP {1}" -f $Name, $status) -ForegroundColor $color
  Write-Host ("   Header:  {0}" -f (($headers.Keys | Sort-Object) -join ', '))
  Write-Host ("   Cookies: {0}" -f ((@($session.Cookies.GetCookies($base)) | ForEach-Object { $_.Name }) -join ', '))
  [pscustomobject]@{ Status = $status; Headers = $headers; Content = $content }
}

function Token($r) {
  if (-not $r) { return '' }
  foreach ($k in @($r.Headers.Keys)) { if ("$k" -ieq 'CREST-XSRF-TOKEN') { return "$($r.Headers[$k])" } }
  ''
}

Write-Host "`nTest von $base als $User`n"
Step '1 Anmeldeseite' "$base/userlogin.html" | Out-Null
$login = Step '2 Anmeldung' "$base/userlogin.html" 'Post' (ConvertTo-FormBody ([ordered]@{ login = $User; passwd = $Pass })) -NoRedirect
$names = @($session.Cookies.GetCookies($base) | ForEach-Object { $_.Name })
if (-not ($names -contains 'userstr' -or $names -contains 'AuthByPasswd')) {
  Write-Host "`nAnmeldung abgelehnt. Das Panel hat das Passwort nicht akzeptiert oder das Konto ist gesperrt." -ForegroundColor Red
  Write-Host "Mit denselben Daten im Browser anmelden: https://$Ip"
  exit 1
}
$token = Token $login
if (-not $token) { $token = Token (Step '2b Startseite' "$base/") }
Write-Host ("   XSRF-Token erhalten: {0}" -f $(if ($token) { 'ja' } else { 'nein' })) -ForegroundColor $(if ($token) { 'Green' } else { 'Yellow' })
if ($token) { $h['X-CREST-XSRF-TOKEN'] = $token }
$info = Step '3 Geraeteinfo' "$base/Device/DeviceInfo"
if ($info -and $info.Status -lt 400) {
  try {
    $d = ($info.Content | ConvertFrom-Json).Device.DeviceInfo
    Write-Host ("   Modell: {0}  Seriennummer: {1}  Firmware: {2}" -f $d.Model, $d.SerialNumber, $d.DeviceVersion) -ForegroundColor Green
  } catch { Write-Host '   Antwort ist kein JSON' -ForegroundColor Yellow }
} elseif ($info) {
  $txt = ($info.Content -replace '<[^>]+>', ' ' -replace '\s+', ' ').Trim()
  if ($txt) { Write-Host ("   Antworttext: {0}" -f $txt.Substring(0, [Math]::Min(200, $txt.Length))) }
}
Step '4 Abmelden' "$base/logout" -NoRedirect | Out-Null
Write-Host "`nBitte die Ausgabe ab 'Test von' kopieren (enthaelt keine Passwoerter)."
