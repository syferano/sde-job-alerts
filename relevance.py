"""Decides whether a posting is a software (SDE-type) role in India that a fresher can apply to.

Title rules run on every posting. Description rules run only on new matches, and only
where the source gives a description: they drop roles asking for 3+ years and tag
CGPA cut-offs and wording that names particular colleges.
"""
import html
import re

# --- where ------------------------------------------------------------------------
INDIA = re.compile(
    r"\b(india|bengaluru|bangalore|gurugram|gurgaon|mumbai|navi mumbai|thane|hyderabad|secunderabad|pune|noida|"
    r"greater noida|chennai|new delhi|delhi|ncr|kolkata|ahmedabad|gandhinagar|gift city|jaipur|lucknow|kochi|cochin|"
    r"coimbatore|vadodara|indore|trivandrum|thiruvananthapuram|mohali|chandigarh|nagpur|mysore|mysuru|bhubaneswar|"
    r"visakhapatnam|surat|manipal|mangalore|mangaluru)\b|\bIND\b|\(IND\)",  # not ", IN": that's also Indiana
    re.I,
)


def in_india(location):
    return bool(INDIA.search(location or ""))


# --- what -------------------------------------------------------------------------
SDE = re.compile(
    r"\b(software|developer|programmer|sde|sdet|swe|full[- ]?stack|back[- ]?end|front[- ]?end|web|mobile|android|ios|"
    r"mts|amts|member of (?:the )?technical staff|technologist|machine learning|ml|ai|data engineer|devops|"
    r"site reliability|sre|platform engineer|infrastructure engineer|cloud engineer|systems? engineer|system software|"
    r"embedded|firmware|fpga|quant(?:itative)? developer|applications? engineer|applications? developer|"
    r"engineering intern|technology intern|tech intern|technology analyst|engineering analyst|graduate engineer|"
    r"associate engineer|engineer(?:ing)? trainee|graduate trainee|new grad|programmer analyst|c\+\+|java|python|golang|rust)\b"
    r"|\bengineer\s*[-–,]?\s*(?:i|1)\b|\banalyst\b.*\b(?:engineering|technology|software)\b|\b(?:engineering|technology)\b.*\banalyst\b",
    re.I,
)
NOT_SDE = re.compile(
    r"\b(sales|account (?:manager|executive)|customer|support|field|pre-?sales|solutions?|implementation|success|partner|"
    r"recruit\w*|talent|marketing|legal|counsel|finance|financial analyst|accountant|payroll|compliance|audit|tax|"
    r"trader|operations|researcher|research scientist|scientist|quant(?:itative)? research|product manager|"
    r"program manager|project manager|product owner|designer|writer|content|business development|procurement|"
    r"human resources|hr|teacher|tutor|instructor|consultant|advisor|risk|underwrit\w*|actuar\w*|mechanical|civil|"
    r"facilities|electrician|technician|warehouse|delivery|driver|annotat\w*|trainer|labell?ing|data entry|"
    r"telecaller|collections?|data analyst|business analyst|bi analyst|phd|ph\.d|postdoc\w*|course|curriculum|instructional|"
    r"analog|circuit|pcb|physical design|asic|dft|vlsi|mixed[- ]signal|layout)\b",
    re.I,
)
SENIOR = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|leader|leadership|manager|director|head|vp|avp|vice president|architect|chief|"
    r"experienced|expert|distinguished|fellow|ii|iii|iv|2|3|4|5|level\s*[2-9]|smts|lmts|pmts|cmts)\b"
    r"|\b(?:sde|mts|swe|ic|e|l)[-\s]?[3-9]\b",
    re.I,
)
# "5+ years", "3-5 yrs", and run-together forms like "Engineer_5+ yearsPython".
TITLE_YEARS = re.compile(r"(?<![\d.])\d{1,2}\s*(?:(?:\+|-|–|to)\s*\d{0,2}\s*)?\+?\s*(?:yrs?|years?)", re.I)
ENTRY = re.compile(
    # A year still in the title is one of the graduating years alerts are for (classify drops the rest).
    r"\b(graduate|grads?|new ?grad|newgrad|20[2-3]\d|campus|university|college|early[- ]career|entry[- ]level|junior|jr\.?|"
    # "Associate" alone is a mid-level rank at banks (after Analyst), so only "Associate Software Engineer" etc.
    r"associate (?:software|engineer|developer|sde|swe)\w*|fresher|freshers|trainee|apprentice|apprenticeship|amts|ncg|"
    r"engineer\s*[-–]?\s*(?:i|1)|"
    r"sde[- ]?(?:1|i)|mts[- ]?(?:1|i)|swe[- ]?(?:1|i)|level\s*1|0\s*[-–]\s*[12]\s*(?:yrs?|years?))\b",
    re.I,
)
INTERN = re.compile(r"\b(intern|interns|internship|co-?op)\b", re.I)
SUMMER = re.compile(r"\bsummer\b", re.I)

