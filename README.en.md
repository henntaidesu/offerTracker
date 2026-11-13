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
  - Web search: searches with Google through the local Chrome (no extra key needed; if Google asks for a human check, a Chrome window opens for you to complete it) and automatically identifies and crawls the company's official website (company overview, recruitment, benefits and welfare, 数字で見る, etc.), then fetches pages from Mynavi, OpenWork, 就活会議, 転職会議, エン評判, etc. DeepSeek first extracts facts page by page, then summarizes them into the report; [n] in the text links to the source web pages. Housing support (company housing, housing allowance) is only used when the web page provides a source for it. The report determines whether the company is a dispatch / SES company and gives the basis for that judgment. Search results are cached for one day (`backend/data/search_cache`), and requests are rate-limited. If the search engine throttles requests, an error is shown; try again later. A research run takes about 1–5 minutes and runs in the background

Status flow: New → Reviewing → Casual talk → In selection → Offered → Accepted / Declined / Closed

## Syncing from OfferBox / TechOffer

On the "Offer list" page, click "Sync from OfferBox" or "Sync from TechOffer":

1. A real Chrome window opens (a separate browser profile, stored in `backend/data/*_profile`)
2. Log in manually in that window (you log in yourself for every sync; the system does not save passwords or login session files)
3. After logging in, the Offer list is read automatically, written to the database, and the window closes

- Only the Offer list page is read. Message and Offer detail pages are not opened (so nothing is marked as read), and no buttons are clicked
- Duplicates are detected by the company / Offer ID on the site. New offers are added automatically and recorded in the timeline. Existing offers get their reply deadline and site status updated
- When the site status changes, the local status is updated automatically only if you have not changed it manually. Content you have edited, such as notes, is not overwritten
- If an error occurs, check `backend/data/<source>_sync.log`

## Startup

Double-click `start.bat` (or run `start.bat` in a terminal):

- The first run automatically installs the backend and frontend dependencies
- Starts the backend (http://localhost:10011) and the frontend (http://localhost:10010) in the same window, and opens http://localhost:10010 in the browser
- Closing the window or pressing Ctrl+C stops both the frontend and the backend

API docs: http://localhost:10011/docs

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
