"""Public New York records for the exact car, by VIN and plate. Free open data, no key, no account.

Sources (Socrata open data APIs):
  data.ny.gov          vezn-fmmk  State inspections by VIN: date, odometer, pass or fail, check engine computer test
  data.ny.gov          s2dd-yksa  State registration transactions by VIN, last two years
  data.ny.gov          w4pv-hbkt  Current state registrations by VIN: color
  data.cityofnewyork.us qmh3-uvgq Finance Scofftow cases by plate: tow date, paid by the owner or not, auction amount
  data.cityofnewyork.us pvqr-7yc4, 9mwx-gamw  Parking tickets issued, this and last fiscal year: color, make
  data.cityofnewyork.us nc67-uf89 Open parking and camera violations: speed and red light camera counts

Only facts about the car are kept. Owner debt, addresses, towns and ticket locations are never stored.
A failed request keeps what was found before and never reads as "nothing found".
"""
import datetime as dt, json, re, time, urllib.error, urllib.parse, urllib.request

NY = "https://data.ny.gov/resource/"
CITY = "https://data.cityofnewyork.us/resource/"
UA = "NYCAuctionScout/1.0 (https://github.com/AltecBX/NYC-Auction-Scout)"
TTL = 5                                   # days before a car is looked up again
VIN_RX = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
PLATE_RX = re.compile(r"^[A-Z0-9]{1,9}$")

def soda(url, where, tries=4, **kw):
    q = {"$where": where, "$limit": 50000, **{"$" + k: v for k, v in kw.items()}}
    req = urllib.request.Request(url + ".json?" + urllib.parse.urlencode(q), headers={"User-Agent": UA})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=100) as r:
                return json.load(r)
        except Exception as e:
            err = e
            if i + 1 < tries:
                time.sleep(4 * (i + 1))
    raise err

def chunks(xs, n):
    xs = list(xs)
    for i in range(0, len(xs), n):
        yield xs[i:i + n]

def inlist(field, vals):
    return f"{field} in ({','.join(chr(39) + v + chr(39) for v in vals)})"

def day(s):
    """2026-06-02T00:00:00.000 or 06/02/2026 as 2026-06-02."""
    s = (s or "")[:10]
    m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", s)
    return f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else s if re.fullmatch(r"\d{4}-\d\d-\d\d", s) else ""

# ---------- colors ----------
COLORS = [("Black", "BLACK BLK BK BLAC BLCK"), ("White", "WHITE WH WHT WHI WT WHIT"), ("Gray", "GRAY GREY GY GRY GR/ GRA DKGY LTGY GRAPH CHAR"),
          ("Silver", "SILVER SILVE SIL SL SLV SILV SLVR"), ("Blue", "BLUE BL BLU DKBL LTBL NAVY DBL LBL"), ("Red", "RED RD DKRD"),
          ("Maroon", "MAROON MAROO MR MAR BURGUNDY BURG BURGU"), ("Green", "GREEN GN GRN DKGN LTGN GREE"), ("Brown", "BROWN BR BRN BROW BRO"),
          ("Tan", "TAN TN BEIGE BGE BEIG"), ("Gold", "GOLD GL GLD GD"), ("Orange", "ORANGE OR ORG ORANG OG"), ("Yellow", "YELLOW YW YEL YELLO YE YLW"),
          ("Purple", "PURPLE PURPL PR PUR")]
COLOR = {code: name for name, codes in COLORS for code in codes.split()}
def color_name(s):
    return COLOR.get(re.sub(r"[^A-Z/]", "", (s or "").upper()))

def same_make(a, b):
    """Ticket and list makes are typed by hand: NISSA and NISSAN, ME/BE and MERCEDES."""
    a, b = (re.sub(r"[^A-Z]", "", (x or "").upper()) for x in (a, b))
    alias = {"MEBE": "MERCEDES", "MERZ": "MERCEDES", "VOLKS": "VOLKSWAGEN", "VW": "VOLKSWAGEN", "INFIN": "INFINITI", "CHEV": "CHEVROLET",
             "TOYT": "TOYOTA", "LANDR": "LANDROVER", "ROVER": "LANDROVER", "LNDR": "LANDROVER"}
    a, b = alias.get(a, a), alias.get(b, b)
    return len(a) >= 3 and len(b) >= 3 and a[:3] == b[:3]

