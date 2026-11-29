"""Histórico semanal: un resumen pequeño por semana ISO en data/history/.

    python3 -m drw.history [snapshot] [caché] [carpeta]

Cada archivo se llama AAAA-Www.json (semana ISO de la fecha de la instantánea) y
guarda los totales y unas pocas cifras por marca. Si se vuelve a ejecutar en la
misma semana, se sobrescribe: vale la última instantánea de la semana (el
workflow corre lunes y martes; el martes confirma los fallos del lunes).
Unos 40 kB por semana.
"""
import json
import os
import re
import sys
from datetime import datetime

from .aggregate import aggregate, totals

BRAND_FIELDS = ("models", "prices_specific_pct", "own_prices_pct", "same_url_pct", "class_declared_pct",
                "prices_shown_pct", "prices_lands_generic_pct", "broken_any_pct")
TOTAL_FIELDS = ("models", "brands") + BRAND_FIELDS[1:]
WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})\.json$")


def iso_week(ts):
    """'2026-11-29T…' → '2026-W48'."""
    d = datetime.fromisoformat(ts.replace("Z", "+00:00")[:25]).date()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def summarize(records, fetched_at, checks=None):
    t = totals(records, checks)
    brands = {b["brand_key"]: {k: b[k] for k in BRAND_FIELDS if k in b}
              for b in aggregate(records, checks) if b["ranked"]}
    return {"week": iso_week(fetched_at), "fetched_at": fetched_at, "links_checked": bool(checks),
            "totals": {k: t[k] for k in TOTAL_FIELDS if k in t}, "brands": brands}


def record(snapshot_path, history_dir, checks_path=None):
    with open(snapshot_path, encoding="utf-8") as f:
        snap = json.load(f)
    checks = None
    if checks_path and os.path.exists(checks_path):
        from .checklinks import load_cache
        checks = load_cache(checks_path).get("checked") or None
    s = summarize(snap["records"], snap["fetched_at"], checks)
    os.makedirs(history_dir, exist_ok=True)
    path = os.path.join(history_dir, s["week"] + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, path)
    return path


def load_history(history_dir):
    """Lista de resúmenes ordenada por semana; ignora archivos con otro nombre."""
    if not history_dir or not os.path.isdir(history_dir):
        return []
    out = []
    for n in sorted(n for n in os.listdir(history_dir) if WEEK_RE.match(n)):
        with open(os.path.join(history_dir, n), encoding="utf-8") as f:
            out.append(json.load(f))
    return out


def series(history, field, brand_key=None):
    """[(semana, valor)] de un total o de una marca; las semanas sin dato se saltan."""
    pts = []
    for h in history:
        src = h.get("totals") if brand_key is None else h.get("brands", {}).get(brand_key)
        if src and src.get(field) is not None:
            pts.append((h["week"], src[field]))
    return pts


def delta(history, field, brand_key=None):
    """Cambio entre las dos últimas semanas con dato, o None."""
    pts = series(history, field, brand_key)
    if len(pts) < 2:
        return None
    return round(pts[-1][1] - pts[-2][1], 1)


def changes(history, field="prices_shown_pct", min_change=1.0):
    """Marcas cuyo valor cambió al menos min_change puntos entre las dos últimas semanas.

    Devuelve [(brand_key, antes, ahora)] ordenado por el cambio (de más subida a más bajada).
    Las marcas que aparecen o desaparecen no cuentan: no hay con qué comparar.
    """
    if len(history) < 2:
        return []
    prev, cur = history[-2].get("brands", {}), history[-1].get("brands", {})
    out = []
    for k, v in cur.items():
        a, b = (prev.get(k) or {}).get(field), v.get(field)
        if a is not None and b is not None and abs(b - a) >= min_change:
            out.append((k, a, b))
    out.sort(key=lambda x: (-(x[2] - x[1]), x[0]))
    return out


if __name__ == "__main__":
    snap = sys.argv[1] if len(sys.argv) > 1 else "data/snapshot.json"
    chk = sys.argv[2] if len(sys.argv) > 2 else "data/linkcheck.json"
    out = sys.argv[3] if len(sys.argv) > 3 else "data/history"
    print("history:", record(snap, out, chk))
