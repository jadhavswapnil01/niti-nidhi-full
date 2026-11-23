# NitiNidhi citizen app

The phone app citizens use to find government schemes they qualify for, report problems in their village and follow
them, get their certificates, see local jobs and news, and ask **Sahayak**, the in-app assistant. It works in English,
Hindi and Marathi, can be used fully by voice, and is built for low-end Android phones on weak village internet.

Code: `niti-nidhi-app/Nitinidhi/`. It talks only to the Django backend (see [BACKEND.md](BACKEND.md)); no AI keys
or secrets ship inside the app.

---

## 1. Stack

| Part | What | Version |
|---|---|---|
| Framework | Expo SDK (managed + a committed `android/` project) | 57 |
| UI runtime | React Native, New Architecture (Fabric), Hermes | 0.86 |
| React | React 19 with the **React Compiler** on (`app.json` → `experiments.reactCompiler`) | 19.2 |
| Navigation | `expo-router` for the outer stack; the app's own tab pager and screen stack inside it | 57 |
| Gestures / animation | `react-native-gesture-handler`, `react-native-reanimated` (UI-thread swipes) | 2.32 / 4.5 |
| Voice | `expo-speech-recognition` (listening), `expo-speech` (speaking), `expo-audio` (recording for the server fallback) | |
| Photos | `expo-image-picker`, `expo-image-manipulator` (resize + JPEG before upload) | |
| Push | `expo-notifications` (Expo push service → FCM on Android) | |
| QR | `react-native-qrcode-svg` | |
| Storage | `@react-native-async-storage/async-storage` (tokens, language, theme, voice settings) | |

Android package: `com.nitinidhi.app`; the phone shows the name **NitiNidhi** (`app.json` `name`,
`android/.../strings.xml`). The Expo slug stays `myapp` so the EAS project link keeps working.

## 2. Layout of the code

```
app/
  _layout.js              expo-router root: onboarding gate, gesture root, the app's dialog host
  (tabs)/index.js         the app shell: Home screen, tab pager, screen stack, Android back, global mic, push
  onboarding.js           first launch: language, voice yes/no, three intro slides
  AuthScreens.js          sign in, sign up (email + phone, code by email), forgot password
  chatbot.js              Sahayak
  SchemesScreen.js        all schemes, "matched to your profile", filters, family check
  SchemeDetailsScreen.js  one scheme: benefits, eligibility verdict with reasons, documents, how to apply
  SavedSchemesScreen.js   saved schemes with deadlines and reminders
  ComplaintFormScreen.js  report a problem (typed or fully by voice), photos, similar-complaint check
  StatusScreen.js         my complaints;  ComplaintDetailsScreen.js  timeline, deadline, rating
  DocumentsScreen.js      my certificates: PDF, QR to verify, blockchain record
  JobUpdateScreen.js      jobs near me and applying with a resume;  NewsScreen.js  village and district news
  NotificationsScreen.js  the bell list;  HelplineScreen.js  helplines + the NitiNidhi phone line
  ProfileScreen.js        profile for scheme matching (typed, by voice, or read from a certificate photo)
  MenuScreen.js           every screen, voice settings, language, Appearance (light/dark), log out
  SearchScreen.js         one search over schemes, news and jobs
  Config.js, Tokenutils.js  server address; JWT sign-in, refresh, authenticated fetch
lib/                      shared logic and UI (below)
tests/                    plain-Node tests of the logic modules (npm run test:logic)
assets/images/            logo, icons, splash (made by tools/logo/make_logo.py)
```

## 3. How the app is put together

### Navigation
* `expo-router` only decides between onboarding and the app. Inside the app, **`app/(tabs)/index.js`** owns
  navigation itself:
  * four tabs (Home, Schemes, Jobs, Menu) are pages in **`lib/TabPager.js`** that you can swipe between. The
    finger, the slide and the settle animation all run on the UI thread with Gesture Handler + Reanimated, so they
    stay smooth while JavaScript is busy loading a screen.
  * screens opened from a tab are pushed on a stack on top, with a short slide-in. Each entry keeps its own
    parameters, so going back restores what you saw.
