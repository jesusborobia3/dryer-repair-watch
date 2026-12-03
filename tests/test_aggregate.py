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

    def test_timeout_is_not_broken_but_dns_is(self):
        recs = normalize([hit(1)])
        p = recs[0]["links"]["prices"]["url"]
        lc = {p: {"state": "unreachable", "fail_streak": 2, "error": "TimeoutError: timed out"}}
        self.assertEqual(totals(recs, lc)["broken_any_pct"], 0.0)
        lc[p]["error"] = "gaierror: [Errno -2] Name or service not known"
        self.assertEqual(totals(recs, lc)["broken_any_pct"], 100.0)
        lc[p]["error"] = "SSLCertVerificationError: certificate has expired"
        self.assertEqual(totals(recs, lc)["broken_any_pct"], 100.0)


class Landing(unittest.TestCase):
    def test_many_model_links_to_one_selector(self):
        recs = normalize([hit(i) for i in range(1, 7)])
        lc = {r["links"]["prices"]["url"]: {"state": "ok", "content": "no_prices",
                                             "final_url": "https://acme.com/shop/"} for r in recs}
        self.assertEqual(totals(recs, lc)["prices_lands_generic_pct"], 100.0)
        # Si cada uno acaba en su página, no.
        for u, v in lc.items():
            v["final_url"] = u
        self.assertEqual(totals(recs, lc)["prices_lands_generic_pct"], 0.0)
        # Redirigir a la portada cuenta aunque sea una sola.
        first = recs[0]["links"]["prices"]["url"]
        lc[first]["final_url"] = "https://acme.com/en/"
        self.assertAlmostEqual(totals(recs, lc)["prices_lands_generic_pct"], 16.7)


class PriceSite(unittest.TestCase):
    def test_shop_homepage_does_not_count_but_price_site_does(self):
        recs = normalize([hit(1, webLinkPretaxPrices="https://shop.acme.eu/"),
                          hit(2, webLinkPretaxPrices="https://prices-acme.example-services.eu/")])
        lc = {"https://shop.acme.eu/": {"state": "ok", "content": "prices", "final_url": "https://shop.acme.eu/"},
              "https://prices-acme.example-services.eu/": {"state": "ok", "content": "prices",
                                                           "final_url": "https://prices-acme.example-services.eu/"}}
        self.assertEqual(totals(recs, lc)["prices_shown_pct"], 50.0)

    def test_customer_support_is_contact(self):
        from drw.normalize import link_depth
        self.assertEqual(link_depth("https://www.beko.co.uk/support/customer-support"), "contact")
