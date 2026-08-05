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

# Keep the installer version identical to the package metadata; two sources of truth here
# means shipping a setup.exe whose version disagrees with the app it installs.
$version = (python -c "import importdoctor; print(importdoctor.__version__)").Trim()

if (Get-Command iscc -ErrorAction SilentlyContinue) {
    iscc /DAppVersion=$version packaging/importdoctor.iss
    Write-Host "Built Windows installer in dist/ (version $version)"
} else {
    Write-Host "Inno Setup (iscc) not found; bundle is at dist/ImportDoctor (skipping installer)"
    Write-Host "Install it from https://jrsoftware.org/isdl.php to produce a setup.exe"
}
