"""Comprueba si las URL declaradas en EPREL abren y si el enlace de precios enseña precios.

    python3 -m drw.checklinks [snapshot] [caché] [--max-age-days 7] [--limit N] [--budget-minutes M]

Adaptado del comprobador de PhoneRepairWatch. Para cada URL distinta hace un
HEAD y, si falla, un GET. Las URL que alguna ficha usa como enlace de precios
se piden siempre con GET (se leen hasta MAX_READ_PRICES bytes) para mirar el
contenido. Sigue redirecciones y espera PER_HOST_DELAY segundos entre dos
peticiones al mismo dominio. Guarda la caché cada SAVE_EVERY URL, así que se
puede cortar y reanudar.

Estados de conexión:
- ok: 2xx tras redirecciones;
- not_found: 404 o 410;
- blocked: 401, 403, 429 o redirección imposible de seguir (rechaza robots);
- http_error: otro 4xx o 5xx;
- unreachable: DNS, conexión, TLS o tiempo de espera.

Un fallo solo se confirma si se repite en dos pasadas separadas al menos
RECHECK_HOURS (fail_streak).

Contenido (solo para enlaces de precios que responden ok):
- prices: el HTML o el PDF contiene importes en euros;
- login: pide iniciar sesión (campo de contraseña o redirección a login);
- no_prices: el HTML no contiene importes (puede que los cargue con JavaScript:
  es un indicio, no una prueba);
- pdf_unreadable: PDF en el que no se encuentran importes (el texto suele ir
  codificado, así que no se afirma que no los tenga);
- other: otro tipo de archivo.
"""
import json
import os
import re
import signal
import threading
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

UA = "Mozilla/5.0 (compatible; DryerRepairWatch-linkcheck/0.1; +https://github.com/jesusborobia3/dryer-repair-watch)"
TIMEOUT = 20
PER_HOST_DELAY = 2.0
HOST_GIVEUP = 5  # timeouts seguidos de un host: se deja para la próxima pasada sin contarlos
MAX_READ = 65536
MAX_READ_PRICES = 1_000_000
SAVE_EVERY = 25
STATES = ("ok", "not_found", "blocked", "http_error", "unreachable")
BROKEN = ("not_found", "http_error", "unreachable")
CONTENT = ("prices", "login", "no_prices", "pdf_unreadable", "other")
RECHECK_HOURS = 20
CONFIRM_STREAK = 2

_SP = r"(?:\s|&nbsp;|&#160;|\u00a0|\u202f)"
_NUM = rf"\d{{1,5}}(?:(?:[.,]|{_SP}){{1}}\d{{3}})*[.,]\d{{2}}"
_CUR = r"(?:€|&euro;|&#8364;|&#x20ac;|\bEUR\b)"
PRICE_RE = re.compile(
    rf"{_CUR}{_SP}*{_NUM}|{_NUM}{_SP}*{_CUR}",
    re.I,
)
PASSWORD_RE = re.compile(r"<input[^>]+type=[\"']?password", re.I)
LOGIN_URL_RE = re.compile(r"login|log-in|signin|sign-in|anmelden|/auth/|oauth|sso\.", re.I)


def state_for_code(code):
    if 200 <= code < 300:
        return "ok"
    if code in (404, 410):
        return "not_found"
    if code in (401, 403, 429) or 300 <= code < 400:
        return "blocked"
    return "http_error"


def _pdf_text(body):
    """Texto aproximado de un PDF: el crudo más los streams Flate que se dejen descomprimir."""
    parts = [body]
    for m in re.finditer(rb"stream\r?\n", body):
        start = m.end()
        end = body.find(b"endstream", start)
        if end < 0:
            break
        try:
            parts.append(zlib.decompress(body[start:end]))
        except zlib.error:
            pass
    return b"\n".join(parts).decode("latin-1", "replace")


def classify_content(body, content_type, final_url):
    """Devuelve uno de CONTENT a partir de lo descargado."""
    ctype = (content_type or "").lower()
    if final_url and LOGIN_URL_RE.search(final_url.split("?")[0]):
        return "login"
    is_pdf = "pdf" in ctype or body[:5] == b"%PDF-"
    if is_pdf:
        text = _pdf_text(body)
        if PRICE_RE.search(text):
            return "prices"
        # El texto de un PDF suele ir con fuentes codificadas: no encontrar importes
        # no prueba que no los haya.
        return "pdf_unreadable"
    if ctype and not any(t in ctype for t in ("html", "xml", "text", "json")):
        return "other"
    text = body.decode("utf-8", "replace")
    if PASSWORD_RE.search(text):
        return "login"
    if PRICE_RE.search(text):
        return "prices"
    return "no_prices"


HARD_TIMEOUT = 60


class _Deadline(Exception):
    pass


def _alarm(signum, frame):
    raise _Deadline()


