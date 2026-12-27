# Sign only a public server leaf using the existing Windows CA; never export private keys.
param(
    [Parameter(Mandatory=$true)][string]$ServerPem,
    [Parameter(Mandatory=$true)][string]$CaPem,
    [Parameter(Mandatory=$true)][string]$Output
)
$ErrorActionPreference = 'Stop'
function Read-Certificate([string]$Path) {
    $text = Get-Content -LiteralPath $Path -Raw
    $base64 = $text -replace '-----BEGIN CERTIFICATE-----|-----END CERTIFICATE-----|\s', ''
    return [System.Security.Cryptography.X509Certificates.X509Certificate2]::new(
        [Convert]::FromBase64String($base64))
}
$old = Read-Certificate $ServerPem
$trusted = Read-Certificate $CaPem
$raw = [Convert]::ToBase64String($trusted.RawData)
$ca = Get-ChildItem Cert:\CurrentUser\My, Cert:\LocalMachine\My, Cert:\CurrentUser\Root, Cert:\LocalMachine\Root |
    Where-Object { $_.HasPrivateKey -and [Convert]::ToBase64String($_.RawData) -ceq $raw } |
    Select-Object -First 1
if (-not $ca) { throw 'Existing exact CA with its private key not found; no replacement CA created.' }
$rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($old)
if (-not $rsa) { throw 'Existing server RSA public key required.' }
$req = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new(
    $old.Subject, $rsa, [System.Security.Cryptography.HashAlgorithmName]::SHA256,
    [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false,$false,0,$true))
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new(
    [System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature,$true))
$eku = [System.Security.Cryptography.OidCollection]::new()
[void]$eku.Add([System.Security.Cryptography.Oid]::new('1.3.6.1.5.5.7.3.1'))
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($eku,$false))
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509SubjectKeyIdentifierExtension]::new($req.PublicKey,$false))
$skiExt = $ca.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.14' } | Select-Object -First 1
if (-not $skiExt) { throw 'Existing CA subject key identifier missing.' }
$hex = [System.Security.Cryptography.X509Certificates.X509SubjectKeyIdentifierExtension]::new($skiExt,$false).SubjectKeyIdentifier
[byte[]]$ski = for ($i=0; $i -lt $hex.Length; $i+=2) { [Convert]::ToByte($hex.Substring($i,2),16) }
if ($ski.Length -gt 125) { throw 'Unexpected CA key identifier length.' }
[byte[]]$aki = @(0x30, ($ski.Length+2), 0x80, $ski.Length) + $ski
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509Extension]::new('2.5.29.35',$aki,$false))
$san = [System.Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
$san.AddDnsName('yorik-a.local')
$san.AddIpAddress([System.Net.IPAddress]::Parse('192.168.178.88'))
$san.AddIpAddress([System.Net.IPAddress]::Parse('192.168.10.1'))
$req.CertificateExtensions.Add($san.Build())
$from = [DateTimeOffset]::UtcNow.AddMinutes(-5)
$to = [DateTimeOffset]::UtcNow.AddDays(180)
$caUntil = ([DateTimeOffset]$ca.NotAfter).AddMinutes(-1)
if ($to -gt $caUntil) { $to = $caUntil }
if ($to -le $from) { throw 'CA validity insufficient.' }
[byte[]]$serial = New-Object byte[] 16
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($serial) } finally { $rng.Dispose() }
$serial[0] = ($serial[0] -band 0x7f) -bor 1
$leaf = $req.Create($ca,$from,$to,$serial)
[System.IO.File]::WriteAllBytes($Output,$leaf.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Cert))
Write-Host 'HOSTNAME_LEAF_SIGNED (existing CA, existing server public key, DNS + two IP SANs)'
