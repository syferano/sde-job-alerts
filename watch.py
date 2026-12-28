"""Job watcher: reads every board in companies.json, finds new fresher SDE roles in India
and sends each one to Telegram. A "focus" block in companies.json narrows it to some
companies, a title pattern, a cap on the years of experience asked and the graduating
years wanted.

Run by GitHub Actions every 5 minutes (see .github/workflows/watch.yml). State lives in
state/state.json, committed back to the repo after each run, so a job is alerted once.

Usage:
    python watch.py                 normal run (sends alerts if TELEGRAM_* env vars are set)
    python watch.py --dry-run       print alerts instead of sending them
    python watch.py --only Amazon   read matching sources and list what passes the filter; saves nothing
"""
import argparse
import html
import json
import os
import re
import sys
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the modules below sit next to this file

import relevance  # noqa: E402
import sources  # noqa: E402
import telegram  # noqa: E402
IST = timezone(timedelta(hours=5, minutes=30))
DEADLINE_S = 330            # stop waiting for slow boards after 5.5 minutes
FAIL_ALERT_AFTER = timedelta(hours=1)
# A site showing its own maintenance or "unavailable" page (sources.SiteDown) is down on its side,
# often for routine maintenance: Workday's sites go down every Saturday, usually for up to 3 hours.
# Warn about that only when it lasts this long.
DOWN_ALERT_AFTER = timedelta(hours=12)
DESCRIBE_MAX = 40           # descriptions read per run, for new matches only
INDIVIDUAL_MAX = 8          # above this many new matches in one run, send a digest instead
FORGET_AFTER_DAYS = 45      # drop closed or long-unseen jobs from state
STALE_AFTER_DAYS = 21       # a job from a partial board not seen this long counts as closed


def load_extra(module_name):
    try:
        return __import__(module_name)
    except ImportError:
        return None


custom = load_extra("custom")
channels = load_extra("channels")


def source_key(s):
    return s.get("key") or f"{s['company']}|{s['type']}"


