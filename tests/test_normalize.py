import unittest

from drw.brands import brand_key
from drw.normalize import classify_link, link_depth, normalize


class ClassifyLink(unittest.TestCase):
    def test_placeholders_and_empty(self):
        for v in ["/", "-", "N/A", "none", "0"]:
            self.assertEqual(classify_link(v)[0], "placeholder", v)
        self.assertEqual(classify_link(None)[0], "empty")
        self.assertEqual(classify_link("  ")[0], "empty")
        self.assertEqual(classify_link("https://example.com/x")[0], "placeholder")

    def test_url_and_marketplace(self):
        self.assertEqual(classify_link("www.acme.eu"), ("url", "https://www.acme.eu"))
        self.assertEqual(classify_link("https://www.amazon.de/x")[0], "marketplace")
        self.assertEqual(classify_link("Contact service")[0], "other")
        self.assertEqual(classify_link("See the user manual")[0], "manual")

    def test_two_urls_in_one_field_keeps_first(self):
        v = '"https://parts.acme.eu/en/landing  https://servicenet.acme.eu/x"'
        self.assertEqual(classify_link(v), ("url", "https://parts.acme.eu/en/landing"))


class Depth(unittest.TestCase):
    def test_homepage(self):
        for u in ["https://acme.eu", "https://acme.eu/", "https://acme.eu/es", "https://acme.eu/en-gb/",
                  "https://acme.eu/fr/fr/", "https://acme.eu/index.html", "https://acme.eu/?lang=de"]:
            self.assertEqual(link_depth(u), "homepage", u)

    def test_short_words_are_not_locales(self):
        self.assertEqual(link_depth("https://acme.eu/find"), "page")
        self.assertEqual(link_depth("https://acme.eu/service"), "page")

    def test_contact_and_login(self):
        for u in ["https://acme.eu/pages/contact", "https://acme.eu/de/kontakt", "https://acme.eu/login",
                  "https://acme.eu/my-account/parts", "https://acme.eu/customer-service"]:
            self.assertEqual(link_depth(u), "contact", u)

    def test_pdf_and_page(self):
        self.assertEqual(link_depth("https://acme.eu/docs/Spare_parts.PDF"), "pdf")
        self.assertEqual(link_depth("https://acme.eu/prices/123"), "page")
        self.assertEqual(link_depth("https://acme.eu/?model=X1"), "page")


def hit(core, version=1, **kw):
    base = {
        "productModelCoreId": core, "versionNumber": version, "eprelRegistrationNumber": core * 10 + version,
        "supplierOrTrademark": "Acme ", "modelIdentifier": f"M{core}", "status": "PUBLISHED", "blocked": False,
        "repairabilityClass": "A", "webLinkPretaxPrices": f"https://acme.eu/prices/{core}",
        "webLinkRepairInstructions": "https://acme.eu/repair", "webLinkSparePartsAvailability": "https://acme.eu/parts",
        "contactDetails": {"email": "someone@acme.eu", "phone": "+00 000"},
        "organisation": {"firstName": "Ann", "lastName": "Example"},
    }
    base.update(kw)
    return base


class Normalize(unittest.TestCase):
    def test_latest_version_and_filters(self):
        recs = normalize([hit(1, 1, modelIdentifier="old"), hit(1, 2, modelIdentifier="new"),
                          hit(2, status="DRAFT"), hit(3, blocked=True)])
        self.assertEqual([r["model"] for r in recs], ["new"])

    def test_no_personal_data(self):
        flat = repr(normalize([hit(1)])[0])
        for s in ("someone@", "Ann", "+00"):
            self.assertNotIn(s, flat)

    def test_same_url_and_shared(self):
        same = "https://acme.eu/service"
        recs = normalize([hit(1), hit(2, webLinkPretaxPrices=same, webLinkRepairInstructions=same + "/",
                                       webLinkSparePartsAvailability=same)])
        by = {r["core_id"]: r for r in recs}
        self.assertFalse(by[1]["same_url"])
        self.assertTrue(by[2]["same_url"])
        self.assertEqual(by[1]["prices_shared_by"], 1)

    def test_shared_counts_within_brand(self):
        u = "https://acme.eu/prices"
        recs = normalize([hit(1, webLinkPretaxPrices=u), hit(2, webLinkPretaxPrices=u),
                          hit(3, webLinkPretaxPrices=u, supplierOrTrademark="Other")])
        by = {r["core_id"]: r["prices_shared_by"] for r in recs}
        self.assertEqual(by, {1: 2, 2: 2, 3: 1})


class Brands(unittest.TestCase):
    def test_aliases_and_suffixes(self):
        self.assertEqual(brand_key("LG Electronics"), "lg")
        self.assertEqual(brand_key("Hotpoint-Ariston"), "hotpoint")
        self.assertEqual(brand_key("Schulthess Maschinen AG"), "schulthess")
        self.assertEqual(brand_key("BSH Hausgeräte GmbH"), brand_key("BSH Hausgeräte"))
        for b in ("Bosch", "Beko", "Samsung", "Teka", "Amica", "Ignis"):
            self.assertEqual(brand_key(b), b.lower())
