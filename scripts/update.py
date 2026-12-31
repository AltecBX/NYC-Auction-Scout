"""Pull NYC Finance vehicle auction lists, decode every VIN, write data/auctions.json.

Run: python scripts/update.py            (normal daily run)
     python scripts/update.py --force    (re-parse every PDF even if unchanged)
     python scripts/update.py --pdf FILE --id auction-100826-bronx   (parse a local PDF, for testing)
     python scripts/update.py --names-check   (print every saved lot whose NHTSA names differ from its decode)
     HISTORY_MINUTES=20 caps the VIN history checks per run (scripts/history.py), --no-history skips them.
"""
import argparse, datetime as dt, hashlib, io, json, os, re, sys, time, traceback
from concurrent.futures import ThreadPoolExecutor
import urllib.error, urllib.parse, urllib.request
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
import view_check  # noqa: E402
import history  # noqa: E402
import balances  # noqa: E402
import calfeed  # noqa: E402
import known  # noqa: E402
import nydata  # noqa: E402
import sold  # noqa: E402
import weather  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "auctions.json"
VIN_CACHE = DATA / "vin_cache.json"
MODEL_CACHE = DATA / "model_cache.json"
PHOTO_CACHE = DATA / "photo_cache.json"
NCAP_CACHE = DATA / "ncap_cache.json"
NAMES_CACHE = DATA / "nhtsa_models.json"
HIST_CACHE = DATA / "history_cache.json"
BAL_STATS = DATA / "balance_stats.json"
VAL_STATS = DATA / "value_stats.json"
RAW = DATA / "raw.json"
NY_CACHE = DATA / "ny_cache.json"          # inspections, registrations and tickets for the cars on the lists now
SALES_LOG = DATA / "sales_log.json"        # every car listed since Oct 2026 and how it ended
PLACES = DATA / "places.json"              # forecast address of each yard
# read by the site after the lists: per car records, per model problems and recalls, every known sale price
CARS_OUT, MODELS_OUT, SOLD_OUT = DATA / "cars.json", DATA / "models.json", DATA / "sold.json"

PAGE = "https://www.nyc.gov/site/finance/vehicles/auctions.page"
BASE = "https://www.nyc.gov"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
KEEP_PAST_DAYS = 14
MODEL_TTL_DAYS = 30
PHOTO_RETRY_DAYS = 21          # look again for models that had no photo
PHOTO_BUDGET = 450             # max new photo lookups per run, keeps runs short
VIN_CACHE_VERSION = 4
WIKI_UA = "NYCAuctionScout/1.0 (https://github.com/AltecBX/NYC-Auction-Scout)"

BOROUGHS = {"bronx": "Bronx", "brooklyn": "Brooklyn", "queens": "Queens",
            "statenisland": "Staten Island", "manhattan": "Manhattan"}
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"

# ---------- helpers ----------

def http(url, data=None, tries=5, binary=False):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
                return b if binary else json.loads(b)
        except urllib.error.HTTPError as e:
            if e.code == 400 and not binary:   # NHTSA answers 400 with a valid body when there are 0 results
                try:
                    return json.loads(e.read())
                except Exception:
                    pass
            err = e
        except Exception as e:
            err = e
        time.sleep(3 * (i + 1))
    raise err

def load(p, default):
    try:
        return json.loads(p.read_text())
    except Exception:
        return default

TR = {**{str(i): i for i in range(10)}, **dict(zip("ABCDEFGH", range(1, 9))),
      **dict(zip("JKLMN", range(1, 6))), "P": 7, "R": 9, **dict(zip("STUVWXYZ", range(2, 10)))}
W = [8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2]

def vin_ok(v):
    if len(v) != 17 or any(c not in TR for c in v):
        return False
    s = sum(TR[c] * w for c, w in zip(v, W)) % 11
    return v[8] == ("X" if s == 10 else str(s))

# ---------- city site ----------

def label_date(label):
    """The date in the city's link text, like "January 5, 2027 - Bronx"."""
    m = re.search(rf"({MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})", label or "", re.I)
    try:
        return dt.datetime.strptime(" ".join(m.groups()).title(), "%B %d %Y").date().isoformat() if m else None
    except ValueError:
        return None

def parse_page(html):
    """(id, url, date in the link text or None) for every list the city page links."""
    seen, out = set(), []
    for href, label in re.findall(r'<a\b[^>]*href="([^"]*/downloads/pdf/auction/auction-[^"]+\.pdf)"[^>]*>(.*?)</a>', html, re.I | re.S):
        url = href if href.startswith("http") else BASE + href
        aid = Path(urllib.parse.urlparse(url).path).stem.lower()
        if aid not in seen:
            seen.add(aid); out.append((aid, url, label_date(re.sub(r"<[^>]+>|&nbsp;", " ", label))))
    return out

def list_pdfs():
    return parse_page(http(PAGE, binary=True).decode("utf-8", "replace"))

def borough_of(aid):
    """auction-010627-brooklyn2 is the city's second list for Brooklyn that day, not a new borough."""
    tail = aid.split("-")[-1]
    for k, v in BOROUGHS.items():
        if tail.startswith(k):
            return v
    return tail.title()

def sale_date(aid, pdf_date, link_date, today):
    """The date printed in the PDF wins. The link text steps in when the PDF has none or an old typed year. File
    names come last: the city named January 2027 lists auction-010526-bronx."""
    if pdf_date and not (link_date and pdf_date < today <= link_date):
        return pdf_date
    return link_date or pdf_date or date_from_id(aid)

def drop_twins(lists):
    """The city sometimes posts one list twice (A and B with the same cars). Keep the first."""
    seen, out = set(), []
    for x in sorted(lists, key=lambda x: x["id"]):
        k = (x["date"], x["borough"], tuple(sorted(f'{r["n"]} {r["vin"]}' for r in x["rows"])))
        if k in seen:
            print(f'  {x["id"]}: same cars as another {x["borough"]} list that day, shown once')
            continue
        seen.add(k); out.append(x)
    return out

def date_from_id(aid):
    m = re.search(r"auction-(\d{6,8})-", aid)
    if not m:
        return None
    s = m.group(1)
    try:
        return dt.datetime.strptime(s, "%m%d%y" if len(s) == 6 else "%m%d%Y").date().isoformat()
    except ValueError:
        return None

# ---------- PDF parsing ----------

ROW = re.compile(r"^\s*(\d{1,3})\s+(\d{4})\s+(.+)$")

def split_row(rest):
    t = rest.split()
    vi = None
    for i, tok in enumerate(t):
        if tok.upper() == "VIN" and i + 1 < len(t) and t[i + 1].upper() == "BLOCKED":
            vi, vin, after = i, "VIN BLOCKED", t[i + 2:]
            break
        if len(tok) == 17 and tok.isalnum() and any(c.isdigit() for c in tok):
            vi, vin, after = i, tok.upper(), t[i + 1:]
            break
    if vi is None:  # VIN typed with the wrong length: take the token right after the 2 letter state
        for i in range(2, len(t)):
            if re.fullmatch(r"[A-Z]{2}", t[i - 1]) and t[i].isalnum() and 10 <= len(t[i]) <= 19 \
                    and any(c.isdigit() for c in t[i]):
                vi, vin, after = i, t[i].upper(), t[i + 1:]
                break
    if vi is None or vi < 2:
        return None
    state = t[vi - 1] if re.fullmatch(r"[A-Z]{2}", t[vi - 1]) else ""
    pi = vi - 2 if state else vi - 1
    plate = t[pi] if pi >= 1 else ""
    make = " ".join(t[:pi]) if pi >= 1 else " ".join(t[:vi])
    return dict(make=make, plate=plate, st=state, vin=vin, lien=" ".join(after))

# words that start the second half of a lienholder name wrapped inside its cell
WRAP_START = {"FINANCIAL", "FINANCE", "FIANANCE", "SERVICES", "SERVICE", "SERV", "SVCS", "ACCEPTANCE", "ACCEPTABLE",
              "CORP", "CORP.", "CORPORATION", "LLC", "LLC.", "INC", "INC.", "CO", "CO.", "CREDIT", "UNION", "FUNDING",
              "AUTO", "LENDING", "BANK", "FCU", "GROUP", "NETWORK", "FEDERAL", "MOTOR", "TITLE", "TITTLE", "AND",
              "TRUST", "TRUS", "COMMERCIAL", "USA", "NA", "LEASING", "TITLING", "HONDA", "LTD", "FIN"}
# make names that wrap in the narrow MAKE column and land on their own line
MAKE_TAILS = {"ROMEO", "ROVER", "BENZ", "BEN", "LAND", "ALFA", "ROLLS", "ROYCE", "ASTON", "MARTIN"}
FOOTER = re.compile(r"\b\d{5}\b|NEW YORK|PARKING|DEPARTMENT|PEOPLE|STATE OF|VIOLATIONS|MOTOR VEHICLES|DATED|"
                    r"SHERIFF|MARSHAL|AUCTION|PAGE|LIENHOLDER|PLATE|VEHICLE ID|NOTICE|CITY OF")

