"""Readers for the job-board platforms companies use.

Each reader takes a source entry from companies.json and returns a list of postings:
    {"id": str, "title": str, "location": str, "url": str, "posted": "YYYY-MM-DD" or "", "text": optional description}
A reader raises on failure so the watcher can report a broken board. Readers marked
`partial=True` in their result read only the newest postings, so a job missing from
them hasn't necessarily closed.
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
TIMEOUT = 30


def http(url, body=None, headers=None, raw=False, method=None, retries=1, opener=None):
    """GET, or POST when there's a body; returns parsed JSON, or text with raw=True. Retries
    429s and server errors. opener: e.g. one with a cookie jar, for sites that set cookies."""
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.8", "Accept-Language": "en-US,en;q=0.9"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=h, method=method or ("POST" if data is not None else "GET"))
    open_ = opener.open if opener else urllib.request.urlopen
    for attempt in range(retries + 1):
        try:
            with open_(req, timeout=TIMEOUT) as r:
                b = r.read()
                if raw:
                    return b.decode("utf-8", "replace")
                try:
                    return json.loads(b)
                except ValueError:
                    raise not_json(r.geturl(), b) from None
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(3 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries:
                time.sleep(3)
                continue
            raise


class SiteDown(ValueError):
    """The site answered with its own maintenance or "currently unavailable" page: it's down on
    its side, not changed. Workday's sites do this every Saturday for its weekly maintenance
    (from about 2 AM US Eastern, 12:30 PM IST, usually up to 3 hours), so watch.py waits longer
    before warning about these."""


DOWN_TITLE = re.compile(r"currently unavailable|temporarily unavailable|maintenance|service interruption", re.I)


def not_json(url, body):
    """The error for an answer that should have been JSON and wasn't."""
    text = body[:5000].decode("utf-8", "replace")
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    title = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip() if m else ""
    if "maintenance" in url.lower() or DOWN_TITLE.search(title):
        return SiteDown(f"the site shows its \"{title or 'unavailable'}\" page: maintenance or an outage on its side")
    kind = "an HTML page" if "<html" in text.lower() else ("an empty answer" if not text.strip() else "something that isn't JSON")
    return ValueError(f"expected JSON, got {kind}" + (f" titled \"{title}\"" if title else "")
                      + f" from {urllib.parse.urlsplit(url).netloc}")


def ms_date(ms):
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d") if ms else ""


def s_date(sec):
    return datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y-%m-%d") if sec else ""


def html_text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


class Result(list):
    """A list of postings that also says whether it covers the whole board."""
    partial = False


def done(items, partial=False):
    r = Result(items)
    r.partial = partial
    return r


# --- ATS platforms ------------------------------------------------------------------

def greenhouse(s):
    j = http(f"https://boards-api.greenhouse.io/v1/boards/{s['token']}/jobs")
    return done([{
        "id": str(x["id"]), "title": x["title"], "location": (x.get("location") or {}).get("name", ""),
        "url": x["absolute_url"], "posted": (x.get("first_published") or x.get("updated_at") or "")[:10],
    } for x in j["jobs"]])


def lever(s):
    host = "api.eu.lever.co" if s.get("eu") else "api.lever.co"
    out = []
    for x in http(f"https://{host}/v0/postings/{s['token']}?mode=json"):
        cat = x.get("categories") or {}
        locs = cat.get("allLocations") or [cat.get("location", "")]
        lists = " ".join(f"{l.get('text', '')} {l.get('content', '')}" for l in x.get("lists") or [])
        out.append({"id": x["id"], "title": x["text"], "location": "; ".join(l for l in locs if l),
                    "url": x["hostedUrl"], "posted": ms_date(x.get("createdAt")),
                    "text": " ".join([x.get("descriptionPlain", ""), lists, x.get("additionalPlain", "")])})
    return done(out)


