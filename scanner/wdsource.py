"""Dodatkowe spoty z Wikidaty (licencja CC0): nieczynne stacje kolejowe, ruiny, opuszczone
i zamknięte obiekty w Polsce, których nie ma jeszcze w danych z OpenStreetMap.

Jedno zapytanie SPARQL na skan: najpierw oficjalny WDQS, a gdy nie odpowiada – mirror QLever
(Uniwersytet we Fryburgu). Portali urbexowych nie kopiujemy: ich bazy i opisy są chronione
(prawo autorskie, prawo do baz danych, regulaminy) – w aplikacji są do nich tylko linki.
"""
import json
import math
import re
from collections import defaultdict

from common import http, log

ENDPOINTS = ["https://query.wikidata.org/sparql", "https://qlever.dev/api/wikidata"]

# stan zachowania / użytkowania (P5816, P5817)
RUIN = {"Q56557159", "Q60539160", "Q106379705"}                       # ruina, częściowo zniszczony, uszkodzony
ABANDONED = {"Q63065035", "Q104664889", "Q56651571", "Q11639308", "Q55555088"}  # opuszczony, zamknięty na stałe,
# nieczynny, wycofany z eksploatacji, zagrożony
GONE = {"Q56556915", "Q111050392"}                                     # zburzony, zostały tylko fundamenty

CLASS_CAT = [  # (klasy P31, kategoria) – pierwsza pasująca wygrywa
    ({"Q55488", "Q55678", "Q4663385", "Q1339195", "Q65464941", "Q55490", "Q1402443", "Q336764", "Q55493",
      "Q115110263"}, "abandoned_rail"),
    ({"Q23413", "Q17715832", "Q365216", "Q1015644"}, "castle"),
    ({"Q3995481", "Q274153"}, "water_tower"),
    ({"Q1662011", "Q2069494", "Q185187", "Q227857", "Q181485", "Q193886", "Q114768", "Q1534870", "Q83405",
      "Q131734", "Q820477"}, "abandoned_industry"),
    ({"Q24354", "Q41253", "Q39364723", "Q16917", "Q1244442", "Q1060829", "Q483110", "Q11315", "Q27686",
      "Q1076486"},
     "abandoned_amenity"),
    ({"Q12280", "Q158438", "Q1210334", "Q25297630", "Q12042110"}, "bridge"),
]
RUIN_CLASS = {"Q109607", "Q17485079", "Q1797205"}                      # ruiny, ruiny kościoła, sztuczna ruina
SKIP_CLASS = {
    "Q728937",    # linia kolejowa (jeden punkt na całą linię)
    "Q19860854",  # nieistniejący obiekt budowlany
    "Q39614", "Q1241568", "Q21751045",  # cmentarze
    "Q953806", "Q2175765",  # przystanki autobusowe i tramwajowe
    "Q860861", "Q1277524", "Q381885",   # rzeźby, grobowce
    "Q757292", "Q1364150", "Q782667",   # przejścia graniczne, punkty poboru opłat, drogowe odcinki lotniskowe
    "Q15893266", "Q486972", "Q839954",  # przestarzałe encje, miejscowości, stanowiska archeologiczne
    "Q11707",     # restauracje (zamknięty lokal, budynek zwykle w innym użyciu)
}
RAIL_DUPE = {"abandoned_rail", "rail_heritage"}
OTHER_DUPE_GROUPS = {"urbex", "heritage", "industrial"}

QUERY = """
PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?i ?label ?c ?st ?cls ?end WHERE {
  { ?i wdt:P5817 ?st . VALUES ?st { wd:Q11639308 wd:Q104664889 wd:Q56651571 wd:Q63065035 } }
  UNION { ?i wdt:P5816 ?st . VALUES ?st { wd:Q56557159 wd:Q60539160 wd:Q63065035 wd:Q106379705 wd:Q55555088 } }
  UNION { ?i wdt:P31/wdt:P279* wd:Q109607 . BIND(wd:Q109607 AS ?st) }
  ?i wdt:P17 wd:Q36 ; wdt:P625 ?c .
  OPTIONAL { ?i rdfs:label ?label FILTER(LANG(?label) = "pl") }
  OPTIONAL { ?i wdt:P31 ?cls }
  OPTIONAL { ?i wdt:P576 ?end }
}
"""


def _q(uri):
    return (uri or "").rsplit("/", 1)[-1]


def fetch():
    """Wynik zapytania jako {QID: {...}}; None, gdy żaden endpoint nie odpowiedział."""
    for url in ENDPOINTS:
        try:
            raw = http(url, data={"query": QUERY}, timeout=180, tries=2, accept="application/sparql-results+json")
            rows = json.loads(raw)["results"]["bindings"]
        except Exception as ex:  # noqa: BLE001
            log(f"  Wikidata SPARQL {url.split('/')[2]}: {type(ex).__name__} {str(ex)[:80]}")
            continue
        items = {}
        for r in rows:
            q = _q(r["i"]["value"])
            it = items.setdefault(q, {"cls": set(), "st": set(), "label": "", "c": "", "end": False})
            it["label"] = it["label"] or r.get("label", {}).get("value", "")
            c = r["c"]["value"]
            it["c"] = min(it["c"], c) if it["c"] else c  # kilka współrzędnych → zawsze ta sama, niezależnie od serwera
            it["st"].add(_q(r["st"]["value"]))
            if "cls" in r:
                it["cls"].add(_q(r["cls"]["value"]))
            if "end" in r:
                it["end"] = True
        log(f"Wikidata SPARQL ({url.split('/')[2]}): {len(items)} obiektów")
        return items
    return None


