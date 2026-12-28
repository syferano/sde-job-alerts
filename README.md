# SDE job alerts

**Now watching 25 companies.** Google since 18 Dec 2026; Apple, Adobe, Atlassian, Stripe and Databricks since 19 Dec 2026. Since 24 Dec 2026, also 17 companies that pay fresher SDEs in India about ₹2L a month in base salary: Rippling, Glean, LinkedIn, Meta, Sprinklr, slice, Navi, Harness, Capital One, Postman, Nutanix, InMobi, CRED, Uber, Goldman Sachs, Wayfair and Meesho. Eternal and Walmart Global Tech joined the same day. Every run it reads their careers sites for India, plus Unstop and HackerEarth for their hiring challenges. When a new full-time software engineering role for 2027 or 2028 graduates appears, it sends a Telegram message with the link (2028 added on 28 Dec 2026; internships stay out). Telegram gets nothing else, apart from a warning if a site can't be read for an hour and a one-off note when the rules change. See [Focus](#focus) for the rules and how to go back to all 95 companies.

It runs on GitHub Actions, so nothing needs to stay on at home. The roles open right now are listed in [OPEN_JOBS.md](OPEN_JOBS.md).

## Setup (once)

1. In Telegram, open **@BotFather**, send `/newbot`, and choose a name and a username. BotFather replies with a token.
2. From this folder, run `python setup_telegram.py`.
3. Paste the token when asked. Typing stays hidden.
4. Open your new bot and press **Start**.

The script then:
- sends a test message;
- saves the token and your chat id as this repo's Actions secrets (it needs the GitHub CLI, `gh`, signed in);
- starts the first run.

The first read of each board records what is already there without alerting. After that, every new matching role is sent once.

## What gets sent

