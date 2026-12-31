"""Tests for sale prices, New York records, known problems and weather: python scripts/test_sold.py"""
import datetime as dt, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import known, nydata, sold, weather

TODAY = dt.date(2026, 12, 31)
SALE = lambda i, d, b="Bronx": {"id": i, "date": d, "borough": b}
ROW = lambda n=1, lien="": {"n": n, "vin": "1HGCY2F75SA021155", "plate": "ABC1234", "st": "NY", "lien": lien}
CASE = lambda **k: {"id": "1", "st": "Executed", "boot": "2026-11-01", "tow": "2026-11-02", "paid": "", "adate": "", "amt": 0, **k}
CAR = {"y": 2020, "mk": "Honda", "md": "Accord", "tr": "Sport", "body": "Sedan", "mi": 60000}

class Sold(unittest.TestCase):
    def test_price_goes_to_the_sale_after_the_processing_date(self):
        log = {}
        sold.listed(log, SALE("a", "2026-11-10"), ROW(), CAR, CASE())
        e = sold.listed(log, SALE("b", "2026-12-10"), ROW(4), CAR, CASE())
        sold.settle(e, CASE(st="Sold", adate="2026-12-01", amt=3100))
        self.assertEqual((e["amt"], e["at"], len(e["lists"])), (3100, ["2026-12-10", "Bronx", "b"], 2))

    def test_zero_is_not_a_price(self):
        log = {}
        e = sold.listed(log, SALE("a", "2026-11-10"), ROW(), CAR, CASE())
        sold.settle(e, CASE(st="Sold", adate="2026-11-03", amt=0))
        self.assertNotIn("amt", e)
        self.assertEqual(e["at"][2], "a")                 # sold, price not posted yet
        self.assertEqual(sold.sales(log), {})

    def test_scheduled_is_not_sold(self):
        log = {}
        e = sold.listed(log, SALE("a", "2027-01-08"), ROW(), CAR, CASE())
        sold.settle(e, CASE(adate="2026-12-23"))
        self.assertNotIn("at", e)

    def test_case_is_the_newest_boot_before_the_sale(self):
        cs = [CASE(id="2", boot="2026-12-20"), CASE(id="1")]
        self.assertEqual(nydata.case_for(cs, "2026-12-10")["id"], "1")
        self.assertIsNone(nydata.case_for(cs, "2026-10-01"))

    def test_estimate_uses_the_closest_cars_and_refuses_when_far(self):
        pool = {str(i): {**CAR, "vin": f"V{i}", "amt": 4000 + i * 100, "at": ["2026-12-01", "Bronx", "a"], "lien": 0} for i in range(20)}
        pool.update({f"x{i}": {"y": 2004, "mk": "Ford", "md": "E-350", "body": "Van", "vin": f"X{i}", "amt": 500, "at": ["2026-12-01", "Bronx", "a"]} for i in range(40)})
        got = sold.estimate({**CAR, "vin": "ME"}, pool, TODAY)
        self.assertEqual(len(got["ids"]), 20)
        self.assertTrue(all(not i.startswith("x") for i in got["ids"]))
        self.assertTrue(4300 <= got["q"][0] < got["q"][1] < got["q"][2] <= 5600)
        self.assertIsNone(sold.estimate({"y": 2026, "mk": "Tesla", "md": "Model Y", "body": "SUV", "vin": "T"}, pool, TODAY))
        self.assertIsNone(sold.estimate({"vin": "no model"}, pool, TODAY))

    def test_own_sale_never_feeds_its_own_estimate(self):
        pool = {str(i): {**CAR, "vin": "ME" if i == 0 else f"V{i}", "amt": 4000, "at": ["2026-12-01", "Bronx", "a"], "lien": 0} for i in range(21)}
        self.assertNotIn("0", sold.estimate({**CAR, "vin": "ME"}, pool, TODAY)["ids"])

