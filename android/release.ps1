# Checks ZeroKlip for Android and makes the file for a release in android\release\<version> (about 3 minutes).
#
#   powershell -ExecutionPolicy Bypass -File android\release.ps1
#
#   ZeroKlip-android-<version>.apk   for every phone with an ARM processor, with or without Google services
#   SHA256SUMS.txt                 so that people can check what they downloaded
#   mapping.txt                    keep this: it makes crash reports of this version readable
#
# Raise versionCode and versionName in app\build.gradle.kts before every release. README.md says what it needs, and about the key.
$ErrorActionPreference = "Stop"
$name, $allowed = "ZeroKlip", @("android.permission.INTERNET")

$local = Join-Path $PSScriptRoot "local.properties"
$sdk = if (Test-Path $local) { (Select-String -Path $local -Pattern '^sdk\.dir=(.+)$').Matches[0].Groups[1].Value -replace '\\(.)', '$1' } else { $env:ANDROID_HOME }
if (-not $sdk) { throw "No Android SDK found: set ANDROID_HOME, or sdk.dir in android\local.properties" }
$tools = (Get-ChildItem (Join-Path $sdk "build-tools") -Directory | Sort-Object { [version]($_.Name -replace '-.*') } | Select-Object -Last 1).FullName

$python = Join-Path $PSScriptRoot "..\backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
Push-Location (Join-Path $PSScriptRoot "..\backend")
try { & $python -m pytest -q tests\test_phone.py } finally { Pop-Location }
if ($LASTEXITCODE) { throw "A test failed: see above. Nothing was made." }
& (Join-Path $PSScriptRoot "gradlew.bat") -p $PSScriptRoot --console=plain :app:lintRelease :app:assembleRelease
if ($LASTEXITCODE) { throw "The build failed: see above. Nothing was made." }
$apk = Join-Path $PSScriptRoot "app\build\outputs\apk\release\app-release.apk"

# What the finished file may do, because a library could bring a permission in unnoticed
$asked = & (Join-Path $tools "aapt2.exe") dump permissions $apk | Select-String "^uses-permission: name='(.+?)'" | ForEach-Object { $_.Matches[0].Groups[1].Value }
$extra = @($asked | Where-Object { $_ -notin $allowed })
if ($extra) { throw "The app asks for more than it should: $($extra -join ', ')" }
$badging = & (Join-Path $tools "aapt2.exe") dump badging $apk
if ($badging -match "^application-debuggable") { throw "This is a debug build" }
$version = [regex]::Match($badging[0], "versionName='([^']+)'").Groups[1].Value

$release = Join-Path $PSScriptRoot "release\$version"
New-Item -ItemType Directory -Force $release | Out-Null
$file = Join-Path $release "$name-android-$version.apk"
Copy-Item $apk $file
Copy-Item (Join-Path $PSScriptRoot "app\build\outputs\mapping\release\mapping.txt") $release
[IO.File]::WriteAllText((Join-Path $release "SHA256SUMS.txt"), "$((Get-FileHash -Algorithm SHA256 $file).Hash.ToLower())  $(Split-Path -Leaf $file)`n")

$signer = & (Join-Path $tools "apksigner.bat") verify --print-certs $file
if ($LASTEXITCODE) { throw "The signature is not right" }
Write-Host "`n$name $version is ready: $file ($([math]::Round((Get-Item $file).Length / 1MB, 1)) MB)"
Get-Content (Join-Path $release "SHA256SUMS.txt")
$signer | Select-String "DN:|SHA-256 digest"
if (-not (Test-Path (Join-Path $PSScriptRoot "keystore.properties"))) { Write-Warning "It is signed with the test key of this computer. Use it only on your own phone." }
