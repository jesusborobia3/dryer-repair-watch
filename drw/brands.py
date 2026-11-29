"""Clave de marca: unifica variantes del mismo fabricante.

EPREL deja escribir la marca a mano («LG Electronics», «LG»). La clave se
calcula en dos pasos:

1. minúsculas, solo letras y números, sin la forma jurídica final
   (co ltd, limited, gmbh, inc, ag, s.r.o., b.v., sp. z o.o.…);
2. una tabla de alias revisada a mano (ALIASES). Solo se unen nombres que son
   claramente la misma marca; las líneas profesionales con nombre propio
   (p. ej. «Electrolux Professional») se dejan aparte.
"""
import re
import unicodedata

_LEGAL_SUFFIX = re.compile(
    r"(coltd|colimited|companylimited|limited|ltd|gmbh|inc|llc|sro|bv|srl|spa|sa|sl|ag|spzoo)$"
)

# variante (clave tras el paso 1) -> clave canónica
ALIASES = {
    "lgelectronics": "lg",
    "hotpointariston": "hotpoint",
    "schulthessmaschinen": "schulthess",
}


def base_key(name):
    s = unicodedata.normalize("NFKC", name or "").lower()
    s = re.sub(r"[\s,.]co\.?\s*$", "", s)
    s = re.sub(r"[^a-z0-9]+", "", s)
    prev = None
    while s and s != prev:
        prev = s
        s = _LEGAL_SUFFIX.sub("", s) if len(s) > 4 else s
    return s or "unknown"


def brand_key(name):
    k = base_key(name)
    return ALIASES.get(k, k)
