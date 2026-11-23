# NitiNidhi backend

The server behind the citizen app ([MOBILE_APP.md](MOBILE_APP.md)), the authority dashboard
([DASHBOARD.md](DASHBOARD.md)) and the phone line. It holds the data, applies the rules (who sees what, deadlines,
eligibility), runs the AI features on this machine where it can, and records certificates on a blockchain.

Code: `backend/mainBackend/` (Django project `mainBackend`, one app `core`). Related services in the repo:
`translator/` (the local GPU service), `main-ivr/` (the phone line) and `run/` (start/stop scripts).

---

## 1. Stack and services

| Part | What |
|---|---|
| Web framework | Django 6, Django REST Framework 3.18, SimpleJWT (access 1 day, refresh 7 days, rotated + blacklisted) |
| Database | PostgreSQL in Docker (`govnitnidhi-postgres`) |
| Background work | `manage.py run_scheduler` (jobs below), `manage.py translate_worker` (continuous translation) |
| Local AI service | `translator/server.py`, port 8090: IndicTrans2 translation, bge-m3 embeddings, bge-reranker-v2-m3, Whisper large-v3-turbo speech-to-text (GPU) |
| Language model | Google Gemini, only for writing Sahayak's answers, the phone line's questions and two narrow readers (voice typing when the local model is off or unsure, and Marathi; certificate photo). Never for translation. |
| Push | Expo push service (FCM on Android) |
| Phone | Twilio (calls, SMS), the `main-ivr` FastAPI server on port 8081 |
| Blockchain | Anvil (Foundry) in Docker on port 8545 by default; Polygon Amoy by settings |
| Public address | ngrok: one address for the dashboard (`/`), the API (`/api/...`) and the phone line (`/ivr/...`) |

`run\start-backend.ps1` starts all of it (Postgres, the chain, ngrok, Django, the scheduler, the translator and its
worker, the phone line) and points the app and the Twilio number at the current address. `run\stop-backend.ps1`
stops it all.

## 2. Code map (`core/`)

| Module | What it does |
|---|---|
| `models.py` | Every table (below). |
| `views.py`, `urls.py`, `serializers.py`, `permissions.py` | The REST API. |
| `accounts.py`, `panchayats.py` | Sign-up with email code, password reset, change password, Gram Panchayat logins. |
| `complaint_ai.py` | Category/urgency suggestions, danger words, repeat-report detection, "affects me too". |
| `scheme_rules.py`, `scheme_matching.py` | Eligibility text → criteria; ranking schemes for a profile; verdicts with reasons. |
| `scheme_sync.py`, `scheme_import.py` | New schemes from the configured sources; leads for officials. |
| `search_index.py`, `local_ai.py`, `assistant.py`, `assistant_help.py` | Hybrid scheme search and Sahayak. |
| `translation.py` | Hindi/Marathi for everything the app shows, through the local translator. |
| `notifications.py` | In-app notifications and phone pushes (quiet hours, morning summaries, channels). |
| `documents.py`, `credentials.py`, `merkle.py`, `chain.py`, `contracts/` | Certificates: PDF, signed credential, blockchain. |
| `files.py`, `photos.py`, `idempotency.py` | Private file links, photo cleaning, upload retries. |
| `voice.py`, `profile_scan.py` | Speech-to-text for phones without a recognizer (local Whisper first, Gemini when needed); profile from a certificate photo. |
| `ivr.py`, `calling.py`, `twilio_*.py` | The phone line's API, bulk calling, Twilio webhooks. |
| `jobs.py` | The scheduler's jobs. |
| `site.py` | Serves the built dashboard at `/`. |

## 3. Data model (main tables)

* **People and places**:
  * `User`, with a role: citizen, gram_panchayat_admin or zilla_parishad_admin. Officials have unique phone
    numbers and a `must_change_password` flag.
  * `Location`: a village or town, its panchayat name and taluka.
  * `CitizenProfile`: what scheme matching needs.
* **Complaints**:
  * `Complaint`: ticket `GP-2026-006`, category, priority, deadline (`due_at`), `escalated_to`, AI suggestions,
    `duplicate_of`, reports count.
  * `ComplaintAttachment` (photos), `ComplaintHistory` (every change), `ComplaintSupport` ("affects me too"),
    `ComplaintVector` (for repeat detection).
* **Schemes**: `Scheme` (with `criteria`), `SchemeDocument`, `SchemeBeneficiary`, `SavedScheme`, `SchemeFeed`,
  `SchemeLead`, `SchemeVector` (CPU embeddings), `SchemeEmbedding` (bge-m3 vectors).
