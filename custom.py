"""Readers for career sites that run their own software. A source entry
{"type": "custom", "fn": "apple"} calls apple() here. Each returns postings shaped like
the readers in sources.py and raises when the site's format changes, so the watcher can
report it. Endpoints found and tested on 18 Dec 2026.
"""
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.cookiejar import CookieJar

import channels
from sources import UA, done, http, s_date

PAGE_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none",
    "Upgrade-Insecure-Requests": "1",
}


def apple():
    """jobs.apple.com: a CSRF token from one call, then the search API filtered to India
    (postLocation-INDC), newest first. Drops PIPE- placeholders, which are always dated today."""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(url, body=None, headers=None):
        h = {"User-Agent": UA, "Accept": "application/json", "Referer": "https://jobs.apple.com/en-in/search"}
        h.update(headers or {})
        data = json.dumps(body).encode() if body is not None else None
        if data:
            h["Content-Type"] = "application/json"
        with op.open(urllib.request.Request(url, data=data, headers=h), timeout=30) as r:
            return r.read(), r.headers

    _, hdrs = call("https://jobs.apple.com/api/v1/CSRFToken")
    tok = hdrs.get("X-Apple-CSRF-Token")
    if not tok:
        raise ValueError("no CSRF token")
    out = {}
    for page in (1, 2):
        body, h2 = call("https://jobs.apple.com/api/v1/search", {
            "query": "", "filters": {"locations": ["postLocation-INDC"]}, "page": page, "locale": "en-in",
            "sort": "newest", "format": {"longDate": "MMMM D, YYYY", "mediumDate": "MMM D, YYYY"}},
            {"x-apple-csrf-token": tok, "Origin": "https://jobs.apple.com", "browserLocale": "en-in"})
        tok = h2.get("X-Apple-CSRF-Token") or tok
        res = json.loads(body).get("res")
        if res is None:
            raise ValueError("unexpected search response")
        rows = res.get("searchResults") or []
        for r in rows:
            jid = str(r.get("id", ""))
            if not jid or jid.startswith("PIPE-"):
                continue
            locs = [", ".join(x for x in (l.get("city") or l.get("name"), l.get("countryName")) if x) for l in r.get("locations") or []]
            out[jid] = {"id": jid, "title": r.get("postingTitle", ""), "location": "; ".join(locs) or "India",
                        "url": f"https://jobs.apple.com/en-in/details/{r.get('positionId') or jid}/{r.get('transformedPostingTitle') or ''}",
                        "posted": (r.get("postDateInGMT") or "")[:10],
                        "detail": f"https://jobs.apple.com/api/v1/jobDetails/{r.get('positionId') or jid}"}
        if len(rows) < 20:
            break
        time.sleep(1)
    if not out:
        raise ValueError("no India postings (filter format changed?)")
    return done(list(out.values()), partial=True)


def apple_describe(job):
    """One Apple job's minimum qualifications, where the years asked are stated (the details API
    needs no token; checked 19 Dec 2026). Read only for new matches."""
    r = http(job["detail"], headers={"Accept": "application/json"}).get("res") or {}
    return r.get("minimumQualifications") or " ".join(r.get(k) or "" for k in ("description", "preferredQualifications"))


def _af_blocks(text):
    dec = json.JSONDecoder()
    for m in re.finditer(r"AF_initDataCallback\(\{key: '(ds:\d+)', hash: '[^']*', data:", text):
        try:
            yield dec.raw_decode(text, m.end())[0]
        except ValueError:
            continue


GOOGLE_LEVELS = {1: "early", 2: "mid", 3: "advanced", 5: "intern"}  # field 20 of a job; checked 18 Dec 2026


