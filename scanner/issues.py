"""Zgłoszenia spotów od ekipy: GitHub Issues z etykietą „spot” → wspólna baza.

Aplikacja tworzy zgłoszenie z blokiem JSON: {"name","cat","lat","lon","note","img"}.
Uruchamiane w GitHub Actions (zmienne GH_TOKEN i GITHUB_REPOSITORY).
"""
import json
import os
import re
import urllib.request

from categories import CATEGORIES
from common import log
from scan import TODAY, load_master, save_master

API = "https://api.github.com"
CATS = {c["id"] for c in CATEGORIES}


def gh(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json",
        "User-Agent": "spothunter-bot"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


def main():
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo or not os.environ.get("GH_TOKEN"):
        log("issues: brak GH_TOKEN/GITHUB_REPOSITORY – pomijam")
        return
    try:
        issues = gh("GET", f"/repos/{repo}/issues?state=open&labels=spot&per_page=50")
    except Exception as ex:  # noqa: BLE001
        log("issues: nie udało się pobrać", ex)
        return
    if not issues:
        log("issues: brak nowych zgłoszeń")
        return
    master = load_master()
    added = 0
    for it in issues:
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", it.get("body") or "", re.S)
        try:
            d = json.loads(m.group(1)) if m else None
            lat, lon = float(d["lat"]), float(d["lon"])
            assert 48.9 < lat < 55.1 and 13.9 < lon < 24.3
        except Exception:  # noqa: BLE001
            gh("POST", f"/repos/{repo}/issues/{it['number']}/comments",
               {"body": "Nie rozpoznałem danych spotu (brak poprawnego bloku JSON z lat/lon w Polsce). Popraw zgłoszenie i zostaw je otwarte."})
            continue
        sid = f"i{it['number']}"
        cat = d.get("cat") if d.get("cat") in CATS else "abandoned_building"
        tags = {"name": str(d.get("name") or "Spot od ekipy")[:120]}
        if d.get("note"):
            tags["description"] = str(d["note"])[:600]
        if str(d.get("img", "")).startswith("http"):
            tags["image"] = str(d["img"])[:300]
        master[sid] = {"id": sid, "lat": round(lat, 6), "lon": round(lon, 6), "cat": cat, "area": 0, "tags": tags,
                       "first": TODAY, "src": "user", "user": {"by": it["user"]["login"], "issue": it["number"]}}
        gh("POST", f"/repos/{repo}/issues/{it['number']}/comments",
           {"body": f"Dodane do wspólnej bazy jako `{sid}`. Pojawi się na mapie po zakończeniu dzisiejszego skanu."})
        gh("PATCH", f"/repos/{repo}/issues/{it['number']}", {"state": "closed"})
        added += 1
    save_master(master)
    log(f"issues: dodano {added} spotów od ekipy")


if __name__ == "__main__":
    main()
