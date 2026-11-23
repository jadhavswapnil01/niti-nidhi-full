# NitiNidhi authority dashboard

The web dashboard for the people who serve citizens:
* **Gram Panchayat (GP)** officers, one login per village;
* the **Zilla Parishad (ZP)**, the district office that oversees all villages.

Officers use it to handle complaints against deadlines, issue certificates, post schemes, jobs and news, call
citizens in bulk, review newly announced schemes, and manage the village logins.

Code: `Gov-Admin-Dashboard/`. It talks to the Django API ([BACKEND.md](BACKEND.md)). Django serves the built
dashboard at the site root, so one public address (ngrok) serves the dashboard at `/`, the API at `/api/…` and
the phone line at `/ivr/…`.

---

## 1. Stack

| Part | What |
|---|---|
| Build | Vite 5, TypeScript 5 |
| UI | React 18, Tailwind CSS 3, shadcn/ui (Radix primitives), lucide icons, framer-motion |
| Data | TanStack React Query 5 (caching, refetch, mutations), a small `fetch` wrapper with JWT refresh |
| Routing | react-router 6 |
| Maps | Leaflet + react-leaflet (OpenStreetMap tiles, CARTO fallback) |
| Charts | Recharts |
| Notices | sonner toasts |

## 2. Layout of the code

```
src/
  App.tsx                    routes: /, /login, /gram-panchayat/*, /zilla-parishad/* (role-guarded)
  context/AuthContext.tsx    sign-in state, current user, forced password change, refresh()
  lib/api.ts                 apiFetch: JWT in localStorage, one refresh on 401, readable errors
  lib/adminApi.ts            typed calls for every resource (complaints, certificates, schemes, ...)
  lib/insights.ts            figures computed from complaint records (overdue, load, speed per place)
  components/layout/         DashboardLayout: sidebar (collapsible), header, notifications bell, account menu
  components/dashboard/      Overview building blocks, ComplaintMap, charts
  components/FilePreview.tsx photos and documents citizens sent, shown in place
  components/account/        SetPasswordDialog (forced at first sign-in, and from the key button)
  pages/                     one folder per area (below)
```

## 3. Signing in and the two portals

* `/login` posts to `/api/auth/token/` (JWT). The tokens and user are kept in `localStorage`; `apiFetch` refreshes
  the access token once on a 401 and signs out when the refresh fails.
* `/gram-panchayat/*` is for `gram_panchayat_admin`; `/zilla-parishad/*` is for `zilla_parishad_admin`. A wrong
  role is redirected to its own portal.
* **First sign-in**: GP logins are created with random passwords and `must_change_password`, so the dashboard
  opens a dialog that cannot be dismissed until the officer sets their own password (Django's password rules
  apply). They can also add their name and phone there.

## 4. Pages

### Home (GP and ZP dashboards)
Counts that need action link straight to the filtered list: new, overdue, due today. Below them:
* open complaints ordered by deadline;
* per-village performance, most in need first;
* a category chart;
* recent activity;
* the **complaint map**.

The **ZP Regional overview** compares every panchayat: open load, overdue, average time to resolve, citizen
rating.

### Complaints (`pages/complaints/ComplaintsPage.tsx`)
* **The complaint flow**: complaints from a village go to its **Gram Panchayat first**. They move to the
  **Zilla Parishad** when the GP escalates one, or when its deadline passes. The deadline depends on priority:
  critical 1 day, high 3, medium 7, low 14. ZP admins get an alert either way. A village without a GP login sends
  its complaints to the ZP at once.
* **The list**:
  * tabs: Open, Overdue, Resolved, All;
  * search by ticket, title, citizen or place;
  * category and priority filters;
  * each row shows deadline chips and markers for danger and repeat reports.
* **The detail drawer** shows:
  * the AI category suggestion (one click to accept; it teaches the model);
  * a danger warning;
  * a link to the original complaint when this one repeats it;
  * category and priority, editable (changing priority moves the deadline);
  * the citizen with a tap-to-call phone number;
  * a timeline of every change;
  * the citizen's **photos**: tap one to open it large in the **file viewer**, with next/previous and arrow keys.

  Actions: **Start work**, **Resolve**, **Escalate to ZP**, each with a note the citizen sees in the app.
