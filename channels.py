"""Third-party sites where the watched companies also post jobs and hiring challenges.

A source entry {"type": "channel", "fn": "unstop", "via": "Unstop"} calls unstop(watch) here.
`watch` maps each watched company's name to {"aliases": [...], "linkedin": [company ids]};
see "watchlist" in companies.json. Every item names the watched company it belongs to, so a
repost of a job already seen on the company's own board is recognised and skipped.

Tested on 18 Dec 2026. Naukri, Indeed, Foundit, Instahyre, Hirist and Wellfound were
also checked: they need a login or a captcha, or block scripts, so they aren't read.
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse
from datetime import datetime, timezone

from sources import done, http

DETAIL = re.compile(r"\s*\([^)]*\)")
NOISE = re.compile(r"\b(inc|ltd|limited|pvt|private|llc|llp|plc|india|co|company|corporation|corp|technologies|technology|"
                   r"tech|labs|services|solutions|global|group|the|and)\b")


def _norm(s):
    s = re.sub(r"[^a-z0-9]+", " ", DETAIL.sub(" ", (s or "").lower()))
    return " ".join(NOISE.sub(" ", s).split())


def _names(name, info):
    base = DETAIL.sub("", name).strip()
    return {base, *base.split(" / "), *(info.get("aliases") or [])}


def matcher(watch, strict=False):
    """Return canon(org_name) -> the watched company's name, or None.
    strict: the organiser's name, minus words like Pvt Ltd / India / Technologies, must equal a
    watched name or alias (for open sites such as Unstop, where "Visa Consultants" isn't Visa).
    Otherwise a watched name anywhere in it is enough (LinkedIn results are already filtered by company)."""
    if strict:
        table = {_norm(n): name for name, info in watch.items() for n in _names(name, info) if _norm(n)}
        return lambda org: table.get(_norm(org))
    pats = []
    for name, info in watch.items():
        for n in _names(name, info):
            if len(n.strip()) >= 3:
                pats.append((re.compile(r"(?<![a-z0-9])" + re.escape(n.strip().lower()) + r"(?![a-z0-9])"), name, len(n)))
    pats.sort(key=lambda p: -p[2])  # longest first: "Citadel Securities" before "Citadel"

    def canon(org):
        o = (org or "").lower()
        for rx, name, _ in pats:
            if rx.search(o):
                return name
        return None
    return canon


def _via(site, org, name):
    return site if org.strip().lower() == name.lower() else f"{site}, posted by {org.strip()}"


# --- Unstop ---------------------------------------------------------------------------

def _unstop_years(x):
    """Smallest experience Unstop's eligibility allows, as text the description check reads."""
    try:
        e = json.loads((x.get("regnRequirements") or {}).get("eligibility") or "{}")
    except ValueError:
        return ""
    exp = [str(v) for v in e.get("experience") or [] if v != "all"]
    years = [int(m.group(1)) for v in exp for m in [re.match(r"(\d+)\s*years?", v)] if m]
    if exp and len(years) == len(exp) and min(years) >= 1:
        return f"Requires {min(years)} years of experience."
    return ""


def unstop(watch):
    """Newest open jobs, internships, hiring challenges, hackathons and competitions on Unstop
    (5 requests, 100 each, about 2 days of postings), kept only when a watched company posted them."""
    canon = matcher(watch, strict=True)
    out = {}
    for typ, extra, label in (("jobs", {}, None), ("internships", {}, None),
                              ("all", {"subtype": "hiring_challenge"}, "hiring challenge"),
                              ("hackathons", {}, "hackathon"), ("competitions", {}, "competition")):
        q = {"opportunity": typ, "oppstatus": "open", "per_page": 100, "sort": "latest", **extra}
        d = http("https://unstop.com/api/public/opportunity/search-result?" + urllib.parse.urlencode(q))
        for x in (d.get("data") or {}).get("data") or []:
            org = ((x.get("organisation") or {}).get("name") or "").strip()
            name = canon(org)
            if not name or str(x["id"]) in out:
                continue
            r = x.get("regnRequirements") or {}
            title = html.unescape(x.get("title", "")).strip()
            if label and label not in title.lower():
                title = f"{title} ({label})"
            locs = [l.get("city") for l in x.get("locations") or [] if l.get("city")] or (x.get("jobDetail") or {}).get("locations") or []
            deadline = (r.get("end_regn_dt") or x.get("end_date") or "")[:10]
            out[str(x["id"])] = {
                "id": str(x["id"]), "company": name, "title": title,
                "location": ", ".join(dict.fromkeys(locs)) or (x.get("region") or "Online").title(),
                "url": x.get("seo_url") or "https://unstop.com/" + x.get("public_url", ""),
                "posted": (x.get("approved_date") or r.get("start_regn_dt") or "")[:10],
                "via": _via("Unstop", org, name), "text": _unstop_years(x),
                "tags": [f"apply by {deadline}"] if deadline else []}
    return done(list(out.values()), partial=True)


# --- HackerEarth ------------------------------------------------------------------------

def hackerearth(watch):
    """HackerEarth hiring challenges that haven't ended, kept when a watched company runs them."""
    canon = matcher(watch, strict=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    out = []
    for e in http("https://www.hackerearth.com/api/community/challenges/hiring/").get("data") or []:
        org = (e.get("company_name") or "").strip()
        name = canon(org)
        if not name or (e.get("end") or "9")[:19] < now:
            continue
        out.append({"id": e.get("slug") or e.get("url"), "company": name,
                    "title": f"{e.get('title', '').strip()} (hiring challenge)", "location": "Online",
                    "url": "https://www.hackerearth.com" + e.get("url", ""), "posted": (e.get("start") or "")[:10],
                    "via": _via("HackerEarth", org, name),
                    "tags": [f"ends {(e.get('end') or '')[:10]}"] if e.get("end") else []})
    return done(out, partial=True)


# --- LinkedIn ----------------------------------------------------------------------------

LI_SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?"


def _li_get(url, budget):
    """LinkedIn's guest pages answer about 40% of requests with 429 at random; retry within a budget."""
    last = None
    while budget["left"] > 0:
        budget["left"] -= 1
        try:
            return http(url, raw=True, retries=0, headers={"Accept": "text/html"})
        except urllib.error.HTTPError as e:
            if e.code not in (429, 999, 503):
                raise
            last = e
            time.sleep(1.5)
    raise RuntimeError(f"LinkedIn kept refusing ({last})")


def _li_cards(page):
    out = []
    for blk in page.split("<li>")[1:]:
        m = re.search(r"jobPosting:(\d+)", blk)
        if not m:
            continue
        g = lambda rx: (lambda r: html.unescape(r.group(1)).strip() if r else "")(re.search(rx, blk, re.S))  # noqa: E731
        out.append({"id": m.group(1), "title": g(r'base-search-card__title">\s*(.*?)\s*</h3>'),
                    "company": g(r'base-search-card__subtitle">.*?>\s*([^<]+?)\s*</a>') or g(r'base-search-card__subtitle">\s*([^<]+?)\s*<'),
                    "location": g(r'job-search-card__location">\s*(.*?)\s*</span>'),
                    "posted": g(r'datetime="([\d-]+)"'),
                    "url": f"https://www.linkedin.com/jobs/view/{m.group(1)}/"})
    return out


def linkedin(watch, window="r3600", keywords="software", pages=3, budget=9):
    """LinkedIn's public job search: one query over every watched company's LinkedIn id, India,
    newest first, posted in the last `window` (r3600 = an hour). Up to `pages` x 10 results."""
    ids = sorted({str(i) for v in watch.values() for i in v.get("linkedin") or []})
    if not ids:
        return done([], partial=True)
    canon = matcher(watch)
    b = {"left": budget}
    out = {}
    for page in range(pages):
        q = {"keywords": keywords, "location": "India", "f_C": ",".join(ids), "f_TPR": window, "sortBy": "DD", "start": page * 10}
        try:
            cards = _li_cards(_li_get(LI_SEARCH + urllib.parse.urlencode(q), b))
        except RuntimeError:
            if page == 0:
                raise
            break
        for c in cards:
            org = c["company"]
            c["company"] = canon(org) or org
            c["via"] = _via("LinkedIn", org, c["company"])
            out[c["id"]] = c
        if len(cards) < 10:
            break
    return done(list(out.values()), partial=True)
