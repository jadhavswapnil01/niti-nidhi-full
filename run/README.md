# Running Niti Nidhi locally

Start **Docker Desktop** first (Postgres runs in it).

| Task | Command (from the repo root) |
|---|---|
| Start everything on this laptop (Postgres, Django, scheduler, phone line, ngrok) | `powershell -ExecutionPolicy Bypass -File run\start-backend.ps1` |
| Stop it all | `powershell -ExecutionPolicy Bypass -File run\stop-backend.ps1` |
| Open the authority dashboard | `https://<your ngrok address>/` (on this laptop also http://localhost:8000/). The start script rebuilds it when its code changed; by hand: `cd Gov-Admin-Dashboard` then `npm run build` |
| Work on the dashboard (live reload) | `cd Gov-Admin-Dashboard` then `npm run dev` → http://localhost:5173 |
| Start the citizen app | `cd niti-nidhi-app\Nitinidhi` then `npx expo start -c` (push notifications need `npx expo run:android` once) |

**First time on a new laptop or with new accounts:** follow [SETUP-YOUR-ACCOUNTS.md](SETUP-YOUR-ACCOUNTS.md)
(ngrok, Twilio, Gemini, Expo/Firebase: what to create and where each key goes).

One public address serves everything ([ngrok.yml](ngrok.yml)): `https://<your ngrok address>/ivr/...` goes to the phone
line (port 8081), everything else to Django (port 8000). Django answers `/api/...` (the backend), `/admin/`, `/media/`
and `/documents/`, and serves the built dashboard for every other path (`/`, `/login`, `/zilla-parishad/...`). Browsers
see ngrok's free-plan warning page once ("Visit Site"); the app and Twilio don't. The start script reads that address
from ngrok and
- gives it to Django (`PUBLIC_BASE_URL`, `TWILIO_BASE_URL`) and the phone line (`PUBLIC_URL`),
- writes it into the app's `.env` as `EXPO_PUBLIC_DJANGO_URL` (restart Expo when it says the address changed),
- points your Twilio number at `<address>/ivr/twiml` (when your Twilio keys are in `main-ivr\.env`).

The dashboard reads `VITE_API_URL` (default `http://localhost:8000/api`).

Logs are in this folder: `django.log`, `django.err.log`, `scheduler.log`, `scheduler.err.log`, `ivr.log`, `ivr.err.log`, `ngrok.log`.
Watch one live while the start script runs things in the background: `Get-Content run\django.err.log -Wait -Tail 40`
(Django writes its request log and errors to `django.err.log`).

## Running each part in its own window (to watch the logs)

First stop the background copies: `powershell -ExecutionPolicy Bypass -File run\stop-backend.ps1`. Windows lets two
servers share a port, so a second copy would quietly take half the requests. Then open one PowerShell window per
part, in this order. Each window shows that part's log; Ctrl+C stops it.

```powershell
# 1. database + ngrok (the ngrok window lists every request that comes in)
docker start govnitnidhi-postgres
ngrok start nitinidhi nitinidhi-ivr --config "$env:LOCALAPPDATA\ngrok\ngrok.yml" --config "C:\Users\swapn\Downloads\niti-nidhi-full\run\ngrok.yml"

# 2. Django: the backend and the dashboard
cd C:\Users\swapn\Downloads\niti-nidhi-full\backend\mainBackend
$env:PUBLIC_BASE_URL = "https://achromatic-unelementary-heriberto.ngrok-free.dev"; $env:TWILIO_BASE_URL = $env:PUBLIC_BASE_URL
.\venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000

# 3. background jobs: scheme sync, deadlines, reminders, morning pushes
cd C:\Users\swapn\Downloads\niti-nidhi-full\backend\mainBackend
$env:PUBLIC_BASE_URL = "https://achromatic-unelementary-heriberto.ngrok-free.dev"
.\venv\Scripts\python.exe manage.py run_scheduler

# 4. the phone line
cd C:\Users\swapn\Downloads\niti-nidhi-full\main-ivr
$env:PUBLIC_URL = "https://achromatic-unelementary-heriberto.ngrok-free.dev"
.\env\Scripts\python.exe main2.py
```

After changing dashboard code: `cd Gov-Admin-Dashboard` then `npm run build`, and reload the page (Django serves the
new build at once). Once your Twilio keys are in `main-ivr\.env`, point the number at this address once:
`main-ivr\env\Scripts\python.exe main-ivr\twilio_setup.py webhook https://achromatic-unelementary-heriberto.ngrok-free.dev`.

**Sign-up and password codes:** app sign-up emails a 6-digit code, and "Forgot password?" sends one by SMS or email
(set up Gmail in [SETUP-YOUR-ACCOUNTS.md](SETUP-YOUR-ACCOUNTS.md), section 6). Until then the codes appear in the
Django window (or `django.err.log`) as `SIGN-UP EMAIL CODE ...` and `PASSWORD RESET CODE ...`.

**Two kinds of account:** citizens use the app, officers use the dashboard. One mobile number may have one of each,
so an officer can sign up in the app with their own number; each side only signs in its own kind of account.

## Logins

| Who | Username / password |
|---|---|
| Zilla Parishad officer | `swapnil` / `Swapnil@123` (also `janhvi`, `yadhni`) |
| Gram Panchayat officer (demo, Hinjewadi) | `gp_demo` / `GpDemo@123` |
| Citizen (demo, in the app) | `citizen_demo` / `Citizen@123` |

Remove the demo data with `venv\Scripts\python manage.py seed_demo --remove`.

## Background jobs (the scheduler)

`start-backend.ps1` runs `manage.py run_scheduler`, which checks every 30 seconds:

| Job | How often | What it does |
|---|---|---|
| Scheme sync & alerts | set by the ZP in the dashboard (Scheme Watch → Schedule), default 30 min | reads official/news feeds into the review queue, imports dataset updates, alerts citizens whose profile matches new schemes |
| Complaint deadlines | 15 min (editable) | escalates complaints that missed their deadline to the Zilla Parishad |
| Deadline reminders | hourly | reminds citizens 7 days and 1 day before a saved scheme closes; closes expired schemes |
| Scheduled calls | every check | starts calling campaigns set to "At a set time" |
| Model upkeep | weekly | adds new complaints and schemes to the search index; retrains the complaint model when officials have confirmed new categories |

Run one job by hand: `venv\Scripts\python manage.py run_scheduler --job scheme_sync` (or `sla`, `reminders`, `learning`).
Schedule changes made in the dashboard apply on the next check; no restart needed.
After changing backend code, restart the scheduler (stop + start script); Django reloads by itself.

## Everyday commands (inside `backend\mainBackend`)

| Task | Command |
|---|---|
| Run tests | `venv\Scripts\python manage.py test core` |
| Create a staff login | `venv\Scripts\python manage.py createsuperuser`, then set its role in `/admin` |
| Seed Pune-district places (+ demo users with `--demo-users`) | `venv\Scripts\python manage.py seed_locations` |
| Import/refresh schemes from the community dataset | `venv\Scripts\python manage.py import_myscheme` |
| Build the scheme search index (assistant + scheme search; run once after deploying, then the scheduler keeps it fresh) | `venv\Scripts\python manage.py build_scheme_index` |
| Retrain the complaint model (category/priority suggestions) | `venv\Scripts\python manage.py train_triage` |

## AI features (Phase 2)

| Feature | Where | Needs |
|---|---|---|
| Complaint triage: suggested category and priority, danger words raise priority, same problem nearby is linked | app complaint form, dashboard complaint drawer | nothing extra (local model in `core/ml/artifacts/triage.joblib`) |
| Sahayak assistant: answers in English, Hindi or Marathi with scheme cards and "do you qualify" | app → Ask Sahayak | `GEMINI_API_KEY` for written answers; without it, it still finds schemes and help topics |
| Fill profile from a certificate photo (income, caste, ration card, 7/12) | app → My profile | `GEMINI_API_KEY`. Aadhaar is refused, the photo is not stored, and the citizen confirms every field |

Set these in `backend\mainBackend\.env` (never in the app's `.env`, which ships inside the app):
`GEMINI_API_KEY`, optional `GEMINI_MODEL` (default `gemini-3.6-flash`) and `GEMINI_THINKING` (default `minimal`).
The citizen's profile is never sent to Gemini: eligibility is worked out on our server.

Web preview of the app for testing: `npx expo start --web`. With `CI=1` set, Expo does not watch files, so restart it after edits.

## Voice (English, Hindi, Marathi)

| What | How it works |
|---|---|
| Voice mode | Asked on first run, or Menu → Voice mode (speed: slow/normal). Each screen says what it is, lists and answers are read out, and a big mic button takes commands ("योजना", "माझ्या तक्रारी", "मागे", "मदत"). Anything else goes to Sahayak, or becomes a complaint offer when it sounds like a problem. |
| Speaking instead of typing | Mics on the Sahayak chat, complaint title/description, search and the schemes search |
| Guided forms | "Report a problem by voice" (complaint) and "Answer by voice" (profile) ask one question at a time; nothing is sent or saved until the citizen says yes |
| Listening | The phone's own recognizer (Google on Android). If the phone has none or does not know the language, the app records a few seconds and `POST /api/voice/transcribe/` writes it down with Gemini. Audio is never stored. |
| Speaking | The phone's text-to-speech. Phones without a Marathi voice read Marathi with the Hindi voice; Menu shows how to install the Marathi voice. |

The voice features need a new app build (`npx expo run:android`): they add `expo-speech-recognition` and `expo-audio`.
The speech-service entries are already in `android/app/src/main/AndroidManifest.xml`. An older build keeps working but has no mic.

Gemini quota: the free tier has a small daily request limit per model, shared by Sahayak's written answers, certificate
scan and the voice fallback. When it runs out, Sahayak answers from search, and scan and the voice fallback say
"busy, try again later". For real use, enable billing on the Gemini key, or set `GEMINI_MODEL` to a model with a larger quota.

Scheme sources: only authorised government sites (PIB, Maharashtra DGIPR) and reputable news feeds. Headlines become
**leads** in Scheme Watch; nothing reaches citizens until an official adds it as a scheme. Schemes added or verified by
officials are never overwritten by imports.

Calls: with no Twilio keys in `backend\mainBackend\.env`, the dashboard's call campaigns run in **simulated** mode
(logged, nothing is dialled). Add `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM_NUMBER` for real calls;
`TWILIO_BASE_URL` comes from the start script.

## Phone line (main-ivr)

Citizens without the app call your Twilio number: Hindi or English menus, complaints filed by voice (linked to the
caller's app account when their number is registered), complaint status read out, and Sahayak answers about schemes,
services and documents. Complaint updates reach phone-only callers by SMS. Details: [main-ivr/README.md](../main-ivr/README.md).
The phone line signs in to the backend with `IVR_API_KEY` (same value in both `.env` files).

Map tiles come from OpenStreetMap (fine for office use). For heavy use set `VITE_MAP_TILE_URL` to your own tile server.








powershell -ExecutionPolicy Bypass -File C:\Users\swapn\Downloads\niti-nidhi-full\run\stop-backend.ps1
Then open one PowerShell window for each part, in this order:
# Window 1: database + ngrok (lists every incoming request)
docker start govnitnidhi-postgres
ngrok start nitinidhi nitinidhi-ivr --config "$env:LOCALAPPDATA\ngrok\ngrok.yml" --config "C:\Users\swapn\Downloads\niti-nidhi-full\run\ngrok.yml"

# Window 2: Django (backend + dashboard)
cd C:\Users\swapn\Downloads\niti-nidhi-full\backend\mainBackend
$env:PUBLIC_BASE_URL = "https://achromatic-unelementary-heriberto.ngrok-free.dev"; $env:TWILIO_BASE_URL = $env:PUBLIC_BASE_URL
.\venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000

# Window 3: background jobs
cd C:\Users\swapn\Downloads\niti-nidhi-full\backend\mainBackend
$env:PUBLIC_BASE_URL = "https://achromatic-unelementary-heriberto.ngrok-free.dev"
.\venv\Scripts\python.exe manage.py run_scheduler

# Window 4: phone line
cd C:\Users\swapn\Downloads\niti-nidhi-full\main-ivr
$env:PUBLIC_URL = "https://achromatic-unelementary-heriberto.ngrok-free.dev"
.\env\Scripts\python.exe main2.py
After you change dashboard code, run npm run build in Gov-Admin-Dashboard and reload the page.

To keep using the start script instead, you can watch the Django log live with Get-Content run\django.err.log -Wait -Tail 40. Both options are written down in run\README.md.