def google():
    """Google Careers, India, Early-level jobs (the level a new graduate is hired at), every page.
    The job list is embedded in the page's AF_initDataCallback data as
    [jobs, None, total, page size]. Per job: 0 id, 1 title, 9 locations, 12 posted (epoch s),
    19 minimum qualifications (HTML), 20 level. The minimum qualifications go to the
    description check as "text", so roles that ask for years of experience can be dropped."""
    out, total = {}, None
    for page in range(1, 11):
        text = http("https://www.google.com/about/careers/applications/jobs/results/"
                    f"?location=India&target_level=EARLY&sort_by=date&page={page}", raw=True, headers=PAGE_HEADERS)
        block = None
        for val in _af_blocks(text):
            try:
                if isinstance(val[0], list) and val[0] and isinstance(val[0][0], list) and str(val[0][0][0]).isdigit():
                    block = val
                    break
            except (IndexError, TypeError, KeyError):
                continue
        if block is None:
            if page > 1 and total is not None and len(out) >= total:
                break
            raise ValueError("no job list in the page data")
        jobs = block[0]
        total = block[2] if len(block) > 2 and isinstance(block[2], int) else total
        for j in jobs:
            level = GOOGLE_LEVELS.get(j[20]) if len(j) > 20 else None
            if level not in (None, "early"):  # the level filter in the address stopped working
                continue
            locs = [l[0] for l in (j[9] or []) if l]
            ts = (j[12] or [None])[0] if len(j) > 12 and j[12] else None
            quals = j[19][1] if len(j) > 19 and isinstance(j[19], list) and len(j[19]) > 1 else ""
            out[j[0]] = {"id": j[0], "title": j[1], "location": "; ".join(locs),
                         "url": f"https://www.google.com/about/careers/applications/jobs/results/{j[0]}",
                         "posted": s_date(int(ts)) if ts else "", "text": quals or "",
                         "level": "entry" if level == "early" else None}
        if len(jobs) < 20 or (total is not None and page * 20 >= total):
            break
        time.sleep(1)
    if total is None:
        raise ValueError("no result count in the page data")
    return done(list(out.values()), partial=len(out) < total)


META_DOC_ID = "9114524511922157"  # CareersJobSearchResultsDataQuery; Meta may rotate it


def meta():
    """metacareers.com: a token from the jobs page, then one GraphQL query for every open job;
    India ones kept. Meta gives no posting dates."""
    page = http("https://www.metacareers.com/jobs", raw=True, headers=PAGE_HEADERS)
    m = re.search(r'\["LSD",\[\],\{"token":"([^"]+)"', page)
    if not m:
        raise ValueError("LSD token not found (blocked or page changed)")
    lsd = m.group(1)
    variables = {"search_input": {
        "q": "", "divisions": [], "offices": [], "roles": [], "leadership_levels": [], "saved_jobs": [],
        "saved_searches": [], "sub_teams": [], "teams": [], "is_leadership": False, "is_remote_only": False,
        "sort_by_new": True, "results_per_page": None}}
    form = urllib.parse.urlencode({"lsd": lsd, "fb_api_caller_class": "RelayModern",
                                   "fb_api_req_friendly_name": "CareersJobSearchResultsDataQuery",
                                   "variables": json.dumps(variables), "doc_id": META_DOC_ID}).encode()
    data = http("https://www.metacareers.com/graphql", form, headers={
        "Content-Type": "application/x-www-form-urlencoded", "Accept": "*/*", "X-FB-LSD": lsd,
        "X-FB-Friendly-Name": "CareersJobSearchResultsDataQuery", "Origin": "https://www.metacareers.com",
        "Referer": "https://www.metacareers.com/jobs", "Sec-Fetch-Site": "same-origin"})
    jobs = (data.get("data") or {}).get("job_search")
    if "errors" in data or not jobs:
        raise ValueError("GraphQL query failed (doc_id rotated?): " + str(data)[:150])
    return done([{"id": str(j["id"]), "title": j.get("title", ""), "location": "; ".join(j.get("locations") or []),
                  "url": f"https://www.metacareers.com/profile/job_details/{j['id']}/", "posted": ""}
                 for j in jobs if any("India" in l for l in j.get("locations") or [])])


def meta_describe(job):
    """The job page's schema.org JobPosting block: description, qualifications, responsibilities."""
    page = http(job["url"], raw=True, headers=PAGE_HEADERS)
    for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        d = json.loads(block)
        if d.get("@type") == "JobPosting":
            parts = [d.get(k) for k in ("description", "qualifications", "responsibilities", "experienceRequirements")]
            return " ".join(p if isinstance(p, str) else json.dumps(p) for p in parts if p)
    raise ValueError("no JobPosting block on the job page")


