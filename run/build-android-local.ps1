# Builds the citizen app on this laptop, without waiting in the EAS queue.
#   .\run\build-android-local.ps1              release APK for today's phones (arm64)
#   .\run\build-android-local.ps1 -DevClient   the development build (dev client) instead
#   .\run\build-android-local.ps1 -AllAbis     also older phones and emulators (about 4x slower)
#
# Why the script: the project folder path is long, so some C++ build files of the native libraries (Reanimated,
# Worklets, ...) get paths over Windows' 260-character limit. The CMake 3.22 that Android uses by default comes with
# ninja 1.10, which cannot open such paths and stops with
#   ninja: error: manifest 'build.ninja' still dirty after 100 tries
# CMake 4.1.2 from the Android SDK comes with ninja 1.12, which can, as long as Windows long paths are switched on.
param([switch]$DevClient, [switch]$AllAbis, [string]$CMakeVersion = '4.1.2')
$ErrorActionPreference = 'Stop'

$app = (Resolve-Path (Join-Path $PSScriptRoot '..\niti-nidhi-app\Nitinidhi')).Path
$android = Join-Path $app 'android'
if (-not (Test-Path $android)) { throw 'There is no android folder yet: run "npx expo prebuild -p android" in the app folder first.' }

$longPaths = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -ErrorAction SilentlyContinue).LongPathsEnabled
if ($longPaths -ne 1) {
  throw 'Windows long paths are off. In a PowerShell opened as administrator run: Set-ItemProperty HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem LongPathsEnabled 1   then sign out and back in.'
}

$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } elseif ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk' }
if (-not (Test-Path (Join-Path $sdk 'platforms'))) {
  throw "No Android SDK at $sdk. Install it with Android Studio, or set ANDROID_HOME to where it is."
}
$env:ANDROID_HOME = $sdk
$cmake = Join-Path $sdk "cmake\$CMakeVersion"
if (-not (Test-Path (Join-Path $cmake 'bin\ninja.exe'))) {
  throw "CMake $CMakeVersion is not in the Android SDK. Install it in Android Studio: SDK Manager > SDK Tools > CMake (tick 'Show Package Details')."
}

# Where the SDK is, and that every native library uses this CMake (android/local.properties is local to this
# laptop and not in git; "expo prebuild --clean" deletes it, so it is written on every build).
$props = Join-Path $android 'local.properties'
$lines = @()
if (Test-Path $props) { $lines = @(Get-Content $props | Where-Object { $_ -notmatch '^\s*(cmake|sdk)\.dir\s*=' }) }
$lines += 'sdk.dir=' + ($sdk -replace '\\', '/')
$lines += 'cmake.dir=' + ($cmake -replace '\\', '/')
Set-Content -Path $props -Value $lines -Encoding ascii

Push-Location $android
try {
  # a Gradle left running by an earlier build keeps the old native build folders in use
  & .\gradlew.bat --stop | Out-Null

  # native build folders made by another CMake are thrown away once (they are rebuilt)
  $marker = Join-Path $android 'build\native-cmake-version.txt'
  $madeWith = if (Test-Path $marker) { (Get-Content $marker -Raw).Trim() } else { '' }
  if ($madeWith -ne $CMakeVersion) {
    $stale = @(Get-ChildItem (Join-Path $app 'node_modules') -Directory -Recurse -Depth 3 -Force -Filter '.cxx' -ErrorAction SilentlyContinue)
    $appCxx = Join-Path $android 'app\.cxx'
    if (Test-Path $appCxx) { $stale += Get-Item -Force $appCxx }
    if ($stale.Count) {
      Write-Host "Removing $($stale.Count) native build folder(s) made with another CMake..."
      $stale | ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
    }
    New-Item -ItemType Directory -Force (Split-Path $marker) | Out-Null
    Set-Content -Path $marker -Value $CMakeVersion
  }

  $task = if ($DevClient) { 'app:assembleDebug' } else { 'app:assembleRelease' }
  $abis = if ($AllAbis) { 'armeabi-v7a,arm64-v8a,x86,x86_64' } else { 'arm64-v8a' }
  Write-Host "Building $task for $abis ..."
  & .\gradlew.bat $task "-PreactNativeArchitectures=$abis"
  if ($LASTEXITCODE -ne 0) { throw "The build failed (Gradle exit code $LASTEXITCODE)." }

  $variant = if ($DevClient) { 'debug' } else { 'release' }
  $apk = Get-ChildItem (Join-Path $android "app\build\outputs\apk\$variant") -Filter *.apk |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
  Write-Host ''
  Write-Host "APK: $($apk.FullName)"
  Write-Host 'Install with the phone on USB (debugging on):'
  Write-Host "  adb install -r `"$($apk.FullName)`""
  Write-Host 'If it says INSTALL_FAILED_UPDATE_INCOMPATIBLE, the phone has the EAS-signed app: run'
  Write-Host '  adb uninstall com.nitinidhi.app   (signs you out of the app) and install again.'
} finally {
  Pop-Location
}
