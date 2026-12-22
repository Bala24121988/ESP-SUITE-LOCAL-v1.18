# Run as the Windows user who will access ESP. The GUI requests PEM on stdout.
param([switch]$OutputPem)
$ErrorActionPreference = "Stop"
$deviceName = "ESP Admin $env:COMPUTERNAME"
$deviceCert = Get-ChildItem Cert:\CurrentUser\My | Where-Object {
    $_.FriendlyName -eq $deviceName -and $_.HasPrivateKey -and
    $_.NotBefore -le (Get-Date) -and $_.NotAfter -gt (Get-Date) -and
    ($_.EnhancedKeyUsageList.ObjectId -contains "1.3.6.1.5.5.7.3.2")
} | Sort-Object NotAfter -Descending | Where-Object {
    $rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($_)
    try {
        $rsa -is [System.Security.Cryptography.RSACng] -and
        $rsa.Key.Provider.Provider -eq "Microsoft Platform Crypto Provider" -and
        $rsa.Key.ExportPolicy -eq [System.Security.Cryptography.CngExportPolicies]::None
    } finally {
        if ($rsa) { $rsa.Dispose() }
    }
} | Select-Object -First 1
if (-not $deviceCert) {
    $deviceCert = New-SelfSignedCertificate -Type Custom -Subject "CN=$deviceName" -FriendlyName $deviceName -Provider "Microsoft Platform Crypto Provider" -KeyAlgorithm RSA -KeyLength 2048 -KeyExportPolicy NonExportable -KeyUsage DigitalSignature -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.2") -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddYears(1)
}
$body = [Convert]::ToBase64String($deviceCert.RawData, [Base64FormattingOptions]::InsertLineBreaks)
$pem = "-----BEGIN CERTIFICATE-----`r`n$body`r`n-----END CERTIFICATE-----`r`n"
if ($OutputPem) { Write-Output $pem; return }
$publicFile = Join-Path ([Environment]::GetFolderPath("Desktop")) "ESP-PC-$($deviceCert.Thumbprint).pem"
[IO.File]::WriteAllText($publicFile, $pem)
Write-Output "Give the public certificate to your ESP administrator: $publicFile"
