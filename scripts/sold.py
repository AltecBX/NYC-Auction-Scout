"""What cars really sold for at these auctions, and what similar cars suggest for the next one.

The Finance Department's Scofftow file (scripts/nydata.py) carries the gross amount of every sale by plate, posted about
a week after the sale. This module keeps a log of every car the site has listed, data/sales_log.json, fills in how each
one ended, and picks the 20 most similar sold cars for every upcoming lot.

Forward test in Dec 2026 on 1,425 sales, each priced only from sales before it: the middle half of the 20 most similar
cars held the real price 52% of the time (25% under, 24% over), and the middle one was off by 1.5 times at the median.
It is a guide to what bidders paid, not a promise. Rerun that test before changing far() or N.
"""
import datetime as dt, math

N = 20
FAR = 6.0            # past this distance the closest cars are not similar enough to say anything
GONE = {"Redeemed": "paid", "Zero Released": "released", "NJS Released": "released", "Runaway": "released", "Booted in Error": "released",
        "Towed in Error": "released", "Vehicle Not Towed": "released", "Paid in the Field": "paid", "Plate in Error": "released"}
BAD = {"Stolen Vehicle", "Used in Crime", "C-VIN / P-VIN Mismatch", "Salvage History", "Salvage and Total Loss", "Total Loss",
       "Salvage/Total Loss/Export", "Export History", "Salvage and Export", "Stolen From Marshal's Custody"}

def listed(log, sale, row, car, case):
    """Add one lot to the log under its case. car: dict(y, mk, md, tr, body)."""
    k = case["id"] if case else f'{row["vin"]}|{sale["id"]}'
    e = log.setdefault(k, {"vin": row["vin"], "p": row["plate"], "s": row["st"], "lists": []})
    e.update({f: v for f, v in car.items() if v})
    e["lien"] = 1 if row["lien"].strip() else 0
    here = [sale["date"], sale["borough"], sale["id"], row["n"]]
    e["lists"] = sorted([x for x in e["lists"] if x[2] != sale["id"]] + [here])
    return e

def settle(e, case):
    """Copy the case outcome. The amount belongs to the first sale on or after the city's processing date."""
    if not case:
        return
    e["st"] = case["st"]
    for f in ("tow", "paid"):
        if case[f]:
            e[f] = case[f]
    if case["amt"] > 0:
        e["amt"] = case["amt"]
    if case["adate"] and (case["amt"] > 0 or case["st"].startswith("Sold")):
        due = [x for x in e["lists"] if x[0] >= case["adate"]]
        e["at"] = (due[0] if due else e["lists"][-1])[:3]

def open_plates(log, today, days=120):
    """Plates still waiting for an ending."""
    since = (today - dt.timedelta(days=days)).isoformat()
    return {(e["p"], e["s"]) for e in log.values() if e["lists"] and e["lists"][-1][0] >= since and not e.get("amt")
            and e.get("st") not in GONE and e.get("p") and e.get("s")}

def sales(log):
    return {k: e for k, e in log.items() if e.get("amt") and e.get("at") and e.get("md") and e.get("y")}

def far(a, b, today):
    """How different two cars are, in rough years."""
    d = abs(a["y"] - b["y"])
    if a["mk"] != b["mk"]:
        d += 2.5
    elif a["md"] != b["md"]:
        d += 1
    if a.get("body") != b.get("body"):
        d += 2
    if a.get("mi") and b.get("mi"):
        d += 1.5 * abs(math.log(max(a["mi"], 500) / max(b["mi"], 500)))
    elif a.get("mi") or b.get("mi"):
        d += .6
    if bool(a.get("lien")) != bool(b.get("lien")):
        d += .5
    return d + max(0, (today - dt.date.fromisoformat(b["at"][0])).days) / 365

def quant(xs, p):
    xs = sorted(xs)
    i = (len(xs) - 1) * p
    a = int(i)
    return xs[a] + (xs[min(a + 1, len(xs) - 1)] - xs[a]) * (i - a)

def nice(n):
    return int(round(n / 50) * 50) if n < 2000 else int(round(n / 100) * 100)

def estimate(car, sold, today, skip=None):
    """{"q": [low, middle, high], "ids": [closest first]} or None when too few cars are close enough."""
    if not car.get("y") or not car.get("mk"):
        return None
    near = sorted(((far(car, e, today), k) for k, e in sold.items() if k != skip and e["vin"] != car.get("vin")), key=lambda x: x[0])[:N]
    if len(near) < N or near[N // 2][0] > FAR:
        return None
    amts = [sold[k]["amt"] for _, k in near]
    return {"q": [nice(quant(amts, p)) for p in (.25, .5, .75)], "ids": [k for _, k in near]}

def public(sold):
    """Rows for the Sold prices page and the comparables: id, date, borough, year, make, model, trim, body, lien, miles, price."""
    rows = [[k, e["at"][0], e["at"][1], e["y"], e["mk"], e["md"], e.get("tr", ""), e.get("body", ""), e.get("lien", 0), e.get("mi", 0), e["amt"]]
            for k, e in sold.items()]
    return sorted(rows, key=lambda r: (r[1], r[0]), reverse=True)
