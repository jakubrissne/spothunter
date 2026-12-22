"""SpotHunter – główny skaner.

  python scan.py                       # pełny cykl: zrzut OSM Polski (Geofabrik) → scalanie → wzbogacanie → dane
  python scan.py --pbf plik.osm.pbf    # test na mniejszym pliku (np. jedno województwo)
  python scan.py --build-only          # tylko przebuduj docs/data z data/spots.jsonl

Źródła spotów: OpenStreetMap (zrzut Geofabrik) + Wikidata (CC0: nieczynne stacje, ruiny, opuszczone obiekty
spoza OSM) + Wikimedia Commons (kategorie opuszczonych miejsc i ruin: spoty ze zdjęciami, zdjęcia dla
istniejących spotów) + zgłoszenia ekipy (issues.py).

Baza główna: data/spots.jsonl (jedna linia = jeden spot, posortowane po id → małe diffy w gicie).
"""
import argparse
import datetime as dt
import json
import os
import time

import cmsource
import osm
import pbf
import wdsource
import wiki
from build import build
from categories import CATEGORIES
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
PBF_URLS = ["https://download.geofabrik.de/europe/poland-latest.osm.pbf",
            "https://download.openstreetmap.fr/extracts/europe/poland-latest.osm.pbf"]  # zapas: mirror OSM France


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
    last = None
    for url in PBF_URLS:
        for attempt in range(3):
            log("PBF: pobieram", url, f"(próba {attempt + 1})")
            t = time.time()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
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
                if total and got != total:
                    raise OSError(f"niepełny plik: {got} z {total} B")
                os.replace(path + ".part", path)
                log(f"PBF: pobrano w {time.time() - t:.0f}s")
                return path
            except Exception as ex:  # noqa: BLE001 – sieć, przerwane pobieranie
                last = ex
                log(f"  PBF: błąd ({ex}) – {'ponawiam za ' + str(60 * (attempt + 1)) + 's' if attempt < 2 else 'próbuję innego źródła'}")
                if attempt < 2:
                    time.sleep(60 * (attempt + 1))
    raise last


def refresh_reference(pbf_ref, full):
    """Miejscowości i lotniska z PBF; polygony parków narodowych i województw z Nominatim (raz w miesiącu)."""
    import urllib.parse
    ref = load_json(REF, {}) or {}
    if full or not ref.get("places"):
        ref["places"] = sorted(pbf_ref["places"])
        ref["airports"] = sorted(pbf_ref["airports"], key=lambda a: a["name"])
    if pbf_ref.get("hospitals") and (full or not ref.get("hospitals")):
        ref["hospitals"] = pbf_ref["hospitals"]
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


def prune(master, days=120):
    """Usuwa z bazy spoty zniknięte dawno temu (chyba że mają opinie ekipy albo pochodzą od ekipy)."""
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    old = [sid for sid, m in master.items()
           if m.get("gone") and m["gone"] < cut and not m.get("reviews") and m.get("src") in ("osm", "wd", "cm")]
    for sid in old:
        del master[sid]
    if old:
        log(f"usunięto {len(old)} spotów zniknętych ponad {days} dni temu")
    return len(old)


# ---------------- wzbogacanie ----------------
def days_since(d):
    try:
        return (dt.date.today() - dt.date.fromisoformat(d)).days
    except (TypeError, ValueError):
        return 10_000


def _photos_from(files_src, info):
    photos = []
    for f, src, dist in files_src:
        i = info.get(f)
        if not i or (i.get("w") or 0) < 300:
            continue
        p = {"f": f, "h": wiki.file_hash(f), "a": i["a"], "l": i["l"], "s": src}
        if dist is not None:
            p["d"] = dist
        photos.append(p)
    return photos