def join_lien(cur, frag):
    first = frag.split()[0].upper()
    if first in WRAP_START or len(cur.split()) == 1:
        return cur + " " + frag
    return cur + " / " + frag

ADDR = re.compile(r"\b\d{2,5}\s+(?:[A-Z][A-Za-z']*\s+){1,3}(?:STREET|ST|AVENUE|AVE|BOULEVARD|BLVD|ROAD|RD|PLACE|PL|PARKWAY|PKWY|DRIVE|DR|LOOP|LANE|LN|HIGHWAY|HWY)\b\.?"
                  r"(?:,?\s*(?:BRONX|BROOKLYN|QUEENS|STATEN ISLAND|NEW YORK|[A-Z][a-z]+(?: [A-Z][a-z]+)?))?(?:,?\s*N\.?\s?Y\.?)?(?:,?\s*\d{5})?", re.I)

def nice(s):
    s = " ".join(w if re.fullmatch(r"(N\.?Y\.?|NY)", w, re.I) else w.capitalize() for w in s.split())
    return re.sub(r"'S\b", "'s", s.replace("N.y.", "N.Y."))

SALE_AT = re.compile(r"(?:o.?clock\s+in\s+the\s+(?:morning|afternoon)|\d{1,2}:\d{2}\s*[AP]\.?\s?M\.?|noon)"
                     r"(?:\s*\([^)]{0,40}\))?\s*,?\s+at\s+"
                     r"(.{6,140}?\b(?:N\.?\s?Y\.?|NEW YORK)\.?,?\s*\d{5})\b", re.I)
CITY = r"(BRONX|BROOKLYN|QUEENS|STATEN ISLAND|NEW YORK|FAR ROCKAWAY|ARVERNE|FLUSHING|JAMAICA|LONG ISLAND CITY|ASTORIA|MASPETH|COLLEGE POINT|WOODSIDE|CORONA)"

def tidy_place(p):
    p = re.sub(r"\s+", " ", p).strip(" ,.")
    p = re.sub(r"\s+(\d[\d\-]*\s+[A-Za-z0-9])", r", \1", p, count=1)              # venue, street number
    p = re.sub(rf",?\s+{CITY},?\s+(N\.?\s?Y\.?|NEW YORK)\.?,?\s*(\d{{5}})$", r", \1, NY \3", p, flags=re.I)
    p = re.sub(r"\s*,\s*,", ",", p)
    p = re.sub(r"\bN\.?\s?Y\.?(?=,? \d{5})|\bNew York(?=,? \d{5}$)", "NY", p, flags=re.I)
    return nice(p).replace(", Ny ", ", NY ")

def find_location(flat):
    m = SALE_AT.search(flat)
    if m and not re.search(r"ADAMS|JORALEMON", m.group(1), re.I):
        return {"location": tidy_place(m.group(1))}
    for m in ADDR.finditer(flat):
        if re.search(r"ADAMS|JORALEMON", m.group(0), re.I):
            continue
        addr = m.group(0).strip(" ,.")
        pre = flat[max(0, m.start() - 60):m.start()]
        venue = pre.rsplit(" at ", 1)[-1].strip(" ,") if " at " in pre.lower() else ""
        venue = re.split(r"\bat\b", venue, flags=re.I)[-1].strip(" ,")
        if not venue or re.search(r"\d{1,2}:\d{2}|o.?clock|morning|noon", venue, re.I) or len(venue) > 35:
            venue = ""
        return {"location": nice((venue + ", " if venue else "") + addr)}
    return {}

def parse_pdf(blob):
    with pdfplumber.open(io.BytesIO(blob)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    rows, last = {}, None
    for line in text.splitlines():
        m = ROW.match(line)
        r = split_row(m.group(3)) if m else None
        if m and r:
            n = int(m.group(1))
            r.update(n=n, year=int(m.group(2)))
            if n not in rows:              # header block repeats per page, keep first copy
                rows[n] = r
            last = rows[n]
            continue
        s = line.strip()
        ok = (last is not None and last["lien"] and s and len(s) <= 45 and s.upper() == s
              and re.fullmatch(r"[A-Z0-9&.,'/ \-]+", s) and not FOOTER.search(s) and s not in MAKE_TAILS)
        if ok:
            last["lien"] = join_lien(last["lien"], s)
        elif s:
            last = None   # anything else ends the row (footers, headers, make fragments)
    meta = {}
    m = re.search(rf"({MONTHS})\s+(\d{{1,2}}),?\s+(\d{{4}})", text, re.I)
    if m:
        try:
            meta["date"] = dt.datetime.strptime(f"{m.group(1).title()} {m.group(2)} {m.group(3)}", "%B %d %Y").date().isoformat()
        except ValueError:
            pass
    flat = re.sub(r"\s+", " ", text)
    m = re.search(r"(\d{1,2}:\d{2})\s*(?:o.?clock)?\s*(?:in\s+the\s+)?(A\.?\s?M\b|P\.?\s?M\b|morning|afternoon|noon)", flat, re.I)
    if m:
        ap = m.group(2).lower()
        meta["time"] = m.group(1) + ("am" if ap.startswith("a") or ap == "morning" else "pm")
    meta.update(find_location(flat))
    return [rows[k] for k in sorted(rows)], meta

# ---------- NHTSA ----------

VPIC_KEEP = ["Make", "Model", "ModelYear", "Trim", "Series", "BodyClass", "DisplacementL", "EngineCylinders",
             "EngineHP", "Turbo", "FuelTypePrimary", "ElectrificationLevel", "DriveType", "TransmissionStyle",
             "TransmissionSpeeds", "Doors", "Seats", "PlantCity", "PlantState", "PlantCountry",
             "RearVisibilitySystem", "BlindSpotMon", "AdaptiveCruiseControl", "ForwardCollisionWarning", "CIB",
             "LaneDepartureWarning", "LaneKeepSystem", "RearCrossTrafficAlert", "KeylessIgnition", "ParkAssist",
             "BodyCabType", "BasePrice"]
FEATURES = [("RearVisibilitySystem", "Backup camera"), ("BlindSpotMon", "Blind spot"),
            ("AdaptiveCruiseControl", "Adaptive cruise"), ("CIB", "Auto braking"),
            ("ForwardCollisionWarning", "Collision warning"), ("LaneKeepSystem", "Lane keep"),
            ("LaneDepartureWarning", "Lane departure"), ("RearCrossTrafficAlert", "Rear cross traffic"),
            ("ParkAssist", "Park assist"), ("KeylessIgnition", "Push start")]

def decode_vins(vins, cache):
    need = [v for v in dict.fromkeys(vins)
            if vin_ok(v) and (v not in cache or cache[v].get("_v") != VIN_CACHE_VERSION)]
    for i in range(0, len(need), 50):
        body = urllib.parse.urlencode({"format": "json", "data": ";".join(need[i:i + 50])}).encode()
        res = http("https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVINValuesBatch/", body)
        for d in res["Results"]:
            cache[d["VIN"]] = {**{k: d.get(k, "") for k in VPIC_KEEP}, "_v": VIN_CACHE_VERSION}
        time.sleep(1)
    if need:
        print(f"decoded {len(need)} VINs")

# ---------- NHTSA model names ----------
# Complaints and crash ratings are filed under NHTSA's own model names, which often differ from the VIN decode:
# F-150 is "F-150 SUPER CREW", a Lexus RX with trim 350 is "RX350", a BMW 330i is "3 SERIES", a ProMaster 2500 is
# "PROMASTER", a Tesla Model Y is "MODEL Y (All Variants)". Asking with the decoded name returns 0, so each decode
# is matched to NHTSA's list for that make and year first. Unmatched means NHTSA has no data, not zero complaints.

ELEC_WORDS = [("PHEV", {"PHEV", "ENERGI", "4XE", "PLUGIN", "PRIME", "RECHARGE", "T8"}),
              ("BEV", {"BEV", "EV", "ELECTRIC", "LIGHTNING", "ETRON"}),
              ("HEV", {"HYBRID", "HEV"}), ("ICE", {"ICE"})]
BODY_GROUPS = {"Sedan": {"SEDAN"}, "Coupe": {"COUPE"}, "Hatchback": {"HATCHBACK"}, "Wagon": {"WAGON"},
               "Convertible": {"CONVERTIBLE", "CABRIOLET", "ROADSTER"}, "Pickup": {"PICKUP"}}
BODY_WORDS = set().union(*BODY_GROUPS.values()) | {"CARGO", "VAN", "PASSENGER"}
SPECIAL = {"POLICE", "INTERCEPT", "INTERCEPTOR", "PURSUIT", "SI", "TYPE", "SRT", "SRT8", "HELLCAT", "AMG", "NISMO",
           "STI", "RAPTOR", "TRX", "ZL1", "Z06", "ZR1", "GT350", "GT500", "SHELBY", "CHASSIS", "STRIPPED", "MOTORHOME"}
CAB = {"Crew/Super Crew/Crew Max": {"CREW", "SUPERCREW", "CREWMAX"},
       "Extra/Super/Quad/Double/King/Extended": {"EXTENDED", "SUPERCAB", "QUAD", "DOUBLE", "KING", "ACCESS", "EXTRA"},
       "Regular": {"REGULAR"}}
NAME_ALIAS = {"Expedition MAX": "Expedition EL", "M-Class": "ML-Class"}

def nm_tokens(s, brackets=False):
    """Name as comparable tokens: F-150 -> F150. (All Variants) and Later Release are dropped unless brackets
    is set, which keeps bracketed words like (SUPER CREW) for telling variants apart."""
    s = (s or "").upper().replace("&", " AND ")
    s = re.sub(r"[()]", " ", s) if brackets else re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"^\s*REDUNDANT\s+", "", s)
    toks = [re.sub(r"[^A-Z0-9]", "", t) for t in s.split()]
    return [t for t in toks if t and t not in ("LATER", "EARLY", "RELEASE")]