* **Certificates**:
  * `IssuedDocument`: the facts hash is the lookup key (`blockchain_hash`). Its `metadata` holds the facts, the
    signed credential, the PDF's SHA-256 and the chain record.
  * `DocumentVerification`: every scan.
  * `ChainDeployment` and `ChainBatch`: the contract in use and every anchored batch.
* **Everything else**:
  * jobs: `JobVacancy`, `JobApplication`;
  * news: `NewsItem`, `NewsAttachment`;
  * notifications: `Notification`, `DeviceToken`, `PushTicket`;
  * calls: `BulkCallingCampaign`, `CampaignRecipient`, `CallLog`;
  * scheduler: `SchedulerSetting`, `JobRun`;
  * caches and receipts: `Translation`, `AssistantCache`, `UploadReceipt`;
  * sign-up and reset codes: `PasswordResetCode`, `EmailCode`.

## 4. API overview (`/api/...`)

| Area | Endpoints |
|---|---|
| Auth | `auth/token/` (+ `refresh/`, `verify/`), `auth/signup/code/`, `auth/password/forgot/`, `auth/password/reset/`, `auth/change-password/` |
| Resources (routers) | `users`, `locations`, `complaints` (+ `suggest/`, `{id}/photos/`, `{id}/support/`, `{id}/escalate/`), `documents` (+ `issue/`, `{id}/revoke/`, `{id}/credential/`), `schemes` (+ `search/`, `for-me/`, `check-eligibility/`, `{id}/save/`), `job-vacancies` (+ `{id}/apply/`), `job-applications`, `news`, `notifications`, `campaigns`, `scheme-feeds`, `scheme-leads`, `job-runs`, `metrics`, `activities` |
| App | `profile/`, `profile/scan/`, `voice/transcribe/`, `devices/register/`, `track/<ticket>/`, `dashboard/stats/` |
| Sahayak | `assistant/chat/` (whole answer), `assistant/chat/stream/` (NDJSON stream) |
| Public | `verify/<hash>/` (JSON for apps, a page for browsers), `verify/issuer/` (public signing key) |
| Files | `files/<signed token>/` (private photos and resumes) |
| Officials | `panchayat-accounts/`, `admin/scheduler/` (+ `run/`) |
| Phone line | `ivr/complaints/`, `ivr/status/`, `ivr/ask/`, `ivr/caller/`, `ivr/complaint-check/` (shared key, not a citizen login) |

Every list is scoped by role:
* a citizen sees only their own data;
* a Gram Panchayat sees its village (plus its escalated complaints, read-only);
* the Zilla Parishad sees the district.

Throttles per minute: auth 20, assistant 20, verify 60, track 30, scan 10, voice 30, phone line 120.

## 5. Complaints: routing, deadlines, AI help

1. **Filing**: from the app, the dashboard or the phone line.
   * The text gets an AI **category and urgency suggestion**: a classifier trained on a hand-labelled seed set
     in English, Hindi and Marathi plus every category an official confirmed, retrained weekly.
   * **Danger words** (a hanging wire, a gas leak) make it critical.
   * The same problem reported nearby is linked as a **repeat**, so resolving the first resolves all of them and
     tells everyone.
2. **Routing**: to the village's **Gram Panchayat**. If the village has no active GP login, it goes straight to
   the **Zilla Parishad**, so nothing sits unseen.
3. **Deadlines** by priority: critical 1 day, high 3, medium 7, low 14. The `sla` job **escalates** overdue
   complaints to the ZP. Manual escalation does the same. ZP admins get an alert either way.
4. **The citizen** is told every step (push and in-app), can rate a resolved complaint, and can reopen it.

## 6. Schemes and matching
* **Sources** (`scheme_sync.py`):
  * official press releases (PIB, Maharashtra DGIPR) and reputable news RSS become **leads** for officials, never
    shown to citizens directly;
  * a public dataset of myScheme scheme documents is imported incrementally (the last commit is remembered);
  * JSON feeds.

  myScheme's private API is never scraped.
* **Rules** (`scheme_rules.py`): eligibility text is turned into criteria (gender, age, income, category,
  occupation, disability, BPL, residence, state).
* **Matching** (`scheme_matching.py`): every scheme gets a verdict for the citizen (eligible / maybe /
  not eligible / family), with **reasons** (✓/✗ per rule). These drive "for you", the alerts and Sahayak's cards.

## 7. Search and Sahayak

### Finding schemes (`search_index.py`, `local_ai.py`)
A hybrid design, merged with **Reciprocal Rank Fusion** (k = 60):
1. **Keywords**: an in-memory BM25 index over each scheme's English text plus its stored Hindi and Marathi
   translations. It normalises Devanagari, matches 4-letter prefixes for inflections and uses trigrams for
   misspelt names.
