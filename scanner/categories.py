"""Kategorie spotów i reguły dopasowania tagów OpenStreetMap.

Każdy warunek to tekst w stylu:  "klucz=wartość,klucz2,klucz3~regex,building:levels>=20,!name"
  klucz=wartość   – tag ma dokładnie tę wartość
  klucz           – tag istnieje
  klucz~regex     – wartość pasuje do wyrażenia (bez rozróżniania wielkości liter)
  klucz>=liczba   – wartość liczbowa co najmniej
  !klucz          – tag nie istnieje
Kategoria pasuje, gdy pasuje DOWOLNY z jej warunków. Kolejność kategorii = priorytet
(pierwsza pasująca wygrywa), więc najbardziej konkretne są na górze.

legal:  public | heritage | private | restricted | business
risk:   0 (luz) … 3 (realnie niebezpiecznie)
added:  data dodania kategorii (RRRR-MM-DD) – ustaw przy NOWEJ kategorii, żeby jej istniejące
        obiekty nie zalały zakładki „Nowe” (nowe są tylko te wykryte później).
"""

GROUPS = [
    # id, nazwa, kolor
    ("urbex", "Urbex i opuszczone", "#ff4d2e"),
    ("industrial", "Industrial", "#ffb020"),
    ("arch", "Architektura i PRL", "#b48cff"),
    ("views", "Dachy i widoki", "#3ec7ff"),
    ("street", "Ulica i miasto", "#ff3d9a"),
    ("rail", "Kolej i pojazdy", "#9be15d"),
    ("heritage", "Zamki, pałace, dwory", "#e8c48a"),
    ("nature", "Natura", "#2fd39a"),
    ("paid", "Płatne i do wynajęcia", "#f2f2f2"),
]

C = lambda **kw: kw  # noqa: E731

# Obiekt, który dziś działa (sklep, biuro, teatr w dawnym kinie…), nie jest „opuszczony” –
# trafia wtedy do innej pasującej kategorii albo odpada.
# ruina / opuszczony budynek, który z nazwy jest kościołem albo pałacem („Ruiny kościoła…”, „Pałac w X”)
DERELICT = ["historic=ruins", "building=ruins", "abandoned=yes,building", "disused=yes,building",
            "building:condition=ruinous", "ruins=yes,building", "abandoned:building", "disused:building"]
NAME_CHURCH = (r"^(ruin[ya]\s+|pozosta\w*\s+)?(dawn\w*\s+|by\w*\s+)?"
               r"(ko[sś]ci[oó][lł]|cerk(iew|wi)(?!sk)|kaplic(?!zk)|zb[oó]r|synagog|klasztor|ko[sś]cio[lł]a|bo[zż]nic)")
NAME_PALACE = (r"^(ruin[ya]\s+|pozosta\w*\s+)?(dawn\w*\s+|by\w*\s+)?"
               r"(pa[lł]ac|dw[oó]r\b|dworek|dworku|dworu|dworsk|zesp[oó][lł]\s+(pa[lł]ac|dwor))")

ACTIVE_USE = [
    "shop", "office", "craft", "healthcare",
    "amenity~^(arts_centre|theatre|cinema|school|kindergarten|childcare|university|college|hospital|clinic|doctors|dentist|"
    "pharmacy|bank|restaurant|cafe|bar|pub|fast_food|community_centre|social_centre|library|place_of_worship|townhall|"
    "police|fire_station|post_office|nightclub|events_venue|social_facility|nursing_home|marketplace|fuel|car_wash|"
    "courthouse|prison|music_school|language_school|training|studio|conference_centre)$",
    "tourism~^(hotel|motel|hostel|guest_house|museum|gallery|apartment|chalet|camp_site)$",
    "leisure~^(sports_centre|fitness_centre|swimming_pool|water_park|ice_rink|escape_game|amusement_arcade|dance|sports_hall)$",
]

