#!/usr/bin/env python3
"""Verzamelt architectuur van de laatste 100 jaar in België -> data/buildings.json
Bronnen: Wikidata, OpenStreetMap (Overpass) en je eigen links.csv (VAi, ArchDaily, Divisare, ...).
Gebruik: python3 build.py [--no-osm]"""
import csv, datetime, difflib, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

UA = "bouwkaart/0.3 (persoonlijk project; vul hier je e-mail in)"
PUB, SOC = "Landschap & publieke ruimte", "Sociale woningbouw"
CUT = 2006                                    # 'hedendaags' = gebouwd vanaf dit jaar
MIN_YEAR = datetime.date.today().year - 100   # oudere gebouwen vallen af
THEME = re.compile(r"sociale? (woning|woon|huisvest|bouw)|sociaal (wonen|woning)|huisvestingsmaatschappij|woonmaatschappij|"
                   r"volkswoning|social housing|logements? sociaux?", re.I)
WD = """SELECT ?b ?bLabel ?coord ?styleLabel ?archLabel ?year ?article WHERE {
  ?b wdt:P17 wd:Q31; wdt:P625 ?coord. %s
  OPTIONAL { ?b wdt:P149 ?style. } OPTIONAL { ?b wdt:P84 ?arch. }
  OPTIONAL { ?b wdt:P571 ?inc. BIND(YEAR(?inc) AS ?year) }
  OPTIONAL { ?article schema:about ?b; schema:isPartOf <https://nl.wikipedia.org/>. }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "nl,en,fr". }
} LIMIT 8000"""
WD_QUERIES = [
    ("?b wdt:P149 ?s0; wdt:P571 ?i0. FILTER(YEAR(?i0) >= %d)" % MIN_YEAR, ""),       # met stijl
    ("?b wdt:P84 ?a0; wdt:P571 ?i0. FILTER(YEAR(?i0) >= %d)" % MIN_YEAR, ""),        # met architect
    ("?b wdt:P571 ?i0. FILTER(YEAR(?i0) >= %d) ?b wdt:P31/wdt:P279* wd:Q811979." % CUT, ""),  # recente bouwwerken
    ("VALUES ?cls { wd:Q22698 wd:Q174782 wd:Q1107656 } ?b wdt:P31/wdt:P279* ?cls. "
     "?b wdt:P571 ?i0. FILTER(YEAR(?i0) >= %d)" % MIN_YEAR, PUB),                     # parken, pleinen, tuinen
]
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]
Y100 = "^(19(2[6-9]|[3-9][0-9])|20[0-2][0-9])"   # start_date van 1926 tot 2029
Y20 = "^20(0[6-9]|[12][0-9])"                    # vanaf 2006
OSM_QUERIES = [
    'nwr["architect"]["name"]["start_date"~"%s"](area.a);' % Y100,
    'nwr["name"]["start_date"~"%s"][~"^(building|leisure|tourism)$"~"."](area.a);' % Y20,
    'nwr["name"]["start_date"~"%s"]["amenity"~"^(library|theatre|arts_centre|townhall|school|university|community_centre|social_facility)$"](area.a);' % Y20,
    'nwr["name"]["start_date"~"%s"]["leisure"~"^(park|garden|playground)$"](area.a);nwr["name"]["start_date"~"%s"]["place"="square"](area.a);' % (Y100, Y100),
    'nwr["name"]["start_date"~"%s"][~"^(operator|owner)$"~"huisvestingsmaatschappij|woonmaatschappij|sociale woning|sociale huisvesting|social housing|woonhaven|woonpunt|volkshaard|gentse haard|providentia|dewaco|thuispunt|samenhuizing|volkswoning|logement social|slrb|sisp",i](area.a);' % Y100,
]