def compact(s):
    return "".join(nm_tokens(s))

def name_alts(name):
    """GS350/460 -> GS350, GS460. M35/45 -> M35, M45."""
    parts = [p for p in re.split(r"\s*/\s*", re.sub(r"\([^)]*\)", " ", name)) if p.strip()]
    if len(parts) < 2:
        return set()
    lead = re.match(r"[A-Za-z]*", parts[0].strip()).group(0)
    return {compact(p if not p.strip()[0].isdigit() else lead + p) for p in parts}

def kind_of(words):
    for k, ws in ELEC_WORDS:
        if set(words) & ws:
            return k
    return ""

def car_kind(d):
    el = d.get("ElectrificationLevel", "")
    return ("PHEV" if "PHEV" in el else "BEV" if "BEV" in el
            else "HEV" if "HEV" in el and "Mild" not in el else "ICE")

def name_probes(d):
    """Names to look for, best first. Names in one step are merged: the decoded model, then each part of
    Caravan/Grand Caravan or Ninety Eight (98), then the model with a short trim (A8 L), a Mercedes style trim
    code (C300), then the series (3-Series, Econoline, Silverado 2500)."""
    model, trim, series = d.get("Model", ""), d.get("Trim", ""), d.get("Series", "")
    steps = [[model] if not re.search(r"[/,]", model) else [],
             re.split(r"\s*[/,]\s*", re.sub(r"\(.*?\)", "", model)) + re.findall(r"\((.*?)\)", model),
             [NAME_ALIAS.get(model, "")]]
    t0 = trim.split()[0] if trim.split() else ""
    if " " not in model and re.fullmatch(r"[A-Za-z0-9]{1,4}", t0):
        steps.append([f"{model} {t0}"])
    code = re.match(r"(?:AMG\s+)?([A-Z]{1,3}\d{2,3})", trim)
    steps.append([code.group(1) if code else ""])
    steps.append([series if re.fullmatch(r"\d[ -]?Series|[A-Za-z]{5,}", series, re.I) else ""])
    num = re.match(r"(\d{3,4})\b", series)
    steps.append([f"{model.split()[0]} {num.group(1)}" if num and model else ""])
    steps.append([series_alias(d.get("Make", ""), model) or ""])
    out, seen = [], set()
    for st in steps:
        st = [x.strip() for x in st if x.strip() and x.strip() not in seen]
        seen |= set(st)
        if st:
            out.append(st)
    return out

def wanted(d):
    """Words that point to the right variant, with weights: series and cab type count most."""
    w = {}
    def add(words, wt):
        for t in words:
            w[t] = max(w.get(t, 0), wt)
    add(nm_tokens(d.get("Series", ""), True), 2)
    add(CAB.get(d.get("BodyCabType", ""), ()), 2)
    add(nm_tokens(d.get("Trim", ""), True), 1)
    bc = d.get("BodyClass", "")
    add({"CARGO"} if bc == "Cargo Van" else {"PASSENGER", "PASS"} if body_short(bc) == "Van" else (), 1)
    add(BODY_GROUPS.get(body_short(bc), ()), 1)
    if d.get("EngineCylinders"):
        add({"V" + d["EngineCylinders"]}, 1)
    try:
        add({str(round(float(d.get("DisplacementL") or 0) * 100))}, 1)        # Lexus RX350 is 3.5L
    except ValueError:
        pass
    if "Diesel" in d.get("FuelTypePrimary", ""):
        add({"DIESEL"}, 1)
    add({DRIVE.get(d.get("DriveType", ""), "")} - {""}, 1)
    if bc == "Cargo Van":
        add({"VAN"}, 1)
    return w

def name_candidates(pt, table, vpic):
    """(name, extra words or None when exact, all words) for every NHTSA name that fits one probe."""
    pc = "".join(pt)
    if not pt:
        return []
    sibs = [c for c in vpic if c.startswith(pc) and c != pc]      # Rogue Sport, NV200, Corolla Cross
    out = []
    for n, ct, cc, alts, full in table:
        if not ct:
            continue
        if cc == pc or pc in alts:
            out.append((n, None, full))
            continue
        extra = None
        for k in range(1, len(ct)):                                 # F-150 SUPER CREW
            if "".join(ct[:k]) == pc:
                extra = ct[k:]
        if extra is None and pc.isalpha() and len(pc) >= 2 and cc.startswith(pc) and cc[len(pc)].isdigit():
            extra = [ct[0][len(pc):]] + ct[1:]                       # RX -> RX350, NV -> NV3500
        if extra is None and len(pt) > 1 and ct[0] == pt[0] and set(pt) <= set(ct):
            extra = [t for t in ct if t not in pt]                  # Silverado HD -> SILVERADO 2500 HD
        if extra is None and len(cc) >= 2 and pc.startswith(cc) and (
                pc[len(cc):].isdigit() or (pt[:len(ct)] == ct and set(pt[len(ct):]) <= BODY_WORDS)):
            extra = []                          # JX35 -> JX, ProMaster 2500 -> PROMASTER, Cooper Convertible -> COOPER
        if extra is None and len(cc) >= 4 and re.search(r"[A-Z]", cc) and (
                any(ct[i:i + len(pt)] == pt for i in range(1, len(ct) - len(pt) + 1))   # COOPER S COUNTRYMAN
                or (len(ct) < len(pt) and pt[-len(ct):] == ct)):                         # Corolla Matrix -> MATRIX
            if cc not in vpic or vpic[cc] <= set(pt):               # but Cherokee is not GRAND CHEROKEE
                extra = [t for t in ct if t not in pt]
        if extra is None or any(cc.startswith(s) for s in sibs):
            continue
        out.append((n, extra, full))
    return out

def match_names(d, names):
    """NHTSA model names that cover this decoded vehicle, [] when NHTSA has none for it."""
    make = d.get("Make", "")
    vpic = {compact(m): set(nm_tokens(m)) for m in make_models(make)} if make else {}
    kind, want = car_kind(d), wanted(d)
    body = body_short(d.get("BodyClass", ""))
    other_bodies = set().union(*(v for k, v in BODY_GROUPS.items() if k != body))
    diesel = "Diesel" in d.get("FuelTypePrimary", "")
    table = [(n, nm_tokens(n), compact(n), name_alts(n), set(nm_tokens(n, True))) for n in names]
    for step in name_probes(d):
        cands = [c for probe in step for c in name_candidates(nm_tokens(probe), table, vpic)]
        if not cands:
            continue
        pt = {t for probe in step for t in nm_tokens(probe)}
        same = [c for c in cands if kind_of(c[2]) == kind]
        generic = [c for c in cands if not kind_of(c[2])]
        cands = (same + (generic if kind == "ICE" else [])) or generic     # a hybrid never gets ICE only names
        if not cands:
            return []
        cands = [c for c in cands if not (c[2] & other_bodies)] or cands       # Evoque (CONVERTIBLE), H2 pickup
        if not diesel:
            cands = [c for c in cands if not (c[2] & {"DIESEL", "TDI"})] or cands
        exact = [n for n, extra, _ in cands if extra is None]
        cands = [c for c in cands if c[1] is not None]
        if exact:
            # Lexus files a 2015 ES 350 under both ES and ES350: keep the numbered name that fits the trim too
            short = all(re.fullmatch(r"[A-Z]{1,3}", compact(p)) for p in step)
            cands = [c for c in cands if short and c[1] and c[1][0][:1].isdigit()]
        else:
            cands = [c for c in cands if not (set(c[1]) & SPECIAL) or set(c[1]) & SPECIAL & set(want)] or cands
        score = {n: sum(want.get(t, 0) for t in set(extra) | (full - pt)) for n, extra, full in cands}
        best = max(score.values(), default=0)
        return sorted(set(exact) | {n for n in score if score[n] == best and (best or not exact)})
    return []

