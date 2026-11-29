import unittest
import urllib.error
import zlib

from drw import checklinks as cl


class StateTest(unittest.TestCase):
    def test_codes(self):
        self.assertEqual(cl.state_for_code(200), "ok")
        self.assertEqual(cl.state_for_code(410), "not_found")
        self.assertEqual(cl.state_for_code(429), "blocked")
        self.assertEqual(cl.state_for_code(302), "blocked")
        self.assertEqual(cl.state_for_code(503), "http_error")

    def test_head_then_get_for_plain_links(self):
        calls = []

        def opener(url, method, max_read):
            calls.append(method)
            if method == "HEAD":
                raise urllib.error.HTTPError(url, 405, "no", {}, None)
            return 200, url, b"", "text/html"

        r = cl.check_url("https://a.test/", False, opener)
        self.assertEqual(r["state"], "ok")
        self.assertIsNone(r["content"])
        self.assertEqual(calls, ["HEAD", "GET"])

    def test_price_links_go_straight_to_get_and_read_more(self):
        seen = []

        def opener(url, method, max_read):
            seen.append((method, max_read))
            return 200, url, "<td>Filtro</td><td>12,50 €</td>".encode(), "text/html; charset=utf-8"

        r = cl.check_url("https://a.test/p", True, opener)
        self.assertEqual(r["content"], "prices")
        self.assertEqual(seen, [("GET", cl.MAX_READ_PRICES)])

    def test_unreachable(self):
        def opener(url, method, max_read):
            raise urllib.error.URLError(OSError("Name or service not known"))
        r = cl.check_url("https://nope.test/", True, opener)
        self.assertEqual(r["state"], "unreachable")
        self.assertIsNone(r["content"])


class ContentTest(unittest.TestCase):
    def c(self, body, ctype="text/html", final="https://a.test/parts"):
        return cl.classify_content(body if isinstance(body, bytes) else body.encode(), ctype, final)

    def test_price_formats(self):
        for s in ("€ 9.99", "9,99 €", "EUR 1.234,56", "1 234,00&nbsp;&euro;", "&#8364;45.00", "45,00 EUR"):
            self.assertEqual(self.c(f"<p>{s}</p>"), "prices", s)

    def test_no_prices(self):
        self.assertEqual(self.c("<p>Call us for a quote. Model 2023/2534, 9 kg</p>"), "no_prices")
        # Un número sin moneda o una moneda sin importe no cuentan.
        self.assertEqual(self.c("<p>Prices in € on request. Ref 12.50</p>"), "no_prices")

    def test_login(self):
        self.assertEqual(self.c('<form><input name=p type="password"></form> 9,99 €'), "login")
        self.assertEqual(self.c("<p>hi</p>", final="https://shop.test/account/login?next=/"), "login")

    def test_pdf(self):
        stream = zlib.compress(b"BT (Heizelement 39,90 EUR) Tj ET")
        pdf = b"%PDF-1.4\n1 0 obj<<>>stream\n" + stream + b"endstream\n"
        self.assertEqual(self.c(pdf, "application/pdf"), "prices")
        self.assertEqual(self.c(b"%PDF-1.7\n<</Font>>", "application/octet-stream"), "pdf_unreadable")

    def test_other_types(self):
        self.assertEqual(self.c(b"\x89PNG", "image/png"), "other")