CATEGORIES = [
    # ---------------- URBEX ----------------
    C(id="abandoned_amenity", group="urbex", label="Opuszczone szpitale, szkoły, kina, hotele i obiekty sportowe",
      match=["abandoned:amenity~^(hospital|clinic|sanatorium|cinema|theatre|school|kindergarten|university|college|community_centre|swimming_pool|prison|fuel|townhall|courthouse|police|fire_station|bus_station|planetarium|casino|nursing_home|monastery|public_bath|events_venue|arts_centre|nightclub|library|social_facility|hotel)$", "disused:amenity~^(hospital|clinic|sanatorium|cinema|theatre|school|kindergarten|university|college|community_centre|swimming_pool|prison|fuel|townhall|courthouse|police|fire_station|bus_station|planetarium|casino|nursing_home|monastery|public_bath|events_venue|arts_centre|nightclub|library|social_facility|hotel)$",
             "abandoned:tourism~^(hotel|motel|hostel|guest_house|camp_site|museum|attraction|theme_park|zoo|chalet)$",
             "disused:tourism~^(hotel|motel|hostel|camp_site|museum|attraction|theme_park|zoo)$",
             "abandoned:leisure~^(stadium|sports_centre|swimming_pool|water_park|ice_rink|theme_park|bandstand|amusement_arcade)$",
             "disused:leisure~^(stadium|sports_centre|swimming_pool|water_park|ice_rink|theme_park)$"],
      exclude=ACTIVE_USE, gate=80, min_area=150, score=8, legal="private", risk=2, vibes=["urbex", "mrok", "pusto", "retro"]),
    C(id="abandoned_industry", group="urbex", label="Opuszczone fabryki i zakłady",
      match=["abandoned:man_made=works", "disused:man_made=works", "man_made=works,disused=yes",
             "man_made=works,abandoned=yes", "abandoned:landuse=industrial", "disused:landuse=industrial",
             "abandoned:building~industrial|factory|warehouse", "building~industrial|factory|warehouse,abandoned=yes",
             "building~industrial|factory|warehouse,disused=yes", "landuse=brownfield,name"],
      exclude=ACTIVE_USE + [
          # teren już oczyszczony albo zrekultywowane wysypisko – nie ma czego kręcić
          r"landuse=brownfield,name~wyburzeni|rozbi[oó]rk|teren[y]? po\b|sk[lł]adowisk|wysypisk|zrekultyw",
          r"landuse=brownfield,description~zrekultyw|sk[lł]adowisk|wysypisk|wyburzon|rozebran"],
      gate=200, score=8, legal="private", risk=2, vibes=["urbex", "industrial", "beton", "cegła", "mrok"]),
    C(id="abandoned_airfield", group="urbex", label="Opuszczone lotniska i hangary",
      match=["abandoned:aeroway~aerodrome|hangar|runway", "disused:aeroway~aerodrome|hangar|runway",
             "aeroway=hangar,disused=yes", "aeroway=hangar,abandoned=yes"],
      exclude=ACTIVE_USE, score=7, legal="private", risk=1, vibes=["urbex", "przestrzeń", "beton", "pusto"]),
    C(id="abandoned_rail", group="urbex", label="Opuszczone dworce i obiekty kolejowe",
      match=["abandoned:railway~station|halt|roundhouse", "disused:railway~station|halt|roundhouse",
             "building=train_station,disused=yes", "building=train_station,abandoned=yes",
             "railway=station,disused=yes", "abandoned:building=train_station", "disused:building=train_station"],
      exclude=ACTIVE_USE, score=7, legal="private", risk=2, vibes=["urbex", "kolej", "retro", "mrok"]),
    C(id="abandoned_church", group="urbex", label="Opuszczone kościoły, cerkwie i kaplice", added="2026-12-22",
      match=["abandoned:amenity=place_of_worship", "disused:amenity=place_of_worship",
             "abandoned:building~^(church|chapel|cathedral|synagogue|monastery|temple)$",
             "disused:building~^(church|chapel|cathedral|synagogue|monastery|temple)$",
             "building~^(church|chapel|cathedral|synagogue|monastery)$,abandoned=yes",
             "building~^(church|chapel|cathedral|synagogue|monastery)$,disused=yes",
             "building~^(church|chapel|cathedral|synagogue|monastery)$,building:condition=ruinous",
             "building~^(church|chapel|cathedral|synagogue|monastery)$,ruins=yes",
             "historic=ruins,ruins~church|chapel|monastery|synagogue|abbey|religious",
             "historic=ruins,building~^(church|chapel|cathedral|synagogue|monastery)$",
             "historic~^(church|chapel|monastery)$,ruins=yes"]
      + [f"{b},name~{NAME_CHURCH}" for b in DERELICT],
      exclude=ACTIVE_USE, score=8, legal="private", risk=2, vibes=["urbex", "sakralne", "mrok", "klimat", "cegła"]),
    C(id="abandoned_palace", group="urbex", label="Opuszczone pałace i dwory", added="2026-12-22",
      match=["historic~^(manor|palace)$,abandoned=yes", "historic~^(manor|palace)$,disused=yes",
             "historic~^(manor|palace)$,ruins=yes", "historic~^(manor|palace)$,building:condition=ruinous",
             "historic=castle,castle_type~palace|manor|stately|chateau,ruins=yes",
             "historic=castle,castle_type~palace|manor|stately|chateau,abandoned=yes",
             "historic=castle,castle_type~palace|manor|stately|chateau,disused=yes",
             "abandoned:building~^(palace|manor)$", "disused:building~^(palace|manor)$",
             "building~^(palace|manor)$,abandoned=yes", "building~^(palace|manor)$,disused=yes",
             "building~^(palace|manor)$,building:condition=ruinous", "building~^(palace|manor)$,ruins=yes",
             "historic=ruins,ruins~manor|palace", "historic=ruins,building~^(palace|manor)$"]
      + [f"{b},name~{NAME_PALACE}" for b in DERELICT],
      exclude=ACTIVE_USE, score=8, legal="private", risk=2, vibes=["urbex", "pałac", "klasyka", "mrok", "klimat"]),
    C(id="abandoned_military", group="urbex", label="Opuszczone jednostki wojskowe i koszary", added="2026-12-22",
      match=["abandoned:military~^(barracks|base|airfield|depot|office|training_area|range|naval_base|checkpoint)$",
             "disused:military~^(barracks|base|airfield|depot|office|training_area|range|naval_base|checkpoint)$",
             "military~^(barracks|base|depot|office)$,abandoned=yes", "military~^(barracks|base|depot|office)$,disused=yes",
             "landuse=military,abandoned=yes", "landuse=military,disused=yes",
             "abandoned:landuse=military", "disused:landuse=military",
             "building~^(military|barracks)$,abandoned=yes", "building~^(military|barracks)$,disused=yes",
             "abandoned:building~^(military|barracks)$", "disused:building~^(military|barracks)$"],
      exclude=ACTIVE_USE, gate=150, score=8, legal="restricted", risk=2,
      vibes=["urbex", "militarny", "beton", "PRL", "mrok"]),
    C(id="abandoned_building", group="urbex", label="Opuszczone budynki",
      match=["abandoned=yes,building", "abandoned:building", "disused=yes,building",
             "building:condition=ruinous", "building=ruins,name", "ruins=yes,building,name"],
      # opuszczone bunkry trafiają do „Bunkry i schrony”, nie do zwykłych budynków
      exclude=ACTIVE_USE + ["building=bunker", "military=bunker", "bunker_type"], gate=120, score=7, legal="private", risk=2, vibes=["urbex", "ruina", "mrok", "pusto"]),
    C(id="ruins", group="urbex", label="Ruiny",
      match=["historic=ruins", "building=ruins"],
      gate=250, score=5, legal="private", risk=2, vibes=["ruina", "cegła", "klimat"]),
    C(id="bunkers", group="urbex", label="Bunkry i schrony",
      match=["military=bunker", "building=bunker", "abandoned:military=bunker", "historic=bunker",
             "bunker_type", "military=shelter,abandoned=yes"],
      score=5, legal="restricted", risk=2, vibes=["beton", "mrok", "militarny", "podziemia"]),
    C(id="forts", group="urbex", label="Forty i twierdze",
      match=["historic=fort", "historic=fortress", "military=fort", "historic=citadel", "defensive_works"],
      score=7, legal="heritage", risk=1, vibes=["cegła", "mrok", "militarny", "podziemia", "klimat"]),
    C(id="mines", group="urbex", label="Kopalnie, sztolnie i szyby",
      match=["historic=mine", "historic=mine_shaft", "man_made=adit", "man_made=mineshaft",
             "abandoned:man_made~adit|mineshaft", "disused:man_made~adit|mineshaft", "historic=mine_adit"],
      score=6, legal="restricted", risk=3, vibes=["podziemia", "industrial", "mrok"]),

    # ---------------- INDUSTRIAL ----------------
    C(id="cooling_tower", group="industrial", label="Chłodnie kominowe i elektrownie",
      match=["man_made=cooling_tower", "tower:type=cooling", "power=plant,name,disused=yes",
             "abandoned:power=plant", "disused:power=plant"],
      score=8, legal="restricted", risk=2, vibes=["industrial", "skala", "beton", "dystopia"]),
    C(id="gasometer", group="industrial", label="Gazometry i zbiorniki",
      match=["man_made=gasometer", "building=gasometer"],
      score=8, legal="private", risk=1, vibes=["industrial", "cegła", "skala"]),
    C(id="water_tower", group="industrial", label="Wieże ciśnień",
      match=["man_made=water_tower"],
      score=5, legal="private", risk=1, vibes=["industrial", "cegła", "wysokość"]),
    C(id="cranes", group="industrial", label="Stocznie, porty i dźwigi",
      match=["man_made=crane,historic", "man_made=crane,heritage", "man_made=crane,disused=yes",
             "industrial=shipyard,name", "landuse=industrial,industrial=shipyard,name"],
      score=7, legal="restricted", risk=2, vibes=["industrial", "stal", "woda", "skala"]),
    C(id="dam", group="industrial", label="Zapory, śluzy i jazy",
      match=["waterway=dam,name", "waterway=lock_gate,name", "lock=yes,name", "waterway=weir,name"],
      score=6, legal="restricted", risk=1, vibes=["beton", "woda", "skala", "industrial"]),
    C(id="quarry", group="industrial", label="Kamieniołomy, wyrobiska i hałdy",
      match=["landuse=quarry,name", "historic=quarry", "abandoned:landuse=quarry", "disused:landuse=quarry",
             "man_made=spoil_heap", "natural=spoil_heap"],
      score=6, legal="private", risk=2, vibes=["skały", "przestrzeń", "pustkowie", "dystopia"]),
    C(id="industrial_heritage", group="industrial", label="Zabytki przemysłu i dawne zakłady",
      match=["historic=industrial", "historic=factory", "historic=brewery", "historic=mill",
             "man_made=works,heritage", "building=industrial,heritage", "historic=kiln", "man_made=kiln,heritage",
             "historic=manufactory", "man_made=chimney,heritage", "historic=chimney", "historic=power_plant",
             "man_made=windmill", "man_made=watermill"],
      score=6, legal="private", risk=1, vibes=["industrial", "cegła", "retro"]),

    # ---------------- ARCHITEKTURA / PRL ----------------
    C(id="brutalism", group="arch", label="Brutalizm, modernizm, socrealizm",
      match=["building:architecture~brutalis|^modern$|modernis|socialist|soviet|socrealis|constructivis|functionalis|international",
             "architecture~brutalis|^modern$|modernis|socialist|socrealis|constructivis|functionalis"],
      # „modern” w OSM bywa też szklanym biurowcem z 2015 r. – liczy się epoka PRL i wcześniej
      exclude=["start_date~^(199[5-9]|20)"],
      score=7, legal="public", risk=0, vibes=["beton", "PRL", "geometria", "miasto"]),
    C(id="blocks", group="arch", label="Bloki i wieżowce mieszkalne (10+ pięter)",
      match=["building~^(apartments|residential|dormitory)$,building:levels>=10"],
      exclude=["building:levels>=20"], gate=350, score=5, legal="private", risk=0,
      vibes=["PRL", "blokowisko", "beton", "ulica", "miasto"]),
    C(id="subway", group="arch", label="Stacje metra",
      match=["railway=station,station=subway", "public_transport=station,subway=yes"],
      score=6, legal="restricted", risk=0, vibes=["miasto", "podziemia", "neon", "geometria"]),
    C(id="stadium", group="arch", label="Stadiony i areny",
      match=["leisure=stadium,name"],
      score=5, legal="business", risk=0, vibes=["skala", "beton", "sport"]),

    # ---------------- DACHY I WIDOKI ----------------
    C(id="skyscraper", group="views", label="Wieżowce i wysokie budynki",
      match=["building,building:levels>=20", "building=skyscraper", "man_made=tower,tower:type=communication,name"],
      score=6, legal="private", risk=1, vibes=["wysokość", "miasto", "skyline", "noc"]),
    C(id="parking_ms", group="views", label="Parkingi wielopoziomowe i dachowe",
      match=["parking=multi-storey", "parking=rooftop", "building=parking,building:levels>=3"],
      exclude=["amenity=parking_entrance", "amenity=parking_space"], gate=300, score=6, legal="private", risk=1, vibes=["beton", "miasto", "noc", "auta", "wysokość"]),
    C(id="observation_tower", group="views", label="Wieże i tarasy widokowe",
      match=["man_made=tower,tower:type=observation", "tourism=viewpoint,man_made=tower"],
      score=5, legal="public", risk=1, vibes=["wysokość", "panorama"]),
    C(id="lighthouse", group="views", label="Latarnie morskie",
      match=["man_made=lighthouse"],
      score=6, legal="heritage", risk=0, vibes=["morze", "wysokość", "klimat"]),
    C(id="viewpoint", group="views", label="Punkty widokowe",
      match=["tourism=viewpoint"],
      score=4, legal="public", risk=0, vibes=["panorama", "natura", "przestrzeń"]),

    # ---------------- ULICA ----------------
    C(id="mural", group="street", label="Murale, graffiti i street art",
      match=["artwork_type~mural|graffiti|street_art|street-art", "tourism=artwork,artwork_type=painting,name"],
      score=5, legal="public", risk=0, vibes=["graffiti", "ulica", "kolor", "miasto"]),
    C(id="skatepark", group="street", label="Skateparki",
      match=["sport~skateboard", "leisure=skatepark"],
      score=6, legal="public", risk=0, vibes=["ulica", "beton", "sport", "graffiti"]),
    C(id="tunnel", group="street", label="Tunele i przejścia podziemne",
      match=["railway~abandoned|disused,tunnel=yes", "abandoned:railway,tunnel=yes",
             "highway~footway|pedestrian|cycleway,tunnel=yes,name", "man_made=tunnel", "historic=tunnel"],
      gate=300, score=6, legal="public", risk=1, vibes=["podziemia", "mrok", "beton", "echo"]),
    C(id="bridge", group="street", label="Mosty i wiadukty",
      match=["man_made=bridge,name", "railway~abandoned|disused,bridge=yes", "abandoned:railway,bridge=yes",
             "bridge=viaduct,railway,name"],
      score=4, legal="public", risk=1, vibes=["stal", "beton", "miasto", "geometria"]),
    C(id="garages", group="street", label="Garaże, blaszaki i zaplecza",
      match=["building=garages", "landuse=garages"],
      gate=1500, score=4, legal="private", risk=0, vibes=["PRL", "ulica", "auta", "beton", "blokowisko"]),
    C(id="marketplace", group="street", label="Bazary i targowiska",
      match=["amenity=marketplace,name"],
      score=4, legal="business", risk=0, vibes=["ulica", "ludzie", "PRL", "kolor"]),

    # ---------------- KOLEJ I POJAZDY ----------------
    C(id="vehicles", group="rail", label="Pojazdy, samoloty, czołgi i wraki",
      match=["historic~^(aircraft|tank|vehicle|ship|locomotive|railway_car|wreck|tram|boat|wagon|car|bus|truck|cannon)$",
             "abandoned:man_made=ship"],
      score=6, legal="public", risk=0, vibes=["retro", "stal", "rekwizyt"]),
    C(id="rail_heritage", group="rail", label="Zabytkowe dworce, lokomotywownie i skanseny",
      match=["building=train_station,heritage", "railway=station,heritage", "historic=railway_station",
             "museum=railway", "railway=roundhouse", "building=roundhouse", "historic=railway"],
      score=5, legal="heritage", risk=0, vibes=["kolej", "retro", "cegła"]),

    # ---------------- ZABYTKI ----------------
    C(id="castle", group="heritage", label="Zamki i ruiny zamków",
      match=["historic=castle,castle_type~defensive|fortress|castrum|kremlin", "historic=castle,ruins=yes",
             "historic=castle,!castle_type"],
      score=6, legal="heritage", risk=1, vibes=["średniowiecze", "kamień", "klimat", "mrok"]),
    C(id="palace", group="heritage", label="Pałace i dwory",
      match=["historic=castle,castle_type~palace|manor|stately|chateau", "historic=manor", "historic=palace",
             "building=palace"],
      score=5, legal="heritage", risk=0, vibes=["luksus", "klasyka", "klimat"]),

    # ---------------- NATURA ----------------
    C(id="flooded_quarry", group="nature", label="Zalane kamieniołomy i wyrobiska",
      match=["water=quarry", "natural=water,water=pit", "water=pond,landuse=quarry"],
      score=7, legal="private", risk=2, vibes=["woda", "skały", "turkus", "natura"]),
    C(id="cave", group="nature", label="Jaskinie",
      match=["natural=cave_entrance"],
      score=6, legal="public", risk=2, vibes=["podziemia", "mrok", "skały", "natura"]),
    C(id="sand", group="nature", label="Wydmy i pustynie",
      match=["natural=sand,name", "natural=dune", "natural=dune_system", "natural=desert"],
      score=6, legal="public", risk=0, vibes=["pustkowie", "przestrzeń", "natura"]),
    C(id="rocks", group="nature", label="Skały, klify i wąwozy",
      match=["natural=cliff,name", "natural=gorge", "natural=arch", "natural=rock_formation", "natural=rock,name,wikidata"],
      score=5, legal="public", risk=1, vibes=["skały", "natura", "surowo"]),
    C(id="waterfall", group="nature", label="Wodospady",
      match=["waterway=waterfall", "natural=waterfall"],
      score=5, legal="public", risk=1, vibes=["woda", "natura"]),

    # ---------------- PŁATNE / WYNAJEM ----------------
    C(id="studio", group="paid", label="Studia (foto, film, nagrania) i wnętrza do wynajęcia",
      match=["amenity=studio", "studio~^(audio|video|television|film|photography|radio|recording|music)$", "office=film,name", "craft=film,name"],
      score=7, legal="business", risk=0, paid=True, vibes=["wnętrze", "światło", "studio"]),
    C(id="photo_studio", group="paid", label="Studia fotograficzne",
      match=["craft=photographer,name", "shop=photo_studio,name"],
      score=3, legal="business", risk=0, paid=True, vibes=["wnętrze", "światło", "studio"]),
    C(id="nightclub", group="paid", label="Kluby i miejsca nocne",
      match=["amenity=nightclub", "amenity=stripclub", "amenity=music_venue"],
      score=5, legal="business", risk=0, paid=True, vibes=["noc", "neon", "impreza", "wnętrze"]),
    C(id="events_venue", group="paid", label="Sale eventowe, kina, teatry i centra kultury",
      match=["amenity=events_venue", "amenity=exhibition_centre", "amenity=arts_centre,name", "amenity=theatre,name",
             "amenity=cinema,name", "amenity=conference_centre,name"],
      score=5, legal="business", risk=0, paid=True, vibes=["wnętrze", "scena", "przestrzeń"]),
    C(id="motorsport", group="paid", label="Tory, kartingi i miejscówki moto",
      match=["sport=karting", "highway=raceway,name", "sport=motor,leisure", "sport=motocross", "sport=drift"],
      score=6, legal="business", risk=1, paid=True, vibes=["auta", "prędkość", "asfalt"]),
    C(id="boxing", group="paid", label="Kluby bokserskie i sztuki walki",
      match=["sport~boxing|mma|kickboxing|muay_thai"],
      score=5, legal="business", risk=0, paid=True, vibes=["sport", "mrok", "wnętrze", "ulica"]),
    C(id="leisure_paid", group="paid", label="Kręgielnie, salony gier, bilard",
      match=["leisure=bowling_alley", "leisure=amusement_arcade", "sport~billiards|10pin",
             "amenity=karaoke_box", "leisure=escape_game"],
      score=4, legal="business", risk=0, paid=True, vibes=["neon", "retro", "wnętrze", "noc"]),
    C(id="hotel_lux", group="paid", label="Hotele 4–5★ i apartamenty (wnętrza)",
      match=["tourism=hotel,stars~^[45]", "tourism=apartment,name,stars~^[45]"],
      score=5, legal="business", risk=0, paid=True, vibes=["luksus", "wnętrze", "noc", "miasto"]),
    C(id="motel", group="paid", label="Motele, retro hotele i baseny",
      match=["tourism=motel", "leisure=water_park,name", "leisure=sports_centre,sport=swimming,name"],
      score=4, legal="business", risk=0, paid=True, vibes=["retro", "noc", "woda"]),
]