def nhtsa_models(make, year, cache):
    """NHTSA's model names for one make and year (the list complaints are filed under)."""
    k = f"{make}|{year}"
    hit = cache.get(k)
    if hit and (dt.date.today() - dt.date.fromisoformat(hit["at"])).days < MODEL_TTL_DAYS:
        return hit["m"]
    q = urllib.parse.urlencode({"make": make, "modelYear": year, "issueType": "c"})
    try:
        res = http(f"https://api.nhtsa.gov/products/vehicle/models?{q}").get("results", [])
    except Exception as e:
        print("  NHTSA model list failed", k, e)
        return hit["m"] if hit else None
    cache[k] = {"at": dt.date.today().isoformat(), "m": sorted({r["model"] for r in res if r.get("model")})}
    return cache[k]["m"]

def stats_key(d, names):
    """make|model|year, plus NHTSA's names when they differ from the decoded model (RX 350 and RX 450h differ)."""
    k = f'{d["Make"]}|{d["Model"]}|{d["ModelYear"]}'
    same = [nm_tokens(n) for n in names] == [nm_tokens(d["Model"])]
    return k if same else k + "|" + ("+".join(names) or "none")

def model_stats(d, names, cache, detail):
    """Model year recall and complaint counts. Recalls are filed under yet other names (F-150, 330I), so the
    decoded name is asked too and results are merged by campaign and complaint number."""
    make, model, year = d["Make"], d["Model"], d["ModelYear"]
    k = stats_key(d, names)
    hit = cache.get(k)
    today = dt.date.today()
    if hit and k in detail and (today - dt.date.fromisoformat(hit["at"])).days < MODEL_TTL_DAYS:
        return hit
    rec, comp = {}, {}
    try:
        for nm in dict.fromkeys([model] + names + [p for step in name_probes(d) for p in step]):
            q = urllib.parse.urlencode({"make": make, "model": nm, "modelYear": year})
            for r in http(f"https://api.nhtsa.gov/recalls/recallsByVehicle?{q}").get("results", []):
                rec[r.get("NHTSACampaignNumber")] = r
        for nm in names or [model]:                  # complaints use NHTSA's names: a Civic Hybrid is not a Civic
            q = urllib.parse.urlencode({"make": make, "model": nm, "modelYear": year})
            for c in http(f"https://api.nhtsa.gov/complaints/complaintsByVehicle?{q}").get("results", []):
                comp[c.get("odiNumber")] = c
    except Exception as e:
        print("  NHTSA lookup failed", k, e)
        return hit
    rec, comp = list(rec.values()), list(comp.values())
    detail[k] = {"rec": known.recalls(rec), "prob": known.problems(comp), "c": len(comp), "at": today.isoformat()}
    areas = {}
    for c in comp:
        for p in (c.get("components") or "").split(","):
            p = p.strip()
            if p:
                areas[p] = areas.get(p, 0) + 1
    top = sorted(areas.items(), key=lambda x: -x[1])[:3]
    cache[k] = {"at": today.isoformat(), "rc": len(rec), "c": len(comp),
                "crash": sum(1 for c in comp if c.get("crash")), "fire": sum(1 for c in comp if c.get("fire")),
                "top": ", ".join(f"{a.lower()} {n}" for a, n in top), "nhtsa": names}
    return cache[k]

# ---------- NCAP stars ----------

def ncap(d, names, body, drive, cache):
    k = stats_key(d, names)
    if k in cache and (dt.date.today() - dt.date.fromisoformat(cache[k]["at"])).days < 90:
        return cache[k]
    out = {"at": dt.date.today().isoformat()}
    try:
        res = []
        for nm in names or [d["Model"]]:
            path = "/".join(urllib.parse.quote(str(x)) for x in (d["ModelYear"], "make", d["Make"], "model", nm))
            res += http(f"https://api.nhtsa.gov/SafetyRatings/modelyear/{path}").get("Results", [])
        if res:
            want = {"SUV": "SUV", "Pickup": "PU", "Minivan": "VAN", "Van": "VAN", "Sedan": "4 DR",
                    "Coupe": "2 DR", "Convertible": "C", "Hatchback": "HB"}.get(body, "")
            def score(r):
                desc = r["VehicleDescription"].upper()
                return 2 * bool(want and want in desc) + bool(drive and drive in desc)
            pickr = max(res, key=score)
            det = http(f'https://api.nhtsa.gov/SafetyRatings/VehicleId/{pickr["VehicleId"]}').get("Results", [{}])[0]
            out.update(stars=det.get("OverallRating", ""), desc=pickr["VehicleDescription"])
    except Exception as e:
        print("  NCAP lookup failed", k, e)
        return cache.get(k)
    cache[k] = out
    return out

# ---------- stock photo (Wikimedia Commons, then Wikipedia) ----------

PHOTO_VERSION = 5
PHOTO_BAD = re.compile(r"interior|\bengine|\bdash|cockpit|\brear\b|(?<!hatch)\bback\b|badge|emblem|\blogo|\bwheels?\b(?!base)|"
                       r"\brims?\b|\bseats?\b|\btrunk|\bboot\b|crash|wreck|damag|tail ?light|head ?light|steering|odometer|"
                       r"gauge|instrument|\bconsole|detail|\bgrille|\bhood\b|mirror|police|taxi|\bfire\b|ambulance|"
                       r"\brac(?:e|ing)\b|\brally|nascar|\bdrift|modified|tuned|concept|prototype|interieur|innenraum|\bheck\b|"
                       r"\bmotor\b|cutaway|chassis|model car|\btoys?\b|\blego\b|diecast|die.cast|\bscale\b|sketch|drawing|"
                       r"\binside\b|\bcabin\b|\bcargo\b|armatur|salpicadero|habitacle|intérieur|interno|\binnen|tachometer|"
                       r"speedometer|\bkeys?\b|door panel|underside|\btires?\b|\btyres?\b", re.I)
# checked against the file's categories and description, where words like "rear-wheel drive" are harmless
VIEW_BAD = re.compile(r"interior|interieur|intérieur|innen|cockpit|dashboard|armaturen|steering wheel|\bseats?\b|"
                      r"trunk|cargo area|boot space|engine bay|engine compartment|motorraum|under the hood|"
                      r"rear view|rear-view|rear three|rear 3/4|rear quarter|rear left|rear right|from behind|"
                      r"back view|heckansicht|rückansicht|arrière|tail ?lights?|wheels? of|close.?up|detail", re.I)
ABROAD = re.compile(r"\bin (?:the )?(?:United Kingdom|England|Scotland|Wales|Ireland|Japan|Germany|France|Italy|Spain|"
                    r"Netherlands|Belgium|Poland|Russia|China|Taiwan|Hong Kong|Korea|South Korea|Thailand|Malaysia|Indonesia|"
                    r"Philippines|India|Australia|New Zealand|Brazil|Mexico|Argentina|Chile|Colombia|Israel|Turkey|Austria|"
                    r"Switzerland|Sweden|Norway|Denmark|Finland|Czech Republic|Hungary|Portugal|Greece|Ukraine|South Africa|"
                    r"Singapore|Vietnam|Pakistan|Egypt|Iran|Saudi Arabia|United Arab Emirates|Romania|Bulgaria|Serbia|Croatia)\b")
FRONT = re.compile(r"front|frontal|frontansicht|vorne|avant|delantera|three.quarter|3/4|\bFL\b|\bFR\b", re.I)
WIKI_HEADERS = {"User-Agent": WIKI_UA}
# US market photos look like the cars at a NYC auction; overseas versions of the same name can differ a lot
US_CUES = re.compile(r"NHTSA|\b\d\d-\d\d-\d{4}\b|NYIAS|NYAS|New York|Washington|\bDC\b|Chicago|Detroit|NAIAS|LA Auto|"
                     r"\bUS\b|USA|America|front (?:left|right)", re.I)
NON_US = re.compile(r"Euro|JDM|\bcc\b|\d{3,4}cc|\(\d+ ?PS\)|TDCi|\bTDI\b|diesel|Indonesia|Jakarta|Japan|Thailand|Malaysia|"
                    r"Philippines|India|China|Chinese|Sanming|Australia|\bUK\b|Taiwan|Korea|Brazil|Mexico|Russia|Europe|"
                    r"Germany|France|Italy|Spain|Netherlands|Poland|Norway|Sweden|Automatic \d|Manual \d|SIAM|Bangkok|"
                    r"Kuala|Manila|Tokyo|Beijing|Shanghai|Seoul|RHD|Argentina|Chile|Colombia|Peru|South Africa", re.I)

def wm_api(host, params):
    req = urllib.request.Request(f"https://{host}/w/api.php?" + urllib.parse.urlencode({"format": "json", **params}),
                                 headers=WIKI_HEADERS)
    for i in range(6):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * (i + 1))
    return {}

def commons_search(q):
    d = wm_api("commons.wikimedia.org", {
        "action": "query", "generator": "search", "gsrnamespace": 6, "gsrlimit": 30,
        "gsrsearch": q + " filetype:bitmap", "prop": "imageinfo|categories", "clshow": "!hidden", "cllimit": "max",
        "iiprop": "url|extmetadata|size", "iiurlwidth": 800,
        "iiextmetadatafilter": "Artist|LicenseShortName|ImageDescription"})
    return list(d.get("query", {}).get("pages", {}).values())