# Graduating years alerts are for, unless the focus block in companies.json sets "grad_years".
# A title naming only other years is left out: earlier batches are already hired, later ones not yet.
GRAD_YEARS = (2027, 2028)
YEAR = re.compile(r"\b(20[2-3]\d)\b")


def other_years(text, years):
    """True when the text names years (2020-2039) and none of them is one of `years`."""
    named = {int(y) for y in YEAR.findall(text)}
    return bool(named) and not named & set(years)


CHALLENGE = re.compile(r"\b(hiring|hackathon|challenge|competition|off[- ]?campus|drive|coding contest|codefest|20[2-3]\d (?:batch|grad))", re.I)


def classify(title, location, india_only=False, relaxed=False, years=GRAD_YEARS):
    """Return {"kind", "level"} for a relevant posting, else None.

    relaxed: for hiring-challenge channels (e.g. Unstop), also accept titles such as
    "Flipkart GRiD 7.0" or "Off-campus hiring challenge" that don't name a role.
    years: graduating years alerts are for; a title that names only other years is dropped.
    """
    t = html.unescape(title or "")
    if not (india_only or in_india(location)):
        return None
    if other_years(t, years):
        return None
    if relaxed and CHALLENGE.search(t) and not NOT_SDE.search(t) and not SENIOR.search(t):
        return {"kind": "challenge", "level": "entry"}
    if not SDE.search(t) or NOT_SDE.search(t):
        return None
    if INTERN.search(t):
        if SENIOR.search(t) or SUMMER.search(t):
            return None
        return {"kind": "intern", "level": "entry"}
    if SENIOR.search(t) or TITLE_YEARS.search(t):
        return None
    return {"kind": "full-time", "level": "entry" if ENTRY.search(t) else "unstated"}


# --- description checks (new matches only) ------------------------------------------
YEARS_EXP = re.compile(
    # Decimals count by their whole part: "1.5 to 2.5 years" asks 1 (not the 5 after the point).
    r"(?:minimum|min\.?|at least|atleast)?\s*(?<![\d.])(\d{1,2})(?:\.\d+)?\s*(?:\+|plus)?\s*"
    r"(?:(?:-|–|to)\s*(\d{1,2})(?:\.\d+)?\s*)?\+?\s*(?:years?|yrs?)"
    # up to 5 words between, hyphenated ones too: "3–5 years of hands-on software engineering experience"
    r"(?:\s*(?:of)?\s*(?:[\w/-]+\s+){0,5}?(?:experience|exp\b|industry))",
    re.I,
)
CGPA_WORD = re.compile(r"c\.?\s?g\.?\s?p\.?\s?a|\bcpi\b|\bgpa\b|grade point average", re.I)
NUMBER = re.compile(r"(?<![\d.])(\d{1,2}(?:\.\d{1,2})?)(?:\s*/\s*(10|4(?:\.0)?))?(?![\d%])")
COLLEGE = re.compile(
    r"\b(IITs?|BITS|NITs?|IIITs?)\b|\b(premier|top[- ]tier|tier[- ]?(?:1|i|one)|top|leading|prestigious|elite)\s+"
    r"(?:institutes?|institutions?|colleges?|universit(?:y|ies)|schools?)\b",
)


def plain_text(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or "")))


def min_years(text):
    """Smallest 'N years of experience' the posting asks for, or None."""
    found = []
    for m in YEARS_EXP.finditer(text):
        n = int(m.group(1))
        if 0 < n <= 20:
            found.append(n)
    return min(found) if found else None