def ashby(s):
    out = []
    for x in http(f"https://api.ashbyhq.com/posting-api/job-board/{s['token']}")["jobs"]:
        if x.get("isListed") is False:
            continue
        locs = [x.get("location", "")] + [l.get("location", "") for l in x.get("secondaryLocations") or []]
        out.append({"id": x["id"], "title": x["title"], "location": "; ".join(l for l in locs if l),
                    "url": x.get("jobUrl") or f"https://jobs.ashbyhq.com/{s['token']}/{x['id']}",
                    "posted": (x.get("publishedAt") or "")[:10], "text": x.get("descriptionPlain", "")})
    return done(out)


def smartrecruiters(s):
    out, offset = [], 0
    while offset < 500:
        q = f"limit=100&offset={offset}" + (f"&country={s['country']}" if s.get("country") else "")
        j = http(f"https://api.smartrecruiters.com/v1/companies/{s['token']}/postings?{q}")
        for x in j.get("content", []):
            loc = x.get("location") or {}
            out.append({"id": x["id"], "title": x["name"],
                        "location": ", ".join(p for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p),
                        "url": f"https://jobs.smartrecruiters.com/{s['token']}/{x['id']}",
                        "posted": (x.get("releasedDate") or "")[:10]})
        offset += 100
        if offset >= j.get("totalFound", 0):
            break
    return done(out)


def workable(s):
    out = []
    for x in http(f"https://apply.workable.com/api/v1/widget/accounts/{s['token']}")["jobs"]:
        locs = x.get("locations") or [{"city": x.get("city"), "country": x.get("country")}]
        loc = "; ".join(", ".join(p for p in (l.get("city"), l.get("country")) if p) for l in locs)
        out.append({"id": x["shortcode"], "title": x["title"], "location": loc, "url": x["url"],
                    "posted": (x.get("published_on") or "")[:10]})
    return done(out)


INDIA_PLACE = re.compile(
    r"\b(india|bengaluru|bangalore|gurugram|gurgaon|mumbai|hyderabad|pune|noida|chennai|delhi|kolkata|ahmedabad|"
    r"kochi|jaipur|chandigarh|indore|coimbatore|thiruvananthapuram|trivandrum|nagpur|lucknow|mohali|vadodara)\b", re.I)


def workday_india_facet(facets):
    """Find a Workday site's own India filter in its facet list: every location value in India,
    else a country value named India. Facets can be nested (e.g. locationMainGroup)."""
    entries = []

    def walk(node, param):
        p = node.get("facetParameter") or param
        for v in node.get("values") or []:
            if v.get("values"):
                walk(v, p)
            elif v.get("id") and v.get("descriptor"):
                entries.append((p, v["id"], v["descriptor"]))

    for f in facets or []:
        walk(f, None)
    by_param = {}
    for p, vid, d in entries:
        if INDIA_PLACE.search(d) and d.strip().lower() != "india":
            by_param.setdefault(p, []).append(vid)
    if by_param:
        p = max(by_param, key=lambda k: len(by_param[k]))
        return {p: by_param[p]}
    for p, vid, d in entries:
        if d.strip().lower() == "india":
            return {p: [vid]}
    raise ValueError("no India location in this Workday site's filters")


