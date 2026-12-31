"""Genera la web estática en site/ a partir de data/snapshot.json y la caché de enlaces.

    python3 -m drw.build [snapshot] [salida] [caché]

Sin dependencias. El contenido va en HTML (se lee sin JavaScript); sort.js solo
añade la ordenación de tablas.
"""
import csv
import json
import os
import shutil
import sys
from html import escape

from .aggregate import (LINK_KEYS, MIN_MODELS_RANKED, aggregate, landing_counts,
                        price_verdict, totals)
from .history import changes, load_history

EPREL_SHEET = "https://eprel.ec.europa.eu/screen/product/tumbledryers20232534/{}"
LINK_LABEL = {"prices": "Spare-part prices", "repair": "Repair instructions", "parts": "Parts availability"}
DEPTH_LABEL = {"homepage": "site root", "contact": "contact / login", "pdf": "PDF", "page": "page"}
KIND_LABEL = {"marketplace": "marketplace", "manual": "“see manual”", "placeholder": "placeholder",
              "empty": "empty", "other": "other text"}
VERDICT_LABEL = {
    "shows_prices": "shows prices", "generic_landing": "ends on a generic page",
    "no_prices": "no prices found", "login": "asks for login", "pdf_unreadable": "PDF, not readable",
    "broken": "broken", "blocked": "blocks robots", "unchecked": "not checked yet", "missing": "no link",
}
VERDICT_CLASS = {"shows_prices": "ok", "generic_landing": "bad", "broken": "bad", "missing": "bad",
                 "no_prices": "warn", "login": "warn"}
TECH_LABEL = {
    "ELECTRIC_HEAT_PUMP_CONDENSER": "heat pump", "ELECTRIC_CONVENTIONAL_CONDENSER": "condenser",
    "ELECTRIC_AIR_VENTED": "vented", "GAS_FIRED_AIR_VENTED": "gas, vented",
}
HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")


def e(x):
    return escape("" if x is None else str(x), quote=True)


def _pct(x):
    return "–" if x is None else f"{x}%"


def page(title, body, root=""):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} · DryerRepairWatch</title>
<meta name="description" content="Where the mandatory spare-part price links of EU tumble dryers in EPREL actually lead, and which repairability class each brand declares.">
<link rel="stylesheet" href="{root}style.css">
</head><body>
<header><a class="home" href="{root}index.html">DryerRepairWatch</a>
<nav><a href="{root}index.html">Ranking</a> <a href="{root}about.html">Method</a> <a href="{root}data/brands.json">JSON</a> <a href="{root}data/brands.csv" download>CSV</a></nav></header>
<main>
{body}
</main>
<footer>Data: <a href="https://eprel.ec.europa.eu/">EPREL</a>, © European Union. This site only reports what manufacturers declared and where their links lead; it does not say that anyone breaks the law. Code: MIT.</footer>
<script src="{root}sort.js"></script>
<script data-goatcounter="https://jesusbs14.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body></html>
"""


def _classes(b):
    if not b["classes"]:
        return "–"
    return " ".join(f"{k}:{v}" for k, v in b["classes"].items())


def brand_table(brands, checked, root=""):
    head = ("<tr><th>Brand</th><th data-type=num>Models</th>"
            + ("<th data-type=num title=\"Price link opens and shows euro amounts on a model or spare-parts page\">Shows prices</th>"
               "<th data-type=num title=\"After redirects, the price link ends on a site root, a contact page or a page shared by many links (e.g. a country picker)\">Ends generic</th>"
               "<th data-type=num title=\"At least one of the three links failed on two checks\">Broken link</th>" if checked else "")
            + "<th data-type=num title=\"The declared price URL is a page or PDF, not a site root or contact page\">Price link: specific</th>"
            + "<th data-type=num title=\"No other model of the brand uses the same price URL\">Own per model</th>"
            + "<th data-type=num title=\"Same URL for prices, repair instructions and parts\">Same URL ×3</th>"
            + "<th data-type=num>Class declared</th><th>Classes</th></tr>")
    rows = []
    for b in brands:
        cells = [f'<td><a href="{root}brand/{e(b["brand_key"])}.html">{e(b["brand"])}</a></td>',
                 f'<td>{b["models"]}</td>']
        if checked:
            cells += [f'<td>{_pct(b.get("prices_shown_pct"))}</td>',
                      f'<td>{_pct(b.get("prices_lands_generic_pct"))}</td>',
                      f'<td>{_pct(b.get("broken_any_pct"))}</td>']
        cells += [f'<td>{_pct(b["prices_specific_pct"])}</td>', f'<td>{_pct(b["own_prices_pct"])}</td>',
                  f'<td>{_pct(b["same_url_pct"])}</td>', f'<td>{_pct(b["class_declared_pct"])}</td>',
                  f'<td>{e(_classes(b))}</td>']
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return f'<table class="sortable"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table>'


def ranking_page(records, fetched_at, checks=None, checked_at=None, coverage=None):
    brands = aggregate(records, checks)
    t = totals(records, checks)
    ck = checks is not None
    check_line = ""
    if ck:
        cov = f" · {coverage}% of distinct URLs checked so far" if coverage is not None and coverage < 100 else ""
        check_line = (f'<p class="stats">Links checked {e((checked_at or "")[:10]) or "(first pass in progress)"}: '
                      f'<b>{t["prices_shown_pct"]}%</b> of models have a price link that shows prices · '
                      f'<b>{t["prices_lands_generic_pct"]}%</b> end on a generic page · '
                      f'<b>{t["broken_any_pct"]}%</b> have a broken link{cov}</p>')
    ranked = [b for b in brands if b["ranked"]]
    small = [b for b in brands if not b["ranked"]]
    body = f"""<h1>Tumble dryers: where the repair links in EPREL lead</h1>