def strip_html(x):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x or "")).strip()

def photo_entry(ii, y, t, kind):
    m = ii.get("extmetadata", {})
    return {"img": ii["thumburl"], "page": ii["descriptionurl"], "y": y, "by": strip_html(m.get("Artist", {}).get("value"))[:60],
            "lic": m.get("LicenseShortName", {}).get("value", ""), "t": t[:120], "k": kind, "v": PHOTO_VERSION}

def word_rx(s):
    parts = [re.escape(x) for x in re.split(r"[^A-Za-z0-9]+", s) if x]
    return re.compile(r"(?<![a-z0-9])" + r"[\s\-_]?".join(parts) + r"(?![a-z0-9])", re.I) if parts else None

_MAKE_MODELS = {}

def make_models(make):
    """Every model name vPIC knows for this make."""
    mk = make.lower()
    if mk not in _MAKE_MODELS:
        try:
            res = http(f"https://vpic.nhtsa.dot.gov/api/vehicles/GetModelsForMake/{urllib.parse.quote(mk)}?format=json")
            _MAKE_MODELS[mk] = {r["Model_Name"].strip() for r in res.get("Results", [])}
        except Exception:
            _MAKE_MODELS[mk] = set()
    return _MAKE_MODELS[mk]

def other_models(make, model):
    """Longer model names from the same make that start with this model, e.g. Rogue Sport for Rogue,
    Accord Crosstour for Accord. A photo titled with one of those is a different vehicle."""
    base = model.lower()
    return [m for m in make_models(make) if m.lower().startswith(base + " ") and len(m) > len(model)]

def title_ok(t, make, model, allow_overseas):
    if PHOTO_BAD.search(t):
        return False
    if not allow_overseas and NON_US.search(t):
        return False
    for om in other_models(make, model):
        rx = word_rx(om)
        if rx and rx.search(t):
            return False
    return True

_SPLIT_MARKET = {}

def split_market(make, model):
    """True when Wikipedia keeps a separate North America article, e.g. Honda Odyssey, whose overseas
    namesake is a different vehicle. Those photos must show a US car."""
    k = f"{make}|{model}"
    if k not in _SPLIT_MARKET:
        mk = make if make.upper() in ("BMW", "GMC") else make.title()
        d = wm_api("en.wikipedia.org", {"action": "query", "titles": f"{mk} {model} (North America)", "redirects": 1})
        pages = list(d.get("query", {}).get("pages", {}).values())
        _SPLIT_MARKET[k] = (mk, bool(pages) and "missing" not in pages[0] and "invalid" not in pages[0])
        time.sleep(1)
    return _SPLIT_MARKET[k][1]

US_CAT = re.compile(r"in the United States|in (?:New York|California|Texas|Florida|Virginia|Maryland|Washington|"
                    r"Illinois|Michigan|Ohio|Pennsylvania|New Jersey|Massachusetts|Georgia|North Carolina|Arizona|"
                    r"Colorado|Oregon|Minnesota|Wisconsin|Tennessee|Indiana|Missouri|Connecticut)|North America", re.I)

DEBUG = bool(os.environ.get("PHOTO_DEBUG"))
BODY_CLASH = {"Sedan": r"wagon|tourer|touring|estate|avant|sportback|kombi|variant|hatch|coupe|convertible|cabrio",
              "SUV": r"pickup|pick-up|\bute\b|convertible", "Minivan": r"pickup|cargo van",
              "Coupe": r"sedan|saloon|wagon|estate|tourer", "Hatchback": r"sedan|saloon|wagon|estate",
              "Pickup": r"\bsuv\b|van\b", "Convertible": r"sedan|saloon|wagon"}

def accept_view(v, title):
    """(use now, view label, fallback tier or None). A whole car seen from the front wins.
    A front three quarter shot often scores as "side"; the file name saying front settles it."""
    top, pr = v
    close = pr.get("detail", 0) + pr.get("headlight", 0)
    if top == "front" and pr["front"] >= 0.4 and close < 0.25:
        return True, "front", None
    if top == "side" and pr["front"] > pr["rear"] and close < 0.25 and FRONT.search(title):
        return True, "front", None
    if top == "side":
        return False, "side", 0 if pr["front"] > pr["rear"] else 1
    if top == "rear":
        return False, "rear", 2
    return False, top, None

def find_photo(year, make, model, body=""):
    """Exterior photo of this make, model and year, front view whenever one exists. Order of preference:
    1. Commons file named with this model year right before the make or model, US version, then up to 2 years
       away, then overseas versions. Photo dates in titles never count as model years. Interior, rear and
       detail shots are rejected using the title, the file's categories and its description.
    2. The lead photo of the model's Wikipedia article (labeled: year may differ).
    Each pick is looked at by a small image model (view_check.py) and only a front view is accepted.
    If no front view exists anywhere, the best side or rear exterior is used rather than no photo."""
    checks = {"n": 0}
    fallback = []          # exterior shots that are not a front view, best first

    def judge(entry):
        """True to accept now. Saves non front exteriors as a fallback."""
        if not view_check.available():
            return True
        if checks["n"] >= 10:
            return False
        checks["n"] += 1
        v = view_check.view_of(entry["img"], WIKI_UA)
        time.sleep(1)
        if DEBUG:
            print("      view:", v and (v[0], {k: x for k, x in v[1].items() if x > .05}), entry["t"])
        if v is None:
            return False
        ok, label, tier = accept_view(v, entry["t"])
        entry["view"] = label
        if ok:
            return True
        if tier is not None:
            fallback.append((tier, entry))
        return False

    mk = make.replace("-Benz", "")
    md_rx = word_rx(model)
    if md_rx:
        lead = r"(?:%s|%s)" % (r"[\s\-_]?".join(map(re.escape, re.split(r"[^A-Za-z0-9]+", mk))),
                               r"[\s\-_]?".join(map(re.escape, re.split(r"[^A-Za-z0-9]+", model))))
        results = {}
        us_only = split_market(make, model)
        gen_rx = re.compile(r"[\s\-_]?".join(map(re.escape, re.split(r"[^A-Za-z0-9]+", model))) + r"\s*\(([^)]+)\)", re.I)
        ref_gen = None     # generation codes Commons files of the exact year are filed under, e.g. R52
        for allow in ((False,) if us_only else (False, True)):
            for y in (year, year - 1, year + 1, year - 2, year + 2):
                if y not in results:
                    results[y] = commons_search(f'"{y}" {make} {model}')
                    time.sleep(1)
                yr = re.compile(rf"(?<![\d\-.])(?:(?:19|20)\d\d\s*[\-–]\s*{y}|{y}(?:\s*[\-–]\s*(?:19|20)?\d\d)?)"
                                rf"(?![\d.])[\s_,]+(?:[A-Za-z\-]+[\s_]+)?{lead}", re.I)
                cands = []
                if ref_gen is None and y == year:
                    ref_gen = set()
                    for p in results[y]:
                        t0 = p["title"][5:]
                        if yr.search(t0) and md_rx.search(t0):
                            ref_gen |= {g.lower() for c in p.get("categories", []) for g in gen_rx.findall(c["title"])
                                        if not re.search(r"\d{4}|in |rear|interior", g, re.I)}
                    if DEBUG:
                        print("    generation of", year, ":", ref_gen or "unknown")
                for p in results[y]:
                    t = p["title"][5:].rsplit(".", 1)[0]
                    why = ("year" if not yr.search(t) else "model" if not md_rx.search(t)
                           else "title" if not title_ok(t, make, model, allow)
                           else "body" if body in BODY_CLASH and re.search(BODY_CLASH[body], t, re.I) else "")
                    if DEBUG:
                        print(f"    {y} {'abroad ok' if allow else 'us'} {why or 'pass'}: {t}")
                    if why:
                        continue
                    ii = p["imageinfo"][0]
                    if ii.get("width", 0) < ii.get("height", 1) * 1.15 or ii.get("width", 0) < 640:
                        continue
                    cats = " ".join(c["title"] for c in p.get("categories", []))
                    desc = strip_html(ii.get("extmetadata", {}).get("ImageDescription", {}).get("value"))[:400]
                    if VIEW_BAD.search(cats) or VIEW_BAD.search(desc):
                        continue
                    if not allow and (ABROAD.search(cats) or NON_US.search(desc)):
                        continue
                    if y != year and ref_gen:
                        gens = {g.lower() for g in gen_rx.findall(cats)}
                        if gens and not (gens & ref_gen):
                            if DEBUG: print("      other generation:", gens)
                            continue
                    if us_only and not (US_CUES.search(t) or US_CAT.search(cats) or US_CUES.search(desc)):
                        continue
                    lic = ii.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "")
                    if re.search(r"fair use|non.free", lic, re.I):
                        continue
                    sc = (5 * bool(FRONT.search(t) or FRONT.search(desc)) + 2 * bool(re.match(rf"\W*{y}", t))
                          + 2 * bool(US_CUES.search(t)) + 1.5 * bool(re.search(r"\b0?1\)?$", t))
                          - 2 * bool(re.search(r"\b0?2\)?$", t)) - len(t) / 60)
                    cands.append((sc, photo_entry(ii, y, t, "near" if y != year else "exact")))
                for sc, entry in sorted(cands, key=lambda x: -x[0])[:3]:
                    if judge(entry):
                        return entry
    alias = series_alias(make, model)
    if alias:
        got = find_photo(year, make, alias, body)
        if got:
            return got
    wiki = wiki_lead_photo(make, model)
    if wiki and judge(wiki):
        return wiki
    if fallback:
        return sorted(fallback, key=lambda x: x[0])[0][1]
    return wiki

