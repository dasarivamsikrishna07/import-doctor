# Build a Windows installer for Import Doctor (Module 36).
# Requires: pyinstaller, and Inno Setup. Authenticode signing runs only when SIGN_PFX / SIGN_PW
# are set (release secrets); otherwise an unsigned setup is produced.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Invoke-Native {
    <#
        .SYNOPSIS
        Run a native executable, failing on its exit code rather than on its stderr output.

        PyInstaller, signtool and ISCC all write progress to stderr. Under
        $ErrorActionPreference = "Stop" PowerShell turns any native stderr line into a
        terminating error, so this script died on PyInstaller's first INFO line and had never
        completed a build. Native tools report failure through the exit code; trust that.
    #>
    param(
        [Parameter(Mandatory)][string]$Exe,
        [string[]]$Arguments = @()
    )
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Exe @Arguments
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($LASTEXITCODE -ne 0) {
        throw "$(Split-Path -Leaf $Exe) failed with exit code $LASTEXITCODE"
    }
}

function Resolve-Tool {
    <# First of $Candidates that exists, or $null. #>
    param([Parameter(Mandatory)][string[]]$Candidates)
    foreach ($candidate in $Candidates) {
        $found = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($found) { return $found.Source }
    }
    return $null
}

Write-Host "==> Building the application bundle"
Invoke-Native -Exe "pyinstaller" -Arguments @("--noconfirm", "packaging/importdoctor.spec")

if ($env:SIGN_PFX -and $env:SIGN_PW) {
    Write-Host "==> Signing the executable"
    Invoke-Native -Exe "signtool" -Arguments @(
        "sign", "/f", $env:SIGN_PFX, "/p", $env:SIGN_PW, "/fd", "SHA256",
        "/tr", "http://timestamp.digicert.com", "/td", "SHA256",
        "dist/ImportDoctor/ImportDoctor.exe"
    )
} else {
    Write-Host "==> SIGN_PFX / SIGN_PW not set; producing an unsigned build"
}

# Keep the installer version identical to the package metadata; two sources of truth here
# means shipping a setup.exe whose version disagrees with the app it installs.
$version = (& python -c "import importdoctor; print(importdoctor.__version__)").Trim()
if (-not $version) { throw "Could not read importdoctor.__version__" }

# Look beyond PATH: winget installs Inno Setup per-user under LOCALAPPDATA without adding it to
# PATH, so a PATH-only check reported "not found" on a machine that had it, and the build exited
# 0 having quietly produced no installer at all.
$iscc = Resolve-Tool -Candidates @(
    "iscc",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)

if (-not $iscc) {
    Write-Host "Inno Setup (ISCC.exe) not found; bundle is at dist/ImportDoctor (skipping installer)"
    Write-Host "Install it from https://jrsoftware.org/isdl.php to produce a setup.exe"
    return
}

# The repository copy of the EULA carries a "NOTE FOR THE OWNER" block reminding us what a
# solicitor still has to check. That is for us, not for the customer, who otherwise reads at the
# licence-acceptance step that the agreement they are accepting is an unreviewed draft. Ship the
# agreement, keep the note.
Write-Host "==> Preparing the customer copy of the licence agreement"
$eulaSource = Join-Path (Get-Location) "EULA.txt"
$eulaShipped = Join-Path (Get-Location) "dist/EULA.txt"
$eulaText = Get-Content $eulaSource -Raw
$marker = "NOTE FOR THE OWNER"
$cut = $eulaText.IndexOf($marker)
if ($cut -ge 0) {
    # Drop the separator line immediately above the marker as well.
    $before = $eulaText.Substring(0, $cut)
    $lastRule = $before.LastIndexOf("`n---")
    if ($lastRule -ge 0) { $before = $before.Substring(0, $lastRule) }
    $eulaText = $before.TrimEnd() + "`r`n"
    Write-Host "    owner note removed from the shipped copy"
}
New-Item -ItemType Directory -Force -Path (Split-Path $eulaShipped) | Out-Null
Set-Content -Path $eulaShipped -Value $eulaText -Encoding utf8 -NoNewline
if ((Get-Content $eulaShipped -Raw) -match $marker) {
    throw "the shipped EULA still contains the owner note"
}

Write-Host "==> Compiling the installer ($version)"
Invoke-Native -Exe $iscc -Arguments @("/DAppVersion=$version", "packaging/importdoctor.iss")

$setup = "dist/ImportDoctor-$version-Setup.exe"
if (-not (Test-Path $setup)) {
    throw "Inno Setup reported success but $setup is not there"
}
$size = [math]::Round((Get-Item $setup).Length / 1MB, 1)
Write-Host "==> Built $setup ($size MB)"
