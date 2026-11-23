# Running Niti Nidhi locally

Start **Docker Desktop** first (Postgres runs in it).

| Task | Command (from the repo root) |
|---|---|
| Start everything on this laptop (Postgres, the local blockchain, Django, scheduler, translator, phone line, ngrok) | `powershell -ExecutionPolicy Bypass -File run\start-backend.ps1` |
| Stop it all | `powershell -ExecutionPolicy Bypass -File run\stop-backend.ps1` |
| Open the authority dashboard | `https://<your ngrok address>/` (on this laptop also http://localhost:8000/). The start script rebuilds it when its code changed; by hand: `cd Gov-Admin-Dashboard` then `npm run build` |
| Work on the dashboard (live reload) | `cd Gov-Admin-Dashboard` then `npm run dev` → http://localhost:5173 |
| Start the citizen app | `cd niti-nidhi-app\Nitinidhi` then `npx expo start -c` (push notifications need `npx expo run:android` once) |
| Build the app APK on this laptop (no EAS queue) | `powershell -ExecutionPolicy Bypass -File run\build-android-local.ps1` (add `-DevClient` for the development build, `-AllAbis` for old phones/emulators). Uses the Android SDK's CMake 4.1.2: the older CMake's ninja fails on this folder's long paths with "build.ninja still dirty after 100 tries". Close VS Code's Java/Gradle extension while it builds so two Gradles don't work on the project at once |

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

Logs are in this folder: `django.log`, `django.err.log`, `scheduler.log`, `scheduler.err.log`, `translator.log`, `translator.err.log`, `translate_worker.log`, `ivr.log`, `ivr.err.log`, `ngrok.log`.
Watch one live while the start script runs things in the background: `Get-Content run\django.err.log -Wait -Tail 40`
(Django writes its request log and errors to `django.err.log`).

## Running each part in its own window (to watch the logs)

First stop the background copies: `powershell -ExecutionPolicy Bypass -File run\stop-backend.ps1`. Windows lets two
servers share a port, so a second copy would quietly take half the requests. Then open one PowerShell window per
part, in this order. Each window shows that part's log; Ctrl+C stops it.

```powershell
# 1. database, the local blockchain, ngrok (the ngrok window lists every request that comes in)
docker start govnitnidhi-postgres
docker start nitinidhi-chain        # made by start-backend.ps1 the first time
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
| Gram Panchayat officers (one per village) | `gp_<village>`; passwords in `run\gp-credentials.csv` (private, gitignored). Each must set their own at the first sign-in. The ZP can make one or reset a password on *Panchayat accounts* |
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
| Translation | every 5 min (up to 4 min a run) | translates new or changed schemes, news, jobs, notifications and official replies into Hindi and Marathi; idle while `translate_worker` runs (the start script starts it) |
| Certificates on the blockchain | 2 min | records new certificates in one Merkle batch, records revocations, re-records batches a reset chain lost |

Run one job by hand: `venv\Scripts\python manage.py run_scheduler --job scheme_sync` (or `sla`, `reminders`, `learning`, `translate`, `anchor`).
Schedule changes made in the dashboard apply on the next check; no restart needed.
After changing backend code, restart the scheduler (stop + start script); Django reloads by itself.

## Translation (Hindi and Marathi)

The app gets schemes, news, jobs, notifications and officials' replies in the citizen's language. They are
translated on this laptop by [translator/](../translator/server.py), which runs AI4Bharat's **IndicTrans2**
(open source, MIT licence; English to Hindi and Marathi) on the GPU when there is one, and stored in the database,
so each text is translated once. Nothing goes to an outside service. The dashboard keeps showing English.

- Pages: what is not translated yet is translated while the page loads (at most `TRANSLATE_WAIT_SECONDS`, 8 s),
  the rest is shown in English that once and caught up in the background.
- New data (scraped schemes, new news and jobs, edited text): `manage.py translate_worker`, which the start script
  keeps running and which works through the backlog all the time (the scheduler's 5-minute job covers for it when
  it is not running).
- Push notifications go out in each citizen's saved language.

Install once (about 4 GB: PyTorch with CUDA, then the model on first start):

```powershell
py -3.13 -m venv translator\.venv
translator\.venv\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu130
translator\.venv\Scripts\python -m pip install -r translator\requirements.txt
```

(No NVIDIA GPU: leave out `--index-url ...`; it runs on the CPU, several times slower.) The start script then starts
it. Translate everything that is already there in one go (safe to stop and run again; done texts are skipped):
`venv\Scripts\python manage.py translate_content` inside `backend\mainBackend`. Check it:
`Invoke-RestMethod http://127.0.0.1:8090/health`. Django finds it at `TRANSLATOR_URL` (default
`http://127.0.0.1:8090`; empty turns translation off).