def enrich(master, budget_min, geo_limit):
    """Wikidata → Wikipedia → zdjęcia. Każdy etap przerywa się przy limicie API i wraca przy kolejnym skanie."""
    from build import score_spot
    from common import RateLimited
    t_end = time.time() + budget_min * 60
    import common
    common.DEADLINE[0] = t_end
    live = sorted((s for s in master.values() if not s.get("gone")), key=lambda s: -score_spot(s))
    stats = {"wd": 0, "wp": 0, "direct": 0, "cat": 0, "geo": 0, "photos": 0, "stopped": []}
    enr = lambda s: s.setdefault("enr", {})  # noqa: E731

    def stopped(stage, ex):
        log(f"  {stage}: przerwano ({type(ex).__name__}: {str(ex)[:90]}) – dokończymy przy następnym skanie")
        stats["stopped"].append(stage)

    # 1) Wikidata
    need = [s for s in live if s["tags"].get("wikidata", "").startswith("Q") and days_since(enr(s).get("wd")) > 45]
    qid = lambda s: s["tags"]["wikidata"].split(";")[0].strip()  # noqa: E731
    if need:
        qids = list(dict.fromkeys(qid(s) for s in need))
        log(f"Wikidata: {len(qids)} obiektów")
        data = {}
        try:
            for i in range(0, len(qids), 500):
                if time.time() > t_end:
                    break
                data.update(wiki.wikidata_batch(qids[i:i + 500]))
            extra = sorted({x for d in data.values() for x in d.get("style", []) + d.get("arch", [])})
            labels = wiki.wikidata_labels(extra) if extra else {}
        except (RateLimited, wiki.ApiError, OSError) as ex:
            stopped("wikidata", ex)
            labels = {}
        for s in need:
            d = data.get(qid(s))
            if d is None:
                continue
            d = dict(d)
            d["style"] = [labels.get(x, x) for x in d.get("style", [])]
            d["arch"] = [labels.get(x, x) for x in d.get("arch", [])]
            s["wd"] = {k: v for k, v in d.items() if v}
            enr(s)["wd"] = TODAY
            stats["wd"] += 1

    # 2) Wikipedia
    def wp_title(s):
        t = s["tags"].get("wikipedia", "")
        if t.startswith("pl:"):
            return t[3:].strip()
        return (s.get("wd") or {}).get("plwiki")
    need = [s for s in live if wp_title(s) and days_since(enr(s).get("wp")) > 60]
    if need and time.time() < t_end:
        titles = list(dict.fromkeys(wp_title(s) for s in need))
        log(f"Wikipedia: {len(titles)} artykułów")
        ex_ = {}
        try:
            for i in range(0, len(titles), 200):
                if time.time() > t_end:
                    break
                ex_.update(wiki.wikipedia_extracts(titles[i:i + 200]))
        except (RateLimited, wiki.ApiError, OSError) as ex:
            stopped("wikipedia", ex)
        for s in need:
            if wp_title(s) not in ex_:
                continue
            tt, text = ex_[wp_title(s)]
            if tt:
                s["wp"] = {"t": tt, "x": text}
            enr(s)["wp"] = TODAY
            stats["wp"] += 1

    # 3) Zdjęcia wskazane wprost (tag image/wikimedia_commons, Wikidata P18) – tylko zbiorcze imageinfo
    direct = {}
    for s in live:
        if days_since(enr(s).get("ph")) <= 60:
            continue
        files, _ = wiki.files_from_tags(s["tags"])
        files = list(dict.fromkeys(files + (s.get("wd") or {}).get("img", [])))
        direct[s["id"]] = [(f, "obiekt", None) for f in files[:6]]
    allf = sorted({f for v in direct.values() for f, _, _ in v})
    log(f"Zdjęcia bezpośrednie: {len(allf)} plików dla {sum(1 for v in direct.values() if v)} spotów")
    info = {}
    try:
        for i in range(0, len(allf), 500):
            info.update(wiki.commons_info(allf[i:i + 500]))
        for sid, lst in direct.items():
            s = master[sid]
            ph = _photos_from(lst, info)
            if ph:
                s["photos"] = ph + [p for p in s.get("photos", []) if p["f"] not in {x["f"] for x in ph}][:8 - len(ph)]
                stats["direct"] += 1
            enr(s)["ph"] = TODAY
    except (RateLimited, wiki.ApiError, OSError) as ex:
        stopped("zdjęcia", ex)

    # 4) Więcej zdjęć z kategorii Commons (najlepsze spoty najpierw)
    extra = {}
    errors = 0
    for s in live:
        if time.time() > t_end or errors >= 5:
            break
        cats = wiki.files_from_tags(s["tags"])[1] + ([s["wd"]["cat"]] if (s.get("wd") or {}).get("cat") else [])
        if not cats or len(s.get("photos", [])) >= 5 or days_since(enr(s).get("cat")) <= 90:
            continue
        try:
            got = wiki.commons_category_files(cats[0], 6)
            errors = 0
        except RateLimited as ex:
            stopped("kategorie", ex)
            break
        except (wiki.ApiError, OSError) as ex:
            errors += 1
            log("  kategoria", cats[0], ex)
            continue
        have = {p["f"] for p in s.get("photos", [])}
        extra[s["id"]] = [(f, "obiekt", None) for f in got if f not in have]
        enr(s)["cat"] = TODAY
        stats["cat"] += 1

    # 5) Zdjęcia z okolicy (geosearch) dla najlepszych spotów bez zdjęć
    cand = [s for s in live if not s.get("photos") and not extra.get(s["id"]) and days_since(enr(s).get("geo")) > 90]
    log(f"Commons geosearch: kandydatów {len(cand)}, limit {geo_limit}")
    errors = 0
    for s in cand[:geo_limit]:
        if time.time() > t_end or errors >= 5:
            break
        radius = max(60, min(400, (s.get("area", 0) ** 0.5) / 2 + 60))
        try:
            found = wiki.commons_geosearch(s["lat"], s["lon"], radius)
            errors = 0
        except RateLimited as ex:
            stopped("geosearch", ex)
            break
        except (wiki.ApiError, OSError) as ex:
            errors += 1
            log("  geosearch", s["id"], ex)
            time.sleep(5 * errors)
            continue
        enr(s)["geo"] = TODAY
        stats["geo"] += 1
        if found:
            extra[s["id"]] = [(f, "okolica", d) for f, d in found]

    # 6) Autor i licencja dla dodatkowych zdjęć
    allf = sorted({f for v in extra.values() for f, _, _ in v} - set(info))
    if allf:
        log(f"Commons imageinfo: {len(allf)} plików")
        try:
            for i in range(0, len(allf), 500):
                info.update(wiki.commons_info(allf[i:i + 500]))
        except (RateLimited, wiki.ApiError, OSError) as ex:
            stopped("imageinfo", ex)
            for sid in extra:  # bez licencji nie pokażemy zdjęć – spróbujemy ponownie następnym razem
                enr(master[sid]).pop("geo", None)
                enr(master[sid]).pop("cat", None)
            extra = {}
    for sid, lst in extra.items():
        ph = _photos_from(lst, info)
        if ph:
            s = master[sid]
            s["photos"] = (s.get("photos", []) + ph)[:8]
            stats["photos"] += 1
    log("wzbogacanie:", stats)
    return stats