While the focus block is in companies.json, its rules come first; see [Focus](#focus). Without it, a posting is sent when all of these hold:

- **Software role.** The title names a software role: software, developer, SDE, SDET, full stack, backend, mobile, ML/AI, data engineer, DevOps or SRE, platform or infrastructure engineer, embedded or firmware, FPGA, quant developer, technology analyst, and so on.
- **Not another field.** The title isn't sales, support, solutions, research scientist, product or program management, design, HR or finance, or analog or VLSI hardware.
- **In India.** The location is in India, or the board is already limited to India.
- **Not senior.** The title doesn't say Senior, Staff, Principal, Lead, Manager, Architect, II/III, SDE-3 or a level above 1, LMTS/SMTS, or "N+ years".
- **No other graduating year.** The title names no graduating year other than 2027 or 2028 (`GRAD_YEARS` in relevance.py; before 28 Dec 2026 only 2027), and isn't a summer internship.
- **Few years asked.** For a new match whose description can be read, the description doesn't ask for 3 or more years of experience, unless the title marks the role as entry-level.

Each alert says whether the role is entry-level, an internship, a hiring challenge, or of unstated level. It also shows what the description asks for where it says so: the graduating years it names (for example "for 2027 graduates"), years of experience, a CGPA cut-off, or named colleges.

Up to 8 new roles in a run arrive as separate messages. More than that arrive as one digest.

The only other messages, both silent:
- **Unreadable board:** a board that can't be read for an hour gets one warning, so silence never means the watcher is broken. The exception is a site showing its own maintenance or "currently unavailable" page, which is down on its side and comes back by itself. That gets a warning only after 12 hours. Workday's sites (Adobe, Sprinklr and others) do this every Saturday for weekly maintenance, from about 2 AM US Eastern (12:30 PM IST), usually for up to 3 hours. On 26 Dec 2026 Adobe and Sprinklr were down from 12:37 PM IST.
- **Readable again:** when that board works again, you get a note.

There is no daily check-in message. When the rules change, a one-off note can say so (`notice`, see [Focus](#focus)).

## Where it looks

**Company career sites.** Most are read through the job-board software behind them:
- Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Rippling;
- Workday, with each site's own India filter;
- Eightfold, Oracle Recruiting, Radancy, TurboHire, Kula.

The rest are read from their own pages or APIs, in [custom.py](custom.py): Google, Apple, Meta, Amazon, Goldman Sachs, D. E. Shaw, Citadel, Bloomberg, ServiceNow and others.

**Third-party channels**, in [channels.py](channels.py). These are kept only when a watched company posted the role:
- **LinkedIn search:** the public job search, one query across the watched companies' LinkedIn pages for roles posted in the last hour. (LinkedIn the company is a separate source: its own openings, read from its LinkedIn company page, since its careers site lists jobs only there.)
- **Unstop:** jobs, internships, hiring challenges, hackathons and competitions.
- **HackerEarth:** hiring challenges.

A channel's copy of a role already seen on the company's own site is skipped.

Not covered:
- **Naukri, Indeed, Foundit, Instahyre, Hirist, Wellfound:** they need a login or captcha, or block scripts.
- **Ebullient Securities:** publishes no job list.
- **Wayfair, partly:** its job board answers most requests from GitHub's servers with "429 Too Many Requests", and its Avature site has no public list. Some reads get through: it was refused every run from 18 to 24 Dec 2026, then read at least six times between 24 Dec 22:47 and 26 Dec 07:17 UTC. A new Wayfair role is sent at the next read that gets through, so it can be hours late. It's marked quiet, so the refusals send no warnings.
- **JPMorgan Chase:** its careers server was in an Oracle outage when this was set up. It's configured and starts working when the server is back.

## How fast

The workflow asks GitHub for a run every 5 minutes, but GitHub decides when scheduled runs actually start. From 18 to 23 Dec 2026 it started one only every 3 to 7 hours (22 runs in 5 days), so an alert can come hours after a posting goes live.

**Laptop timer (since 24 Dec 2026).** While the laptop is on, a Windows Task Scheduler task asks GitHub to run the workflow every 5 minutes, through the GitHub CLI (`gh`) signed in on the laptop. The check itself still runs on GitHub, with the Telegram secrets stored there and the one saved state, so the laptop holds no token and the two can't send the same alert twice. When the laptop is off or asleep, at night for example, GitHub's own schedule carries on. Details in [laptop_timer.py](laptop_timer.py):

- `python laptop_timer.py install` copies the script to `%LOCALAPPDATA%\sde-job-alerts` and adds the task "SDE job alerts (every 5 min)". It runs with `pythonw`, so no window opens. It doesn't wake the laptop. Run it again after changing the script.
- `python laptop_timer.py status` shows the task's last and next run and the end of its log, `%LOCALAPPDATA%\sde-job-alerts\timer.log`.
- `python laptop_timer.py uninstall` removes the task.

A tick is skipped while a run is already queued or running. Another way to get 5-minute checks around the clock is an outside scheduler such as cron-job.org sending the same workflow dispatch.

LinkedIn often refuses scripted requests. If GitHub's servers get refused for good, LinkedIn simply stays quiet, and the company sites still cover those companies.

To run the watcher itself on another always-on machine, use a loop such as `while true; do python3 watch.py; sleep 120; done` with the two `TELEGRAM_*` variables set, and turn off the GitHub workflow so the two don't alert twice. Wayfair is read more reliably that way.

## Files

| File | What it is |
|---|---|
| [companies.json](companies.json) | Every board read: its type, address and India filter. Also the watchlist of companies the channels look for, with their LinkedIn ids. |
| [watch.py](watch.py) | Reads the boards, finds new matches, sends alerts, saves state. |
| [relevance.py](relevance.py) | The title, location and description rules above. |
| [sources.py](sources.py) | Readers for the job-board platforms. |
| [custom.py](custom.py) | Readers for sites with their own software. |
| [channels.py](channels.py) | LinkedIn, Unstop, HackerEarth. |
| [telegram.py](telegram.py) | Sends messages. |
| [setup_telegram.py](setup_telegram.py) | One-time Telegram setup. |
| [laptop_timer.py](laptop_timer.py) | The laptop's 5-minute timer that asks GitHub for a run. |
| `state/state.json` | What has been seen and sent. The workflow commits it after each run that changed something. |
| [OPEN_JOBS.md](OPEN_JOBS.md) | Matching roles open now, newest first. |

## Focus

The `focus` block at the top of companies.json narrows the watcher. It now holds 25 companies: Google, Apple, Adobe, Atlassian, Stripe and Databricks; since 24 Dec 2026, seventeen that pay fresher SDEs in India about ₹2L a month in base salary (Rippling, Glean, LinkedIn, Meta, Sprinklr, slice, Navi, Harness, Capital One, Postman, Nutanix, InMobi, CRED, Uber, Goldman Sachs, Wayfair, Meesho); and, added later that day, Eternal and Walmart Global Tech.

- **Sources read:** only those named in `sources`: these companies' own careers sites, Unstop and HackerEarth. The two channels look only for these companies. The LinkedIn search channel is left out: every one of them posts on its own site, and LinkedIn's copies carry no level or qualifications, so senior roles would slip through.
- **How each site is read:**

  | Company | Site | Requirements read from |
  |---|---|---|
  | Google | careers site, Early level, India, every page | minimum qualifications |
  | Apple | jobs.apple.com, India, newest 40 | minimum qualifications (details API) |
  | Adobe | Workday `external_experienced`, India, all pages (about 55 jobs) | job description. Adobe's `external_university` site is switched off (it redirects to Workday's outage page) |
  | Atlassian | the all-jobs page (worldwide; India by location) | the job's own page |
  | Stripe, Databricks | Greenhouse, all jobs (worldwide; India by location) | job description |
  | Glean, Harness, InMobi | Greenhouse, all jobs | job description |
  | Rippling | Rippling's own board, all jobs | job description (one request per new match) |
  | Sprinklr, Postman, Capital One | Workday, India | job description |
  | Meesho, CRED | Lever, all jobs | job description (comes with the list) |
  | Uber | Oracle Recruiting, India | description, responsibilities and qualifications (one request per new match) |
  | Navi | TurboHire | job description, plus its experience field turned into "Requires N to M years of experience" |
  | slice | Kula | the job's own page (the list carries only a pointer to the description) |
  | Meta | metacareers.com, India | the job page's structured data (description and qualifications) |
  | LinkedIn | LinkedIn's public job search, its own company page, India | the job's guest page, plus LinkedIn's seniority level ("Entry level" counts as a new-grad sign; the years asked still apply) |
  | Nutanix | its XML feed of every job | job description (in the feed) |
  | Wayfair | its job board, India | job description (in the list) |
  | Goldman Sachs | higher.gs.com, India, newest 50 | job description (in the list). Its campus roles count as entry-level |
  | Walmart Global Tech | Workday, India, newest 60 | job description. Its freshers mostly come through hiring challenges (Sparkathon, CodeHers), which the Unstop and HackerEarth checks look for |
  | Eternal | its LinkedIn pages: Eternal, Zomato, Blinkit, District, Grofers, India. eternal.com/careers lists no jobs and links only to LinkedIn | the job's guest page, as for LinkedIn. The brand that posted it is shown in the alert. None of these pages had a job open on 24 Dec 2026 |

- **Title:** must match `titles`: Software Engineer, software developer, Software Development Engineer, SWE/SDE, Member of Technical Staff (MTS/AMTS), Site Reliability Engineer, Applications Engineer, ML engineer, University Graduate/new grad, or (since 24 Dec 2026) backend, frontend, full-stack, Android, iOS or mobile engineer/developer. That leaves out Data Engineer, Web Solutions Engineer, data-center roles and the like. Senior titles, including "Software Engineer II", stay out as before. Hiring challenges don't need a matching title.
- **Experience:** with `max_years: 0`, a role whose requirements ask for any years of experience is dropped. The exception is a title that names it a University Graduate, new-grad, or 2027 or 2028 Graduate role. Raise `max_years` to 1 to also get roles asking for a year. A description that can't be fetched is tried again in the next run.
- **Graduating years (`grad_years`: 2027 and 2028 since 28 Dec 2026, 2027 only before):** a title that names only other years is dropped, and so is a role whose description names graduating years, none of them listed. When a kept role's description names graduating years, the alert shows them, for example "for 2027 graduates". A role for 2027 graduates may want the degree finished by a set date, so check that cutoff before applying.
- **New graduates only (`new_grad_only`, since 23 Dec 2026):** a role is sent only with a positive sign it is for new graduates. That can be an entry-level title (new grad, graduate, university, early career, junior, SDE-1, Engineer I …), Google's own Early level, or new-grad wording in the description (new grad, recent graduate, fresher, entry-level, 0–1 years, class of 2027 …). "No years mentioned" is no longer enough. Internships are left out unless the title also says full-time, FTE or PPO; hiring challenges are still sent. A match is never sent unchecked: if its description can't be fetched, it is retried in the next run.
- **Links:** each alert links to the job's own page. Greenhouse's company links (Stripe's `stripe.com/jobs/search?gh_jid=…`, Databricks' `…/open-positions/job?gh_jid=…`) only redirect to the job while it's open, so the watcher follows that redirect once and sends the page it lands on (`stripe.com/careers/listing/<title>/<id>`). A closed job's page can't be shown, so apply soon after an alert.
- **First read:** with `send_first_read: true`, a board newly added to the focus sends the matching roles it already has open (after the experience check), instead of recording them silently.
- **Notice:** `notice` is a one-off Telegram message, sent once by the next run, before its alerts. The state keeps its checksum, so new text is sent once more. Used on 28 Dec 2026 to say the alerts now cover 2027 or 2028 graduates.

On 18 Dec 2026 Google had 28 Early-level openings in India. One was a software role, Software Engineer, Security/Privacy, and it asks for 1 year of experience, so nothing matched. On 19 Dec 2026 the five new companies had 9 India roles with matching titles. Eight ask for 3 to 8 years and were dropped. One was sent: Stripe's Software Engineer, New Grad (Bangalore).

On 24 Dec 2026, with the 17 new companies, 20 India roles had matching titles and none were for new graduates: each asked for experience (Goldman Sachs' Analyst role 1.5 to 2.5 years, LinkedIn's and Postman's 2+, Rippling's 3+, Glean's 6+, Meta's 8+ …) or said nothing about new graduates. So nothing was sent; the next new-grad posting at any of the 23 will be.

On 28 Dec 2026, when 2028 graduates were added, no open India role at the 25 companies newly qualified. The roles with matching titles all ask for experience or say nothing about new graduates, so the first run sent only the notice. Wayfair couldn't be read that day (429).

**Go back to all companies:** delete the `focus` block. Boards outside the focus lose their saved state while it's on, so their first read afterwards is a silent baseline, not a flood of old roles.

## Changing it

**Add a company.** Add an entry to `sources` in companies.json, for example `{"company": "Name", "type": "greenhouse", "token": "boardtoken"}`. Copy the shape of an entry with the same `type`.

Other settings on an entry:
- `"every": 30` reads the board every 30 minutes;
- `"off": true` pauses it;
- `"india_only": true` marks a board that is already limited to India.

**Test a board without saving or sending anything:** `python watch.py --only Name`. It lists every posting that passes the filter.

**Rehearse a full run:** `python watch.py --dry-run --state some/other/path.json`. It prints the alerts instead of sending them.

**Pause everything.** On the repo's Actions tab, open "Watch job boards" and choose "Disable workflow".

GitHub turns off scheduled workflows in a repo with no activity for 60 days. The watcher writes the date into the state file once a day, without sending anything, and that change is committed, which keeps the repo active.
