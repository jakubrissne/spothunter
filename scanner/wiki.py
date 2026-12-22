"""Wzbogacanie spotów: Wikidata, Wikipedia (opisy) i Wikimedia Commons (zdjęcia)."""
import hashlib
import html
import re
import time
import urllib.parse

from common import can_wait, get_json

WD_API = "https://www.wikidata.org/w/api.php"
PLWIKI_API = "https://pl.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"

IMG_EXT = re.compile(r"\.(jpe?g|png|webp)$", re.I)
BAD_FILE = re.compile(
    r"(\bmap\b|mapa|\bplan\b|herb|logo|coat.of.arms|flag|flaga|diagram|schemat|location|lokalizacja|"
    r"locator|signature|podpis|tabliczka|scan|skan|dokument|document|\bpdf\b|ikona|icon|qr)", re.I)


class ApiError(Exception):
    pass


def q(api, **params):
    params.update(format="json", formatversion="2", maxlag="5")
    for i in range(6):
        d = get_json(api + "?" + urllib.parse.urlencode(params), timeout=60)
        if isinstance(d, dict) and d.get("error"):
            code = d["error"].get("code", "error")
            # maxlag = serwery Wikidata/Wikipedii mają opóźnienie replikacji: poczekaj i ponów (zalecenie MediaWiki)
            if code == "maxlag" and i < 5 and can_wait(10):
                time.sleep(5 + 5 * i)
                continue
            raise ApiError(code)
        return d
    raise ApiError("maxlag")


def file_hash(name):
    return hashlib.md5(name.replace(" ", "_").encode("utf-8")).hexdigest()[:2]


def clean_file(name):
    name = urllib.parse.unquote(name).strip()
    name = re.sub(r"^(File|Plik|Image):", "", name, flags=re.I)
    return name.replace("_", " ")


def files_from_tags(tags):
    """Zwraca (pliki, kategorie) z tagów image / wikimedia_commons."""
    files, cats = [], []
    for key in ("wikimedia_commons", "image"):
        v = tags.get(key, "")
        for part in v.split(";"):
            part = part.strip()
            if not part:
                continue
            m = re.search(r"(?:commons\.wikimedia\.org/wiki/|^)(File:[^?#]+)", part)
            m2 = re.search(r"upload\.wikimedia\.org/wikipedia/commons/(?:thumb/)?[0-9a-f]/[0-9a-f]{2}/([^/?#]+)", part)
            mc = re.search(r"(?:commons\.wikimedia\.org/wiki/|^)(Category:[^?#]+)", part)
            if m:
                files.append(clean_file(m.group(1)))
            elif m2:
                files.append(clean_file(m2.group(1)))
            elif mc:
                cats.append(urllib.parse.unquote(mc.group(1)).replace("_", " "))
    return files, cats


# ---------------- Wikidata ----------------
def _claim_values(claims, prop):
    out = []
    for c in claims.get(prop, []):
        dv = c.get("mainsnak", {}).get("datavalue")
        if dv:
            out.append(dv["value"])
    return out


def wikidata_batch(qids):
    """qid → dane z Wikidata."""
    res = {}
    for i in range(0, len(qids), 50):
        chunk = qids[i:i + 50]
        d = q(WD_API, action="wbgetentities", ids="|".join(chunk), props="claims|sitelinks|descriptions|labels",
              languages="pl|en", sitefilter="plwiki")
        for qid, ent in (d.get("entities") or {}).items():
            if "missing" in ent:
                res[qid] = {}
                continue
            cl = ent.get("claims", {})
            inc = _claim_values(cl, "P571")
            year = None
            if inc and isinstance(inc[0], dict) and inc[0].get("time"):
                m = re.match(r"[+-](\d{4})", inc[0]["time"])
                year = int(m.group(1)) if m else None
            labels = ent.get("labels", {})
            descs = ent.get("descriptions", {})
            res[qid] = {
                "img": [clean_file(x) for x in _claim_values(cl, "P18")[:3]],
                "cat": (_claim_values(cl, "P373") or [None])[0],
                "web": (_claim_values(cl, "P856") or [None])[0],
                "her": bool(cl.get("P1435")),
                "year": year,
                "style": [v["id"] for v in _claim_values(cl, "P149") if isinstance(v, dict)][:3],
                "arch": [v["id"] for v in _claim_values(cl, "P84") if isinstance(v, dict)][:3],
                "plwiki": (ent.get("sitelinks", {}).get("plwiki") or {}).get("title"),
                "label": (labels.get("pl") or labels.get("en") or {}).get("value"),
                "desc": (descs.get("pl") or descs.get("en") or {}).get("value"),
            }
    return res