def add_wikidata(master, state):
    """Spoty z Wikidaty, których nie ma w OSM (jedno zapytanie SPARQL)."""
    items = wdsource.fetch()
    if items is None:
        log("Wikidata: brak odpowiedzi – spoty z Wikidaty zostają bez zmian")
        return {"new": 0, "gone": 0, "err": "sparql"}
    found = wdsource.spots(items, master, {c["id"]: c for c in CATEGORIES})
    return wdsource.merge(master, found, state, TODAY)


def add_commons(master, state, poland, budget_min):
    """Spoty i zdjęcia z kategorii Wikimedia Commons (opuszczone miejsca, ruiny, nieczynne obiekty)."""
    try:
        store, _ = cmsource.fetch(budget_min)
    except Exception as ex:  # noqa: BLE001 – błąd Commons nie może zatrzymać skanu
        log(f"Commons: błąd ({type(ex).__name__}: {str(ex)[:90]}) – używam zapisanej pamięci")
        store = cmsource.load()
    if not store:
        return {"new": 0, "gone": 0, "err": "commons"}
    found, attach = cmsource.spots(store, master, {c["id"]: c for c in CATEGORIES}, poland)
    return cmsource.merge(master, found, attach, state, TODAY)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-only", action="store_true")
    ap.add_argument("--pbf", help="własny plik .osm.pbf (np. jedno województwo – wtedy nic nie jest oznaczane jako zniknięte)")
    ap.add_argument("--budget-min", type=float, default=40, help="czas na wzbogacanie (zdjęcia, opisy)")
    ap.add_argument("--geo-limit", type=int, default=2500)
    ap.add_argument("--no-enrich", action="store_true")
    ap.add_argument("--no-wd", action="store_true", help="bez dodatkowych spotów z Wikidaty")
    ap.add_argument("--no-cm", action="store_true", help="bez spotów i zdjęć z kategorii Wikimedia Commons")
    ap.add_argument("--cm-min", type=float, default=10, help="czas na odświeżanie kategorii Commons")
    a = ap.parse_args()

    pl = load_json(os.path.join(DATA, "poland.geojson"))
    state = load_json(STATE, {}) or {}
    master = load_master()
    scan_stats = {}

    if a.build_only:
        ref = load_json(REF, {}) or {}
    else:
        full = not a.pbf
        try:
            path = a.pbf or download_pbf()
        except Exception as ex:  # noqa: BLE001
            # bez świeżego zrzutu OSM: dziś tylko Wikidata, zdjęcia/opisy i przebudowa; spoty z OSM odświeży jutrzejszy skan
            print(f"::warning::Nie udało się pobrać zrzutu OSM ({ex}) – dziś bez nowych spotów z OSM", flush=True)
            path = None
        if path is None:
            scan_stats = {"new": 0, "gone": 0, "err": "pbf"}
            ref = load_json(REF, {}) or {}
        else:
            fetched, pbf_ref = pbf.extract(path)
            fetched = {k: v for k, v in fetched.items() if point_in_geojson(v["lon"], v["lat"], pl)}
            log("duplikaty scalone:", osm.dedupe(fetched))
            log("bloki i garaże zgrupowane:", osm.cluster(fetched))
            ref = refresh_reference(pbf_ref, full)
            # bezpiecznik na uszkodzony zrzut: porównanie z liczbą z poprzedniego pełnego skanu
            # (nie z bazą – po zmianie reguł, np. grupowaniu bloków, liczba może jednorazowo spaść)
            prev = state.get("last_fetched") or sum(1 for m in master.values() if not m.get("gone") and m.get("src") == "osm")
            ok = len(fetched) > 0.6 * prev
            if full and not ok:
                log(f"UWAGA: tylko {len(fetched)} spotów wobec {prev} ostatnio – nie oznaczam zniknięć")
            scan_stats = merge(master, fetched, mark_gone=full and ok)
            if full and ok:
                state["last_fetched"] = len(fetched)
        if full and not a.no_wd:  # regionalny test (--pbf) nie ma całej Polski do porównania
            scan_stats["wd"] = add_wikidata(master, state)
        if full and not a.no_cm:
            scan_stats["cm"] = add_commons(master, state, pl, a.cm_min)
        scan_stats["pruned"] = prune(master)
        if not a.no_enrich:
            scan_stats["enrich"] = enrich(master, a.budget_min, a.geo_limit)
        save_master(master)
        state.setdefault("initial", TODAY)
        if path is not None:
            state["last_scan"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
            hist = state.setdefault("history", [])
            hist.append({"t": state["last_scan"],
                         "new": scan_stats.get("new", 0) + sum((scan_stats.get(k) or {}).get("new", 0) for k in ("wd", "cm")),
                         "gone": scan_stats.get("gone", 0) + sum((scan_stats.get(k) or {}).get("gone", 0) for k in ("wd", "cm")),
                         "total": sum(1 for m in master.values() if not m.get("gone")),
                         "photos": (scan_stats.get("enrich") or {}).get("info", 0)})
            state["history"] = hist[-60:]
        save_json(STATE, state, compact=False)
    build(master, ref, state)


if __name__ == "__main__":
    main()