def workday_posted(text):
    """'Posted Today' / 'Posted 3 Days Ago' -> a date; '30+ Days Ago' -> ''."""
    t = (text or "").lower()
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    if "today" in t:
        return today.isoformat()
    if "yesterday" in t:
        return (today - timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\s*days?\s*ago", t)
    return (today - timedelta(days=int(m.group(1)))).isoformat() if m and "+" not in t else ""


def workday(s):
    """Newest postings on a Workday site, filtered to India with the site's own location facet.
    facet: [parameter, [value ids]], or "auto" to look the India values up on each read."""
    base = f"https://{s['tenant']}.{s['wd']}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{s['tenant']}/{s['site']}"
    # Workday sits behind Cloudflare, which answers some requests from cloud servers with 429.
    # Asking like the site's own page does (JSON, Origin, Referer) and keeping the cookie the
    # 429 sets gets nearly every retry through (tested from GitHub's runners, Dec 2026).
    session = {"opener": urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar())), "retries": 3,
               "headers": {"Accept": "application/json", "Origin": base, "Referer": f"{base}/en-US/{s['site']}"}}
    if s.get("facet") == "auto":
        facets = workday_india_facet(http(api + "/jobs", {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""}, **session).get("facets"))
    else:
        facets = {s["facet"][0]: s["facet"][1]} if s.get("facet") else {}
    pages = s.get("pages", 2)
    found, total = {}, 0
    for q in s.get("queries", [""]):
        for page in range(pages):
            time.sleep(1)
            j = http(api + "/jobs", {"appliedFacets": facets, "limit": 20, "offset": page * 20, "searchText": q}, **session)
            total = max(total, j.get("total") or 0)
            posts = j.get("jobPostings") or []
            for x in posts:
                path = x.get("externalPath")
                if path and path not in found:
                    found[path] = {"id": path.rsplit("_", 1)[-1], "title": x.get("title", ""),
                                   "location": x.get("locationsText", ""), "url": f"{base}/en-US/{s['site']}{path}",
                                   "posted": workday_posted(x.get("postedOn")), "detail": api + path}
            if len(posts) < 20:
                break
    return done(list(found.values()), partial=total > len(found) or len(s.get("queries", [""])) > 1)


def eightfold(s):
    """Eightfold career sites (the older /api/apply/v2 interface)."""
    out = []
    for page in range(s.get("pages", 1)):
        q = urllib.parse.urlencode({"domain": s["domain"], "start": page * 100, "num": 100,
                                    "location": s.get("location", "India"), "sort_by": "timestamp"})
        j = http(f"https://{s['host']}/api/apply/v2/jobs?{q}")
        for p in j.get("positions") or []:
            out.append({"id": str(p["id"]), "title": p.get("name", ""),
                        "location": "; ".join(p.get("locations") or [p.get("location", "")]),
                        "url": p.get("canonicalPositionUrl") or f"https://{s['host']}/careers?pid={p['id']}",
                        "posted": s_date(p.get("t_create"))})
        if len(j.get("positions") or []) < 100:
            break
    return done(out, partial=True)


