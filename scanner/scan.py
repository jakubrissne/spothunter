"""SpotHunter – główny skaner.

  python scan.py                       # pełny cykl: zrzut OSM Polski (Geofabrik) → scalanie → wzbogacanie → dane
  python scan.py --pbf plik.osm.pbf    # test na mniejszym pliku (np. jedno województwo)
  python scan.py --build-only          # tylko przebuduj docs/data z data/spots.jsonl

Baza główna: data/spots.jsonl (jedna linia = jeden spot, posortowane po id → małe diffy w gicie).
"""
import argparse
import datetime as dt
import json
import os
import time

import osm
import pbf
import wiki
from build import build
from common import DATA, get_json, load_json, log, point_in_geojson, save_json

MASTER = os.path.join(DATA, "spots.jsonl")
STATE = os.path.join(DATA, "state.json")
REF = os.path.join(DATA, "ref.json")
TODAY = dt.date.today().isoformat()

VOIVODESHIPS = ["dolnośląskie", "kujawsko-pomorskie", "lubelskie", "lubuskie", "łódzkie", "małopolskie",
                "mazowieckie", "opolskie", "podkarpackie", "podlaskie", "pomorskie", "śląskie", "świętokrzyskie",
                "warmińsko-mazurskie", "wielkopolskie", "zachodniopomorskie"]