class Records(unittest.TestCase):
    def cache(self, insp=(), reg=None, tix=None):
        return {"insp": {"V": {"at": "2026-12-31", "v": list(insp)}}, "reg": {"V": {"at": "2026-12-31", "v": reg or {}}},
                "tix": {"P|NY": {"at": "2026-12-31", "v": tix or {}}}}

    def test_latest_odometer_and_failed_test(self):
        f = nydata.facts("V", "P", "NY", "HONDA", self.cache([["2024-01-01", 50000, "PASS", "PASS", "PASSENGER"], ["2026-06-02", 71000, "PASS", "FAIL", "PASSENGER"]]))
        self.assertEqual((f["mi"], f["miAt"], f.get("fail")), (71000, "2026-06-02", 1))
        ok = nydata.facts("V", "P", "NY", "HONDA", self.cache([["2026-06-02", 71000, "PASS", "FAIL", "P"], ["2026-06-16", 71100, "PASS", "PASS", "P"]]))
        self.assertNotIn("fail", ok)

    def test_zero_miles_is_not_a_reading(self):
        self.assertNotIn("mi", nydata.facts("V", "P", "NY", "HONDA", self.cache([["2024-01-01", 0, "PASS", "", ""]])))

    def test_odometer_going_down_is_flagged(self):
        self.assertEqual(nydata.facts("V", "P", "NY", "HONDA", self.cache([["2024-01-01", 169828, "", "", ""], ["2025-01-01", 134800, "", "", ""]]))["odd"], 1)

    def test_for_hire(self):
        f = nydata.facts("V", "P", "NY", "TOYOTA", self.cache([["2023-01-01", 90000, "PASS", "PASS", "OMNIBUS TAXI"], ["2024-01-01", 99000, "PASS", "PASS", "PASSENGER"]]))
        self.assertEqual(f["hire"], "2023-01-01")

    def test_color_ignores_tickets_from_another_make(self):
        t = {"tc": [["Black", "TOYOT", 9], ["White", "HONDA", 2], ["White", "HOND", 1]]}
        self.assertEqual(nydata.facts("V", "P", "NY", "HONDA", self.cache(tix=t))["color"], "White")
        self.assertEqual(nydata.facts("V", "P", "NY", "HONDA", self.cache(reg={"color": "Red"}, tix=t))["color"], "Red")
        self.assertTrue(nydata.same_make("ME/BE", "MERCEDES BENZ"))
        self.assertEqual(nydata.color_name("GY"), "Gray")

    def test_nothing_found_is_empty(self):
        self.assertEqual(nydata.facts("V", "P", "NY", "HONDA", {}), {})

    def test_a_failed_source_keeps_what_it_had(self):
        c = {"insp": {"1HGCY2F75SA021155": {"at": "2026-01-01", "v": [["2025-01-01", 5, "", "", ""]]}}}
        old = nydata.soda
        def boom(*a, **k): raise OSError("down")
        nydata.soda = boom
        try:
            nydata.refresh([("1HGCY2F75SA021155", "ABC1234", "NY")], c, TODAY, log=lambda *a: None)
        finally:
            nydata.soda = old
        self.assertEqual(c["insp"]["1HGCY2F75SA021155"]["at"], "2026-01-01")

class Known(unittest.TestCase):
    def test_problem_counts_and_miles(self):
        cs = [{"summary": f"The transmission shuddered. The failure mileage was approximately {90 + i},000."} for i in range(6)] + [{"summary": "Nice car"}]
        self.assertEqual(known.problems(cs)[0], ["Transmission", 6, 92000])

    def test_recall_text(self):
        r = known.recalls([{"NHTSACampaignNumber": "18V1", "ReportReceivedDate": "31/10/2018", "Component": "STEERING:RACK", "parkOutSide": True,
                            "Summary": "Kia (Kia) is recalling certain 2019 Forte vehicles. The rack may crack.", "Consequence": "Crash.",
                            "Remedy": "Dealers will replace it, free of charge. The recall began November 30, 2018."}])[0]
        self.assertEqual((r["at"], r["part"], r["what"], r["fix"], r["out"]),
                         ("2018-10-31", "Steering", "Certain 2019 Forte vehicles. The rack may crack.", "Dealers will replace it, free of charge.", 1))

class Weather(unittest.TestCase):
    def test_street_and_hour(self):
        self.assertEqual(weather.street("5 J's Towing, 62-02 Beach Channel Drive, Arverne, NY 11692"), "62-02 Beach Channel Drive, Arverne, NY 11692")
        self.assertEqual(weather.street("Five J's Automotive, 4825 Baldwin Street, Bronx, NY 10470"), "4825 Baldwin Street, Bronx, NY 10470")
        p = [{"startTime": "2027-01-05T10:00:00-05:00", "endTime": "2027-01-05T11:00:00-05:00", "temperature": 34, "shortForecast": "Sunny", "windSpeed": "5 mph"}]
        at = dt.datetime(2027, 1, 5, 15, 0, tzinfo=dt.timezone.utc)
        self.assertEqual(weather.pick(p, at)["t"], 34)
        self.assertIsNone(weather.pick(p, at + dt.timedelta(hours=2)))

if __name__ == "__main__":
    unittest.main()
