"""Spoty z Wikimedia Commons: kategorie opuszczonych miejsc, ruin i nieczynnych obiektów w Polsce.

Commons to otwarta biblioteka zdjęć na wolnych licencjach. Kategoria-miejsce (np. „Palace in Pielgrzymów”)
z geotagowanymi zdjęciami to gotowy spot: lokalizacja, zdjęcia i autorzy. Gdy ten sam obiekt jest już
w bazie (OSM albo Wikidata), nie dublujemy go – dokładamy mu zdjęcia.

Przechodzimy drzewo kategorii sami (zamiast PetScan), bo przy dużej głębokości drzewo „ucieka” w obce
tematy. Do kategorii-zbiorów (np. „Abandoned schools in Poland”) wchodzimy głęboko, do kategorii-miejsc
tylko o jeden poziom (wnętrza, detale), a potem łączymy je z miejscem.

Pamięć: data/commons.jsonl (jedna kategoria w wierszu). Każdy skan odświeża część najstarszych
kategorii, więc całe drzewo obchodzimy w kilka tygodni bez obciążania serwerów Wikimedia.
"""
import datetime as dt
import json
import math
import os
import re
import statistics
import time

import wiki
from common import DATA, RateLimited, haversine, log, point_in_geojson

STORE = os.path.join(DATA, "commons.jsonl")

ROOTS = ["Abandoned places in Poland", "Urban exploration in Poland", "Ruins in Poland",
         "Derelict buildings in Poland", "Disused train stations in Poland", "Disused bridges in Poland",
         "Disused rail tunnels in Poland", "Abandoned military buildings in Poland"]
# gałęzie, do których nie wchodzimy: nic już nie stoi, ruchome obiekty albo stare zdjęcia
NEG = {"Formerly populated places in Poland", "Abandoned cemeteries in Poland", "Demolished buildings in Poland",
       "Black and white photographs of ruins in Poland", "Abandoned vehicles in Poland",
       "Abandoned automobiles in Poland", "Abandoned rail tracks in Poland", "Former railway lines in Poland",
       "Demolished industry buildings in Poland", "Demolished palaces in Poland", "Demolished churches in Poland",
       "Demolished train stations in Poland", "Demolished synagogues in Poland", "Artificial ruins in Poland",
       # „dawne” koszary to w większości budynki dziś zamieszkane lub przebudowane, a nie opuszczone
       "Former military buildings in Poland"}
# miejsce przebudowane i znów używane („ob. dom mieszkalny”, „now a hotel”)
REUSED = re.compile(r"\bob\.\s|obecnie|\bnow (a|an|the)\b|currently|converted|adaptac|odrestaurow|restored|renovated|"
                    r"wyremontow|rebuilt|odbudow", re.I)
# nadkategorie mówiące, że miejsce odbudowano albo postawiono na nowo – to już nie jest opuszczone miejsce
RESTORED_PARENT = re.compile(r"^(rebuilt|reconstructed|restored|renovated|revitali[sz]ed|reconstruction \(architecture\))\b",
                             re.I)
# dziś działający obiekt – odpada, chyba że Commons wymienia go też jako opuszczony
ACTIVE_PARENT = re.compile(r"^(office buildings|shopping (centres|centers|malls)|market halls|food halls|museums|"
                           r"hotels|restaurants|active [a-z ]+|parish churches) in\b|^built in .+ in (199\d|20\d\d)$", re.I)
ABANDONED_PARENT = re.compile(r"abandon|derelict|disused|opuszczon|urban exploration|unfinished", re.I)
SKIP = re.compile(
    r"\b(1[0-8]\d\d|19[0-8]\d)s?\b|photograph|postcard|drawing|painting|engraving|lithograph|\bmaps?\b|\bplans?\b|"
    r"people|portrait|\bevents?\b|destruction|world war|uprising|historical images|history of|demolition|demolished|"
    r"cemeter|cmentarz|graves?\b|tombstone|videos?\b|audio|\bsounds?\b|\bat night\b|in winter|in summer|in autumn|"
    r"in spring|quality images|featured pictures|valued images|aerial|drone|vehicles?\b|automobiles?\b|\bcars?\b|"
    r"\btrains?\b|locomotives?\b|\bsigns?\b|\btextures?\b|\bby (photographer|author|user)\b|\buser:|taken with|"
    r"photos by|images by|uploaded|\bcoats? of arms\b|\bflags?\b|\bmodels?\b|\bmuseum objects\b|\bcollections?\b|"
    r"\bstamps?\b|\bcoins?\b|\bin art\b|\bin fiction\b|\bfilms?\b|\bdocuments?\b|\bcrops?\b|\bnatura 2000\b|"
    r"\bplants?\b (in|of)\b|\bfauna\b|\bflora\b|\btrees?\b|\bbirds?\b|\bbats?\b|\bfungi\b|\binsects?\b", re.I)
