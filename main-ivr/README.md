# NitiNidhi phone line (IVR)

For citizens without the app, or who find it hard to use: they call a phone number and use key presses and their voice,
in **Marathi, Hindi or English**. `run\start-backend.ps1` starts it with everything else; accounts and keys:
[../run/SETUP-YOUR-ACCOUNTS.md](../run/SETUP-YOUR-ACCOUNTS.md).

```
first call:  Welcome   1 मराठी   2 हिंदी   3 English        (each option said in its own language)
next calls:  welcome in the language chosen last time (or a registered citizen's app language, with their name)

main menu    1 Government schemes ─────┐
             2 Complaints ── 1 New complaint (spoken, read back, confirmed)
             3 Government services ────┤ 2 Status of my complaints (read out)
             4 Documents & certificates┤ 9 Back
             0 Change language         └─ spoken questions answered by Sahayak
             9 Repeat                     (9 or * = main menu, 0 = hear the last answer again)
```

- **Questions (1, 3, 4):** the caller speaks; the backend answers from our own data in the caller's language: help notes
  on services and documents (birth/death and income/caste certificates, ration card, 7/12 and 8-A, Gram Panchayat
  certificates and taxes, marriage registration, Aadhaar, voter ID, MGNREGA job card, disability/UDID, Aaple Sarkar,
  electricity) and the scheme database (names, benefits, documents, translated by IndicTrans2). Gemini may write the
  answer if it replies within `IVR_LLM_SECONDS` (backend `.env`, default 5 s, model `GEMINI_PHONE_MODEL`); otherwise the
  answer from our data is read, so nobody waits 15 seconds. "एक पल रुकिए" is said after 1.2 s of waiting.
  Follow-ups work: "इसके लिए कौन से दस्तावेज़ चाहिए" is about the scheme just heard.
- **New complaint:** fixed steps, no AI to wait for: the caller describes the problem (the village is picked out if
  they said it), is asked for the village if not, hears it read back and presses 1 / says "हाँ / हो / yes" (2 / "no"
  to tell it again). Danger words (live wire, fire, ...) get "call 112" first. The caller hears the complaint number
  twice and gets it by SMS. The backend picks the category.
- **Linked to the app:** when the caller's number belongs to a registered citizen, the complaint appears in their app.
  Otherwise it is kept under a "Phone caller" account with their number, and updates reach them by SMS.
- **Village:** said in Marathi, Hindi or English ("हिंजवडी", "hinjavadi", "पौड गाव"), matched to the places in the
  backend. Everyday words are never taken for a village (पानी is not Pune). If no place matches, the complaint goes to
  the district office with the words kept in the description.
- **Status:** reads out the caller's last three complaints, how far along each one is and its due date.
- **Spoken commands, anywhere:** "मेनू / menu", "फिर से बोलिए / पुन्हा सांगा / repeat", "बस इतना ही / bye". In the
  question lines, "शिकायत दर्ज करनी है" switches to filing a complaint and "मेरी शिकायत की स्थिति" reads the status.
- **Silence:** after an answer, 8 s of silence -> "anything else?"; twice more -> back to the main menu. A silent menu is
  repeated twice, then the call ends politely. "नहीं" after "anything else?" ends the call.
- **When something fails:** backend down -> "no answer right now, ask again"; twice -> back to the menu. If the spoken
  part (ConversationRelay) fails twice in a call, the caller is told and the key-press parts keep working.

## Voices

Every prompt is spoken by **one Google Chirp3-HD voice per language** (`IVR_VOICE`, default `Aoede`, female), both the
menus (`<Say>`) and the conversation, so the line sounds like one person. No recordings are needed. Speech recognition:
Hindi Google `telephony`, Marathi Google `long`, English Deepgram `nova-3-general` (Twilio's own defaults for Marathi
and Indian English). Change any part per language in `.env` (see `.env.example`); `/ivr/health` lists what is in use.