def series_alias(make, model):
    """BMW and Mercedes VINs decode to model numbers (740i, 328xi, E350) that photos rarely use."""
    m = re.match(r"^(\d)\d\d", model)
    if make.upper() == "BMW" and m:
        return f"{m.group(1)} Series"
    m = re.match(r"^([A-Z]{1,3})\d{2,3}", model)
    if make.lower().startswith("mercedes") and m and "Class" not in model:
        return f"{m.group(1)}-Class"
    return None

def wiki_lead_photo(make, model):
    mk = make if make.upper() in ("BMW", "GMC") else make.title()
    first = f"{mk} {model} (North America)" if split_market(make, model) else None
    clean = re.split(r"\s*[/,(]", model)[0].strip()          # NQR/NRR, Ninety Eight (98), YB50QT, YB150T
    tries = [first, f"{mk} {model}", f"{mk} {clean}" if clean != model else None,
             f"{mk} {clean.split()[0]}" if " " in clean else None,
             {"isuzu": "Isuzu Elf", "hino": "Hino Ranger", "mitsubishi fuso": "Mitsubishi Fuso Canter",
              "ic bus": "IC Bus"}.get(make.lower())]
    for title in dict.fromkeys(t for t in tries if t):
        if not title:
            continue
        d = wm_api("en.wikipedia.org", {"action": "query", "titles": title, "redirects": 1,
                                        "prop": "pageimages", "piprop": "name", "pilicense": "free"})
        time.sleep(1)
        pages = list(d.get("query", {}).get("pages", {}).values())
        name = pages[0].get("pageimage") if pages and "missing" not in pages[0] else None
        if DEBUG: print("    wiki", title, "->", name)
        if not name or PHOTO_BAD.search(name):
            continue
        info = wm_api("commons.wikimedia.org", {"action": "query", "titles": "File:" + name, "prop": "imageinfo",
                                                "iiprop": "url|extmetadata|size", "iiurlwidth": 800,
                                                "iiextmetadatafilter": "Artist|LicenseShortName"})
        time.sleep(1)
        ip = list(info.get("query", {}).get("pages", {}).values())
        if not ip or "imageinfo" not in ip[0]:
            continue
        ii = ip[0]["imageinfo"][0]
        if ii.get("width", 0) < ii.get("height", 1):
            continue
        t = name.rsplit(".", 1)[0].replace("_", " ")
        m = re.match(r"\W*((?:19|20)\d\d)\b(?!-\d\d-)", t)
        return photo_entry(ii, int(m.group(1)) if m else None, t, "model")
    return None

def photo_still_good(hit, mk, md):
    return (hit.get("v") == PHOTO_VERSION and "img" in hit)

def photos_for(combos, cache):
    today = dt.date.today()
    budget = int(os.environ.get("PHOTO_BUDGET") or PHOTO_BUDGET)
    stop_at = time.time() + 60 * float(os.environ.get("PHOTO_MINUTES") or 80)   # leave time to save the run
    done = 0
    for y, mk, md, body in combos:
        k = f"{y}|{mk}|{md}"
        hit = cache.get(k)
        if hit and photo_still_good(hit, mk, md):
            continue
        if hit and hit.get("v") == 4 and "img" in hit and view_check.available() and time.time() < stop_at:
            # last version's pick: look at it again with the stricter rule before searching from scratch
            v = view_check.view_of(hit["img"], WIKI_UA)
            time.sleep(0.5)
            if v:
                ok, label, tier = accept_view(v, hit.get("t", ""))
                if ok or (tier == 0 and hit.get("view") == "side"):
                    hit.update(v=PHOTO_VERSION, view=label)
                    continue
        if hit and hit.get("v") == PHOTO_VERSION and "none" in hit \
                and (today - dt.date.fromisoformat(hit["none"])).days < PHOTO_RETRY_DAYS:
            continue
        if done >= budget or time.time() > stop_at:
            break
        done += 1
        try:
            ph = find_photo(y, mk, md, body)
        except Exception as e:
            print("  photo lookup failed", k, e)
            continue
        cache[k] = ph if ph else {"none": today.isoformat(), "v": PHOTO_VERSION}
        if ph and view_check.available() and not ph.get("view"):
            ph["view"] = "unchecked"
    if done:
        found = sum(1 for y, mk, md, _ in combos if cache.get(f"{y}|{mk}|{md}", {}).get("v") == PHOTO_VERSION
                    and "img" in cache[f"{y}|{mk}|{md}"])
        print(f"photo lookups this run: {done}, models with a checked photo: {found}/{len(combos)}")

# ---------- formatting ----------

BODY = {"Sport Utility Vehicle (SUV)/Multipurpose Vehicle (MPV)": "SUV", "Crossover Utility Vehicle (CUV)": "SUV",
        "Sedan/Saloon": "Sedan", "Cargo Van": "Van", "Convertible/Cabriolet": "Convertible",
        "Hatchback/Liftback/Notchback": "Hatchback", "Sport Utility Truck (SUT)": "Pickup"}
DRIVE = {"AWD/All-Wheel Drive": "AWD", "4WD/4-Wheel Drive/4x4": "4WD", "FWD/Front-Wheel Drive": "FWD",
         "RWD/Rear-Wheel Drive": "RWD", "4x2": "2WD", "4x4": "4WD"}

def body_short(b):
    b = b.replace("[", "(").replace("]", ")")
    if b in BODY: return BODY[b]
    if b in ("Minivan", "Coupe", "Wagon", "Pickup"): return b
    if "Van" in b: return "Van"
    if any(w in b for w in ("Truck", "Incomplete", "Bus")): return "Truck"
    return b or ""

def engine(d):
    parts = []
    try:
        if d.get("DisplacementL"): parts.append(f'{float(d["DisplacementL"]):.1f}L')
    except ValueError:
        pass
    if d.get("EngineCylinders"): parts.append(d["EngineCylinders"] + "cyl")
    if d.get("Turbo") == "Yes": parts.append("Turbo")
    if d.get("FuelTypePrimary") and d["FuelTypePrimary"] != "Gasoline": parts.append(d["FuelTypePrimary"])
    el = d.get("ElectrificationLevel", "")
    if "Strong HEV" in el: parts.append("Hybrid")
    elif "PHEV" in el: parts.append("Plug in hybrid")
    elif "BEV" in el and "Electric" not in parts: parts.append("Electric")
    return " ".join(parts)

def trans(d):
    t = d.get("TransmissionStyle", "")
    t = re.sub(r"\s*\(.*?\)", "", t).replace("Continuously Variable", "CVT").replace("Electronic CVT", "eCVT")
    sp = d.get("TransmissionSpeeds", "")
    return f"{sp} speed {t.lower()}".strip() if sp and t else t

def hp(d):
    try:
        return int(float(d.get("EngineHP") or 0)) or None
    except ValueError:
        return None

def tidy(s):
    s = s.title() if s and s.isupper() else s
    return re.sub(r"\b(Llc|Inc|Na|Fcu|Usa|Bmw|Vw|Gm|Cps|Td|Hvt|Esl|Teg|Gfa|Jsac|Ccap|Fin|Svcs)\b",
                  lambda m: m.group(0).upper(), s or "")

def plant(d):
    c = d.get("PlantCountry", "")
    c = re.sub(r"\s*\(.*?\)", "", c).title().replace("Of", "of")
    city = d.get("PlantCity", "").title()
    return ", ".join(x for x in (city, c) if x)

# ---------- build ----------

def make_name(mk):
    return mk if mk in ("BMW", "GMC", "KIA", "RAM", "MINI") else mk.title()

# ---------- typical lien balances (scripts/balances.py) ----------
BAL_ELEC = re.compile(r"HYBR|PHEV|PLUGIN|ENERGI|4XE|BEV|ELECTRIC|LIGHTNING|ETRON|EV$")