def cgpa_cutoff(text):
    best = None
    for m in CGPA_WORD.finditer(text):
        window = text[max(0, m.start() - 40): m.end() + 60]
        for n in NUMBER.finditer(window):
            value, scale = float(n.group(1)), n.group(2)
            if (scale and scale.startswith("4")) or (not scale and value <= 4.0 and "gpa" in m.group(0).lower()):
                value = round(value * 2.5, 2)
            if 5.0 <= value < 10.0:
                best = max(best or 0.0, value)
    return best


# Titles that are new-graduate roles by name, whatever their qualifications text says.
# (Only titles that passed classify() get here, so a year in one is a wanted graduating year.)
NEW_GRAD = re.compile(r"\b(university grad\w*|new ?grads?|fresher|freshers|campus|20[2-3]\d (?:batch|grad\w*))\b", re.I)

# Description wording that says a role is open to new graduates.
NEW_GRAD_TEXT = re.compile(
    r"\b(new[- ]?grad\w*|recent (?:college |university )?grad\w*|university grad\w*|fresh(?:ers?| grad\w*)|"
    r"entry[- ]level|early[- ]career|campus hires?|graduating (?:in|by|between|from|students?)|class of 20\d\d|"
    r"20\d\d (?:batch|grad\w*|pass[- ]?outs?)|final[- ]year students?|"
    r"no (?:prior |previous |professional |work )?experience (?:is )?(?:required|needed))\b"
    r"|\b0\s*(?:-|–|to)\s*[1-2]\s*(?:years?|yrs?)\b",
    re.I,
)
# Graduating years a posting names: "graduating between Dec 2025 and Aug 2026", "2026 batch".
GRAD_YEAR = re.compile(
    r"(?:graduat\w*|batch of|class of|pass(?:ing)?[- ]?outs?|complet\w* (?:your |their |a )?(?:degree|studies))"
    r"[^.;]{0,60}?\b(20\d\d)\b((?:[^.;]{0,25}?\b20\d\d\b)*)"
    r"|\b(20\d\d)\s*(?:batch|grad\w*|pass[- ]?outs?)",
    re.I,
)


def grad_years(text):
    """Graduating years the posting names, e.g. {2026}; empty when it names none."""
    years = set()
    for m in GRAD_YEAR.finditer(text):
        years.update(int(y) for y in re.findall(r"20\d\d", m.group(0)))
    return {y for y in years if 2020 <= y <= 2035}


def check_description(text, level, max_years=None, title="", new_grad_only=False, years=None):
    """Return (keep, tags) from the posting's description.

    max_years: when set (the "focus" block in companies.json), drop any role that asks for more
    years of experience than this, unless its title names it a new-graduate role. When not set,
    drop roles asking 3+ years unless the title marks them entry-level.
    new_grad_only: keep a role only with positive signs it is for new graduates: an entry-level
    title or board level, or new-grad wording in the description.
    years: graduating years alerts are for, e.g. (2027, 2028). A role whose description names
    graduating years, none of them among these, is dropped; one that names some of them is
    tagged with the years it names, e.g. "for 2027 graduates"."""
    text = plain_text(text)
    tags = []
    if new_grad_only and level != "entry" and not NEW_GRAD_TEXT.search(text):
        return False, ["no sign it is for new graduates"]
    if not text:
        return True, tags
    if years:
        named = grad_years(text)
        if named:
            tag = "for " + "/".join(str(y) for y in sorted(named)) + " graduates"
            if not named & set(years):
                return False, [tag]
            tags.append(tag)
    yrs = min_years(text)
    if yrs is not None:
        if max_years is not None:
            if yrs > max_years and not NEW_GRAD.search(title or ""):
                return False, [f"asks {yrs}+ yr" + ("s" if yrs > 1 else "")]
        elif yrs >= 3 and level != "entry":
            return False, [f"asks {yrs}+ yrs"]
        if yrs >= 1:
            tags.append(f"asks {yrs}+ yr" + ("s" if yrs > 1 else ""))
    cg = cgpa_cutoff(text)
    if cg:
        tags.append(f"CGPA ≥ {cg:g}")
    m = COLLEGE.search(text)
    if m:
        tags.append(f"names {m.group(0).strip()}")
    return True, tags
