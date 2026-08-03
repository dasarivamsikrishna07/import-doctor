# Build a Windows installer for Import Doctor (Module 36).
# Requires: pyinstaller, and Inno Setup (iscc) on PATH. Authenticode signing runs only when
# SIGN_PFX / SIGN_PW are set (release secrets); otherwise an unsigned setup is produced.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

pyinstaller packaging/importdoctor.spec

if ($env:SIGN_PFX -and $env:SIGN_PW) {
    signtool sign /f $env:SIGN_PFX /p $env:SIGN_PW /fd SHA256 /tr http://timestamp.digicert.com `
        /td SHA256 dist/ImportDoctor/ImportDoctor.exe
}

if (Get-Command iscc -ErrorAction SilentlyContinue) {
    iscc packaging/importdoctor.iss   # Inno Setup script (references dist/ImportDoctor)
    Write-Host "Built Windows installer in dist/"
} else {
    Write-Host "Inno Setup (iscc) not found; bundle is at dist/ImportDoctor (skipping installer)"
}