# --- companies whose only job list is their LinkedIn page ----------------------------------

def _linkedin_pages(ids, pages=6):
    """Open jobs in India posted from these LinkedIn company pages, through LinkedIn's public job
    search, newest first. Each card keeps the posting page's name in "company"."""
    b = {"left": 8}
    out = {}
    for page in range(pages):
        q = {"keywords": "", "location": "India", "f_C": ",".join(ids), "sortBy": "DD", "start": page * 10}
        try:
            cards = channels._li_cards(channels._li_get(channels.LI_SEARCH + urllib.parse.urlencode(q), b))
        except RuntimeError:
            if page == 0:
                raise
            break
        for c in cards:
            out[c["id"]] = c
        if len(cards) < 10:
            break
    return list(out.values())


LINKEDIN_ID = "1337"   # LinkedIn's own company page; its careers site lists jobs only on linkedin.com


def linkedin():
    """LinkedIn's own openings in India (about 16 in Dec 2026, so two pages)."""
    return done([c for c in _linkedin_pages([LINKEDIN_ID]) if c.pop("company", "").lower() == "linkedin"], partial=True)


# Eternal Ltd's pages. eternal.com/careers lists no jobs and links only to LinkedIn; Eternal,
# Zomato, Blinkit, District and Grofers (Blinkit's old name) had no India jobs on 24 Dec 2026.
# (linkedin.com/company/blinkit is an unrelated company, Blink Mobile; Blinkit's is letsblinkit.)
ETERNAL_PAGES = {"105938688": "Eternal", "422813": "Zomato", "80918929": "Blinkit", "105038923": "District",
                 "3561164": "Grofers"}


def eternal():
    """Eternal's openings in India from its group's LinkedIn pages; the posting brand goes in a tag."""
    out = []
    for c in _linkedin_pages(list(ETERNAL_PAGES)):
        org = c.pop("company", "").strip()
        if org and org.lower() != "eternal":
            c["tags"] = [f"posted by {org}"]
        out.append(c)
    return done(out, partial=True)


def linkedin_describe(job):
    """The job's guest page: its description plus LinkedIn's seniority level ("Entry level" ...)."""
    page = channels._li_get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job['id']}", {"left": 4})
    desc = re.search(r'show-more-less-html__markup[^>]*>(.*?)</div>', page, re.S)
    if not desc:
        raise ValueError("no description on the job page")
    crit = dict(re.findall(r'description__job-criteria-subheader">\s*(.*?)\s*</h3>\s*<span[^>]*>\s*(.*?)\s*</span>', page, re.S))
    level = html.unescape(crit.get("Seniority level", "")).strip()
    return (f"Seniority level: {level}. " if level else "") + desc.group(1)


eternal_describe = linkedin_describe


def nutanix():
    """careers.nutanix.com publishes every open job in one XML feed."""
    root = ET.fromstring(http("https://careers.nutanix.com/en/jobs/xml/?rss=true", raw=True,
                              headers={"Accept": "application/xml, text/xml, */*"}).encode("utf-8"))
    jobs = root.findall("job")
    if not jobs:
        raise ValueError("feed has no jobs")
    out = []
    for j in jobs:
        g = lambda t: (j.findtext(t) or "").strip()  # noqa: E731
        if g("country").lower() not in ("india", "in"):
            continue
        out.append({"id": g("apijobid") or g("requisitionid"), "title": html.unescape(g("title")),
                    "location": ", ".join(x for x in (g("city"), g("state"), "India") if x),
                    "url": g("url"), "posted": g("date")[:10], "text": g("description")})
    return done(out)


