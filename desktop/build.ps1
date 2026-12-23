# Builds the Windows desktop app into desktop\dist:
#   ZeroKlip\ZeroKlip.exe              the app, ready to run
#   ZeroKlip-<version>-windows.zip     the same folder, to share
#   ZeroKlip-<version>-setup.exe       an installer, if Inno Setup 6 is found (https://jrsoftware.org/isinfo.php)
# Needs Python 3.11 or newer. The web app is taken from frontend\dist: run "npm run build" there first if you changed it.
param([string]$InnoSetup = "")
$ErrorActionPreference = "Stop"
$desktop = $PSScriptRoot
$python = Join-Path $desktop ".venv\Scripts\python.exe"

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE" }
}

if (-not (Test-Path $python)) { Invoke-Checked "python" @("-m", "venv", (Join-Path $desktop ".venv")) }
Invoke-Checked $python @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", (Join-Path $desktop "requirements.txt"))
Invoke-Checked $python @("-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
    "--distpath", (Join-Path $desktop "dist"), "--workpath", (Join-Path $desktop "build"), (Join-Path $desktop "zeroklip.spec"))

$app = Join-Path $desktop "dist\ZeroKlip"
$version = (Get-Item (Join-Path $app "ZeroKlip.exe")).VersionInfo.ProductVersion.Trim()
$zip = Join-Path $desktop "dist\ZeroKlip-$version-windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($app, $zip, [IO.Compression.CompressionLevel]::Optimal, $true)
Write-Host "Built $zip"

if (-not $InnoSetup) {
    $InnoSetup = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($InnoSetup) {
    Invoke-Checked $InnoSetup @("/Qp", "/DAppVersion=$version", (Join-Path $desktop "installer.iss"))
    Write-Host "Built $(Join-Path $desktop "dist\ZeroKlip-$version-setup.exe")"
} else {
    Write-Host "Inno Setup 6 was not found, so no installer was made."
}
