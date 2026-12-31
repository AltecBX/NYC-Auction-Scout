"""Tests for reading the city page: python scripts/test_update.py"""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import update as U

PAGE = """<a href="/assets/finance/downloads/pdf/auction/auction-010526-bronx.pdf" target="_blank">January 5, 2027 - Bronx</a>
<a href="/assets/finance/downloads/pdf/auction/auction-010627-brooklyn2.pdf">January 6, 2027 - <b>Brooklyn (B)</b></a>
<a href="/assets/finance/downloads/pdf/auction/auction-1626-queens.pdf">Queens</a>
<a href="/assets/finance/downloads/pdf/auction_property/auction-property-090821.pdf">New York County Sheriff Auction - September 8, 2021</a>"""

def lst(i, boro, vins, date="2027-01-06"):
    return {"id": i, "borough": boro, "date": date, "rows": [{"n": n + 1, "vin": v} for n, v in enumerate(vins)]}

class T(unittest.TestCase):
    def test_page_links_carry_the_date_in_their_text(self):
        got = U.parse_page(PAGE)
        self.assertEqual([(a, d) for a, _, d in got],
                         [("auction-010526-bronx", "2027-01-05"), ("auction-010627-brooklyn2", "2027-01-06"), ("auction-1626-queens", None)])
        self.assertTrue(got[0][1].startswith("https://www.nyc.gov/assets/"))

    def test_second_list_is_the_same_borough(self):
        for i, b in [("auction-010627-brooklyn2", "Brooklyn"), ("auction-011427-queens2", "Queens"), ("auction-122926.1-queens", "Queens"),
                     ("auction-11126-statenisland", "Staten Island"), ("auction-010526-bronx", "Bronx")]:
            self.assertEqual(U.borough_of(i), b)

    def test_typo_year_in_the_file_name_never_wins(self):
        self.assertEqual(U.sale_date("auction-010526-bronx", "2027-01-05", "2027-01-05", "2026-12-31"), "2027-01-05")
        self.assertEqual(U.sale_date("auction-010526-bronx", None, "2027-01-05", "2026-12-31"), "2027-01-05")
        self.assertEqual(U.sale_date("auction-010526-bronx", "2026-01-05", "2027-01-05", "2026-12-31"), "2027-01-05")
        self.assertEqual(U.sale_date("auction-010627-bronx", "2027-01-07", "2027-01-06", "2026-12-31"), "2027-01-07")
        self.assertEqual(U.sale_date("auction-010627-bronx", None, None, "2026-12-31"), "2027-01-06")

    def test_same_list_posted_twice_shows_once(self):
        a, b = lst("auction-010627-brooklyn", "Brooklyn", ["V1", "V2"]), lst("auction-010627-brooklyn2", "Brooklyn", ["V1", "V2"])
        c = lst("auction-010627-brooklyn3", "Brooklyn", ["V1", "V3"])
        self.assertEqual([x["id"] for x in U.drop_twins([b, a, c])], ["auction-010627-brooklyn", "auction-010627-brooklyn3"])
        self.assertEqual(len(U.drop_twins([a, lst("auction-010727-brooklyn", "Brooklyn", ["V1", "V2"], "2027-01-07")])), 2)

if __name__ == "__main__":
    unittest.main()
