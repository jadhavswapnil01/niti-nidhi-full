# Starts everything that runs on this laptop: Postgres (Docker), the local blockchain for certificates (Anvil in
# Docker, port 8545), ngrok (one public address), Django (port 8000), the background scheduler, the translator
# (IndicTrans2, port 8090, this laptop only) and the phone line (main-ivr, port 8081). Then points your Twilio number
# at it.
# Run from the repo root:  powershell -ExecutionPolicy Bypass -File run\start-backend.ps1
$root = Split-Path $PSScriptRoot
$be = Join-Path $root "backend\mainBackend"
$ivr = Join-Path $root "main-ivr"
$py = "$be\venv\Scripts\python.exe"
$ivrPy = "$ivr\env\Scripts\python.exe"
$tr = Join-Path $root "translator"
$trPy = "$tr\.venv\Scripts\python.exe"

docker start govnitnidhi-postgres | Out-Null

# the local blockchain certificates are recorded on (backend core/chain.py). Made once; its state is kept in the
# Docker volume nitinidhi-chain, so certificates recorded before stay recorded. Image pinned by digest.
$anvilImage = "ghcr.io/foundry-rs/foundry@sha256:043752653d5be351c71709091b3db97c4421c907eb40ea294195e7f532aadf46"
docker inspect nitinidhi-chain *> $null
if ($LASTEXITCODE -ne 0) {
  docker run -d --name nitinidhi-chain -p 127.0.0.1:8545:8545 -v nitinidhi-chain:/data --user root $anvilImage `
    "anvil --host 0.0.0.0 --chain-id 31337 --state /data/anvil-state.json --state-interval 30" | Out-Null
} else { docker start nitinidhi-chain | Out-Null }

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

# 3b. the translator: Hindi and Marathi for everything the app shows (schemes, news, jobs, notifications).
#     Loads its model in about half a minute (on the GPU when there is one); Django waits for it by itself.
if (Test-Path $trPy) {
  if (-not (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*translator*server.py*" })) {
    Start-Process -WindowStyle Hidden -FilePath $trPy -ArgumentList "server.py" -WorkingDirectory $tr -RedirectStandardOutput "$PSScriptRoot\translator.log" -RedirectStandardError "$PSScriptRoot\translator.err.log"
  }
  # keeps the translator busy with old and new text all the time (it waits by itself until the model is loaded);
  # while it runs, the scheduler's own 5-minute translate job stays idle
  if (-not (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*translate_worker*" })) {
    Start-Process -WindowStyle Hidden -FilePath $py -ArgumentList "manage.py","translate_worker" -WorkingDirectory $be -RedirectStandardOutput "$PSScriptRoot\translate_worker.log" -RedirectStandardError "$PSScriptRoot\translate_worker.err.log"
  }
} else { Write-Host "Translator: not installed yet - see run\README.md (Translation). The app shows English until then." -ForegroundColor Yellow }

# 3c. certificates: deploy the registry contract if this chain has none yet, and record what is waiting
#     (afterwards the scheduler's `anchor` job does this every 2 minutes)
$chainOut = & $py "$be\manage.py" chain_setup 2>&1 | Select-Object -Last 1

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
try { $h = Invoke-RestMethod http://127.0.0.1:8081/ivr/health -TimeoutSec 15 } catch { $h = $null }
Write-Host ""
Write-Host "Dashboard:        $public/   (on this laptop also http://localhost:8000/)"
Write-Host "Backend API:      $public/api/"
Write-Host "Public address:   $public"
if ($h) { Write-Host "Phone line:       running (backend reachable: $($h.backend), Gemini: $($h.gemini), Twilio: $($h.twilio))" }
else { Write-Host "Phone line:       not answering yet - see run\ivr.err.log" }
# the models take a while to load: wait for the translator, then the search and speech models after it (up to
# ~90 s in all), so the lines below say what really happened instead of "loading"
$th = $null
$settled = { param($part) (-not $part) -or $part.ready -or $part.error }
for ($i = 0; $i -lt 30; $i++) {
  try { $th = Invoke-RestMethod http://127.0.0.1:8090/health -TimeoutSec 5 } catch { $th = $null }
  if (-not (Test-Path $trPy)) { break }
  if ($th -and $th.error) { break }
  if ($th -and $th.ready -and (& $settled $th.search) -and (& $settled $th.speech)) { break }
  Start-Sleep -Seconds 3
}
if ($th -and $th.ready -and $th.device -eq 'cuda') { Write-Host "Translator:       ready on the GPU ($($th.gpu))" }
elseif ($th -and $th.ready) { Write-Host "Translator:       ready on the CPU (slow: no CUDA graphics card found)" -ForegroundColor Yellow }
elseif ($th -and $th.error) { Write-Host "Translator:       could not load its model: $($th.error)" -ForegroundColor Yellow }
elseif ($th) { Write-Host "Translator:       still loading its model - check http://127.0.0.1:8090/health" }
elseif (Test-Path $trPy) { Write-Host "Translator:       starting - see run\translator.err.log" }
# search and speech models load after the translator; they are optional (the app falls back without them)
if ($th -and $th.search) {
  if ($th.search.ready) { Write-Host "Search models:    ready (bge-m3 + re-ranker)" }
  elseif ($th.search.error) { Write-Host "Search models:    not loaded ($($th.search.error)) - search uses the small CPU model" -ForegroundColor Yellow }
  else { Write-Host "Search models:    loading" }
}
if ($th -and $th.speech) {
  if ($th.speech.ready) { Write-Host "Voice typing:     Whisper ready on the $(if ($th.speech.device -eq 'cuda') { 'GPU' } else { 'CPU (slow: see run\README.md, Translation)' })" }
  elseif ($th.speech.error) { Write-Host "Voice typing:     Whisper not loaded ($($th.speech.error)) - Gemini is used" -ForegroundColor Yellow }
  else { Write-Host "Voice typing:     Whisper loading (Gemini is used until it is ready)" }
}
if ($chainOut -match "Anchoring|Deployed") { Write-Host "Blockchain:       local chain ready (certificates are recorded every 2 minutes)" }
else { Write-Host "Blockchain:       not ready ($chainOut) - is Docker running?" -ForegroundColor Yellow }
Write-Host "Twilio webhook:   $public/ivr/twiml  (HTTP POST)"
if ($appChanged) { Write-Host "App:              niti-nidhi-app\Nitinidhi\.env now uses $public - restart Expo (npx expo start -c) to pick it up" -ForegroundColor Yellow }
else { Write-Host "App:              already uses $public" }