def load_master():
    spots = {}
    if os.path.exists(MASTER):
        with open(MASTER, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    s = json.loads(line)
                    spots[s["id"]] = s
    return spots


def save_master(spots):
    tmp = MASTER + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for sid in sorted(spots):
            f.write(json.dumps(spots[sid], ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n")
    os.replace(tmp, MASTER)


# ---------------- dane referencyjne ----------------
PBF_URL = "https://download.geofabrik.de/europe/poland-latest.osm.pbf"


def nominatim(path):
    time.sleep(1.1)  # polityka Nominatim: max 1 zapytanie/s
    return get_json("https://nominatim.openstreetmap.org/" + path, timeout=90)


def download_pbf(max_age_h=20):
    import urllib.request
    from common import UA
    path = os.path.join(DATA, "cache", "poland-latest.osm.pbf")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < max_age_h * 3600:
        log("PBF: używam pobranego pliku", path)
        return path
    log("PBF: pobieram", PBF_URL)
    t = time.time()
    req = urllib.request.Request(PBF_URL, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=600) as r, open(path + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length", 0))
        got, nxt = 0, 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if got >= nxt:
                log(f"  {got >> 20} / {total >> 20} MB")
                nxt += 256 << 20
    os.replace(path + ".part", path)
    log(f"PBF: pobrano w {time.time() - t:.0f}s")
    return path


def refresh_reference(pbf_ref, full):
    """Miejscowości i lotniska z PBF; polygony parków narodowych i województw z Nominatim (raz w miesiącu)."""
    import urllib.parse
    ref = load_json(REF, {}) or {}
    if full or not ref.get("places"):
        ref["places"] = sorted(pbf_ref["places"])
        ref["airports"] = sorted(pbf_ref["airports"], key=lambda a: a["name"])
    old = (time.time() - ref.get("poly_ts", 0)) / 86400 > 30
    if old or not ref.get("voiv"):
        log("odświeżam polygony parków narodowych i województw (Nominatim)…")
        rels = [p["rel"] for p in pbf_ref.get("parks", [])] or [p.get("rel") for p in ref.get("parks", []) if p.get("rel")]
        parks = []
        for i in range(0, len(rels), 40):
            ids = ",".join(f"R{r}" for r in rels[i:i + 40])
            try:
                for r in nominatim(f"lookup?osm_ids={ids}&polygon_geojson=1&polygon_threshold=0.002&format=json"):
                    if r.get("geojson", {}).get("type") in ("Polygon", "MultiPolygon"):
                        parks.append({"rel": r.get("osm_id"), "name": r.get("name") or r.get("display_name", "").split(",")[0],
                                      "geo": r["geojson"]})
            except Exception as ex:  # noqa: BLE001
                log("  parki:", ex)
        voiv = []
        for v in VOIVODESHIPS:
            try:
                r = nominatim("search?" + urllib.parse.urlencode({"state": "województwo " + v, "country": "Polska",
                              "polygon_geojson": 1, "polygon_threshold": 0.005, "format": "json", "limit": 1}))
                if r and r[0].get("geojson", {}).get("type") in ("Polygon", "MultiPolygon"):
                    voiv.append({"name": v, "geo": r[0]["geojson"]})
                else:
                    log("  brak polygonu dla", v)
            except Exception as ex:  # noqa: BLE001
                log("  województwo", v, ex)
        if parks:
            ref["parks"] = sorted(parks, key=lambda p: p["name"])
        if len(voiv) == 16:
            ref["voiv"] = voiv
            ref["poly_ts"] = time.time()
        elif voiv and not ref.get("voiv"):
            ref["voiv"] = voiv
    save_json(REF, ref)
    log(f"ref: miejscowości {len(ref.get('places', []))}, lotniska {len(ref.get('airports', []))}, "
        f"parki {len(ref.get('parks', []))}, województwa {len(ref.get('voiv', []))}")
    return ref


# ---------------- scalanie ----------------
def tile_index(lat, lon, rows, cols):
    s, w, n, e = osm.PL_BBOX
    r = min(rows - 1, max(0, int((lat - s) / ((n - s) / rows))))
    c = min(cols - 1, max(0, int((lon - w) / ((e - w) / cols))))
    return r * cols + c


def merge(master, fetched, mark_gone):
    new = changed = gone = back = 0
    for sid, f in fetched.items():
        m = master.get(sid)
        core = {k: f[k] for k in ("lat", "lon", "cat", "area", "tags")}
        core["parts"] = f.get("parts", 1)
        if not m:
            master[sid] = dict(core, id=sid, first=TODAY, src="osm")
            new += 1
            continue
        if m.get("gone"):
            del m["gone"]
            back += 1
        if any(m.get(k) != v for k, v in core.items()):
            if m.get("tags", {}).get("wikidata") != core["tags"].get("wikidata"):
                m.pop("wd", None)
                m.setdefault("enr", {}).pop("wd", None)
            m.update(core)
            m["upd"] = TODAY
            changed += 1
    for sid, m in master.items():
        if m.get("src") != "osm" or sid in fetched or m.get("gone"):
            continue
        if mark_gone:
            m["gone"] = TODAY
            gone += 1
    log(f"scalanie: nowe {new}, zmienione {changed}, zniknęły {gone}, wróciły {back}, razem {len(master)}")
    return {"new": new, "changed": changed, "gone": gone}


# ---------------- wzbogacanie ----------------
def days_since(d):
    try:
        return (dt.date.today() - dt.date.fromisoformat(d)).days
    except (TypeError, ValueError):
        return 10_000


def enrich(master, budget_min, geo_limit):
    t_end = time.time() + budget_min * 60
    live = [s for s in master.values() if not s.get("gone")]
    stats = {"wd": 0, "wp": 0, "cat": 0, "geo": 0, "info": 0}

    # 1) Wikidata
    need = [s for s in live if s["tags"].get("wikidata", "").startswith("Q") and days_since(s.get("enr", {}).get("wd")) > 45]
    if need:
        qids = sorted({s["tags"]["wikidata"].split(";")[0].strip() for s in need})
        log(f"Wikidata: {len(qids)} obiektów")
        data = wiki.wikidata_batch(qids)
        extra = sorted({x for d in data.values() for x in d.get("style", []) + d.get("arch", [])})
        labels = wiki.wikidata_labels(extra) if extra else {}
        for s in need:
            d = data.get(s["tags"]["wikidata"].split(";")[0].strip())
            if d is None:
                continue
            d = dict(d)
            d["style"] = [labels.get(x, x) for x in d.get("style", [])]
            d["arch"] = [labels.get(x, x) for x in d.get("arch", [])]
            s["wd"] = {k: v for k, v in d.items() if v}
            s.setdefault("enr", {})["wd"] = TODAY
            stats["wd"] += 1

    # 2) Wikipedia
    def wp_title(s):
        t = s["tags"].get("wikipedia", "")
        if t.startswith("pl:"):
            return t[3:].strip()
        return (s.get("wd") or {}).get("plwiki")
    need = [s for s in live if wp_title(s) and days_since(s.get("enr", {}).get("wp")) > 60]
    if need and time.time() < t_end:
        titles = sorted({wp_title(s) for s in need})
        log(f"Wikipedia: {len(titles)} artykułów")
        ex = wiki.wikipedia_extracts(titles)
        for s in need:
            tt, text = ex.get(wp_title(s), (None, ""))
            if tt:
                s["wp"] = {"t": tt, "x": text}
            s.setdefault("enr", {})["wp"] = TODAY
            stats["wp"] += 1

    # 3) Zdjęcia: tagi + Wikidata + kategorie Commons
    pending_info = {}
    for s in live:
        if days_since(s.get("enr", {}).get("ph")) <= 60 or time.time() > t_end:
            continue
        files, cats = wiki.files_from_tags(s["tags"])
        wd = s.get("wd") or {}
        files += wd.get("img", [])
        if wd.get("cat"):
            cats.append(wd["cat"])
        src = {f: "obiekt" for f in files}
        if len(files) < 6:
            for c in cats[:1]:
                for f in wiki.commons_category_files(c, 8 - len(files)):
                    if f not in src:
                        files.append(f)
                        src[f] = "obiekt"
                stats["cat"] += 1
                pass
        if files:
            s["_ph"] = [(f, src[f], None) for f in files[:8]]
            pending_info[s["id"]] = s
        s.setdefault("enr", {})["ph"] = TODAY

    # 4) Geowyszukiwanie zdjęć w pobliżu (dla najlepszych spotów bez zdjęć)
    from build import score_spot
    cand = [s for s in live if not s.get("photos") and not s.get("_ph") and days_since(s.get("enr", {}).get("geo")) > 90]
    cand.sort(key=lambda s: -score_spot(s))
    log(f"Commons geosearch: kandydatów {len(cand)}, limit {geo_limit}")
    for s in cand[:geo_limit]:
        if time.time() > t_end:
            log("  koniec budżetu czasu na zdjęcia")
            break
        radius = max(60, min(400, (s.get("area", 0) ** 0.5) / 2 + 60))
        try:
            found = wiki.commons_geosearch(s["lat"], s["lon"], radius)
        except Exception as ex:  # noqa: BLE001
            log("  geosearch", s["id"], ex)
            continue
        s.setdefault("enr", {})["geo"] = TODAY
        stats["geo"] += 1
        if found:
            s["_ph"] = [(f, "okolica", d) for f, d in found]
            pending_info[s["id"]] = s
        pass

    # 5) Autor / licencja dla zdjęć
    allfiles = sorted({f for s in pending_info.values() for f, _, _ in s["_ph"]})
    if allfiles:
        log(f"Commons imageinfo: {len(allfiles)} plików")
        info = wiki.commons_info(allfiles)
        for s in pending_info.values():
            photos = []
            for f, src, dist in s.pop("_ph"):
                i = info.get(f)
                if not i or (i.get("w") or 0) < 300:
                    continue
                p = {"f": f, "h": wiki.file_hash(f), "a": i["a"], "l": i["l"], "s": src}
                if dist is not None:
                    p["d"] = dist
                photos.append(p)
            if photos:
                s["photos"] = photos[:8]
            stats["info"] += 1
    for s in live:
        s.pop("_ph", None)
    log("wzbogacanie:", stats)
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--pbf", help="własny plik .osm.pbf (np. jedno województwo – wtedy nic nie jest oznaczane jako zniknięte)")
    ap.add_argument("--budget-min", type=float, default=40, help="czas na wzbogacanie (zdjęcia, opisy)")
    ap.add_argument("--geo-limit", type=int, default=2500)
    ap.add_argument("--no-enrich", action="store_true")
    a = ap.parse_args()

    pl = load_json(os.path.join(DATA, "poland.geojson"))
    state = load_json(STATE, {}) or {}
    master = load_master()
    scan_stats = {}

    if not a.build_only:
        full = not a.pbf
        path = a.pbf or download_pbf()
        fetched, pbf_ref = pbf.extract(path)
        fetched = {k: v for k, v in fetched.items() if point_in_geojson(v["lon"], v["lat"], pl)}
        log("duplikaty scalone:", osm.dedupe(fetched))
        ref = refresh_reference(pbf_ref, full)
        scan_stats = merge(master, fetched, mark_gone=full and len(fetched) > 0.8 * sum(1 for m in master.values() if not m.get("gone")))
        if not a.no_enrich:
            scan_stats["enrich"] = enrich(master, a.budget_min, a.geo_limit)
        save_master(master)
        state.setdefault("initial", TODAY)
        state["last_scan"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
        hist = state.setdefault("history", [])
        hist.append({"t": state["last_scan"], "new": scan_stats.get("new", 0), "gone": scan_stats.get("gone", 0),
                     "total": sum(1 for m in master.values() if not m.get("gone")),
                     "photos": (scan_stats.get("enrich") or {}).get("info", 0)})
        state["history"] = hist[-60:]
        save_json(STATE, state, compact=False)
    else:
        ref = load_json(REF, {}) or {}
    build(master, ref, state)


if __name__ == "__main__":
    main()
