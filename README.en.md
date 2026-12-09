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
| **Offer list** | Table and board (drag cards to advance the status). Search, filters, sorting by research score, unread badges |
| **Offer detail** | Everything about one company in tabs: Overview / Schedule / Company research / AI analysis / Messages / Mail / Images・Videos / Notes |
| **Job-site sync** | Imports offers, job postings and messages from OfferBox and TechOffer (manually or on a schedule). Can also approve or decline offers and reply to messages on the sites |
| **AI company research** | Searches the web for pay, working conditions and reputation, and writes a report with sources and a 0–100 score |
| **AI analysis** | Reads messages and mails and lists open to-dos, schedule items, what you are waiting on, and the login details of the company's My Page |
| **Drafting and sending replies** | AI drafts mails and site messages; after you confirm, they are sent at once or at a set time |
| **Video / audio analysis** | Transcribes recordings such as info sessions on your computer; the AI sums up key points, things to note and questions to ask |
| **Mail (Gmail)** | Reads the inbox read-only and assigns mails to companies automatically |
| **Schedule and calendar** | Interviews, info sessions and deadlines with desktop-notification reminders; two-way sync with Google / iCloud calendars |
| **Entry sheets** | A base version plus a specialized version per company; input is saved automatically |
| **Questions to ask** | Organizes the questions to ask in interviews; can generate company-specific questions from the research |
| **User guide** | The getting-started guide inside the app, in the interface language (日本語 / 中文 / English) |

The AI is either **DeepSeek** (API key) or **ChatGPT** (sign in with your ChatGPT account). Without any AI set up, the basic features (offer management, sync, mail, schedule, entry sheets, …) still work.

## Requirements

