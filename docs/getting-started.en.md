# Offer Tracker getting-started guide

[日本語](getting-started.ja.md) · [中文](getting-started.zh-CN.md) · **English**

This guide is for first-time users of Offer Tracker. With screenshots, it goes step by step through **starting the app → first-run setup → settings → adding offers**.

> [!NOTE]
> All screenshots were taken with sample data; the company names and dates in them are made up. The screenshots show the Japanese interface; in English the buttons are in the same places.

## Contents

1. [How to use this guide](#1-how-to-use-this-guide)
2. [What you need](#2-what-you-need)
3. [Starting the app](#3-starting-the-app)
4. [First-run setup (language and education)](#4-first-run-setup-language-and-education)
5. [Connecting services on the Settings page](#5-connecting-services-on-the-settings-page)
6. [Adding offers](#6-adding-offers)
7. [Everyday use](#7-everyday-use)
8. [Where data is stored, and backups](#8-where-data-is-stored-and-backups)
9. [Troubleshooting (FAQ)](#9-troubleshooting-faq)

---

## 1. How to use this guide

It takes about **15–30 minutes**. Only "Starting the app" and "First-run setup" are required; set up the rest for the features you want to use.

| Step | Required / optional | What it enables |
|---|---|---|
| Starting the app | **Required** | — |
| First-run setup (language, education) | **Required** | Using the app |
| AI model (DeepSeek or ChatGPT) | Recommended | Company research, AI analysis of messages and mails, schedule parsing, generating questions to ask |
| Job sites (OfferBox / TechOffer) | Optional | Importing offers automatically, scheduled sync |
| Gmail | Optional | Importing mail and assigning it to companies |
| Calendar sync (Google / iCloud) | Optional | Two-way sync of interviews and other schedule items with your calendar app |

---

## 2. What you need

### Required

| You need | For | Where to get it |
|---|---|---|
| Python **3.10 or later** | Running the backend | <https://www.python.org/downloads/> (on macOS, `brew install python@3.12` works too) |
| Node.js (with npm) | Running the interface (frontend) | <https://nodejs.org/> |
| Google Chrome | Syncing with OfferBox / TechOffer | <https://www.google.com/chrome/> |

> [!TIP]
> If you received the packaged program (`OfferManager.exe`), you don't need Python or Node.js. Go to [3-3](#3-3-packaged-version-offermanagerexe).

### Depending on the features you use

| Prepare | Used by |
|---|---|
| A DeepSeek API key **or** a ChatGPT account | AI features (company research, AI analysis, …) |
| OfferBox / TechOffer accounts | Syncing offers |
| A Gmail "app password" (needs 2-Step Verification on your Google account) | Importing mail |
| A Google Cloud OAuth client, or an Apple "app-specific password" | Calendar sync |

---

## 3. Starting the app

Starting the app runs the backend (`http://localhost:10011`) and the frontend (`http://localhost:10010`) together. **The first start takes a few minutes to install the dependencies.**

### 3-1. macOS

1. Open Terminal and go to the project folder.
2. Run this command.

   ```bash
   ./mac-start.sh
   ```

3. The app has started when Terminal shows something like this.

   ```text
   ========================================
     Frontend:  http://localhost:10010
     Backend :  http://localhost:10011  (API docs: /docs)
     Press Ctrl+C to stop both.
   ========================================
   ```

4. Open **<http://localhost:10010>** in your browser.

> [!NOTE]
> The first run creates a Python virtual environment (`.venv`) inside the project and installs the packages it needs. If it says "Python 3.10+ not found", install Python 3.10 or later and run it again.

### 3-2. Windows

1. Double-click **`windows-start.bat`** in the project folder.
2. The app has started when the black window shows `Frontend: http://localhost:10010`.
3. Open **<http://localhost:10010>** in your browser.

### 3-3. Packaged version (OfferManager.exe)

Double-click `OfferManager.exe` and open **<http://127.0.0.1:10010>** in your browser.

### 3-4. Stopping the app

Press **Ctrl + C** in the terminal (black window) you started it from, or close that window. Both the frontend and the backend stop.

> [!IMPORTANT]
> Background jobs such as "Scheduled sync", "Scheduled fetch" of mail and automatic AI analysis **only run while the app is running**.

---

## 4. First-run setup (language and education)

The first time you open the app, this "Welcome" screen appears. The other pages can't be used until it is done.

![First-run setup screen](images/getting-started/01-setup.png)

### Steps

![Language and education selected](images/getting-started/02-setup-selected.png)

1. Choose the **language** (日本語 / 中文 / English). The interface switches as soon as you click. The language chosen here is used both for the interface and as the **AI output language** (the language of AI analyses, company research, schedule parsing and other AI results).
2. Choose your **education** (Bachelor / Master / Doctorate). Company research compares pay against the starting salary for your level of education.
3. Click **"Get started"**.

A confirmation appears; check it and click **"Confirm"**.

![Language confirmation](images/getting-started/03-setup-confirm.png)

> [!TIP]
> Language and education can be changed any time under "General" in Settings ([5-1](#5-1-general-language-education-most-wanted-company)).

Setup is done when "Setup complete" shows and the Overview (dashboard) opens.

![The Overview right after setup](images/getting-started/04-dashboard-first.png)

---

## 5. Connecting services on the Settings page

Open **"Settings"** from the menu on the left.

![“Settings” in the left menu](images/getting-started/05-settings.png)

> [!TIP]
> Fields on the Settings page are **saved automatically** once you click outside them (or press Enter). "Saved" appears in the bottom right when they are.

### 5-1. General (language, education, most wanted company)

![General settings](images/getting-started/06-settings-general.png)

| Item | Description |
|---|---|
| ① Interface language | The language of the interface. It switches as soon as you click (saved in this browser only). |
| ② AI output language | The language AI analyses, company research, schedule parsing and other AI results are written in. Changing it asks for confirmation. Existing results stay in their language and are updated when analyzed again. |
| ③ Education | The education bracket of the starting salary that company research compares against. |
| Most wanted company | Enter a company name and click "Save": that company's research score counts as **100** and the other companies' scores are shown relative to it (optional). |

### 5-2. AI model (recommended)

Company research, AI analysis and the other AI features need an AI to be set up. Choose either **DeepSeek (API key)** or **ChatGPT (sign in with your account)**.

![AI model settings](images/getting-started/07-settings-ai.png)

1. Under **AI provider**, choose "DeepSeek" or "ChatGPT".
2. Set up the credentials.
   - **DeepSeek**: create an API key on the [DeepSeek Open Platform](https://platform.deepseek.com/) and paste it into the "API Key" field (it starts with `sk-`). DeepSeek is pay as you go, so top up your balance first.
   - **ChatGPT**: click "Sign in with ChatGPT" and sign in to your ChatGPT account on the page that opens. When it is done, "Signed in" and your account name are shown.
3. Choose the **model**. The list is loaded once the API key is set (or you are signed in); if it is empty, click "Refresh list".
4. Click **"Test"** in the top right. Setup is done when both "Chat" and "Web search" get a ✓.

> [!NOTE]
> Until it is set up, red text says "This AI is not set up yet", as in the picture. It goes away once you enter an API key or sign in.

#### Automation switches

| Item | When turned on |
|---|---|
| Auto-analyze mail | Runs AI analysis automatically when new messages or mails come in. |
| Auto company research | Researches the companies of offers added after it was turned on (use "Batch research" on the offer list for earlier offers). |

> [!NOTE]
> Company research searches the web, takes a few minutes each time and costs API fees. Leave the switches off at first and try it on one company at a time from the offer detail page.

### 5-3. Job sites (OfferBox / TechOffer)

![Job site settings](images/getting-started/08-settings-sites.png)

| Item | Description |
|---|---|
| Account / Password | When filled in, the sync signs in automatically. **If you only sync by hand, you can leave them empty** (you sign in yourself in the Chrome window each time). |
| Scheduled sync | Choose an interval from "Every 30 min" to "Every 24 h" to sync automatically in the background. Scheduled sync runs without a window, so **the account and password must be saved**. |

> [!CAUTION]
> Saved passwords are stored as they are (unencrypted) in the database on your computer. Don't save them on a shared computer.

### 5-4. Gmail (optional)

Imports the Gmail inbox **read-only**: mails are never deleted, moved or marked as read.

![Gmail settings (with “How to get an app password” open)](images/getting-started/09-settings-gmail.png)

**Creating an app password**

1. Turn on **2-Step Verification** under [Google Account → Security](https://myaccount.google.com/security).
2. Create a new app password on the [App passwords](https://myaccount.google.com/apppasswords) page and note the **16-character password** it shows.

**Setting it up in the app**

1. Enter your Gmail address under **Account**.
2. Enter the **app password** created above under **Password** (not your Google account password).
3. Click **"Test connection"** in the top right. It is done when "Connected. Mail can be read" appears.

Then open **"Mail"** in the left menu and click **"First fetch"** to import the mails in your inbox. After that, "Fetch new mail" imports only what arrived since the last fetch. Turning on "Scheduled fetch" on the Settings page fetches new mail automatically (**do the first fetch by hand**).

> [!TIP]
> If it can't connect, check that IMAP is enabled in your Gmail settings.

### 5-5. Calendar sync (optional)

Syncs interviews, info sessions, deadlines and other schedule items both ways with Google Calendar or Apple Calendar (iCloud).

![Calendar sync settings](images/getting-started/10-settings-calendar.png)

**Google Calendar**

1. Create a project in the [Google Cloud console](https://console.cloud.google.com/apis/credentials) and enable the [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com).
2. On the "OAuth consent screen", choose "External" and add your own Google account as a **test user**.
3. Under "Credentials" → "Create credentials" → "OAuth client ID", choose **"Desktop app"** as the application type and create it.
4. Enter the **client ID** and **client secret** in the app and click "Connect Google Calendar" to sign in.

> [!IMPORTANT]
> After signing in, Google sends you back to the app, so open the app at a **`localhost` or `127.0.0.1` address**.

**Apple Calendar (iCloud)**

1. Sign in to your [Apple Account](https://account.apple.com/account/manage) and generate a new password under "Sign-In and Security" → "App-Specific Passwords" (two-factor authentication is required).
2. Enter your **Apple ID** and the **app-specific password** (in the form `xxxx-xxxx-xxxx-xxxx`) and click "Connect iCloud Calendar".

Once connected, you can choose the calendar to sync with and the "Scheduled sync" interval.

---

## 6. Adding offers

There are two ways to add offers.

### 6-1. Syncing from the job sites (OfferBox / TechOffer)

1. Open **"Offer list"** in the left menu.
2. Click **"⟳ Sync from OfferBox"** or **"⟳ Sync from TechOffer"** in the top right (① in the picture).

![The offer list and the sync buttons](images/getting-started/14-offers-list.png)

3. A Chrome window for syncing opens. Sign in to the site in that window (if the account is saved in Settings, it signs in automatically).
4. After you sign in, the offers are read and saved automatically; when it finishes, the window closes and the list is updated.

![Sync dialog (waiting for sign-in)](images/getting-started/21-sync-dialog.png)

> [!TIP]
> - While it syncs, "Run in background" closes the dialog so you can carry on with other things.
> - The same offer is never added twice. Later syncs add new offers and update the deadline and site status of existing ones. Notes and other things you edited yourself are not overwritten.
> - The Chrome used for syncing runs on a profile separate from your everyday one.

### 6-2. Adding offers by hand

Offers that did not come through a job site (a company contacting you directly, for example) are added by hand.

1. Click **"＋ New offer"** at the bottom of the left menu.

   ![The “New offer” button](images/getting-started/11-add-offer-button.png)

2. Fill in the form and click **"Save"**. Only the **company** is required.

   ![The new offer form](images/getting-started/12-offer-form.png)

| Main fields | Description |
|---|---|
| Source | Where it came from (OfferBox / TechOffer, …). Counted in "Source performance" on the Overview. |
| Company type | Dream / Watching / Practice. Can be used to filter the list. |
| Reply deadline | Shown under "Reply deadlines" on the Overview. |
| Next action / Action date | Shown under "Next actions" on the Overview. |
| Interest | Rated with ★ 1–5. |

After saving, the offer's detail page opens.

---

## 7. Everyday use

### Offer detail page

![Offer detail page](images/getting-started/13-offer-detail.png)

1. **Selection status**: advance it with the "Next: In selection →" button (Reviewing → In selection → On hold → Offered). Decline, Rejected, End and the like are in the buttons in the top right. Every change is recorded in the "Progress log".
2. **Tabs**: switch between Overview / Schedule / Company research / AI analysis / Messages / Mail / Images・Videos / Notes.

#### Adding schedule items

"Add schedule" on the "Schedule" tab registers interviews, info sessions, deadlines and so on. They also appear in the calendar and on the Overview, and you are reminded before they start.

![Schedule tab](images/getting-started/18-offer-schedule.png)

#### Running company research

On the "Company research" tab, the AI looks up the company's pay, working conditions, reputation and more on the web, and writes a **report with a 0–100 score** (an [AI must be set up](#5-2-ai-model-recommended)).

### Overview (dashboard)

Shows the totals, the breakdown by status, offers received per month, source performance, the upcoming schedule, reply deadlines and next actions at a glance.

![Overview](images/getting-started/16-dashboard.png)

### Calendar

Shows every company's interviews, info sessions and deadlines by month. Click **"Enable desktop notifications"** to get a notification on your computer before each item.

![Calendar](images/getting-started/17-calendar.png)

### Board view of the offer list

Switch to **"Board"** in the top right of the "Offer list" to see the cards in one column per status; drag a card to advance its status.

![Board view](images/getting-started/15-offers-board.png)

### Mail

If Gmail is not set up yet, a notice is shown as in the picture; use "Open Settings" to do the [Gmail setup](#5-4-gmail-optional). Imported mails are assigned to companies (automatically, if you like) and also shown on the "Mail" tab of the offer detail page.

![Mail page (Gmail not set up)](images/getting-started/19-mail-not-configured.png)

### Entry sheets and questions to ask

- **Entry sheets**: fill in the common items such as basic information, education and self-PR in the "Base version", then create a "Specialization" per company to tailor them. What you type is saved automatically.
- **Questions to ask**: organize questions for "Do you have any questions for us?" in interviews (逆質問). Questions for a specific company can also be generated from its company research.

![Entry sheet page](images/getting-started/20-entry-sheet.png)

---

## 8. Where data is stored, and backups

All data is stored only on your own computer.

| Started with | Data is stored in |
|---|---|
| `mac-start.sh` / `windows-start.bat` | `backend/data/` in the project (the database is `backend/data/offers.db`) |
| `OfferManager.exe` | `data/` in the same folder as `OfferManager.exe` |

- **Backup**: quit the app, then copy the whole `data` folder above.
- The `data` folder also holds the passwords and API keys you saved. **Never hand it to anyone or publish it online.**

---

## 9. Troubleshooting (FAQ)

| Problem | Fix |
|---|---|
| "Python 3.10+ not found" when starting (macOS) | Install Python 3.10 or later (e.g. `brew install python@3.12`). |
| "npm not found" when starting | Install Node.js. |
| The page doesn't open in the browser | Check that the terminal shows `Frontend: http://localhost:10010`. If it doesn't, read the error message, then stop and start the app again. |
| I picked the wrong language | Change it under "Interface language" and "AI output language" in "Settings" → "General" ([5-1](#5-1-general-language-education-most-wanted-company)). |
| "This AI is not set up yet" is shown | Enter an API key or sign in to ChatGPT under "AI model" in Settings ([5-2](#5-2-ai-model-recommended)). |
| Signing in with ChatGPT fails | Signing in uses port 1455 or 1457 on your computer. If another app's sign-in page (such as Codex's) is open, close it and try again. |
| Gmail "Test connection" fails | Check that you entered an **app password**, not your Google account password, and that IMAP is enabled in Gmail. |
| Chrome doesn't open when syncing / the sync fails | Check that Google Chrome is installed. The details are logged in `backend/data/<site>_sync.log` (e.g. `offerbox_sync.log`). |
| Scheduled sync doesn't run | Scheduled sync runs without a window, so the account and password must be saved under "Job sites" in Settings. It also only runs while the app is running. |
| The page won't open after signing in to Google Calendar | Open the app at a `localhost` or `127.0.0.1` address and connect again. |

---

For a fuller description of the features, see the [README](../README.en.md).
