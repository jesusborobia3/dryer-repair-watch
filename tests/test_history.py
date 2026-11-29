import json
import os
import tempfile
import unittest

import drw.checklinks as cl
from drw.build import build
from drw.history import changes, delta, iso_week, load_history, record, series, summarize
from drw.normalize import normalize
from tests.test_normalize import hit


def week(w, shown, brands):
    return {"week": w, "totals": {"models": 10, "prices_shown_pct": shown},
            "brands": {k: {"prices_shown_pct": v} for k, v in brands.items()}}


class History(unittest.TestCase):
    def test_iso_week(self):
        self.assertEqual(iso_week("2026-11-29T17:00:00Z"), "2026-W48")
        self.assertEqual(iso_week("2026-11-30T05:17:00Z"), "2026-W49")
        self.assertEqual(iso_week("2027-01-01"), "2026-W53")

    def test_summary_keeps_ranked_brands_only(self):
        recs = normalize([hit(i) for i in range(1, 6)] + [hit(9, supplierOrTrademark="Tiny")])
        s = summarize(recs, "2026-11-29T00:00:00Z")
        self.assertEqual(s["week"], "2026-W48")
        self.assertEqual(s["totals"]["models"], 6)
        self.assertEqual(list(s["brands"]), ["acme"])
        self.assertFalse(s["links_checked"])
        self.assertNotIn("prices_shown_pct", s["totals"])
        checks = {"https://acme.eu/prices/1": {"state": "ok", "final_url": "https://acme.eu/prices/1",
                                               "content": "prices", "fail_streak": 0}}
        s = summarize(recs, "2026-11-29T00:00:00Z", checks)
        self.assertTrue(s["links_checked"])
        self.assertEqual(s["brands"]["acme"]["prices_shown_pct"], 20.0)

    def test_same_week_overwrites_and_ignores_other_files(self):
        recs = normalize([hit(i) for i in range(1, 6)])
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "s.json")
            hist = os.path.join(d, "history")
            for ts in ("2026-11-30T05:00:00Z", "2026-12-01T05:00:00Z", "2026-12-07T05:00:00Z"):
                with open(snap, "w") as f:
                    json.dump({"fetched_at": ts, "records": recs}, f)
                record(snap, hist, os.path.join(d, "missing.json"))
            with open(os.path.join(hist, "notes.txt"), "w") as f:
                f.write("x")
            h = load_history(hist)
            self.assertEqual([x["week"] for x in h], ["2026-W49", "2026-W50"])
            self.assertEqual(h[0]["fetched_at"], "2026-12-01T05:00:00Z")

    def test_series_delta_and_changes(self):
        h = [week("2026-W48", 10.0, {"a": 50.0, "b": 0.0, "gone": 5.0}),
             week("2026-W49", 12.5, {"a": 20.0, "b": 0.5, "c": 90.0})]
        self.assertEqual(series(h, "prices_shown_pct"), [("2026-W48", 10.0), ("2026-W49", 12.5)])
        self.assertEqual(delta(h, "prices_shown_pct"), 2.5)
        self.assertEqual(delta(h, "prices_shown_pct", "a"), -30.0)
        self.assertIsNone(delta(h, "prices_shown_pct", "c"))
        self.assertEqual(changes(h), [("a", 50.0, 20.0)])  # b se mueve menos de 1 punto; c y gone no cuentan
        self.assertEqual(changes(h[:1]), [])


class BuildWithHistory(unittest.TestCase):
    def test_site_shows_weeks_and_moves(self):
        recs = normalize([hit(i) for i in range(1, 6)])
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "s.json")
            with open(snap, "w") as f:
                json.dump({"fetched_at": "2026-12-07T05:00:00Z", "source": "EPREL", "records": recs}, f)
            hist = os.path.join(d, "history")
            os.makedirs(hist)
            for w in (week("2026-W49", 10.0, {"acme": 0.0}), week("2026-W50", 20.0, {"acme": 20.0})):
                with open(os.path.join(hist, w["week"] + ".json"), "w") as f:
                    json.dump(w, f)
            out = os.path.join(d, "site")
            build(snap, out, None, hist)
            html = open(os.path.join(out, "index.html")).read()
            self.assertIn("Week by week", html)
            self.assertLess(html.index("2026-W50"), html.index("2026-W49"))  # la más reciente arriba
            self.assertIn('href="brand/acme.html">Acme</a>: 0.0% → 20.0%', html)
            data = json.load(open(os.path.join(out, "data", "brands.json")))
            self.assertEqual([x["week"] for x in data["history"]], ["2026-W49", "2026-W50"])

    def test_no_history_no_section(self):
        recs = normalize([hit(1)])
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, "s.json")
            with open(snap, "w") as f:
                json.dump({"fetched_at": "2026-12-07", "source": "EPREL", "records": recs}, f)
            out = os.path.join(d, "site")
            build(snap, out, None, os.path.join(d, "nope"))
            self.assertNotIn("Week by week", open(os.path.join(out, "index.html")).read())


class Budget(unittest.TestCase):
    def test_stops_when_time_is_up_and_resumes(self):
        t = [0.0]

        def checker(url, want):
            t[0] += 10
            return {"state": "ok", "code": 200, "final_url": url, "error": None, "content": None}

        urls = [f"https://h{i}/x" for i in range(5)]
        cache = {"checked": {}}
        n = cl.run(urls, cache, checker=checker, sleep=lambda s: None, budget=25, clock=lambda: t[0])
        self.assertEqual(n, 3)
        self.assertEqual(cache["budget_stopped"], 2)
        n = cl.run(urls, cache, checker=checker, sleep=lambda s: None, budget=100, clock=lambda: t[0])
        self.assertEqual(n, 2)
        self.assertEqual(len(cache["checked"]), 5)
        self.assertNotIn("budget_stopped", cache)


if __name__ == "__main__":
    unittest.main()
