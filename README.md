# SDE job alerts

**Now watching six companies: Google (since 18 Dec 2026), plus Apple, Adobe, Atlassian, Stripe and Databricks (since 19 Dec 2026).** Every 5 minutes it reads their careers sites for India, plus Unstop and HackerEarth for their hiring challenges. When a new software engineering role that a 2027 graduate can apply to appears, it sends a Telegram message with the link. Telegram gets nothing else, apart from a warning if a site can't be read for an hour. See [Focus](#focus) for the rules and how to go back to all 95 companies.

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
- **No other graduating year.** The title doesn't name another graduation year (2025, 2026, 2028) or a summer internship.
- **Few years asked.** For a new match whose description can be read, the description doesn't ask for 3 or more years of experience, unless the title marks the role as entry-level.

Each alert says whether the role is entry-level, an internship, a hiring challenge, or of unstated level. It also shows what the description asks for where it says so: years of experience, a CGPA cut-off, or named colleges.

Up to 8 new roles in a run arrive as separate messages. More than that arrive as one digest.

The only other messages, both silent:
- **Unreadable board:** a board that can't be read for an hour gets one warning, so silence never means the watcher is broken.
- **Readable again:** when that board works again, you get a note.

There is no daily check-in message.

## Where it looks

**Company career sites.** Most are read through the job-board software behind them:
- Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Rippling;
- Workday, with each site's own India filter;
- Eightfold, Oracle Recruiting, Radancy, TurboHire, Kula.

The rest are read from their own pages or APIs, in [custom.py](custom.py): Google, Apple, Meta, Amazon, Goldman Sachs, D. E. Shaw, Citadel, Bloomberg, ServiceNow and others.

**Third-party channels**, in [channels.py](channels.py). These are kept only when a watched company posted the role:
- **LinkedIn:** the public job search, one query across the watched companies' LinkedIn pages for roles posted in the last hour.
- **Unstop:** jobs, internships, hiring challenges, hackathons and competitions.
- **HackerEarth:** hiring challenges.

A channel's copy of a role already seen on the company's own site is skipped.

Not covered:
- **Naukri, Indeed, Foundit, Instahyre, Hirist, Wellfound:** they need a login or captcha, or block scripts.
- **Eternal (Zomato, Blinkit):** hires only through employee referrals.
- **Ebullient Securities:** publishes no job list.
- **JPMorgan Chase:** its careers server was in an Oracle outage when this was set up. It's configured and starts working when the server is back.

## How fast

GitHub starts scheduled runs every 5 minutes at best, and often a few minutes late. Expect most alerts within 5–15 minutes of a posting going live.

LinkedIn often refuses scripted requests. If GitHub's servers get refused for good, LinkedIn simply stays quiet, and the company sites still cover those companies.

For faster checks, run the watcher on any always-on machine. Use a loop such as `while true; do python3 watch.py; sleep 120; done` with the two `TELEGRAM_*` variables set. Then turn off the GitHub workflow so the two don't alert twice.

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
| `state/state.json` | What has been seen and sent. The workflow commits it after each run that changed something. |
| [OPEN_JOBS.md](OPEN_JOBS.md) | Matching roles open now, newest first. |

## Focus

The `focus` block at the top of companies.json narrows the watcher. It now holds Google, Apple, Adobe, Atlassian, Stripe and Databricks:

- **Sources read:** only those named in `sources`: the six companies' own careers sites, Unstop and HackerEarth. The two channels look only for these six. LinkedIn is left out: all six post on their own sites, and LinkedIn's copies carry no level or qualifications, so senior roles would slip through.
- **How each site is read:**

  | Company | Site | Requirements read from |
  |---|---|---|
  | Google | careers site, Early level, India, every page | minimum qualifications |
  | Apple | jobs.apple.com, India, newest 40 | minimum qualifications (details API) |
  | Adobe | Workday `external_experienced`, India, all pages (about 55 jobs) | job description. Adobe's `external_university` site is switched off (it redirects to Workday's outage page) |
  | Atlassian | the all-jobs page (worldwide; India by location) | the job's own page |
  | Stripe, Databricks | Greenhouse, all jobs (worldwide; India by location) | job description |

- **Title:** must match `titles`: Software Engineer, software developer, Software Development Engineer, SWE/SDE, Member of Technical Staff (MTS/AMTS), Site Reliability Engineer, Applications Engineer, ML engineer, or University Graduate/new grad. That leaves out Data Engineer, Web Solutions Engineer, data-center roles and the like. Senior titles, including "Software Engineer II", stay out as before. Hiring challenges don't need a matching title.
- **Experience:** with `max_years: 0`, a role whose requirements ask for any years of experience is dropped. The exception is a title that names it a University Graduate, new-grad or 2027 Graduate role. Raise `max_years` to 1 to also get roles asking for a year. A description that can't be fetched lets the role through, so nothing is lost to a network error.
- **Graduating year:** titles naming another year (2025, 2026, 2028) are dropped, as before.
- **New graduates only (`new_grad_only`, since 23 Dec 2026):** a role is sent only with a positive sign it is for new graduates. That can be an entry-level title (new grad, graduate, university, early career, junior, SDE-1, Engineer I …), Google's own Early level, or new-grad wording in the description (new grad, recent graduate, fresher, entry-level, 0–1 years, class of 2027 …). "No years mentioned" is no longer enough. With `grad_year: 2027`, a description that names graduating years without 2027 drops the role. Internships are left out unless the title also says full-time, FTE or PPO; hiring challenges are still sent. A match is never sent unchecked: if its description can't be fetched, it is retried in the next run.
- **Links:** each alert links to the job's own page. Greenhouse's company links (Stripe's `stripe.com/jobs/search?gh_jid=…`, Databricks' `…/open-positions/job?gh_jid=…`) only redirect to the job while it's open, so the watcher follows that redirect once and sends the page it lands on (`stripe.com/careers/listing/<title>/<id>`). A closed job's page can't be shown, so apply soon after an alert.
- **First read:** with `send_first_read: true`, a board newly added to the focus sends the matching roles it already has open (after the experience check), instead of recording them silently.

On 18 Dec 2026 Google had 28 Early-level openings in India. One was a software role, Software Engineer, Security/Privacy, and it asks for 1 year of experience, so nothing matched. On 19 Dec 2026 the five new companies had 9 India roles with matching titles. Eight ask for 3 to 8 years and were dropped. One was sent: Stripe's Software Engineer, New Grad (Bangalore).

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
