"""Pobieranie spotów z OpenStreetMap (Overpass API) i dopasowanie do kategorii."""
import json
import math
import re
import time

from categories import CATEGORIES
from common import http, log, point_in_geojson

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Polska: lat 49.0–55.04, lon 14.07–24.15 → kafelki
PL_BBOX = (49.0, 14.07, 55.04, 24.15)


def tiles(rows=4, cols=4):
    s, w, n, e = PL_BBOX
    dl, dw = (n - s) / rows, (e - w) / cols
    for r in range(rows):
        for c in range(cols):
            yield (round(s + r * dl, 3), round(w + c * dw, 3), round(s + (r + 1) * dl, 3), round(w + (c + 1) * dw, 3))


# ---------- warunki ----------
COND_RE = re.compile(r"^(!)?([^=~><!]+?)(?:(=|~|>=)(.+))?$")


def parse_cond(text):
    out = []
    for part in text.split(","):
        m = COND_RE.match(part.strip())
        if not m:
            raise ValueError(part)
        neg, key, op, val = m.groups()
        if neg:
            out.append((key, "!", None))
        elif op is None:
            out.append((key, "*", None))
        elif op == ">=":
            out.append((key, ">=", float(val)))
        elif op == "~":
            out.append((key, "~", re.compile(val, re.I)))
        else:
            out.append((key, "=", val))
    return out


def num(v):
    try:
        return float(str(v).split(";")[0].replace(",", "."))
    except ValueError:
        return None


def cond_matches(cond, tags):
    for key, op, val in cond:
        v = tags.get(key)
        if op == "!":
            if v is not None:
                return False
        elif v is None:
            return False
        elif op == "=" and v != val:
            return False
        elif op == "~" and not val.search(v):
            return False
        elif op == ">=" and (num(v) is None or num(v) < val):
            return False
    return True


def cond_overpass(cond):
    q, ifs = "", []
    for key, op, val in cond:
        k = json.dumps(key)
        if op == "!":
            q += f"[!{k}]"
        elif op == "*":
            q += f"[{k}]"
        elif op == "=":
            q += f"[{k}={json.dumps(val)}]"
        elif op == "~":
            q += f"[{k}~{json.dumps(val.pattern)},i]"
        elif op == ">=":
            q += f"[{k}]"
            ifs.append(f"number(t[{k}])>={val:g}")
    if ifs:
        q += "(if:" + "&&".join(ifs) + ")"
    return q


for c in CATEGORIES:
    c["conds"] = [parse_cond(m) for m in c["match"]]
    c["xconds"] = [parse_cond(m) for m in c.get("exclude", [])]
CAT = {c["id"]: c for c in CATEGORIES}


GONE_NAME = re.compile(r"zburzon|wyburzon|rozebran|nieistniej|nie istnieje|demolished|\(dawn[ya]\) - nie", re.I)
GONE_KEY = re.compile(r"^(demolished|razed|removed|destroyed|was)(:|$)")


def classify(tags):
    if GONE_NAME.search(tags.get("name", "")) or any(GONE_KEY.match(k) for k in tags):
        return None  # obiekt już nie istnieje
    for c in CATEGORIES:
        if any(cond_matches(x, tags) for x in c["xconds"]):
            continue
        for cond in c["conds"]:
            if cond_matches(cond, tags):
                return c["id"]
    return None


def passes_gate(spot):
    """Bez nazwy i bez wikidata – musi mieć minimalną powierzchnię (odsiewa szopy, budki itd.)."""
    c = CAT[spot["cat"]]
    if c.get("min_area") and spot["area"] < c["min_area"]:
        return False  # np. „zamknięty” urząd jako punkt – to przeprowadzka, a nie pustostan
    gate = c.get("gate", 0)
    t = spot["tags"]
    if not gate or t.get("name") or t.get("wikidata") or t.get("wikipedia"):
        return True
    return spot["area"] >= gate