LEGAL_INFO = {
    "public": ("Ogólnodostępne",
               "Miejsce publiczne. Kręcenie z ręki zwykle bez zgody. Przy większej ekipie, statywach, "
               "blokowaniu chodnika lub jezdni potrzebne zezwolenie zarządcy terenu (w Warszawie: ZDM / ZTP / dzielnica)."),
    "heritage": ("Zabytek / zarządca",
                 "Obiekt zarządzany (muzeum, gmina, fundacja). Na komercyjne nagrania zwykle potrzebna zgoda "
                 "zarządcy i często opłata. Zapytaj mailowo – często się zgadzają."),
    "private": ("Teren prywatny",
                "Właściciel prywatny lub firma. Wejście na ogrodzony teren bez zgody to naruszenie prawa "
                "(art. 193 KK – ogrodzony teren). Najlepiej ustalić właściciela (działka → gmina/starostwo) i zapytać."),
    "restricted": ("Teren zamknięty / chroniony",
                   "Teren wojskowy, kolejowy, przemysłowy lub kopalniany. Wstęp tylko za zgodą zarządcy. "
                   "Niektórych obiektów nie wolno filmować bez zezwolenia."),
    "business": ("Lokal / firma",
                 "Działający obiekt – skontaktuj się z właścicielem, zapytaj o wynajem i cenę za godzinę/dzień."),
}

