#!/usr/bin/env python3
"""Verzamelt gebouwen in België -> data/buildings.json
Bronnen: Wikidata (stijl- en recente projecten), OpenStreetMap/Overpass (architect-tag), links.csv (VAi, ArchDaily, Divisare...),
optioneel Inventaris Onroerend Erfgoed (--inventaris).
Gebruik: python3 build.py [--no-osm] [--inventaris]"""
import csv, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

UA = "bouwkaart/0.2 (persoonlijk project; vul hier je e-mail in)"
PUB = "Landschap & publieke ruimte"
CUT = 2006  # 'hedendaags' = gebouwd vanaf dit jaar (~20 jaar)
THEME = re.compile(r"sociale? (woning|woon|huisvest)|sociaal wonen|huisvestingsmaatschappij|woonmaatschappij|social housing|logements? sociaux?", re.I)
WD = """SELECT ?b ?bLabel ?coord ?styleLabel ?archLabel ?year ?article WHERE {
  ?b wdt:P17 wd:Q31; wdt:P625 ?coord. %s
  OPTIONAL { ?b wdt:P149 ?style. } OPTIONAL { ?b wdt:P84 ?arch. }
  OPTIONAL { ?b wdt:P571 ?inc. BIND(YEAR(?inc) AS ?year) }
  OPTIONAL { ?article schema:about ?b; schema:isPartOf <https://nl.wikipedia.org/>. }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "nl,en,fr". }
} LIMIT 8000"""
SOC = "Sociale woningbouw"
WD_QUERIES = [
    ("?b wdt:P149 ?s0.", ""),                                                            # met bekende stijl
    ("?b wdt:P84 ?a0; wdt:P571 ?i0. FILTER(YEAR(?i0) >= %d)" % CUT, ""),                 # recent + architect
    ("?b wdt:P571 ?i0. FILTER(YEAR(?i0) >= %d) ?b wdt:P31/wdt:P279* wd:Q811979." % CUT, ""),  # recente bouwwerken
    ("VALUES ?cls { wd:Q22698 wd:Q174782 wd:Q1107656 } ?b wdt:P31/wdt:P279* ?cls. "
     "{ ?b wdt:P84 ?a0. } UNION { ?b wdt:P571 ?i0. FILTER(YEAR(?i0) >= 1990) }", PUB),  # parken, pleinen, tuinen
]

def category(y):
    return "Onbekend" if y is None else "Klassiek" if y <= 1945 else "Modern" if y < CUT else "Hedendaags"

def fetch(url, data=None, tries=3):
    err = None
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
            return json.load(urllib.request.urlopen(req, timeout=300))
        except Exception as e:
            err = e; time.sleep(5 * (k + 1))
    raise err

def rec(id, name, lat, lon, year, style="", architect="", source="", links=(), thema="", cat=None):
    th = thema or ("Sociale woningbouw" if THEME.search(f"{name} {style}") else "")
    return dict(id=id, name=name, lat=lat, lon=lon, year=year, style=style or "Onbekend", architect=architect,
                category=cat or category(year), thema=th, source=source, links=list(links))

def wikidata():
    out = {}
    for flt, thema in WD_QUERIES:
        try:
            rows = fetch("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(WD % flt))["results"]["bindings"]
        except Exception as e:
            print("Wikidata-vraag mislukt:", e); continue
        n0 = len(out)
        for r in rows:
            v = lambda k: r.get(k, {}).get("value")
            m = re.match(r"Point\(([-\d.]+) ([-\d.]+)\)", v("coord") or "")
            name = v("bLabel") or ""
            if not m or re.fullmatch(r"Q\d+", name): continue
            q = v("b").rsplit("/", 1)[-1]
            b = out.setdefault(q, dict(name=name, lon=float(m[1]), lat=float(m[2]), st=set(), ar=set(), year=None, thema="",
                               links=[dict(label="Wikidata", url="https://www.wikidata.org/wiki/" + q)]))
            if thema: b["thema"] = thema
            if v("styleLabel"): b["st"].add(v("styleLabel"))
            if v("archLabel"): b["ar"].add(v("archLabel"))
            if v("year"): b["year"] = int(v("year"))
            if v("article") and not any(l["label"] == "Wikipedia" for l in b["links"]):
                b["links"].append(dict(label="Wikipedia", url=v("article")))
        print("Wikidata: %d nieuwe items" % (len(out) - n0))
    return {q: rec(q, b["name"], b["lat"], b["lon"], b["year"], ", ".join(sorted(b["st"])) or ("Publieke ruimte" if b["thema"] else ""),
                   ", ".join(sorted(b["ar"])), "Wikidata", b["links"], b["thema"]) for q, b in out.items()}

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]
YEAR = "^20(0[6-9]|[12][0-9])"
OSM_QUERIES = [
    'nwr["architect"]["name"](area.a);',
    'nwr["name"]["start_date"~"%s"][~"^(building|leisure|tourism)$"~"."](area.a);' % YEAR,
    'nwr["name"]["start_date"~"%s"]["amenity"~"^(library|theatre|arts_centre|townhall|school|university|community_centre|social_facility)$"](area.a);' % YEAR,
    'nwr["name"]["leisure"~"^(park|garden|playground)$"]["start_date"](area.a);nwr["name"]["leisure"~"^(park|garden|playground)$"]["architect"](area.a);',
    'nwr["name"]["place"="square"]["start_date"](area.a);nwr["name"]["place"="square"]["architect"](area.a);',
    'nwr["name"][~"^(operator|owner)$"~"huisvestingsmaatschappij|woonmaatschappij|sociale woning|social housing|woonhaven|woonpunt",i](area.a);',
]