class RunTest(unittest.TestCase):
    def test_collect_marks_price_urls(self):
        recs = [{"links": {"prices": {"url": "https://a/p"}, "repair": {"url": "https://a/r"},
                           "parts": {"url": None}}},
                {"links": {"prices": {"url": None}, "repair": {"url": "https://a/p"}, "parts": {}}}]
        urls, prices = cl.collect_urls(recs)
        self.assertEqual(urls, ["https://a/p", "https://a/r"])
        self.assertEqual(prices, {"https://a/p"})

    def test_interleave(self):
        out = cl.interleave_hosts(["https://a/1", "https://a/2", "https://b/1"])
        self.assertEqual(out, ["https://a/1", "https://b/1", "https://a/2"])

    def test_two_failures_to_confirm_and_resume_saves(self):
        cache, saves = {"checked": {}}, []
        bad = lambda url, want: {"state": "not_found", "code": 404, "final_url": None,
                                 "error": None, "content": None}
        kw = dict(checker=bad, sleep=lambda s: None)
        old_every, cl.SAVE_EVERY = cl.SAVE_EVERY, 1
        try:
            cl.run(["https://a/x"], cache, now=1000, save=saves.append, **kw)
        finally:
            cl.SAVE_EVERY = old_every
        self.assertEqual(cache["checked"]["https://a/x"]["fail_streak"], 1)
        self.assertEqual(len(saves), 1)
        # Antes de RECHECK_HOURS no se repite; después sí y queda confirmado.
        self.assertEqual(cl.run(["https://a/x"], cache, now=1000 + 3600, **kw), 0)
        cl.run(["https://a/x"], cache, now=1000 + cl.RECHECK_HOURS * 3600 + 1, **kw)
        self.assertEqual(cache["checked"]["https://a/x"]["fail_streak"], 2)

    def test_price_url_without_content_is_rechecked(self):
        cache = {"checked": {"https://a/p": {"state": "ok", "checked_ts": 1000, "content": None}}}
        got = []
        ok = lambda url, want: got.append(want) or {"state": "ok", "code": 200, "final_url": url,
                                                    "error": None, "content": "prices"}
        cl.run(["https://a/p"], cache, {"https://a/p"}, now=2000, checker=ok, sleep=lambda s: None)
        self.assertEqual(got, [True])
        self.assertEqual(cache["checked"]["https://a/p"]["content"], "prices")

    def test_limit(self):
        cache = {"checked": {}}
        ok = lambda url, want: {"state": "ok", "code": 200, "final_url": url, "error": None, "content": None}
        n = cl.run(["https://a/1", "https://b/1", "https://c/1"], cache, limit=2, checker=ok,
                   sleep=lambda s: None)
        self.assertEqual(n, 2)
        self.assertEqual(len(cache["checked"]), 2)


if __name__ == "__main__":
    unittest.main()


class HardTimeoutTest(unittest.TestCase):
    def test_slow_server_becomes_unreachable(self):
        import time
        old_t, old_do = cl.HARD_TIMEOUT, cl._do_request
        cl.HARD_TIMEOUT = 1
        cl._do_request = lambda url, method, max_read: time.sleep(5)
        try:
            r = cl.check_url("https://slow.test/", True)
        finally:
            cl.HARD_TIMEOUT, cl._do_request = old_t, old_do
        self.assertEqual(r["state"], "unreachable")
        self.assertIn("TimeoutError", r["error"])


class HostGiveUpTest(unittest.TestCase):
    def test_throttled_host_is_left_untouched(self):
        prev = {"state": "ok", "code": 200, "checked_ts": 0, "content": "no_prices", "fail_streak": 0}
        cache = {"checked": {"https://a/0": dict(prev)}}
        calls = []

        def checker(url, want):
            calls.append(url)
            if url.startswith("https://a/"):
                return {"state": "unreachable", "code": None, "final_url": None, "error": "TimeoutError", "content": None}
            return {"state": "ok", "code": 200, "final_url": url, "error": None, "content": None}

        urls = [f"https://a/{i}" for i in range(10)] + ["https://b/1"]
        cl.run(urls, cache, now=10 ** 9, checker=checker, sleep=lambda s: None)
        a_calls = [u for u in calls if u.startswith("https://a/")]
        self.assertEqual(len(a_calls), cl.HOST_GIVEUP)
        self.assertEqual(cache["checked"]["https://a/0"]["state"], "ok")  # valor previo restaurado
        self.assertFalse(any(k.startswith("https://a/") and k != "https://a/0" for k in cache["checked"]))
        self.assertIn("https://b/1", cache["checked"])
        self.assertEqual(cache["skipped_hosts"], ["a"])


def test_trace_stops_before_known_silent_host():
    from drw.checklinks import trace_redirects
    asked = []
    hops = {"https://a.eu/1": "https://shop.x.com/p/1",
            "https://shop.x.com/p/1": "https://www.x.com/shop/"}

    def hop(u):
        asked.append(u)
        if u in hops:
            return 302, hops[u]
        raise TimeoutError("silent")

    chain = trace_redirects("https://a.eu/1", hop=hop,
                            stop=lambda u: u.startswith("https://www.x.com"))
    assert chain == ["https://shop.x.com/p/1", "https://www.x.com/shop/"]
    assert "https://www.x.com/shop/" not in asked