def category(y):
    if y is None: return "Onbekend"
    return "Interbellum" if y <= 1945 else "Naoorlogs" if y <= 1975 else "Laatmodern" if y < CUT else "Hedendaags"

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
    th = thema or (SOC if THEME.search(f"{name} {style}") else "")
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
        n0 = len(res)
        for e in overpass(q):
            key = (e["type"], e["id"]); t = e.get("tags", {}); c = e.get("center") or e
            if key in seen or "lat" not in c or "name" not in t: continue
            seen.add(key)
            m = re.match(r"(\d{4})", t.get("start_date", ""))
            pub = t.get("leisure") in ("park", "garden", "playground") or t.get("place") == "square"
            soc = THEME.search(" ".join(t.get(k, "") for k in ("name", "operator", "owner", "description"))) or qi == 4
            r = rec("osm%s%s" % (e["type"][0], e["id"]), t["name"], c["lat"], c["lon"], int(m[1]) if m else None,
                    t.get("building:architecture") or ("Publieke ruimte" if pub else ""), t.get("architect", ""), "OpenStreetMap",
                    [dict(label="OpenStreetMap", url="https://www.openstreetmap.org/%s/%s" % (e["type"], e["id"]))],
                    SOC if soc else (PUB if pub else ""))
            r["wikidata"] = t.get("wikidata")
            wp = t.get("wikipedia", "")
            if re.match(r"^[a-z-]+:.+", wp):
                r["links"].insert(0, dict(label="Wikipedia (%s)" % wp.split(":")[0], url="https://%s.wikipedia.org/wiki/%s" % (wp.split(":")[0], urllib.parse.quote(wp.split(":", 1)[1].replace(" ", "_")))))
            site = t.get("website") or t.get("contact:website") or t.get("url") or ""
            if site.startswith("http"): r["links"].append(dict(label="Website", url=site))
            res.append(r)
        print("OSM vraag %d: %d nieuwe items" % (qi + 1, len(res) - n0))
    return res

def wp_links(qids):
    """Wikidata-id -> ('Wikipedia (nl)', url), via de Wikidata-API (voorkeur nl, dan en, dan fr)."""
    out, q = {}, sorted(qids)
    for i in range(0, len(q), 50):
        url = ("https://www.wikidata.org/w/api.php?action=wbgetentities&props=sitelinks&format=json&sitefilter="
               + urllib.parse.quote("nlwiki|enwiki|frwiki") + "&ids=" + urllib.parse.quote("|".join(q[i:i + 50])))
        try: ents = fetch(url, tries=2).get("entities", {})
        except Exception as e: print("  Wikipedia-opzoeking mislukt:", str(e)[:60]); continue
        for k, v in ents.items():
            for lang in ("nl", "en", "fr"):
                s = v.get("sitelinks", {}).get(lang + "wiki")
                if s:
                    out[k] = ("Wikipedia (%s)" % lang, "https://%s.wikipedia.org/wiki/%s" % (lang, urllib.parse.quote(s["title"].replace(" ", "_"))))
                    break
        time.sleep(0.3)
    return out

def wiki_match(name):
    """Zoekt een Wikipedia-pagina met (bijna) dezelfde titel; anders None."""
    norm = lambda s: re.sub(r"\W+", " ", s.lower()).strip()
    for cand in [name] + name.split(" - "):
        try: r = fetch("https://nl.wikipedia.org/w/api.php?action=opensearch&limit=3&format=json&search=" + urllib.parse.quote(cand.strip()), tries=1)
        except Exception: continue
        for t, u in zip(r[1], r[3]):
            if difflib.SequenceMatcher(None, norm(t), norm(cand)).ratio() >= 0.85: return u
        time.sleep(0.2)
    return None

def geocode(row, cache):
    """Zoekt lat/lon via Nominatim (OSM), met cache in data/geocache.json. Controleer de resultaten!"""
    plaats, name = row.get("plaats", "").strip(), row["name"].strip()
    cands = ([plaats] if re.search(r"\d", plaats) else []) + [", ".join(x for x in (name, plaats) if x), plaats]
    for q in [c for c in cands if c]:
        q = q + ", België"
        if q not in cache:
            try:
                res = fetch("https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=be&q=" + urllib.parse.quote(q), tries=2)
                cache[q] = [float(res[0]["lat"]), float(res[0]["lon"])] if res else None
            except Exception as e:
                print("  geocode mislukt:", q, str(e)[:60]); continue
            time.sleep(1.1)   # max 1 verzoek per seconde
        if cache[q]: return cache[q]
    print("  geen locatie gevonden voor:", name); return None

