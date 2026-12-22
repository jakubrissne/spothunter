# SpotHunter

Mapa miejscówek do kręcenia klipów w całej Polsce: urbex, industrial, PRL i brutalizm, dachy i widoki, ulica, kolej, zamki i pałace, natura oraz lokale płatne / do wynajęcia.

**Aplikacja:** https://jakubrissne.github.io/spothunter/ (działa na telefonie; w Chrome/Safari „Dodaj do ekranu głównego”).

## Jak to działa

1. Codziennie (GitHub Actions, `.github/workflows/scan.yml`) skaner pobiera świeży zrzut OpenStreetMap całej Polski z Geofabrik i wyciąga z niego obiekty pasujące do 49 kategorii (`scanner/categories.py`). Działające obiekty (sklep, biuro, teatr w dawnym kinie) nie trafiają do „opuszczonych”, a bloki 10+ pięter i garaże są grupowane w blokowiska i zespoły garaży.
   Do tego jedno zapytanie SPARQL do Wikidaty (`scanner/wdsource.py`, CC0) dokłada nieczynne stacje i przystanki kolejowe, ruiny oraz opuszczone i zamknięte obiekty, których nie ma w OSM (ok. 1800). Przy awarii WDQS skaner pyta mirror QLever. Trzecie źródło to Wikimedia Commons (`scanner/cmsource.py`): skaner przechodzi drzewo kategorii opuszczonych miejsc, ruin i nieczynnych obiektów w Polsce (np. „Abandoned places in Poland”, „Ruins in Poland”) i z kategorii-miejsc z geotagowanymi zdjęciami robi spoty od razu ze zdjęciami; gdy obiekt już jest w bazie, dokłada mu zdjęcia. Pamięć kategorii: `data/commons.jsonl`, każdy skan odświeża ok. 10 minut najstarszych wpisów. Gdy Geofabrik nie odpowiada, zrzut OSM pobierany jest z mirrora OSM France; jeśli i to zawiedzie, tego dnia działa tylko Wikidata, wzbogacanie i przebudowa.
2. Nowe spoty są dopisywane do bazy `data/spots.jsonl` (z datą pierwszego wykrycia), zniknięte oznaczane, a po 120 dniach usuwane.
3. Wzbogacanie: Wikidata (zdjęcie, styl, architekt, rok), Wikipedia (opis), Wikimedia Commons (zdjęcia obiektu i z okolicy, z autorem i licencją).
4. Dla każdego spotu liczona jest ocena „klipowości”, status prawny, ryzyko, ostrzeżenia, strefa dronowa (lotniska, parki narodowe), miejscowość i województwo.
5. Wynik trafia do `docs/data` i jest serwowany przez GitHub Pages.

W aplikacji (w przeglądarce, na żywo): złota i niebieska godzina oraz księżyc (SunCalc), pogoda na 7 dni (Open-Meteo), numer działki i gmina (GUGiK ULDK), adres (Nominatim), widok satelitarny (Esri), podpowiedź „kogo zapytać o zgodę”, spoty w pobliżu, linki do Google Maps / Street View / opinii / social mediów / Reddita, wyszukiwanie spotu na portalach urbexowych (urbexy.pl, forum Eksploratorzy, opuszczone-miejsca.pl i inne), DroneMap.

Portali urbexowych nie kopiujemy: ich zdjęcia, opisy i bazy lokacji są chronione prawem autorskim i prawem do baz danych, a regulaminy nie dają licencji na ponowne użycie. Aplikacja tylko do nich linkuje. Własne mapy (Google My Maps, mapy od ekipy, pliki z GPS) wczytasz w Info lub Moje → Własne: KML, KMZ, GPX, GeoJSON, CSV.

## Ekipa

- Statusy, oceny, notatki, plany zdjęciowe i własne spoty są zapisywane w przeglądarce. Wymiana: Info → Eksport / Import, plany wysyłasz linkiem.
- Plan zdjęciowy: układanie najkrótszej trasy, trasa w Google Maps (do 10 punktów) i arkusz zdjęciowy do druku / PDF (adresy, współrzędne, światło i prognoza na dzień zdjęć, kontakty, ostrzeżenia, notatki).
- Własny spot można zgłosić do wspólnej bazy, a do każdego spotu dodać wspólną opinię (formularze GitHub Issues „Nowy spot” / „Opinia o spocie”, wymaga darmowego konta GitHub; z aplikacji dane wypełniają się same). Skaner dodaje je przy najbliższym przebiegu. Błędne zgłoszenie dostaje etykietę `do-poprawy` – po poprawce usuń etykietę.

## Uruchomienie lokalnie

```
pip install osmium==4.4.0
python scanner/scan.py                                   # cała Polska (pobiera ~2,1 GB)
python scanner/scan.py --pbf mazowieckie.osm.pbf         # test na jednym województwie
python scanner/scan.py --build-only                      # tylko przebudowa danych aplikacji
python -m http.server 8790 --directory docs              # podgląd: http://localhost:8790
```

Skan ręcznie w chmurze: zakładka **Actions → Skan spotów → Run workflow**.

## Źródła i licencje

Dane miejsc © współtwórcy OpenStreetMap (ODbL), Wikidata (CC0) i kategorie Wikimedia Commons. Zdjęcia: Wikimedia Commons (licencja przy każdym zdjęciu). Opisy: Wikipedia (CC BY-SA). Opinii z Google nie kopiujemy – aplikacja linkuje do Google Maps.
