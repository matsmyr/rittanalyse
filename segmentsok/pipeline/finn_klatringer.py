"""Finner klatringer i veinettet for ett område (pilot: Kongsvinger).

Leser rådata fra hent_data.py og skriver:
  klatringer.json  – alle klatringer med profil (grunnlag for appen)
  klatringer.csv   – samme som tabell, til kontroll

Steg:
  1. Setter veibiter fra NVDB sammen til kjeder langs samme vei (samme vegnummer).
  2. Legger punkter hvert 25. m og henter høyde fra Kartverkets DTM (10 m).
  3. Bruer og tunneler: der NVDB-veiens egen høyde avviker mer enn 4 m fra terrenget,
     erstattes terrenghøyden med en rett linje mellom endene (antakelse).
  4. Jevner ut høyden over ±50 m og finner klatringer i begge retninger med samme
     regler som Rittanalyse (funksjonen climbs i index.html).
  5. Underlag fra NVDB vegdekke (241). Mangler det, merkes underlaget som ukjent.

Bruk:  python3 finn_klatringer.py [--data ~/segdata/kongsvinger]
"""
import argparse, csv, json, math, os, re
from collections import defaultdict
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer

STEG_M = 25          # avstand mellom profilpunkter
GLATT_M = 50         # utjevning ± meter (Rittanalyse bruker ±50 m for gode høydedata)
BRU_TUNNEL_M = 4     # avvik mellom NVDB-høyde og terreng som regnes som bru/tunnel (antakelse)
SKJOT_M = 15         # største glipe mellom veibiter som skjøtes til samme kjede

ASFALT = re.compile(r"asfalt|betong|overflatebehandling|topeka|tynndekke|oljegrus|emulsjonsgrus|brostein", re.I)
GRUS = re.compile(r"^grus$", re.I)


# ---------- veinett ----------
def les_wkt(wkt):
    inn = wkt[wkt.index("(") + 1: wkt.rindex(")")]
    return np.array([[float(v) for v in p.split()[:3]] for p in inn.split(",")])


def vegnavn(o):
    vs = o["vegsystemreferanse"]["vegsystem"]
    kat = vs["vegkategori"]
    nr = vs.get("nummer")
    navn = (o.get("adresse") or {}).get("navn")
    kort = {"E": f"E{nr}", "R": f"Rv{nr}", "F": f"Fv{nr}", "K": f"Kv{nr}", "P": f"Pv{nr}", "S": f"Sv{nr}"}[kat]
    return kort, navn


def les_veglenker(fil):
    """Gir veibiter gruppert per vei, sortert langs vegens metrering."""
    grupper = defaultdict(list)
    for linje in open(fil):
        o = json.loads(linje)
        if o.get("detaljnivå") not in ("Vegtrase og kjørebane", "Vegtrase"):
            continue  # kjørebane/kjørefelt dobbelt opp med vegtraseen
        vr = o.get("vegsystemreferanse")
        if not vr or "fra_meter" not in (vr.get("strekning") or {}) or vr["vegsystem"].get("fase") != "V":
            continue
        s = vr["strekning"]
        if s.get("adskilte_løp") == "Mot":
            continue
        g = les_wkt(o["geometri"]["wkt"])
        if s.get("retning") == "MOT":
            g = g[::-1]
        vs = vr["vegsystem"]
        nokkel = (vs["vegkategori"], vs.get("nummer"), o.get("kommune") if vs["vegkategori"] in "KPS" else 0, s.get("arm"))
        kort, navn = vegnavn(o)
        grupper[nokkel].append({"s": s["strekning"], "d": s["delstrekning"], "fra": s["fra_meter"], "g": g,
                                "vlid": o["veglenkesekvensid"], "p0": o["startposisjon"], "p1": o["sluttposisjon"],
                                "mot": s.get("retning") == "MOT", "kort": kort, "navn": navn,
                                "kat": vs["vegkategori"]})
    return grupper


def kjeder(grupper):
    """Skjøter veibitene til sammenhengende kjeder."""
    ut = []
    for biter in grupper.values():
        biter.sort(key=lambda b: (b["s"], b["d"], b["fra"]))
        cur = None
        for b in biter:
            if cur and np.hypot(*(cur["biter"][-1]["g"][-1, :2] - b["g"][0, :2])) <= SKJOT_M:
                cur["biter"].append(b)
            else:
                cur = {"biter": [b]}
                ut.append(cur)
    return ut


