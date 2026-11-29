"""Enlaces cuyo destino final no contesta (p. ej. la tienda de Electrolux tras Akamai)."""
import unittest
import urllib.error

from drw import checklinks as cl
from drw.aggregate import landing_counts, lands_generic, price_verdict
from drw.normalize import normalize
from tests.test_normalize import hit


def hops(table):
    def hop(url):
        if url not in table:
            raise TimeoutError("no answer")
        return table[url]
    return hop


class TraceRedirects(unittest.TestCase):
    def test_follows_chain_until_silent_hop(self):
        t = {"https://a.test/1": (302, "https://b.test/x"),
             "https://b.test/x": (301, "https://shop.test/")}
        self.assertEqual(cl.trace_redirects("https://a.test/1", hop=hops(t)),
                         ["https://b.test/x", "https://shop.test/"])

    def test_no_redirect_or_no_answer_is_empty(self):
        self.assertEqual(cl.trace_redirects("https://a.test/", hop=hops({"https://a.test/": (200, None)})), [])
        self.assertEqual(cl.trace_redirects("https://a.test/", hop=hops({})), [])

    def test_stops_on_loops_and_max_hops(self):
        loop = {"https://a.test/": (302, "https://b.test/"), "https://b.test/": (302, "https://a.test/")}
        self.assertEqual(cl.trace_redirects("https://a.test/", hop=hops(loop)), ["https://b.test/"])
        chain = {f"https://h.test/{i}": (302, f"https://h.test/{i + 1}") for i in range(20)}
        self.assertEqual(len(cl.trace_redirects("https://h.test/0", max_hops=3, hop=hops(chain))), 3)


class CheckUrlBlocked(unittest.TestCase):
    @staticmethod
    def silent(url, method, max_read):
        raise urllib.error.URLError(TimeoutError("timed out"))

    def test_unreachable_with_redirect_becomes_blocked(self):
        r = cl.check_url("https://a.test/1", True, self.silent, tracer=lambda u: ["https://shop.test/"])
        self.assertEqual(r["state"], "blocked")
        self.assertEqual(r["redirected_to"], "https://shop.test/")
        self.assertIn("final hop", r["error"])

    def test_unreachable_without_redirect_stays_unreachable(self):
        r = cl.check_url("https://a.test/1", True, self.silent, tracer=lambda u: [])
        self.assertEqual(r["state"], "unreachable")
        self.assertNotIn("redirected_to", r)


class SilentDestination(unittest.TestCase):
    def test_known_silent_destination_skips_full_request(self):
        calls = []

        def opener(url, method, max_read):
            calls.append(url)
            raise urllib.error.URLError(TimeoutError("timed out"))

        tracer = lambda u: ["https://shop.test/"]
        silent = {}
        for i in range(cl.SILENT_GIVEUP):
            r = cl.check_url(f"https://a.test/{i}", True, opener, tracer=tracer, silent=silent)
            self.assertEqual(r["state"], "blocked")
        n = len(calls)
        r = cl.check_url("https://a.test/99", True, opener, tracer=tracer, silent=silent)
        self.assertEqual(len(calls), n)
        self.assertEqual(r["state"], "blocked")
        self.assertEqual(r["redirected_to"], "https://shop.test/")
        self.assertIn("known silent", r["error"])

    def test_other_destination_still_requested(self):
        calls = []

        def opener(url, method, max_read):
            calls.append(url)
            return 200, url, b"", "text/html"

        silent = {"shop.test": cl.SILENT_GIVEUP}
        r = cl.check_url("https://b.test/1", False, opener,
                         tracer=lambda u: ["https://other.test/"], silent=silent)
        self.assertEqual(r["state"], "ok")
        self.assertEqual(calls, ["https://b.test/1"])


class BlockedVerdict(unittest.TestCase):
    def setUp(self):
        self.recs = {r["model"]: r for r in normalize([hit(i) for i in range(1, 8)])}

    def blocked(self, to):
        return {"state": "blocked", "code": None, "redirected_to": to, "content": None, "fail_streak": 0}

    def test_shared_silent_landing_is_generic(self):
        checks = {f"https://acme.eu/prices/{i}": self.blocked("https://acme.eu/shop/") for i in range(1, 6)}
        lc = landing_counts(checks)
        self.assertEqual(lc["https://acme.eu/shop"], 5)
        rec = self.recs["M1"]
        self.assertTrue(lands_generic(checks, rec["links"]["prices"], lc))
        self.assertEqual(price_verdict(rec, checks, lc), "generic_landing")

    def test_lone_silent_redirect_is_blocked_not_broken(self):
        checks = {"https://acme.eu/prices/7": self.blocked("https://acme.eu/prices/7/detail")}
        self.assertEqual(price_verdict(self.recs["M7"], checks), "blocked")

    def test_redirect_to_homepage_is_generic(self):
        checks = {"https://acme.eu/prices/7": self.blocked("https://acme.eu/")}
        self.assertEqual(price_verdict(self.recs["M7"], checks), "generic_landing")


if __name__ == "__main__":
    unittest.main()