def norm_name(n):
    return re.sub(r"[^a-z0-9ąćęłńóśźż]+", " ", (n or "").lower()).strip()


def dedupe(spots, km=0.7):
    """Ta sama kategoria + ta sama nazwa w promieniu ~700 m → jeden spot (największy)."""
    from common import haversine
    groups = {}
    for s in spots.values():
        nm = norm_name(s["tags"].get("name"))
        if nm:
            groups.setdefault((s["cat"], nm), []).append(s)
    removed = 0
    for lst in groups.values():
        if len(lst) < 2:
            continue
        lst.sort(key=lambda x: (-x["area"], x["id"]))
        kept = []
        for s in lst:
            host = next((k for k in kept if haversine(k["lat"], k["lon"], s["lat"], s["lon"]) < km), None)
            if host:
                host["parts"] = host.get("parts", 1) + 1
                for k, v in s["tags"].items():
                    host["tags"].setdefault(k, v)
                del spots[s["id"]]
                removed += 1
            else:
                kept.append(s)
    return removed


# Kategorie, w których pojedynczy obiekt to za mało na spot: bloki tworzą blokowisko, garaże – zespół garaży.
CLUSTER = {"blocks": 0.3, "garages": 0.15}


def _levels(s):
    v = num(s["tags"].get("building:levels"))
    return v or 0


def cluster(spots, cluster_km=None):
    """Łączy sąsiednie obiekty z CLUSTER w jeden spot. Reprezentant = najwyższy/największy
    (stabilne id i współrzędne prawdziwego budynku); reszta dolicza się do „parts”."""
    from common import haversine
    cluster_km = cluster_km or CLUSTER
    removed = 0
    for cat, km in cluster_km.items():
        lst = sorted((s for s in spots.values() if s["cat"] == cat and not s["tags"].get("name")),
                     key=lambda x: (-_levels(x), -x["area"], x["id"]))
        cell = km / 111.0
        grid = {}
        for s in lst:
            gx, gy = int(s["lat"] / cell), int(s["lon"] / (cell * 1.6))
            host = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for k in grid.get((gx + dx, gy + dy), ()):
                        if haversine(k["lat"], k["lon"], s["lat"], s["lon"]) < km:
                            host = k
                            break
                    if host:
                        break
                if host:
                    break
            if host:
                host["parts"] = host.get("parts", 1) + 1
                host["area"] = host["area"] + s["area"]
                del spots[s["id"]]
                removed += 1
            else:
                grid.setdefault((gx, gy), []).append(s)
    return removed


def build_query(bbox, cats=None, timeout=300):
    s, w, n, e = bbox
    parts = []
    for c in CATEGORIES:
        if cats and c["id"] not in cats:
            continue
        for cond in c["conds"]:
            parts.append(f"nwr{cond_overpass(cond)};")
    body = "\n".join(parts)
    return f"[out:json][timeout:{timeout}][maxsize:536870912][bbox:{s},{w},{n},{e}];\n(\n{body}\n);\nout tags bb;"


def overpass(query, timeout=420):
    last = None
    for attempt in range(6):
        ep = ENDPOINTS[attempt % len(ENDPOINTS)]
        try:
            raw = http(ep, data={"data": query}, timeout=timeout, tries=1)
            d = json.loads(raw)
            if d.get("remark") and "error" in d["remark"].lower():
                raise RuntimeError(d["remark"][:200])
            return d["elements"]
        except Exception as ex:  # noqa: BLE001
            last = ex
            log(f"  overpass {ep.split('/')[2]}: {str(ex)[:120]}")
            time.sleep(10 + attempt * 15)
    raise RuntimeError(f"Overpass nie odpowiada: {last}")


