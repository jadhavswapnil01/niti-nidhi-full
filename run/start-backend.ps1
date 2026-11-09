# Starts everything that runs on this laptop: Postgres (Docker), ngrok (one public address), Django (port 8000),
# the background scheduler and the phone line (main-ivr, port 8081). Then points your Twilio number at it.
# Run from the repo root:  powershell -ExecutionPolicy Bypass -File run\start-backend.ps1
$root = Split-Path $PSScriptRoot
$be = Join-Path $root "backend\mainBackend"
$ivr = Join-Path $root "main-ivr"
$py = "$be\venv\Scripts\python.exe"
$ivrPy = "$ivr\env\Scripts\python.exe"

docker start govnitnidhi-postgres | Out-Null

# 1. ngrok first, so Django and the phone line can be told the public address
function Get-Tunnels { try { @((Invoke-RestMethod http://127.0.0.1:4040/api/tunnels -TimeoutSec 3).tunnels) } catch { @() } }
$tunnels = Get-Tunnels
if ($tunnels.Count -and -not ($tunnels | Where-Object { $_.name -eq "nitinidhi-ivr" })) {
  Write-Host "Restarting ngrok with the phone-line route (/ivr -> port 8081)..."
  Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-Sleep 2
  $tunnels = @()
}
if (-not $tunnels.Count) {
  $main = Join-Path $env:LOCALAPPDATA "ngrok\ngrok.yml"
  $ngrokArgs = "start nitinidhi nitinidhi-ivr --config `"$main`" --config `"$PSScriptRoot\ngrok.yml`" --log `"$PSScriptRoot\ngrok.log`""
  Start-Process -WindowStyle Hidden -FilePath "ngrok" -ArgumentList $ngrokArgs
  for ($i = 0; $i -lt 20 -and -not ($tunnels | Where-Object { $_.name -eq "nitinidhi" }); $i++) { Start-Sleep 1; $tunnels = Get-Tunnels }
}
$public = ($tunnels | Where-Object { $_.name -eq "nitinidhi" }).public_url
if (-not $public) { Write-Host "ngrok did not start - see run\ngrok.log (is your authtoken set? ngrok config add-authtoken <token>)" -ForegroundColor Red }

# child processes read these before their .env files (Django: QR codes and Twilio callbacks; IVR: Twilio webhooks)
$env:PUBLIC_BASE_URL = $public
$env:TWILIO_BASE_URL = $public
$env:PUBLIC_URL = $public

# 2. the authority dashboard: Django serves its built copy at the public address (and http://localhost:8000/).
#    Rebuilt only when its code changed since the last build.
$dash = Join-Path $root "Gov-Admin-Dashboard"
$built = Join-Path $dash "dist\index.html"
$newest = @(Get-ChildItem "$dash\src" -Recurse -File -ErrorAction SilentlyContinue) +
  @(Get-Item "$dash\index.html", "$dash\package.json", "$dash\vite.config.ts" -ErrorAction SilentlyContinue) |
  Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not (Test-Path $built) -or ($newest -and $newest.LastWriteTime -gt (Get-Item $built).LastWriteTime)) {
  Write-Host "Building the dashboard (about a minute)..."
  Push-Location $dash
  npm run build *> "$PSScriptRoot\dashboard-build.log"
  $dashOk = $LASTEXITCODE -eq 0
  Pop-Location
  if (-not $dashOk) { Write-Host "Dashboard build failed - see run\dashboard-build.log" -ForegroundColor Red }
}

# 3. Django and the scheduler
if (-not (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*manage.py*runserver*" })) {
  Start-Process -WindowStyle Hidden -FilePath $py -ArgumentList "manage.py","runserver","0.0.0.0:8000" -WorkingDirectory $be -RedirectStandardOutput "$PSScriptRoot\django.log" -RedirectStandardError "$PSScriptRoot\django.err.log"
} else { Write-Host "Django was already running (if the public address changed, run stop-backend.ps1 and start again)." }
# background jobs: scheme sync + new-scheme alerts (interval set by authorities in the dashboard, default 30 min),
# complaint deadline escalation (15 min) and saved-scheme deadline reminders (hourly)
if (-not (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*run_scheduler*" })) {
  Start-Process -WindowStyle Hidden -FilePath $py -ArgumentList "manage.py","run_scheduler" -WorkingDirectory $be -RedirectStandardOutput "$PSScriptRoot\scheduler.log" -RedirectStandardError "$PSScriptRoot\scheduler.err.log"
}

# 4. the phone line
if (-not (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*main2.py*" })) {
  Start-Process -WindowStyle Hidden -FilePath $ivrPy -ArgumentList "main2.py" -WorkingDirectory $ivr -RedirectStandardOutput "$PSScriptRoot\ivr.log" -RedirectStandardError "$PSScriptRoot\ivr.err.log"
} else { Write-Host "Phone line was already running (if the public address changed, run stop-backend.ps1 and start again)." }

# 5. keep the app pointed at this backend (and show the phone-line number in its Helpline screen)
function Set-EnvLine($file, $key, $value) {
  if (-not (Test-Path $file)) { return $false }
  $lines = @(Get-Content $file -Encoding UTF8)
  if ($lines -contains "$key=$value") { return $false }
  $lines = @($lines | Where-Object { $_ -notmatch "^$key=" }) + "$key=$value"
  [System.IO.File]::WriteAllLines($file, $lines, (New-Object System.Text.UTF8Encoding $false))
  return $true
}
$appEnv = Join-Path $root "niti-nidhi-app\Nitinidhi\.env"
$found = Select-String -Path "$ivr\.env" -Pattern "^TWILIO_PHONE_NUMBER=(\+\d+)" | Select-Object -First 1
$ivrNumber = if ($found) { $found.Matches[0].Groups[1].Value } else { "" }
$appChanged = $false
if ($public) { $appChanged = Set-EnvLine $appEnv "EXPO_PUBLIC_DJANGO_URL" $public }
if ($ivrNumber) { $appChanged = (Set-EnvLine $appEnv "EXPO_PUBLIC_IVR_NUMBER" $ivrNumber) -or $appChanged }

# 6. tell Twilio where to send calls (only when your Twilio keys are in main-ivr\.env)
$twilioSet = Select-String -Path "$ivr\.env" -Pattern "^TWILIO_ACCOUNT_SID=AC" -Quiet
if ($public -and $twilioSet) {
  & $ivrPy "$ivr\twilio_setup.py" webhook $public
} else { Write-Host "Twilio: keys not in main-ivr\.env yet - calls are off (see run\SETUP-YOUR-ACCOUNTS.md, step 2)." }

Start-Sleep 5
try { $h = Invoke-RestMethod http://localhost:8081/ivr/health -TimeoutSec 15 } catch { $h = $null }
Write-Host ""
Write-Host "Dashboard:        $public/   (on this laptop also http://localhost:8000/)"
Write-Host "Backend API:      $public/api/"
Write-Host "Public address:   $public"
if ($h) { Write-Host "Phone line:       running (backend reachable: $($h.backend), Gemini: $($h.gemini), Twilio: $($h.twilio))" }
else { Write-Host "Phone line:       not answering yet - see run\ivr.err.log" }
Write-Host "Twilio webhook:   $public/ivr/twiml  (HTTP POST)"
if ($appChanged) { Write-Host "App:              niti-nidhi-app\Nitinidhi\.env now uses $public - restart Expo (npx expo start -c) to pick it up" -ForegroundColor Yellow }
else { Write-Host "App:              already uses $public" }
