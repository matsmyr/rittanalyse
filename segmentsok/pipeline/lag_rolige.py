"""Lager kartfliser for «Rolige veier» i Segmentsøk.

Bruk:
  python3 pipeline/lag_rolige.py UT_MAPPE  VEGLENKER.jsonl[,FLERE] --adt ADT.jsonl[,..] --fart FART.jsonl[,..] --gs GS.jsonl[,..]
        [--dekke VEGDEKKE.jsonl[,..]] [--osm OSM-MAPPE[,..]]

Klassifisering (antakelse, se «Slik er kartet laget» på siden):
  - ÅDT 500 eller færre = rolig, 501–2000 = middels, over 2000 = travel.
  - Minst 25 % lange kjøretøy gir ett hakk opp.
  - Kommunale veier uten ÅDT: rolig ved fartsgrense 60 eller lavere, ellers middels.
  - Riks- og fylkesveier uten ÅDT: travel. Private veier og skogsbilveier: rolig.
Underlag: NVDB vegdekke der det finnes, ellers OpenStreetMap på nærmeste vei som går samme vei
(samme regler som klatringene, se finn_klatringer.py). Mangler begge, er underlaget ukjent.
Utdata: UT_MAPPE/indeks.json og UT_MAPPE/ruter/<a>_<b>.json, med linjene kodet som
Google-polylinjer (5 desimaler).
"""
import argparse, collections, json, math, os
from pathlib import Path
from pyproj import Transformer
import sys
sys.path.insert(0, str(Path(__file__).parent))
from finn_klatringer import les_dekke, OsmUnderlag

DLAT, DLON = 0.1, 0.2          # rutestørrelse i grader
TOL = 6.0                       # forenkling i meter (Douglas–Peucker)
T = Transformer.from_crs(25833, 4326, always_xy=True)


def linjer(filer):
    for f in filer.split(","):
        for l in open(os.path.expanduser(f)):
            yield json.loads(l)


def indeks(filer, felt):
    ix = collections.defaultdict(list)
    for o in linjer(filer):
        v = {e["navn"]: e.get("verdi") for e in o.get("egenskaper", [])}
        val = tuple(v.get(f) for f in felt)
        if val[0] is None:
            continue
        for s in o.get("lokasjon", {}).get("stedfestinger", []):
            if s.get("type") == "Linje":
                ix[s["veglenkesekvensid"]].append((s["startposisjon"], s["sluttposisjon"], val))
    return ix


def finn(ix, sid, a, b):
    m, best = (a + b) / 2, None
    for s, e, v in ix.get(sid, ()):
        if s <= m <= e:
            return v
        ov = min(b, e) - max(a, s)
        if ov > 0 and (best is None or ov > best[0]):
            best = (ov, v)
    return best[1] if best else None


def punkter(wkt):
    inn = wkt[wkt.index("(") + 1: wkt.rindex(")")].replace("(", "").replace(")", "")
    return [tuple(map(float, p.split()[:2])) for p in inn.split(",")]


def dp(p, tol=TOL):
    if len(p) < 3:
        return p
    keep = [False] * len(p); keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        i, j = stack.pop()
        (x1, y1), (x2, y2) = p[i], p[j]
        dx, dy = x2 - x1, y2 - y1; L = math.hypot(dx, dy) or 1e-9
        best, k = -1, -1
        for q in range(i + 1, j):
            d = abs(dy * (p[q][0] - x1) - dx * (p[q][1] - y1)) / L
            if d > best:
                best, k = d, q
        if best > tol:
            keep[k] = True; stack += [(i, k), (k, j)]
    return [q for q, kk in zip(p, keep) if kk]


def kode(latlon):
    """Google polyline-koding."""
    out, plat, plon = [], 0, 0
    for la, lo in latlon:
        ila, ilo = round(la * 1e5), round(lo * 1e5)
        for v in (ila - plat, ilo - plon):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1f)) + 63)); v >>= 5
            out.append(chr(v + 63))
        plat, plon = ila, ilo
    return "".join(out)


def klasse(kat, adt, fart):
    if kat in ("P", "S"):
        return "r"
    if adt:
        n, lange = adt[0], adt[1] or 0
        c = "r" if n <= 500 else "m" if n <= 2000 else "t"
        if lange >= 25:
            c = {"r": "m", "m": "t"}.get(c, c)
        return c
    if kat == "K":
        return "r" if (fart or 50) <= 60 else "m"
    return "t"


