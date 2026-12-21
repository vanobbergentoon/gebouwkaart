# Bouwkaart België

1. `python3 build.py` – Wikidata (gebouwen met stijl + alle projecten ≥ 2006 met architect), OpenStreetMap (objecten met `architect`-tag) en `links.csv` → `data/buildings.json`.
   Opties: `--no-osm`, `--inventaris` (Inventaris Onroerend Erfgoed, ongetest: controleer de afgedrukte attribuutnamen).
2. `python3 -m http.server 8000` en open http://localhost:8000
3. Eigen projecten (VAi-gebouwendatabank, ArchDaily, Divisare…): rij toevoegen in `links.csv` (naam, plaats, architect, jaar, thema, bron, URL).
   Lat/lon leeg laten en `python3 geocode.py` draaien (Nominatim, controleer de resultaten).
   Thema `Sociale woningbouw` zet je zelf in `links.csv`; voor Wikidata/OSM wordt het geraden op trefwoorden in de naam (onvolledig).

Categorieën: Klassiek (≤1945), Modern (1946–2005), Hedendaags (≥2006). Pas `CUT` in build.py aan.
Kaart © OpenStreetMap-bijdragers. Wikidata CC0. Respecteer de voorwaarden van elke bron; er worden geen teksten of foto's gekopieerd.