# ---------- høyde ----------
class Hoyde:
    def __init__(self, mappe, bbox):
        self.x0, self.y0, x1, y1 = bbox
        self.res = 10.0
        nx, ny = int((x1 - self.x0) / self.res), int((y1 - self.y0) / self.res)
        self.a = np.full((ny, nx), np.nan, dtype=np.float32)
        for f in Path(mappe).glob("*.tif"):
            with rasterio.open(f) as r:
                d = r.read(1).astype(np.float32)
                if r.nodata is not None:
                    d[d == r.nodata] = np.nan
                d[d < -100] = np.nan
                c = int(round((r.bounds.left - self.x0) / self.res))
                rr = int(round((y1 - r.bounds.top) / self.res))
                self.a[rr:rr + d.shape[0], c:c + d.shape[1]] = d
        self.y1 = y1

    def __call__(self, x, y):
        """Bilineær interpolasjon (rutenettpunktene ligger i cellenes midtpunkt)."""
        fx = (x - self.x0) / self.res - 0.5
        fy = (self.y1 - y) / self.res - 0.5
        i, j = np.floor(fy).astype(int), np.floor(fx).astype(int)
        ok = (i >= 0) & (j >= 0) & (i < self.a.shape[0] - 1) & (j < self.a.shape[1] - 1)
        i, j = np.clip(i, 0, self.a.shape[0] - 2), np.clip(j, 0, self.a.shape[1] - 2)
        dy, dx = fy - i, fx - j
        a = self.a
        z = (a[i, j] * (1 - dx) * (1 - dy) + a[i, j + 1] * dx * (1 - dy)
             + a[i + 1, j] * (1 - dx) * dy + a[i + 1, j + 1] * dx * dy)
        return np.where(ok, z, np.nan)


def resampl(pts, steg):
    """Punkter med fast avstand langs en linje (x, y, z_nvdb, indeks til opprinnelig punkt)."""
    d = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    s = np.concatenate([[0], np.cumsum(d)])
    L = s[-1]
    n = max(2, int(round(L / steg)) + 1)
    t = np.linspace(0, L, n)
    return np.column_stack([np.interp(t, s, pts[:, k]) for k in range(3)]), t


def bru_tunnel(zd, zn):
    """Erstatter strekk der veien går over eller under terrenget med rett linje."""
    z = zd.copy()
    avvik = np.abs(zd - zn) > BRU_TUNNEL_M
    i, n = 0, len(z)
    antall = 0
    while i < n:
        if avvik[i]:
            j = i
            while j < n and avvik[j]:
                j += 1
            a, b = i - 1, j  # gode punkter på hver side
            if a >= 0 and b < n:
                z[a:b + 1] = np.linspace(z[a], z[b], b - a + 1)
            elif a >= 0:
                z[i:] = z[a]
            elif b < n:
                z[:b] = z[b]
            antall += 1
            i = j
        else:
            i += 1
    return z, antall


def glatt(z, steg, halv):
    k = max(1, int(round(halv / steg)))
    zp = np.pad(z, k, mode="edge")
    c = np.cumsum(np.concatenate([[0], zp]))
    return (c[2 * k + 1:] - c[:-2 * k - 1]) / (2 * k + 1)


# ---------- klatringer (samme regler som climbs() i Rittanalyse) ----------
def kat_av(sc):
    return "HC" if sc > 80000 else "1" if sc > 64000 else "2" if sc > 32000 else "3" if sc > 16000 else "4" if sc > 8000 else ""


