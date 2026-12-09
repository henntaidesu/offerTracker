# Offer Tracker

**Language / 语言 / 言語:** [中文](README.md) · English · [日本語](README.ja.md)

A personal offer management system for tracking offers received from platforms such as TechOffer and OfferBox.

- Frontend: Vue 3 + Vite + Vue Router (black theme, no UI library dependency)
- Backend: Python FastAPI
- Database: SQLite (default `backend/data/offers.db`; the path can be set with the environment variable `OFFER_DB`)

## Features

- **Overview**: total offers / in progress / in selection / offered, status distribution, offers received per month, source effectiveness (offer rate per platform), upcoming schedule, reply deadlines, pending action items
- **Offer list**: table view (search, filter by status / source, sorting, inline status change) and board view (drag cards to change status)
- **Offer detail**: basic information, interest rating, one-click status change, progress timeline (messages, casual talks, interviews, tests / coding tests, offer notices, notes). Status changes are written to the timeline automatically. Records with future dates are shown as schedule items on the Overview page
- **Entry Sheets (ES)**: based on forms from companies such as Sony. **Each ES comes with a standard set of content** (basic information; education (elementary school, junior high school, high school, junior college, undergraduate, master's, doctoral); language skills; self-PR / research / motivation for applying; programming & qualifications; notes. All fields are optional and are defined in `backend/app/es_standard.py`). Existing ES are filled in automatically at startup. Standard content cannot be deleted or reworded, and has no word limit. You can also add custom questions specific to each company (single-line / long text / single choice / multiple choice / section heading / group). Create **versions** per company (e.g., "Sony version", "Mitsubishi version"; a version can start as a copy of an existing one). Each version has its own status and submission deadline, and can be **linked to an Offer** (the Offer detail page lists the linked versions). All answer boxes **save automatically as you type** (showing the character count, no limit). Clicking "Save all changes" leaves a timestamped **save record** on the current version. Under "Save records" you can view it, restore it (the current content is backed up automatically before restoring), or delete it
- **Company research (DeepSeek)**: generate a report with one click from the "Company research" card on the Offer detail page. "Batch research" on the list page investigates, one by one, the companies that are in progress and have not yet been researched; the table shows the research score and lets you sort by it
  - Employment information: average annual salary, average salary for the position, monthly salary / starting salary, bonus, average monthly overtime, paid leave utilization rate, turnover rate / years of service, average age, remote work policy, benefits
  - Quantitative scoring: six dimensions, each scored 0–10 and weighted into a 0–100 total score (S ≥ 90, A ≥ 80, B ≥ 65, C ≥ 50, otherwise D): compensation 25%, work-life balance 20%, business stability 20%, prospects & personal growth 15%, reputation & corporate culture 15%, foreigner-friendliness 5%. Dimensions without supporting evidence are not included in the total score (they no longer default to 5 points), and the report shows the share of "data basis"
  - Objective metric scoring (labeled "Data"): salary is compared with the new-graduate starting salary in the Ministry of Health, Labour and Welfare's 令和7年賃金構造基本統計調査 (Wage Structure Basic Survey, Reiwa 7) (university graduates 262,300 yen / graduate school 299,000 yen): (base + allowances + housing allowance) × 12 + base × number of bonus months. The average level scores 7 points, and +12% scores full marks. Fixed overtime pay is not counted, and if the bonus is unknown, 4 months is assumed. Work-life balance is scored from average monthly overtime, annual holidays and paid leave utilization rate; business stability from turnover rate, average tenure and headcount; reputation from the 5-point reputation rating. Each is linearly interpolated between anchor points, then averaged. The anchors are calibrated so that Yokogawa Rental & Lease's level (127 annual holidays, 15.9 hours of overtime, 72% paid leave utilization, 2% turnover, 17.4 years average tenure, 870 employees, reputation 3.7–4.0) scores about 90 points. The parameters are `METRICS` / `SALARY_BASELINE` / `SALARY_SCORE_SLOPE` in `backend/app/research.py`. Prospects and foreigner-friendliness (and other dimensions when metrics are missing) are judged by DeepSeek against the written scoring criteria (labeled "AI")
  - Synced recruitment requirements and company messages are sent to DeepSeek as primary source material. When OfferBox provides a structured salary table, monthly salary, base salary and fixed overtime pay are taken directly from the recruitment requirements
  - Salary is shown on cards: total monthly salary, base + allowances (compared with the new-graduate average), bonus months, estimated first-year annual income, housing support, and comparison with the new-graduate benchmark
  - Also includes a company overview, financials, reputation, strengths / risks, and questions to confirm in interviews. Reports are saved by company name, so multiple offers from companies with the same name share one report
  - Web search: searches with the DeepSeek Search API (the same DeepSeek API key; each result also carries the page text, so pages that only render with JavaScript are covered too) and automatically identifies and crawls the company's official website (company overview, recruitment, benefits and welfare, 数字で見る, etc.), then fetches pages from Mynavi, OpenWork, 就活会議, 転職会議, エン評判, etc. DeepSeek first extracts facts page by page, then summarizes them into the report; [n] in the text links to the source web pages. Housing support (company housing, housing allowance) is only used when the web page provides a source for it. The report determines whether the company is a dispatch / SES company and gives the basis for that judgment. Search results are cached for one day (`backend/data/search_cache`); the Search API is billed per successful query (about USD 0.75 per 1,000; one run makes about 15–25 queries). A research run takes about 1–5 minutes and runs in the background

- **Mail (Gmail)**: reads your Gmail inbox and assigns mails to companies (pick one by hand, or automatically by company name / sender); the "Mail" tab of an offer shows that company's mails. See "Mail (Gmail)" below

Status flow: New → Reviewing → Casual talk → In selection ⇄ On hold → Offered → Accepted / Declined / Closed

## Syncing from OfferBox / TechOffer

On the "Offer list" page, click "Sync from OfferBox" or "Sync from TechOffer":

1. A real Chrome window opens (a separate browser profile, stored in `backend/data/*_profile`)
2. Log in manually in that window (you log in yourself for every sync; the system does not save passwords or login session files)
3. After logging in, the Offer list is read automatically, written to the database, and the window closes

- Only the Offer list page is read. Message and Offer detail pages are not opened (so nothing is marked as read), and no buttons are clicked
- Duplicates are detected by the company / Offer ID on the site. New offers are added automatically and recorded in the timeline. Existing offers get their reply deadline and site status updated
- When the site status changes, the local status is updated automatically only if you have not changed it manually. Content you have edited, such as notes, is not overwritten
- If an error occurs, check `backend/data/<source>_sync.log`

## Mail (Gmail)

1. In your Google Account → Security, turn on 2-Step Verification and create an "App password" (this is not your Google account password)
2. In the app's "Settings", enter the address and the app password under "Gmail"; "Test connection" checks them
3. On the "Mail" page, click "First fetch": the **whole inbox** is read over IMAP in the background, with live progress. After that, click "Fetch new mail" to read only the **mails that arrived since the last fetch** (the time of the last fetch is shown beside the buttons). "Fetch everything again" reads the whole inbox once more; mails already stored are not duplicated

- **Read-only**: the inbox is opened read-only, so nothing is marked as read, moved or deleted. Mails are de-duplicated by Message-ID and never downloaded twice; the first fetch has no cap (a big inbox can take a long time; stop whenever you like; Gmail limits daily download volume, so if it reports an error, click again the next day). "The last fetch" is marked by the IMAP UID and only moves forward when a fetch has been read completely: one that was stopped or failed does not move it, so the next click carries on from where it was and never downloads a mail twice. Only the inbox is read, so archived mails that are not in it are not fetched; mails over 8 MB are stored with their headers only, attachments are not stored, and HTML mails are converted to plain text. If the connection fails, check that IMAP is enabled in Gmail settings
- **Three states**: To assign / Assigned / Ignored. Pick a company for each mail on the "Mail" page to assign it, and click "Ignore" for mail unrelated to your job hunt. The "Mail" tab of an offer lists the mails assigned to that company, and each can be taken out again
- **Automatic assignment** (marked "Auto"; picking a company confirms it): evidence from strongest to weakest: the company name in the subject / sender name, the company name in the sender's domain (recruit@sony.co.jp → Sony), the sender's address written in the offer's contact field; then an address you assigned mails from by hand before (job-site addresses excluded); finally the company name in the first lines of the text. A mail that points at several companies (such as a digest from a job site) is not assigned automatically. It runs after every fetch and after every manual assignment (other mails from the same sender follow), and "Auto-assign" runs it again on demand. Mails you assigned, took out or ignored by hand are never changed automatically
- **Excluding senders**: click "Exclude sender" on a mail to leave out just that address or the whole domain (subdomains included, e.g. `@amazon.co.jp`; public providers such as gmail.com or yahoo.co.jp can only be excluded by address). The sender's mails, **the ones already stored and the ones that arrive later**, go to the "Excluded" tab: they no longer show up in To assign / Ignored / All and are not assigned automatically (a mail the matcher had put into a company is taken out of it). **Nothing is deleted**, and mails you put into a company by hand stay where they are. Under "Excluded" you can look at those mails, and "Take off" puts the sender's mails back where they were. "Excluded senders" on the page lists the senders, lets you add an address / domain by hand and take one off again
- The app password is stored in plain text in the local database (like the other site logins). The settings page shows the saved password as it is (the field is empty when none is set); edit it in place, and emptying the field removes it. The OfferBox / TechOffer passwords are still never sent back

## Startup

Run `npm start` in a terminal at the project root. It detects the OS and runs `mac-start.sh` on macOS or `windows-start.bat` on Windows (you can also run / double-click the matching script directly):

- The first run automatically installs the backend and frontend dependencies
- Starts the backend (http://localhost:10011) and the frontend (http://localhost:10010) in the same window, and opens http://localhost:10010 in the browser
- Closing the window or pressing Ctrl+C stops both the frontend and the backend

API docs: http://localhost:10011/docs

### Updating

- In the app: **Settings → System → Update**. It pulls the latest code from GitHub, installs the dependencies that changed, then restarts the backend and reloads the page (the app must have been started with the start script)
- **Check for updates automatically** (Settings → System, daily by default): only checks and shows a “new version” notice in the sidebar; it never installs, you decide whether to update
- **Update automatically** (Settings → System, off by default): when on, checks every 5 minutes and installs a new version as soon as it is out, restarts the backend and reloads the page
- Or run `windows-update.bat` (Windows, double-click) / `./mac-update.sh` (macOS): it lists the new updates, asks before updating, then stops and restarts the app by itself

Both need a `git clone` of the app and Git installed; they refuse to update while tracked files have local changes (commit them or `git stash` first).

### DeepSeek Configuration

Create an API Key on the [DeepSeek Open Platform](https://platform.deepseek.com/), then configure it in either of the following ways:

- Enter it on the Settings page of the frontend (saved in the local database `backend/data/offers.db` and takes effect immediately)
- Or set the environment variable `DEEPSEEK_API_KEY` (takes precedence over the Settings page; requires restarting the backend)

The research model can be selected from the "DeepSeek Model" dropdown on the Settings page. The list is fetched live from the DeepSeek API (`GET /models`) and requires an API Key to be configured first. The environment variable `DEEPSEEK_MODEL` is only used as the default until a model is selected on the Settings page. `DEEPSEEK_BASE_URL` is optional (default `https://api.deepseek.com`).

## API

| Method | Path | Description |
|---|---|---|
| GET | `/api/offers?q=&status=a,b&source=&sort=` | List (sort: updated / received / deadline / salary / rating) |
| POST | `/api/offers` | Create |
| GET | `/api/offers/{id}` | Detail (including timeline) |
| PATCH | `/api/offers/{id}` | Partial update |
| DELETE | `/api/offers/{id}` | Delete (together with the timeline) |
| POST | `/api/offers/{id}/events` | Add a progress record |
| DELETE | `/api/events/{id}` | Delete a progress record |
| GET | `/api/stats` | Overview statistics |
| GET | `/api/research/meta` | Research configuration status, scoring dimensions and weights |
| GET / POST | `/api/offers/{id}/research` | Read / generate the research report for this Offer's company |
| GET / POST / DELETE | `/api/research/batch?refresh=` | Batch research: progress / start (refresh=true redoes existing reports) / stop |
| GET / POST | `/api/entry-sheets` | ES list (including a summary of each version) / create (basic information + questions) |
| GET / PUT / DELETE | `/api/entry-sheets/{id}` | Detail (questions, versions, current answers for each version) / update title and questions (questions with an id keep their existing answers; standard questions cannot be modified) / delete |
| POST | `/api/entry-sheets/{id}/versions` | Create a version (`copy_from` can copy the current answers of another version) |
| PATCH / DELETE | `/api/entry-sheets/{id}/versions/{vid}` | Rename / link to an Offer (`offer_id`) / status / deadline; delete a version |
| PUT | `/api/entry-sheets/{id}/versions/{vid}/answers/{qid}` | Save the answer to a question (auto-save; directly overwrites the current content) |
| GET / POST | `/api/entry-sheets/{id}/versions/{vid}/snapshots` | List save records / create one (save all changes; rejected if the content has not changed) |
| GET / DELETE | `/api/entry-sheets/{id}/versions/{vid}/snapshots/{sid}` | View all answers in a save record / delete it |
| POST | `/api/entry-sheets/{id}/versions/{vid}/snapshots/{sid}/restore` | Restore to this save record (the current content is first backed up as a save record) |
| GET | `/api/mail?view=&offer_id=&q=&limit=&offset=` | Mail list (view: unassigned / assigned / ignored / excluded / all; returns items, total and the count of each tab) |
| GET / PATCH | `/api/mail/{id}` | Full mail / assign to a company (`offer_id`, null = take out) or ignore (`ignored`); after an assignment, other unassigned mails from the same sender follow automatically |
| GET / POST / DELETE | `/api/mail/fetch` | Fetch mail from Gmail: progress (with `first_done`, `last_fetched_at`) / start (`mode=first` reads everything, `mode=new` only what came after the last fetch, which needs the first fetch done) / stop (runs in the background) |
| GET / POST / DELETE | `/api/mail/excluded` | Excluded senders: list / add (`pattern`: `name@host` or `@host`; flags the stored mails of the sender as excluded, returns `moved`) / take off (`?pattern=`, the mails are restored, returns `restored`) |
| POST | `/api/mail/{id}/unexclude` | Take the sender of a mail off the excluded list (every address / domain entry that covers it); the sender's mails go back where they were |
| POST | `/api/mail/match` | Run the automatic assignment again for the mails still to assign |
| POST | `/api/mail/test` | Test the Gmail login with the saved address and app password |
