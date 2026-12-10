# Offer Tracker

[日本語](README.md) · [中文](README.zh-CN.md) · **English**

A web app that runs on your own computer and keeps every job offer (scout) you receive while job hunting in Japan in one place.

## Installation and startup

Install [Git](https://git-scm.com/) and [Google Chrome](https://www.google.com/chrome/) first. Python and Node.js are set up by the start script.

**macOS** (Terminal)

```bash
git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && ./mac-start.sh
```

**Windows** (Command Prompt or PowerShell)

```bat
cmd /c "git clone https://github.com/henntaidesu/offerTracker.git && cd offerTracker && windows-start.bat"
```

The first start takes a few minutes. Then open **<http://localhost:10010>** in your browser and pick the language and degree on the welcome screen.

Next time, run `mac-start.sh` / `windows-start.bat` in the `offerTracker` folder. See [chapter 3](docs/getting-started.en.md#3-starting-quitting-and-updating) of the guide for details.

![Overview (dashboard)](docs/images/getting-started/16-dashboard.png)

## Features

- **Offers**: list, detail page, status and progress, images / videos, notes
- **Job-site sync**: imports offers and messages from OfferBox and TechOffer; reply, accept or decline from the app
- **AI** (DeepSeek or ChatGPT): company research with a score, to-do lists, reply drafts, video / audio summaries, interview questions
- **Mail**: Gmail in and out, sorted by company automatically
- **Schedule**: reminders for interviews and deadlines, two-way sync with Google / iCloud calendars
- **Entry sheets**: a base version and one per company
- All data stays on your computer (SQLite); interface in 日本語 / 中文 / English; macOS / Windows

## User guide

The full illustrated guide is the **[User guide](docs/getting-started.en.md)**, readable right here on GitHub; the "User guide" page in the app's left menu shows the same.

| What you want to do | Chapter to read |
|---|---|
| Install, start, quit and update the app | [Chapter 2 Before you start](docs/getting-started.en.md#2-before-you-start), [Chapter 3 Starting, quitting and updating](docs/getting-started.en.md#3-starting-quitting-and-updating) |
| Find out where each menu in the interface leads | [Chapter 5 A tour of the interface](docs/getting-started.en.md#5-a-tour-of-the-interface) |
| Connect AI, job sites, mail and calendars | [Chapter 6 Settings](docs/getting-started.en.md#6-settings) |
| Add offers (by sync or by hand) | [Chapter 7 Adding offers](docs/getting-started.en.md#7-adding-offers) |
| Find, filter and compare all offers | [Chapter 8 Offer list](docs/getting-started.en.md#8-offer-list) |
| Manage a company's status, schedule, files and notes | [Chapter 9 Offer detail page](docs/getting-started.en.md#9-offer-detail-page) |
| Let AI research a company and collect to-dos from messages | [Chapter 10 AI features](docs/getting-started.en.md#10-ai-features) |
| Send and receive mail, have AI draft replies | [Chapter 11 Mail](docs/getting-started.en.md#11-mail) |
| See the schedules of all companies, set reminders | [Chapter 12 Calendar and reminders](docs/getting-started.en.md#12-calendar-and-reminders) |
| See your overall progress at a glance | [Chapter 13 Overview (dashboard)](docs/getting-started.en.md#13-overview-dashboard) |
| Write your ES and prepare a version for each company | [Chapter 14 Entry sheets](docs/getting-started.en.md#14-entry-sheets) |
| Prepare the questions you ask at interviews | [Chapter 15 Questions to ask](docs/getting-started.en.md#15-questions-to-ask) |
| Back up, move or erase your data | [Chapter 16 Where data is stored and backups](docs/getting-started.en.md#16-where-data-is-stored-and-backups) |
| Run into a problem | [Chapter 17 Frequently asked questions (FAQ)](docs/getting-started.en.md#17-frequently-asked-questions-faq) |

<details>
<summary>Full contents</summary>

1. [How to use this guide](docs/getting-started.en.md#1-how-to-use-this-guide)
    - [1-1 The shortest path to get started](docs/getting-started.en.md#1-1-the-shortest-path-to-get-started)
    - [1-2 What each chapter covers](docs/getting-started.en.md#1-2-what-each-chapter-covers)
    - [1-3 Conventions used in this guide](docs/getting-started.en.md#1-3-conventions-used-in-this-guide)
2. [Before you start](docs/getting-started.en.md#2-before-you-start)
    - [2-1 What you need](docs/getting-started.en.md#2-1-what-you-need)
    - [2-2 What you need only for some features](docs/getting-started.en.md#2-2-what-you-need-only-for-some-features)
    - [2-3 Getting the app](docs/getting-started.en.md#2-3-getting-the-app)
3. [Starting, quitting and updating](docs/getting-started.en.md#3-starting-quitting-and-updating)
    - [3-1 Starting](docs/getting-started.en.md#3-1-starting)
    - [3-2 If the app fails to start](docs/getting-started.en.md#3-2-if-the-app-fails-to-start)
    - [3-3 Quitting](docs/getting-started.en.md#3-3-quitting)
    - [3-4 Updating the app](docs/getting-started.en.md#3-4-updating-the-app)
    - [3-5 Optional environment variables](docs/getting-started.en.md#3-5-optional-environment-variables)
    - [3-6 Security notes](docs/getting-started.en.md#3-6-security-notes)
4. [First-run setup](docs/getting-started.en.md#4-first-run-setup)
    - [4-1 What the screen shows](docs/getting-started.en.md#4-1-what-the-screen-shows)
    - [4-2 Steps](docs/getting-started.en.md#4-2-steps)
    - [4-3 Things that may happen](docs/getting-started.en.md#4-3-things-that-may-happen)
    - [4-4 After setup](docs/getting-started.en.md#4-4-after-setup)
5. [A tour of the interface](docs/getting-started.en.md#5-a-tour-of-the-interface)
    - [5-1 Parts of the sidebar](docs/getting-started.en.md#5-1-parts-of-the-sidebar)
    - [5-2 Navigation items](docs/getting-started.en.md#5-2-navigation-items)
    - [5-3 Badges on navigation items](docs/getting-started.en.md#5-3-badges-on-navigation-items)
    - [5-4 Collapsing and expanding the sidebar](docs/getting-started.en.md#5-4-collapsing-and-expanding-the-sidebar)
    - [5-5 The "New offer" button](docs/getting-started.en.md#5-5-the-new-offer-button)
    - [5-6 The new version notice](docs/getting-started.en.md#5-6-the-new-version-notice)
    - [5-7 When the window is narrow](docs/getting-started.en.md#5-7-when-the-window-is-narrow)
    - [5-8 Messages in the bottom-right corner](docs/getting-started.en.md#5-8-messages-in-the-bottom-right-corner)
    - [5-9 Confirmation dialogs](docs/getting-started.en.md#5-9-confirmation-dialogs)
    - [5-10 Using the User guide page](docs/getting-started.en.md#5-10-using-the-user-guide-page)
6. [Settings](docs/getting-started.en.md#6-settings)
    - [6-1 Opening the Settings page and how saving works](docs/getting-started.en.md#6-1-opening-the-settings-page-and-how-saving-works)
    - [6-2 General](docs/getting-started.en.md#6-2-general)
    - [6-3 Job sites](docs/getting-started.en.md#6-3-job-sites)
    - [6-4 Gmail](docs/getting-started.en.md#6-4-gmail)
    - [6-5 Calendar sync](docs/getting-started.en.md#6-5-calendar-sync)
    - [6-6 AI model](docs/getting-started.en.md#6-6-ai-model)
    - [6-7 System](docs/getting-started.en.md#6-7-system)
    - [6-8 Slack notifications](docs/getting-started.en.md#6-8-slack-notifications)
7. [Adding offers](docs/getting-started.en.md#7-adding-offers)
    - [7-1 Syncing from a job site (OfferBox / TechOffer)](docs/getting-started.en.md#7-1-syncing-from-a-job-site-offerbox--techoffer)
    - [7-2 Adding by hand](docs/getting-started.en.md#7-2-adding-by-hand)
8. [Offer list](docs/getting-started.en.md#8-offer-list)
    - [8-1 Filtering and sorting](docs/getting-started.en.md#8-1-filtering-and-sorting)
    - [8-2 Each column of the table](docs/getting-started.en.md#8-2-each-column-of-the-table)
9. [Offer detail page](docs/getting-started.en.md#9-offer-detail-page)
    - [9-1 Opening the page and its layout](docs/getting-started.en.md#9-1-opening-the-page-and-its-layout)
    - [9-2 Header information and buttons](docs/getting-started.en.md#9-2-header-information-and-buttons)
    - [9-3 Selection status](docs/getting-started.en.md#9-3-selection-status)
    - [9-4 Tabs at a glance](docs/getting-started.en.md#9-4-tabs-at-a-glance)
    - [9-5 Overview tab](docs/getting-started.en.md#9-5-overview-tab)
    - [9-6 Schedule tab](docs/getting-started.en.md#9-6-schedule-tab)
    - [9-7 Images / Videos tab](docs/getting-started.en.md#9-7-images--videos-tab)
    - [9-8 Notes tab](docs/getting-started.en.md#9-8-notes-tab)
    - [9-9 Accepting or declining an offer on the job site](docs/getting-started.en.md#9-9-accepting-or-declining-an-offer-on-the-job-site)
10. [AI features](docs/getting-started.en.md#10-ai-features)
    - [10-1 Before you start](docs/getting-started.en.md#10-1-before-you-start)
    - [10-2 Company research](docs/getting-started.en.md#10-2-company-research)
    - [10-3 AI analysis](docs/getting-started.en.md#10-3-ai-analysis)
    - [10-4 Messages tab](docs/getting-started.en.md#10-4-messages-tab)
    - [10-5 Video and audio analysis](docs/getting-started.en.md#10-5-video-and-audio-analysis)
    - [10-6 Automatic processing](docs/getting-started.en.md#10-6-automatic-processing)
    - [10-7 When the AI fails](docs/getting-started.en.md#10-7-when-the-ai-fails)
11. [Mail](docs/getting-started.en.md#11-mail)
    - [11-1 Before you start](docs/getting-started.en.md#11-1-before-you-start)
    - [11-2 Fetching mail](docs/getting-started.en.md#11-2-fetching-mail)
    - [11-3 Does fetching mail change Gmail?](docs/getting-started.en.md#11-3-does-fetching-mail-change-gmail)
    - [11-4 Layout of the Mail page](docs/getting-started.en.md#11-4-layout-of-the-mail-page)
    - [11-5 Assigning mail to companies](docs/getting-started.en.md#11-5-assigning-mail-to-companies)
    - [11-6 Mail in the offer details](docs/getting-started.en.md#11-6-mail-in-the-offer-details)
    - [11-7 Replying, forwarding and composing](docs/getting-started.en.md#11-7-replying-forwarding-and-composing)
    - [11-8 Replying and drafting with AI](docs/getting-started.en.md#11-8-replying-and-drafting-with-ai)
    - [11-9 Scheduled sending and the outbox](docs/getting-started.en.md#11-9-scheduled-sending-and-the-outbox)
    - [11-10 Replying to messages on job sites](docs/getting-started.en.md#11-10-replying-to-messages-on-job-sites)
    - [11-11 AI learning your writing habits](docs/getting-started.en.md#11-11-ai-learning-your-writing-habits)
    - [11-12 Things to keep in mind](docs/getting-started.en.md#11-12-things-to-keep-in-mind)
12. [Calendar and reminders](docs/getting-started.en.md#12-calendar-and-reminders)
    - [12-1 Opening the calendar and the page layout](docs/getting-started.en.md#12-1-opening-the-calendar-and-the-page-layout)
    - [12-2 Viewing a day and a schedule](docs/getting-started.en.md#12-2-viewing-a-day-and-a-schedule)
    - [12-3 Adding, editing and deleting schedules on the Calendar page](docs/getting-started.en.md#12-3-adding-editing-and-deleting-schedules-on-the-calendar-page)
    - [12-4 Reminders and desktop notifications](docs/getting-started.en.md#12-4-reminders-and-desktop-notifications)
    - [12-5 Behavior after syncing with an external calendar](docs/getting-started.en.md#12-5-behavior-after-syncing-with-an-external-calendar)
13. [Overview (dashboard)](docs/getting-started.en.md#13-overview-dashboard)
    - [13-1 Companies to deal with](docs/getting-started.en.md#13-1-companies-to-deal-with)
    - [13-2 The five number cards](docs/getting-started.en.md#13-2-the-five-number-cards)
    - [13-3 By status](docs/getting-started.en.md#13-3-by-status)
    - [13-4 Offers received per month](docs/getting-started.en.md#13-4-offers-received-per-month)
    - [13-5 Source performance](docs/getting-started.en.md#13-5-source-performance)
    - [13-6 Upcoming schedule](docs/getting-started.en.md#13-6-upcoming-schedule)
    - [13-7 Reply deadlines](docs/getting-started.en.md#13-7-reply-deadlines)
    - [13-8 Next actions](docs/getting-started.en.md#13-8-next-actions)
14. [Entry sheets](docs/getting-started.en.md#14-entry-sheets)
    - [14-1 How the base version and company versions relate](docs/getting-started.en.md#14-1-how-the-base-version-and-company-versions-relate)
    - [14-2 Layout of the "Entry sheets" page](docs/getting-started.en.md#14-2-layout-of-the-entry-sheets-page)
    - [14-3 Filling in and auto-save](docs/getting-started.en.md#14-3-filling-in-and-auto-save)
    - [14-4 The "Basic information" section](docs/getting-started.en.md#14-4-the-basic-information-section)
    - [14-5 The "Education" section](docs/getting-started.en.md#14-5-the-education-section)
    - [14-6 The "Other content" section](docs/getting-started.en.md#14-6-the-other-content-section)
    - [14-7 Adding, renaming, reordering and deleting cards](docs/getting-started.en.md#14-7-adding-renaming-reordering-and-deleting-cards)
    - [14-8 Creating a company version on the offer detail page](docs/getting-started.en.md#14-8-creating-a-company-version-on-the-offer-detail-page)
    - [14-9 The company version editor](docs/getting-started.en.md#14-9-the-company-version-editor)
    - [14-10 Comparing with the base version and restoring](docs/getting-started.en.md#14-10-comparing-with-the-base-version-and-restoring)
    - [14-11 Adding and deleting modules for this company only](docs/getting-started.en.md#14-11-adding-and-deleting-modules-for-this-company-only)
    - [14-12 Rewriting for a company with AI](docs/getting-started.en.md#14-12-rewriting-for-a-company-with-ai)
    - [14-13 Deleting and re-creating a company version](docs/getting-started.en.md#14-13-deleting-and-re-creating-a-company-version)
    - [14-14 Things to keep in mind](docs/getting-started.en.md#14-14-things-to-keep-in-mind)
15. [Questions to ask](docs/getting-started.en.md#15-questions-to-ask)
    - [15-1 How to open it](docs/getting-started.en.md#15-1-how-to-open-it)
    - [15-2 Page layout](docs/getting-started.en.md#15-2-page-layout)
    - [15-3 General questions and company questions](docs/getting-started.en.md#15-3-general-questions-and-company-questions)
    - [15-4 Loading suggested questions](docs/getting-started.en.md#15-4-loading-suggested-questions)
    - [15-5 Adding a question](docs/getting-started.en.md#15-5-adding-a-question)
    - [15-6 Editing, marking as key, copying and deleting](docs/getting-started.en.md#15-6-editing-marking-as-key-copying-and-deleting)
    - [15-7 Viewing by scope: general questions and company questions](docs/getting-started.en.md#15-7-viewing-by-scope-general-questions-and-company-questions)
    - [15-8 Searching and filtering](docs/getting-started.en.md#15-8-searching-and-filtering)
    - [15-9 The order of questions](docs/getting-started.en.md#15-9-the-order-of-questions)
    - [15-10 Generating company questions from research with AI](docs/getting-started.en.md#15-10-generating-company-questions-from-research-with-ai)
    - [15-11 Recording their answers](docs/getting-started.en.md#15-11-recording-their-answers)
    - [15-12 Things to keep in mind](docs/getting-started.en.md#15-12-things-to-keep-in-mind)
16. [Where data is stored and backups](docs/getting-started.en.md#16-where-data-is-stored-and-backups)
    - [16-1 Where the data is stored](docs/getting-started.en.md#16-1-where-the-data-is-stored)
    - [16-2 What is in the data folder](docs/getting-started.en.md#16-2-what-is-in-the-data-folder)
    - [16-3 Backing up](docs/getting-started.en.md#16-3-backing-up)
    - [16-4 Restoring from a backup](docs/getting-started.en.md#16-4-restoring-from-a-backup)
    - [16-5 Moving to another computer or folder](docs/getting-started.en.md#16-5-moving-to-another-computer-or-folder)
    - [16-6 Resetting (clearing all data)](docs/getting-started.en.md#16-6-resetting-clearing-all-data)
    - [16-7 Privacy notes](docs/getting-started.en.md#16-7-privacy-notes)
17. [Frequently asked questions (FAQ)](docs/getting-started.en.md#17-frequently-asked-questions-faq)
    - [17-1 Starting and updating](docs/getting-started.en.md#17-1-starting-and-updating)
    - [17-2 First-run setup and the interface](docs/getting-started.en.md#17-2-first-run-setup-and-the-interface)
    - [17-3 AI setup](docs/getting-started.en.md#17-3-ai-setup)
    - [17-4 Syncing offers](docs/getting-started.en.md#17-4-syncing-offers)
    - [17-5 Offer list and details](docs/getting-started.en.md#17-5-offer-list-and-details)
    - [17-6 Company research and AI analysis](docs/getting-started.en.md#17-6-company-research-and-ai-analysis)
    - [17-7 Mail](docs/getting-started.en.md#17-7-mail)
    - [17-8 Calendar and reminders](docs/getting-started.en.md#17-8-calendar-and-reminders)
    - [17-9 Entry sheets and questions to ask](docs/getting-started.en.md#17-9-entry-sheets-and-questions-to-ask)

</details>

## Notes

- Job-site passwords, the Gmail app password, API keys and so on are stored **in plain text** in the local database. Do not save them on a shared computer, and never share the `backend/data` folder
- By default only the computer running the app can open it. After "Allow other devices" is turned on in Settings → System, other devices on the same network can open it too; the app has no login password, so turn it on only on networks you trust
- This is an unofficial tool for personal use, not affiliated with OfferBox, TechOffer or any other service. Check each site's terms of use; use it at your own risk
- AI analysis and research results are for reference only; rely on the company's own notices for important details
- For developers: Vue 3 + Vite frontend, Python / FastAPI backend, SQLite; while running, <http://localhost:10011/docs> lists every API