def klatringer(e, steg):
    """e = høyde i enden av hver bit (bitlengde = steg). Direkte oversatt fra index.html."""
    n = len(e)
    g = np.empty(n)
    g[0] = 0
    g[1:] = (e[1:] - e[:-1]) / steg
    x = np.arange(n) * steg
    res = []
    i = 0
    while i < n - 1:
        lo = i
        while lo < n - 1 and e[lo + 1] <= e[lo] + .01:
            lo += 1
        if lo >= n - 2:
            break
        top = lo
        for j in range(lo + 1, n):
            if e[j] > e[top]:
                top = j
            gg = e[top] - e[lo]
            if e[top] - e[j] > max(8, min(25, .2 * gg)):
                break
        a, b = lo + 1, top
        while a < b and g[a] < .01:
            a += 1
        while b > a and g[b] < .01:
            b -= 1

        def ok(p, q):
            gn = e[q] - e[p - 1]
            ln = x[q] + steg - x[p]
            return gn >= 15 and ((ln >= 500 and gn / ln >= .03) or (gn * 100 > 8000 and gn / ln >= .02))

        A, B = a, b
        if not ok(a, b):
            best, A = 0, -1
            for p in range(a, b + 1):
                for q in range(p, b + 1):
                    gn = e[q] - e[p - 1]
                    if gn > best and ok(p, q):
                        best, A, B = gn, p, q
        if A > 0:
            gain = e[B] - e[A - 1]
            ln = x[B] + steg - x[A]
            res.append({"a": A, "b": B, "gain": gain, "len": ln, "g": gain / ln, "sc": gain * 100, "kat": kat_av(gain * 100)})
        i = max(top, lo + 1)
    return res


# ---------- underlag ----------
def les_dekke(fil):
    """veglenkesekvensid -> liste av (fra, til, 'asfalt'|'grus'|'annet', massetype)."""
    d = defaultdict(list)
    for linje in open(fil):
        o = json.loads(linje)
        mt = next((e["verdi"] for e in o.get("egenskaper", []) if e["navn"] == "Massetype"), None)
        typ = "ukjent" if not mt else "grus" if GRUS.match(mt) else "asfalt" if ASFALT.search(mt) else "annet"
        for s in o.get("lokasjon", {}).get("stedfestinger", []):
            if s.get("type") == "Linje":
                d[s["veglenkesekvensid"]].append((s["startposisjon"], s["sluttposisjon"], typ, mt))
    return d