2. **Meaning**: **bge-m3** vectors (multilingual; a Hindi question finds English text). One vector per scheme in
   `SchemeEmbedding`, built by `local_ai.index_schemes` (the scheme_sync and learning jobs top them up).
3. **Names**: exact names and abbreviations (PM-KISAN, PMAY, …).
4. The top 30 are **re-ranked** by **bge-reranker-v2-m3**, a cross-encoder that reads the question with each
   candidate.

Both models run in the local GPU service. When it is off, search falls back to a small multilingual MiniLM on the
CPU, and still answers.

**Help notes** (`assistant_help.py`: how to file a complaint, certificates, documents, helplines, fraud, jobs, …)
are matched by meaning, but each note also has `needs` words: a note is used only when the question names its
subject. "pmay" never gets the emergency numbers, and "money every year for farmers" never gets the certificate
how-to.

`manage.py assistant_eval` scores search on 74 labelled questions in English, Hindi, Marathi and romanised text
(`core/ml/data/assistant_eval.json`). Measured on the RTX 4050 laptop, 2,062 active schemes:

| | top 5 | first | MRR | right help note | wrong help note | p50 |
|---|---|---|---|---|---|---|
| keywords only | 83% | 40% | 0.57 | 100% | 0% | 28 ms |
| + meaning (bge-m3) | 81% | 42% | 0.58 | 89% | 0% | 67 ms |
| + re-ranker (normal) | **100%** | **65%** | **0.78** | 100% | 0% | 437 ms |

Before the help-note guards, 12% of scheme questions got a wrong help note.

### Answering (`assistant.py`)
1. **No language model for small things**:
   * greetings and thanks are answered at once;
   * follow-up chips carry an `{scheme, ask}` intent and are answered from the scheme data (documents, how to
     apply, eligibility, about).
2. **Cache**: an `AssistantCache` hit (exact or near-duplicate question, cosine ≥ 0.95) answers at once. The
   cache is keyed by language, profile signature and data version, and kept 24 h.
3. **Otherwise** the top 4 schemes and the right help note go to **Gemini**, with time limits: connect 3 s, first
   words 7 s, the whole answer 15 s. Only scheme facts and verdicts are sent, never the citizen's name, phone or
   profile. If it is slow or down, the answer comes from search instead.
4. **Streaming** (`assistant/chat/stream/`, `application/x-ndjson`) sends these events in order:
   * `stage` (searching / writing);
   * `cards` (as soon as they are found, with verdict reasons and documents);
   * `delta` (text pieces);
   * `done` (final answer, follow-up chips, mode).

   A small `NdjsonRenderer` lets clients that ask for that type in.

## 8. Certificates on a blockchain
Design follows **Blockcerts** (batch Merkle root anchored in one transaction, a proof per certificate) and **W3C
Verifiable Credentials 2.0**.

1. **Issue** (`documents.py`):
   * the facts are hashed: that hash is the QR link's key;
   * a PDF is drawn (logo, details, QR code), and its **SHA-256** kept;
   * a **Verifiable Credential** holds what is printed (the name, masked Aadhaar, type, authority, dates,
     details) plus the PDF's hash. It is signed with the issuer's **Ed25519** key using the Data Integrity
     **`eddsa-jcs-2022`** cryptosuite (`credentials.py`).

   The private key lives in `ISSUER_KEY_FILE` (`backend/mainBackend/keys/`, not in git). The public key is at
   `/api/verify/issuer/` as a Multikey (`z6Mk…`).
2. **Anchor** (`chain.py`, scheduler job `anchor`, every 2 min):
   * certificates not yet in the current contract are batched;
   * each leaf is `keccak256(credential hash ‖ PDF hash)`, and parents hash their two children in sorted order
     (OpenZeppelin-compatible);
   * the root goes on chain in **one transaction** to **`NitiNidhiRegistry`** (`contracts/NitiNidhiRegistry.sol`,
     Solidity 0.8.28, ABI and bytecode committed);
   * each certificate keeps its leaf, proof and root.

   **Only hashes go on chain.** A chain that was reset is noticed, and its batches are recorded again.
