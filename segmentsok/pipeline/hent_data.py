"""Henter rådata for ett område til Segmentsøk.

Kjøres én gang per område. Lagrer i en mappe utenfor repoet (standard ~/segdata),
fordi rådataene er store. Ingen brukerdata er involvert.

Kilder:
  - Veinett og vegdekke: NVDB Les API v4, Statens vegvesen (NLOD)
  - Terrenghøyde: Kartverket, nasjonal høydemodell DTM (CC BY 4.0), hentet som 10 m rutenett via WCS
  - Underlag der NVDB mangler det: OpenStreetMap via Overture Maps (ODbL), leses fra Amazon S3

Bruk:  python3 hent_data.py [--ut ~/segdata/kongsvinger]
"""
import argparse, io, json, math, os, re, time
from pathlib import Path

import requests
from concurrent.futures import ThreadPoolExecutor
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
OVERTURE = "https://overturemaps-us-west-2.s3.amazonaws.com/"
OVERTURE_UTGAVE = "2026-11-18.0"  # se https://docs.overturemaps.org/release-calendar/
# fylkesnummer fra 2024
FYLKER = ["3", "11", "15", "18", "31", "32", "33", "34", "39", "40", "42", "46", "50", "55", "56"]
OSM_CELLE = 0.25     # OSM hentes bare i ruter (grader) som har vei fra NVDB
OSM_UTEN = {"footway", "path", "cycleway", "steps", "pedestrian", "bridleway", "sidewalk", "crosswalk"}


def sentrum_utm():
    t = Transformer.from_crs(4326, 25833, always_xy=True)
    x, y = t.transform(SENTRUM_LATLON[1], SENTRUM_LATLON[0])
    return x, y


def hent_sider(url, params, fil):
    """Henter alle sider fra NVDB og lagrer som JSON-linjer. Kan fortsette der den slapp."""
    if fil.exists():
        print(f"  finnes alt: {fil.name}")
        return
    tmp, merke = fil.with_suffix(".tmp"), fil.with_suffix(".neste")
    neste, n = (url, params), 0
    if tmp.exists() and merke.exists():  # fortsett etter avbrudd
        neste = (merke.read_text().strip(), None)
        n = sum(1 for _ in open(tmp))
        print(f"  fortsetter etter {n} objekter")
    elif tmp.exists():
        tmp.unlink()
    with open(tmp, "a") as f:
        while neste:
            u, p = neste
            for forsok in range(8):
                try:
                    r = requests.get(u, params=p, headers=HODER, timeout=120)
                    r.raise_for_status()
                    d = r.json()
                    break
                except (requests.RequestException, ValueError) as e:
                    print(f"  feil ({str(e)[:80]}), prøver igjen")
                    time.sleep(min(60, 2 ** forsok))
            else:
                raise SystemExit("Ga opp mot NVDB. Kjør på nytt for å fortsette.")
            for o in d["objekter"]:
                f.write(json.dumps(o, ensure_ascii=False) + "\n")
            f.flush()
            n += len(d["objekter"])
            md = d.get("metadata", {})
            neste = (md["neste"]["href"], None) if md.get("returnert") and md.get("neste") else None
            if neste:
                merke.write_text(neste[0])
            print(f"  {n} objekter", end="\r")
    tmp.rename(fil)
    merke.unlink(missing_ok=True)
    print(f"  {n} objekter -> {fil.name}")


