# NitiNidhi phone line (IVR)

For citizens without the app, or who find it hard to use: they call a phone number and use key presses and their voice.
`run\start-backend.ps1` starts it with everything else; accounts and keys: [../run/SETUP-YOUR-ACCOUNTS.md](../run/SETUP-YOUR-ACCOUNTS.md).

```
welcome.mp3   1 Hindi   2 English (English menus are spoken; the recordings are Hindi)
 └ menu.mp3   1 Government schemes  ─┐
              2 Complaints ── complaint_menu.mp3   1 New complaint (by voice)
              3 Government services  │                2 Status of my complaints (read out)
              4 Documents            │                9 Back
              9 Repeat               └─ spoken questions answered by Sahayak (press 9 for the menu)
```

- **New complaint:** Gemini asks for whatever is missing (the problem, the village), at most two questions. The
  complaint goes to the backend with the caller's number. The caller hears the complaint number twice and gets it by
  SMS. If Gemini is down or has no key, the line asks two fixed questions instead, and the backend picks the category.
- **Linked to the app:** when the caller's number belongs to a registered citizen, the complaint appears in their app.
  Otherwise it is kept under a "Phone caller" account with their number, and updates reach them by SMS.
- **Village:** said in Hindi or English ("हिंजवडी", "hinjavadi"), matched to the places in the backend. If no place
  matches, the complaint goes to the district office with the words kept in the description.
- **Status:** reads out the caller's last three complaints, with how far along each one is and its due date.
- **Schemes / services / documents:** Sahayak from the backend answers from the scheme database, in short spoken
  sentences, using the caller's profile when they are registered.

## Files

| File | What it is |
|---|---|
| `main2.py` | the server (FastAPI, port 8081, all routes under `/ivr`) |
| `.env` | your settings and keys (template: `.env.example`) |
| `twilio_setup.py` | `check` your Twilio account, set the number's `webhook`, or `call` your phone to test |
| `test_ivr.py` | checks without a phone: `env\Scripts\python.exe -m unittest test_ivr -v` |
| `audio/` | the team's Hindi recordings (welcome, menu, complaint menu) |
| `previous/` | the team's last version of `main2.py` and their old `.env` (other people's keys: delete it once you no longer need it) |
| `main.py`, `tp.py` | older experiments, not used |

## How it talks to the rest

| Twilio → this server (signed with your Twilio auth token; anything else is refused) | This server → backend (header `X-IVR-Key`) |
|---|---|
| `POST /ivr/twiml` call comes in (old address `POST /ivr` also works) | `POST /api/ivr/complaints/` file a complaint |
| `POST /ivr/language`, `/ivr/main-menu`, `/ivr/complaint-menu` key presses | `GET /api/ivr/status/?phone=` complaint status |
| `wss://…/ivr/ws` ConversationRelay (speech in, text out) | `POST /api/ivr/ask/` Sahayak answer |
| `POST /ivr/relay-done` after a conversation | |
| `GET /ivr/audio/*.mp3` the recordings, `GET /ivr/health` a quick check | |

## Changes from the team's version

- Uses your own accounts. Every address and key is in `.env`. Nothing is hardcoded: before, the code had someone
  else's backend URL, an expired login token, a made-up location ID, and a fixed citizen name and phone.
- All the menu options work now. Before, only 2 and 9 did; schemes, services, documents and complaint status did nothing.
  English callers get the same menus (before, they went straight to a general chatbot).
- A complaint is filed once (before, it was also sent again when the caller hung up) and asks for the village.
- Gemini is called directly with a current model (the old SDK and `gemini-1.5-flash` are retired).
- Twilio requests are signature-checked, and the conversation websocket only accepts calls this server set up.
- Speech recognition is fixed to Google (what the team tested). New Twilio accounts would otherwise use a different
  default recogniser.
- Pressing nothing replays a menu at most three times, then the call ends (before, it looped forever).

## Settings (`.env`)

| Key | Meaning |
|---|---|
| `PUBLIC_URL` | your ngrok address (the start script fills it each start) |
| `BACKEND_URL` | `http://localhost:8000` |
| `IVR_API_KEY` | same as `IVR_API_KEY` in `backend\mainBackend\.env` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | for the complaint conversation (empty = fixed questions) |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` | SMS, signature check, `twilio_setup.py` |
| `SAY_VOICE`, `TTS_PROVIDER`, `TTS_VOICE`, `TRANSCRIPTION_PROVIDER` | voices (defaults: Polly.Aditi for menus, the team's ElevenLabs voice for conversations, Google speech recognition) |
| `TWILIO_CHECK_SIGNATURE=false` | only for local testing without Twilio |

## Not done yet

- **Marathi:** the welcome recording offers only Hindi and English. Adding Marathi needs a new recording, plus a check
  that Twilio's speech recognition and voices handle Marathi well.
- **Recordings:** if the menu wording changes, re-record `menu.mp3` and `complaint_menu.mp3` (or switch them to `<Say>`
  text like the English menus).
