"""Tests for the calendar files. Run: python scripts/test_calfeed.py"""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import calfeed  # noqa: E402

A = {"id": "auction-122826-bronx", "borough": "Bronx", "date": "2026-12-28", "time": "10:00am",
     "location": "Five J's Automotive, 4825 Baldwin Street, Bronx, NY 10470", "fetched": "2026-12-12T03:12+00:00",
     "pdf": "https://www.nyc.gov/assets/finance/downloads/pdf/auction/auction-122826-bronx.pdf",
     "cars": [{"lien": ""}, {"lien": "Ally Bank"}, {"lien": ""}]}
B = {"id": "auction-070926-queens", "borough": "Queens", "date": "2026-07-09", "time": "12:30pm", "location": "", "cars": []}
C = {"id": "auction-010527-statenisland", "borough": "Staten Island", "date": "2027-01-05", "time": "", "cars": [{"lien": ""}]}

def unfold(text):
    return text.replace("\r\n ", "").split("\r\n")

class Feed(unittest.TestCase):
    def test_winter_start_is_utc_minus_5(self):
        self.assertEqual(calfeed.start_of(A).strftime("%Y%m%dT%H%MZ"), "20261228T1500Z")

    def test_summer_start_is_utc_minus_4_and_pm(self):
        self.assertEqual(calfeed.start_of(B).strftime("%Y%m%dT%H%MZ"), "20260709T1630Z")

    def test_noon_and_midnight(self):
        self.assertEqual(calfeed.start_of({**A, "time": "12:00pm"}).hour, 17)
        self.assertEqual(calfeed.start_of({**A, "time": "12:15am"}).hour, 5)

    def test_event_fields(self):
        lines = unfold(calfeed.ics([A], "x"))
        self.assertIn("UID:auction-122826-bronx@nyc-auction-scout", lines)
        self.assertIn("DTSTART:20261228T150000Z", lines)
        self.assertIn("DTEND:20261228T170000Z", lines)
        self.assertIn("SUMMARY:Bronx car auction\\, 3 lots", lines)
        self.assertIn("LOCATION:Five J's Automotive\\, 4825 Baldwin Street\\, Bronx\\, NY 10470", lines)
        self.assertIn("DTSTAMP:20261212T031200Z", lines)
        desc = next(x for x in lines if x.startswith("DESCRIPTION:"))
        self.assertIn("2 with no lienholder listed", desc)
        self.assertIn("placeholder", desc)                       # the end time is not the city's
        self.assertIn("#sale=auction-122826-bronx", desc)

    def test_no_time_is_an_all_day_event(self):
        lines = unfold(calfeed.ics([C], "x"))
        self.assertIn("DTSTART;VALUE=DATE:20270105", lines)
        self.assertIn("DTEND;VALUE=DATE:20270106", lines)
        self.assertFalse(any(x.startswith("DTSTART:") for x in lines))

    def test_lines_fold_at_75_octets_with_crlf(self):
        text = calfeed.ics([A, B, C], "NYC car auctions")
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        self.assertEqual(text.count("BEGIN:VEVENT"), 3)

    def test_same_input_same_file(self):
        self.assertEqual(calfeed.ics([A, B], "x"), calfeed.ics([B, A], "x"))

    def test_write_makes_feeds_and_drops_old_sales(self):
        with tempfile.TemporaryDirectory() as d:
            names = calfeed.write([A, B, C], d)
            self.assertEqual(names, ["all.ics", "auction-010527-statenisland.ics", "auction-070926-queens.ics",
                                     "auction-122826-bronx.ics", "bronx.ics", "queens.ics", "statenisland.ics"])
            self.assertEqual((Path(d) / "bronx.ics").read_text().count("BEGIN:VEVENT"), 1)
            self.assertEqual((Path(d) / "all.ics").read_text().count("BEGIN:VEVENT"), 3)
            calfeed.write([A], d)
            self.assertEqual(sorted(p.name for p in Path(d).glob("*.ics")), ["all.ics", "auction-122826-bronx.ics", "bronx.ics"])

if __name__ == "__main__":
    unittest.main()