def wayfair():
    """Wayfair's own job board; countryIds [10] is India."""
    d = http("https://www.wayfair.com/a/careers/careers/job_search_data", {
        "categoryIds": [], "teamIds": [], "locationIds": [], "countryIds": [10], "teamCategoryIds": [],
        "stateIds": [], "selectedJobTypeIds": [], "keywords": ""},
        headers={"Origin": "https://www.wayfair.com", "Referer": "https://www.wayfair.com/careers/jobs"})
    if "jobListData" not in d:
        raise ValueError("unexpected response")
    out = []
    for j in d["jobListData"]:
        if j.get("isHidden") or j.get("isReferralOnly") or j.get("isActive") is False:
            continue
        loc = j.get("location") or {}
        out.append({"id": str(j["id"]), "title": (j.get("title") or "").strip(),
                    "location": loc.get("name") or ", ".join(x for x in (loc.get("city"), loc.get("country")) if x) or "India",
                    "url": f"https://www.wayfair.com/careers/jobs/{j['id']}", "posted": (j.get("createdDate") or "")[:10],
                    "text": " ".join(j.get(k) or "" for k in ("briefDescription", "description"))})
    return done(out)


# --- finance and quant firms ---------------------------------------------------------

def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


IN_TEXT = re.compile(r"india|bengaluru|bangalore|hyderabad|mumbai|pune|gurugram|gurgaon|noida|chennai|delhi|"
                     r"gandhinagar|gift city|kolkata|ahmedabad", re.I)


