"""Budowa danych dla aplikacji (docs/data) z bazy głównej."""
import datetime as dt
import math
import os
import re
import time

from categories import CATEGORIES, CATEGORY_WARNINGS, GROUPS, LEGAL_INFO, RISK_INFO
from common import DOCS_DATA, haversine, log, point_in_geojson, save_json

CAT = {c["id"]: c for c in CATEGORIES}
CAT_IDX = {c["id"]: i for i, c in enumerate(CATEGORIES)}
CELL = 4  # 1/4 stopnia


def cell_key(lat, lon):
    return f"{math.floor(lat * CELL)}_{math.floor(lon * CELL)}"


def year_of(tags, wd):
    for k in ("start_date", "construction_date"):
        m = re.search(r"(1[0-9]{3}|20[0-2][0-9])", tags.get(k, ""))
        if m:
            return int(m.group(1))
    return (wd or {}).get("year")


def score_spot(s):
    """Ocena „klipowości” 1–10: baza z kategorii + premie (max ok. +2,5)."""
    c = CAT[s["cat"]]
    t = s["tags"]
    bonus = 0.0
    if s.get("photos"):
        bonus += 0.6
    if t.get("wikidata") or t.get("wikipedia"):
        bonus += 0.4
    if t.get("heritage") or (s.get("wd") or {}).get("her"):
        bonus += 0.3
    a = s.get("area", 0)
    bonus += 0.6 if a > 50_000 else 0.4 if a > 5_000 else 0.2 if a > 1_000 else 0
    try:
        if float(t.get("building:levels", "0").split(";")[0]) >= 5:
            bonus += 0.2
    except ValueError:
        pass
    if t.get("description") or s.get("wp"):
        bonus += 0.2
    if s.get("parts", 1) > 3:
        bonus += 0.2
    if c["group"] == "urbex" and t.get("building:condition") == "ruinous":
        bonus += 0.2
    if s.get("src") == "user":
        bonus += 1.0
    if s.get("src") == "wd" and s["cat"] == "abandoned_rail":
        # nieczynna stacja z Wikidaty: nie wiadomo, czy budynek stoi – bez zdjęcia niżej w rankingu
        bonus -= 1.0 if s.get("photos") else 2.0
    sc = c["score"] + min(2.5, bonus) + (0.2 if t.get("name") else -0.8)
    return max(1.0, min(10.0, sc))


def vibes_of(s, year):
    t = s["tags"]
    v = list(CAT[s["cat"]]["vibes"])
    mat = (t.get("building:material", "") + t.get("material", "")).lower()
    if "brick" in mat:
        v.append("cegła")
    if "concrete" in mat:
        v.append("beton")
    if "steel" in mat or "metal" in mat:
        v.append("stal")
    if "glass" in mat:
        v.append("szkło")
    if year:
        if 1945 <= year <= 1989:
            v.append("PRL")
        elif year < 1918:
            v.append("historia")
    st = " ".join((s.get("wd") or {}).get("style", [])).lower() + t.get("building:architecture", "")
    if "brutal" in st:
        v.append("brutalizm")
    if "modern" in st:
        v.append("modernizm")
    if "socre" in st or "socialist" in st:
        v.append("socrealizm")
    if t.get("lit") == "yes":
        v.append("oświetlone")
    return list(dict.fromkeys(v))


def legal_of(s):
    c = CAT[s["cat"]]
    t = s["tags"]
    legal = c["legal"]
    acc = t.get("access", "")
    if acc in ("private", "no") and legal in ("public", "heritage"):
        legal = "private"
    if t.get("military") or t.get("landuse") == "military":
        legal = "restricted"
    if acc in ("yes", "permissive") and legal == "private":
        legal = "public"
    return legal


def warnings_of(s, legal):
    t = s["tags"]
    w = list(CATEGORY_WARNINGS.get(s["cat"], []))
    if t.get("building:condition") == "ruinous":
        w.append("Oznaczony jako budynek w ruinie – ryzyko zawalenia")
    if t.get("access") in ("private", "no"):
        w.append("W OSM oznaczony jako teren bez wstępu (access=private/no)")
    if t.get("fee") == "yes":
        w.append("Wstęp płatny")
    if t.get("opening_hours"):
        w.append(f"Godziny otwarcia: {t['opening_hours'][:80]}")
    return w


def risk_of(s):
    r = CAT[s["cat"]]["risk"]
    if s["tags"].get("building:condition") == "ruinous":
        r = max(r, 2)
    return r