# kategorie-zbiory (wchodzimy głębiej); pozostałe traktujemy jak miejsca
# zbiory zbyt szerokie, żeby same były miejscem (kraj, województwo, typ)
AGG_WIDE = re.compile(r"\bin poland\b|voivodeship|\bby\b|silesia|pomerania|masovia|\bcounty\b|\bpowiat\b|\bgmina\b", re.I)
AGG = re.compile(
    r"^(abandoned|ruins|ruined|disused|derelict|former|urban exploration|industry ruins|chimneys of)\b|"
    r"\bby (city|town|type|voivodeship|county|country|region|function|prior function|year|material)\b|"
    r"\bin poland\b|voivodeship\b|\bpowiat\b|\bgmina\b|\bcounty\b|\b(lower|upper) silesia\b", re.I)

MAX_DEPTH = 6
REFRESH_DAYS = 45      # co ile odświeżamy kategorię
DROP_DAYS = 150        # kategoria, której żaden rodzic nie wymienia tyle dni, wypada
WD_DAYS = 90
PC_DAYS = 90           # co ile odświeżamy nadkategorie miejsca
MAX_COORDS = 40
MAX_FILES = 8
WD_CATEGORY = "Q4167836"
WD_GONE = {"Q56556915", "Q111050392", "Q19860854"}  # rozebrany, zniszczony, nieistniejący budynek

# słowa w nazwie kategorii → kategoria spotu (pierwsza pasująca wygrywa; najpierw własna nazwa, potem rodzice)
KW = [
    (r"cemeter|cmentarz|\bgraves?\b|tombstone|lapidar", None),
    (r"\bmines?\b|\bmining\b|\badits?\b|mine shaft|kopalni|sztoln|\bszyb", "mines"),
    (r"bunker|bunkier|\bschron\b|schrony|schronów|air.raid shelter|pillbox", "bunkers"),
    (r"\bforts?\b|fortress|twierdz|citadel|cytadel|fortification|fortyfikac|redoubt|reduta", "forts"),
    (r"airfield|airport|aerodrome|lotnisk|hangar", "abandoned_airfield"),
    (r"military|barrack|koszar|soviet|radzieck|garrison|garnizon|air ?base|missile|\barmy\b|wojsk|jednostk", "abandoned_military"),
    (r"petrol station|filling station|gas station|stacja paliw|\bcpn\b", "abandoned_amenity"),
    (r"power station|transformer|pumping station|substation|stacja transformator|pompowni|rozdzielni", "abandoned_industry"),
    (r"bridge|viaduct|\bmost\b|wiadukt", "bridge"),
    (r"tunnel|tunel", "tunnel"),
    (r"railway station|train station|\bstations?\b|dworzec|dworca|stacja|\bhalts?\b|przystanek|railway|kolej|"
     r"engine shed|roundhouse|parowozown|lokomotywown", "abandoned_rail"),
    (r"church|chapel|cerkiew|cerkwi|kości[oó]ł|kosciol|kaplic|synagog|monaster|klasztor|abbey|opactw|\bzb[oó]r\b|"
     r"tserkva|orthodox|evangelical|lutheran|religious|sacral|sakraln|temple|świątyni|swiatyni", "abandoned_church"),
    (r"palace|pałac|palac|manor|\bdw[oó]r|dworek|dworu|chateau|château|residence|rezydencj", "abandoned_palace"),
    (r"castle|zamek|zamku|zamk[ió]w|stronghold|gr[oó]d\b", "castle"),
    (r"water tower|wie[zż]a ci[sś]nie[nń]", "water_tower"),
    (r"hospital|szpital|sanatori|clinic|school|szkoł|szkol|cinema|\bkino\b|theat|teatr|hotel|resort|ośrodek|osrodek|"
     r"recreation|holiday|kolonii|stadium|stadion|swimming|basen|\bpools?\b|\bspa\b|uzdrowisk|kindergarten|przedszkol|"
     r"orphanage|prison|więzien|restaurant|restaurac|dom kultury|culture house|schronisk|petrol station|stacja paliw|"
     r"\bshops?\b|sklep", "abandoned_amenity"),
    (r"quarr|kamienioł|kamieniol|wyrobisk", "quarry"),
    (r"factor|fabryk|\bplants?\b|\bworks\b|zakład|zaklad|\bmills?\b|młyn|mlyn|windmill|wiatrak|watermill|brewer|browar|"
     r"distiller|gorzelni|sugar|cukrowni|smelt|\bhuta\b|\bhuty\b|steel|power station|elektrowni|elektrociep|gasworks|"
     r"gazowni|industr|przemysł|przemysl|glassworks|szklarni|tanner|garbarni|warehouse|magazyn|spichl|granary|silos|"
     r"chimney|komin|transformer|transformator|slaughter|rzeźni|rzezni|mleczarni|dairy", "abandoned_industry"),
    (r"\bships?\b|wreck|wrak|statek|barka|\bbarges?\b", "vehicles"),
    (r"ruin|ruiny|ruina|zrujnowan", "ruins"),
]
KW = [(re.compile(p, re.I), c) for p, c in KW]