def overpass(q):
    full = '[out:json][timeout:180];area["ISO3166-1"="BE"]->.a;(' + q + ');out center tags;'
    for url in OVERPASS:
        try:
            return fetch(url, urllib.parse.urlencode({"data": full}).encode(), tries=2)["elements"]
        except Exception as e:
            print("  Overpass mislukt op", url, "->", str(e)[:80])
    return []

def osm():
    res, seen = [], set()
    for qi, q in enumerate(OSM_QUERIES):
        els = overpass(q); n0 = len(res)
        for e in els:
            key = (e["type"], e["id"])
            t = e.get("tags", {}); c = e.get("center") or e
            if key in seen or "lat" not in c or "name" not in t: continue
            seen.add(key)
            m = re.match(r"(\d{4})", t.get("start_date", ""))
            pub = t.get("leisure") in ("park", "garden", "playground") or t.get("place") == "square" or t.get("highway") == "pedestrian"
            soc = THEME.search(" ".join(t.get(k, "") for k in ("name", "operator", "owner", "description"))) or qi == 5
            r = rec("osm%s%s" % (e["type"][0], e["id"]), t["name"], c["lat"], c["lon"], int(m[1]) if m else None,
                    t.get("building:architecture") or ("Publieke ruimte" if pub else ""), t.get("architect", ""), "OpenStreetMap",
                    [dict(label="OpenStreetMap", url="https://www.openstreetmap.org/%s/%s" % (e["type"], e["id"]))],
                    SOC if soc else (PUB if pub else ""))
            r["wikidata"] = t.get("wikidata")
            res.append(r)
        print("OSM vraag %d: %d nieuwe items" % (qi + 1, len(res) - n0))
    return res

def inventaris(limit=5000):
    """Ongetest: attribuutnamen van de laag worden bij de eerste run afgedrukt; pas 'naam' en 'uri' hieronder aan."""
    url = ("https://www.mercator.vlaanderen.be/raadpleegdienstenmercatorpubliek/ows?service=WFS&version=2.0.0&request=GetFeature"
           "&typeNames=lu:lu_wet_erfgobj_pub&outputFormat=application/json&srsName=EPSG:4326&count=%d" % limit)
    feats = fetch(url)["features"]
    if feats: print("Inventaris-eigenschappen:", sorted(feats[0]["properties"]))
    def pts(g):
        return [g] if isinstance(g[0], (int, float)) else [p for x in g for p in pts(x)]
    res = []
    for i, f in enumerate(feats):
        p = f["properties"]; P = pts(f["geometry"]["coordinates"])
        a, b = sum(x[0] for x in P) / len(P), sum(x[1] for x in P) / len(P)
        lon, lat = (b, a) if (49 < a < 52 and not 49 < b < 52) else (a, b)
        name = next((p[k] for k in ("naam", "NAAM", "titel", "TITEL", "benaming") if p.get(k)), None)
        uri = next((p[k] for k in ("uri", "URI", "url") if p.get(k)), None)
        if name: res.append(rec("inv%d" % i, name, lat, lon, None, "Erfgoed", "", "Inventaris Onroerend Erfgoed",
                                [dict(label="Inventaris", url=uri)] if uri else []))
    return res

def own_links(path="links.csv"):
    """Kolommen: name,plaats,lat,lon,category,style,architect,year,thema,source,url (geen gekopieerde teksten/foto's)."""
    if not Path(path).exists(): return []
    res = []
    for i, r in enumerate(csv.DictReader(open(path, encoding="utf-8"))):
        try: lat, lon = float(r["lat"]), float(r["lon"])
        except (ValueError, KeyError, TypeError): continue
        y = int(r["year"]) if (r.get("year") or "").isdigit() else None
        s = r.get("source") or "Eigen lijst"
        res.append(rec("link%d" % i, r["name"], lat, lon, y, r.get("style", ""), r.get("architect", ""), s,
                       [dict(label=s, url=r["url"])] if r.get("url") else [], r.get("thema", ""), r.get("category") or None))
    return res

def dedupe(items):
    seen, out = set(), []
    for b in items:
        k = (b["name"].lower(), round(b["lat"], 3), round(b["lon"], 3))
        if k not in seen: seen.add(k); out.append(b)
    return out

if __name__ == "__main__":
    wd = wikidata(); data = list(wd.values()); extern = len(data)
    if "--no-osm" not in sys.argv:
        o = [x for x in osm() if x.pop("wikidata", None) not in wd]; data += o; extern += len(o)
    if "--inventaris" in sys.argv: data += inventaris(); extern += 1
    if extern == 0: sys.exit("Geen externe data opgehaald; het bestaande bestand blijft behouden.")
    data = dedupe(data + own_links())
    Path("data").mkdir(exist_ok=True)
    json.dump(data, open("data/buildings.json", "w", encoding="utf-8"), ensure_ascii=False)
    n = lambda f: sum(1 for b in data if f(b))
    print(len(data), "gebouwen;", n(lambda b: b["category"] == "Hedendaags"), "hedendaags;",
          n(lambda b: b["thema"] == SOC), "sociale woningbouw;", n(lambda b: b["thema"] == PUB), "landschap/publieke ruimte")