def eightfold_pcsx(s):
    """Eightfold's newer /api/pcsx/search interface (Microsoft, Qualcomm, Morgan Stanley, PayPal).
    10 results a page, newest first. It answers bursts with 429, so put these sources in one
    "group" in companies.json: the watcher then reads them one after another."""
    out = {}
    for page in range(s.get("pages", 1)):
        if page:
            time.sleep(2)
        q = urllib.parse.urlencode({"domain": s["domain"], "query": s.get("query", ""), "location": s.get("location", "India"),
                                    "start": page * 10, "sort_by": "timestamp"})
        j = http(f"https://{s['host']}/api/pcsx/search?{q}", retries=2,
                 headers={"Referer": f"https://{s['host']}/careers", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin"})
        if "data" not in j and "positions" not in j:
            raise ValueError("unexpected search response: " + str(j)[:120])
        pos = (j.get("data") or j).get("positions") or []
        for p in pos:
            if s.get("job_url"):
                url = s["job_url"].format(host=s["host"], id=p["id"])
            elif p.get("positionUrl"):
                url = f"https://{s['host']}{p['positionUrl']}?domain={s['domain']}"
            else:
                url = f"https://{s['host']}/careers/job/{p['id']}?domain={s['domain']}"
            out[str(p["id"])] = {"id": str(p["id"]), "title": p.get("name", ""),
                                 "location": "; ".join(p.get("locations") or p.get("standardizedLocations") or []),
                                 "url": url, "posted": s_date(p.get("postedTs") or p.get("creationTs"))}
        if len(pos) < 10:
            break
    return done(list(out.values()), partial=True)


def oracle_hcm(s):
    """Oracle Recruiting Cloud candidate-experience API, newest first."""
    finder = f"findReqs;siteNumber={s['site']},limit={s.get('limit', 50)},sortBy=POSTING_DATES_DESC"
    if s.get("finder"):
        finder += "," + s["finder"]
    q = "onlyData=true&expand=requisitionList.secondaryLocations&finder=" + urllib.parse.quote(finder, safe=";,=")
    j = http(f"https://{s['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?{q}")
    reqs = ((j.get("items") or [{}])[0]).get("requisitionList") or []
    out = []
    for r in reqs:
        locs = [r.get("PrimaryLocation", "")] + [l.get("Name", "") for l in r.get("secondaryLocations") or []]
        out.append({"id": str(r["Id"]), "title": r.get("Title", ""), "location": "; ".join(l for l in locs if l),
                    "url": s.get("job_url", "https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{id}").format(
                        host=s["host"], site=s["site"], id=r["Id"]),
                    "posted": (r.get("PostedDate") or "")[:10]})
    return done(out, partial=True)


def radancy(s):
    """Radancy (TalentBrew) career sites: search results come back as an HTML fragment inside JSON."""
    q = urllib.parse.urlencode({
        "ActiveFacetID": 0, "CurrentPage": 1, "RecordsPerPage": s.get("per_page", 50), "Distance": 50,
        "RadiusUnitType": 0, "Keywords": s.get("keywords", ""), "Location": "", "ShowRadius": "False",
        "IsPagination": "False", "CustomFacetName": "", "FacetTerm": s.get("facet_term", ""),
        "FacetType": s.get("facet_type", 0), "SearchResultsModuleName": "Search Results",
        "SearchFiltersModuleName": "Search Filters", "SortCriteria": 1, "SortDirection": 1, "SearchType": 6,
        "ResultsType": 0})
    j = http(f"https://{s['host']}/search-jobs/results?{q}", headers={"X-Requested-With": "XMLHttpRequest"})
    frag = j.get("results") or ""
    out = []
    for m in re.finditer(r'<a[^>]+href="(/job/[^"]+?/(\d+))"[^>]*>(.*?)</a>', frag, re.S):
        block = frag[m.start(): m.start() + 1500]
        title = re.search(r"<h2[^>]*>\s*(.*?)\s*</h2>", m.group(3), re.S) or re.search(r"<h2[^>]*>\s*(.*?)\s*</h2>", block, re.S)
        loc = re.search(r'class="job-location[^"]*"[^>]*>\s*(.*?)\s*<', block, re.S)
        date = re.search(r'class="job-date[^"]*"[^>]*>\s*(.*?)\s*<', block, re.S)
        posted = ""
        if date:
            try:
                posted = datetime.strptime(date.group(1).strip(), "%m/%d/%Y").strftime("%Y-%m-%d")
            except ValueError:
                pass
        out.append({"id": m.group(2), "title": re.sub(r"<[^>]+>", "", title.group(1)).strip() if title else "",
                    "location": loc.group(1).strip() if loc else "", "url": f"https://{s['host']}{m.group(1)}",
                    "posted": posted})
    if not out and j.get("hasJobs") is not False:
        raise ValueError("no job links parsed from search results")
    return done(out, partial=True)


def turbohire(s):
    """TurboHire public career pages (Navi, Flipkart). The API answers only with the page's Origin."""
    api, origin = "https://thapi.azurewebsites.net", f"https://{s['subdomain']}.turbohire.co"
    h = {"Origin": origin, "Referer": origin + "/"}
    h["Authorization"] = "Bearer " + http(api + "/api/token/noauth", headers=h)["access_token"]
    ids = http(api + "/api/careerpagev2/jobids", {
        "Filter": {}, "ResumeId": "00000000-0000-0000-0000-000000000000", "OrgId": s["org"], "PageType": "0",
        "Skip": 0, "Top": 200, "SortByScore": False, "IsQnA": False, "UseCache": False}, headers=h).get("JobIds") or []
    out = []
    for i in range(0, len(ids), 50):
        d = http(f"{api}/api/careerpagev2/publicjobsbyids?orgId={s['org']}&pageType=0", {"JobIds": ids[i:i + 50]}, headers=h)
        for j in d.get("Result") or []:
            try:
                loc = "; ".join(l.get("Address", "") for l in json.loads(j.get("Location") or "[]"))
            except (ValueError, AttributeError):
                loc = j.get("Location") or ""
            out.append({"id": j["JobId"], "title": (j.get("JobTitle") or "").strip(), "location": loc or "India",
                        "url": f"{origin}/job/publicjobs/{j.get('JobIdObfuscated')}", "posted": (j.get("PublishedDate") or "")[:10],
                        "text": _turbohire_years(j.get("Experience")) + " " + (j.get("JobDescV2") or "")})
    return done(out, partial=len(ids) >= 200)


def _turbohire_years(exp):
    """TurboHire's experience field ({"MinExp": 0, "MaxExp": 1}) as text the description check reads."""
    if isinstance(exp, str):
        try:
            exp = json.loads(exp)
        except ValueError:
            return ""
    lo, hi = (exp or {}).get("MinExp"), (exp or {}).get("MaxExp")
    if not isinstance(lo, (int, float)):
        return ""
    lo = int(lo)
    if isinstance(hi, (int, float)) and hi >= lo:
        return f"Requires {lo} to {int(hi)} years of experience."
    return f"Requires {lo}+ years of experience." if lo else ""


NEXT_FLIGHT = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')


def _next_data(url):
    """The Next.js page data (React flight text) a server-rendered page carries."""
    page = http(url, raw=True, headers={"Accept": "text/html"})
    return "".join(json.loads(c) for c in NEXT_FLIGHT.findall(page))


def kula_description(url):
    """A Kula job page's description. The page data holds "job_description":"$1e", a reference to
    a text chunk written as 1e:T<length in UTF-8 bytes in hex>,<html>."""
    data = _next_data(url)
    ref = re.search(r'"job_description":"\$([0-9a-f]+)"', data)
    chunk = ref and re.search(r"(?:^|\n)" + ref.group(1) + r":T([0-9a-f]+),", data)
    if not chunk:
        raise ValueError("description not found in the Kula job page")
    return data[chunk.end():].encode("utf-8")[:int(chunk.group(1), 16)].decode("utf-8", "ignore")


def kula(s):
    """Kula career pages (slice): the job list sits in the Next.js page data; descriptions only
    on each job's page (kula_description)."""
    text = _next_data(f"https://careers.kula.ai/{s['token']}?jobs=true")
    i = text.find('"jobs":[{"id"')
    if i < 0:
        raise ValueError("job list not found in the Kula page")
    jobs, _ = json.JSONDecoder().raw_decode(text[i + len('"jobs":'):])
    out = []
    for j in jobs:
        if not j.get("listed", True) or j.get("is_confidential"):
            continue
        offices = (j.get("ats_job") or {}).get("offices") or []
        out.append({"id": str(j["id"]), "title": (j.get("title") or "").strip(),
                    "location": "; ".join(o.get("location") or o.get("city") or "" for o in offices) or s.get("default_location", ""),
                    "url": f"https://careers.kula.ai/{s['token']}/{j['id']}", "posted": (j.get("launch_at") or "")[:10]})
    return done(out)


# --- company feeds ------------------------------------------------------------------

def amazon(s):
    found = {}
    for params in s.get("searches", [[["category[]", "software-development"]]]):
        p = [("normalized_country_code[]", "IND"), ("sort", "recent"), ("result_limit", "100"), ("offset", "0")] + [tuple(x) for x in params]
        j = http("https://www.amazon.jobs/en/search.json?" + urllib.parse.urlencode(p))
        for x in j.get("jobs") or []:
            posted = ""
            try:
                posted = datetime.strptime(x.get("posted_date", ""), "%B %d, %Y").strftime("%Y-%m-%d")
            except ValueError:
                pass
            found[x["id_icims"]] = {
                "id": str(x["id_icims"]), "title": x["title"],
                "location": x.get("normalized_location") or x.get("location") or "India",
                "url": "https://www.amazon.jobs" + x["job_path"], "posted": posted,
                "text": " ".join(x.get(k) or "" for k in ("basic_qualifications", "preferred_qualifications"))}
    return done(list(found.values()), partial=True)


def atlassian(s):
    """Atlassian's all-jobs page is a server-rendered table: one row per job, title link then location.
    (Its old /endpoint/careers/listings JSON began returning [] in Dec 2026.)"""
    page = http("https://www.atlassian.com/company/careers/all-jobs", raw=True)
    out = {}
    for m in re.finditer(r'<a href="/company/careers/details/(\d+)"[^>]*>(.*?)</a></td><td[^>]*>(.*?)</td>', page, re.S):
        jid = m.group(1)
        out[jid] = {"id": jid, "title": html_text(m.group(2)), "location": html_text(m.group(3)),
                    "url": f"https://www.atlassian.com/company/careers/details/{jid}", "posted": ""}
    if not out:
        raise ValueError("no job rows parsed from the all-jobs page")
    return done(list(out.values()))


def rippling(s):
    return done([{
        "id": x["uuid"], "title": x["name"].strip(), "location": (x.get("workLocation") or {}).get("label", ""),
        "url": x["url"], "posted": "",
    } for x in http(f"https://api.rippling.com/platform/api/ats/v1/board/{s['token']}/jobs")])


READERS = {
    "greenhouse": greenhouse, "lever": lever, "ashby": ashby, "smartrecruiters": smartrecruiters,
    "workable": workable, "workday": workday, "eightfold": eightfold, "eightfold_pcsx": eightfold_pcsx,
    "oracle_hcm": oracle_hcm, "radancy": radancy, "turbohire": turbohire, "kula": kula,
    "amazon": amazon, "atlassian": atlassian, "rippling": rippling,
}


# --- descriptions, read only for new matches -------------------------------------------

def describe(s, job):
    if job.get("text"):
        return job["text"]
    try:
        kind = s["type"]
        if kind == "greenhouse":
            return http(f"https://boards-api.greenhouse.io/v1/boards/{s['token']}/jobs/{job['id']}").get("content", "")
        if kind == "workday" and job.get("detail"):
            return (http(job["detail"], headers={"Accept": "application/json"}, retries=2).get("jobPostingInfo") or {}).get("jobDescription", "")
        if kind == "smartrecruiters":
            d = http(f"https://api.smartrecruiters.com/v1/companies/{s['token']}/postings/{job['id']}")
            return " ".join((sec or {}).get("text", "") for sec in ((d.get("jobAd") or {}).get("sections") or {}).values())
        if kind == "atlassian":
            # The job page is server-rendered; its "Your background" list states the years asked.
            page = http(job["url"], raw=True)
            return html_text(re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I))
        if kind == "kula":
            return kula_description(job["url"])
        if kind == "oracle_hcm":
            q = f'onlyData=true&expand=all&finder=ById;Id="{job["id"]}",siteNumber={s["site"]}'
            it = (http(f"https://{s['host']}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?{q}").get("items") or [{}])[0]
            return " ".join(it.get(k) or "" for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr"))
        if kind == "rippling":
            d = http(f"https://api.rippling.com/platform/api/ats/v1/board/{s['token']}/jobs/{job['id']}")
            desc = d.get("description")
            return json.dumps(desc) if isinstance(desc, (dict, list)) else (desc or "")
    except Exception:
        return None  # unreadable this time; the watcher decides whether to retry
    return ""


def direct_url(s, job):
    """The job's own page. Greenhouse gives company links like stripe.com/jobs/search?gh_jid=N, which
    redirect to the job only while it's open; following the redirect once gives the job page
    itself (stripe.com/careers/listing/<title>/N). Other readers already give the job page."""
    url = job["url"]
    if s["type"] != "greenhouse":
        return url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
        with urllib.request.urlopen(req, timeout=20) as r:
            final = r.geturl()
        path = urllib.parse.urlsplit(final).path
        if str(job["id"]) in path:
            return urllib.parse.urlunsplit(urllib.parse.urlsplit(final)._replace(query="", fragment=""))
    except Exception:
        pass
    return url
