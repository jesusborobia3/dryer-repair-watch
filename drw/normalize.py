"""Normaliza las fichas de secadoras de EPREL y clasifica los enlaces obligatorios.

El Reglamento (UE) 2023/2534 obliga a dar en la ficha un enlace web a: precios
orientativos de recambios sin impuestos, instrucciones de reparación y
disponibilidad de recambios. Aquí solo se describe lo que el fabricante declaró;
no se afirma ningún incumplimiento.

Dos niveles de clasificación por enlace:

- kind: empty, placeholder («/», «N/A»…), manual, other (texto), marketplace o url;
- depth (solo si hay URL): homepage (portada o portada de idioma), contact
  (contacto, soporte genérico o login), pdf o page (una página concreta).
"""
import re
from urllib.parse import urlsplit

from .brands import brand_key

LINK_FIELDS = {
    "prices": "webLinkPretaxPrices",
    "repair": "webLinkRepairInstructions",
    "parts": "webLinkSparePartsAvailability",
}

# Solo estos campos salen de la ficha original. Nada de contactDetails ni
# organisation (pueden contener nombres, teléfonos y correos de personas).
KEEP = {
    "eprelRegistrationNumber": "eprel_id",
    "productModelCoreId": "core_id",
    "versionNumber": "version",
    "supplierOrTrademark": "brand",
    "modelIdentifier": "model",
    "technology": "technology",
    "energyClass": "energy_class",
    "repairabilityIndex": "repairability_index",
    "repairabilityClass": "repairability_class",
    "onMarketStartDateTS": "on_market_ts",
}

MARKETPLACES = ("temu.", "aliexpress.", "amazon.", "ebay.", "shein.", "alibaba.")
PLACEHOLDER_HOSTS = {"example.com", "www.example.com", "example.org", "www.example.org",
                     "example.net", "www.example.net"}
URL_RE = re.compile(r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?(/\S*)?$", re.I)

# Portada de idioma o país: /es, /en-gb/, /de_DE, /fr/fr/, /index.html
_LOCALE_SEG = r"[a-z]{2}([-_][a-z]{2})?"
HOME_PATH = re.compile(rf"^(/{_LOCALE_SEG}){{0,2}}(/index\.(html?|php|aspx?))?/?$", re.I)
CONTACT_WORDS = re.compile(
    r"contact|kontakt|contatt|kapcsolat|kundendienst|kundenservice|customer-?(service|care|support)"
    r"|servicio-?al-?cliente|service-?client|login|log-?in|sign-?in|anmelden|my-?account|register",
    re.I,
)


def classify_link(value):
    """Devuelve (kind, url_normalizada)."""
    if value is None:
        return "empty", None
    v = str(value).strip().strip('"\'').strip()
    # Varios enlaces en el mismo campo: se usa el primero.
    if re.match(r"^(https?://|www\.)\S+\s+(https?://|www\.)", v, re.I):
        v = v.split()[0]
    if not v:
        return "empty", None
    low = v.lower()
    if re.fullmatch(r"[\s/\\\-_.–—]*|n/?a|none|null|nil|tbd|0", low):
        return "placeholder", None
    if "manual" in low and not low.startswith(("http", "www.")):
        return "manual", None
    if URL_RE.match(v):
        url = v if low.startswith("http") else "https://" + v
        host = urlsplit(url).hostname or ""
        if host in PLACEHOLDER_HOSTS:
            return "placeholder", None
        if any(m in host for m in MARKETPLACES):
            return "marketplace", url
        return "url", url
    return "other", None


def link_depth(url):
    """homepage, contact, pdf o page. La consulta (?x=1) no cuenta como página
    concreta salvo que traiga parámetros además de idioma."""
    if not url:
        return None
    parts = urlsplit(url)
    path = parts.path or "/"
    if path.lower().endswith(".pdf"):
        return "pdf"
    if CONTACT_WORDS.search(path) or CONTACT_WORDS.search(parts.query or ""):
        return "contact"
    if HOME_PATH.match(path) and not _meaningful_query(parts.query) and not parts.fragment.strip("/"):
        return "homepage"
    return "page"


def _meaningful_query(q):
    if not q:
        return False
    keys = {kv.split("=")[0].lower() for kv in q.split("&") if kv}
    return bool(keys - {"lang", "language", "locale", "country", "utm_source", "utm_medium", "utm_campaign"})


def mark_shared(records):
    """prices_shared_by: cuántos modelos de la misma marca usan la misma URL de
    precios. 1 = enlace propio del modelo."""
    from collections import Counter
    key = lambda r: (r["brand_key"], (r["links"]["prices"]["url"] or "").rstrip("/").lower())
    c = Counter(key(r) for r in records if r["links"]["prices"]["url"])
    for r in records:
        r["prices_shared_by"] = c[key(r)] if r["links"]["prices"]["url"] else 0
    return records


def normalize(hits):
    """Una fila por modelo (productModelCoreId), la versión más alta publicada."""
    best = {}
    for h in hits:
        if h.get("status") not in (None, "PUBLISHED") or h.get("blocked"):
            continue
        key = h.get("productModelCoreId") or h.get("eprelRegistrationNumber")
        if key in best and (best[key].get("versionNumber") or 0) >= (h.get("versionNumber") or 0):
            continue
        best[key] = h
    out = []
    for h in best.values():
        rec = {new: h.get(old) for old, new in KEEP.items()}
        rec["eprel_id"] = str(rec["eprel_id"]) if rec["eprel_id"] is not None else None
        rec["brand"] = (rec["brand"] or "").strip()
        rec["brand_key"] = brand_key(rec["brand"])
        rec["links"] = {}
        for short, field in LINK_FIELDS.items():
            kind, url = classify_link(h.get(field))
            rec["links"][short] = {"kind": kind, "url": url,
                                   "depth": link_depth(url) if url else None}
        urls = [rec["links"][k]["url"] for k in LINK_FIELDS]
        rec["same_url"] = all(urls) and len(set(u.rstrip("/").lower() for u in urls)) == 1
        out.append(rec)
    mark_shared(out)
    out.sort(key=lambda r: (r["brand_key"], r["model"] or "", r["eprel_id"] or ""))
    return out
