"""Known problems and recalls for a model year, from NHTSA complaints and recalls that update.py already downloads.

Problems are counted by what owners wrote: "38 of 120 complaints mention the transmission". Counts are per model year,
never about the car on the lot. Failure mileage is read from the complaint text when NHTSA's staff noted it.
"""
import re, statistics

THEMES = [
    ("Transmission", r"transmission|\bCVT\b|gear ?box|shudder|slipping|won'?t shift|hard shift|torque converter|\bTCM\b"),
    ("Stalls or loses power", r"stall|lost (?:all )?(?:motive |automotive )?power|loss of (?:motive )?power|shut(?:s|ting)? (?:off|down) (?:while|when)|limp mode|reduced power|failed to accelerate"),
    ("Engine failure", r"engine (?:failure|failed|seized|replace|knock|block)|seized|\brod\b|bearing|needs? (?:a )?new engine|engine needed to be replaced|timing (?:chain|belt)|head gasket"),
    ("Burns or leaks oil", r"oil (?:consumption|leak|burn|pressure)|burn(?:s|ing)? oil|low (?:on )?oil"),
    ("Overheats or loses coolant", r"overheat|coolant|radiator|water pump|thermostat"),
    ("Won't start or drains the battery", r"(?:would|will|did|does)(?: not|n'?t) (?:re)?start|failed to (?:re)?start|no.?start|dead battery|battery (?:drain|was drain|dies|died|dead)|parasitic|alternator"),
    ("Brakes", r"brak(?:e|es|ing) (?:fail|pedal|went|did not|didn'?t|line|booster|fluid|pads?|rotor)|\bABS\b|unable to stop|failed to stop"),
    ("False emergency braking", r"(?:automatic|emergency|forward collision)[^.]{0,40}brak[^.]{0,80}(?:no reason|without|no obstacle|nothing|unexpected|false|erroneous|independently)|phantom brak|brak\w* (?:by itself|on its own)"),
    ("Steering", r"power steering|steering (?:wheel|column|fail|lock|assist|became|gear|rack)|\bEPS\b"),
    ("Airbags or airbag light", r"air ?bag|\bSRS\b|occupant sensor"),
    ("Suspension", r"suspension|ball joint|control arm|\bstrut|\bshock absorber|sway bar|subframe|tie rod"),
    ("Rust", r"\brust|corro"),
    ("Fuel smell, leak or pump", r"fuel (?:pump|leak|smell|tank|line|injector)|smell(?:s|ed)? (?:of )?(?:gas|fuel)|gasoline (?:odor|smell)"),
    ("Screen, camera or electronics", r"infotainment|touch ?screen|back.?up camera|rear.?view camera|instrument (?:cluster|panel) (?:went|fail|black|display)|\bBCM\b|wiring harness"),
    ("Doors, locks or windows", r"door (?:latch|lock|handle|would not|ajar|open)|window (?:regulator|failed|shatter|would not)|sun ?roof (?:shatter|explod|leak)|lift ?gate|tail ?gate"),
    ("Smoke or fire", r"\bsmoke\b|caught fire|on fire|flames|burning (?:smell|odor)"),
]
THEMES = [(n, re.compile(rx, re.I)) for n, rx in THEMES]
MILES = re.compile(r"failure mileage was (?:approximately |unknown|not available)?\s*([\d,]{3,9})", re.I)

def problems(complaints, top=6, least=3):
    """[[label, complaints that mention it, usual failure miles or 0], ...] most common first."""
    hits = {}
    for c in complaints:
        text = c.get("summary") or ""
        m = MILES.search(text)
        mi = int(m.group(1).replace(",", "") or 0) if m else 0
        for name, rx in THEMES:
            if rx.search(text):
                hits.setdefault(name, []).append(mi)
    out = []
    for name, ms in hits.items():
        real = [x for x in ms if 1000 <= x <= 400000]
        if len(ms) >= least:
            out.append([name, len(ms), int(round(statistics.median(real) / 1000) * 1000) if len(real) >= 5 else 0])
    return sorted(out, key=lambda x: -x[1])[:top]

def sentence(s, n=260):
    """First sentences up to n characters, cut at a sentence end when there is one."""
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) <= n:
        return s
    cut = s[:n]
    end = max(cut.rfind(". "), cut.rfind("; "))
    return cut[:end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "…"

def recalls(recs):
    """Newest first: campaign, date, part, what, risk, fix, do not drive or park outside flags."""
    out = []
    for r in recs:
        m = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", r.get("ReportReceivedDate") or "")
        what = re.sub(r"^.*?\bis recalling certain\b", "Certain", re.sub(r"\s+", " ", r.get("Summary") or ""))
        e = {"id": r.get("NHTSACampaignNumber", ""), "at": f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else "",
             "part": (r.get("Component") or "").split(":")[0].strip().capitalize(), "what": sentence(what),
             "risk": sentence(r.get("Consequence"), 180), "fix": sentence(re.sub(r"\s*(?:The recall (?:began|is expected)|Interim |Owners may contact|Owner (?:notification )?letters).*$", "", re.sub(r"\s+", " ", r.get("Remedy") or "")), 200)}
        if r.get("parkIt"):
            e["stop"] = 1
        if r.get("parkOutSide"):
            e["out"] = 1
        out.append(e)
    return sorted(out, key=lambda e: e["at"], reverse=True)