def _request(url, method, max_read):
    """Petición con un límite duro: el timeout de urllib no corta un servidor que gotea."""
    use_alarm = hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()
    if use_alarm:
        old = signal.signal(signal.SIGALRM, _alarm)
        signal.alarm(HARD_TIMEOUT)
    try:
        return _do_request(url, method, max_read)
    except _Deadline:
        raise TimeoutError(f"no answer in {HARD_TIMEOUT} s")
    finally:
        if use_alarm:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)


def _do_request(url, method, max_read):
    req = urllib.request.Request(url, method=method, headers={
        "User-Agent": UA, "Accept": "text/html,application/pdf,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        body = resp.read(max_read) if method == "GET" else b""
        return resp.status, resp.geturl(), body, resp.headers.get("Content-Type", "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def _location(url, timeout=15):
    """Una petición GET sin seguir redirecciones: devuelve (código, Location)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as resp:
            return resp.status, None
    except urllib.error.HTTPError as ex:
        loc = ex.headers.get("Location") if ex.headers else None
        return ex.code, urllib.parse.urljoin(url, loc) if loc else None


def trace_redirects(url, max_hops=5, hop=_location, stop=None):
    """Sigue las redirecciones a mano. Devuelve la lista de URL hasta la última que contestó
    con una redirección; si la primera no redirige o no contesta, lista vacía.
    stop(url) -> True corta antes de pedir esa URL (p. ej. un destino que ya se sabe mudo)."""
    chain, cur = [], url
    for _ in range(max_hops):
        if chain and stop and stop(cur):
            break
        try:
            code, loc = hop(cur)
        except Exception:
            break
        if not (300 <= code < 400 and loc) or loc in chain or loc == url:
            break
        chain.append(loc)
        cur = loc
    return chain


SILENT_GIVEUP = 3  # destinos que no contestan: tras estos fallos solo se sigue la redirección


def check_url(url, want_content=False, opener=_request, tracer=None, silent=None):
    """Devuelve {"state", "code", "final_url", "error", "content"}.

    Si la petición no recibe respuesta pero la URL declarada sí redirige (el último salto
    es el que calla, p. ej. un CDN que bloquea robots), se guarda como «blocked» con
    redirected_to: el enlace no está roto, solo no se puede leer el destino.

    silent es un dict {host de destino: fallos} compartido entre llamadas. Cuando un
    destino ya ha callado SILENT_GIVEUP veces, se sigue solo la redirección (rápida) y
    no se espera al tiempo de espera de la petición completa."""
    tracer = tracer or (trace_redirects if opener is _request else None)
    if silent and tracer and any(n >= SILENT_GIVEUP for n in silent.values()):
        known = lambda u: silent.get(_host(u), 0) >= SILENT_GIVEUP
        try:
            chain = tracer(url, stop=known)
        except TypeError:  # tracers de test sin stop
            chain = tracer(url)
        if chain and silent.get(_host(chain[-1]), 0) >= SILENT_GIVEUP:
            return {"state": "blocked", "code": None, "final_url": None, "content": None,
                    "redirected_to": chain[-1],
                    "error": f"final hop known silent ({_host(chain[-1])}), not requested"}
    res = _check_url(url, want_content, opener)
    if res["state"] == "unreachable":
        chain = tracer(url) if tracer else []
        if chain:
            res.update(state="blocked", redirected_to=chain[-1],
                       error=f"final hop gave no answer: {res['error']}")
            if silent is not None:
                h = _host(chain[-1])
                silent[h] = silent.get(h, 0) + 1
    return res


def _check_url(url, want_content=False, opener=_request):
    """Devuelve {"state", "code", "final_url", "error", "content"}."""
    last = None
    methods = ("GET",) if want_content else ("HEAD", "GET")
    for method in methods:
        try:
            code, final, body, ctype = opener(url, method, MAX_READ_PRICES if want_content else MAX_READ)
            res = {"state": state_for_code(code), "code": code, "final_url": final, "error": None}
            if want_content and res["state"] == "ok":
                res["content"] = classify_content(body, ctype, final)
        except urllib.error.HTTPError as ex:
            res = {"state": state_for_code(ex.code), "code": ex.code, "final_url": None, "error": None}
        except (urllib.error.URLError, socket.timeout, TimeoutError, ssl.SSLError,
                ConnectionError, ValueError, OSError) as ex:
            reason = getattr(ex, "reason", ex)
            res = {"state": "unreachable", "code": None, "final_url": None,
                   "error": type(reason).__name__ + ": " + str(reason)[:120]}
        res.setdefault("content", None)
        if res["state"] == "ok":
            return res
        last = res
    return last


def collect_urls(records):
    """Devuelve (todas las URL ordenadas, conjunto de URL usadas como enlace de precios)."""
    urls, prices = set(), set()
    for r in records:
        for key, ln in r["links"].items():
            if ln.get("url"):
                urls.add(ln["url"])
                if key == "prices":
                    prices.add(ln["url"])
    return sorted(urls), prices


def _host(url):
    return url.split("/")[2].lower() if "//" in url else url


def interleave_hosts(urls):
    """Reparte las URL por turnos entre dominios para no esperar en fila."""
    by_host = {}
    for u in urls:
        by_host.setdefault(_host(u), []).append(u)
    out, queues = [], [list(v) for _, v in sorted(by_host.items())]
    while queues:
        for q in queues:
            out.append(q.pop(0))
        queues = [q for q in queues if q]
    return out


def load_cache(path):
    if not os.path.exists(path):
        return {"checked": {}}
    with open(path, encoding="utf-8") as f:
        cache = json.load(f)
    for v in cache["checked"].values():
        if v.get("code"):
            v["state"] = state_for_code(v["code"])
    return cache


def is_due(prev, now, max_age_days, want_content=False):
    if not prev:
        return True
    age = now - prev.get("checked_ts", 0)
    if prev.get("state") in BROKEN and prev.get("fail_streak", 1) < CONFIRM_STREAK:
        return age > RECHECK_HOURS * 3600
    if want_content and prev.get("state") == "ok" and not prev.get("content"):
        return True
    return age > max_age_days * 86400


def run(urls, cache, price_urls=(), max_age_days=7, now=None, checker=None,
        sleep=time.sleep, log=None, limit=None, save=None, budget=None, clock=time.monotonic):
    """Comprueba las URL pendientes. Modifica cache y devuelve cuántas miró.

    budget: segundos como máximo; al pasarse se para y lo que falte queda para la
    siguiente ejecución (la caché ya guardada sirve para reanudar).
    """
    now = now or time.time()
    start = clock()
    if checker is None:
        silent = {}
        checker = lambda u, want: check_url(u, want, silent=silent)
    price_urls = set(price_urls)
    todo = [u for u in urls if is_due(cache["checked"].get(u), now, max_age_days, u in price_urls)]
    todo = interleave_hosts(todo)
    if limit:
        todo = todo[:limit]
    last_hit = {}
    streak = {}  # host -> [(url, valor previo)] de los timeouts seguidos
    skipped = set()
    done = 0
    for i, url in enumerate(todo, 1):
        if budget is not None and clock() - start > budget:
            cache["budget_stopped"] = len(todo) - i + 1
            if log:
                log(f"time budget of {budget:.0f} s used: {len(todo) - i + 1} URLs left for the next run")
            break
        done = i
        host = _host(url)
        if host in skipped:
            continue
        wait = PER_HOST_DELAY - (time.time() - last_hit.get(host, 0))
        if wait > 0:
            sleep(wait)
        res = checker(url, url in price_urls)
        last_hit[host] = time.time()
        prev = cache["checked"].get(url) or {}
        if res["state"] in BROKEN:
            res["fail_streak"] = prev.get("fail_streak", 1) + 1 if prev.get("state") in BROKEN else 1
        else:
            res["fail_streak"] = 0
        res["checked_ts"] = int(now)
        res["checked_at"] = time.strftime("%Y-%m-%d", time.gmtime(now))
        cache["checked"][url] = res
        if res["state"] == "unreachable":
            streak.setdefault(host, []).append((url, cache_prev(prev)))
            if len(streak[host]) >= HOST_GIVEUP:
                for u, old in streak.pop(host):
                    if old is None:
                        cache["checked"].pop(u, None)
                    else:
                        cache["checked"][u] = old
                skipped.add(host)
                if log:
                    log(f"host {host}: {HOST_GIVEUP} timeouts in a row, left for the next run")
                continue
        else:
            streak.pop(host, None)
        if log:
            log(f"[{i}/{len(todo)}] {res['state']:<11} {res.get('content') or '':<14} {url}")
        if save and i % SAVE_EVERY == 0:
            save(cache)
    else:
        cache.pop("budget_stopped", None)
    cache["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    if skipped:
        cache["skipped_hosts"] = sorted(skipped)
    else:
        cache.pop("skipped_hosts", None)
    return done


def cache_prev(prev):
    return dict(prev) if prev else None


def save_cache(cache, path):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _opt(argv, name, cast):
    if name in argv:
        i = argv.index(name)
        val = cast(argv[i + 1])
        del argv[i:i + 2]
        return val
    return None


def main(argv):
    argv = list(argv)
    max_age = _opt(argv, "--max-age-days", float) or 7
    limit = _opt(argv, "--limit", int)
    budget = _opt(argv, "--budget-minutes", float)
    snap = argv[0] if argv else "data/snapshot.json"
    cache_path = argv[1] if len(argv) > 1 else "data/linkcheck.json"
    with open(snap, encoding="utf-8") as f:
        records = json.load(f)["records"]
    cache = load_cache(cache_path)
    urls, prices = collect_urls(records)
    n = run(urls, cache, prices, max_age, log=lambda s: print(s, flush=True), limit=limit,
            save=lambda c: save_cache(c, cache_path), budget=budget * 60 if budget else None)
    save_cache(cache, cache_path)
    from collections import Counter
    c = Counter(v["state"] for v in cache["checked"].values())
    cc = Counter(v.get("content") for v in cache["checked"].values() if v.get("content"))
    print(f"checked {n} URLs; cache: {dict(c)}; content: {dict(cc)}")


if __name__ == "__main__":
    main(sys.argv[1:])
