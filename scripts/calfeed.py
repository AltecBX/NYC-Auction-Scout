"""Calendar files for the auction sales, so a sale can go on Jerry's phone calendar ahead of time.

Writes data/cal/<auction id>.ics (one sale), data/cal/all.ics and one feed per borough (bronx.ics ...).
A phone can subscribe to a feed (webcal://) and new sales show up when the city posts them.
Start time comes from the city list. The city gives no end time, so events run a nominal 2 hours and say so.
"""
import datetime as dt, re
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    NY = ZoneInfo("America/New_York")
except Exception:                      # no tz database: fall back to all day events
    NY = None

SITE = "https://altecbx.github.io/NYC-Auction-Scout/"
HOURS = 2

def esc(s):
    return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")

def fold(line):
    """RFC 5545: lines are at most 75 octets, continued with CRLF and one space."""
    b, out = line.encode("utf-8"), []
    while len(b) > 75:
        cut = 75
        while cut and (b[cut] & 0xC0) == 0x80:       # never split a multibyte character
            cut -= 1
        out.append(b[:cut]); b = b" " + b[cut:]
    out.append(b)
    return b"\r\n".join(out).decode("utf-8")

def start_of(a):
    """UTC start from the list's date and time like 10:00am, or None when the time is missing or unreadable."""
    m = re.match(r"\s*(\d{1,2}):(\d{2})\s*([ap])\.?m", a.get("time") or "", re.I)
    if not m or NY is None:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "p" else 0)
    y, mo, d = (int(x) for x in a["date"].split("-"))
    return dt.datetime(y, mo, d, h, int(m.group(2)), tzinfo=NY).astimezone(dt.timezone.utc)

def stamp(iso):
    try:
        t = dt.datetime.fromisoformat(iso).astimezone(dt.timezone.utc)
    except Exception:
        t = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    return t.strftime("%Y%m%dT%H%M%SZ")

def event(a):
    lots = len(a.get("cars") or a.get("rows") or [])
    clear = sum(1 for c in a.get("cars") or [] if not c.get("lien"))
    link = f'{SITE}#sale={a["id"]}'
    st = start_of(a)
    y, mo, d = (int(x) for x in a["date"].split("-"))
    if st:
        when = [f"DTSTART:{st:%Y%m%dT%H%M%SZ}", f"DTEND:{st + dt.timedelta(hours=HOURS):%Y%m%dT%H%M%SZ}"]
        note = f'Starts {a["time"]}. The city lists no end time, so the {HOURS} hours shown are a placeholder.'
    else:
        day = dt.date(y, mo, d)
        when = [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + dt.timedelta(days=1):%Y%m%d}"]
        note = "The start time could not be read from the city list. Check the list."
    desc = [f"NYC Sheriff vehicle auction, {lots} lots" + (f", {clear} with no lienholder listed." if a.get("cars") else "."),
            note, "Cash only, no keys, sold as is.", f"Lots: {link}"]
    if a.get("pdf"):
        desc.append(f'City list: {a["pdf"]}')
    out = ["BEGIN:VEVENT", f'UID:{a["id"]}@nyc-auction-scout', f'DTSTAMP:{stamp(a.get("fetched", ""))}',
           f'LAST-MODIFIED:{stamp(a.get("fetched", ""))}', *when,
           f'SUMMARY:{esc(a["borough"] + " car auction, " + str(lots) + " lots")}']
    if a.get("location"):
        out.append(f'LOCATION:{esc(a["location"])}')
    out += [f"DESCRIPTION:{esc(chr(10).join(desc))}", f"URL:{link}", "TRANSP:OPAQUE", "END:VEVENT"]
    return out

def ics(auctions, name):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NYC Auction Scout//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{esc(name)}", "X-WR-TIMEZONE:America/New_York",
             "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    for a in sorted(auctions, key=lambda a: (a["date"], a["borough"], a["id"])):
        lines += event(a)
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(x) for x in lines) + "\r\n"

def slug(borough):
    return re.sub(r"[^a-z]", "", borough.lower())

def write(auctions, out_dir):
    """Rewrite every calendar file from the auctions in data, and drop files for sales that are gone."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {"all.ics": ics(auctions, "NYC car auctions")}
    for b in sorted({a["borough"] for a in auctions}):
        files[slug(b) + ".ics"] = ics([a for a in auctions if a["borough"] == b], f"{b} car auctions")
    for a in auctions:
        files[a["id"] + ".ics"] = ics([a], f'{a["borough"]} car auction')
    for p in out_dir.glob("*.ics"):
        if p.name not in files:
            p.unlink()
    for name, text in files.items():
        p = out_dir / name
        if not p.exists() or p.read_bytes() != text.encode("utf-8"):
            p.write_bytes(text.encode("utf-8"))
    return sorted(files)

if __name__ == "__main__":
    import json
    root = Path(__file__).resolve().parent.parent
    print(len(write(json.loads((root / "data" / "auctions.json").read_text())["auctions"], root / "data" / "cal")), "calendar files")
