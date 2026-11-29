import unittest

from drw.aggregate import aggregate, totals
from drw.normalize import normalize
from tests.test_normalize import hit


class Aggregate(unittest.TestCase):
    def setUp(self):
        home = "https://brand-b.eu/"
        hits = [hit(i) for i in range(1, 6)]  # Acme: enlace propio por modelo
        hits += [hit(10 + i, supplierOrTrademark="Brand B", webLinkPretaxPrices=home,
                     webLinkRepairInstructions=home, webLinkSparePartsAvailability=home,
                     repairabilityClass=None) for i in range(5)]
        hits += [hit(20, supplierOrTrademark="Tiny", repairabilityClass="B")]
        self.recs = normalize(hits)

    def test_order_and_metrics(self):
        brands = aggregate(self.recs)
        acme = next(b for b in brands if b["brand_key"] == "acme")
        bb = next(b for b in brands if b["brand_key"] == "brandb")
        self.assertEqual(acme["prices_specific_pct"], 100.0)
        self.assertEqual(acme["own_prices_pct"], 100.0)
        self.assertEqual(acme["same_url_pct"], 0.0)
        self.assertEqual(bb["generic_prices_pct"], 100.0)
        self.assertEqual(bb["same_url_pct"], 100.0)
        self.assertEqual(bb["own_prices_pct"], 0.0)
        self.assertEqual(bb["class_declared_pct"], 0.0)
        self.assertLess(brands.index(acme), brands.index(bb))

    def test_ranked_threshold(self):
        ranked = {b["brand_key"]: b["ranked"] for b in aggregate(self.recs)}
        self.assertEqual(ranked, {"acme": True, "brandb": True, "tiny": False})

    def test_totals(self):
        t = totals(self.recs)
        self.assertEqual(t["models"], 11)
        self.assertEqual(t["brands"], 3)
        self.assertEqual(t["classes"], {"A": 5, "B": 1})


class WithLinkcheck(unittest.TestCase):
    def test_prices_shown_and_broken(self):
        hits = [hit(1), hit(2)]
        recs = normalize(hits)
        p1, p2 = recs[0]["links"]["prices"]["url"], recs[1]["links"]["prices"]["url"]
        lc = {p1: {"state": "ok", "content": "prices"},
              p2: {"state": "not_found", "fail_streak": 2}}
        t = totals(recs, lc)
        self.assertEqual(t["prices_shown_pct"], 50.0)
        self.assertEqual(t["prices_checked_pct"], 50.0)
        self.assertEqual(t["broken_any_pct"], 50.0)
        self.assertEqual(t["prices_content"], {"prices": 1, "not_found": 1})
        # Un solo fallo no cuenta como roto.
        lc[p2]["fail_streak"] = 1
        self.assertEqual(totals(recs, lc)["broken_any_pct"], 0.0)
        self.assertNotIn("prices_shown_pct", totals(recs))