class Ref:
    def __init__(self, ref):
        self.airports = ref.get("airports", [])
        self.hosp = {}
        for h in ref.get("hospitals", []):
            self.hosp.setdefault((int(h[0] * 2), int(h[1] * 2)), []).append(h)
        self.parks = ref.get("parks", [])
        self.voiv = ref.get("voiv", [])
        self.vnames = [v["name"] for v in self.voiv]
        grid = {}
        places = ref.get("places", [])
        for p in places:
            grid.setdefault((int(p[0] * 10), int(p[1] * 10)), []).append(p)
        self.grid = grid
        # dzielnica → miasto: punkt miasta jest w centrum, więc na obrzeżach (np. Ursynów) bliżej bywa wieś za granicą;
        # dzielnica (place=suburb/quarter) mówi, w jakim mieście naprawdę jesteśmy
        towns = {}
        for p in places:
            if p[3] in ("c", "t"):
                towns.setdefault((int(p[0] * 2), int(p[1] * 2)), []).append(p)
        self.parent = {}
        for p in places:
            if p[3] not in ("s", "q"):
                continue
            best = None
            gy, gx = int(p[0] * 2), int(p[1] * 2)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    for c in towns.get((gy + dy, gx + dx), []):
                        km = math.sqrt((c[0] - p[0]) ** 2 + ((c[1] - p[1]) * 0.63) ** 2) * 111
                        lim = 25 if c[3] == "c" else 7
                        if km < lim and (best is None or km - (10 if c[3] == "c" else 0) < best[0]):
                            best = (km - (10 if c[3] == "c" else 0), c[2])
            if best:
                self.parent[(p[0], p[1], p[2])] = best[1]
        self.park_bb = []
        for p in self.parks:
            xs, ys = [], []
            polys = p["geo"]["coordinates"] if p["geo"]["type"] == "MultiPolygon" else [p["geo"]["coordinates"]]
            for poly in polys:
                for x, y in poly[0]:
                    xs.append(x)
                    ys.append(y)
            self.park_bb.append((min(xs), min(ys), max(xs), max(ys)))
        self.voiv_bb = []
        for v in self.voiv:
            polys = v["geo"]["coordinates"] if v["geo"]["type"] == "MultiPolygon" else [v["geo"]["coordinates"]]
            xs = [x for poly in polys for x, _ in poly[0]]
            ys = [y for poly in polys for _, y in poly[0]]
            self.voiv_bb.append((min(xs), min(ys), max(xs), max(ys)))

    def place(self, lat, lon):
        """Najbliższa miejscowość (+ dzielnica dla miast)."""
        best, best_sub = None, None
        gy, gx = int(lat * 10), int(lon * 10)
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                for p in self.grid.get((gy + dy, gx + dx), []):
                    d = (p[0] - lat) ** 2 + ((p[1] - lon) * 0.63) ** 2
                    if p[3] in ("s", "q"):
                        if best_sub is None or d < best_sub[0]:
                            best_sub = (d, p)
                    elif best is None or d < best[0]:
                        best = (d, p)
        if best_sub:
            sub = best_sub[1]
            skm = math.sqrt(best_sub[0]) * 111
            city = self.parent.get((sub[0], sub[1], sub[2]))
            if city and skm < 2.5 and (not best or skm < math.sqrt(best[0]) * 111 + 0.5 or best[1][2] == city):
                return city if city == sub[2] else f"{city}, {sub[2]}"
        if not best:
            return ""
        name = best[1][2]
        km = math.sqrt(best[0]) * 111
        if best[1][3] == "c" and best_sub and math.sqrt(best_sub[0]) * 111 < 3:
            return f"{name}, {best_sub[1][2]}"
        if km > 2.5 and best[1][3] == "v":
            return f"k. {name}"
        return name

    def voivodeship(self, lat, lon):
        for i, v in enumerate(self.voiv):
            x0, y0, x1, y1 = self.voiv_bb[i]
            if x0 <= lon <= x1 and y0 <= lat <= y1 and point_in_geojson(lon, lat, v["geo"]):
                return i
        return -1

    def park(self, lat, lon):
        for i, p in enumerate(self.parks):
            x0, y0, x1, y1 = self.park_bb[i]
            if x0 <= lon <= x1 and y0 <= lat <= y1 and point_in_geojson(lon, lat, p["geo"]):
                return p["name"]
        return None

    def hospital(self, lat, lon):
        """Najbliższy szpital z SOR (emergency=yes w OSM) i najbliższy szpital w ogóle (do ~50 km)."""
        best = {}
        gy, gx = int(lat * 2), int(lon * 2)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for h in self.hosp.get((gy + dy, gx + dx), []):
                    d = haversine(lat, lon, h[0], h[1])
                    for key in (("sor", "any") if h[3] else ("any",)):
                        if d < 50 and (key not in best or d < best[key][0]):
                            best[key] = (d, h)
        out = {}
        for key, (d, h) in best.items():
            out[key] = {"n": h[2], "d": round(d, 1), "lat": h[0], "lon": h[1]}
        if "sor" in out and "any" in out and out["any"]["n"] == out["sor"]["n"]:
            del out["any"]
        return out

    def drone(self, lat, lon):
        park = self.park(lat, lon)
        if park:
            return {"lvl": 3, "txt": f"Park narodowy ({park}) – loty dronem zabronione bez zgody dyrektora parku"}
        near = None
        for a in self.airports:
            d = haversine(lat, lon, a["lat"], a["lon"])
            lim = 9 if a["big"] else 4
            if d < lim and (near is None or d < near[0]):
                near = (d, a)
        if near:
            d, a = near
            return {"lvl": 2, "txt": f"{d:.1f} km od lotniska {a['name']} – prawdopodobnie strefa CTR/ATZ, "
                                     "lot tylko po zgodzie w DroneMap (PAŻP)"}
        return {"lvl": 1, "txt": "Brak dużych stref w pobliżu (orientacyjnie) – i tak sprawdź DroneMap przed lotem"}