The same service also runs the **search models** for Sahayak and scheme search: BAAI **bge-m3** (meaning search) and
**bge-reranker-v2-m3** (re-ranking), about 2.3 GB each, downloaded once on first start. `/health` shows them under
`search`. Without them (service off, or `SEARCH_MODELS=0` for a machine without the memory), search falls back to
the smaller CPU model by itself. After a big scheme import, build their vectors once:
`venv\Scripts\python manage.py shell -c "from core import local_ai; print(local_ai.index_schemes())"`
(the scheme sync and weekly jobs keep them up to date).

It also runs **Whisper large-v3-turbo** for voice typing on phones without their own speech recognizer (about
1.6 GB, downloaded once; `/health` shows it under `speech`). On the GPU it needs NVIDIA's cuBLAS 12:
`translator\.venv\Scripts\python -m pip install nvidia-cublas-cu12==12.8.4.1` (568 MB; if pip is slow, download
the wheel from PyPI some other way and install the file). Without it Whisper runs on the CPU, about 7 s a clip.
`SPEECH_MODEL=0` leaves it out; voice typing then goes to Gemini.

**Optional models that need a Hugging Face account** (AI4Bharat shares them only after you accept their terms):
1. Sign in once: `translator\.venv\Scripts\hf auth login`. A *fine-grained* token needs the permission "Read access
   to contents of all public gated repos you can access".
2. Open each page while signed in to huggingface.co and accept its terms (or request access):
   * https://huggingface.co/datasets/ai4bharat/BPCC - AI4Bharat's own faster (CTranslate2) build of the translator;
   * https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual - speech-to-text made for Indian
     languages, likely better than Whisper for Marathi.

   Until a page says you have access, its files answer "403 ... not in the authorized list" (only the README is
   open to everyone).

## Certificates on the blockchain

Every certificate is signed (Ed25519 credential) and its fingerprint is recorded on a blockchain a few minutes after
it is issued. The QR code on the certificate opens a page that shows each check. See
[docs/BACKEND.md](../docs/BACKEND.md), section 8.

- The chain: **Anvil** (Foundry) in Docker, container `nitinidhi-chain`, http://127.0.0.1:8545, chain id 31337.
  Its state is kept in the Docker volume `nitinidhi-chain`. The start script creates and starts it, then runs
  `manage.py chain_setup` (deploys the registry contract if needed, records what is waiting).
- Status: `venv\Scripts\python manage.py chain_setup --status`
- The issuer's signing key: `backend\mainBackend\keys\issuer_ed25519.pem` (made on first use, not in git). **Back
  it up**: without it, new certificates get a new key.
- Test against the real chain: `$env:CHAIN_E2E=1; venv\Scripts\python manage.py test core.test_chain_e2e`
- Polygon Amoy testnet instead: in `backend\.env` set `CHAIN_RPC_URL=https://rpc-amoy.polygon.technology`,
  `CHAIN_ID=80002`, `CHAIN_PRIVATE_KEY=<a wallet funded from the Amoy faucet>`,
  `CHAIN_EXPLORER_URL=https://amoy.polygonscan.com`, then run `chain_setup`.

## Everyday commands (inside `backend\mainBackend`)

| Task | Command |
|---|---|
| Run tests | `venv\Scripts\python manage.py test core` |
| Create a staff login | `venv\Scripts\python manage.py createsuperuser`, then set its role in `/admin` |
| Seed Pune-district places (+ demo users with `--demo-users`) | `venv\Scripts\python manage.py seed_locations` |
| Import/refresh schemes from the community dataset | `venv\Scripts\python manage.py import_myscheme` |
| Build the scheme search index (assistant + scheme search; run once after deploying, then the scheduler keeps it fresh) | `venv\Scripts\python manage.py build_scheme_index` |
| Retrain the complaint model (category/priority suggestions) | `venv\Scripts\python manage.py train_triage` |
| Make Gram Panchayat logins for villages without one (or `--reset gp_<village>`) | `venv\Scripts\python manage.py create_gp_accounts` |
| Score Sahayak's scheme search on the labelled questions | `venv\Scripts\python manage.py assistant_eval --misses` |
| Certificates on the blockchain: what is recorded | `venv\Scripts\python manage.py chain_setup --status` |
| The app's logic tests (in `niti-nidhi-app\Nitinidhi`) | `npm run test:logic` |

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

Citizens without the app call your Twilio number: Marathi, Hindi or English menus, complaints filed by voice (read back
and confirmed, linked to the caller's app account when their number is registered), complaint status read out, and
answers about schemes, services and documents in the caller's language. Complaint updates reach phone-only callers by SMS. Details: [main-ivr/README.md](../main-ivr/README.md).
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