3. **Revoke**: the dashboard marks it; the next run calls `revoke(leaf, "revoked")` on chain.
4. **Verify** (`/api/verify/<hash>/`, the QR link): five checks, each passed, failed or "could not check":
   * *Signed by the issuing office*: the signature, and that the facts are unchanged;
   * *Part of a recorded batch*: the Merkle proof from the recomputed leaf;
   * *Recorded on the blockchain*: the root's block and time, read from the contract;
   * *Not revoked*: in the database and on chain;
   * *Within its validity*.

   The chain is asked **once per scan**: the contract's `check(proof, root, leaf)` re-checks the Merkle proof
   against its own record and returns inclusion, the record time and revocation together. It gets 4 seconds
   (`VERIFY_TIMEOUT_S`); if the node cannot be reached, the page says so and still shows the other checks. Visitors can **check a PDF
   file** on the page: it is hashed in their browser and compared, never uploaded. The page shows only the
   holder's first name and an initial. The full credential JSON is only for the holder and officials
   (`documents/{id}/credential/`).
5. **Contract**: `anchor`, `revoke`, `isRevoked`, `anchoredAt`, `verify(proof, root, leaf)` (checks a proof on
   chain) and `check(...)` (everything in one call). Only the issuing account can write.

**Setup**: `manage.py chain_setup` deploys the contract if this network has none (or it vanished after a reset),
then anchors what is waiting. `--status` shows what is recorded. Certificates issued before this design are
signed and anchored automatically. For **Polygon Amoy**, set in `backend/.env`:
* `CHAIN_RPC_URL=https://rpc-amoy.polygon.technology`
* `CHAIN_ID=80002`
* `CHAIN_PRIVATE_KEY` (a wallet with test POL from the faucet)
* `CHAIN_EXPLORER_URL=https://amoy.polygonscan.com`

Then run `chain_setup`; the verify page then links the transaction on the explorer. On the local chain (id
31337) Anvil's public test account is used; that key is refused on any other network.