CONTACT_KEYS = [("phone", "tel"), ("contact:phone", "tel"), ("mobile", "tel"), ("contact:mobile", "tel"),
                ("email", "mail"), ("contact:email", "mail"), ("website", "www"), ("contact:website", "www"),
                ("url", "www"), ("facebook", "fb"), ("contact:facebook", "fb"), ("instagram", "ig"),
                ("contact:instagram", "ig")]


def contacts_of(s):
    t = s["tags"]
    out = []
    for k, kind in CONTACT_KEYS:
        for v in t.get(k, "").split(";"):
            v = v.strip()
            if v and [kind, v] not in out:
                out.append([kind, v])
    web = (s.get("wd") or {}).get("web")
    if web and ["www", web] not in out:
        out.append(["www", web])
    return out


def address_of(t):
    street = t.get("addr:street") or t.get("addr:place") or ""
    num = t.get("addr:housenumber", "")
    city = t.get("addr:city", "")
    pc = t.get("addr:postcode", "")
    a = " ".join(x for x in [street, num] if x)
    b = " ".join(x for x in [pc, city] if x)
    return ", ".join(x for x in [a, b] if x)


def plural(n, one, few, many):
    if n == 1:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def nice_name(s):
    t = s["tags"]
    nm = (t.get("name:pl") or t.get("name") or (s.get("wd") or {}).get("label") or "").strip()
    n = s.get("parts", 1)
    if not nm and n > 1 and s["cat"] == "blocks":
        nm = f"Blokowisko ({n} {plural(n, 'blok', 'bloki', 'bloków')} 10+ pięter)"
    elif not nm and n > 1 and s["cat"] == "garages":
        nm = f"Garaże ({n} {plural(n, 'rząd', 'rzędy', 'rzędów')})"
    return nm


INTERESTING = ["historic", "ruins", "building", "building:levels", "height", "start_date", "architect",
               "building:architecture", "building:material", "man_made", "military", "bunker_type", "amenity",
               "tourism", "leisure", "sport", "natural", "access", "fee", "opening_hours", "operator", "owner",
               "heritage", "surface", "artist_name", "artwork_type", "studio", "capacity", "lit", "covered", "ele",
               "depth", "length"]