**Recordings (optional):** to use a recorded human voice for a fixed prompt, put `audio/<lang>/<prompt>.mp3` (or
`.wav`, 8 kHz or more, mono) with `<lang>` = `mr`, `hi` or `en`; it is played instead of the voice. Prompts that can be
recorded: `welcome`, `choose`, `main_menu`, `complaint_menu`, `invalid`, `no_input`, `bye`, `tech`, `voice_down`,
`after`, `file_failed`, `to_complaint`, and the conversation greetings `schemes_hello`, `services_hello`,
`documents_hello`, `complaint_hello`. The exact words of each are in `TEXT` in `main2.py`. Answers, complaint
numbers and status are always spoken by the voice. The team's old Hindi recordings (`audio/*.mp3`) are no longer used:
they offer only Hindi and English.

## Files

| File | What it is |
|---|---|
| `main2.py` | the server (FastAPI, port 8081, all routes under `/ivr`) |
| `.env` | your settings and keys (template: `.env.example`) |
| `data/callers.json` | the language each caller chose, by a keyed hash of the number (gitignored) |
| `twilio_setup.py` | `check` your Twilio account, set the number's `webhook`, or `call` your phone to test |
| `test_ivr.py` | checks without a phone: `env\Scripts\python.exe -m unittest test_ivr -v` |
| `audio/` | optional recordings (`audio/<lang>/<prompt>.mp3`) |
| `previous/` | the team's last version of `main2.py` and their old `.env` (other people's keys: delete it once you no longer need it) |
| `main.py`, `tp.py` | older experiments, not used |

## How it talks to the rest

| Twilio → this server (signed with your Twilio auth token; anything else is refused) | This server → backend (header `X-IVR-Key`) |
|---|---|
| `POST /ivr/twiml` call comes in (old address `POST /ivr` also works) | `GET /api/ivr/caller/?phone=` registered? app language, first name |
| `POST /ivr/language`, `/ivr/main-menu`, `/ivr/complaint-menu`, `/ivr/after-filing` key presses | `POST /api/ivr/complaint-check/` village said? danger? |
| `wss://…/ivr/ws` ConversationRelay (speech in, text out) | `POST /api/ivr/complaints/` file a complaint |
| `POST /ivr/relay-done` after a conversation | `GET /api/ivr/status/?phone=` complaint status |
| `GET /ivr/audio/…` recordings, `GET /ivr/health` a quick check | `POST /api/ivr/ask/` answer (`topic`, `last_scheme`, `history`) |

## Settings (`.env`)

| Key | Meaning |
|---|---|
| `PUBLIC_URL` | your ngrok address (the start script fills it each start) |
| `BACKEND_URL` | `http://127.0.0.1:8000` |
| `IVR_API_KEY` | same as `IVR_API_KEY` in `backend\mainBackend\.env` |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER` | SMS, signature check, `twilio_setup.py` |
| `IVR_VOICE`, `SAY_VOICE_*`, `TTS_*_*`, `STT_*_*` | voices and speech recognition (see Voices) |
| `TWILIO_CHECK_SIGNATURE=false` | only for local testing without Twilio |

The phone line no longer calls Gemini itself (`GEMINI_*` in this `.env` is unused). Backend `.env`: `GEMINI_PHONE_MODEL`
(default `gemini-3.5-flash-lite`) and `IVR_LLM_SECONDS` (default 5).

## Changes from the team's version

- Uses your own accounts. Every address and key is in `.env`. Nothing is hardcoded: before, the code had someone
  else's backend URL, an expired login token, a made-up location ID, and a fixed citizen name and phone.
- All the menu options work, in Marathi, Hindi and English; services and documents questions get service answers.
- A complaint is filed once, after the caller confirms it, and asks for the village.
- Twilio requests are signature-checked, and the conversation websocket only accepts calls this server set up.
- Pressing nothing replays a menu at most twice, then the call ends (before, it looped forever).
