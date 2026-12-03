"""Agregado por marca a partir de data/snapshot.json.

Métricas (solo lo declarado en EPREL, sin visitar los enlaces):
- models: modelos (última versión de cada uno);
- url_pct[campo]: % con una URL en ese campo;
- specific_pct[campo]: % cuya URL lleva a una página concreta o a un PDF
  (ni portada ni contacto/login);
- prices_specific_pct: lo mismo para el enlace de precios, la métrica que ordena;
- own_prices_pct: % cuyo enlace de precios es concreto y propio del modelo (ningún otro
  modelo de la marca usa la misma URL);
- same_url_pct: % con la misma URL en los tres campos;
- generic_prices_pct: % cuyo enlace de precios es una portada o contacto/login;
- class_declared_pct y classes: clase de reparabilidad declarada (A-E).

Con la caché del comprobador (data/linkcheck.json), además:
- broken_any_pct: % con algún enlace roto confirmado (dos pasadas; un "unreachable" solo
  si el dominio no existe o el certificado ha caducado, ver DEAD_ERRORS);
- prices_shown_pct: % cuyo enlace de precios abre y enseña importes en euros, siempre
  que sea concreto o lleve a un sitio dedicado a precios o recambios (PRICE_SITE): la
  portada de una tienda con precios de electrodomésticos no cuenta;
- prices_lands_generic_pct: % cuyo enlace de precios, tras las redirecciones, acaba en
  una portada o contacto, o en la misma página a la que llevan LANDING_SHARED o más
  URL declaradas distintas (p. ej. un selector de país);
- prices_checked_pct: % cuyo enlace de precios se pudo mirar (abrió y se leyó).

Orden: prices_specific_pct (desc), own_prices_pct (desc), same_url_pct (asc), models (desc).
"""
from collections import Counter, defaultdict

LINK_KEYS = ("prices", "repair", "parts")
URLISH = ("url", "marketplace")
SPECIFIC = ("page", "pdf")
GENERIC = ("homepage", "contact")
MIN_MODELS_RANKED = 5


def _pct(n, total):
    return round(100.0 * n / total, 1) if total else 0.0


def _display_name(names):
    c = Counter(n for n in names if n)
    if not c:
        return "Unknown"
    top = max(c.values())
    return sorted(n for n, k in c.items() if k == top)[0]


def _is_specific(rec, key):
    ln = rec["links"][key]
    return ln["kind"] in URLISH and ln.get("depth") in SPECIFIC


BROKEN = ("not_found", "http_error", "unreachable")
LANDING_SHARED = 5
PRICE_SITE = ("price", "prices", "preise", "prix", "precios", "prezzi", "parts", "spare", "ersatzteil")


def _price_site(url):
    host = (url or "").split("/")[2].lower() if "//" in (url or "") else ""
    return any(w in host for w in PRICE_SITE)


def landing_counts(linkcheck):
    """Cuántas URL declaradas distintas acaban en cada URL final."""
    c = Counter()
    for url, v in (linkcheck or {}).items():
        fin = _landing(v)
        if fin:
            c[_strip(fin)] += 1
    return c


def _landing(c):
    """URL donde acaba un enlace: la final si abrió, o la última redirección vista si el
    destino no contestó (state blocked con redirected_to)."""
    if c.get("state") == "ok":
        return c.get("final_url")
    if c.get("state") == "blocked":
        return c.get("redirected_to")
    return None


def _strip(url):
    return url.split("#")[0].split("?")[0].rstrip("/").lower()


def lands_generic(linkcheck, ln, landings):
    from .normalize import link_depth
    c = _check(linkcheck, ln)
    fin = _landing(c)
    if not fin:
        return False
    if link_depth(fin) in GENERIC:
        return True
    return _strip(fin) != _strip(ln["url"]) and landings.get(_strip(fin), 0) >= LANDING_SHARED


def _check(linkcheck, ln):
    return (linkcheck or {}).get(ln.get("url") or "", {}) if ln.get("url") else {}


# Un "unreachable" solo cuenta como roto si el fallo no puede ser un muro anti-robots:
# el dominio no existe o el certificado está caducado o es de otro dominio. Los timeouts y
# los fallos de TLS ambiguos (p. ej. Electrolux, que no contesta a la caja ni a otros
# robots pero sí a un navegador) se tratan como "no verificable".
DEAD_ERRORS = ("gaierror", "certificate has expired", "Hostname mismatch")