def flis_fra_veier(fil):
    """10 x 10 km-fliser som har minst ett veipunkt."""
    fliser = set()
    for linje in open(fil):
        wkt = json.loads(linje)["geometri"]["wkt"]
        for p in wkt[wkt.index("(") + 1: wkt.rindex(")")].split(","):
            x, y = p.split()[:2]
            fliser.add((int(float(x) // FLIS_M) * FLIS_M, int(float(y) // FLIS_M) * FLIS_M))
    return fliser


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ut", default=None)
    ap.add_argument("--fylke", default=None, help="fylkesnummer, f.eks. 34 for Innlandet, eller flere med komma: 3,32")
    ap.add_argument("--norge", action="store_true", help="hele Norge (alle fylker samlet, så veier over fylkesgrensene henger sammen)")
    a = ap.parse_args()
    if a.norge:
        a.fylke = ",".join(FYLKER)
        a.ut = a.ut or os.path.expanduser("~/segdata/norge")
    ut = Path(a.ut or os.path.expanduser("~/segdata/" + ("fylke" + a.fylke.replace(",", "_") if a.fylke else "kongsvinger")))
    ut.mkdir(parents=True, exist_ok=True)

    if a.fylke:
        utvalg = {"fylke": a.fylke}
        omr = {"fylke": a.fylke}
    else:
        cx, cy = sentrum_utm()
        xmin, ymin = math.floor((cx - RADIUS_M) / FLIS_M) * FLIS_M, math.floor((cy - RADIUS_M) / FLIS_M) * FLIS_M
        xmax, ymax = math.ceil((cx + RADIUS_M) / FLIS_M) * FLIS_M, math.ceil((cy + RADIUS_M) / FLIS_M) * FLIS_M
        utvalg = {"kartutsnitt": f"{xmin},{ymin},{xmax},{ymax}"}
        omr = {"sentrum_latlon": SENTRUM_LATLON, "sentrum_utm33": [cx, cy], "radius_m": RADIUS_M}

    print("1/4 Veinett fra NVDB (kjørbare veier, alle vegkategorier)")
    hent_sider(f"{NVDB}/vegnett/api/v4/veglenkesekvenser/segmentert",
               {**utvalg, "srid": 5973, "antall": 1000, "trafikantgruppe": "K",
                "typeveg": "enkelBilveg,kanalisertVeg"},
               ut / "veglenker.jsonl")

    print("2/4 Vegdekke (objekttype 241) fra NVDB")
    hent_sider(f"{NVDB}/vegobjekter/api/v4/vegobjekter/241",
               {**utvalg, "srid": 5973, "antall": 1000, "inkluder": "egenskaper,lokasjon"},
               ut / "vegdekke.jsonl")

    print("3/4 Terrenghøyde fra Kartverket (10 m)")
    dtm = ut / "dtm10"
    dtm.mkdir(exist_ok=True)
    n = FLIS_M // OPPLOSNING_M
    fliser = sorted(flis_fra_veier(ut / "veglenker.jsonl"))  # bare fliser med vei
    xs, ys = [f[0] for f in fliser], [f[1] for f in fliser]
    xmin, ymin, xmax, ymax = min(xs), min(ys), max(xs) + FLIS_M, max(ys) + FLIS_M
    omr["bbox_utm33"] = [xmin, ymin, xmax, ymax]
    (ut / "omrade.json").write_text(json.dumps(omr, indent=1))
    print(f"  {len(fliser)} fliser med vei")
    def hent_flis(xy):
        x, y = xy
        fil = dtm / f"{x}_{y}.tif"
        if fil.exists():
            return
        p = {"service": "WCS", "version": "1.0.0", "request": "GetCoverage",
             "coverage": "nhm_dtm_topo_25833", "crs": "EPSG:25833",
             "bbox": f"{x},{y},{x + FLIS_M},{y + FLIS_M}", "width": n, "height": n, "format": "GeoTIFF"}
        for forsok in range(6):
            try:
                r = requests.get(WCS, params=p, timeout=180)
                r.raise_for_status()
                if r.content[:4] not in (b"II*\x00", b"MM\x00*"):
                    raise requests.RequestException("ikke GeoTIFF")
                break
            except requests.RequestException as e:
                print(f"  feil ({str(e)[:80]}), prøver igjen")
                time.sleep(2 ** forsok)
        else:
            raise SystemExit("Ga opp mot Kartverket. Kjør på nytt for å fortsette.")
        tmp = fil.with_suffix(".tmp")
        tmp.write_bytes(r.content)
        tmp.rename(fil)

    # tre samtidige nedlastinger, så det går raskere uten å belaste tjenesten mye
    with ThreadPoolExecutor(3) as pool:
        for i, _ in enumerate(pool.map(hent_flis, fliser)):
            print(f"  {i + 1}/{len(fliser)}", end="\r")
    print(f"  {len(list(dtm.glob('*.tif')))} høydefliser")

    print("4/4 Veier med underlag fra OpenStreetMap (via Overture Maps)")
    t = Transformer.from_crs(25833, 4326, always_xy=True)
    hj = [t.transform(x, y) for x in (xmin, xmax) for y in (ymin, ymax)]
    # ruter på 0,25 x 0,25 grader med vei, så store områder (hele landet) ikke drar med seg nabolandene
    celler = set()
    for x, y in fliser:
        for dx in (0, FLIS_M):
            for dy in (0, FLIS_M):
                lon, lat = t.transform(x + dx, y + dy)
                celler.add((math.floor(lon / OSM_CELLE), math.floor(lat / OSM_CELLE)))
    hent_osm(ut / "osm", (min(p[0] for p in hj), min(p[1] for p in hj), max(p[0] for p in hj), max(p[1] for p in hj)), celler)


class _HttpFil(io.RawIOBase):
    """Fil på nett som pyarrow kan lese deler av (HTTP Range), så vi slipper å laste ned hele filen."""
    def __init__(self, okt, url, size):
        self.okt, self.url, self.size, self.pos = okt, url, size, 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, o, w=0):
        self.pos = {0: o, 1: self.pos + o, 2: self.size + o}[w]
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n is None or n < 0 else min(n, self.size - self.pos)
        if n <= 0:
            return b""
        for forsok in range(6):
            try:
                r = self.okt.get(self.url, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}"}, timeout=180)
                r.raise_for_status()
                break
            except requests.RequestException as e:
                print(f"  feil ({str(e)[:80]}), prøver igjen")
                time.sleep(2 ** forsok)
        else:
            raise SystemExit("Ga opp mot Overture. Kjør på nytt for å fortsette.")
        self.pos += len(r.content)
        return r.content

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def hent_osm(mappe, bbox, celler=None):
    """Henter veier med underlag (road_surface) fra Overture Maps sine transportdata.

    Overture er OpenStreetMap-veier i Parquet-format på Amazon S3 (ODbL). Vi leser bare de
    radgruppene som overlapper området, og lagrer klasse, underlag og geometri per vei.
    Overpass API ble brukt før, men tålte ikke spørringer for et helt fylke.
    """
    import pyarrow.parquet as pq
    from shapely import from_wkb
    mappe.mkdir(exist_ok=True)
    okt = requests.Session()
    pre = f"release/{OVERTURE_UTGAVE}/theme=transportation/type=segment/"
    liste = okt.get(OVERTURE + "?list-type=2&prefix=" + pre, timeout=60).text
    filer = re.findall(r"<Key>([^<]*\.parquet)</Key>.*?<Size>(\d+)</Size>", liste)
    if not filer:
        raise SystemExit(f"Fant ingen Overture-filer for utgaven {OVERTURE_UTGAVE}.")
    x0, y0, x1, y1 = bbox
    n_veier = 0

    def treffer(bx0, by0, bx1, by1):
        if bx0 > x1 or bx1 < x0 or by0 > y1 or by1 < y0:
            return False
        if celler is None:
            return True
        i0, i1 = math.floor(max(bx0, x0) / OSM_CELLE), math.floor(min(bx1, x1) / OSM_CELLE)
        j0, j1 = math.floor(max(by0, y0) / OSM_CELLE), math.floor(min(by1, y1) / OSM_CELLE)
        if (i1 - i0 + 1) * (j1 - j0 + 1) > 4000:
            return True
        return any((i, j) in celler for i in range(i0, i1 + 1) for j in range(j0, j1 + 1))

    for fi, (nokkel, size) in enumerate(filer):
        fil = mappe / f"{fi:03d}.json"
        if fil.exists():
            continue
        pf = pq.ParquetFile(_HttpFil(okt, OVERTURE + nokkel, int(size)))
        md = pf.metadata
        ix = {md.schema.column(i).path: i for i in range(md.num_columns)}
        grupper = []
        for g in range(md.num_row_groups):
            rg = md.row_group(g)
            st = lambda p: rg.column(ix[p]).statistics
            if treffer(st("bbox.xmin").min, st("bbox.ymin").min, st("bbox.xmax").max, st("bbox.ymax").max):
                grupper.append(g)
        veier = []
        for g in grupper:
            for r in pf.read_row_group(g, columns=["subtype", "class", "road_surface", "geometry", "bbox"]).to_pylist():
                b = r["bbox"]
                if r["subtype"] != "road" or r["class"] in OSM_UTEN or not treffer(b["xmin"], b["ymin"], b["xmax"], b["ymax"]):
                    continue
                und = [[u["value"]] + (list(u["between"]) if u.get("between") else [0, 1]) for u in (r["road_surface"] or [])]
                g_ = from_wkb(r["geometry"])
                veier.append({"c": r["class"], "u": und, "g": [[round(x, 6), round(y, 6)] for x, y in g_.coords]})
        tmp = fil.with_suffix(".tmp")
        tmp.write_text(json.dumps(veier, separators=(",", ":")))
        tmp.rename(fil)
        n_veier += len(veier)
        if grupper:
            print(f"  fil {fi + 1}/{len(filer)}: {len(grupper)} radgrupper, {n_veier} veier så langt")
    print(f"  {n_veier} OSM-veier lagret i {mappe}")

if __name__ == "__main__":
    main()
