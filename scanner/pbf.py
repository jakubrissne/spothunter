"""Wyciąganie spotów z pliku .osm.pbf (zrzut Geofabrik) przy pomocy pyosmium.

Filtry działają w C++, więc do Pythona trafiają tylko obiekty z interesującymi tagami.
Przebiegi:
  A) KeyFilter  – obiekty z wybranymi kluczami
  B) TagFilter  – obiekty z wybranymi parami klucz=wartość (+ miejscowości i lotniska)
  C) IdFilter   – drogi (ways) będące członkami pasujących relacji
  D) IdFilter   – węzły potrzebne do policzenia środka i rozmiaru dróg
"""
import math
import re
import time

import osmium
import osmium.filter as F

from categories import CATEGORIES
from common import log
from osm import KEEP_TAGS, classify, passes_gate

MAX_REFS = 60  # ile węzłów drogi bierzemy do bboxa (próbkowanie)


def plan_filters():
    keys, pairs = set(), set()
    for c in CATEGORIES:
        for cond in c["conds"]:
            eq = [(k, v) for k, op, v in cond if op == "="]
            if eq:
                pairs.add(eq[0])
                continue
            cand = [k for k, op, v in cond if op in ("*", "~", ">=")]
            # wolimy klucze z dwukropkiem (abandoned:…, building:levels) – są rzadsze
            cand.sort(key=lambda k: (":" not in k, k in ("building", "name", "highway")))
            keys.add(cand[0])
    return sorted(keys), sorted(pairs)


REF_PAIRS = [("place", "city"), ("place", "town"), ("place", "village"), ("place", "suburb"), ("place", "quarter"),
             ("aeroway", "aerodrome"), ("boundary", "national_park"), ("amenity", "hospital"),
             ("emergency", "emergency_ward_entrance")]
# szpitale, które nie przyjmą rannego dorosłego z ulicy
NOT_ER = re.compile(r"opieku[nń]cz|\bzol\b|hospicj|psychiatr|okulist|rehabilit|uzdrow|sanator|dzieci|weteryn|stomatolog|"
                    r"dializ|onkolog|geriatr|uzale[zż]nie|odwyk|ginekolog|po[lł]o[zż]nic|neuroz|paliatyw", re.I)


def sample(refs):
    if len(refs) <= MAX_REFS:
        return refs
    step = len(refs) / MAX_REFS
    return [refs[int(i * step)] for i in range(MAX_REFS)] + [refs[-1]]