RISK_INFO = {0: "Niskie ryzyko", 1: "Uważaj", 2: "Podwyższone ryzyko", 3: "Niebezpieczne"}

# Ostrzeżenia dopisywane na podstawie kategorii
CATEGORY_WARNINGS = {
    "abandoned_amenity": ["Stropy i schody mogą być spróchniałe", "Możliwy azbest, szkło, dziury w podłodze",
                          "Często ochrona / monitoring"],
    "abandoned_industry": ["Otwarte szyby, studzienki, zbrojenia", "Możliwy azbest i chemikalia",
                           "Często ochrona, psy, monitoring"],
    "abandoned_building": ["Niestabilna konstrukcja – nie wchodź na piętra bez sprawdzenia", "Szkło, gwoździe, dziury"],
    "abandoned_rail": ["Uważaj na czynne tory w pobliżu – teren kolejowy", "Niestabilne dachy i perony"],
    "abandoned_church": ["Spróchniałe stropy, chóry i schody na wieżę", "Szanuj miejsce – to często nadal teren parafii lub cmentarz"],
    "abandoned_palace": ["Zawalone stropy i piwnice – nie wchodź na piętra", "Często prywatny właściciel lub dozór"],
    "abandoned_military": ["Rozległy teren – studzienki, kanały, zbrojenia, piwnice",
                           "Część terenów należy nadal do wojska lub AMW – sprawdź, czy wstęp jest dozwolony"],
    "ruins": ["Luźne cegły i kamienie – uważaj na spadające elementy"],
    "bunkers": ["Ciemno, wilgoć, studzienki – zabierz mocne światło", "Zimą mogą tam zimować nietoperze (ochrona)"],
    "forts": ["Podziemne korytarze – nie chodź sam, weź światło"],
    "mines": ["Ryzyko zawalenia i gazów – nie wchodź do nieczynnych sztolni bez przewodnika"],
    "cooling_tower": ["Zakład przemysłowy – ochrona, teren zamknięty"],
    "cranes": ["Teren portowy / przemysłowy – ochrona, wysokość"],
    "quarry": ["Strome ściany i osuwiska", "Czynny kamieniołom = maszyny i odstrzały"],
    "flooded_quarry": ["Głęboka, zimna woda i strome brzegi – nie skacz do wody"],
    "skyscraper": ["Wejście na dach tylko za zgodą zarządcy budynku"],
    "parking_ms": ["Ochrona parkingu może przegonić – wieczorem najlepiej zapytać"],
    "tunnel": ["Ciemno – zabierz światło; w tunelach kolejowych uważaj na pociągi"],
    "bridge": ["Nie wchodź na konstrukcję – ruch i wysokość"],
    "cave": ["Śliskie skały, ciemno; zimą jaskinie bywają zamknięte (nietoperze)"],
    "rocks": ["Krawędzie i osuwiska – uważaj ze sprzętem"],
    "waterfall": ["Śliskie kamienie"],
    "subway": ["Na komercyjne zdjęcia w metrze potrzebna zgoda Metra Warszawskiego"],
}