KEEP_TAGS = re.compile(
    r"^(name|name:pl|name:en|alt_name|old_name|official_name|description|description:pl|note:pl|"
    r"historic|ruins|abandoned.*|disused.*|building.*|man_made|tower:type|military|bunker_type|"
    r"amenity|tourism|leisure|sport|natural|water|waterway|landuse|industrial|railway|station|aeroway|"
    r"power|castle_type|artwork_type|artist_name|artist|start_date|construction_date|end_date|architect|"
    r"height|ele|levels|parking|access|fee|opening_hours|operator|owner|heritage.*|ref:nid|nid:.*|"
    r"wikidata|wikipedia|wikimedia_commons|image|mapillary|"
    r"phone|mobile|email|website|url|facebook|instagram|contact:.*|"
    r"addr:city|addr:street|addr:housenumber|addr:postcode|addr:place|is_in.*|"
    r"surface|material|colour|lit|covered|capacity|cuisine|music.*|studio|craft|office|shop|"
    r"inscription|subject.*|memorial.*|cave:.*|depth|length|direction|viewpoint.*|tunnel|bridge|"
    r"check_date|survey:date|condition|fixme|note)$"
)


def element_to_spot(el):
    tags = el.get("tags") or {}
    cat = classify(tags)
    if not cat:
        return None
    if "lat" in el:
        lat, lon, area = el["lat"], el["lon"], 0
    elif "center" in el:
        lat, lon, area = el["center"]["lat"], el["center"]["lon"], 0
    elif "bounds" in el:
        b = el["bounds"]
        lat, lon = (b["minlat"] + b["maxlat"]) / 2, (b["minlon"] + b["maxlon"]) / 2
        h = (b["maxlat"] - b["minlat"]) * 111_320
        w = (b["maxlon"] - b["minlon"]) * 111_320 * math.cos(math.radians(lat))
        area = round(h * w)
    else:
        return None
    sid = el["type"][0] + str(el["id"])
    kept = {k: v[:600] for k, v in tags.items() if KEEP_TAGS.match(k)}
    return {"id": sid, "lat": round(lat, 6), "lon": round(lon, 6), "cat": cat, "area": area, "tags": kept}


def fetch_all(poland_geom, rows=4, cols=4, cats=None, only_tiles=None):
    """Zwraca dict id → spot ze wszystkich kafelków (tylko punkty w granicach Polski)."""
    spots, ok_tiles, failed = {}, 0, []
    for i, bb in enumerate(tiles(rows, cols)):
        if only_tiles is not None and i not in only_tiles:
            continue
        t = time.time()
        try:
            els = overpass(build_query(bb, cats))
        except RuntimeError as ex:
            log(f"kafelek {i} {bb}: BŁĄD {ex}")
            failed.append(i)
            continue
        n = 0
        for el in els:
            s = element_to_spot(el)
            if s and passes_gate(s) and point_in_geojson(s["lon"], s["lat"], poland_geom):
                spots[s["id"]] = s
                n += 1
        ok_tiles += 1
        log(f"kafelek {i + 1}/{rows * cols} {bb}: {len(els)} el. → {n} spotów ({time.time() - t:.0f}s)")
        time.sleep(3)
    return spots, failed


def fetch_reference(poland_geom):
    """Lotniska (do ostrzeżeń dronowych) i parki narodowe."""
    s, w, n, e = PL_BBOX
    q = (f"[out:json][timeout:200][bbox:{s},{w},{n},{e}];"
         '(nwr["aeroway"="aerodrome"]["icao"];nwr["aeroway"="aerodrome"]["iata"];);out tags center;'
         'relation["boundary"="national_park"];out tags;')
    els = overpass(q)
    airports, parks = [], []
    for el in els:
        t = el.get("tags", {})
        if t.get("aeroway") == "aerodrome":
            c = el.get("center") or el
            if "lat" in c and point_in_geojson(c["lon"], c["lat"], poland_geom):
                airports.append({"name": t.get("name", "lotnisko"), "lat": c["lat"], "lon": c["lon"],
                                 "icao": t.get("icao", ""), "big": bool(t.get("iata"))})
        elif t.get("boundary") == "national_park":
            parks.append({"rel": el["id"], "name": t.get("name", "Park narodowy")})
    return airports, parks