def wikidata_labels(qids):
    out = {}
    for i in range(0, len(qids), 50):
        d = q(WD_API, action="wbgetentities", ids="|".join(qids[i:i + 50]), props="labels", languages="pl|en")
        for qid, ent in (d.get("entities") or {}).items():
            lb = ent.get("labels", {})
            out[qid] = (lb.get("pl") or lb.get("en") or {}).get("value", qid)
    return out


# ---------------- Wikipedia ----------------
def wikipedia_extracts(titles):
    """tytuł → (tytuł_docelowy, wstęp)."""
    out = {}
    for i in range(0, len(titles), 20):
        chunk = titles[i:i + 20]
        d = q(PLWIKI_API, action="query", prop="extracts", exintro=1, explaintext=1, exsentences=5,
              exlimit=20, redirects=1, titles="|".join(chunk))
        qd = d.get("query", {})
        redirect = {r["from"]: r["to"] for r in qd.get("redirects", [])}
        norm = {r["from"]: r["to"] for r in qd.get("normalized", [])}
        pages = {p["title"]: p for p in qd.get("pages", [])}
        for t in chunk:
            tt = redirect.get(norm.get(t, t), norm.get(t, t))
            p = pages.get(tt)
            if p and not p.get("missing"):
                out[t] = (tt, (p.get("extract") or "").strip()[:1200])
            else:
                out[t] = (None, "")
    return out


# ---------------- Commons ----------------
def commons_category_files(cat, limit=8):
    cat = cat if cat.lower().startswith("category:") else "Category:" + cat
    d = q(COMMONS_API, action="query", list="categorymembers", cmtitle=cat, cmtype="file", cmlimit=limit * 2)
    files = [clean_file(m["title"]) for m in d.get("query", {}).get("categorymembers", [])]
    return [f for f in files if IMG_EXT.search(f) and not BAD_FILE.search(f)][:limit]


def commons_geosearch(lat, lon, radius, limit=6):
    d = q(COMMONS_API, action="query", list="geosearch", gscoord=f"{lat}|{lon}", gsradius=int(radius),
          gsnamespace=6, gslimit=25)
    out = []
    for g in d.get("query", {}).get("geosearch", []):
        f = clean_file(g["title"])
        if IMG_EXT.search(f) and not BAD_FILE.search(f):
            out.append((f, round(g.get("dist", 0))))
    return out[:limit]


def strip_html(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    return html.unescape(s).strip()


def commons_info(files):
    """plik → {a: autor, l: licencja, w, h} (tylko istniejące pliki)."""
    out = {}
    files = list(dict.fromkeys(files))
    for i in range(0, len(files), 50):
        chunk = files[i:i + 50]
        d = q(COMMONS_API, action="query", prop="imageinfo", iiprop="extmetadata|size",
              iiextmetadatafilter="Artist|LicenseShortName", titles="|".join("File:" + f for f in chunk))
        qd = d.get("query", {})
        norm = {r["to"]: r["from"] for r in qd.get("normalized", [])}
        for p in qd.get("pages", []):
            if p.get("missing") or not p.get("imageinfo"):
                continue
            ii = p["imageinfo"][0]
            em = ii.get("extmetadata", {})
            name = clean_file(norm.get(p["title"], p["title"]))
            out[name] = {
                "a": strip_html(em.get("Artist", {}).get("value", ""))[:70],
                "l": strip_html(em.get("LicenseShortName", {}).get("value", ""))[:30],
                "w": ii.get("width"), "h": ii.get("height"),
            }
    return out