def dead_unreachable(c):
    err = c.get("error") or ""
    return any(e in err for e in DEAD_ERRORS)


def _broken(linkcheck, ln):
    c = _check(linkcheck, ln)
    if c.get("state") not in BROKEN or c.get("fail_streak", 1) < 2:
        return False
    return c.get("state") != "unreachable" or dead_unreachable(c)


def _stats(recs, linkcheck=None):
    n = len(recs)
    classes = Counter(r.get("repairability_class") for r in recs if r.get("repairability_class"))
    out = {
        "models": n,
        "url_pct": {k: _pct(sum(r["links"][k]["kind"] in URLISH for r in recs), n) for k in LINK_KEYS},
        "specific_pct": {k: _pct(sum(_is_specific(r, k) for r in recs), n) for k in LINK_KEYS},
        "prices_specific_pct": _pct(sum(_is_specific(r, "prices") for r in recs), n),
        "generic_prices_pct": _pct(sum(r["links"]["prices"].get("depth") in GENERIC for r in recs), n),
        "own_prices_pct": _pct(sum(r.get("prices_shared_by") == 1 and _is_specific(r, "prices") for r in recs), n),
        "same_url_pct": _pct(sum(bool(r.get("same_url")) for r in recs), n),
        "depths": {k: dict(Counter(r["links"][k].get("depth") or r["links"][k]["kind"] for r in recs))
                   for k in LINK_KEYS},
        "class_declared_pct": _pct(sum(classes.values()), n),
        "classes": dict(sorted(classes.items())),
    }
    if linkcheck is not None:
        pr = [_check(linkcheck, r["links"]["prices"]) for r in recs]
        landings = landing_counts(linkcheck)
        out["prices_lands_generic_pct"] = _pct(sum(lands_generic(linkcheck, r["links"]["prices"], landings)
                                                   for r in recs), n)
        out["broken_any_pct"] = _pct(sum(any(_broken(linkcheck, r["links"][k]) for k in LINK_KEYS) for r in recs), n)
        out["prices_checked_pct"] = _pct(sum(bool(c.get("content")) for c in pr), n)
        out["prices_shown_pct"] = _pct(sum(shows_prices(r, c) for r, c in zip(recs, pr)), n)
        out["prices_content"] = dict(Counter(c.get("content") or c.get("state") or "not_checked" for c in pr))
    return out


def aggregate(records, linkcheck=None):
    groups = defaultdict(list)
    for r in records:
        groups[r["brand_key"]].append(r)
    brands = []
    for key, recs in groups.items():
        b = {"brand_key": key, "brand": _display_name(r["brand"] for r in recs)}
        b.update(_stats(recs, linkcheck))
        b["ranked"] = b["models"] >= MIN_MODELS_RANKED
        brands.append(b)
    brands.sort(key=lambda b: (-b.get("prices_shown_pct", 0), -b["prices_specific_pct"], -b["own_prices_pct"], b["same_url_pct"], -b["models"], b["brand_key"]))
    return brands


def totals(records, linkcheck=None):
    out = _stats(records, linkcheck)
    out["brands"] = len({r["brand_key"] for r in records})
    return out


def shows_prices(rec, c):
    """El enlace de precios abre, enseña importes y es concreto o de un sitio de precios."""
    ln = rec["links"]["prices"]
    return c.get("content") == "prices" and (
        _is_specific(rec, "prices") or _price_site(c.get("final_url")) or _price_site(ln.get("url")))


def price_verdict(rec, linkcheck, landings=None):
    """Veredicto del enlace de precios de un modelo, para la ficha de marca.

    Devuelve uno de: missing, broken, generic_landing, shows_prices, login,
    pdf_unreadable, no_prices, blocked, unchecked.
    """
    ln = rec["links"]["prices"]
    if ln["kind"] not in URLISH or not ln.get("url"):
        return "missing"
    c = _check(linkcheck, ln)
    if not c:
        return "unchecked"
    if _broken(linkcheck, ln):
        return "broken"
    if landings is None:
        landings = landing_counts(linkcheck)
    if c.get("state") == "ok" and shows_prices(rec, c):
        return "shows_prices"
    if ln.get("depth") in GENERIC or lands_generic(linkcheck, ln, landings):
        return "generic_landing"
    if c.get("state") != "ok":
        return "blocked" if c.get("state") == "blocked" else "unchecked"
    return c.get("content") or "unchecked"