def build(master, ref_raw, state):
    t0 = time.time()
    ref = Ref(ref_raw or {})
    today = dt.date.today()
    initial = state.get("initial", today.isoformat())
    rows, cells, counts = [], {}, {}
    new7 = new30 = 0
    for s in master.values():
        if s.get("gone") or s["cat"] not in CAT:
            continue
        t = s["tags"]
        wd = s.get("wd") or {}
        year = year_of(t, wd)
        sc = score_spot(s)
        legal = legal_of(s)
        c = CAT[s["cat"]]
        photos = s.get("photos", [])
        drone = ref.drone(s["lat"], s["lon"])
        place = ref.place(s["lat"], s["lon"])
        vi = ref.voivodeship(s["lat"], s["lon"])
        contacts = contacts_of(s)
        name = nice_name(s)
        try:
            age = (today - dt.date.fromisoformat(s.get("first", initial))).days
        except ValueError:
            age = 9999
        # „nowy” = wykryty po pierwszym skanie i po dodaniu jego kategorii (nowa kategoria ≠ nowe miejsca)
        is_new = s.get("first", initial) > max(initial, c.get("added", ""))
        flags = ((1 if photos else 0) | (2 if c.get("paid") else 0) | (4 if (t.get("wikipedia") or s.get("wp")) else 0)
                 | (8 if drone["lvl"] == 3 else 0) | (16 if contacts else 0)
                 | (32 if (t.get("heritage") or wd.get("her")) else 0) | (64 if is_new else 0))
        legal_i = ["public", "heritage", "private", "restricted", "business"].index(legal)
        ph = f"{photos[0]['h']}/{photos[0]['f']}" if photos else ""
        rows.append([s["id"], round(s["lat"], 5), round(s["lon"], 5), CAT_IDX[s["cat"]], round(sc * 10), name,
                     place, age, flags, vi, legal_i, risk_of(s), ph, year or 0])
        counts[s["cat"]] = counts.get(s["cat"], 0) + 1
        if is_new and age <= 7:
            new7 += 1
        if is_new and age <= 30:
            new30 += 1
        det = {
            "tags": {k: t[k] for k in INTERESTING if k in t},
            "alt": [x for x in (t.get("alt_name"), t.get("old_name"), t.get("official_name"), t.get("name")) if x and x != name][:3],
            "desc": t.get("description:pl") or t.get("description") or wd.get("desc") or "",
            "wp": s.get("wp"),
            "wd": t.get("wikidata", ""),
            "wpt": (t.get("wikipedia", "")[3:] if t.get("wikipedia", "").startswith("pl:") else wd.get("plwiki", "")),
            "style": wd.get("style", []), "arch": wd.get("arch", []),
            "photos": photos,
            "contacts": contacts,
            "addr": address_of(t),
            "vibes": vibes_of(s, year),
            "warn": warnings_of(s, legal),
            "drone": drone,
            "er": ref.hospital(s["lat"], s["lon"]),
            "area": s.get("area", 0),
            "first": s.get("first", initial),
            "src": s.get("src", "osm"),
            "cmc": s.get("cmcat") or next((v.strip()[9:].replace("_", " ") for v in (t.get("wikimedia_commons") or "").split(";")
                                           if v.strip().lower().startswith("category:")), ""),
            "img_ext": t.get("image") if t.get("image", "").startswith("http") and "wikimedia" not in t.get("image", "") else "",
            "mapillary": t.get("mapillary", ""),
        }
        if s.get("user"):
            det["user"] = s["user"]
        if s.get("reviews"):
            det["reviews"] = s["reviews"][-30:]
        if s.get("parts", 1) > 1:
            det["parts"] = s["parts"]
        cells.setdefault(cell_key(round(s["lat"], 5), round(s["lon"], 5)), {})[s["id"]] = det

    rows.sort(key=lambda r: -r[4])
    groups = [{"id": g[0], "name": g[1], "color": g[2]} for g in GROUPS]
    cats = [{"id": c["id"], "group": c["group"], "label": c["label"], "paid": bool(c.get("paid")),
             "legal": c["legal"], "risk": c["risk"], "vibes": c["vibes"], "n": counts.get(c["id"], 0)} for c in CATEGORIES]
    out_dir = DOCS_DATA
    os.makedirs(os.path.join(out_dir, "cells"), exist_ok=True)
    gen = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    save_json(os.path.join(out_dir, "index.json"), {"gen": gen, "rows": rows})
    save_json(os.path.join(out_dir, "meta.json"), {
        "gen": gen, "last_scan": state.get("last_scan"), "initial": initial, "total": len(rows),
        "new7": new7, "new30": new30, "groups": groups, "cats": cats, "voiv": ref.vnames,
        "legal": {k: {"t": v[0], "d": v[1]} for k, v in LEGAL_INFO.items()},
        "legal_order": ["public", "heritage", "private", "restricted", "business"],
        "risk": RISK_INFO, "history": state.get("history", [])[-20:],
    }, compact=False)
    # pliki komórek: zapisuj, usuń nieużywane
    existing = set(os.listdir(os.path.join(out_dir, "cells")))
    for key, d in cells.items():
        save_json(os.path.join(out_dir, "cells", key + ".json"), d)
        existing.discard(key + ".json")
    for f in existing:
        os.remove(os.path.join(out_dir, "cells", f))
    log(f"build: {len(rows)} spotów, {len(cells)} komórek, nowe 7d {new7} ({time.time() - t0:.1f}s)")
