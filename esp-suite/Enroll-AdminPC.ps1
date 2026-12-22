# Run once as the Windows user who will access ESP.
$ErrorActionPreference = "Stop"
$deviceCert = New-SelfSignedCertificate -Type Custom -Subject "CN=ESP Admin $env:COMPUTERNAME" -FriendlyName "ESP Admin $env:COMPUTERNAME" -Provider "Microsoft Platform Crypto Provider" -KeyAlgorithm RSA -KeyLength 2048 -KeyExportPolicy NonExportable -KeyUsage DigitalSignature -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.2") -CertStoreLocation Cert:\CurrentUser\My -NotAfter (Get-Date).AddYears(1)
$publicFile = Join-Path ([Environment]::GetFolderPath("Desktop")) "ESP-PC-$($deviceCert.Thumbprint).pem"
$body = [Convert]::ToBase64String($deviceCert.RawData, [Base64FormattingOptions]::InsertLineBreaks)
[IO.File]::WriteAllText($publicFile, "-----BEGIN CERTIFICATE-----`r`n$body`r`n-----END CERTIFICATE-----`r`n")
Write-Output "Give the public certificate to your ESP administrator: $publicFile"
