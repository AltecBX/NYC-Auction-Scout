"""Sale time forecast for each yard from the National Weather Service (api.weather.gov, free, no key). Seven days out at most."""
import datetime as dt, json, re, urllib.parse, urllib.request

import calfeed

UA = "NYCAuctionScout/1.0 (https://github.com/AltecBX/NYC-Auction-Scout)"

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/geo+json, application/json"}), timeout=40) as r:
        return json.load(r)

def street(location):
    """4825 Baldwin Street, Bronx, NY 10470 without the venue name in front."""
    m = re.search(r"\d{2,}[\d\-]*\s+(?!\d{5}).+$", location or "")
    return m.group(0) if m else ""

def grid(location, places):
    """Forecast address for a yard, kept in places so each yard is looked up once."""
    addr = street(location)
    if not addr:
        return None
    if addr not in places:
        q = urllib.parse.urlencode({"address": addr, "benchmark": "Public_AR_Current", "format": "json"})
        hit = get(f"https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?{q}")["result"]["addressMatches"]
        if not hit:
            return None
        c = hit[0]["coordinates"]
        places[addr] = get(f'https://api.weather.gov/points/{c["y"]:.4f},{c["x"]:.4f}')["properties"]["forecastHourly"]
    return places[addr]

def pick(periods, start):
    """The forecast hour that covers the start time."""
    for p in periods:
        a, b = (dt.datetime.fromisoformat(p[k]) for k in ("startTime", "endTime"))
        if a <= start < b:
            return {"t": p["temperature"], "s": p["shortForecast"], "p": (p.get("probabilityOfPrecipitation") or {}).get("value") or 0,
                    "w": p.get("windSpeed", "")}
    return None

def add(auctions, places, now=None, log=print):
    now = now or dt.datetime.now(dt.timezone.utc)
    seen = {}
    for a in auctions:
        st = calfeed.start_of(a)
        if not st or not now - dt.timedelta(hours=1) <= st <= now + dt.timedelta(days=6, hours=12):
            continue
        try:
            url = grid(a.get("location"), places)
            if url and url not in seen:
                seen[url] = get(url)["properties"]["periods"]
            w = url and pick(seen[url], st)
            if w:
                a["wx"] = w
        except Exception as e:
            log(f'  weather for {a["id"]} not available ({e})')