def dekke_for(bit, frac, dekke):
    """Underlag i et punkt gitt som andel (0–1) langs biten."""
    pos = bit["p0"] + (bit["p1"] - bit["p0"]) * ((1 - frac) if bit["mot"] else frac)
    for a, b, typ, _ in dekke.get(bit["vlid"], ()):
        if a - 1e-6 <= pos <= b + 1e-6:
            return typ
    return "ukjent"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.expanduser("~/segdata/kongsvinger"))
    a = ap.parse_args()
    data = Path(a.data)
    omr = json.loads((data / "omrade.json").read_text())
    cx, cy = omr["sentrum_utm33"]
    til_ll = Transformer.from_crs(25833, 4326, always_xy=True)

    print("Leser høyde ...")
    H = Hoyde(data / "dtm10", omr["bbox_utm33"])
    print("Leser veinett og dekke ...")
    kj = kjeder(les_veglenker(data / "veglenker.jsonl"))
    dekke = les_dekke(data / "vegdekke.jsonl")
    print(f"  {len(kj)} veikjeder")

    alle, n_bt, km_vei = [], 0, 0.0
    for k in kj:
        # sett sammen punktene, med informasjon om hvilken bit hvert punkt hører til
        pts, bit_ix = [], []
        for bi, b in enumerate(k["biter"]):
            g = b["g"] if not pts else b["g"][1:]
            pts.append(g)
            bit_ix += [bi] * len(g)
        pts = np.vstack(pts)
        L = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1])).sum()
        if L < 500:
            continue
        km_vei += L / 1000
        rp, t = resampl(pts, STEG_M)
        steg = t[1] - t[0]
        zd = H(rp[:, 0], rp[:, 1])
        if np.isnan(zd).any():
            if np.isnan(zd).all():
                continue
            zd = np.interp(t, t[~np.isnan(zd)], zd[~np.isnan(zd)])
        z, nb = bru_tunnel(zd, rp[:, 2])
        n_bt += nb
        z = glatt(z, steg, GLATT_M)

        # underlag per punkt
        d0 = np.concatenate([[0], np.cumsum(np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1])))])
        bitstart = {}
        for i, bi in enumerate(bit_ix):
            bitstart.setdefault(bi, d0[i])
        bitlen = {bi: np.hypot(*np.diff(b["g"][:, :2], axis=0).T).sum() for bi, b in enumerate(k["biter"])}
        pbit = np.searchsorted(d0, t, side="right") - 1
        pbit = np.clip(pbit, 0, len(bit_ix) - 1)
        und = []
        for ti, pi in zip(t, pbit):
            bi = bit_ix[pi]
            frac = (ti - bitstart[bi]) / bitlen[bi] if bitlen[bi] > 0 else 0
            und.append(dekke_for(k["biter"][bi], min(1, max(0, frac)), dekke))
        und = np.array(und)

        for retning in (1, -1):
            e = z if retning == 1 else z[::-1]
            # e[i] = høyde i enden av bit i; bit 0 er startpunktet
            for c in klatringer(e, steg):
                i0, i1 = c["a"] - 1, c["b"]  # profilpunkter fra bunn til topp
                idx = np.arange(i0, i1 + 1) if retning == 1 else (len(z) - 1 - np.arange(i0, i1 + 1))
                bx, by = rp[idx[0], 0], rp[idx[0], 1]
                if math.hypot(bx - cx, by - cy) > omr["radius_m"]:
                    continue
                prof = e[i0:i1 + 1]
                # bratteste 100 m
                w = max(1, int(round(100 / steg)))
                maks = float(np.max((prof[w:] - prof[:-w]) / (w * steg))) if len(prof) > w else c["g"]
                u = und[idx]
                bit = k["biter"][bit_ix[min(len(bit_ix) - 1, pbit[idx[len(idx) // 2]])]]
                lon0, lat0 = til_ll.transform(bx, by)
                lon1, lat1 = til_ll.transform(rp[idx[-1], 0], rp[idx[-1], 1])
                alle.append({
                    "vei": bit["kort"], "navn": bit["navn"], "vegkategori": bit["kat"],
                    "lengde_m": round(c["len"]), "hoydemeter": round(c["gain"]), "snitt_pst": round(c["g"] * 100, 1),
                    "maks100_pst": round(maks * 100, 1), "kategori": c["kat"] or "liten",
                    "topp_moh": round(float(prof[-1])), "bunn_moh": round(float(prof[0])),
                    "asfalt_pst": round(100 * float(np.mean(u == "asfalt"))),
                    "grus_pst": round(100 * float(np.mean(u == "grus"))),
                    "ukjent_pst": round(100 * float(np.mean((u == "ukjent") | (u == "annet")))),
                    "start": [round(lat0, 5), round(lon0, 5)], "topp": [round(lat1, 5), round(lon1, 5)],
                    "avstand_km": round(math.hypot(bx - cx, by - cy) / 1000, 1),
                    "profil_m": [round(float(v), 1) for v in prof[::2]], "profil_steg_m": round(steg * 2, 1),
                    "_xy": [[float(rp[j, 0]), float(rp[j, 1])] for j in idx[::4]],
                })

    # Samme bakke kan komme to ganger der to vegnummer deler trasé – behold den første
    alle.sort(key=lambda c: -c["hoydemeter"] * c["snitt_pst"])
    ut, sett = [], []
    for c in alle:
        p = np.array(c["_xy"])
        dobbel = False
        for q in sett:
            if abs(len(q) - len(p)) <= 2 and np.hypot(*(q[0] - p[0])) < 50 and np.hypot(*(q[-1] - p[-1])) < 50:
                dobbel = True
                break
        if not dobbel:
            sett.append(p)
            del c["_xy"]
            ut.append(c)

    kilder = {"veinett_og_dekke": "NVDB, Statens vegvesen (NLOD)", "hoyde": "Kartverket, nasjonal høydemodell DTM, 10 m (CC BY 4.0)"}
    (data / "klatringer.json").write_text(json.dumps({"omrade": omr, "kilder": kilder, "klatringer": ut}, ensure_ascii=False))
    felt = ["vei", "navn", "kategori", "lengde_m", "hoydemeter", "snitt_pst", "maks100_pst", "bunn_moh", "topp_moh",
            "asfalt_pst", "grus_pst", "ukjent_pst", "avstand_km", "start", "topp"]
    with open(data / "klatringer.csv", "w", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(felt)
        for c in ut:
            w.writerow([c[k] for k in felt])
    kat = defaultdict(int)
    for c in ut:
        kat[c["kategori"]] += 1
    print(f"  {km_vei:.0f} km vei, {n_bt} bru/tunnel-strekk rettet ut")
    print(f"  {len(ut)} klatringer: " + ", ".join(f"{k}: {v}" for k, v in sorted(kat.items())))


if __name__ == "__main__":
    main()
