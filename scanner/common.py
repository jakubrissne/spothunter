import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DOCS_DATA = os.path.join(ROOT, "docs", "data")
UA = "SpotHunter/1.1 (https://github.com/jakubrissne/spothunter; film location scouting map, non-commercial) python-urllib"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# minimalny odstęp między zapytaniami do danego hosta (grzeczne korzystanie z darmowych API)
THROTTLE = {"wikimedia.org": 1.0, "wikipedia.org": 1.0, "wikidata.org": 1.0, "nominatim.openstreetmap.org": 1.1}
_last_call = {}


class RateLimited(Exception):
    """Serwer każe zwolnić – przerywamy etap i wracamy przy następnym skanie."""


# do kiedy wolno czekać na serwery (ustawia wzbogacanie; None = bez czekania na długie Retry-After)
DEADLINE = [None]
_strikes = {}  # kolejne 429 z rzędu na danym serwerze


def can_wait(sec):
    return DEADLINE[0] is not None and time.time() + sec < DEADLINE[0]


def _suffix(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return next((sfx for sfx in THROTTLE if host.endswith(sfx)), None)


def _throttle(url):
    host = urllib.parse.urlparse(url).hostname or ""
    for suffix, gap in THROTTLE.items():
        if host.endswith(suffix):
            wait = _last_call.get(suffix, 0) + gap - time.time()
            if wait > 0:
                time.sleep(wait)
            _last_call[suffix] = time.time()
            return


def http(url, data=None, timeout=120, tries=4, accept="application/json", pause=2.0):
    """GET/POST z ponawianiem. data=dict → POST form."""
    body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    last = None
    for i in range(tries):
        _throttle(url)
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = r.read()
                _strikes[_suffix(url)] = 0
                return out
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 404):
                raise
            ra = e.headers.get("Retry-After") if e.headers else None
            wait = float(ra) if ra and ra.isdigit() else pause * (2 ** i) * (10 if e.code == 429 else 1)
            if e.code == 429:
                sfx = _suffix(url)
                if sfx:
                    THROTTLE[sfx] = min(8.0, THROTTLE[sfx] * 1.6)
                _strikes[sfx] = _strikes.get(sfx, 0) + 1
                # szanujemy Retry-After: czekamy (do 2 min, w ramach budżetu); po 3 odmowach z rzędu kończymy etap
                if _strikes[sfx] > 3 or wait > 120 or not (wait <= 20 or can_wait(wait)):
                    raise RateLimited(f"{url[:60]} (Retry-After {ra})") from e
            log(f"  HTTP {e.code} {url[:70]} – ponawiam za {wait:.0f}s")
            time.sleep(wait)
        except Exception as e:  # timeouty, reset połączenia
            last = e
            wait = pause * (2 ** i)
            log(f"  {type(e).__name__} {url[:70]} – ponawiam za {wait:.0f}s")
            time.sleep(wait)
    raise last


def get_json(url, **kw):
    return json.loads(http(url, **kw))


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_json(path, obj, compact=True):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)


def haversine(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def point_in_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def point_in_geojson(lon, lat, geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    for poly in polys:
        if point_in_ring(lon, lat, poly[0]) and not any(point_in_ring(lon, lat, h) for h in poly[1:]):
            return True
    return False


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