| Needed | For |
|---|---|
| macOS or Windows | — |
| [Python](https://www.python.org/downloads/) **3.10 or later** | Backend (downloaded by the startup script if missing) |
| [Node.js](https://nodejs.org/) (with npm) | Frontend (downloaded by the startup script if missing) |
| [Google Chrome](https://www.google.com/chrome/) | Syncing with OfferBox / TechOffer, replies, approve / decline |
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

After that, start it by running / double-clicking `mac-start.sh` (macOS) or `windows-start.bat` (Windows) in the `offerTracker` folder. If Node.js is installed, `npm start` in that folder works too: it detects the OS and runs the matching script.

- The first run installs the dependencies automatically (takes a few minutes). If Python 3.10+ or Node.js is missing (or too old), it is downloaded into `.tools/` in the project first; the Python packages go into `.venv` in the project
- The backend (<http://localhost:10011>) and the frontend (<http://localhost:10010>) start in the same window
- Open **<http://localhost:10010>** in your browser
- Close the window or press **Ctrl + C** to stop both

> [!IMPORTANT]
> Scheduled syncs, scheduled mail fetches, automatic AI analysis, scheduled sends and other background jobs **only run while the app is running**.

### Packaged version (OfferManager.exe)

If you received the packaged Windows build `OfferManager.exe`, you don't need Python or Node.js. Double-click it and open <http://127.0.0.1:10010>. Data is kept in a `data/` folder next to the exe.

## First-run setup and settings

On first launch a "Welcome" screen asks for the **language** (interface and AI output) and your **education** (Bachelor / Master / Doctorate, used to pick the starting-salary bracket that company research compares against). Both can be changed later in Settings.

Sections of the Settings page (fields save automatically when you click outside them or press Enter):

| Section | Contents |
|---|---|
| General | Interface language (per browser), AI output language, education, most wanted company (its research score counts as 100 and the others are scaled to it) |
| AI model | DeepSeek / ChatGPT, API key or sign-in, model, test (chat and web search), auto-analyze mail, auto company research |
| Job sites | OfferBox / TechOffer accounts (optional; saved logins are filled in automatically), scheduled sync interval |
| Gmail | Address and app password, test connection, scheduled fetch |
| Calendar sync | Connect Google Calendar / Apple Calendar (iCloud), target calendar, scheduled sync |
| System | Current version, update, automatic update checks, automatic updates |

See the [getting-started guide](docs/getting-started.en.md#5-connecting-services-on-the-settings-page) for step-by-step instructions.

### Environment variables (optional)

| Variable | Description |
|---|---|
| `OFFER_DB` | Database path (default `backend/data/offers.db`). Images and other data go in the same folder |
| `DEEPSEEK_API_KEY` | DeepSeek API key. Takes precedence over the Settings page (restart the backend after changing it) |
| `DEEPSEEK_MODEL` | Default model until one is picked on the Settings page (default `deepseek-chat`) |
| `DEEPSEEK_BASE_URL` | DeepSeek API base URL (default `https://api.deepseek.com`) |

## Feature details

### Offer management

**Overview**: all offers / active / interviewing / offered / added in the last 7 days, companies with new messages or mails, offers by status, offers received per month (last 6 months), source performance (interview+, offered, offer rate), upcoming schedule, reply deadlines, next actions.

**Offer list**

- Views: table / board (drag cards to advance the status)
- Search (company, position, tags, notes); filter by status (active / all), source and company category
- Sort by: received date / last updated / deadline / monthly pay / interest / research score
- Company logos, badges for new messages and mails, a badge for companies the research found to be dispatch / SES, the next schedule item
- "Batch research" researches, one after another, the companies in selection that have not been researched yet

**Offer detail**

- Tabs: Overview / Schedule / Company research / AI analysis / Messages / Mail / Images・Videos / Notes
- Basic information, company category (Dream / Watching / Practice), interest (★1–5), Company My Page (URL, account, password), next action, progress log
- Images and videos can be kept in groups; videos and audio can be [analyzed by AI](#video-and-audio-analysis)
- The status only moves forward; every change is written to the progress log

```text
Reviewing → In selection ⇄ On hold → Offered
from any active stage → Accepted / Declined / Rejected / Closed
```

Offers can also be added by hand ("New offer" in the side menu; only the company name is required).

### Syncing with OfferBox / TechOffer

Click "⟳ Sync from OfferBox" or "⟳ Sync from TechOffer" on the offer list:

1. A Chrome window for syncing opens (a profile separate from your everyday Chrome, stored in `backend/data/*_profile`)
2. Sign in in that window. If an account is saved in Settings, it signs in automatically
3. The offer list, job postings (starting salary etc.) and messages are read and saved, and the window closes

- While it syncs, "Run in background" closes the dialog. Scheduled sync (every 30 minutes to every 24 hours) runs without a window, so it needs the account and password saved
- Offers are matched by their ID on the site: new offers are added; existing ones get their reply deadline, URL and site status updated. Location, position and tags are only filled in when empty, so your own edits are never overwritten
- When the status on the site changes, the local status follows it only if you have not moved it yourself (and never backwards)
- Reading opens message threads on OfferBox and, when needed, offer pages on TechOffer, so **they become read on the site**
- Errors are logged in `backend/data/<site>_sync.log` (e.g. `offerbox_sync.log`)

**Actions that write to the sites** (only after you confirm):

- **Replying to messages**: the reply drafted by AI is typed into the site's message box and sent
- **Approving / declining offers**: from the offer detail, "Approve" / "Decline" on OfferBox and "Accept" / "Decline" on TechOffer (with decline reasons and a message)

Both are queued and carried out by Chrome in the background. One whose success could not be confirmed is marked failed and **never retried by itself, so nothing is sent twice**.

### AI features

Choose the AI under Settings → AI model:

| AI | Authentication | Notes |
|---|---|---|
| DeepSeek | API key (`sk-…`) from the [DeepSeek Open Platform](https://platform.deepseek.com/) | Pay as you go; top up the balance first |
| ChatGPT | "Sign in with ChatGPT" with your own ChatGPT account | Uses your own subscription; signing in uses port 1455 or 1457 on your computer |

Pick the model from the list (loaded once the API key is set or you are signed in). "Test" checks both chat and web search. AI output is written in the "AI output language".

#### Company research

Run it from the "Company research" tab of an offer, or with "Batch research" on the offer list. It takes about 1–5 minutes per company and runs in the background.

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

Replies already sent and the schedule items and entry sheets on file are told to the AI too, so finished things are not listed again. From the second run on, only messages and mails it has not read yet are sent ("Redo all" reads everything again). On the overview, each company under "Companies with news" shows how many of its to-dos are not confirmed yet. With "Auto-analyze mail" on, each company is analyzed as soon as new messages or mails come in.

#### Parsing schedules

"Parse schedule" on a message or mail reads interview, info session and other times out of the text. The confirmation dialog marks the source text the AI relied on; only the checked items are added, and items that match an existing schedule item of the same type and time start unchecked.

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
| Auto-analyze mail | Runs AI analysis for a company once new messages or mails come in |
| Auto company research | Researches the companies of offers added after it was turned on (use "Batch research" for older ones) |

### Mail (Gmail)

1. Turn on 2-Step Verification under [Google Account → Security](https://myaccount.google.com/security) and create an [app password](https://myaccount.google.com/apppasswords) (not your Google account password)
2. Enter the address and the app password under Settings → Gmail and click "Test connection"
3. On the Mail page, "First fetch" reads every mail in the inbox; after that, "Fetch new mail" reads only what arrived since the last fetch. "Scheduled fetch" in Settings fetches automatically (do the first fetch by hand)

- **Read-only**: the inbox is opened read-only, so nothing is marked as read, moved or deleted. Mails are matched by Message-ID and never downloaded twice; a fetch that was stopped or failed continues where it left off next time
- Only the inbox is read (archived mail is not). Mails over 8 MB keep only their headers, attachments are not stored, and HTML mail is converted to text. If Gmail's daily download limit is hit, continue the next day
- **Assigning**: tabs To assign / Assigned / Ignored / Excluded. Pick a company to assign a mail; the sender's other unassigned mails go with it
- **Auto-assign** (marked "auto"): the strongest evidence wins — ① the company name in the subject or sender name, the company name in the sender's domain (`recruit@sony.co.jp` → Sony), or an address written in the offer's contact field ② a sender you assigned by hand before (not job-site addresses) ③ the company name at the start of the text. A mail pointing at several companies is left alone, and mails you assigned, removed or ignored yourself are never changed automatically
- **Exclude sender**: by address or by domain (including subdomains; public domains such as gmail.com only by address). The sender's existing and future mails move to "Excluded" and are left out of auto-assign. **No mail is deleted**, and it can be undone at any time
- Read / unread is tracked in the app only; Gmail's own state is not changed

### Schedule and calendar

- **Schedule items**: Interview / Casual talk / Info session / Test / Aptitude test / Internship / Deadline / Other, as timed, all-day or deadline items, with place, meeting link, reminder and note
- **Calendar**: a month view of every company's schedule items, reply deadlines and ES deadlines, plus the next 7 days. "Enable desktop notifications" notifies you before each item
- **Calendar sync**: two-way sync with Google Calendar or Apple Calendar (iCloud)
  - Google: enable the Calendar API in your own Google Cloud project, create an OAuth client of type "Desktop app", enter its client ID and secret, and connect. Google sends you back to the app after signing in, so open the app at `localhost` or `127.0.0.1`
  - iCloud: connects over CalDAV with your Apple ID and an app-specific password (`xxxx-xxxx-xxxx-xxxx`)
  - A change on one side is copied to the other; when both changed, the newer one wins; deletions are synced too. Calendar events are imported only when their title names a company (recurring events are never imported)

### Entry sheets

- A **base version** holds the common answers, and a **specialized version** per company starts from the base's current content. A specialized version has a status (Draft / Submitted / Passed / Failed), a deadline and a linked offer
- Comes with **standard items** modeled on forms such as Sony's (basic information, education, languages, self-PR / research / motivation, programming and certifications, remarks). All are optional with no length limit (defined in [`backend/app/es_standard.py`](backend/app/es_standard.py))
- The education and self-PR / motivation sections are made of cards that can be added, renamed, deleted and reordered by dragging
- Input is **saved automatically** (with a character count)

### Questions to ask

Prepare for "Do you have any questions for us?" in interviews (逆質問).

- Categories, general and company-specific questions, ★ key, search, copy
- "Load suggestions" adds a starter set
- "Generate from research": the AI proposes questions based on that company's research (only the checked ones are added)

## Updating

If you got the app with `git clone`, any of these updates it to the latest version. Nothing is updated while files have local changes (commit them or `git stash` first).

- **In the app**: Settings → System → **Update**. Pulls the latest code from GitHub, installs changed dependencies, restarts the backend and reloads the page (when started with the startup scripts)
- **Automatic update checks** (every 1 / 3 / 7 days, default: daily): a new version is only announced in the sidebar, not installed
- **Automatic updates** (default: off): a new version found by the automatic update check is installed right away, then the app restarts (needs automatic update checks on)
- **From a terminal**: `windows-update.bat` (Windows, double-click) / `./mac-update.sh` (macOS). Shows what changed, asks, and restarts the app after updating

For the packaged version (`OfferManager.exe`), download the new release and replace it.

## Data storage and privacy

All data is stored on your computer: in `backend/data/` with the startup scripts, or in a `data/` folder next to the exe for the packaged version.

| Path | Contents |
|---|---|
| `offers.db` | Database (offers, messages, mails, schedule, entry sheets, settings, …) |
| `images/` | Uploaded images and videos |
| `logos/` | Company logo thumbnails |
| `whisper/` | Speech recognition models |
| `search_cache/` | Web search cache (one day) |
| `*_profile/` | Chrome profiles for syncing (including the site logins) |
| `*_sync.log` | Sync logs |

**What leaves your computer**

- The chosen AI (DeepSeek / OpenAI): the web pages read for company research, the messages and mails used for AI analysis, schedule parsing and replies, and video transcripts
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
│   │   ├── schedules.py       # schedule and schedule parsing
│   │   ├── outbox.py          # reply drafts and the send queue
│   │   ├── site_action.py     # approving / declining on the sites
│   │   ├── mail.py / mailbox.py / mail_match.py  # Gmail fetch, send, assign
│   │   ├── media.py           # video / audio analysis
│   │   ├── entry_sheets.py / es_standard.py      # entry sheets
│   │   ├── questions.py       # questions to ask
│   │   ├── sync_tasks.py      # scheduled sync and fetch
│   │   ├── system.py          # version and updates
│   │   ├── sync/              # OfferBox / TechOffer reading, replies, approve / decline (Chrome)
│   │   └── calsync/           # Google / iCloud calendar sync
│   ├── serve.py               # used by the startup scripts (restarts after an update)
│   ├── launcher.py            # entry point of the packaged version (PyInstaller)
│   └── requirements.txt
├── frontend/src/
│   ├── views/                 # pages
│   ├── components/
│   └── i18n/                  # interface translations (ja / zh / en)
├── docs/                      # getting-started guide (ja / zh-CN / en) and screenshots, also shown on the "User guide" page
├── start.js                   # npm start (runs the startup script for the OS)
├── mac-start.sh / windows-start.bat
├── mac-update.sh / windows-update.bat
└── pyinstaller.bat            # builds the packaged version (Windows)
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
| `/api/schedules` | Schedule and schedule parsing |
| `/api/offers/{id}/reply`, `/api/offers/{id}/outbox`, `/api/outbox` | Reply drafts and the send queue |
| `/api/offers/{id}/site-action` | Approving / declining on the sites |
| `/api/mail` | Gmail fetch, assignment, excluded senders |
| `/api/calendar` | Calendar sync |
| `/api/entry-sheets` | Entry sheets |
| `/api/questions` | Questions to ask |
| `/api/ai` | AI provider sign-in, model list, test |
| `/api/settings`, `/api/setup`, `/api/system` | Settings, first-run setup, version and updates |

**Building the packaged version**: run `pyinstaller.bat` on Windows. It builds the frontend and creates `Releases/<version>/OfferManager.exe`.

## Troubleshooting

More answers in the [FAQ of the getting-started guide](docs/getting-started.en.md#9-troubleshooting-faq).

| Problem | Fix |
|---|---|
| Downloading Python / Node.js fails when starting | Check the network and start again, or install Python 3.10+ and Node.js 22.12+ yourself |
| Chrome does not open or the sync fails | Check that Google Chrome is installed and read `backend/data/<site>_sync.log` |
| The Gmail connection test fails | Make sure you entered an app password and that IMAP is enabled in Gmail |
| Signing in with ChatGPT fails | Close the sign-in page of other apps that use port 1455 / 1457 (such as Codex) and try again |
| Updating does not work | Commit your local changes or `git stash` them, then try again |

## Notes

- This is an unofficial tool for personal use and is not affiliated with OfferBox, TechOffer or any other service. Check each site's terms of use and use it at your own risk. Sync and replies may stop working when a site changes its pages
- AI analysis and company research are for reference only. Always confirm important information such as pay and selection dates with what the company tells you
- With the startup scripts, the frontend listens on `0.0.0.0`, so other devices on the same network can reach it. Be careful on public networks