* **After escalation**: a GP keeps seeing its escalated complaints, read-only and marked "With Zilla Parishad".

### Complaint map (`components/dashboard/ComplaintMap.tsx`)
Leaflet with OpenStreetMap tiles. The server sends `Referrer-Policy: strict-origin-when-cross-origin`, and the tile
layer sets the same policy, so tile requests carry the `Referer` OSM's usage policy asks for. (Without it, laptops
showed OSM's "volunteer-run servers" block.) If tiles keep failing, it switches to **CARTO** tiles with their
attribution.

### Certificates (`pages/documents/DocumentsPage.tsx`)
* **Issuing**: issue a certificate to a registered citizen (found by phone number), with the type, masked
  Aadhaar, details and an optional expiry date. The server makes the signed PDF with a QR code.
* **Each card shows**:
  * status and how many times it was scanned;
  * **Blockchain**: "Recorded · block N" (or "Waiting for the next batch") and, after a revocation, whether the
    revocation is recorded on chain too;
  * links to the PDF and the public verify page.
* **Revoke**: asks for a reason. The verify page then says "Not valid", and the next anchoring run records the
  revocation on the blockchain.

### Schemes and Scheme Watch
* **Schemes**: every central and Maharashtra scheme the app shows, with search, filters and a detail drawer.
  Officials can add or edit one; the eligibility written here drives "matched to your profile" and the alerts to
  matching citizens.
* **Scheme Watch** collects new announcements and lets officials schedule the sync. Announcements come only from:
  * official press releases (PIB, Maharashtra DGIPR);
  * a public dataset of myScheme scheme documents;
  * reputable news RSS.

  Press releases and news items become **leads** for an official to check against the official announcement and
  turn into a scheme, or dismiss; they never reach citizens without that review. Schemes from the dataset are
  imported directly, as *verified* only when their source is marked trusted.

### Jobs & vacancies (`pages/vacancies/VacanciesPage.tsx`)
* Post a vacancy (post, department, place, pay, positions, last date, who can apply). Job seekers in the taluka
  are alerted.
* **Applications**:
  * each applicant with phone and email, and their **resume opening in the file viewer**: a PDF shows inside the
    dashboard (or an "Open PDF" button on phones that cannot show one), a Word file downloads;
  * decision buttons (reviewing, shortlisted, selected, not selected), each of which notifies the applicant.

### News
A GP's notice reaches only its own village; a ZP notice reaches the district. Priority "urgent" alerts go out at
once even at night (quiet hours are 9 pm to 7 am for everything else).

### Bulk calling
Paste or upload numbers (any layout; the parser finds 10-digit numbers) and record or type a message. Start the
campaign now or schedule it. The result of every call is listed. Without Twilio settings the calls are simulated
and clearly marked so.

### Panchayat accounts (ZP only)
One row per village:
* the GP login, its last sign-in, and the complaints open in its queue;
* **create** a login for a village that has none;
* **reset** a password, which shows a one-time password to hand over.

## 5. Files citizens send, shown where they belong (`components/FilePreview.tsx`)
Complaint photos and resumes are private, so the API hands out **signed links that expire after 12 hours**
(`/api/files/<token>/`) instead of plain `/media/` addresses. An `<img>` tag or an `<iframe>` can use them without
a login header. The viewer:
* shows images large, with next/previous (buttons and arrow keys);
* shows PDFs in a frame (the server allows framing by the same site only), or offers "Open PDF" where the browser
  cannot show one (`navigator.pdfViewerEnabled`);
* offers other files (Word) as a download.

Escape closes only the viewer, not the complaint drawer behind it.

## 6. Branding
The sidebar, landing page and login show the **NitiNidhi** logo (`public/logo.svg`); the favicon and Apple touch
icon come from the same generator (`tools/logo/make_logo.py`).

## 7. Building and running

```powershell
cd Gov-Admin-Dashboard
npm install
npm run dev          # http://localhost:5173 against the API on :8000 (development)
npm run build        # dist/ - Django serves it at / (run\start-backend.ps1 rebuilds when the source changed)
npx tsc --noEmit -p tsconfig.app.json
```

The dashboard works at phone width too: the sidebar becomes a menu, and drawers and dialogs fill the screen.