# ---------- lookups ----------
def inspections(vins):
    """{vin: [[date, miles or 0, PASS/FAIL, computer test, registration class], ...]} oldest first."""
    out = {v: [] for v in vins}
    for ch in chunks(vins, 40):
        for r in soda(NY + "vezn-fmmk", inlist("vin", ch),
                      select="vin,inspection_date,odometer_reading,safety_inspection_result,on_board_diagnostic_check,registration_class"):
            try:
                mi = int(float(r.get("odometer_reading") or 0))
            except ValueError:
                mi = 0
            obd = r.get("on_board_diagnostic_check") or ""
            row = [day(r.get("inspection_date")), mi, r.get("safety_inspection_result") or "",
                   obd if obd in ("PASS", "FAIL") else "", r.get("registration_class") or ""]
            if row[0] and row not in out[r["vin"]]:
                out[r["vin"]].append(row)
    for v in out:
        out[v].sort(key=lambda x: (x[0], x[1], x[3] != "FAIL"))
    return out

def registrations(vins):
    """{vin: {"new": last date it was registered as a new registration, "cls": [classes], "org": True when a business}}"""
    out = {v: {} for v in vins}
    for ch in chunks(vins, 40):
        for r in soda(NY + "s2dd-yksa", inlist("vehicle_identification_number", ch),
                      select="vehicle_identification_number,transaction,registrant,registration_class,effective_date"):
            o = out[r["vehicle_identification_number"]]
            d, cls = day(r.get("effective_date")), r.get("registration_class") or ""
            if cls and cls not in o.setdefault("cls", []):
                o["cls"].append(cls)
            if r.get("transaction") == "ORIGINAL" and cls != "INTRANSIT PERMIT" and d > o.get("new", ""):
                o["new"] = d
                o["org"] = "ORGANIZATION" in (r.get("registrant") or "")
    for ch in chunks(vins, 80):
        for r in soda(NY + "w4pv-hbkt", inlist("vin", ch), select="vin,color"):
            if color_name(r.get("color")):
                out[r["vin"]]["color"] = color_name(r["color"])
    return out

SPEED, REDL = "PHOTO SCHOOL ZN SPEED VIOLATION", "FAILURE TO STOP AT RED LIGHT"

def tickets(plates, today):
    """{(plate, state): {"tc": [[color, make, times]], "speed": n, "red": n}}, camera counts for the last two years."""
    out = {p: {"tc": []} for p in plates}
    since = {today.year - i for i in range(3)}
    for ch in chunks(sorted({p for p, _ in plates}), 80):
        for ds in ("pvqr-7yc4", "9mwx-gamw"):
            for r in soda(CITY + ds, inlist("plate_id", ch), select="plate_id,registration_state,vehicle_color,vehicle_make,count(*) as n",
                          group="plate_id,registration_state,vehicle_color,vehicle_make"):
                k = (r["plate_id"], r.get("registration_state"))
                if k in out and color_name(r.get("vehicle_color")):
                    out[k]["tc"].append([color_name(r["vehicle_color"]), r.get("vehicle_make") or "", int(r["n"])])
        for r in soda(CITY + "nc67-uf89", inlist("plate", ch) + f" AND violation in ('{SPEED}','{REDL}')",
                      select="plate,state,violation,issue_date"):
            k, d = (r["plate"], r.get("state")), day(r.get("issue_date"))
            if k in out and d and int(d[:4]) in since and d >= (today - dt.timedelta(days=730)).isoformat():
                f = "speed" if r["violation"] == SPEED else "red"
                out[k][f] = out[k].get(f, 0) + 1
    return out