def underlag(sid, s0, s1, pts, dekke, osm, kat=""):
    """'a' (asfalt), 'g' (grus), 'A' (antatt asfalt), 'G' (antatt grus) eller 'u' (ukjent) for en veibit.

    Antatt grus (antakelse): skogsbilveier, og veier der nærmeste OSM-vei er en «track» uten
    oppgitt underlag. Av skogsbilveiene og track-veiene som har underlag, er 94–96 % grus.
    Antatt asfalt (antakelse): nærmeste OSM-vei er en boliggate (residential/living_street) uten
    oppgitt underlag. Av boliggatene som har underlag, er 85 % asfalt."""
    lengde = {"asfalt": 0.0, "grus": 0.0}
    for d in dekke:
        for a, b, typ, _ in d.get(sid, ()):
            ov = min(b, s1) - max(a, s0)
            if ov > 0 and typ in lengde:
                lengde[typ] += ov
    if lengde["asfalt"] or lengde["grus"]:
        return "a" if lengde["asfalt"] >= lengde["grus"] else "g"
    if not osm or len(pts) < 2:
        return "G" if kat == "S" else "u"
    # OSM i tre punkter langs biten (25, 50 og 75 %), flertallet avgjør
    stemmer = collections.Counter()
    for f in (0.25, 0.5, 0.75):
        i = min(len(pts) - 2, int(f * (len(pts) - 1)))
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        L = math.hypot(x1 - x0, y1 - y0) or 1e-9
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        for o in osm:
            v = o(x, y, (x1 - x0) / L, (y1 - y0) / L)
            if v:
                stemmer[v] += 1
                break
    if stemmer["asfalt"] or stemmer["grus"]:
        return "a" if stemmer["asfalt"] >= stemmer["grus"] else "g"
    if stemmer["spor"] or kat == "S":
        return "G"
    return "A" if stemmer["bolig"] else "u"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ut"); ap.add_argument("veglenker")
    ap.add_argument("--adt", required=True); ap.add_argument("--fart", required=True); ap.add_argument("--gs", required=True)
    ap.add_argument("--dekke", default="", help="vegdekke.jsonl fra hent_data.py (komma for flere)")
    ap.add_argument("--osm", default="", help="osm-mapper fra hent_data.py (komma for flere)")
    a = ap.parse_args()
    ADT = indeks(a.adt, ["ÅDT, total", "ÅDT, andel lange kjøretøy", "År, gjelder for"])
    FART = indeks(a.fart, ["Fartsgrense"])
    dekke = [les_dekke(os.path.expanduser(f)) for f in a.dekke.split(",") if f]
    osm = [OsmUnderlag(os.path.expanduser(m), spor=True) for m in a.osm.split(",") if m]
    und = collections.Counter()
    ruter = collections.defaultdict(lambda: {"v": [], "g": []})
    km, sett = collections.Counter(), set()
    for o in linjer(a.veglenker):
        sid, s0, s1 = o["veglenkesekvensid"], o["startposisjon"], o["sluttposisjon"]
        if (sid, s0, s1) in sett:   # samme veibit kan komme fra flere fylker
            continue
        sett.add((sid, s0, s1))
        kat = o.get("vegsystemreferanse", {}).get("vegsystem", {}).get("vegkategori", "?")
        adt, f = finn(ADT, sid, s0, s1), finn(FART, sid, s0, s1)
        fart = f[0] if f else None
        c = klasse(kat, adt, fart)
        km[c] += o.get("lengde", 0) / 1000
        pts = punkter(o["geometri"]["wkt"])
        u = underlag(sid, s0, s1, pts, dekke, osm, kat)
        und[u] += o.get("lengde", 0) / 1000
        ll = [(la, lo) for lo, la in (T.transform(x, y) for x, y in dp(pts))]
        m = ll[len(ll) // 2]
        key = f"{math.floor(m[0] / DLAT)}_{math.floor(m[1] / DLON)}"
        ruter[key]["v"].append([c, kat, adt[0] if adt else None, fart, (adt[1] if adt else None), kode(ll), u])
    for o in linjer(a.gs):
        ll = [(la, lo) for lo, la in (T.transform(x, y) for x, y in dp(punkter(o["geometri"]["wkt"])))]
        m = ll[len(ll) // 2]
        ruter[f"{math.floor(m[0] / DLAT)}_{math.floor(m[1] / DLON)}"]["g"].append(kode(ll))
    ut = Path(a.ut); (ut / "ruter").mkdir(parents=True, exist_ok=True)
    for f in (ut / "ruter").glob("*.json"):
        f.unlink()
    for k, r in ruter.items():
        (ut / "ruter" / f"{k}.json").write_text(json.dumps(r, separators=(",", ":"), ensure_ascii=False))
    (ut / "indeks.json").write_text(json.dumps({"dlat": DLAT, "dlon": DLON, "ruter": {k: len(r["v"]) for k, r in ruter.items()}}, separators=(",", ":")))
    tot = sum(km.values()) or 1
    print(f"{len(ruter)} ruter, " + ", ".join(f"{c}: {v:.0f} km ({v / tot * 100:.0f} %)" for c, v in km.items()))
    print("underlag: " + ", ".join(f"{u}: {v:.0f} km ({v / tot * 100:.0f} %)" for u, v in und.items()))


if __name__ == "__main__":
    main()