def sec_match(d, makes, min_n):
    """Stats for this car's make, model and year in SEC loan data (make -> year -> compact model -> stats), matched
    the way the NHTSA matcher works: no sibling models, hybrid names only for hybrids, series like 1500 break ties.
    None when nothing matches or the match has fewer than min_n loans."""
    if not makes or not d.get("Make") or not d.get("Model") or not d.get("ModelYear", "").isdigit():
        return None
    C = balances.compact
    mk = C(d["Make"])
    models = {}
    for m, years in makes.items():               # some lenders cut makes to 8 letters: CHEVROLE, MERCEDES
        if m == mk or (len(m) >= 4 and mk.startswith(m)) or (len(mk) >= 4 and m.startswith(mk)):
            for cm, st in years.get(d["ModelYear"], {}).items():
                if cm not in models or st["n"] > models[cm]["n"]:
                    models[cm] = st
    if not models:
        return None
    elec = car_kind(d) != "ICE"
    sibs = {C(x) for x in make_models(d["Make"])}
    want = [C(t) for t in nm_tokens(f'{d.get("Series", "")} {d.get("Trim", "")}', True)]
    probes = [p for step in name_probes(d) for p in step] + [re.sub(r"-?CLASS$", "", d["Model"], flags=re.I)]
    for probe in probes:
        pc, best = C(probe), None
        if len(pc) < 2:
            continue
        for cm, st in models.items():
            rest = cm[len(pc):]
            if not cm.startswith(pc) or (rest and any(len(sb) > len(pc) and cm.startswith(sb) for sb in sibs if sb.startswith(pc))):
                continue                               # Rogue Sport is not a Rogue
            marked = bool(BAL_ELEC.search(rest)) if rest else False
            if marked and not elec:
                continue                               # hybrid loans are not gas car loans
            score = (marked == elec, rest == "", any(w.startswith(rest) for w in want if rest), st["n"])
            if best is None or score > best[0]:
                best = (score, st)
        if best:
            return best[1] if best[1]["n"] >= min_n else None   # matched, but too few loans to say anything
    return None

def balance_for(lien, d, bs, min_n=5):
    """What public loans from this lien's lender on the same make, model and year still owe (SEC loan data).
    Never this car's payoff. None when the lender files nothing public or too few loans match."""
    fid = balances.family_of(lien)
    st = fid and bs and sec_match(d, bs.get("stats", {}).get(fid, {}), min_n)
    if not st:
        return None
    out = {k: st[k] for k in ("n", "p25", "p50", "p75", "pay", "left", "name") if st.get(k) is not None}
    if st.get("ny"):
        out["ny"] = st["ny"]
    return {**out, "fam": balances.FAMILIES[fid][0], "asOf": bs.get("asOf", "")}

def value_for(d, vs, min_n=10):
    """Book value: what lenders' pricing guides (NADA, Kelley Blue Book) said used cars of this make, model and year
    were worth when financed in the last 12 months. Cars dealers sold, at their own miles and condition, all trims."""
    st = vs and sec_match(d, vs.get("stats", {}), min_n)
    if not st:
        return None
    return {k: st[k] for k in ("n", "p25", "p50", "p75", "from", "to", "name")}

def build_car(r, vc, mc, pc, nc, matched, hc, bs=None, vs=None):
    v = r["vin"]
    car = {"n": r["n"], "listYear": r["year"], "listMake": r["make"], "plate": f'{r["plate"]} {r["st"]}'.strip(),
           "vin": v, "lien": tidy(r["lien"]), "flags": [], "history": history.card(v, hc, vin_ok(v))}
    if not vin_ok(v):
        car["flags"].append("VIN not listed by the city, no decode possible" if v == "VIN BLOCKED"
                            else "VIN fails its check digit, likely a typo on the city list")
        return car
    d = vc.get(v) or {}
    mk = d.get("Make", "")
    year = int(d["ModelYear"]) if d.get("ModelYear", "").isdigit() else r["year"]
    car.update(year=year, make=make_name(mk), model=d.get("Model", ""),
               trim=" ".join(x for x in [d.get("Trim", ""), d.get("Series", "")] if x),
               body=body_short(d.get("BodyClass", "")), engine=engine(d), hp=hp(d),
               drive=DRIVE.get(d.get("DriveType", ""), d.get("DriveType", "")), trans=trans(d),
               seats=d.get("Seats", ""), plant=plant(d),
               features=[lab for f, lab in FEATURES if d.get(f) == "Standard"])
    if d.get("ModelYear", "").isdigit() and int(d["ModelYear"]) != r["year"]:
        car["flags"].append(f'City list says {r["year"]}, VIN says {d["ModelYear"]}')
    car["val"] = value_for(d, vs)
    if r["lien"].strip():
        car["bal"] = balance_for(r["lien"], d, bs)
    if mk and d.get("Model") and d.get("ModelYear"):
        names = matched.get(v, [])
        k = stats_key(d, names)
        s = mc.get(k)
        car["sk"] = k
        if names and k != f'{mk}|{d["Model"]}|{d["ModelYear"]}':
            car["nhtsaAs"] = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
        # NHTSA has no model by this name that year: zero counts would only mean nothing was looked up
        if s and (s["c"] or s["rc"] or s.get("nhtsa") != []):
            car.update(recalls=s["rc"], complaints=s["c"], crashFire=f'{s["crash"]}/{s["fire"]}', topComplaints=s["top"])
        st = nc.get(k)
        if st and st.get("stars") and st["stars"].isdigit():
            car["stars"] = int(st["stars"]); car["starsFor"] = st["desc"]
        ph = pc.get(f'{year}|{car["make"]}|{car["model"]}')
        if ph and "img" in ph:
            car["photo"] = {k: ph[k] for k in ("img", "page", "y", "by", "lic", "k", "view") if k in ph}
    car = {k: v for k, v in car.items() if v not in ("", None, [])}
    car.setdefault("lien", ""); car.setdefault("flags", [])
    return car

# ---------- New York records and sale prices ----------

SCAN = ("mi", "miAt", "color", "hire", "fail", "odd")      # small enough for every row on the list

def log_car(d, r):
    """The parts of a car the sale log compares."""
    return {"y": int(d["ModelYear"]) if d.get("ModelYear", "").isdigit() else r["year"], "mk": make_name(d["Make"]) if d.get("Make") else "",
            "md": d.get("Model", ""), "tr": d.get("Trim", ""), "body": body_short(d.get("BodyClass", ""))}