def extract(path):
    t0 = time.time()
    keys, pairs = plan_filters()
    log(f"PBF: {len(keys)} kluczy, {len(pairs)} par tagów")
    found = {}        # id → dict(cat, tags, lat/lon | refs | members)
    places, airports, parks, hospitals, er_doors = [], {}, [], {}, []

    def take(obj):
        tags = {t.k: t.v for t in obj.tags}
        cat = classify(tags)
        if not cat:
            return
        sid = ("n" if obj.is_node() else "w" if obj.is_way() else "r") + str(obj.id)
        if sid in found:
            return
        rec = {"cat": cat, "tags": {k: v[:600] for k, v in tags.items() if KEEP_TAGS.match(k)}}
        if obj.is_node():
            if not obj.location.valid():
                return
            rec["lat"], rec["lon"] = obj.location.lat, obj.location.lon
        elif obj.is_way():
            rec["refs"] = sample([n.ref for n in obj.nodes])
        else:
            mem = [m.ref for m in obj.members if m.type == "w" and m.role in ("outer", "", "outline", "part")]
            mem += [m.ref for m in obj.members if m.type == "n"][:5]
            if not mem:
                return
            rec["members"] = sample(mem)
        found[sid] = rec

    # A) klucze
    n = 0
    for obj in osmium.FileProcessor(path).with_filter(F.KeyFilter(*keys)):
        n += 1
        take(obj)
    log(f"  przebieg A (klucze): {n} obiektów → {len(found)} pasujących ({time.time() - t0:.0f}s)")
    # B) pary + dane referencyjne
    n = 0
    ref_set = set(REF_PAIRS)
    for obj in osmium.FileProcessor(path).with_filter(F.TagFilter(*(pairs + REF_PAIRS))):
        n += 1
        tags = obj.tags
        pl = tags.get("place")
        if obj.is_node() and pl and ("place", pl) in ref_set and tags.get("name") and obj.location.valid():
            places.append([round(obj.location.lat, 4), round(obj.location.lon, 4), tags.get("name"), pl[0]])
        if tags.get("aeroway") == "aerodrome" and (tags.get("icao") or tags.get("iata")):
            rec = {"name": tags.get("name", "lotnisko"), "icao": tags.get("icao", ""), "big": bool(tags.get("iata"))}
            if obj.is_node():
                rec["lat"], rec["lon"] = obj.location.lat, obj.location.lon
            elif obj.is_way():
                rec["refs"] = sample([x.ref for x in obj.nodes])
            airports[("n" if obj.is_node() else "w" if obj.is_way() else "r") + str(obj.id)] = rec
        if tags.get("emergency") == "emergency_ward_entrance" and obj.is_node() and obj.location.valid():
            er_doors.append((obj.location.lat, obj.location.lon))
        if tags.get("amenity") == "hospital" and tags.get("name") and not obj.is_relation() and not NOT_ER.search(tags.get("name")):
            rec = {"name": tags.get("name"), "sor": tags.get("emergency") == "yes"}
            if obj.is_node():
                rec["lat"], rec["lon"] = obj.location.lat, obj.location.lon
            else:
                rec["refs"] = sample([x.ref for x in obj.nodes])
            hospitals[("n" if obj.is_node() else "w") + str(obj.id)] = rec
        if obj.is_relation() and tags.get("boundary") == "national_park":
            parks.append({"rel": obj.id, "name": tags.get("name", "Park narodowy")})
        take(obj)
    log(f"  przebieg B (pary): {n} obiektów → {len(found)} pasujących, miejscowości {len(places)} ({time.time() - t0:.0f}s)")

    # C) drogi-członkowie relacji
    member_ways = {}
    tr = osmium.IdTracker()
    for rec in found.values():
        for m in rec.get("members", []):
            tr.add_way(m)
    if any("members" in r for r in found.values()):
        for obj in osmium.FileProcessor(path, osmium.osm.WAY).with_filter(tr.id_filter()):
            member_ways[obj.id] = sample([x.ref for x in obj.nodes])
        log(f"  przebieg C (drogi relacji): {len(member_ways)} ({time.time() - t0:.0f}s)")

    # D) współrzędne węzłów
    tr = osmium.IdTracker()
    need = 0
    for rec in list(found.values()) + list(airports.values()) + list(hospitals.values()):
        for r in rec.get("refs", []):
            tr.add_node(r)
            need += 1
        for m in rec.get("members", []):
            for r in member_ways.get(m, []):
                tr.add_node(r)
                need += 1
    coords = {}
    for obj in osmium.FileProcessor(path, osmium.osm.NODE).with_filter(tr.id_filter()):
        if obj.location.valid():
            coords[obj.id] = (obj.location.lat, obj.location.lon)
    log(f"  przebieg D (węzły): {len(coords)} współrzędnych ({time.time() - t0:.0f}s)")

    def geom(rec):
        pts = []
        for r in rec.get("refs", []):
            if r in coords:
                pts.append(coords[r])
        for m in rec.get("members", []):
            for r in member_ways.get(m, []):
                if r in coords:
                    pts.append(coords[r])
        if not pts:
            return None
        lats = [p[0] for p in pts]
        lons = [p[1] for p in pts]
        s, n_, w, e = min(lats), max(lats), min(lons), max(lons)
        lat, lon = (s + n_) / 2, (w + e) / 2
        h = (n_ - s) * 111_320
        wd = (e - w) * 111_320 * math.cos(math.radians(lat))
        return lat, lon, round(h * wd)

    spots = {}
    for sid, rec in found.items():
        if "lat" in rec:
            lat, lon, area = rec["lat"], rec["lon"], 0
        else:
            g = geom(rec)
            if not g:
                continue
            lat, lon, area = g
        s = {"id": sid, "lat": round(lat, 6), "lon": round(lon, 6), "cat": rec["cat"], "area": area, "tags": rec["tags"]}
        if passes_gate(s):
            spots[sid] = s
    ap = []
    for rec in airports.values():
        if "lat" not in rec:
            g = geom(rec)
            if not g:
                continue
            rec["lat"], rec["lon"] = g[0], g[1]
        ap.append({k: rec[k] for k in ("name", "icao", "big", "lat", "lon")})
    hs = []
    for rec in hospitals.values():
        if "lat" not in rec:
            g = geom(rec)
            if not g:
                continue
            rec["lat"], rec["lon"] = g[0], g[1]
        sor = rec["sor"] or any(abs(a - rec["lat"]) < 0.004 and abs(b - rec["lon"]) < 0.006 for a, b in er_doors)
        hs.append([round(rec["lat"], 5), round(rec["lon"], 5), rec["name"], 1 if sor else 0])
    log(f"PBF gotowe: {len(spots)} spotów, lotniska {len(ap)}, parki {len(parks)}, szpitale {len(hs)} "
        f"(SOR {sum(h[3] for h in hs)}) ({time.time() - t0:.0f}s)")
    return spots, {"places": places, "airports": ap, "parks": parks, "hospitals": sorted(hs)}
