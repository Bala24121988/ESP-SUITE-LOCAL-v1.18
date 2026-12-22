$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
& $compiler /nologo /target:winexe /optimize+ /out:ESP-PC-Enrollment.exe /resource:Enroll-AdminPC.ps1,Enrollment.ps1 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll AdminPCEnrollment.cs
if ($LASTEXITCODE) { exit $LASTEXITCODE }