* **Android back** follows what the person did (`lib/back.js`): each visible header registers its back action
  (close an open job, step back inside Schemes, …). When none is left it returns to Home, and on Home it asks
  before closing the app.

### Talking to the server (`lib/api.js`)
* `api.get/post/patch/...` add the JWT (`Authorization: Bearer`), refresh it once on a 401
  (`app/Tokenutils.js`), and send **`X-App-Language`**, so the server answers in the citizen's language.
* Errors become one readable sentence in the app's language (`errorText` in `lib/i18n.js`): offline, session
  ended, not allowed, server problem, too slow.
* The server address comes from `EXPO_PUBLIC_DJANGO_URL` in `.env`; `run\start-backend.ps1` writes the current
  ngrok address there.

### Reliable uploads (`lib/uploadCore.js`, `lib/compress.js`)
Expo 57 replaced the global `fetch` with its own, which cannot send React Native file parts. That was the cause
of the old "something went wrong" when attaching a resume. Uploads now go through `XMLHttpRequest`:
* **up to 3 retries** with backoff on network errors and 408/429/502/503/504; one token refresh on 401;
* an **`X-Idempotency-Key`** that stays the same across retries, so the server never saves an application or a
  photo twice (it replays the first answer);
* **progress** reporting (the forms show "Sending… 42%", "Trying again…");
* **compression first**: photos are resized to 1600 px on the long side and saved as JPEG at quality 0.7
  (2000 px for certificate scans), which turns 3–6 MB camera photos into a few hundred KB.

Used by complaint photos, job applications (PDF/Word/photo resume), certificate scans and voice clips.