def classify(it):
    """Kategoria SpotHunter albo None (pomijamy)."""
    cls, st = it["cls"], it["st"]
    if cls & SKIP_CLASS or st & GONE:
        return None
    rail = bool(cls & CLASS_CAT[0][0])
    if it["end"] and not rail:  # data rozbiórki/likwidacji – obiektu najpewniej nie ma
        return None
    for group, cat in CLASS_CAT:
        if cls & group:
            return cat
    if cls & RUIN_CLASS or st & RUIN:
        return "ruins"
    if st & ABANDONED:
        return "abandoned_building"
    return None


def nice_label(label, cat, cls):
    name = re.sub(r"\s*\((stacja|przystanek)[^)]*\)\s*$", "", label or "").strip()
    if cat == "abandoned_rail" and name and not re.search(r"stacj|dworz|przystan|posterun", name, re.I):
        kind = "przystanek" if cls & {"Q55678", "Q65464941"} else "stacja"
        name = f"Dawny {kind} {name}" if kind == "przystanek" else f"Dawna stacja {name}"
    return name


DESC = {
    "abandoned_rail": "Nieczynna stacja lub przystanek kolejowy (wg Wikidaty). Sprawdź na zdjęciu satelitarnym, "
                      "czy budynek dworca nadal stoi – czasem zostaje tylko peron albo nasyp.",
}


def spots(items, master, cats):
    """Nowe spoty (dict id → wpis) bez obiektów, które już są w bazie z OSM."""
    osm_q = {m["tags"].get("wikidata") for m in master.values() if m.get("src") == "osm"}
    grid = defaultdict(list)
    for m in master.values():
        if m.get("src") == "osm" and not m.get("gone"):
            grid[(round(m["lat"], 2), round(m["lon"], 2))].append(m)

    def dupe(lat, lon, cat):
        for dl in (-0.01, 0, 0.01):
            for dn in (-0.01, 0, 0.01):
                for m in grid.get((round(lat + dl, 2), round(lon + dn, 2)), []):
                    same = m["cat"] in RAIL_DUPE if cat == "abandoned_rail" else cats[m["cat"]]["group"] in OTHER_DUPE_GROUPS
                    if same and math.hypot((m["lat"] - lat) * 111.2,
                                           (m["lon"] - lon) * 111.2 * math.cos(math.radians(lat))) <= 0.25:
                        return True
        return False

    out, skipped = {}, 0
    for q, it in items.items():
        cat = classify(it)
        mm = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", it["c"], re.I)
        if not cat or not mm or q in osm_q:
            skipped += 1
            continue
        lon, lat = float(mm.group(1)), float(mm.group(2))
        if not (48.9 < lat < 55.0 and 14.0 < lon < 24.3) or dupe(lat, lon, cat):
            skipped += 1
            continue
        tags = {"wikidata": q, "name": nice_label(it["label"], cat, it["cls"])}
        if not tags["name"]:
            del tags["name"]
        if cat in DESC:
            tags["description"] = DESC[cat]
        out[q] = {"lat": round(lat, 6), "lon": round(lon, 6), "cat": cat, "area": 0, "tags": tags, "parts": 1}
    log(f"Wikidata: {len(out)} spotów spoza OSM (pominięte {skipped}: już w OSM, rozebrane lub nie do filmowania)")
    return out


def merge(master, found, state, today):
    """Dodaje nowe, aktualizuje i oznacza zniknięte spoty z Wikidaty (tylko gdy wynik wygląda na kompletny)."""
    prev = state.get("last_wd") or 0
    ok = len(found) > 0.6 * prev
    first = state.get("initial", today) if not state.get("wd_since") else today  # pierwszy import nie zalewa „Nowych”
    new = changed = gone = back = 0
    for sid, f in found.items():
        m = master.get(sid)
        if not m:
            master[sid] = dict(f, id=sid, first=first, src="wd")
            new += 1
            continue
        if m.get("src") != "wd":
            continue
        if m.pop("gone", None):
            back += 1
        if any(m.get(k) != v for k, v in f.items()):
            m.update(f)
            m["upd"] = today
            changed += 1
    if ok:
        for sid, m in master.items():
            if m.get("src") == "wd" and sid not in found and not m.get("gone"):
                m["gone"] = today
                gone += 1
        state["last_wd"] = len(found)
    else:
        log(f"UWAGA: Wikidata dała {len(found)} spotów wobec {prev} ostatnio – nie oznaczam zniknięć")
    state.setdefault("wd_since", today)
    log(f"Wikidata scalanie: nowe {new}, zmienione {changed}, zniknęły {gone}, wróciły {back}")
    return {"new": new, "gone": gone}