TYPE_PL = [("Manor house", "Dwór"), ("Manor", "Dwór"), ("Palace", "Pałac"), ("Castle", "Zamek"),
           ("Orthodox church", "Cerkiew"), ("Church", "Kościół"), ("Chapel", "Kaplica"), ("Synagogue", "Synagoga"),
           ("Railway station", "Dworzec"), ("Train station", "Dworzec"), ("Station", "Stacja"),
           ("Hospital", "Szpital"), ("Sanatorium", "Sanatorium"), ("School", "Szkoła"), ("Sugar factory", "Cukrownia"),
           ("Factory", "Fabryka"), ("Brewery", "Browar"), ("Distillery", "Gorzelnia"), ("Watermill", "Młyn wodny"),
           ("Windmill", "Wiatrak"), ("Mill", "Młyn"), ("Water tower", "Wieża ciśnień"), ("Barracks", "Koszary"),
           ("Bridge", "Most"), ("Viaduct", "Wiadukt"), ("Tunnel", "Tunel"), ("Hotel", "Hotel"), ("Cinema", "Kino"),
           ("Villa", "Willa"), ("House", "Dom"), ("Tower", "Wieża"), ("Fort", "Fort"), ("Bunker", "Bunkier"),
           ("Power station", "Elektrownia"), ("Monastery", "Klasztor"), ("Abbey", "Opactwo"), ("Mausoleum", "Mauzoleum"),
           ("Granary", "Spichlerz"), ("Quarry", "Kamieniołom"), ("Mine", "Kopalnia"), ("Tenement house", "Kamienica"), ("Building", "Budynek")]
_TYPES = "|".join(re.escape(a) for a, _ in TYPE_PL)
_PL = {a.lower(): b for a, b in TYPE_PL}
RE_PLACE_TYPE = re.compile(rf"^(.+?) ({_TYPES})$", re.I)
RE_TYPE_IN = re.compile(rf"^(?:the )?({_TYPES})(?: of [^,]+?)? (?:in|at|of|on) (.+)$", re.I)
RE_RUINS = re.compile(r"^(?:ruins of (?:the )?|ruined |ruins in )(.+)$", re.I)

# do jakich istniejących spotów wolno dołożyć zdjęcia z kategorii (zamiast tworzyć duplikat)
BUILDING_GROUPS = {"urbex", "heritage", "industrial", "rail"}
FAMILY = {"bridge": {"bridge", "ruins"}, "tunnel": {"tunnel", "ruins"}, "quarry": {"quarry", "flooded_quarry", "mines"},
          "vehicles": {"vehicles"}}


def _today():
    return dt.date.today().isoformat()


def _days(d):
    try:
        return (dt.date.today() - dt.date.fromisoformat(d)).days
    except (TypeError, ValueError):
        return 10_000