## 9. Translation (`translation.py`, `translator/`)
Everything the app shows from the server (scheme names and details, news, jobs, notifications, Sahayak's cards) is
translated to Hindi and Marathi by **IndicTrans2** (AI4Bharat, distilled 200M) on this machine's GPU. Nothing
goes to an outside service.
* Pages wait at most a moment for missing text, then show English once. Missing text is queued urgently.
* `translate_worker` works through the backlog continuously. Long scheme details use 2 beams (2.1× faster, same
  quality on a 300-sentence check); short visible text uses 4.
* The engine sizes batches from free GPU memory: a token budget that shrinks after an out-of-memory error and
  grows back slowly. It is measured again after the search and speech models load, counting the memory PyTorch keeps
  cached for reuse as free (without that it fell to the 2,048-token floor and stayed there). Text kept in English (numbers it could not keep safely) is not retried until the engine
  changes.
* `translator/bench.py` measures sentences per second; `/health` shows the device, the GPU, stats and whether the
  search and speech models are loaded.

### Voice typing (`voice.py`, `translator/speech_model.py`)
For phones whose own recognizer is missing, the app records a few seconds and posts them to `voice/transcribe/`.
The recording is held in memory for that request only, never saved or logged.
1. **Whisper large-v3-turbo** on this machine (`POST /transcribe` on the local service; faster-whisper,
   CTranslate2 int8 on the GPU). The audio is decoded in memory, silence is cut (VAD), and the language is the app's
   (Hindi and Marathi users are taken at their word; in English the recording decides between the three).
   A short Devanagari prompt keeps Hindi out of Urdu letters. It answers with the text and a **confidence**
   (word-weighted token probability; Hindi or Marathi that came out in other letters counts as unsure).
2. **Gemini** is asked only when the local answer is unsure (confidence under 0.6), when the service is off, or
   for **Marathi**: Whisper writes Marathi the way it sounds (मानसा for माणसा) even when sure, so Gemini gets a
   short try (8 s, no retry) at a better text. If it fails, the local text is used and Gemini is skipped for a
   minute.

Measured on the RTX 4050 laptop with 20 Common Voice test clips (10 Hindi, 10 Marathi):

| | per clip | character errors, Hindi | Marathi |
|---|---|---|---|
| Whisper on the GPU (int8) | 0.56 s | 21% | 29% |
| Whisper on the CPU (int8, no GPU library) | 7-8 s | | |

On the CPU it is too slow to wait for, so the GPU path needs NVIDIA's cuBLAS 12 (`nvidia-cublas-cu12` in the
translator's environment). Without it the model still starts, on the CPU. `SPEECH_MODEL=0` leaves it out.
When this was measured, Gemini could not be compared: it timed out or answered "503 overloaded" for every clip.

## 10. Notifications
* Every event (complaint step, certificate ready, new matching scheme, job decision, news) becomes an in-app
  notification linked to its object, plus a phone push on the right Android channel.
* **Quiet hours** (9 pm–7 am, set by authorities) hold pushes until morning. Three or more held pushes become one
  summary, and anything already read in the app is skipped. **Urgent** news always goes out at once.
* `push_check` reads Expo's receipts and drops dead tokens.

## 11. The phone line (`main-ivr/`)
For citizens without the app, in Marathi, Hindi or English (the choice is remembered per caller, and a registered
citizen's app language is used). Twilio calls `/ivr/twiml` on the public address, and the FastAPI server walks the
caller through key-press menus spoken by one Google Chirp3-HD voice per language:
* **Schemes**, **services** and **documents**: spoken questions, answered by `ivr.ask` in the caller's language. The
  menu option is the `topic`: on the services and documents lines a matching help note (`assistant_help.py`: birth and
  death certificates, ration card, 7/12, Gram Panchayat certificates, Aadhaar, voter ID, job card, UDID, ...) wins over
  schemes. Gemini (`GEMINI_PHONE_MODEL`) may write the answer within `IVR_LLM_SECONDS` (5 s); otherwise the answer is
  built from our data: the note, or the schemes found (translated names and benefits, documents on the documents
  line). Weak search hits (below 0.4) are never read out. Follow-ups ("इसके लिए कौन से दस्तावेज़") use `last_scheme`.
* **New complaint**: fixed steps, no AI: problem -> village (picked out of the problem when said,
  `ivr/complaint-check/`) -> read back -> 1 / yes to file. Danger words get "call 112" first. The caller hears the
  ticket twice and gets it by SMS.
* **Status**: their last three complaints are read out.

It signs in to the backend with a shared key (`IVR_API_KEY`). A caller whose number belongs to a registered
citizen sees the complaint in their app.

## 12. Files, uploads and privacy
* **Uploads are idempotent**: the app sends `X-Idempotency-Key`, and `UploadReceipt` replays the first answer to a
  retry. Receipts are per person and endpoint, kept 7 days.
* **Photos** are re-encoded to JPEG ≤ 1600 px, which also drops EXIF/GPS. **Resumes** are checked by content
  (PDF, DOCX, DOC magic bytes, or an image) and saved under random names.
* **Private files** are reached through **signed links** (`django.core.signing`, 12 h). Images and PDFs are served
  inline, and frameable only by the same site.
* **Aadhaar** is never returned in full (masked everywhere) and never goes on chain.
* **Voice clips and certificate photos** are processed in memory and not stored. Aadhaar cards are refused by the
  profile scanner.
* **Secrets** live in `backend/.env` and `main-ivr/.env` only. The Firebase service account and the issuer key
  stay outside git. Gram Panchayat passwords go to `run/gp-credentials.csv` (gitignored) and are never printed.

## 13. Scheduler (`run_scheduler`, `jobs.py`)

| Job | Every | Does |
|---|---|---|
| `scheme_sync` | set by officials | new schemes and leads from the feeds; tops up search vectors |
| `sla` | set by officials | escalates overdue complaints, alerts the ZP |
| `reminders` | 60 min | reminders 7 days and 1 day before a saved scheme's deadline; closes past-deadline schemes |
| `learning` | weekly | retrains the complaint triage model on confirmed categories; search vectors |
| `push_check` | 30 min | Expo push receipts |
| `translate` | 5 min | the translation backlog (idle while `translate_worker` runs) |
| `anchor` | 2 min | certificates onto the blockchain, revocations, re-anchoring after a reset |

A Postgres advisory lock keeps a job from running twice. Every run is a `JobRun` row, and the dashboard shows them
(Scheme Watch → Schedule). On every tick the scheduler also starts calling campaigns whose time has come and, once
quiet hours end, sends the pushes that waited.

## 14. Running, testing, management commands

```powershell
powershell -ExecutionPolicy Bypass -File run\start-backend.ps1      # everything
cd backend\mainBackend
venv\Scripts\python manage.py test core                              # the whole suite
$env:CHAIN_E2E=1; venv\Scripts\python manage.py test core.test_chain_e2e   # against the running local chain
```

| Command | Purpose |
|---|---|
| `chain_setup [--redeploy\|--status]` | deploy the certificate registry, anchor what is waiting |
| `create_gp_accounts [--reset user]` | one Gram Panchayat login per village (random passwords → `run/gp-credentials.csv`) |
| `assistant_eval [--misses]` | score scheme search and Sahayak's routing on the labelled set |
| `build_scheme_index` | rebuild the CPU search vectors |
| `translate_worker` / `translate_content` | continuous / one-off translation of the backlog |
| `train_triage [--no-eval]` | retrain the complaint classifier |
| `run_scheduler`, `process_sla` | the scheduler; one SLA pass |
| `import_myscheme`, `seed_locations`, `seed_demo` | data setup |