def ny_records(shown, auctions, vc, today):
    """Real odometers, colors, who already got the car back, what cars sold for. Adds to the cars in auctions and
    writes data/cars.json and data/sold.json."""
    ny, log = load(NY_CACHE, {}), load(SALES_LOG, {})
    rows = {(x["id"], r["n"]): r for x in shown for r in x["rows"]}
    nydata.refresh([(r["vin"], r["plate"], r["st"]) for r in rows.values()], ny, today)
    plates = {(r["plate"], r["st"]) for r in rows.values() if nydata.PLATE_RX.match(r["plate"] or "") and r["st"]} | sold.open_plates(log, today)
    try:
        cs = nydata.cases(sorted(plates))
    except Exception as e:
        print(f"  Scofftow file not reached ({e}), saved outcomes kept"); cs = {}
    recs = {}
    for x in sorted(shown, key=lambda x: x["date"]):
        for r in x["rows"]:
            case = nydata.case_for(cs.get((r["plate"], r["st"])), x["date"])
            old = next((k for k, e in log.items() if e["vin"] == r["vin"] and any(l[2] == x["id"] for l in e["lists"])), None) if not case else None
            f = nydata.facts(r["vin"], r["plate"], r["st"], r["make"], ny) if vin_ok(r["vin"]) else {}
            recs[x["id"], r["n"]] = f
            if old or not vin_ok(r["vin"]):
                continue
            tmp = f'{r["vin"]}|{x["id"]}'                    # logged before its case was on file
            if case and tmp in log:
                was = log.pop(tmp)
                log.setdefault(case["id"], was)
            sold.listed(log, x, r, {**log_car(vc.get(r["vin"]) or {}, r), "mi": f.get("mi")}, case)
    for (p, st), mine in cs.items():
        by = {c["id"]: c for c in mine}
        for k in by.keys() & log.keys():
            sold.settle(log[k], by[k])
    done, by_vin = sold.sales(log), {}
    for k, e in log.items():
        by_vin.setdefault(e["vin"], []).append((k, e))
    cars = {}
    for a in auctions:
        for c in a["cars"]:
            r, f = rows[a["id"], c["n"]], recs[a["id"], c["n"]]
            c.update({k: f[k] for k in SCAN if k in f})
            mine = next(((k, e) for k, e in by_vin.get(c["vin"], []) if any(l[2] == a["id"] for l in e["lists"])), None)
            ends = {}
            if mine:
                k, e = mine
                if e.get("tow"):
                    c["tow"] = e["tow"]
                here, final = a["date"], e.get("at")
                if final and final[2] == a["id"] and here < today.isoformat():
                    c["sold"] = e.get("amt", 0)                          # 0: sold, price not posted yet
                elif final and e.get("amt") and final[2] != a["id"]:
                    c["later" if final[0] > here else "before"] = [final[0], final[1], e["amt"]]
                elif e.get("st") in sold.GONE:
                    c["gone"] = [sold.GONE[e["st"]], e.get("paid", "")]
                elif e.get("st") in sold.BAD:
                    c["flags"].append(f'City file marks this car: {e["st"]}')
            past = sorted({tuple(l[:2]) for _, e in by_vin.get(c["vin"], []) for l in e["lists"] if l[2] != a["id"] and l[0] < a["date"]})
            if past:
                ends["lists"] = past
                c["again"] = len(past)
            est = sold.estimate({**log_car(vc.get(r["vin"]) or {}, r), "mi": f.get("mi"), "lien": bool(c.get("lien")), "vin": c["vin"]}, done, today,
                                mine and mine[0])
            if est:
                c["est"] = est["q"]
                ends["cmp"] = est["ids"]
            full = {**{k: v for k, v in f.items() if k not in SCAN}, **ends}
            if full:
                cars[f'{a["id"]}-{c["n"]}'] = full
    lean = lambda o: json.dumps(o, separators=(",", ":"))
    CARS_OUT.write_text(lean(cars))
    SOLD_OUT.write_text(lean({"updated": today.isoformat(), "rows": sold.public(done)}))
    NY_CACHE.write_text(json.dumps(ny, separators=(",", ":"), sort_keys=True))
    SALES_LOG.write_text(json.dumps(log, separators=(",", ":"), sort_keys=True))
    n = sum(1 for a in auctions for c in a["cars"])
    print(f'{len(done)} sale prices on file, {sum(1 for a in auctions for c in a["cars"] if c.get("mi"))} of {n} lots with a real odometer, '
          f'{sum(1 for a in auctions for c in a["cars"] if c.get("est"))} with similar sales')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--pdf"); ap.add_argument("--id")
    ap.add_argument("--no-photos", action="store_true")
    ap.add_argument("--no-history", action="store_true")
    ap.add_argument("--photo-test", help='comma list like "2011|Volvo|XC90,2025|Nissan|Rogue"')
    ap.add_argument("--names-check", action="store_true")
    a = ap.parse_args()
    if a.names_check:
        vc, nn, out = load(VIN_CACHE, {}), load(NAMES_CACHE, {}), {}
        for x in load(RAW, {}).values():
            for r in x["rows"]:
                d = vc.get(r["vin"])
                if d and d.get("Make") and d.get("Model") and d.get("ModelYear", "").isdigit():
                    k = stats_key(d, match_names(d, nhtsa_models(d["Make"], d["ModelYear"], nn) or []))
                    if k.count("|") > 2:
                        out[k] = " / ".join(d.get(f, "") for f in ("Trim", "Series", "BodyClass", "BodyCabType"))
        for k in sorted(out):
            print(k, "  <-", out[k])
        print(len(out), "groups differ,", sum(k.endswith("|none") for k in out), "with no NHTSA name")
        return
    if a.photo_test:
        for item in a.photo_test.split(","):
            parts = item.strip().split("|")
            print(item, "->", json.dumps(find_photo(int(parts[0]), parts[1], parts[2], parts[3] if len(parts) > 3 else "")))
        return

    raw = load(RAW, {})
    vc, mc = load(VIN_CACHE, {}), load(MODEL_CACHE, {})
    pc, nc, nn = load(PHOTO_CACHE, {}), load(NCAP_CACHE, {}), load(NAMES_CACHE, {})
    hc, bs, vs = load(HIST_CACHE, {}), load(BAL_STATS, {}), load(VAL_STATS, {})
    detail = load(MODELS_OUT, {})
    today = dt.date.today()
    cutoff = (today - dt.timedelta(days=KEEP_PAST_DAYS)).isoformat()

    sources = [(a.id, None, None)] if a.pdf else list_pdfs()
    print(f"{len(sources)} auction PDFs on the city page")
    for aid, url, link_date in sources:
        if link_date and link_date < cutoff:          # never judge by the file name, its year can be a typo
            continue
        try:
            blob = Path(a.pdf).read_bytes() if a.pdf else http(url, binary=True)
        except Exception as e:
            print(f"  {aid}: download failed, keeping previous data ({e})")
            continue
        h = hashlib.sha256(blob).hexdigest()[:16]
        if aid in raw and raw[aid].get("hash") == h and not a.force:
            continue
        try:
            rows, meta = parse_pdf(blob)
        except Exception as e:
            print(f"  {aid}: could not read PDF ({e})")
            continue
        if not rows:
            print(f"  {aid}: no vehicle rows found, skipped")
            continue
        raw[aid] = {"id": aid, "borough": borough_of(aid), "date": sale_date(aid, meta.get("date"), link_date, today.isoformat()),
                    "time": meta.get("time", ""), "location": meta.get("location", ""), "pdf": url or "",
                    "hash": h, "fetched": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "rows": rows}
        print(f"  {aid}: {len(rows)} lots, {sum(1 for r in rows if not vin_ok(r['vin']))} without a valid VIN, {meta}")

    raw = {k: x for k, x in raw.items() if (x.get("date") or "9999") >= cutoff}
    for x in raw.values():
        x["borough"] = borough_of(x["id"])
    shown = drop_twins(raw.values())
    order = sorted(shown, key=lambda x: (x["borough"] != "Bronx", x["date"] < today.isoformat(), x["date"]))
    decode_vins([r["vin"] for x in order for r in x["rows"]], vc)

    combos, stats, matched = [], {}, {}
    for x in order:
        for r in x["rows"]:
            d = vc.get(r["vin"])
            if d and d.get("Make") and d.get("Model") and d.get("ModelYear", "").isdigit():
                names = match_names(d, nhtsa_models(d["Make"], d["ModelYear"], nn) or [])
                matched[r["vin"]] = names
                b, dr = body_short(d.get("BodyClass", "")), DRIVE.get(d.get("DriveType", ""), "")
                stats.setdefault(stats_key(d, names), (d, names, b, dr))
                combos.append((int(d["ModelYear"]), make_name(d["Make"]), d["Model"], b))
    with ThreadPoolExecutor(5) as pool:                     # NHTSA takes about 3 seconds a model, most of it waiting
        list(pool.map(lambda x: model_stats(x[0], x[1], mc, detail), stats.values()))
    for d, names, b, dr in stats.values():
        ncap(d, names, b, dr, nc)
    print(f"{len(stats)} model groups, {sum(1 for x in stats.values() if not x[1])} with no NHTSA model name")
    if not a.no_history:
        # past listings of each exact VIN, soonest upcoming sale first, Bronx first on a shared day
        up = sorted((x for x in shown if x["date"] >= today.isoformat()),
                    key=lambda x: (x["date"], x["borough"] != "Bronx"))
        cars = [(r["vin"], vc.get(r["vin"], {}).get("Make", ""), vc.get(r["vin"], {}).get("Model", ""))
                for x in up for r in x["rows"] if vin_ok(r["vin"])]
        try:
            history.research(list(dict.fromkeys(cars)), hc, minutes=float(os.environ.get("HISTORY_MINUTES") or 20))
        except Exception as e:                        # history must never cost an auction update
            print("history research stopped:", e)
    if not a.no_photos:
        photos_for(list(dict.fromkeys(combos)), pc)

    auctions = []
    for x in sorted(shown, key=lambda x: (x["date"], x["borough"], x["id"])):
        meta = {k: v for k, v in x.items() if k not in ("rows", "hash")}
        auctions.append({**meta, "cars": [build_car(r, vc, mc, pc, nc, matched, hc, bs, vs) for r in x["rows"]]})
    seen = {}
    for x in auctions:
        for c in x["cars"]:
            if vin_ok(c["vin"]):
                seen.setdefault(c["vin"], []).append((x["date"], x["borough"], c["n"], x["id"]))
    for x in auctions:
        for c in x["cars"]:
            other = [o for o in seen.get(c["vin"], []) if o[3] != x["id"]]
            if other:
                c["flags"].append("Also on " + ", ".join(
                    f'{dt.date.fromisoformat(d).strftime("%-m/%-d")} {b} lot {n}' for d, b, n, _ in other))

    try:                                              # extras must never cost an auction update
        ny_records(shown, auctions, vc, today)
    except Exception as e:
        traceback.print_exc(); print("New York records stopped:", e)
    places = load(PLACES, {})
    weather.add(auctions, places)

    DATA.mkdir(exist_ok=True)
    def dump(p, obj): p.write_text(json.dumps(obj, separators=(",", ":"), sort_keys=p != OUT))
    dump(OUT, {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "auctions": auctions})
    dump(RAW, raw); dump(VIN_CACHE, vc); dump(MODEL_CACHE, mc); dump(PHOTO_CACHE, pc); dump(NCAP_CACHE, nc); dump(NAMES_CACHE, nn)
    dump(HIST_CACHE, hc); dump(PLACES, places)
    dump(MODELS_OUT, {k: detail[k] for k in stats if k in detail})
    try:                                              # calendar files must never cost an auction update
        calfeed.write(auctions, DATA / "cal")
    except Exception as e:
        print("calendar files not written:", e)
    print(f"wrote {len(auctions)} auctions, {sum(len(x['cars']) for x in auctions)} lots")

if __name__ == "__main__":
    sys.exit(main())