def goldman_sachs():
    """higher.gs.com GraphQL: the newest 50 roles in India by posting date."""
    q = ("query GetRoles($searchQueryInput: RoleSearchQueryInput!) { roleSearch(searchQueryInput: $searchQueryInput) "
         "{ totalCount items { roleId jobTitle locations { city state country } externalSource { sourceId } lastPostedDate descriptionHtml } } }")
    v = {"searchQueryInput": {
        "page": {"pageSize": 50, "pageNumber": 0}, "sort": {"sortStrategy": "POSTED_DATE", "sortOrder": "DESC"},
        "filters": [{"filterCategoryType": "LOCATION", "filters": [{"filter": "India", "subFilters": []}]}],
        "experiences": ["EARLY_CAREER", "PROFESSIONAL", "CAMPUS"], "searchTerm": ""}}
    d = http("https://api-higher.gs.com/gateway/api/v1/graphql", {"operationName": "GetRoles", "variables": v, "query": q},
             headers={"Origin": "https://higher.gs.com", "Referer": "https://higher.gs.com/"})
    if d.get("errors") or not d.get("data"):
        raise ValueError("GraphQL error: " + str(d.get("errors"))[:150])
    rs = d["data"]["roleSearch"]
    out = []
    for it in rs["items"]:
        sid = (it.get("externalSource") or {}).get("sourceId") or it["roleId"].split("_")[0]
        job = {"id": it["roleId"], "title": it["jobTitle"],
               "location": "; ".join(", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in it["locations"]),
               "url": f"https://higher.gs.com/roles/{sid}", "posted": (it.get("lastPostedDate") or "")[:10],
               "text": it.get("descriptionHtml") or ""}
        if it["roleId"].endswith("_CAMPUS"):   # GS's campus programme: hires students and new graduates
            job["level"] = "entry"
        out.append(job)
    return done(out, partial=rs.get("totalCount", 0) > len(out))


def de_shaw():
    """deshawindia.com/careers carries every open role in its Next.js page data (about 2 MB)."""
    page = http("https://www.deshawindia.com/careers", raw=True, headers=PAGE_HEADERS)
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise ValueError("page data not found")
    out = []
    for j in json.loads(m.group(1))["props"]["pageProps"]["regularJobs"]:
        d = j["data"]
        if d.get("activeOnJobsListing") is False:
            continue
        locs = [o.get("name") for o in j.get("office") or [] if o.get("name")] or \
               [l.get("name") for l in (d.get("jobMetadata") or {}).get("jobLocations") or [] if l.get("name")]
        out.append({"id": str(d["id"]), "title": _clean(d["displayName"]), "location": ", ".join(locs) + ", India",
                    "url": f"https://www.deshawindia.com/careers/{d['jobUrl']}", "posted": ""})
    return done(out)


def _citadel(base):
    """citadel.com / citadelsecurities.com: Cloudflare usually refuses scripts, but lets a request
    with the header RSC: 1 through; the role list is in the page's Next.js data."""
    url, page, last = base + "/careers/open-opportunities/", None, None
    for hdrs in ({"RSC": "1"}, {"RSC": "1", "Accept": "text/x-component"}, {}, {"RSC": "1"}):
        try:
            text = http(url, raw=True, headers=hdrs, retries=0)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1)
            continue
        if "careersListing" in text:
            page = text
            break
        last = ValueError("no careersListing in page")
    if page is None:
        raise ValueError(f"blocked or changed: {last}")
    blob = "".join(json.loads('"' + c + '"') for c in re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', page, re.S))
    i = blob.find('"careers":[')
    if i < 0:
        raise ValueError("careers list not found")
    arr, _ = json.JSONDecoder().raw_decode(blob[i + len('"careers":'):])
    out = []
    for a in arr:
        locs = a.get("locations") or []
        if not any(l.get("country") == "IND" for l in locs):
            continue
        out.append({"id": a["_id"], "title": _clean(a["title"]),
                    "location": "; ".join(f"{l.get('city')}, {'India' if l.get('country') == 'IND' else l.get('country')}" for l in locs),
                    "url": base + a["href"].rstrip("/") + "/", "posted": (a.get("publishedAt") or "")[:10]})
    return done(out)


def citadel():
    return _citadel("https://www.citadel.com")


def citadel_securities():
    return _citadel("https://www.citadelsecurities.com")


def bloomberg():
    """bloomberg.avature.net: keyword searches for India and its office cities (the site's location
    filter can't be set by URL), plus the RSS feed for dates."""
    base, rows = "https://bloomberg.avature.net/careers", {}
    for kw in ("India", "Mumbai", "Pune", "Bengaluru", "Hyderabad"):
        page = http(f"{base}/SearchJobs/?search={kw}", raw=True, headers=PAGE_HEADERS)
        for url, jid, title, loc in re.findall(
                r'<a class="link" href="(https://bloomberg\.avature\.net/careers/JobDetail/[^"]+/(\d+))">'
                r'\s*(.*?)\s*</a>.*?list-item-location">(.*?)</span>', page, re.S):
            loc = _clean(loc)
            if jid not in rows and IN_TEXT.search(loc):
                rows[jid] = {"id": jid, "title": _clean(title), "location": loc, "url": url, "posted": ""}
        if kw == "India" and not rows and "article--result" not in page:
            raise ValueError("result markup changed")
    try:
        for it in re.findall(r"<item>(.*?)</item>", http(base + "/SearchJobs/feed/?search=India", raw=True), re.S):
            m = re.search(r"JobDetail/[^/]+/(\d+)", it)
            d = re.search(r"<pubDate>\w+, (\d+ \w+ \d{4})", it)
            if m and d and m.group(1) in rows:
                rows[m.group(1)]["posted"] = time.strftime("%Y-%m-%d", time.strptime(d.group(1), "%d %b %Y"))
    except Exception:  # noqa: BLE001 - dates are optional
        pass
    return done(list(rows.values()), partial=True)


def servicenow():
    """careers.servicenow.com, country India, newest first: the first 3 pages of 20."""
    out = {}
    for page in range(1, 4):
        txt = http("https://careers.servicenow.com/jobs/?country=India" + (f"&page={page}" if page > 1 else ""),
                   raw=True, headers=PAGE_HEADERS)
        cards = re.findall(r'<div class="card card-job">(.*?)</ul>', txt, re.S)
        if page == 1 and not cards:
            raise ValueError("no job cards (markup changed?)")
        for c in cards:
            a = re.search(r'href="(/jobs/([^/"]+)/[^"]*)"[^>]*>(.*?)</a>', c, re.S)
            if a and a.group(2) not in out:
                locs = [_clean(x) for x in re.findall(r'job-location-item">(.*?)</span>', c, re.S)]
                out[a.group(2)] = {"id": a.group(2), "title": _clean(a.group(3)), "location": ", ".join(locs) + ", India",
                                   "url": "https://careers.servicenow.com" + a.group(1), "posted": ""}
        if len(cards) < 20:
            break
    return done(list(out.values()), partial=True)


def mathworks():
    """MathWorks' jobs RSS (about 1 MB) lists every opening; its HTML pages block scripts."""
    rows = {}
    items = re.findall(r"<item>(.*?)</item>", http("https://www.mathworks.com/company/jobs/opportunities/rss.xml", raw=True), re.S)
    if not items:
        raise ValueError("empty feed")
    for it in items:
        core = re.sub(r"<(summary|responsibilities|qualifications|required_qualifications)>.*?</\1>", "", it, flags=re.S)
        jid, title, link = (re.search(rx, core, re.S) for rx in (r"<id>(\d+)</id>", r"<title_raw>(.*?)</title_raw>", r"<link>(.*?)</link>"))
        if not (jid and title):
            continue
        cities = []
        for lm in re.findall(r"<location>(.*?)</location>", core, re.S):
            if re.search(r"<country>IN</country>", lm):
                c = re.search(r"<city>(.*?)</city>", lm) or re.search(r"<locationName>(.*?)</locationName>", lm)
                cities.append((c.group(1) if c else "") + ", India")
        if cities:
            rows[jid.group(1)] = {"id": jid.group(1), "title": _clean(title.group(1)), "location": "; ".join(dict.fromkeys(cities)),
                                  "url": _clean(link.group(1)) if link else "https://www.mathworks.com/company/jobs/opportunities.html",
                                  "posted": ""}
    return done(list(rows.values()))


def sandisk():
    """Sandisk's Avature list API, searched for India, newest first. It wants the session cookie
    and list settings from the search page first."""
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def get(url, headers=None):
        h = {"User-Agent": UA, "Accept": "*/*"}
        h.update(headers or {})
        with op.open(urllib.request.Request(url, headers=h), timeout=30) as r:
            return r.read().decode("utf-8", "replace")

    p = "https://avature.sandisk.com/Careers/SearchJobs/"
    m = re.search(r"<list\b[^>]*data-props='([^']*)'", get(p))
    if not m:
        raise ValueError("list settings not found")
    d = json.loads(html.unescape(m.group(1)))
    q = {"allowFilteringFromUrlParams": "true", "allowListSorting": "true", "dynamicValueConfigs": "[]",
         "fetchJobIdInPeopleLists": "true", "filters": json.dumps({"search": "India"}),
         "hasToIncludePaginationOptions": "false", "layout": d["layout"], "listType": d["listType"], "offset": "0",
         "pageUrlParams": "{}", "qtvc": d["qtvc"], "recordsPerPage": "50", "searchMode": d["searchMode"],
         "shouldAddBase64FileFields": "false", "sort": "postedDate", "sortDirection": "DESC", "token": "",
         "uuid": d["uuid"], "formId": d["formId"], "searchIndexId": str(d["searchIndexId"]),
         "links": json.dumps(d["links"], separators=(",", ":"))}
    j = json.loads(get("https://avature.sandisk.com/13/_portalList?" + urllib.parse.urlencode(q),
                       {"Referer": p, "Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}))
    code = {c["label"]: c["code"] for c in j["columns"] if isinstance(c, dict)}
    links = j.get("links") or []
    out = []
    for i, r in enumerate(j["results"]):
        f = r["fields"]
        sv = lambda k: (f.get(k) or {}).get("stringValue", "") if k else ""  # noqa: E731
        country = sv(code.get("Country"))
        if "india" not in country.lower():
            continue
        link = (links[i] or {}).get("detailPage") if i < len(links) else None
        out.append({"id": str(r["id"]), "title": _clean(sv("nameWithoutLink") or sv(code.get("Name"))),
                    "location": ", ".join(x for x in (sv(code.get("City")), sv(code.get("State")), country) if x),
                    "url": link or f"https://avature.sandisk.com/Careers/JobDetail/{r['id']}", "posted": sv("postedDate")[:10]})
    return done(out, partial=True)


ZANSKAR_GUID = "5638c4cf-98e2-4533-b2e5-cc6b0702cfbf"


def zanskar():
    """Zanskar's Keka job board. If the board id changes, find it again from the careers page."""
    base = "https://zanskar.keka.com/careers"
    try:
        jobs = http(f"{base}/api/embedjobs/default/active/{ZANSKAR_GUID}")
    except Exception:  # noqa: BLE001
        doc = re.search(r"fetch\('(/ats/documents/[^']+\.html)'\)", http(base + "/", raw=True))
        g = re.search(r"identifier:\s*'([0-9a-f-]{36})'", http("https://zanskar.keka.com" + doc.group(1), raw=True))
        jobs = http(f"{base}/api/embedjobs/default/active/{g.group(1)}")
    return done([{"id": str(j["id"]), "title": _clean(j["title"]),
                  "location": "; ".join(f"{l.get('city') or l.get('name') or ''}, {l.get('countryName') or ''}" for l in j.get("jobLocations") or []),
                  "url": f"{base}/jobdetails/{j['id']}", "posted": (j.get("publishedOn") or "")[:10]} for j in jobs])


def irage():
    """irage.in/join-us lists roles in the page itself."""
    out = []
    for jid, body in re.findall(r'<a[^>]*href="/job-details\?jd=(\d+)"[^>]*data-job-row[^>]*>(.*?)</a>',
                                http("https://www.irage.in/join-us", raw=True, headers=PAGE_HEADERS), re.S):
        sp = [s for s in (_clean(x) for x in re.findall(r"<span[^>]*>([^<]+)</span>", body)) if s]
        if len(sp) >= 2:
            parts = re.split(r"\s+[^\w\s]\s+", sp[1], maxsplit=1)  # "Technology · Mumbai"
            out.append({"id": jid, "title": sp[0], "location": (parts[-1] if len(parts) > 1 else sp[1]) + ", India",
                        "url": f"https://www.irage.in/job-details?jd={jid}", "posted": ""})
    if not out:
        raise ValueError("no job rows (markup changed?)")
    return done(out)


def quadeye():
    """quadeye.com/jobs loads its Zoho Recruit openings from its own JSON API."""
    d = http("https://www.quadeye.com/api/zoho-recruit/job-openings", headers={"Referer": "https://www.quadeye.com/jobs"})
    if not d.get("success"):
        raise ValueError("API answered without success")
    out = []
    for j in d["data"]:
        if j.get("Publish") is False or j.get("Job_Opening_Status") not in (None, "In-progress"):
            continue
        city = j.get("City") or ", ".join(j.get("Job_Location") or [])
        out.append({"id": str(j["id"]), "title": _clean(j["Posting_Title"]),
                    "location": city + (", India" if IN_TEXT.search(city) else ""),
                    "url": f"https://www.quadeye.com/jobs/{j['id']}", "posted": ""})
    return done(out)


def mathisys():
    """Mathisys's static open-positions page (it hadn't changed since 2022 when checked)."""
    page = http("https://www.mathisys-india.com/open-positions/index.html", raw=True, headers=PAGE_HEADERS)
    out = []
    for li in re.findall(r'<li class="mq-job">(.*?)</li>', page, re.S):
        a = re.search(r'<a href="([^"]+)">(.*?)</a>', li, re.S)
        if a:
            spans = re.findall(r"<span>(.*?)</span>", li, re.S)
            dt = re.search(r'datetime="(\d{4}-\d{2}-\d{2})"', li)
            out.append({"id": a.group(1).strip("./").replace("job/", "").split("/")[0], "title": _clean(a.group(2)),
                        "location": (_clean(spans[0]) if spans else "Gurgaon") + ", India",
                        "url": urllib.parse.urljoin("https://www.mathisys-india.com/open-positions/index.html", a.group(1)),
                        "posted": dt.group(1) if dt else ""})
    if not out:
        raise ValueError("no job entries (markup changed?)")
    return done(out)


def plutus():
    """Plutus Research's careers page: role names in an accordion, no ids or dates."""
    titles = [_clean(t) for t in re.findall(r'<span class="vc_tta-title-text">(.*?)</span>',
                                             http("https://plutusresearch.com/careers/", raw=True, headers=PAGE_HEADERS), re.S)]
    if not titles:
        raise ValueError("no roles found (markup changed?)")
    return done([{"id": re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-"), "title": t, "location": "Bangalore, India",
                  "url": "https://plutusresearch.com/careers/", "posted": ""} for t in titles])