<p class="lead">Since July 2025 every tumble dryer sold in the EU needs an EPREL sheet with three links:
indicative pre-tax prices of spare parts, repair instructions and spare-part availability (Regulation (EU) 2023/2534).
From 1 January 2027 the energy label also shows a repairability class. This table shows, brand by brand,
whether the price link leads to actual prices or to a home page, a contact form or a country picker.</p>
<p class="stats"><b>{t["models"]}</b> models from <b>{t["brands"]}</b> brands ·
<b>{t["prices_specific_pct"]}%</b> declare a specific price page or PDF · <b>{t["own_prices_pct"]}%</b> one of their own ·
<b>{t["same_url_pct"]}%</b> use one URL for all three · <b>{t["class_declared_pct"]}%</b> declare a repairability class · snapshot {e(fetched_at[:10])}</p>
{check_line}
<h2>Brands with {MIN_MODELS_RANKED} or more models</h2>
{brand_table(ranked, ck)}
<h2>Brands with fewer than {MIN_MODELS_RANKED} models</h2>
{brand_table(small, ck)}
<p class="note">Hover a column header for its definition. “Shows prices” means the page answered and contained euro amounts;
it does not check that the amounts are the ones the rule asks for. See <a href="about.html">Method</a>.</p>"""
    return page("Ranking", body), brands, t


def _link_cell(rec, key):
    ln = rec["links"][key]
    if ln["kind"] in ("url", "marketplace") and ln.get("url"):
        label = DEPTH_LABEL.get(ln.get("depth"), KIND_LABEL.get(ln["kind"], "link"))
        return f'<td><a href="{e(ln["url"])}" rel="nofollow noopener">{e(label)}</a></td>'
    return f'<td class="miss">{e(KIND_LABEL.get(ln["kind"], ln["kind"]))}</td>'


def brand_page(recs, checks=None, landings=None):
    b = aggregate(recs, checks)[0]
    rows = []
    for r in sorted(recs, key=lambda r: r.get("model") or ""):
        cells = [f'<td><a href="{EPREL_SHEET.format(e(r["eprel_id"]))}" rel="nofollow noopener">{e(r["model"])}</a></td>',
                 f'<td>{e(TECH_LABEL.get(r.get("technology"), (r.get("technology") or "–").lower()))}</td>',
                 f'<td>{e(r.get("energy_class") or "–")}</td>', f'<td>{e(r.get("repairability_class") or "–")}</td>']
        cells += [_link_cell(r, k) for k in LINK_KEYS]
        if checks is not None:
            v = price_verdict(r, checks, landings)
            cells.append(f'<td><span class="st st-{VERDICT_CLASS.get(v, "na")}">{e(VERDICT_LABEL[v])}</span></td>')
        cells.append(f'<td>{"yes" if r.get("same_url") else "no"}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    head = ("<tr><th>Model</th><th>Type</th><th>Energy</th><th>Repair class</th>"
            + "".join(f"<th>{e(LINK_LABEL[k])}</th>" for k in LINK_KEYS)
            + ("<th>Price link result</th>" if checks is not None else "")
            + "<th>Same URL ×3</th></tr>")
    summary = (f'<p class="stats"><b>{b["models"]}</b> models · price link specific {_pct(b["prices_specific_pct"])} · '
               f'own per model {_pct(b["own_prices_pct"])} · same URL ×3 {_pct(b["same_url_pct"])}'
               + (f' · shows prices {_pct(b.get("prices_shown_pct"))} · ends generic {_pct(b.get("prices_lands_generic_pct"))}'
                  if checks is not None else "") + "</p>")
    body = (f"<h1>{e(b['brand'])}</h1>{summary}<p>Model names link to the official EPREL sheet. "
            "Link labels show what the declared URL looks like; “Price link result” is what the checker found after following it.</p>"
            f'<table class="sortable"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table>')
    return page(b["brand"], body, root="../")


ABOUT = """<h1>Method</h1>
<p>The script downloads every public EPREL sheet in the product group <code>tumbledryers20232534</code>
(Regulation (EU) 2023/2534), keeps the latest version of each model and reads three fields:
<code>webLinkPretaxPrices</code>, <code>webLinkRepairInstructions</code> and <code>webLinkInfoSparePartsAvailability</code>,
plus the energy class, the technology and, where declared, the repairability class.</p>
<h2>What the declared URL looks like</h2>
<p>Each value is classified as a URL, a marketplace link, “see manual”, a placeholder (<code>/</code>, <code>N/A</code>…), empty or other text.
URLs get a depth: <b>site root</b> (domain or language root), <b>contact / login</b>, <b>PDF</b> or <b>page</b>.
“Price link: specific” counts pages and PDFs. “Own per model” counts specific price links that no other model of the same brand uses.
“Same URL ×3” counts models that give one URL for prices, repair instructions and parts.</p>
<h2>Where it actually leads</h2>
<p>Each distinct URL is requested (GET, following redirects, a pause between requests to the same site, at most 60 seconds per request).
For pages that open, the checker reads the text and looks for euro amounts and for login forms; PDFs are read when their text can be extracted.</p>
<ul>
<li><b>Shows prices</b>: the price link opens, the page contains euro amounts, and it is a specific page or a site dedicated to prices or spare parts.
A shop home page full of appliance prices does not count.</li>
<li><b>Ends generic</b>: after redirects the price link ends on a site root or contact page, or on a page that five or more different declared URLs end on
(for example, per-model links that all redirect to the same country picker).</li>
<li><b>Broken link</b>: one of the three links answered 404 or another error code, or its domain does not exist or has an expired or wrong certificate, on two checks at least 20 hours apart.
Servers that refuse robots (401, 403, 429) or simply time out count as “blocks robots”, not as broken: some big brands (Electrolux, AEG) do not answer automated checks at all.</li>
</ul>
<p>Brands with fewer than five models are listed separately. Brand names typed differently in EPREL are merged with a short reviewed list in <code>drw/brands.py</code>.</p>
<p>EPREL sheets include the contact details of the person who registered them. This project never stores them.</p>
<p>This is a heuristic. It describes what manufacturers declared and where the links lead on the day they were checked.
It does not check compliance and does not say that any company breaks the law.</p>
<h2 id="source">Source and reuse</h2>
<p>Data: <a href="https://eprel.ec.europa.eu/">EPREL</a>, the European Product Registry for Energy Labelling, © European Union,
reused under <a href="https://commission.europa.eu/legal-notice_en">the Commission's reuse policy</a> (CC BY 4.0).
Changes made here: only the fields listed above are kept, brand names are merged and the figures are aggregated by brand.</p>
<p>As EPREL's public data disclaimer says, the information for each model “has been provided directly by the suppliers, who are solely responsible for its accuracy”,
and national market surveillance authorities enforce compliance. If you think a sheet is wrong, report it to
<a href="https://ec.europa.eu/docsroom/documents/48955">the competent national authority</a> (sector 23, “Eco-design and energy labelling”).</p>"""


HIST_COLS = (("models", "Models"), ("prices_shown_pct", "Shows prices"),
             ("prices_lands_generic_pct", "Ends generic"), ("broken_any_pct", "Broken link"),
             ("prices_specific_pct", "Price link: specific"), ("class_declared_pct", "Class declared"))


def history_section(history, names=None):
    """Tabla semana a semana de los totales y marcas que cambiaron desde la semana anterior."""
    if not history:
        return ""
    names = names or {}
    head = "<tr><th>Week</th>" + "".join(f"<th data-type=num>{e(l)}</th>" for _, l in HIST_COLS) + "</tr>"
    rows = []
    for h in reversed(history):
        t = h.get("totals", {})
        cells = [f"<td>{e(h['week'])}</td>"]
        for k, _ in HIST_COLS:
            v = t.get(k)
            cells.append(f"<td>{'–' if v is None else (v if k == 'models' else _pct(v))}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    ch = changes(history)
    if len(history) < 2:
        moves = "<p class=\"note\">Changes per brand appear from the second week.</p>"
    elif not ch:
        moves = "<p class=\"note\">No brand moved by one point or more in “Shows prices” since last week.</p>"
    else:
        items = "".join(f'<li><a href="brand/{e(k)}.html">{e(names.get(k, k))}</a>: {_pct(a)} → {_pct(b)}</li>'
                        for k, a, b in ch)
        moves = f"<p>“Shows prices” moved since last week:</p><ul>{items}</ul>"
    return (f'<h2>Week by week</h2><table class="sortable"><thead>{head}</thead>'
            f'<tbody>{"".join(rows)}</tbody></table>{moves}')


def load_checks(path, records=None):
    """Devuelve (checked, updated_at, % de URL distintas ya miradas)."""
    if not path or not os.path.exists(path):
        return None, None, None
    with open(path, encoding="utf-8") as f:
        c = json.load(f)
    checked = c.get("checked") or {}
    coverage = None
    if records is not None:
        urls = {r["links"][k]["url"] for r in records for k in LINK_KEYS if r["links"][k].get("url")}
        coverage = round(100.0 * sum(u in checked for u in urls) / len(urls), 1) if urls else None
    return checked, c.get("updated_at"), coverage


def build(snapshot_path, out_dir, checks_path=None, history_dir=None):
    with open(snapshot_path, encoding="utf-8") as f:
        snap = json.load(f)
    records = snap["records"]
    checks, checked_at, coverage = load_checks(checks_path, records)
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "brand"))
    os.makedirs(os.path.join(out_dir, "data"))
    html, brands, t = ranking_page(records, snap["fetched_at"], checks, checked_at, coverage)
    history = load_history(history_dir)
    hist = history_section(history, {b["brand_key"]: b["brand"] for b in brands})
    if hist:
        html = html.replace('<p class="note">Hover', hist + '\n<p class="note">Hover', 1)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    landings = landing_counts(checks) if checks is not None else None
    by_brand = {}
    for r in records:
        by_brand.setdefault(r["brand_key"], []).append(r)
    for key, recs in by_brand.items():
        with open(os.path.join(out_dir, "brand", f"{key}.html"), "w", encoding="utf-8") as f:
            f.write(brand_page(recs, checks, landings))
    with open(os.path.join(out_dir, "about.html"), "w", encoding="utf-8") as f:
        f.write(page("Method", ABOUT))
    data = {"fetched_at": snap["fetched_at"], "links_checked_at": checked_at, "links_coverage_pct": coverage,
            "source": snap["source"], "regulation": snap.get("regulation"), "totals": t, "brands": brands,
            "history": [{"week": h["week"], "fetched_at": h.get("fetched_at"), "totals": h.get("totals", {})}
                        for h in history]}
    with open(os.path.join(out_dir, "data", "brands.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "data", "brands.csv"), "w", encoding="utf-8", newline="") as f:
        if brands:
            writer = csv.DictWriter(f, fieldnames=list(brands[0]))
            writer.writeheader()
            for brand in brands:
                # Keep nested breakdowns in one cell and preserve JSON booleans and nulls.
                writer.writerow({key: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                                 for key, value in brand.items()})
    for name in ("style.css", "sort.js"):
        shutil.copy(os.path.join(STATIC, name), out_dir)
    return len(by_brand)


if __name__ == "__main__":
    snap = sys.argv[1] if len(sys.argv) > 1 else "data/snapshot.json"
    out = sys.argv[2] if len(sys.argv) > 2 else "site"
    chk = sys.argv[3] if len(sys.argv) > 3 else "data/linkcheck.json"
    hist = sys.argv[4] if len(sys.argv) > 4 else "data/history"
    n = build(snap, out, chk, hist)
    print(f"site/ built: {n} brand pages")
