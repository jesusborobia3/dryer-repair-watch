import csv
import json
import os
import tempfile
import unittest

from drw.aggregate import landing_counts, price_verdict
from drw.build import build
from drw.normalize import normalize
from tests.test_normalize import hit


def ok(final, content):
    return {"state": "ok", "code": 200, "final_url": final, "content": content, "fail_streak": 0}


class Verdict(unittest.TestCase):
    def setUp(self):
        hits = [hit(i) for i in range(1, 7)]
        hits.append(hit(9, supplierOrTrademark="NoLink", webLinkPretaxPrices="/"))
        self.recs = {r["model"]: r for r in normalize(hits)}
        picker = "https://acme.eu/shop/"
        self.checks = {f"https://acme.eu/prices/{i}": ok(picker, "no_prices") for i in range(1, 6)}
        self.checks["https://acme.eu/prices/6"] = ok("https://acme.eu/prices/6", "prices")

    def v(self, model, checks=None):
        checks = self.checks if checks is None else checks
        return price_verdict(self.recs[model], checks, landing_counts(checks))

    def test_country_picker_is_generic(self):
        self.assertEqual(self.v("M1"), "generic_landing")

    def test_shows_prices(self):
        self.assertEqual(self.v("M6"), "shows_prices")

    def test_missing_and_unchecked(self):
        self.assertEqual(self.v("M9"), "missing")
        self.assertEqual(self.v("M1", {}), "unchecked")

    def test_broken_needs_two_failures(self):
        url = "https://acme.eu/prices/1"
        once = {url: {"state": "not_found", "code": 404, "fail_streak": 1}}
        twice = {url: {"state": "not_found", "code": 404, "fail_streak": 2}}
        self.assertEqual(self.v("M1", once), "unchecked")
        self.assertEqual(self.v("M1", twice), "broken")


class Build(unittest.TestCase):
    def test_site(self):
        recs = normalize([hit(i) for i in range(1, 6)] + [hit(20, supplierOrTrademark="Tiny <b>")])
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "snap.json")
            with open(snap, "w") as f:
                json.dump({"fetched_at": "2026-11-29T00:00:00Z", "source": "EPREL", "records": recs}, f)
            cache = os.path.join(d, "lc.json")
            with open(cache, "w") as f:
                json.dump({"checked": {"https://acme.eu/prices/1": ok("https://acme.eu/prices/1", "prices")}}, f)
            out = os.path.join(d, "site")
            self.assertEqual(build(snap, out, cache), 2)
            for p in ("index.html", "about.html", "style.css", "sort.js", "brand/acme.html", "data/brands.json"):
                self.assertTrue(os.path.exists(os.path.join(out, p)), p)
            html = open(os.path.join(out, "index.html")).read()
            self.assertIn("first pass in progress", html)
            self.assertNotIn("Tiny <b>", html)  # escapado
            data = json.load(open(os.path.join(out, "data", "brands.json")))
            self.assertEqual(data["totals"]["models"], 6)
            self.assertLess(data["links_coverage_pct"], 100)
            brand = open(os.path.join(out, "brand", "acme.html")).read()
            self.assertIn("tumbledryers20232534", brand)
            self.assertIn("shows prices", brand)
            self.assertNotIn("someone@", json.dumps(data) + brand)

    def test_csv_matches_brand_rows_with_and_without_link_checks(self):
        recs = normalize([hit(1), hit(2, supplierOrTrademark='Müller, "Dry"')])
        for checked in (False, True):
            with self.subTest(checked=checked), tempfile.TemporaryDirectory() as d:
                snap = os.path.join(d, "snap.json")
                with open(snap, "w", encoding="utf-8") as f:
                    json.dump({"fetched_at": "2026-11-29", "source": "EPREL", "records": recs}, f)
                cache = os.path.join(d, "checks.json")
                if checked:
                    with open(cache, "w") as f:
                        json.dump({"checked": {"https://acme.eu/prices/1": ok("https://acme.eu/prices/1", "prices")}}, f)
                out = os.path.join(d, "site")
                build(snap, out, cache)
                for page in ("index.html", "about.html"):
                    with open(os.path.join(out, page), encoding="utf-8") as f:
                        self.assertIn('href="data/brands.csv"', f.read())
                with open(os.path.join(out, "data", "brands.json"), encoding="utf-8") as f:
                    brands = json.load(f)["brands"]
                with open(os.path.join(out, "data", "brands.csv"), encoding="utf-8", newline="") as f:
                    reader = csv.DictReader(f)
                    self.assertEqual(reader.fieldnames, list(brands[0]))
                    rows = list(reader)
                self.assertEqual(len(rows), 2)
                for row, brand in zip(rows, brands):
                    for key, value in brand.items():
                        self.assertEqual(row[key] if isinstance(value, str) else json.loads(row[key]), value)

    def test_without_checks(self):
        recs = normalize([hit(1)])
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "snap.json")
            with open(snap, "w") as f:
                json.dump({"fetched_at": "2026-11-29", "source": "EPREL", "records": recs}, f)
            out = os.path.join(d, "site")
            build(snap, out, os.path.join(d, "missing.json"))
            self.assertNotIn("Shows prices</th>", open(os.path.join(out, "index.html")).read())


if __name__ == "__main__":
    unittest.main()