def load():
    out = {}
    try:
        with open(STORE, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    e = json.loads(line)
                    out[e["t"]] = e
    except FileNotFoundError:
        pass
    return out


def save(store):
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for t in sorted(store):
            f.write(json.dumps(store[t], ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    os.replace(tmp, STORE)


# ---------------- pobieranie ----------------
def _members(title):
    """Jedno zapytanie (+ kontynuacje): podkategorie z QID i pliki ze współrzędnymi."""
    params = dict(action="query", generator="categorymembers", gcmtitle="Category:" + title, gcmtype="subcat|file",
                  gcmlimit="500", prop="coordinates|pageprops", coprimary="all", colimit="max",
                  ppprop="wikibase_item")
    pages = {}
    for _ in range(4):
        d = wiki.q(wiki.COMMONS_API, **params)
        for p in (d.get("query") or {}).get("pages", []):
            cur = pages.setdefault(p["pageid"], {"ns": p.get("ns"), "title": p["title"]})
            if p.get("coordinates"):
                cur.setdefault("co", []).extend(p["coordinates"])
            qid = (p.get("pageprops") or {}).get("wikibase_item")
            if qid:
                cur["q"] = qid
        if "continue" not in d:
            break
        params.update(d["continue"])
    return pages


def _center(pts):
    lat = statistics.median(p[0] for p in pts)
    lon = statistics.median(p[1] for p in pts)
    return lat, lon


def _spread(pts, c):
    ds = sorted(haversine(c[0], c[1], p[0], p[1]) for p in pts)
    return ds[min(len(ds) - 1, int(len(ds) * 0.8))]


def _fetch_one(e):
    pages = _members(e["t"])
    files, subs = [], []
    for pid, p in pages.items():
        if p["ns"] == 14:
            subs.append((p["title"][9:], pid, p.get("q", "")))
        elif p["ns"] == 6:
            co = p.get("co") or []
            obj = [c for c in co if c.get("type") == "object"]
            c = (obj or co or [None])[0]
            files.append((wiki.clean_file(p["title"]), (round(c["lat"], 5), round(c["lon"], 5)) if c else None))
    pts = [f[1] for f in files if f[1]]
    e["nf"] = len(files)
    e["c"] = [list(p) for p in pts[:MAX_COORDS]]
    imgs = [f for f in files if wiki.IMG_EXT.search(f[0]) and not wiki.BAD_FILE.search(f[0])]
    if pts:
        cen = _center(pts)
        geo = sorted((f for f in imgs if f[1]), key=lambda f: haversine(cen[0], cen[1], *f[1]))
        geo = [f for f in geo if haversine(cen[0], cen[1], *f[1]) < 1.0]
    else:
        geo = []
    chosen = [f[0] for f in geo] + [f[0] for f in imgs if not f[1]]
    fs = list(dict.fromkeys(chosen))[:MAX_FILES]
    if fs != e.get("fs"):
        e["fs"] = fs
        e.pop("ph", None)
    e["u"] = _today()
    return subs


def crawl(store, deadline):
    """Odświeża najstarsze/nowe kategorie do upływu czasu. Zwraca statystyki."""
    today = _today()
    for i, r in enumerate(ROOTS):
        e = store.setdefault(r, {"t": r, "k": "a", "d": 0, "u": ""})
        e.update(seen=today, k="a", d=0)
        e.pop("par", None)
    todo = sorted(store.values(),
                  key=lambda e: (e.get("u") != "", e.get("u") or "", e.get("d", 9)))
    todo = [e for e in todo if not e.get("u") or _days(e["u"]) > REFRESH_DAYS]
    done = added = 0
    stats = {"stopped": None}
    while todo:
        if time.time() > deadline:
            stats["stopped"] = "czas"
            break
        e = todo.pop(0)
        try:
            subs = _fetch_one(e)
        except (RateLimited, wiki.ApiError, OSError) as ex:
            stats["stopped"] = f"{type(ex).__name__}: {str(ex)[:80]}"
            break
        done += 1
        if e["k"] == "s":
            continue  # pod-kategorie miejsca nie schodzą głębiej
        for t, pid, qid in subs:
            if t in NEG or SKIP.search(t) or e.get("d", 0) + 1 > MAX_DEPTH:
                continue
            kind = "s" if e["k"] in ("p", "s") else ("a" if AGG.search(t) else "p")
            c = store.get(t)
            if c is None:
                c = store[t] = {"t": t, "pid": pid, "k": kind, "d": e.get("d", 0) + 1, "par": e["t"], "u": ""}
                todo.insert(0, c) if kind != "s" else todo.append(c)
                added += 1
            elif c.get("d", 9) > e.get("d", 0) + 1 or c.get("par") == e["t"] or _days(c.get("seen")) > 30:
                c.update(d=e.get("d", 0) + 1, par=e["t"], k=kind if c["t"] not in ROOTS else "a")
            c["seen"] = today
            c["pid"] = pid
            if qid:
                c["q"] = qid
            else:
                c.pop("q", None)
        if done % 100 == 0:
            log(f"  Commons: {done} kategorii, w kolejce {len(todo)}")
    drop = [t for t, e in store.items() if t not in ROOTS and _days(e.get("seen")) > DROP_DAYS]
    for t in drop:
        del store[t]
    stats.update(done=done, added=added, dropped=len(drop), left=len(todo))
    return stats


def _claim_ids(claims, prop):
    out = []
    for c in claims.get(prop, []):
        v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(v, dict) and v.get("id"):
            out.append(v["id"])
    return out


def _wd_entities(ids):
    d = wiki.q(wiki.WD_API, action="wbgetentities", ids="|".join(ids), props="labels|claims", languages="pl|en")
    out = {}
    for qid, ent in (d.get("entities") or {}).items():
        if "missing" in ent:
            continue
        cl = ent.get("claims") or {}
        lab = ent.get("labels") or {}
        info = {"l": (lab.get("pl") or {}).get("value", ""), "le": (lab.get("en") or {}).get("value", "")}
        for c in cl.get("P625", [])[:1]:
            v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(v, dict) and v.get("latitude") is not None:
                info["c"] = [round(v["latitude"], 6), round(v["longitude"], 6)]
        p31 = set(_claim_ids(cl, "P31"))
        if WD_CATEGORY in p31:
            main = _claim_ids(cl, "P301")
            info["cat"] = 1
            if main:
                info["main"] = main[0]
        if (p31 | set(_claim_ids(cl, "P5817"))) & WD_GONE:
            info["x"] = 1
        out[qid] = info
    return out


def wikidata(store, deadline):
    need = [e for e in store.values() if e.get("q") and e["k"] != "a" and (_days(e.get("wt")) > WD_DAYS
                                                                       or e.get("wq") != e["q"])]
    n = 0
    for i in range(0, len(need), 50):
        if time.time() > deadline:
            break
        chunk = need[i:i + 50]
        try:
            info = _wd_entities([e["q"] for e in chunk])
            mains = sorted({v["main"] for v in info.values() if v.get("main")})
            minfo = _wd_entities(mains) if mains else {}
        except (RateLimited, wiki.ApiError, OSError) as ex:
            log(f"  Commons/Wikidata: przerwano ({type(ex).__name__})")
            break
        for e in chunk:
            w = info.get(e["q"]) or {}
            if w.get("main") and w["main"] in minfo:
                w = dict(minfo[w["main"]], q=w["main"])
            e["w"] = {k: v for k, v in w.items() if k != "main"}
            e["wt"], e["wq"] = _today(), e["q"]
            n += 1
    return n


def parents(store, deadline):
    """Nadkategorie miejsc (np. „Rebuilt buildings in Poland”, „Market halls in Warsaw”) – do odsiewu odbudowanych."""
    need = [e for e in store.values() if e["k"] == "p" and e.get("u") and _days(e.get("pt")) > PC_DAYS]
    n = 0
    for i in range(0, len(need), 50):
        if time.time() > deadline:
            break
        chunk = {"Category:" + e["t"]: e for e in need[i:i + 50]}
        got = {t: [] for t in chunk}
        params = dict(action="query", prop="categories", clshow="!hidden", cllimit="max", titles="|".join(chunk))
        try:
            for _ in range(10):
                d = wiki.q(wiki.COMMONS_API, **params)
                for p in (d.get("query") or {}).get("pages", []):
                    if p.get("title") in got:
                        got[p["title"]] += [c["title"][9:] for c in p.get("categories", [])]
                if "continue" not in d:
                    break
                params.update(d["continue"])
        except (RateLimited, wiki.ApiError, OSError) as ex:
            log(f"  Commons/nadkategorie: przerwano ({type(ex).__name__})")
            break
        for t, e in chunk.items():
            e["pc"], e["pt"] = sorted(set(got[t]))[:40], _today()
            n += 1
    return n


def restored(e):
    pc = e.get("pc") or []
    if any(RESTORED_PARENT.search(p) for p in pc):
        return True
    return any(ACTIVE_PARENT.search(p) for p in pc) and not any(ABANDONED_PARENT.search(p) for p in pc)


def photo_info(store, deadline):
    need = [e for e in store.values() if e.get("fs") and "ph" not in e]
    n = 0
    for i in range(0, len(need), 6):
        if time.time() > deadline:
            break
        chunk = need[i:i + 6]
        files = [f for e in chunk for f in e["fs"]]
        try:
            info = wiki.commons_info(files)
        except (RateLimited, wiki.ApiError, OSError) as ex:
            log(f"  Commons/zdjęcia: przerwano ({type(ex).__name__})")
            break
        for e in chunk:
            e["ph"] = [{"f": f, "h": wiki.file_hash(f), "a": info[f]["a"], "l": info[f]["l"], "s": "obiekt"}
                       for f in e["fs"] if f in info and (info[f].get("w") or 0) >= 300][:6]
            n += 1
    return n


def fetch(budget_min=10):
    """Odświeża pamięć Commons w ramach budżetu. Zwraca (store, statystyki)."""
    import common
    store = load()
    deadline = time.time() + budget_min * 60
    common.DEADLINE[0] = deadline
    st = crawl(store, deadline - 60)
    st["wd"] = wikidata(store, deadline - 20)
    st["pc"] = parents(store, deadline - 10)
    st["ph"] = photo_info(store, deadline)
    save(store)
    log(f"Commons: odświeżono {st['done']} kategorii (+{st['added']} nowych, -{st['dropped']}), "
        f"Wikidata {st['wd']}, nadkategorie {st['pc']}, zdjęcia {st['ph']}, w kolejce {st['left']}"
        + (f" – przerwano ({st['stopped']})" if st["stopped"] else ""))
    return store, st


# ---------------- spoty ----------------
RE_STREET = re.compile(r"^(\d+[A-Za-z]?(?:/\d+[A-Za-z]?)?),? ([^,()]+?) (Street|Avenue|Square)\b(?:(?:,\s*|.*?\bin\s+)([^()–]+?))?(?:\s+[-–]\s.*|\s*\(.*)?$", re.I)
RE_TYPE_TAIL = re.compile(rf"\b((?i:{_TYPES}))\s+([A-ZĄĆĘŁŃÓŚŹŻ][^()]*?)\s*$")
RE_TYPE_ANY = re.compile(rf"\b({_TYPES})\b.*? (?:in|at) ([^()]+?)\s*(?:\(.*)?$", re.I)


EN_CITY = {"Warsaw": "Warszawa", "Krakow": "Kraków", "Cracow": "Kraków", "Gdansk": "Gdańsk", "Lodz": "Łódź",
           "Poznan": "Poznań", "Wroclaw": "Wrocław", "Szczecin": "Szczecin"}
RE_IN_PLACE = re.compile(r"\b(?:in|at) ([^()]+?)\s*(?:\(.*)?$")


def place_of(title):
    m = RE_IN_PLACE.search(re.sub(r"\s*\([^)]*\b(urbex|\d{4})\b[^)]*\)", "", title))
    if not m:
        return ""
    p = m.group(1).strip()
    return EN_CITY.get(p, p)


def display_name(title, w):
    """Nazwa spotu: polska etykieta z Wikidaty (z miejscowością, gdy jej brak), inaczej tłumaczenie tytułu kategorii."""
    lab = w.get("l") if not w.get("cat") else ""
    if lab:
        place = place_of(title)
        if place and place.split()[0][:5].lower() not in lab.lower():
            lab = f"{lab} – {place}"
        return lab[:90]
    name = pl_name(title if not w.get("le") or w.get("cat") else w["le"])
    for en, pl in EN_CITY.items():
        name = re.sub(rf"\b{en}\b", pl, name)
    return name[:90]


def pl_name(title):
    t = re.sub(r"\s*\([^)]*\b(urbex|\d{4})\b[^)]*\)", "", title).strip()
    t = re.sub(r"^(abandoned|disused|derelict|former) ", "", t, flags=re.I)
    m = RE_STREET.match(t)
    if m:
        pre = {"street": "ul.", "avenue": "al.", "square": "pl."}[m.group(3).lower()]
        sq = {"old market": "Stary Rynek", "market": "Rynek", "main market": "Rynek Główny",
              "new market": "Nowy Rynek"}.get(m.group(2).lower()) if pre == "pl." else None
        if sq:
            return f"{sq} {m.group(1)}" + (f", {m.group(4).strip()}" if m.group(4) else "")
        return f"{pre} {m.group(2)} {m.group(1)}" + (f", {m.group(4).strip()}" if m.group(4) else "")
    m = RE_RUINS.match(t)
    if m:
        inner = pl_name(m.group(1))
        return inner + " (ruiny)" if inner != m.group(1) else "Ruiny – " + inner
    m = RE_PLACE_TYPE.match(t)
    if m and not RE_TYPE_IN.match(t):
        return f"{_PL[m.group(2).lower()]} {m.group(1)}"
    m = RE_TYPE_IN.match(t) or RE_TYPE_ANY.search(t) or RE_TYPE_TAIL.search(t)
    if m:
        return f"{_PL[m.group(1).lower()]} – {m.group(2).strip()}"
    m = re.match(r"^(.+?) (?:in|at) ([A-ZĄĆĘŁŃÓŚŹŻ][^()]*?)\s*$", t)
    if m:  # „Cerkwisko in Besko” → „Cerkwisko – Besko”
        return f"{m.group(1)} – {m.group(2)}"
    return t


def _chain(store, e, n=3):
    out, cur = [], e
    for _ in range(n):
        cur = store.get(cur.get("par") or "")
        if not cur:
            break
        out.append(cur["t"])
    return out


def classify(own, parents, root):
    for text in [own] + parents:
        for rx, cat in KW:
            if rx.search(text):
                return cat if cat else "skip"
    return "ruins" if root == "Ruins in Poland" else "abandoned_building"


def _root(store, e):
    cur = e
    for _ in range(MAX_DEPTH + 2):
        if cur["t"] in ROOTS or not cur.get("par") or cur["par"] not in store:
            return cur["t"]
        cur = store[cur["par"]]
    return cur["t"]


def candidates(store, poland):
    """Kategorie-miejsca → kandydaci na spoty (z połączonymi pod-kategoriami)."""
    groups = {}
    for e in store.values():
        if not e.get("u") or e["k"] == "a" and not e.get("c"):
            continue
        place = store.get(e.get("par")) if e["k"] == "s" else e
        if not place:
            continue
        g = groups.setdefault(place["t"], {"e": place, "pts": [], "ph": [], "subs": 0})
        g["pts"] += [tuple(p) for p in e.get("c", [])]
        g["ph"] += e.get("ph", [])
        g["subs"] += e is not place
    out = []
    for t, g in groups.items():
        e = g["e"]
        w = e.get("w") or {}
        if w.get("x") or _root(store, e) not in ROOTS or REUSED.search(t + " " + w.get("l", "")):
            continue
        loc = None
        if g["pts"]:
            cen = _center(g["pts"])
            if _spread(g["pts"], cen) <= 1.5:
                loc = cen
        if w.get("c") and (loc is None or haversine(loc[0], loc[1], *w["c"]) < 2.0):
            loc = tuple(w["c"])
        if loc is None or e["k"] == "a" and (not g["pts"] or AGG_WIDE.search(t)):
            continue
        if not point_in_geojson(loc[1], loc[0], poland):
            continue
        name = display_name(t, w)
        cat = classify(f"{t} {w.get('l', '')}", _chain(store, e), _root(store, e))
        if cat == "skip":
            continue
        photos, seen = [], set()
        for p in g["ph"]:
            if p["f"] not in seen:
                seen.add(p["f"])
                photos.append(p)
        out.append({"t": t, "pid": e.get("pid"), "q": w.get("q") or (e.get("q") if not w.get("cat") else ""),
                    "lat": round(loc[0], 6), "lon": round(loc[1], 6), "cat": cat, "name": name,
                    "photos": photos[:6], "agg": e["k"] == "a", "n": len(g["pts"]), "old": restored(e)})
    # najpierw konkretne miejsca z największą liczbą zdjęć; zbiory i słabsze łączymy z nimi
    out.sort(key=lambda c: (c["agg"], c["old"], -len(c["photos"]), -c["n"]))
    kept = []
    grid = {}
    for c in out:
        key = (round(c["lat"] * 50), round(c["lon"] * 30))
        near = [k for dx in (-1, 0, 1) for dy in (-1, 0, 1) for k in grid.get((key[0] + dx, key[1] + dy), [])]
        dup = next((k for k in near if haversine(c["lat"], c["lon"], k["lat"], k["lon"]) < 0.25), None)
        if dup:
            have = {p["f"] for p in dup["photos"]}
            dup["photos"] += [p for p in c["photos"] if p["f"] not in have][:max(0, 6 - len(dup["photos"]))]
            continue
        if c["agg"]:
            continue  # zbiór („Ruins in Szczecin”) tylko dokłada zdjęcia bliskim miejscom
        kept.append(c)
        grid.setdefault(key, []).append(c)
    return kept


GENERIC_WORDS = {"ruiny", "ruins", "ruina", "dawny", "dawna", "dawne", "opuszczony", "opuszczona", "abandoned", "former",
                 "castle", "palace", "zamek", "zamku", "pałac", "pałacu", "kościół", "kościoła", "church", "street",
                 "ulica", "budynek", "building", "dwór", "dworu", "manor", "zespół", "pałacowy", "protestant",
                 "evangelical", "ewangelicki", "cerkiew", "cerkwi", "kaplica", "chapel", "tower", "wieża", "mill",
                 "młyn", "house", "dom", "villa", "willa", "station", "stacja", "dworzec", "ruined", "derelict"}
# rodzaj obiektu – zdjęcia dokładamy tylko spotowi tego samego rodzaju (zamek i pałac traktujemy jak jedno)
KIND = {"abandoned_church": "church", "abandoned_palace": "palace", "palace": "palace", "castle": "palace",
        "abandoned_rail": "rail", "rail_heritage": "rail", "abandoned_military": "military", "bunkers": "military",
        "forts": "fort", "abandoned_industry": "industry", "industrial_heritage": "industry", "cooling_tower": "industry",
        "gasometer": "industry", "water_tower": "water_tower", "abandoned_amenity": "amenity", "bridge": "bridge",
        "tunnel": "tunnel", "quarry": "pit", "mines": "pit", "abandoned_airfield": "airfield", "vehicles": "vehicle"}


SAME_POINT_M = 25  # to ten sam punkt – rodzaj z nazwy bywa mylący („Ruiny spichlerza dworskiego”)
SAME_NAME_M = 700  # ten sam rodzaj i ta sama nazwa – łączymy nawet przy większym przesunięciu


def _norm(s):
    s = (s or "").lower()
    return {w[:5] for w in re.findall(r"[a-ząćęłńóśźż]{4,}", s) if w not in GENERIC_WORDS}


def _kind_of_spot(s):
    nm = (s.get("tags") or {}).get("name") or ""
    by_name = classify(nm, [], "") if nm else "abandoned_building"
    return KIND.get(by_name) or KIND.get(s["cat"])


def spots(store, master, cats, poland):
    """Zwraca (nowe spoty {id: spot}, zdjęcia do dołożenia {spot_id: (kategoria, zdjęcia)})."""
    live = [s for s in master.values() if not s.get("gone") and s.get("src") != "cm"]
    by_cat, by_q, grid = {}, {}, {}
    for s in live:
        t = s.get("tags", {})
        for v in (t.get("wikimedia_commons") or "").split(";"):
            v = v.strip()
            if v.lower().startswith("category:"):
                by_cat.setdefault(v[9:].replace("_", " ").strip(), s["id"])
        qid = (t.get("wikidata") or "").split(";")[0].strip()
        if qid:
            by_q.setdefault(qid, s["id"])
        if s.get("src") == "wd":
            by_q.setdefault(s["id"], s["id"])
        grid.setdefault((int(s["lat"] * 100), int(s["lon"] * 100)), []).append(s)

    def compatible(cand_cat, s):
        fam = FAMILY.get(cand_cat)
        if fam:
            return s["cat"] in fam
        c = cats.get(s["cat"]) or {}
        return c.get("group") in BUILDING_GROUPS

    def nearest(c):
        ci, cj = int(c["lat"] * 100), int(c["lon"] * 100)
        words = _norm(c["name"]) | _norm(c["t"])
        best, best_sc = None, None
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for s in grid.get((ci + di, cj + dj), []):
                    if not compatible(c["cat"], s):
                        continue
                    d = haversine(c["lat"], c["lon"], s["lat"], s["lon"]) * 1000
                    lim = 200 + min(600, math.sqrt(max(0, s.get("area", 0)) / 3.14))
                    if d > max(lim, SAME_NAME_M):
                        continue
                    sw = _norm(s.get("tags", {}).get("name"))
                    sim = len(words & sw)
                    kc, ks = KIND.get(c["cat"]), _kind_of_spot(s)
                    # „Pałac w Dziesławiu” i „Pałac w Dziesławiu” 265 m dalej (współrzędne z Wikidaty bywają przesunięte)
                    same_name = bool(sw) and sw <= words and ((kc and kc == ks) or sim >= 2)
                    if d > lim and not same_name:
                        continue
                    if kc and ks and d > SAME_POINT_M:
                        if kc != ks:
                            continue  # np. kościół obok pałacu – to inny obiekt
                    elif not (sim >= 2 or d <= 60 or same_name):
                        continue  # ogólne „ruiny”/„budynek” – tylko gdy nazwa się zgadza albo to ten sam punkt
                    sc = sim * 300 + (100 if s["cat"] == c["cat"] else 0) - d
                    if best_sc is None or sc > best_sc:
                        best, best_sc = s, sc
        return best

    found, attach = {}, {}
    for c in candidates(store, poland):
        sid = by_cat.get(c["t"]) or (by_q.get(c["q"]) if c["q"] else None)
        if not sid:
            m = nearest(c)
            sid = m["id"] if m else None
        if sid:
            if c["photos"]:
                prev = attach.get(sid)
                if prev:
                    have = {p["f"] for p in prev[1]}
                    prev[1].extend(p for p in c["photos"] if p["f"] not in have)
                else:
                    attach[sid] = (c["t"], list(c["photos"]))
            continue
        if not c.get("pid") or c["old"]:
            continue  # odbudowane / dziś czynne – zdjęcia tak, osobny spot nie
        tags = {"name": c["name"], "wikimedia_commons": "Category:" + c["t"]}
        if c["q"]:
            tags["wikidata"] = c["q"]
        found["cm" + str(c["pid"])] = {"lat": c["lat"], "lon": c["lon"], "cat": c["cat"], "area": 0, "parts": 1,
                                       "tags": tags, "photos": c["photos"]}
    return found, attach


def merge(master, found, attach, state, today):
    """Wpisuje spoty z Commons do bazy (src "cm") i dokłada zdjęcia istniejącym spotom."""
    last = state.get("last_cm") or 0
    ok = len(found) > 0.6 * last
    first = today if state.get("cm_since") else (state.get("initial") or today)
    new = changed = gone = back = 0
    for sid, f in found.items():
        m = master.get(sid)
        core = {k: f[k] for k in ("lat", "lon", "cat", "area", "tags", "parts")}
        if not m:
            master[sid] = dict(core, id=sid, first=first, src="cm", photos=f["photos"])
            new += 1
            continue
        if m.get("gone"):
            del m["gone"]
            back += 1
        if any(m.get(k) != v for k, v in core.items()):
            m.update(core)
            m["upd"] = today
            changed += 1
        have = {p["f"] for p in f["photos"]}
        m["photos"] = (f["photos"] + [p for p in m.get("photos", []) if p["f"] not in have])[:8]
    if ok:
        for sid, m in master.items():
            if m.get("src") == "cm" and sid not in found and not m.get("gone"):
                m["gone"] = today
                gone += 1
    att = 0
    for sid, (title, photos) in attach.items():
        s = master.get(sid)
        if not s:
            continue
        s["cmcat"] = title
        cur = s.get("photos", [])
        have = {p["f"] for p in cur}
        add = [p for p in photos if p["f"] not in have][:max(0, 6 - len(cur))]
        if add:
            s["photos"] = cur + add
            att += 1
    if ok:
        state["last_cm"] = len(found)
    state.setdefault("cm_since", today)
    log(f"Commons scalanie: nowe {new}, zmienione {changed}, zniknęły {gone}, wróciły {back}, "
        f"zdjęcia dołożone do {att} istniejących spotów")
    return {"new": new, "changed": changed, "gone": gone, "attached": att}