def cases(plates, since="2025-06-01"):
    """{(plate, state): [case, ...]} from the Scofftow file, newest boot first. Owner debt is not kept."""
    out = {p: [] for p in plates}
    for ch in chunks(sorted({p for p, _ in plates}), 150):
        for r in soda(CITY + "qmh3-uvgq", inlist("plate", ch) + f" AND boot_date > '{since}'",
                      select="case_number,case_status,plate,state,boot_date,tow_date,redemption_date,auctioned_y_n,auction_date,auction_amount"):
            k = (r["plate"], r.get("state"))
            if k not in out:
                continue
            try:
                amt = round(float(r.get("auction_amount") or 0))
            except ValueError:
                amt = 0
            out[k].append({"id": r["case_number"], "st": r.get("case_status") or "", "boot": day(r.get("boot_date")), "tow": day(r.get("tow_date")),
                           "paid": day(r.get("redemption_date")), "adate": day(r.get("auction_date")) if r.get("auctioned_y_n") == "Y" else "", "amt": amt})
    for v in out.values():
        v.sort(key=lambda c: (c["boot"], c["id"]), reverse=True)
    return out

def case_for(cs, sale_date):
    """The case that put this plate on a list: the newest one booted before the sale."""
    return next((c for c in cs or [] if c["boot"] and c["boot"] <= sale_date), None)

# ---------- cache ----------
def refresh(cars, cache, today=None, log=print):
    """Look up every car not checked in the last TTL days. cars: [(vin, plate, state)]. Each source stands alone."""
    today = today or dt.date.today()
    fresh = lambda e: e and (today - dt.date.fromisoformat(e["at"])).days < TTL
    vins = [v for v in dict.fromkeys(c[0] for c in cars) if VIN_RX.match(v)]
    plates = [p for p in dict.fromkeys((c[1], c[2]) for c in cars) if PLATE_RX.match(p[0] or "") and p[1]]
    for name, keys, fn, enc in (("insp", vins, inspections, lambda k: k), ("reg", vins, registrations, lambda k: k),
                                ("tix", plates, lambda ks: tickets(ks, today), "|".join)):
        box = cache.setdefault(name, {})
        need = [k for k in keys if not fresh(box.get(enc(k)))]
        done = 0
        try:
            for ch in chunks(need, 240):                     # save as it goes, so one failure loses little
                for k, v in fn(ch).items():
                    box[enc(k)] = {"at": today.isoformat(), "v": v}
                done += len(ch)
        except Exception as e:
            log(f"  {name}: stopped after {done} of {len(need)} ({e}), earlier results kept")
        keep = {enc(k) for k in keys}
        for k in [k for k in box if k not in keep]:
            del box[k]
        log(f"  {name}: {len(need)} looked up, {sum(1 for k in keep if (box.get(k) or {}).get('v'))} of {len(keep)} with an answer")
    return cache

def facts(vin, plate, st, make, cache):
    """What the card and the report show for one car, {} when nothing was found. None values are left out."""
    out = {}
    ins = ((cache.get("insp") or {}).get(vin) or {}).get("v") or []
    reg = ((cache.get("reg") or {}).get(vin) or {}).get("v") or {}
    tix = ((cache.get("tix") or {}).get(f"{plate}|{st}") or {}).get("v") or {}
    if ins:
        out["insp"] = [r[:4] for r in ins]
        good = [r for r in ins if r[1] > 0]
        if good:
            out["mi"], out["miAt"] = good[-1][1], good[-1][0]
            if any(b[1] < a[1] - 1000 for a, b in zip(good, good[1:])):
                out["odd"] = 1                              # a later reading is lower: typed wrong, new cluster or rolled back
        last = [r for r in ins if r[0] == ins[-1][0]]
        if last[-1][3] == "FAIL" or last[-1][2] == "FAIL":
            out["fail"] = 1
    cls = {r[4] for r in ins} | set(reg.get("cls") or [])
    if any("TAXI" in c or "OMNIBUS" in c or "LIVERY" in c for c in cls):
        out["hire"] = max([r[0] for r in ins if re.search("TAXI|OMNIBUS|LIVERY", r[4])] or [""]) or "1"
    if reg.get("new"):
        out["reg"] = reg["new"]
        if reg.get("org"):
            out["org"] = 1
    votes = {}
    for col, mk, n in tix.get("tc") or []:
        if same_make(mk, make):                              # plates move between cars: count this make only
            votes[col] = votes.get(col, 0) + n
    col = reg.get("color") or (max(votes, key=votes.get) if votes else None)
    if col:
        out["color"] = col
    for f in ("speed", "red"):
        if tix.get(f):
            out[f] = tix[f]
    return out