def own_links(cache, path="links.csv"):
    """Kolommen: name,plaats,lat,lon,category,style,architect,year,thema,source,url (lat/lon leeg = automatisch zoeken; wikipedia = optionele link naar een Wikipedia-pagina)."""
    if not Path(path).exists(): return []
    res = []
    for i, r in enumerate(csv.DictReader(open(path, encoding="utf-8"))):
        if not r.get("name") or r["name"].startswith("Voorbeeld"): continue
        try: lat, lon = float(r["lat"]), float(r["lon"])
        except (ValueError, KeyError, TypeError):
            g = geocode(r, cache)
            if not g: continue
            lat, lon = g
        y = int(r["year"]) if (r.get("year") or "").isdigit() else None
        s = r.get("source") or "Eigen lijst"
        b = rec("link%d" % i, r["name"], lat, lon, y, r.get("style", ""), r.get("architect", ""), s,
                [dict(label=s, url=r["url"])] if r.get("url") else [], r.get("thema", ""), r.get("category") or None)
        if (r.get("wikipedia") or "").startswith("http"): b["links"].insert(0, dict(label="Wikipedia", url=r["wikipedia"]))
        elif not r.get("url"):
            u = wiki_match(r["name"])
            if u: b["links"].insert(0, dict(label="Wikipedia", url=u))
        b["own"] = True; res.append(b)
    return res

def dedupe(items):
    seen, out = set(), []
    for b in sorted(items, key=lambda b: not b.get("own")):       # eigen rijen winnen bij dubbels
        k = (b["name"].lower(), round(b["lat"], 3), round(b["lon"], 3))
        if k not in seen: seen.add(k); out.append(b)
    return out

def keep(b):
    y = b["year"]
    return (y is None and b.get("own")) or (y is not None and y >= MIN_YEAR)

def main():
    Path("data").mkdir(exist_ok=True)
    gc = Path("data/geocache.json"); cache = json.load(open(gc, encoding="utf-8")) if gc.exists() else {}
    wd = wikidata(); data = list(wd.values()); extern = len(data)
    if "--no-osm" not in sys.argv:
        o = osm()
        for x in o: x["qid"] = x.pop("wikidata", None)
        o = [x for x in o if x["qid"] not in wd]; data += o; extern += len(o)
    if extern == 0: sys.exit("Geen externe data opgehaald; het bestaande bestand blijft behouden.")
    for q, x in wd.items(): x["qid"] = q
    data += own_links(cache)
    json.dump(cache, open(gc, "w", encoding="utf-8"), ensure_ascii=False)
    data = [b for b in dedupe(data) if keep(b)]
    todo = {b["qid"] for b in data if b.get("qid") and not any(l["label"].startswith("Wikipedia") for l in b["links"])}
    wl = wp_links(todo); print("Wikipedia-links gevonden voor", len(wl), "van", len(todo), "items")
    for b in data:
        q = b.get("qid")
        if q and q in wl: b["links"].insert(0, dict(label=wl[q][0], url=wl[q][1]))
        if q and not any(l["label"] == "Wikidata" for l in b["links"]):
            b["links"].append(dict(label="Wikidata", url="https://www.wikidata.org/wiki/" + q))
        b.pop("own", None); b.pop("qid", None)
    json.dump(data, open("data/buildings.json", "w", encoding="utf-8"), ensure_ascii=False)
    n = lambda f: sum(1 for b in data if f(b))
    print(len(data), "gebouwen vanaf", MIN_YEAR, ";", n(lambda b: b["year"] and b["year"] >= datetime.date.today().year - 20), "van de laatste 20 jaar;",
          n(lambda b: b["thema"] == SOC), "sociale woningbouw;", n(lambda b: b["thema"] == PUB), "landschap/publieke ruimte")

if __name__ == "__main__":
    main()
