# Your own accounts and keys

Everything runs on this laptop. Only four outside services are involved, and each one should be **your** account:

| Service | Needed for | Cost |
|---|---|---|
| ngrok | phones and Twilio reaching this laptop | free |
| Twilio | the phone line, SMS (complaint numbers, "Forgot password" codes), the dashboard's call campaigns | pay-as-you-go (the free trial can't run the phone line, see 2b) |
| Google Gemini | Sahayak, document scan, voice typing fallback, complaint conversation on the phone line | free tier with daily limits |
| Expo + Firebase | push notifications on Android phones (optional) | free |
| Gmail | sign-up and "Forgot password" codes by email (section 6) | free |

```
phone app ──────────┐                        ┌─> Django backend  :8000   (everything except /ivr)
dashboard (local) ──┼─> https://<your ngrok> ┤
Twilio (calls) ─────┘        (run/ngrok.yml) └─> phone line      :8081   (/ivr/...)
```

Where the keys live:

| File | Keys |
|---|---|
| `backend\mainBackend\.env` | `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `IVR_API_KEY`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` |
| `main-ivr\.env` | `GEMINI_API_KEY`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `IVR_API_KEY` (same as the backend's) |
| `niti-nidhi-app\Nitinidhi\.env` | `EXPO_PUBLIC_DJANGO_URL`, `EXPO_PUBLIC_IVR_NUMBER`: both written by the start script, no secrets |
| ngrok's own config (`%LOCALAPPDATA%\ngrok\ngrok.yml`) | your ngrok authtoken |

The start script fills in the public address everywhere: Django, the phone line, the app's `.env` and your Twilio
number's webhook. You never paste the ngrok link by hand once your Twilio keys are in `main-ivr\.env`.

---

## 1. ngrok (required)

1. Sign up at https://dashboard.ngrok.com/signup. This laptop's ngrok is already signed in to your account. On another
   laptop, copy the token from https://dashboard.ngrok.com/get-started/your-authtoken and run
   `ngrok config add-authtoken <token>`.
2. **Your fixed address — done:** `https://achromatic-unelementary-heriberto.ngrok-free.dev` is set in `run\ngrok.yml`.
   (Without it ngrok hands out a new address on every start, and app builds and Twilio lose track of the laptop.)
   On a new account:
   - Open https://dashboard.ngrok.com/domains. If a domain is listed, copy it. If not, create one: free accounts
     get one, ending in `.ngrok-free.app` or `.ngrok-free.dev`.
   - In `run\ngrok.yml`, change `# url: https://your-domain.ngrok-free.app` to `url: https://<your domain>` (remove the `#`).
   - Restart: `run\stop-backend.ps1`, then `run\start-backend.ps1`.
3. Don't press **Start endpoint** on the domain in the ngrok dashboard. `run\start-backend.ps1` starts both
   endpoints from `run\ngrok.yml` on this laptop. A dashboard (cloud) endpoint on the same domain would clash with
   them: the tunnel can fail to come online, or traffic stops reaching the laptop and the /ivr routing. While the
   laptop is off, the dashboard shows the domain as offline, which is normal.
4. Free-plan limits: 20,000 requests and 1 GB a month, and up to 3 endpoints online (we use 2). Browsers see a
   one-time warning page; the app, Twilio and the dashboard are not affected.

## 2. Twilio (phone line, SMS, call campaigns)

**a. Sign up** at https://www.twilio.com/try-twilio with your own email and phone. Your phone number becomes a
verified number.

**b. Upgrade the account.** In the Console, click **Upgrade** and add a card and some balance. The free trial blocks
`<ConversationRelay>`, which the phone line uses for every spoken conversation. The trial also:
- gives you a shared number instead of your own,
- allows only Twilio's preset SMS texts,
- allows calls only to 5 verified phones in your sign-up country,
- expires after 30 days.

On a trial only the key-press menus would work.

**c. Buy a number:** Phone Numbers → Manage → **Buy a number**, choosing one with Voice and SMS.
- **Indian numbers** need registered-business documents (a regulatory bundle), so for a student project take a US
  number.
- **Calling a US number from India is an international call.** For testing, let Twilio ring you instead (step i).
  Incoming calls are free for you, and Twilio charges your balance.

**d. Allow India** (needed for "call me" tests, SMS and the dashboard's call campaigns):
- Voice → Settings → **Geo permissions**: tick India.
- Messaging → Settings → **Geo permissions**: tick India.

**e. Accept the AI terms for ConversationRelay:** Voice → Settings → General (on some consoles it's Privacy & Security).
Turn on **Predictive and Generative AI/ML Features Addendum** and save. Without it, conversations end with error 95250.

**f. Copy your keys** from the Console home page (Account Info):
- **Account SID** (starts with `AC`)
- **Auth Token** (click to show)
- your new **number**, written like `+15551234567`

**g. Paste them:**

`main-ivr\.env`
```
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_PHONE_NUMBER=+15551234567
```
`backend\mainBackend\.env`
```
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_FROM_NUMBER=+15551234567
```
Leave `TWILIO_BASE_URL` empty; the start script sets it.

**h. The "ngrok link in Twilio"** is your number's webhook:
- Where it lives: Phone Numbers → Manage → Active numbers → your number → Voice Configuration →
  **A call comes in**: Webhook, `https://<your ngrok address>/ivr/twiml`, HTTP POST.
- `run\start-backend.ps1` sets this for you on every start, using `main-ivr\twilio_setup.py webhook`.
- To set it by hand: paste the URL there and click Save.
- Check the result: `main-ivr\env\Scripts\python.exe main-ivr\twilio_setup.py check`. It shows the account type, the
  webhook and your verified phones.

**i. Try it.** Run `run\start-backend.ps1`, then either:
- dial your Twilio number, or
- run `main-ivr\env\Scripts\python.exe main-ivr\twilio_setup.py call +91XXXXXXXXXX` and answer the call.

Then press 1 for Hindi, 2 for complaints, 1 for a new complaint, and describe a problem and your village.

**Notes**
- **SMS to Indian numbers** from a foreign number can be delayed or filtered by Indian carriers (India's DLT rules).
  The call itself reads the complaint number out twice, so the SMS is a bonus. The app's "Forgot password?" code
  also goes by SMS; until Twilio is set up it is printed in the Django log instead (only while `DEBUG=True`).
- **Signature check:** Twilio signs every request with your Auth Token, and the phone line refuses anything else. If
  calls fail with "an application error has occurred", check `run\ivr.log` for "bad Twilio signature". That means the
  address Twilio called differs from `PUBLIC_URL`; restarting with the start script fixes it.
- **The previous team's Twilio keys** are in `main-ivr\previous\.env.previous-team`. They are not used anywhere now;
  delete that file when you no longer need it.

## 3. Google Gemini

1. Go to https://aistudio.google.com/apikey, sign in with your Google account, and click **Create API key**.
2. Paste the same key in both files:
   - `backend\mainBackend\.env`: `GEMINI_API_KEY=...`
   - `main-ivr\.env`: `GEMINI_API_KEY=...`
3. The key in the backend `.env` today was moved there from the old app `.env`, so it probably belongs to the previous
   team. Replace it with yours.
4. The free tier has a small daily limit per model, shared by Sahayak, document scan, the voice fallback and the phone
   line. For demos, turn on billing in AI Studio, or set `GEMINI_MODEL` to a model with a bigger free quota. When the
   limit is hit, Sahayak falls back to a plain scheme list and the phone line falls back to fixed questions, so
   nothing breaks.

## 4. The shared phone-line key (done)

`IVR_API_KEY` is a long random password that lets the phone line file complaints in the backend. It is already
generated and set in both `.env` files. To change it, put a new random string in both files and restart.

## 5. Expo and Firebase (push notifications on Android, optional)

The app works without this; only push notifications need it.

1. **Expo — done:** the app is linked to the Expo project `@swapniljadhav01/myapp` (`eas init`). The EAS command is
   `eas` (install once with `npm install -g eas-cli`); `npx eas ...` does not work because the package is `eas-cli`.
2. **Firebase — done:** project `niti-nidhi-app`, Android app `com.nitinidhi.app`, `google-services.json` in the app
   folder and in `android\app\`, the Google services Gradle plugin added.
3. **FCM key → Expo (you do this once):** Expo sends the pushes, so it needs the Firebase service account key. Either:
   - on the website: https://expo.dev → project **myapp** → **Credentials** → **Android** → `com.nitinidhi.app` →
     **FCM V1 service account key** → upload the `...firebase-adminsdk-....json` file; or
   - in a terminal in `niti-nidhi-app\Nitinidhi`: `eas credentials -p android` → pick a build profile (any) →
     **Google Service Account** → **Manage your Google Service Account Key for Push Notifications (FCM V1)** →
     **Set up** → **Upload a new service account key** → give the path to that file.
   Keep the key file out of the project folder: it is a password for your Firebase project.
4. Build a new app: `eas build -p android --profile preview` (or `npx expo run:android` with a phone on USB).
   - The cloud build does not get the app's `.env`. The backend address for builds is set in `eas.json`
     (`EXPO_PUBLIC_DJANGO_URL`). When you have the Twilio number, add `"EXPO_PUBLIC_IVR_NUMBER": "+1..."` next to it.
   - If the build fails at **Install dependencies** with "package.json and package-lock.json ... in sync": EAS uses
     npm 10 and this laptop has npm 12, which writes the lock file slightly differently. In the app folder run
     `npx npm@10.9.8 install --package-lock-only`, then build again.
5. Check it worked: the dashboard's Scheme Watch page has a **Phone push delivery** job. It reports how many pushes
   Google accepted, and says plainly if Expo still has no FCM key.

**When phones buzz:** updates appear in the app at once. Phone pushes wait during quiet hours (9 pm to 7 am by
default; officials change this in Scheme Watch → schedule) and go out in the morning, skipping anything already read;
three or more become one summary. Urgent news alerts always go out at once. Each kind (complaints, schemes, jobs,
news, certificates, urgent alerts) has its own Android channel, so people can mute one kind in phone settings.

The previous team's Firebase login code and packages (`firebase`, `@react-native-firebase/*`) have been removed; push
notifications don't need them. The `EXPO_PUBLIC_FIREBASE_*` lines in the app's `.env` (another project, "techfe…") and
`app/api/auth.js` (an old Node/Ollama setup) are no longer used by anything, so you can delete them.

## 6. Email (needed for app sign-up)

App sign-up checks each person's email with a 6-digit code, and "Forgot password?" emails a code when SMS (Twilio)
is not set up. Gmail sends these for free (about 500 emails a day).

1. Use a Gmail account for the app (a new one such as `nitinidhi.app@gmail.com` is best).
2. Turn on 2-Step Verification for it: https://myaccount.google.com/security
3. Create an App Password: https://myaccount.google.com/apppasswords. Name it "Niti Nidhi" and copy the 16 letters.
4. In `backend\mainBackend\.env`:
   ```
   EMAIL_HOST=smtp.gmail.com
   EMAIL_PORT=587
   EMAIL_USE_TLS=True
   EMAIL_HOST_USER=nitinidhi.app@gmail.com
   EMAIL_HOST_PASSWORD=abcdabcdabcdabcd
   ```
   (the App Password without spaces; mails go out as "Niti Nidhi <that address>")
5. Restart Django.

Until this is set, and only while `DEBUG=True`, the codes are printed in the Django window (or `run\django.err.log`)
as `SIGN-UP EMAIL CODE ...` and `PASSWORD RESET CODE ...`. With `DEBUG` off and no email, app sign-up is closed.

## Checklist

- [x] ngrok fixed domain in `run\ngrok.yml`
- [ ] Twilio upgraded, number bought, India allowed (voice and SMS), AI addendum accepted
- [ ] Twilio keys in `main-ivr\.env` and `backend\mainBackend\.env`
- [ ] your Gemini key in both `.env` files
- [ ] Gmail App Password in `backend\mainBackend\.env` (app sign-up codes)
- [ ] `run\start-backend.ps1` shows the phone line running and the Twilio webhook set
- [ ] restart Expo (`npx expo start -c`) after the address is written into the app's `.env`

Sources: [ngrok free plan limits](https://ngrok.com/docs/pricing-limits/free-plan-limits),
[ngrok domains](https://ngrok.com/docs/universal-gateway/domains),
[Twilio trial accounts](https://www.twilio.com/docs/usage/trials),
[Twilio TwiML allowed on trial](https://www.twilio.com/docs/usage/trials/try-out-voice),
[ConversationRelay onboarding](https://www.twilio.com/docs/voice/conversationrelay/onboarding),
[Twilio error 95250](https://www.twilio.com/docs/api/errors/95250),
[Twilio regulatory guidelines](https://www.twilio.com/en-us/guidelines/regulatory).
