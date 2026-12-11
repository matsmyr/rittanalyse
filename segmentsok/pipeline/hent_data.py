"""Henter rådata for ett område til Segmentsøk.

Kjøres én gang per område. Lagrer i en mappe utenfor repoet (standard ~/segdata),
fordi rådataene er store. Ingen brukerdata er involvert.

Kilder:
  - Veinett og vegdekke: NVDB Les API v4, Statens vegvesen (NLOD)
  - Terrenghøyde: Kartverket, nasjonal høydemodell DTM (CC BY 4.0), hentet som 10 m rutenett via WCS
  - Underlag der NVDB mangler det: OpenStreetMap via Overpass API (ODbL)

Bruk:  python3 hent_data.py [--ut ~/segdata/kongsvinger]
"""
import argparse, json, math, os, time
from pathlib import Path

import requests
from pyproj import Transformer

# Kongsvinger sentrum og radius for piloten
SENTRUM_LATLON = (60.1909, 11.9985)
RADIUS_M = 50_000

NVDB = "https://nvdbapiles.atlas.vegvesen.no"
WCS = "https://wcs.geonorge.no/skwms1/wcs.hoyde-dtm-nhm-25833"
OVERPASS = "https://overpass-api.de/api/interpreter"
HODER = {"X-Client": "utholden-segmentsok", "Accept": "application/json"}
FLIS_M = 10_000      # høydefliser på 10 x 10 km
OPPLOSNING_M = 10    # 10 m rutenett (DTM10-nivå)


def sentrum_utm():
    t = Transformer.from_crs(4326, 25833, always_xy=True)
    x, y = t.transform(SENTRUM_LATLON[1], SENTRUM_LATLON[0])
    return x, y


def hent_sider(url, params, fil):
    """Henter alle sider fra NVDB og lagrer som JSON-linjer."""
    if fil.exists():
        print(f"  finnes alt: {fil.name}")
        return
    tmp = fil.with_suffix(".tmp")
    n = 0
    with open(tmp, "w") as f:
        neste = (url, params)
        while neste:
            u, p = neste
            for forsok in range(5):
                try:
                    r = requests.get(u, params=p, headers=HODER, timeout=120)
                    r.raise_for_status()
                    break
                except requests.RequestException as e:
                    print(f"  feil ({e}), prøver igjen")
                    time.sleep(2 ** forsok)
            else:
                raise SystemExit("Ga opp mot NVDB")
            d = r.json()
            for o in d["objekter"]:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
            n += len(d["objekter"])
            md = d.get("metadata", {})
            neste = (md["neste"]["href"], None) if md.get("returnert") and md.get("neste") else None
            print(f"  {n} objekter", end="\r")
    tmp.rename(fil)
    print(f"  {n} objekter -> {fil.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ut", default=os.path.expanduser("~/segdata/kongsvinger"))
    a = ap.parse_args()
    ut = Path(a.ut)
    ut.mkdir(parents=True, exist_ok=True)

    cx, cy = sentrum_utm()
    xmin, ymin = math.floor((cx - RADIUS_M) / FLIS_M) * FLIS_M, math.floor((cy - RADIUS_M) / FLIS_M) * FLIS_M
    xmax, ymax = math.ceil((cx + RADIUS_M) / FLIS_M) * FLIS_M, math.ceil((cy + RADIUS_M) / FLIS_M) * FLIS_M
    (ut / "omrade.json").write_text(json.dumps({
        "sentrum_latlon": SENTRUM_LATLON, "sentrum_utm33": [cx, cy], "radius_m": RADIUS_M,
        "bbox_utm33": [xmin, ymin, xmax, ymax]}, indent=1))
    kart = f"{xmin},{ymin},{xmax},{ymax}"

    print("1/4 Veinett fra NVDB (kjørbare veier, alle vegkategorier)")
    hent_sider(f"{NVDB}/vegnett/api/v4/veglenkesekvenser/segmentert",
               {"kartutsnitt": kart, "srid": 5973, "antall": 1000, "trafikantgruppe": "K",
                "typeveg": "enkelBilveg,kanalisertVeg"},
               ut / "veglenker.jsonl")

    print("2/4 Vegdekke (objekttype 241) fra NVDB")
    hent_sider(f"{NVDB}/vegobjekter/api/v4/vegobjekter/241",
               {"kartutsnitt": kart, "srid": 5973, "antall": 1000, "inkluder": "egenskaper,lokasjon"},
               ut / "vegdekke.jsonl")

    print("3/4 Terrenghøyde fra Kartverket (10 m)")
    dtm = ut / "dtm10"
    dtm.mkdir(exist_ok=True)
    n = FLIS_M // OPPLOSNING_M
    for x in range(xmin, xmax, FLIS_M):
        for y in range(ymin, ymax, FLIS_M):
            # bare fliser som berører sirkelen
            nx, ny = min(max(cx, x), x + FLIS_M), min(max(cy, y), y + FLIS_M)
            if math.hypot(nx - cx, ny - cy) > RADIUS_M:
                continue
            fil = dtm / f"{x}_{y}.tif"
            if fil.exists():
                continue
            p = {"service": "WCS", "version": "1.0.0", "request": "GetCoverage",
                 "coverage": "nhm_dtm_topo_25833", "crs": "EPSG:25833",
                 "bbox": f"{x},{y},{x + FLIS_M},{y + FLIS_M}", "width": n, "height": n, "format": "GeoTIFF"}
            for forsok in range(5):
                try:
                    r = requests.get(WCS, params=p, timeout=180)
                    r.raise_for_status()
                    if r.content[:4] not in (b"II*\x00", b"MM\x00*"):
                        raise requests.RequestException("ikke GeoTIFF")
                    break
                except requests.RequestException as e:
                    print(f"  feil ({e}), prøver igjen")
                    time.sleep(2 ** forsok)
            else:
                raise SystemExit("Ga opp mot Kartverket")
            fil.write_bytes(r.content)
            print(f"  {fil.name}", end="\r")
    print(f"  {len(list(dtm.glob('*.tif')))} høydefliser")

    print("4/4 Veier med underlag fra OpenStreetMap")
    osm = ut / "osm_veier.json"
    if osm.exists():
        print(f"  finnes alt: {osm.name}")
    else:
        t = Transformer.from_crs(25833, 4326, always_xy=True)
        hj = [t.transform(x, y) for x in (xmin, xmax) for y in (ymin, ymax)]
        s_, w_ = min(p[1] for p in hj), min(p[0] for p in hj)
        n_, e_ = max(p[1] for p in hj), max(p[0] for p in hj)
        q = (f'[out:json][timeout:900][maxsize:2000000000];'
             f'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|service|track|'
             f'living_street|road|cycleway|motorway_link|trunk_link|primary_link|secondary_link|tertiary_link)$"]'
             f'({s_},{w_},{n_},{e_});out tags geom;')
        r = requests.post(OVERPASS, data={"data": q}, timeout=1200,
                          headers={"User-Agent": "utholden-segmentsok"})
        r.raise_for_status()
        osm.write_bytes(r.content)
        print(f"  {len(r.json()['elements'])} OSM-veier -> {osm.name}")


if __name__ == "__main__":
    main()
