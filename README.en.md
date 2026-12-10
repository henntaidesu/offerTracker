# Offer Tracker

[日本語](README.md) · [中文](README.zh-CN.md) · **English**

A web app that runs on your own computer and keeps every job offer (scout) you receive while job hunting in Japan in one place.
It imports offers and messages from OfferBox and TechOffer, uses AI to research companies, list your to-dos and draft replies, sorts your Gmail by company, manages your schedule with calendar sync, and helps you prepare entry sheets and questions to ask in interviews.

![Overview (dashboard)](docs/images/getting-started/16-dashboard.png)

> [!TIP]
> New users: see the illustrated **[getting-started guide](docs/getting-started.en.md)**. It walks through starting the app, the first-run setup and every setting, step by step. The same guide can be read in the app too, on the **"User guide"** page in the left menu.

- **All data stays on your computer** (SQLite). No cloud account is needed
- **Interface languages**: 日本語 / 中文 / English (the AI output language can be chosen separately)
- **Supported OS**: macOS / Windows

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Installation and startup](#installation-and-startup)
- [First-run setup and settings](#first-run-setup-and-settings)
- [Feature details](#feature-details)
  - [Offer management](#offer-management)
  - [Syncing with OfferBox / TechOffer](#syncing-with-offerbox--techoffer)
  - [AI features](#ai-features)
  - [Mail (Gmail)](#mail-gmail)
  - [Schedule and calendar](#schedule-and-calendar)
  - [Entry sheets](#entry-sheets)
  - [Questions to ask](#questions-to-ask)
- [Updating](#updating)
- [Data storage and privacy](#data-storage-and-privacy)
- [For developers](#for-developers)
- [Troubleshooting](#troubleshooting)
- [Notes](#notes)

## Features

| Feature | What it does |
|---|---|
| **Overview (dashboard)** | Offer counts, status breakdown, offers received per month, offer rate per source, upcoming schedule, reply deadlines and next actions at a glance |
| **Offer list** | Search, filters, sorting by research score, unread badges |
| **Offer detail** | Everything about one company in tabs: "Overview", "Schedule", "Company research", "ES", "AI analysis", "Messages", "Mail", "Images / Videos", "Notes" |
| **Job-site sync** | Imports offers, job postings and messages from OfferBox and TechOffer (manually or on a schedule). Can also approve / accept or decline offers and reply to messages on the sites |
| **AI company research** | Searches the web for pay, working conditions and reputation, and writes a report with sources and a 0–100 score |
| **AI analysis** | Reads messages and mails and lists open to-dos, schedule items, what you are waiting on, and the login details of the company's My Page |
| **Drafting and sending replies** | AI drafts mails and site messages; after you confirm, they are sent at once or at a set time |
| **Video / audio analysis** | Transcribes recordings such as info sessions on your computer; the AI sums up key points, things to note and questions to ask |
| **Mail (Gmail)** | Reads the inbox and sent mail and assigns mails to companies automatically; write, reply and forward, with read / archive / delete synced to Gmail |
| **Schedule and calendar** | Interviews, info sessions and deadlines with desktop-notification reminders; two-way sync with Google / iCloud calendars |
| **Entry sheets** | A base version plus a version per company (AI can rewrite it for the company); input is saved automatically |
| **Questions to ask** | Organizes the questions to ask in interviews; can generate company-specific questions from the research, the AI analysis of messages and mails, and video analysis |
| **User guide** | The getting-started guide inside the app, in the interface language (日本語 / 中文 / English) |

The AI is either **DeepSeek** (API key) or **ChatGPT** (sign in with your ChatGPT account). Without any AI set up, the basic features (offer management, sync, mail, schedule, entry sheets, …) still work.

## Requirements

| Needed | For |
|---|---|
| macOS or Windows | — |
| [Python](https://www.python.org/downloads/) **3.10 or later** | Backend (downloaded by the startup script if missing) |
| [Node.js](https://nodejs.org/) (with npm) **20.x from 20.19, or 22.12 or later** | Frontend (downloaded by the startup script if missing or the wrong version) |
| [Google Chrome](https://www.google.com/chrome/) | Syncing with OfferBox / TechOffer, replies, approve / accept / decline |
| [Git](https://git-scm.com/) | Getting the app and in-app updates |

Depending on the features you use, you will also need a DeepSeek API key or a ChatGPT account, OfferBox / TechOffer accounts, a Gmail app password, and a Google Cloud OAuth client or an Apple app-specific password.

## Installation and startup

Copy and run the one line below: it downloads the code and starts the app ([Git](https://git-scm.com/) must be installed first).

**macOS** (Terminal)

```bash
git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && ./mac-start.sh
```

**Windows** (Command Prompt or PowerShell)

```bat
cmd /c "git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && windows-start.bat"
```

After that, start it by running / double-clicking `mac-start.sh` (macOS) or `windows-start.bat` (Windows) in the `offerTracker` folder.

- The first run installs the dependencies automatically (takes a few minutes). If Python 3.10+ or Node.js is missing (or too old), it is downloaded into `.tools/` in the project first; the Python packages go into `.venv` in the project
- The backend (<http://localhost:10011>) and the frontend (<http://localhost:10010>) start in the same window
- Open **<http://localhost:10010>** in your browser
- Close the window or press **Ctrl + C** to stop both

> [!IMPORTANT]
> Scheduled syncs, scheduled mail fetches, automatic AI analysis, scheduled sends and other background jobs **only run while the app is running**.

## First-run setup and settings

On first launch a "Welcome" screen asks for the **language** (interface and AI output) and your **education** (Bachelor / Master / Doctorate, default Master, used to pick the starting-salary bracket that company research compares against). Both can be changed later in Settings.

Sections of the Settings page (fields save automatically when you click outside them or press Enter):

| Section | Contents |
|---|---|
| General | Interface language (per browser), AI output language, education, most wanted company (its research score counts as 100 and the others are scaled to it) |
| AI model | DeepSeek / ChatGPT, API key or sign-in, model, test (chat and web search), auto-analyze mail and messages, auto company research |
| Job sites | OfferBox / TechOffer accounts (optional; with one saved, sync signs in automatically in the background without a window), scheduled sync interval |
| Gmail | Address and app password, test connection, sender name, signature, undo send, sync with Gmail, company labels, AI writing habits, scheduled fetch |
| Calendar sync | Connect Google Calendar / Apple Calendar (iCloud), target calendar, scheduled sync |
| System | Current version, update, automatic update checks, automatic updates |

See the [getting-started guide](docs/getting-started.en.md#6-settings) for step-by-step instructions.

### Environment variables (optional)

| Variable | Description |
|---|---|
| `OFFER_DB` | Database path (default `backend/data/offers.db`). `images/`, `logos/` and `outbox_files/` go in the database's folder; logs, `*_profile/`, `whisper/` and `search_cache/` stay in `backend/data` |
| `DEEPSEEK_API_KEY` | DeepSeek API key. Takes precedence over the Settings page (restart the backend after changing it) |
| `DEEPSEEK_MODEL` | Default model until one is picked on the Settings page (default `deepseek-chat`) |
| `DEEPSEEK_BASE_URL` | DeepSeek API base URL (default `https://api.deepseek.com`) |

## Feature details

### Offer management

**Overview**: all offers / active / interviewing / offered / added in the last 7 days, companies to deal with (new messages, new mails or unconfirmed to-dos), offers by status, offers received per month (last 6 months), source performance (interview+, offered, offer rate), upcoming schedule, reply deadlines, next actions.

**Offer list**

- Search (company, position, tags, notes); filter by status (active / all), source and company type
- Sort by: received date / last updated / deadline / monthly pay / interest / research score
- Company logos, badges for new messages and mails, a badge for companies the research found to be dispatch / SES, the next schedule item
- The "Research" button on each row adds that company to the research queue; queued companies are researched one after another

**Offer detail**

- Tabs: "Overview", "Schedule", "Company research", "ES", "AI analysis", "Messages", "Mail", "Images / Videos", "Notes"
- Basic information, company type (Dream / Watching / Practice), interest (★1–5), Company My Page (URL, account, password), next action, progress log
- Images and videos can be kept in groups; videos and audio can be [analyzed by AI](#video-and-audio-analysis)
- The status only moves forward ("In selection" and "On hold" can be switched both ways); every change is written to the progress log. At "Offered", "Next: Accepted →" marks the offer accepted; the "Mark as declined", "Rejected" and "End" buttons at the top end an offer from any active stage

```text
Reviewing → In selection ⇄ On hold → Offered → Accepted
from any active stage → Declined / Rejected / Closed
```

Offers can also be added by hand ("New offer" in the side menu; only the company name is required).

### Syncing with OfferBox / TechOffer

In Settings → "Job sites", click "⟳ Sync now" on the OfferBox or TechOffer row:

1. A Chrome for syncing starts (a profile separate from your everyday Chrome, stored in `backend/data/*_profile`)
2. Sign-in: with the account and password saved in Settings, it signs in automatically in the background, without a window, and the button shows the progress. Without them, a Chrome window and the sync dialog open, and you sign in by hand in that window
3. The offer list, job postings (starting salary etc.) and messages are read and saved, and Chrome closes

- "Run in background" closes the sync dialog. Scheduled sync (every 30 minutes to every 24 hours) runs in the background, so it needs the account and password saved
- Offers are matched by their ID on the site: new offers are added; existing ones get their reply deadline, URL and site status updated. Location, position and tags are only filled in when empty, so your own edits are never overwritten
- When the status on the site changes, the local status follows it only if you have not moved it yourself (and never backwards)
- Reading opens message threads on OfferBox and, when needed, offer pages on TechOffer, so **they become read on the site**; new messages brought in by the sync show as unread in this app
- Errors are logged in `backend/data/<site>_sync.log` (e.g. `offerbox_sync.log`)

**Actions that write to the sites** (only after you confirm):

- **Replying to messages**: the reply drafted by AI is typed into the site's message box and sent
- **Approving / declining offers**: while an offer waits for your answer on the site, the offer detail shows an answer card: "Approve" on OfferBox or "Accept" on TechOffer (choose an answer, with an optional message), and "Decline" on both (with decline reasons and an optional message)

Both are queued and carried out by Chrome in the background. One whose success could not be confirmed is marked failed and **never retried by itself, so nothing is sent twice**.

### AI features

Choose the AI under Settings → AI model:

| AI | Authentication | Notes |
|---|---|---|
| DeepSeek | API key (`sk-…`) from the [DeepSeek Open Platform](https://platform.deepseek.com/) | Pay as you go; top up the balance first |
| ChatGPT | "Sign in with ChatGPT" with your own ChatGPT account | Uses your own subscription; signing in uses port 1455 or 1457 on your computer |

Pick the model from the list (loaded once the API key is set or you are signed in). "Test" checks both chat and web search. AI output is written in the "AI output language".

#### Company research

Run it from the "Company research" tab of an offer, or with the "Research" button on its row in the offer list. It takes about 1–5 minutes per company and runs in the background.

- **How it searches**: it looks the company up with the chosen AI's web search (the DeepSeek Search API or ChatGPT's web search), finds and crawls the official site (会社概要, 採用, 福利厚生, 数字で見る, …) and reads pages on Mynavi, OpenWork, 就活会議, 転職会議, エン評判 and others. The AI first extracts the facts of each page, then writes the report; `[n]` in the text links to the source page. Search results are cached for a day (`backend/data/search_cache`)
- **Primary sources**: the synced job postings and the company's messages are given to the AI as well. When OfferBox has a structured salary table, monthly pay, base pay and fixed overtime pay are taken from the posting
- **What the report covers**: employment information (average annual income, starting salary, bonus, overtime, paid-leave usage, turnover / tenure, average age, remote work, benefits), a pay card (total monthly pay, base pay + allowances, bonus months, estimated first-year income, housing support, comparison with the new-graduate benchmark), company profile, finances, reputation, strengths / risks, questions worth asking in a casual talk, and whether the company is a dispatch / SES company, with the evidence
- **Number check**: the numbers used for scoring are checked against the source text; numbers not found there are neither shown nor scored. Pay figures that only appear in employee reviews are not used for the pay score either
- **AI log**: the whole exchange with the AI (prompts, reasoning, output) can be viewed and exported as JSON
- Reports are stored per company name, so several offers from the same company share one

**Score**: six dimensions are scored 0–10 and weighted into a 0–100 total (S ≥ 90, A ≥ 80, B ≥ 65, C ≥ 50, D otherwise). Dimensions without evidence are left out of the total, and the report shows how much of it rests on data.

| Dimension | Weight | How it is scored |
|---|---|---|
| Pay | 25% | Data: (base pay + allowances + housing allowance) × 12 + base pay × bonus months, compared with the same figure for the new-graduate starting salary of the MHLW 令和7年賃金構造基本統計調査 (Bachelor: university graduates ¥262,300; Master / Doctorate: graduate school ¥299,000). The average scores 7, +12% scores 10; fixed overtime pay is excluded, and an unknown bonus counts as 4 months |
| Work–life balance | 20% | Data: monthly overtime, annual holidays, paid-leave usage rate (or days) |
| Stability | 20% | Data: turnover rate, average tenure, number of employees |
| Prospects and growth | 15% | AI: judged against written criteria |
| Reputation and culture | 15% | Data: review rating (out of 5) |
| Friendliness to foreigners | 5% | AI: judged against written criteria |

Data-based scores interpolate each metric linearly between anchor values and take the mean. The anchors are calibrated so that a company at the level of 横河レンタ・リース (127 annual holidays, 15.9 h overtime, 72% paid-leave usage, 2% turnover, 17.4 years average tenure, 870 employees, reviews 3.7–4.0) scores about 90. Dimensions without metrics are judged by the AI. The parameters are `DIMENSIONS` / `METRICS` / `SALARY_BASELINE` / `SALARY_SCORE_SLOPE` in [`backend/app/research.py`](backend/app/research.py). With a "most wanted company" set, a score relative to that company (= 100) is shown as well.

> [!NOTE]
> The DeepSeek Search API is billed per successful query (about US$0.75 per 1,000 queries; one research run makes about 15–25).

#### AI analysis (to-dos)

The "AI analysis" tab of an offer reads the company's messages and mails together and lists:

- **To-dos**: with due dates and priority. Mark one "Got it" once read to fold it. For a to-do that needs a mail, the AI can draft that mail right there
- **Schedule items**: interviews, info sessions, … to add to the schedule after checking them, or to ignore
- **Waiting on them**: what you are waiting to hear from the company about
- **Company My Page**: the URL, account and password written in a mail, filled into the Company My Page card with one click

Replies already sent and the schedule items and entry sheets on file are told to the AI too, so finished things are not listed again. From the second run on, only messages and mails it has not read yet are sent ("Redo all" reads everything again). On the overview, each company under "Companies to deal with" shows how many of its to-dos are not confirmed yet. With "Auto-analyze mail and messages" on, each company is analyzed as soon as new messages or mails come in.

#### Drafting and sending replies

From an offer you can write a mail (Gmail) or a site message (OfferBox / TechOffer).

- Write what you want to say, or leave it empty and let the AI decide from the conversation and the AI analysis; the AI drafts the subject and body
- Fine-tune with presets such as "More concise", "More polite", "More natural Japanese" or with your own instruction, also for just the selected part
- Drafts can be saved and **nothing is sent until you confirm**. Send at once or at a set time; anything that fell due while the app was closed goes out on the next start
- Mails are sent through Gmail SMTP (the same app password as for reading mail), messages by Chrome

#### Video and audio analysis

Recordings such as info sessions uploaded to the "Images / Videos" tab are transcribed on your computer with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (no ffmpeg needed), and the AI sums up what kind of video it is, a summary, key points with timestamps, things to note, questions to ask and what you need to do.

- **Only the transcript is sent to the AI**; the video itself is not uploaded
- The speech model (default: small) is downloaded to `backend/data/whisper/` the first time
- One file is transcribed at a time; you can redo just the AI analysis or start again from the transcription
- What the video asks you to do (e.g. "please contact us separately by mail") is also added to the AI analysis to-dos

#### Automation

| Switch | What it does |
|---|---|
| Auto-analyze mail and messages | Asks first when turned on, then analyzes right away every company with mail or messages not analyzed yet (this costs API usage). After that, runs AI analysis for a company once new messages or mails come in |
| Auto company research | Researches the companies of offers added after it was turned on (use the "Research" button on each row of the offer list for older ones) |

### Mail (Gmail)

1. Turn on 2-Step Verification under [Google Account → Security](https://myaccount.google.com/security) and create an [app password](https://myaccount.google.com/apppasswords) (not your Google account password)
2. Enter the address and the app password under Settings → Gmail and click "Test connection"
3. On the Mail page, "First fetch" reads every mail in the inbox; after that, "Fetch new mail" reads only what arrived since the last fetch. "Scheduled fetch" in Settings fetches automatically (do the first fetch by hand)

- **Fetching**: reads the inbox and Gmail's "Sent" (mail written in Gmail and mail sent from here); fetching itself changes nothing in Gmail. Mails are matched by Message-ID and never downloaded twice; a fetch that was stopped or failed continues where it left off next time
- Nothing outside the inbox (such as archived mail) is read. Mails over 8 MB keep only their headers; for attachments only the file names are stored, and the files are downloaded from Gmail when opened; the text is stored as plain text
- **Assigning**: tabs "To assign", "Assigned", "Ignored", "Excluded", "All" (plus "Sent", "Drafts", "Scheduled"). Pick a company to assign a mail; the sender's other unassigned mails go with it
- **Auto-assign** (marked "auto"): the strongest evidence wins — ① the company name in the subject or sender name, the company name in the sender's domain (`recruit@sony.co.jp` → Sony), or an address written in the offer's contact field ② a sender you assigned by hand before (not job-site addresses) ③ the company name at the start of the text. A mail pointing at several companies is left alone, and mails you assigned, removed or ignored yourself are never changed automatically
- **Exclude sender**: by address or by domain (including subdomains; public domains such as gmail.com only by address). The sender's existing and future mails move to "Excluded" and are left out of auto-assign. **No mail is deleted**, and it can be undone at any time
- **Sync with Gmail** (in Settings, on by default): marking mails as read, archiving or deleting them on the mail page is written back to Gmail (deleted mails go to the Gmail trash), and read / archive changes made in Gmail come in at the next fetch. With "Company labels" on, mails assigned to a company get the Gmail label `OfferManager/<company>`. With sync off these actions change only this app, not Gmail
- **Writing mail**: "Compose", or "Reply", "Reply all", "Forward" in an opened mail. Formatting, attachments (up to 25 MB in total) and a linked company can be set, and a mail left half-written is kept in "Drafts" automatically. After sending, "Undo" takes it back for the seconds set in "Undo send"; a mail set with "Schedule send" can be edited or put back into the drafts on the "Scheduled" tab. The "Sender name" and "Signature" in Settings are used for every mail written here

### Schedule and calendar

- **Schedule items**: Interview / Casual talk / Info session / Test / Aptitude test / Internship / Deadline / Other, as timed, all-day or deadline items, with place, meeting link, reminder and note
- **Calendar**: a month or week view of every company's schedule items, reply deadlines and ES deadlines, plus the next 7 days. Click "🔔 Enable desktop notifications" at the top of the Calendar page and allow it in the browser; while the app's page is open, you are notified before each item
- **Calendar sync**: two-way sync with Google Calendar or Apple Calendar (iCloud)
  - Google: enable the Calendar API in your own Google Cloud project, create an OAuth client of type "Desktop app", enter its client ID and secret, and connect. Google sends you back to the app after signing in, so open the app at `localhost` or `127.0.0.1`
  - iCloud: connects over CalDAV with your Apple ID and an app-specific password (`xxxx-xxxx-xxxx-xxxx`)
  - A change on one side is copied to the other; when both changed, the newer one wins; deletions are synced too. Calendar events are imported only when their title names a company (recurring events are never imported)

### Entry sheets

- The "Entry sheets" page holds the **base version** with the common answers. On an offer's "ES" tab, "Create from the base" copies it into a **version for that company**, where you edit "Other content": each field can be rewritten for the company and position with "AI write" or shown next to the base with "Compare with base", and fields for this company alone can be added. A company version has a status (Draft / Submitted / Passed / Failed) and a deadline; deleting the offer deletes its version too
- Comes with **standard items** modeled on Sony's form (basic information, education, other content (self-PR, research, motivation, programming languages), qualifications and awards). All are optional with no length limit (defined in [`backend/app/es_standard.py`](backend/app/es_standard.py))
- The education and "Other content" sections are made of cards that can be added ("+ Add education", "+ Add module"), renamed, deleted and reordered by dragging
- Input is **saved automatically** (with a character count)

### Questions to ask

Prepare for "Do you have any questions for us?" in interviews (逆質問).

- Categories, general and company-specific questions, ★ key, search, copy
- "Load suggestions" adds a starter set
- "✦ Generate from research": the AI proposes questions based on that company's research report, the AI analysis of its messages and mails, and its video analysis (needs a research report; only the checked ones are added)

## Updating

If you got the app with `git clone`, any of these updates it to the latest version. Nothing is updated while files have local changes (commit them or `git stash` first).

- **In the app**: Settings → System → **Update**. Pulls the latest code from GitHub, installs changed dependencies, restarts the backend and reloads the page (when started with the startup scripts)
- **Automatic update checks** (every 1 / 3 / 7 days, default: daily): a new version is only announced in the sidebar, not installed
- **Automatic updates** (default: off): a new version found by the automatic update check is installed right away, then the app restarts (needs automatic update checks on)
- **From a terminal**: `windows-update.bat` (Windows, double-click) / `./mac-update.sh` (macOS). Shows what changed, asks, and restarts the app after updating

## Data storage and privacy

All data is stored on your computer, in `backend/data/` (with `OFFER_DB` set, the database and `images/`, `logos/` and `outbox_files/` are in the database's folder).

| Path | Contents |
|---|---|
| `offers.db` | Database (offers, messages, mails, schedule, entry sheets, settings, …) |
| `images/` | Uploaded images and videos |
| `logos/` | Company logo thumbnails |
| `outbox_files/` | Files attached while writing mail (drafts and mails waiting to be sent) |
| `whisper/` | Speech recognition models |
| `search_cache/` | Web search cache (one day) |
| `*_profile/` | Chrome profiles for syncing (including the site logins) |
| `*_sync.log`, `*_reply.log`, `*_action.log` | Logs of syncs, site message replies and approving / declining (a failure also leaves a screenshot `*_failed.png`) |

**What leaves your computer**

- The chosen AI (DeepSeek / OpenAI): the web pages read for company research, the messages and mails used for AI analysis, replies and learning your writing habits, entry sheet text when AI writes it, and video transcripts
- Gmail (IMAP / SMTP), Google / iCloud calendars, OfferBox / TechOffer: only when you set them up and use them
- GitHub: checking for and getting updates

> [!CAUTION]
> Job-site passwords, the Gmail app password, API keys and the like are stored **unencrypted** in the local database and are shown as-is on the Settings page. Don't save them on a shared computer, and never hand out or publish the `data` folder.

**Backup**: quit the app, then copy the whole `data` folder.

## For developers

**Tech stack**

- Frontend: Vue 3 + Vite + Vue Router + vue-i18n (dark theme, no UI library)
- Backend: Python 3.10+ / FastAPI / Uvicorn
- Database: SQLite
- Browser automation: Playwright (driving the installed Chrome)
- Transcription: faster-whisper

**Project layout**

```text
offerTracker/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI app; offer, settings and sync APIs
│   │   ├── database.py        # SQLite schema and settings
│   │   ├── research.py        # company research (scoring)
│   │   ├── webresearch.py     # web search and page fetching
│   │   ├── llm.py             # AI providers (DeepSeek / ChatGPT)
│   │   ├── analyze.py         # AI analysis
│   │   ├── auto_ai.py         # automatic analysis and research
│   │   ├── schedules.py       # schedule
│   │   ├── outbox.py          # reply drafts and the send queue
│   │   ├── site_action.py     # approving / declining on the sites
│   │   ├── mail*.py / gmail_sync.py  # Gmail fetch, send, assign, writing habits, sync with Gmail
│   │   ├── media.py           # video / audio analysis
│   │   ├── entry_sheets.py / es_standard.py      # entry sheets
│   │   ├── questions.py       # questions to ask
│   │   ├── sync_tasks.py      # scheduled sync and fetch
│   │   ├── system.py          # version and updates
│   │   ├── sync/              # OfferBox / TechOffer reading, replies, approve / decline (Chrome)
│   │   └── calsync/           # Google / iCloud calendar sync
│   ├── serve.py               # used by the startup scripts (restarts after an update)
│   └── requirements.txt
├── frontend/src/
│   ├── views/                 # pages
│   ├── components/
│   └── i18n/                  # interface translations (ja / zh / en)
├── docs/                      # getting-started guide (ja / zh-CN / en) and screenshots, also shown on the "User guide" page
├── mac-start.sh / windows-start.bat
└── mac-update.sh / windows-update.bat
```

**API**

While the app runs, <http://localhost:10011/docs> lists every endpoint and lets you call them (Swagger UI). The main groups:

| Path | Contents |
|---|---|
| `/api/offers`, `/api/events`, `/api/stats` | Offers, progress log, overview statistics |
| `/api/messages`, `/api/images`, `/api/image-groups` | Messages, images / videos and video analysis |
| `/api/sync`, `/api/sync-tasks` | Site sync, scheduled sync / fetch |
| `/api/research` | Company research (single, batch, most-wanted-company benchmark) |
| `/api/offers/{id}/analysis`, `/api/analyze/all` | AI analysis |
| `/api/schedules` | Schedule |
| `/api/offers/{id}/reply`, `/api/offers/{id}/outbox`, `/api/outbox` | Reply drafts and the send queue |
| `/api/offers/{id}/site-action` | Approving / declining on the sites |
| `/api/mail` | Gmail fetch, sending, assignment, excluded senders |
| `/api/calendar` | Calendar sync |
| `/api/entry-sheets` | Entry sheets |
| `/api/questions` | Questions to ask |
| `/api/ai` | AI provider sign-in, model list, test |
| `/api/settings`, `/api/setup`, `/api/system` | Settings, first-run setup, version and updates |

## Troubleshooting

More answers in the [FAQ of the getting-started guide](docs/getting-started.en.md#17-frequently-asked-questions-faq).

| Problem | Fix |
|---|---|
| Downloading Python / Node.js fails when starting | Check the network and start again, or install Python 3.10+ and Node.js (20.x from 20.19, or 22.12+) yourself |
| Chrome does not open or the sync fails | Check that Google Chrome is installed and read `backend/data/<site>_sync.log` |
| The Gmail connection test fails | Make sure you entered an app password and that IMAP is enabled in Gmail |
| Signing in with ChatGPT fails | Close the sign-in page of other apps that use port 1455 / 1457 (such as Codex) and try again |
| Updating does not work | Commit your local changes or `git stash` them, then try again |

## Notes

- This is an unofficial tool for personal use and is not affiliated with OfferBox, TechOffer or any other service. Check each site's terms of use and use it at your own risk. Sync and replies may stop working when a site changes its pages
- AI analysis and company research are for reference only. Always confirm important information such as pay and selection dates with what the company tells you
- By default only the computer running the app can open it. After "Allow other devices" is turned on in Settings → System, other devices on the same local network can open it too; the app has no login protection, so turn it on only on networks you trust
