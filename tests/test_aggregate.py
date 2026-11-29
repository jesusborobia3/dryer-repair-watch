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
