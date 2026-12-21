#!/usr/bin/env python3
"""Vult lat/lon aan in links.csv via Nominatim (OSM), op basis van name + plaats. Controleer de resultaten zelf!"""
import csv, json, time, urllib.parse, urllib.request
UA = "bouwkaart/0.2 (persoonlijk project; vul hier je e-mail in)"
rd = csv.DictReader(open("links.csv", encoding="utf-8")); fields = rd.fieldnames; rows = list(rd)
for r in rows:
    if r.get("lat") and r.get("lon"): continue
    q = ", ".join(x for x in (r["name"], r.get("plaats", ""), "België") if x)
    url = "https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=be&q=" + urllib.parse.quote(q)
    res = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30))
    if res: r["lat"], r["lon"] = res[0]["lat"], res[0]["lon"]
    print(("OK   " if res else "NIETS"), q, "->", res[0]["display_name"] if res else "")
    time.sleep(1.1)  # max 1 verzoek per seconde
w = csv.DictWriter(open("links.csv", "w", encoding="utf-8", newline=""), fieldnames=fields); w.writeheader(); w.writerows(rows)