### Languages (`lib/i18n.js`, `lib/i18n-voice.js`)
Every word on screen exists in English, Hindi and Marathi (`t('key', {vars})`). Content from the server
(schemes, news, jobs, notifications, Sahayak's cards) arrives already translated, because of `X-App-Language`
(backend: translation service, see BACKEND.md).

### Look and feel: theme, dark mode, logo (`lib/theme.js`, `lib/ui.js`)
* Two palettes, **light** and **dark**, with the same token names (`primary`, `header`, `card`, `text`,
  `success`, `dangerSoft`, …).
* Every screen builds its styles with `makeStyles((colors) => StyleSheet.create({...}))` and reads them through
  the hook in each component (`const s = useS()`), so components redraw in the new colours without leaving the
  screen. Tables made from colours at load time (status colours, tile colours) use `themed()`.
* The active theme is a small external store (`useSyncExternalStore`). It changes only on events: the person's
  choice in **Menu → Appearance (Auto / Light / Dark)**, the phone switching to dark, or the saved choice
  (`@theme`) loading. It never changes during drawing. `Appearance.setColorScheme` makes the keyboard and system
  dialogs follow.
* The **logo**: a navy square with a white "N" drawn as one rising path that ends at a saffron dot. Every size
  (app icon, Android adaptive/round/themed icons, splash, notification icon, dashboard favicon, certificate
  header) is generated from one geometry by `tools/logo/make_logo.py --install`.

### Push notifications (`lib/push.js`)
After sign-in the app asks permission, gets an Expo push token and registers it (`POST /api/devices/register/`).
Android channels separate urgent alerts, complaint updates, certificates, schemes, jobs and news, so people can
mute one kind. On logout the token is removed, so a shared family phone stops getting that person's updates.

## 4. Features

### Home
Greeting and search bar. Right under them are two tiles:
* **Ask Sahayak**: a deep-indigo tile with a saffron spark, "type or speak, in your language";
* **Report a problem**, with a **My complaints** link underneath.

Below the tiles:
* the one-time "turn on voice" offer;
* **For you today** (a new village notice, your open complaint);
* quick access tiles;
* the profile prompt;
* **Schemes for you** (matched to the profile).

### Sahayak (`app/chatbot.js`, `lib/sahayak.js`, `lib/chatCore.js`)
Ask in English, Hindi, Marathi or Hindi/Marathi written in English letters, typed or spoken.
* The answer **streams in** (`POST /api/assistant/chat/stream/`, one JSON event per line):
  1. a stage line ("Searching schemes…", "Checking them against your profile…", "Writing the answer…");
  2. the **scheme cards** as soon as they are found;
  3. the text as it is written (with a cursor).
  Expo's fetch reads the reply while it arrives; a server without the stream endpoint gets the old one-shot call.
* **Cards** show the main benefit and your eligibility ("You qualify", "You may qualify", …). Each also has:
  * **Why?**, which lists each rule with ✓/✗ against your profile;
  * the documents needed;
  * **Open**, which goes to the scheme page.
* **Text layout**: bullets, numbered steps and bold are drawn properly, and scheme names in the text are tappable.
* **Follow-up chips** ("Documents for PM Kisan", "How to apply…", "Am I eligible…?") carry an *intent*; the
  server answers them from the scheme data at once, without the language model.
* A question that sounds like danger shows a **call 112** banner. Every answer has **Listen** and **Share**.
  In voice mode the answer is read out by itself, **starting at its first finished sentence** while the rest is
  still arriving (`speakMore` in `lib/voice.js` queues each new sentence behind the one being read; an answer the
  person stopped stays quiet).
* Greetings and thanks are answered at once; repeated questions come from the server's answer cache.

### Schemes
All central and Maharashtra schemes with search and department filters; "matched to your profile" first. The
scheme page shows benefits, the eligibility verdict with reasons, required documents, how to apply, the official
link, and Save (with deadline reminders). **Check for a family member** answers a few questions about another
person and shows what fits them.

### Report a problem and follow it
* **Typing:**
  * as you type, the server suggests the category and spots danger (a hanging wire);
  * it shows the **same problem already reported nearby**, so you can tap "this affects me too" instead of
    filing again;
  * add up to 3 photos (camera or gallery).
* **By voice** ("Report a problem by voice", or automatically in voice mode), the app asks one question at a time:
  1. what the problem is (asks for more if it's too short);
  2. it reads back the title it made, and you keep it or say a new one;
  3. whether it's the same as a nearby complaint;
  4. the category;
  5. the village;
  6. whether to add a photo ("camera, gallery or no", up to 3);
  7. then it reads everything back and sends only after a clear "yes".
* **My complaints / details**: status, a timeline of every change, the deadline set by priority, who handles it
  (Gram Panchayat first, Zilla Parishad after escalation), photos, and a rating once it is resolved
  (reopen if it isn't fixed).

### Certificates (`DocumentsScreen.js`)
Every certificate issued to you, with:
* **Open PDF** and **Share**;
* **Show QR**: anyone can scan the code to check it is genuine. The QR sits on a white tile in both themes so
  scanners read it;
* a line **"Recorded on blockchain · block N"**, or "Being recorded…" until the next batch, a few minutes after
  issue (see BACKEND.md §8).

### Jobs and news
Local vacancies with deadlines. **Apply** with a cover note and a resume (PDF, Word or a photo of it), with
progress and retries. You're told when the office moves your application (reviewing, shortlisted, selected).
News shows village notices from your Gram Panchayat and district alerts.

### Profile
The details used for scheme matching: name, village, gender, birth year, income, category, occupation,
residence, disability, BPL. You can fill them in three ways:
* by typing;
* **by voice**: it asks every empty field, including name and village;
* **from a certificate photo**: the server reads it, refuses Aadhaar cards, and shows suggestions; you choose
  what to keep.

## 5. Voice: using the app without reading

| Piece | File | What it does |
|---|---|---|
| Listening | `lib/listen.js` | One microphone for the whole app. Uses the phone's recognizer (Google on Android) in the chosen language, with 3 alternatives and per-screen word hints (village names, command words). It puts the keyboard away when it starts, and waits up to 10 s (7 s for a yes/no) for the first word: Android's recognizer gives up after a few seconds of silence, so a session that heard nothing is started again. If the phone has none, it records a few seconds and the server transcribes them with Whisper on the server machine (about half a second), asking Gemini only when unsure or for Marathi. The audio is never stored. |
| Commands | `lib/voiceparse.js` | Short phrases in three languages and both scripts: "योजना", "मागे", yes/no, amounts ("डेढ़ लाख"), choices, village names (Devanagari ↔ Latin). |
| Understanding sentences | `lib/intent.js` | A small on-phone language model: sound keys so "योजना" = "yojna", a multilingual concept dictionary, then rules. "मुझे मेरी बेटी की पढ़ाई के लिए कोई योजना दिखाओ" opens Schemes filtered to Education. "Not this, that" works: "schemes nahi, news kholo", "योजना नको, बातम्या दाखवा", "don't open jobs, open my documents" (a place said with a no is dropped when another place is named). Works offline; 78 test sentences in `tests/intent.test.mjs`. |
| Speaking | `lib/voice.js` | Picks the best installed voice per language (a Hindi voice reads Marathi when there is no Marathi one). Speeds: **Slow / Normal / Fast**, and saying "faster"/"slower" steps one level. Long text is split under Android's limit. |
| Text for speech | `forSpeech` in `lib/voiceparse.js` | Drops links and symbols; reads ₹ amounts with lakh/crore in order ("1.5 lakh rupees"), drops "/-", spells ticket numbers so they can be written down. Scheme short names are said as words per language (PM-KISAN → "पीएम किसान", MGNREGA → "मनरेगा"). |
| Page reading | `lib/reader.js` | With "Read pages aloud" on, every screen is read part by part with the part highlighted, and you can say pause / next / again / open this. Each part is its **headline only**: a button's title; a scheme's name, whether you qualify and one short line (`headline()` in `lib/voiceparse.js`); a job's title and place; a notice's title. The full text stays on each item's Listen button. A ring on a dark background uses `tone="light"`; a card that clips its content needs a positive `inset`. |
| Guided forms | `useConversation` in `lib/VoiceUI.js` | `ask`, `askYesNo`, `askChoice`, `askNumber`: the complaint form and the profile are filled this way. Each step can name a `focus`: that part of the form pulses (and scrolls into view) while it is asked. `during(text, work)` says what is being worked out while it runs ("checking whether this was already reported in your village"). Instead of an answer people can say **again / I didn't understand, slower, faster, help, skip, stop** (`metaCommand` in `lib/voiceparse.js`; a real answer is never taken for one). |
| Help when stuck | `lib/IdleHelp.js`, `lib/idleHelpCore.js`, `lib/i18n-help.js` | A page left without a touch, speech or typing for 40 s (pages read aloud) or 60 s asks "Do you need help with this page?", once per visit. Read aloud, the question is said and, with voice control, answered by voice; otherwise a quiet card. The help names the page's own buttons in the person's language. |

## 6. Building and running

```powershell
# development (phone with Expo dev build, or the web version on this laptop)
cd niti-nidhi-app\Nitinidhi
npm install
npx expo start            # restart with -c after the server address in .env changes

# Android release build on this laptop (writes sdk.dir, uses the committed android/ project)
powershell -ExecutionPolicy Bypass -File run\build-android-local.ps1
```

* A **native rebuild is needed** after adding native modules (`expo-image-manipulator`) and after icon/name changes.
* `google-services.json` (FCM) is required for push on Android.
* Checks: `npm run lint` (ESLint with the React Compiler rules) and `npm run test:logic`, which covers:
  * uploads: retries, idempotency, token refresh;
  * the Sahayak stream reader and text layout;
  * 68 spoken commands in three languages;
  * the text given to the phone's voice.

## 7. Things worth knowing

* **Fabric + native driver**: animations that use the native driver must not be mixed with layout props on the
  same view (see `TabPager.js`); swipes run on the UI thread.
* **Expo 57 fetch**: it can stream replies (used by Sahayak) but cannot send file parts, which is why uploads use
  XHR.
* **Styles**: never create a module-level `StyleSheet` with colours. Use `makeStyles`, or the screen won't follow
  dark mode.
* **Privacy**: Aadhaar numbers are only ever shown masked; photos lose their GPS data on the server; voice clips
  and certificate scans are processed in memory and not kept.