def due(s, now):
    """Sources with "every": N minutes run in one 5-minute slot out of N/5."""
    every = max(5, int(s.get("every", 5)))
    if every <= 5:
        return True
    n = every // 5
    slot = int(now.timestamp() // 300)
    return slot % n == zlib.crc32(source_key(s).encode()) % n


def watchlist(cfg, srcs, focused):
    """Company names third-party channels match against: the "watchlist" block (with aliases and
    LinkedIn ids) plus every company that has a board in `srcs`. With a focus, only the
    companies whose boards are kept."""
    boards = {s["company"] for s in srcs if s["type"] != "channel"}
    watch = {k: dict(v) for k, v in (cfg.get("watchlist") or {}).items() if not focused or k in boards}
    for name in boards:
        watch.setdefault(name, {})
    return watch


def make_match(focus):
    """classify() plus the focus block's title pattern. Hiring challenges skip the title pattern,
    since they don't name a role. A board that reports its own level ("entry") overrides the
    level guessed from the title."""
    titles = re.compile(focus["titles"], re.I) if focus.get("titles") else None
    full_time = focus.get("new_grad_only")   # internships out, unless they lead to the full-time job
    years = focus.get("grad_years") or relevance.GRAD_YEARS

    def match(s, j):
        c = relevance.classify(j["title"], j.get("location", ""), s.get("india_only"), s.get("relaxed"), years)
        if not c:
            return None
        if titles and c["kind"] != "challenge" and not titles.search(j["title"]):
            return None
        if full_time and c["kind"] == "intern" and not re.search(r"\b(full[- ]?time|fte|ppo)\b", j["title"], re.I):
            return None
        if j.get("level") == "entry":
            c["level"] = "entry"
        return c
    return match


def read_source(s, watch):
    kind = s["type"]
    if kind == "custom":
        return getattr(custom, s["fn"])()
    if kind == "channel":
        return getattr(channels, s["fn"])(watch, **(s.get("args") or {}))
    return sources.READERS[kind](s)


def describe(s, j):
    """A posting's description, read only for new matches: from the board's reader for standard
    boards, from <fn>_describe in custom.py where one exists (e.g. apple_describe), else whatever
    text the reader already gave. None when the description couldn't be fetched."""
    if s["type"] == "channel":
        return j.get("text") or ""
    if s["type"] == "custom":
        fn = getattr(custom, s["fn"] + "_describe", None)
        if j.get("text") or not fn:
            return j.get("text") or ""
        try:
            return fn(j)
        except Exception:  # noqa: BLE001 - reported as None; the caller decides
            return None
    return sources.describe(s, j)


def read_all(srcs, watch):
    """Read sources in parallel; sources sharing a "group" run one after another (for sites that
    rate-limit bursts). Returns [(source, jobs or None, error or None)] in the order given."""
    groups = {}
    for s in srcs:
        groups.setdefault(s.get("group") or source_key(s), []).append(s)
    got, lock = {}, threading.Lock()

    def run(group):
        for s in group:
            try:
                r = (s, read_source(s, watch), None)
            except Exception as e:  # noqa: BLE001 - any failure is reported per source
                r = (s, None, f"{type(e).__name__}: {str(e)[:140]}")
            with lock:
                got[source_key(s)] = r

    ex = ThreadPoolExecutor(max_workers=20)
    wait([ex.submit(run, g) for g in groups.values()], timeout=DEADLINE_S)
    with lock:
        return [got.get(source_key(s)) or (s, None, "TimeoutError: no answer in time") for s in srcs]


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def fmt_job(j):
    bits = [html.escape(j["l"][:80] or "India")]
    bits.append({"intern": "Internship", "challenge": "Hiring challenge"}.get(j["k"], "Entry-level" if j["lv"] == "entry" else "Level not stated"))
    bits += [html.escape(t) for t in j.get("tags") or []]
    if j.get("via"):
        bits.append(f"via {html.escape(j['via'])}")
    return (f"🆕 <b>{html.escape(j['c'])}</b> · {html.escape(j['t'])}\n"
            f"📍 {' · '.join(bits)}\n<a href=\"{html.escape(j['u'], quote=True)}\">Open the posting</a>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", help="company name (substring) to test; saves nothing")
    ap.add_argument("--state", default=str(HERE / "state" / "state.json"))
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    cfg = json.loads((HERE / "companies.json").read_text(encoding="utf-8"))
    focus = cfg.get("focus") or {}
    keep = {n.lower() for n in focus.get("sources") or []}
    configured = [s for s in cfg["sources"] if not keep or s["company"].lower() in keep]
    srcs = [s for s in configured if not s.get("off")]
    match = make_match(focus)
    max_years = focus.get("max_years")
    send_first = bool(focus.get("send_first_read"))   # a new board's open matches are sent, not baselined
    rules = {"new_grad_only": bool(focus.get("new_grad_only")), "years": focus.get("grad_years")}
    label = focus.get("label") or "fresher SDE roles in India"
    now = datetime.now(timezone.utc)
    today = now.astimezone(IST).strftime("%Y-%m-%d")
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    live = telegram.configured() and not args.dry_run   # really sending to Telegram

    if args.only:
        srcs = [s for s in srcs if args.only.lower() in s["company"].lower()]
    else:
        srcs = [s for s in srcs if due(s, now)]

    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    st_sources = state.setdefault("sources", {})
    st_jobs = state.setdefault("jobs", {})

    # Sources left out (removed, or outside the focus) lose their state before anything is
    # sent: their unsent alerts are dropped, and if they come back their first read is a
    # silent baseline instead of a flood of old roles.
    if not args.only:
        live_keys = {source_key(s) for s in configured}
        for k in list(st_sources):
            if k not in live_keys:
                del st_sources[k]
        for jid in list(st_jobs):
            if st_jobs[jid]["src"] not in live_keys:
                del st_jobs[jid]

    # --- read every due board, with an overall deadline. Company boards are handled before
    # third-party channels so a channel's copy of a job seen on the company board is skipped.
    results = read_all(srcs, watchlist(cfg, configured, bool(keep)))
    results.sort(key=lambda r: r[0]["type"] == "channel")

    if args.only:
        for s, jobs, err in results:
            print(f"== {s['company']} ({s['type']}): {err or f'{len(jobs)} postings read'}")
            for j in jobs or []:
                c = match(s, j)
                if c:
                    text = describe(s, j)
                    keep_it, tags = relevance.check_description(text or "", c["level"], max_years, j["title"], **rules)
                    who = f"{j['company']}: " if j.get("company") else ""
                    note = ("" if keep_it else "DROPPED, ") + "; ".join(tags) + (" (description unreadable)" if text is None else "")
                    url = sources.direct_url(s, j) if keep_it else j["url"]
                    print(f"   + {who}{j['title']} | {j.get('location', '')[:60]} | {c['kind']}/{c['level']}"
                          f"{' | ' + note if note else ''} | {url}")
        sys.stdout.flush()
        os._exit(0)

    # Titles already known from company boards, to skip third-party reposts of the same job.
    known_titles = {(v["c"].lower(), norm_title(v["t"])) for v in st_jobs.values() if not v.get("via")}

    new_alerts, health_notes = [], []
    for s, jobs, err in results:
        key = source_key(s)
        info = st_sources.setdefault(key, {})
        if err:
            if not info.get("fail_since"):
                info["fail_since"] = stamp
            info["err"] = err
            since = datetime.strptime(info["fail_since"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            down = err.startswith("SiteDown: ")
            if now - since >= (DOWN_ALERT_AFTER if down else FAIL_ALERT_AFTER) and not info.get("fail_alerted") \
                    and not s.get("quiet") and (live or args.dry_run):
                info["fail_alerted"] = True
                name = html.escape(s["company"])
                if down:
                    health_notes.append(f"⚠️ <b>{name}</b>'s careers site has been down for over "
                                        f"{DOWN_ALERT_AFTER.total_seconds() / 3600:g} hours: "
                                        f"{html.escape(err[len('SiteDown: '):])}. The watcher keeps trying every run.")
                else:
                    health_notes.append(f"⚠️ Can't read <b>{name}</b> ({s['type']}) for over an hour: {html.escape(err)}")
            continue
        if info.get("fail_alerted"):
            health_notes.append(f"✅ <b>{html.escape(s['company'])}</b> can be read again")
        info.pop("fail_since", None)
        info.pop("fail_alerted", None)
        info.pop("err", None)
        first_read = "init" not in info
        info.setdefault("init", stamp)

        seen_now = set()
        for j in jobs:
            c = match(s, j)
            if not c:
                continue
            company = j.get("company") or s["company"]
            jid = f"{key}#{j['id']}"
            seen_now.add(jid)
            rec = st_jobs.get(jid)
            if rec:
                if rec.get("ls") != today:
                    rec["ls"] = today
                if not rec.get("open"):
                    rec["open"], rec["cl"] = True, None
                continue
            rec = {"c": company, "t": j["title"].strip(), "l": (j.get("location") or "").strip()[:120], "u": j["url"],
                   "src": key, "fs": stamp, "ls": today, "k": c["kind"], "lv": c["level"], "p": j.get("posted", ""),
                   "open": True}
            if s.get("via"):
                rec["via"] = j.get("via") or s["via"]
            else:
                known_titles.add((company.lower(), norm_title(rec["t"])))
            st_jobs[jid] = rec
            if first_read and not send_first:
                rec["st"] = "baseline"          # a board's first read sets its baseline silently
            elif s.get("via") and (company.lower(), norm_title(rec["t"])) in known_titles:
                rec["st"] = "dup"               # already seen on the company's own board
            else:
                rec["st"] = "pending"
                new_alerts.append((s, j, jid, rec))

        # Closures: only boards read in full can say a job is gone.
        if not getattr(jobs, "partial", False):
            for jid, rec in st_jobs.items():
                if rec["src"] == key and rec.get("open") and jid not in seen_now:
                    rec["open"], rec["cl"] = False, today

    # --- read descriptions of the new matches; drop the ones that want too many years or aren't
    # for new graduates. A match is never sent unchecked: past DESCRIBE_MAX, or when its
    # description can't be fetched and the decision rests on it, it is forgotten here and
    # comes back as new in the next run.
    def check(item):
        s, j, jid, rec = item
        text = describe(s, j)
        keep, tags = relevance.check_description(text or "", rec["lv"], max_years, rec["t"], **rules)
        return item, text, keep, tags, (sources.direct_url(s, j) if keep else None)

    for _, _, jid, _ in new_alerts[DESCRIBE_MAX:]:
        del st_jobs[jid]
    for (s, j, jid, rec), text, keep, tags, url in ThreadPoolExecutor(8).map(check, new_alerts[:DESCRIBE_MAX]):
        if text is None and not keep:
            del st_jobs[jid]
            continue
        rec["tags"] = tags + (j.get("tags") or [])
        if url:
            rec["u"] = url
        if not keep:
            rec["st"] = "skip"

    # --- send: this run's matches plus any earlier sends that failed
    pending = [(jid, rec) for jid, rec in st_jobs.items() if rec.get("st") == "pending"]
    pending.sort(key=lambda x: (x[1]["fs"], x[1]["c"], x[1]["t"]))
    send = telegram.send if live else (lambda text, silent=False: print("\n--- alert ---\n" + text))
    # Without Telegram set up, alerts are printed and stay pending, so they go out once it is.
    # A dry run marks them sent in its own throwaway state file.
    mark_sent = live or args.dry_run
    if not live and not args.dry_run:
        print("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set: printing alerts; they stay unsent until Telegram is set up.")

    # A one-off message set in the focus block ("notice"), e.g. to say what alerts cover after the
    # rules change. Sent once, before this run's alerts; the state keeps its checksum.
    notice = focus.get("notice")
    if notice and mark_sent and state.get("notice") != zlib.crc32(notice.encode()):
        try:
            send(notice)
            state["notice"] = zlib.crc32(notice.encode())
        except Exception as e:  # tried again next run
            print(f"Notice failed: {type(e).__name__}: {e}")

    try:
        if len(pending) <= INDIVIDUAL_MAX:
            for jid, rec in pending:
                send(fmt_job(rec))
                if mark_sent:
                    rec["st"] = "sent"
        else:
            head = f"🆕 <b>{len(pending)} new {html.escape(label)}</b>"
            for i, msg in enumerate(telegram.chunks([head] + [fmt_job(rec) for _, rec in pending])):
                send(msg, silent=i > 0)
            for jid, rec in pending:
                if mark_sent:
                    rec["st"] = "sent"
    except Exception as e:  # unsent jobs stay pending and go out next run
        print(f"Telegram send failed: {type(e).__name__}: {e}")

    # --- one state change a day, so the workflow commits and GitHub sees the repo as active
    # (it turns off scheduled workflows after 60 days without activity). No message is sent:
    # Telegram gets only new roles, and a warning if a board can't be read for an hour.
    if state.get("beat") != today:
        state["beat"] = today
    if health_notes:
        try:
            for m in telegram.chunks(health_notes, sep="\n"):
                send(m, silent=True)
        except Exception as e:
            print(f"Health note failed: {e}")

    # --- tidy state: close stale jobs from partial boards, forget old ones
    stale = (now - timedelta(days=STALE_AFTER_DAYS)).astimezone(IST).strftime("%Y-%m-%d")
    forget = (now - timedelta(days=FORGET_AFTER_DAYS)).astimezone(IST).strftime("%Y-%m-%d")
    for jid in list(st_jobs):
        rec = st_jobs[jid]
        if rec.get("open") and rec.get("ls", today) < stale:
            rec["open"], rec["cl"] = False, today
        if not rec.get("open") and (rec.get("cl") or rec.get("ls", today)) < forget:
            del st_jobs[jid]
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    write_open_jobs(st_jobs, now, label)

    ok = sum(1 for _, _, e in results if not e)
    print(f"{stamp}: read {ok}/{len(results)} sources; {len(new_alerts)} new match(es); "
          f"{sum(1 for r in st_jobs.values() if r.get('st') == 'pending')} unsent.")
    for s, _, e in results:
        if e:
            print(f"  failed: {s['company']} ({s['type']}): {e}")
    sys.stdout.flush()
    os._exit(0)  # don't wait for boards that never answered


def write_open_jobs(st_jobs, now, label):
    rows = sorted((r for r in st_jobs.values() if r.get("open") and r.get("st") in ("sent", "baseline")),
                  key=lambda r: (r["fs"], r["c"]), reverse=True)
    out = [
        f"# Open {label}",
        "",
        f"Updated {now.astimezone(IST):%d %b %Y, %H:%M} IST: {len(rows)} roles at {len({r['c'] for r in rows})} companies. "
        "\"First seen\" is when the watcher first found the posting; roles present when a board was first added show that date.",
        "",
        "| First seen | Company | Role | Location | Type |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        kind = {"intern": "Internship", "challenge": "Hiring challenge"}.get(r["k"], "Entry-level" if r["lv"] == "entry" else "Level not stated")
        tags = "; ".join(r.get("tags") or [])
        cell = lambda x: x.replace("|", "/").replace("\n", " ")
        out.append(f"| {r['fs'][:10]} | {cell(r['c'])} | [{cell(r['t'])}]({r['u']}) | {cell(r['l'][:60])} | "
                   f"{kind}{'; ' + cell(tags) if tags else ''}{' (via ' + r['via'] + ')' if r.get('via') else ''} |")
    (HERE / "OPEN_JOBS.md").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
