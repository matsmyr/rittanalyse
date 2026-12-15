"""Deler rådata for et stort område (hele Norge) i blokker som finn_klatringer.py kan regne hver for seg.

Hele Norge får ikke plass i minnet på én gang. Hver blokk har en kjerne på 80 x 80 km og en
buffer på 35 km rundt, så klatringer som starter i kjernen, kommer med i sin helhet (den lengste
klatringen i Innlandet er 32 km). finn_klatringer.py beholder bare klatringer som starter i kjernen,
så hver klatring kommer med én gang.

Bruk:  python3 del_blokker.py ~/segdata/norge
       for b in ~/segdata/norge/blokker/*/; do python3 finn_klatringer.py --data $b; done
       python3 lag_ruter.py ~/segdata/norge/blokker/*/klatringer.json ../data
"""
import json, math, os, sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from pyproj import Transformer

KJERNE_M = 80_000
BUFFER_M = 35_000


def blokker_for(x0, y0, x1, y1):
    """Blokkene (i, j) der bufferen overlapper boksen."""
    return [(i, j)
            for i in range(math.floor((x0 - BUFFER_M) / KJERNE_M), math.floor((x1 + BUFFER_M) / KJERNE_M) + 1)
            for j in range(math.floor((y0 - BUFFER_M) / KJERNE_M), math.floor((y1 + BUFFER_M) / KJERNE_M) + 1)]


def ende_xy(wkt):
    inn = wkt[wkt.index("(") + 1: wkt.rindex(")")]
    pts = inn.split(",")
    a, b = pts[0].split(), pts[-1].split()
    return float(a[0]), float(a[1]), float(b[0]), float(b[1])


def main():
    data = Path(sys.argv[1]).expanduser()
    ut = data / "blokker"
    ut.mkdir(exist_ok=True)
    filer, vlid_blokk = {}, defaultdict(set)

    def skriv(b, navn, linje):
        k = (b, navn)
        if k not in filer:
            d = ut / f"{b[0]}_{b[1]}"
            d.mkdir(exist_ok=True)
            filer[k] = open(d / navn, "w")
        filer[k].write(linje)

    print("Veinett ...")
    for n, linje in enumerate(open(data / "veglenker.jsonl")):
        o = json.loads(linje)
        xa, ya, xb, yb = ende_xy(o["geometri"]["wkt"])
        for b in blokker_for(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)):
            skriv(b, "veglenker.jsonl", linje)
            vlid_blokk[o["veglenkesekvensid"]].add(b)
        if n % 200_000 == 0:
            print(f"  {n}", end="\r")
    print("Vegdekke ...")
    for linje in open(data / "vegdekke.jsonl"):
        o = json.loads(linje)
        bs = set()
        for s in o.get("lokasjon", {}).get("stedfestinger", []):
            bs |= vlid_blokk.get(s.get("veglenkesekvensid"), set())
        for b in bs:
            skriv(b, "vegdekke.jsonl", linje)
    for f in filer.values():
        f.close()
    blokker = sorted({b for b, _ in filer})
    for b in blokker:  # tom vegdekke-fil der det ikke finnes dekke
        (ut / f"{b[0]}_{b[1]}" / "vegdekke.jsonl").touch()

    print("OpenStreetMap ...")
    til_utm = Transformer.from_crs(4326, 25833, always_xy=True)
    osm = defaultdict(list)
    for f in sorted((data / "osm").glob("*.json")):
        veier = json.loads(f.read_text())
        if not veier:
            continue
        lon = np.array([w["g"][0][0] for w in veier]); lat = np.array([w["g"][0][1] for w in veier])
        xs, ys = til_utm.transform(lon, lat)
        for w, x, y in zip(veier, xs, ys):
            for b in blokker_for(x, y, x, y):
                osm[b].append(w)
    omr = json.loads((data / "omrade.json").read_text())
    for b in blokker:
        d = ut / f"{b[0]}_{b[1]}"
        (d / "osm").mkdir(exist_ok=True)
        (d / "osm" / "000.json").write_text(json.dumps(osm.get(b, []), separators=(",", ":")))
        if not (d / "dtm10").exists():
            os.symlink(data / "dtm10", d / "dtm10")
        x0, y0 = b[0] * KJERNE_M, b[1] * KJERNE_M
        (d / "omrade.json").write_text(json.dumps({
            "del_av": omr.get("fylke"), "kjerne_utm33": [x0, y0, x0 + KJERNE_M, y0 + KJERNE_M],
            "bbox_utm33": [x0 - BUFFER_M, y0 - BUFFER_M, x0 + KJERNE_M + BUFFER_M, y0 + KJERNE_M + BUFFER_M]}))
    print(f"{len(blokker)} blokker i {ut}")


if __name__ == "__main__":
    main()
