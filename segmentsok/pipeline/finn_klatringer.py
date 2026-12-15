"""Finner klatringer i veinettet for ett område (pilot: Kongsvinger).

Leser rådata fra hent_data.py og skriver:
  klatringer.json  – alle klatringer med profil (grunnlag for appen)
  klatringer.csv   – samme som tabell, til kontroll

Steg:
  1. Setter veibiter fra NVDB sammen til kjeder langs samme vei (samme vegnummer).
  2. Legger punkter hvert 25. m og henter høyde fra Kartverkets DTM (10 m).
  3. Bruer og tunneler: der NVDB-veiens egen høyde avviker mer enn 4 m fra terrenget,
     erstattes terrenghøyden med en rett linje mellom endene (antakelse).
  4. Jevner ut høyden over ±50 m og finner klatringer i begge retninger: minst 500 m
     og 3 %, eller 2 % hvis klatringen når kat. 4.
  5. Underlag fra NVDB vegdekke (241). Mangler det, brukes underlaget på nærmeste
     OpenStreetMap-vei (via Overture Maps) som går i samme retning (innen 12 m og 30 grader).
     Ellers ukjent.

Bruk:  python3 finn_klatringer.py [--data ~/segdata/kongsvinger]
"""
import argparse, csv, json, math, multiprocessing as mp, os, re
from collections import defaultdict
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer

STEG_M = 25          # avstand mellom profilpunkter
GLATT_M = 50         # utjevning ± meter (passer for 10 m terrengmodell)
BRU_TUNNEL_M = 4     # avvik mellom NVDB-høyde og terreng som regnes som bru/tunnel (antakelse)
SAMME_VEI_BONUS = 30  # grader, se strekninger()
SKJOT_M = 15          # største glipe mellom veibiter langs samme vegnummer         # største glipe mellom veibiter som skjøtes til samme kjede

ASFALT = re.compile(r"asfalt|betong|overflatebehandling|topeka|tynndekke|oljegrus|emulsjonsgrus|brostein", re.I)
GRUS = re.compile(r"^grus$", re.I)

# OpenStreetMap via Overture Maps: road_surface er OSM-taggen surface gruppert av Overture
# (https://docs.overturemaps.org/schema/reference/transportation/segment/)
OSM_ASFALT = {"paved", "paving_stones", "metal"}
OSM_GRUS = {"unpaved", "gravel", "dirt"}
OSM_AVST_M = 12      # største avstand fra NVDB-veien til OSM-veien (antakelse)
OSM_VINKEL = 30      # største vinkel mellom dem, i grader (antakelse)


# ---------- veinett ----------
def les_wkt(wkt):
    inn = wkt[wkt.index("(") + 1: wkt.rindex(")")]
    return np.array([[float(v) for v in p.split()[:3]] for p in inn.split(",")])


def vegnavn(o):
    vr = o.get("vegsystemreferanse") or {}
    vs = vr.get("vegsystem") or {}
    kat, nr = vs.get("vegkategori"), vs.get("nummer")
    navn = (o.get("adresse") or {}).get("navn")
    pre = {"E": "E", "R": "Rv", "F": "Fv", "K": "Kv", "P": "Pv", "S": "Sv"}.get(kat)
    return (f"{pre}{nr}" if pre and nr else None), navn, kat


def les_kanter(fil):
    """Alle kjørbare veibiter fra NVDB (vegtrasé-nivå), med geometri i veglenkens retning."""
    kanter = []
    for linje in open(fil):
        o = json.loads(linje)
        if o.get("detaljnivå") not in ("Vegtrase og kjørebane", "Vegtrase"):
            continue  # kjørebane/kjørefelt ligger dobbelt opp med vegtraseen
        vr = o.get("vegsystemreferanse") or {}
        if (vr.get("vegsystem") or {}).get("fase", "V") != "V":
            continue
        if (vr.get("strekning") or {}).get("adskilte_løp") == "Mot":
            continue
        kort, navn, kat = vegnavn(o)
        kanter.append({"g": les_wkt(o["geometri"]["wkt"]), "vlid": o["veglenkesekvensid"],
                       "p0": o["startposisjon"], "p1": o["sluttposisjon"], "mot": False,
                       "kort": kort, "navn": navn, "kat": kat or "?"})
    return kanter


def _retning_ut(g, fra_slutt, avst=25.0):
    """Enhetsvektor fra enden av en linje og innover i den (ca. 25 m)."""
    pts = g[::-1, :2] if fra_slutt else g[:, :2]
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    k = min(len(pts) - 1, int(np.searchsorted(d, avst)))
    v = pts[k] - pts[0]
    n = np.hypot(*v)
    return v / n if n > 0 else v


def strekninger(kanter, maks_knekk=45.0):
    """Setter veibitene sammen til sammenhengende strekninger gjennom kryss.

    Prinsippet «god fortsettelse» (Thomson og Richardson 1999): i hvert kryss fortsetter
    strekningen på den veien som gir minst knekk, uansett vegnummer og navn. I punkter der bare
    to veibiter møtes, skjøtes de alltid. Største knekk i kryss: 45 grader (antakelse).
    Fortsetter veien med samme vegnummer eller navn, regnes knekken 30 grader mindre, så
    strekningen følger hovedveien når en sidevei er nesten like rett (antakelse).
    """
    noder = defaultdict(list)
    for i, k in enumerate(kanter):
        for ende in (0, 1):
            p = k["g"][-1 if ende else 0]
            noder[(round(p[0] * 2), round(p[1] * 2))].append((i, ende))
    kobling = {}
    for ender in noder.values():
        if len(ender) < 2:
            continue
        v = {e: _retning_ut(kanter[e[0]]["g"], e[1] == 1) for e in ender}
        par = []
        for x in range(len(ender)):
            for y in range(x + 1, len(ender)):
                a, b = ender[x], ender[y]
                if a[0] == b[0]:
                    continue
                knekk = 180 - math.degrees(math.acos(max(-1, min(1, float(np.dot(v[a], v[b]))))))
                if len(ender) == 2 or knekk <= maks_knekk:
                    ka, kb = kanter[a[0]], kanter[b[0]]
                    samme = (ka["kort"] and ka["kort"] == kb["kort"]) or (ka["navn"] and ka["navn"] == kb["navn"])
                    par.append((knekk - (SAMME_VEI_BONUS if samme else 0), a, b))
        par.sort(key=lambda t: t[0])
        for _, a, b in par:
            if a not in kobling and b not in kobling:
                kobling[a], kobling[b] = b, a

    brukt = [False] * len(kanter)

    def gaa(start_kant, start_ende):
        """Går fra kanten, inn ved start_ende, til strekningen slutter."""
        biter, i, inn = [], start_kant, start_ende
        while i is not None and not brukt[i]:
            brukt[i] = True
            k = kanter[i]
            if inn == 0:
                biter.append(k)
            else:
                biter.append({**k, "g": k["g"][::-1], "mot": not k["mot"]})
            ut = (i, 1 - inn)
            nxt = kobling.get(ut)
            i, inn = (nxt if nxt else (None, None))
        return biter

    ut = []
    for i in range(len(kanter)):  # først strekninger med en åpen ende
        for ende in (0, 1):
            if not brukt[i] and (i, ende) not in kobling:
                ut.append({"biter": gaa(i, ende)})
    for i in range(len(kanter)):  # så rene ringer
        if not brukt[i]:
            ut.append({"biter": gaa(i, 0)})
    return ut


def les_veglenker(fil):
    """Gir veibiter gruppert per vegnummer, sortert langs vegens metrering."""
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
        kort, navn, _ = vegnavn(o)
        grupper[nokkel].append({"s": s["strekning"], "d": s["delstrekning"], "fra": s["fra_meter"], "g": g,
                                "vlid": o["veglenkesekvensid"], "p0": o["startposisjon"], "p1": o["sluttposisjon"],
                                "mot": s.get("retning") == "MOT", "kort": kort, "navn": navn,
                                "kat": vs["vegkategori"]})
    return grupper


def vegkjeder(grupper):
    """Skjøter veibitene langs samme vegnummer (gir klatringer som følger én vei)."""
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
    """Terrenghøyde fra 10 x 10 km-fliser, lastet ved behov (holder de sist brukte i minnet)."""
    FLIS = 10_000

    def __init__(self, mappe, maks_i_minnet=200):
        self.mappe, self.maks = Path(mappe), maks_i_minnet
        self.cache = {}
        self.res = 10.0

    def _flis(self, key):
        if key in self.cache:
            self.cache[key] = self.cache.pop(key)  # sist brukt
            return self.cache[key]
        f = self.mappe / f"{key[0]}_{key[1]}.tif"
        d = None
        if f.exists():
            with rasterio.open(f) as r:
                d = r.read(1).astype(np.float32)
                if r.nodata is not None:
                    d[d == r.nodata] = np.nan
                d[d < -100] = np.nan
        self.cache[key] = d
        if len(self.cache) > self.maks:
            self.cache.pop(next(iter(self.cache)))
        return d

    def __call__(self, x, y):
        """Bilineær interpolasjon (rutenettpunktene ligger i cellenes midtpunkt)."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        z = np.full(x.shape, np.nan)
        kx = (x // self.FLIS).astype(int) * self.FLIS
        ky = (y // self.FLIS).astype(int) * self.FLIS
        for key in set(zip(kx.tolist(), ky.tolist())):
            m = (kx == key[0]) & (ky == key[1])
            a = self._flis(key)
            if a is None:
                continue
            n = a.shape[0]
            fx = (x[m] - key[0]) / self.res - 0.5
            fy = (key[1] + self.FLIS - y[m]) / self.res - 0.5
            fx, fy = np.clip(fx, 0, n - 1.001), np.clip(fy, 0, n - 1.001)
            i, j = np.floor(fy).astype(int), np.floor(fx).astype(int)
            dy, dx = fy - i, fx - j
            z[m] = (a[i, j] * (1 - dx) * (1 - dy) + a[i, j + 1] * dx * (1 - dy)
                    + a[i + 1, j] * (1 - dx) * dy + a[i + 1, j + 1] * dx * dy)
        return z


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


# ---------- klatringer: minst 500 m og 3 %, eller 2 % og minst kat. 4 ----------
def kat_av(sc):
    return "HC" if sc > 80000 else "1" if sc > 64000 else "2" if sc > 32000 else "3" if sc > 16000 else "4" if sc > 8000 else ""


def klatringer(e, steg):
    """e = høyde i enden av hver bit (bitlengde = steg). Gir start, topp og høydemeter for hver klatring."""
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


# ---------- underlag fra OpenStreetMap ----------
class OsmUnderlag:
    """Finner underlaget på nærmeste OSM-vei som går omtrent samme vei som NVDB-veien.

    Alle OSM-veier for kjøretøy tas med, også de uten underlag, så en parallell vei med underlag
    ikke tar over for den riktige veien når den mangler underlag. Gang- og sykkelveier er
    utelatt allerede ved nedlasting. Veiene deles i biter på høyst 25 m og
    legges i et rutenett på 25 x 25 m.
    """
    CELLE = 25.0

    def __init__(self, mappe, spor=False):
        """spor=True: OSM-veier uten underlag får egne koder: track = 3 («spor», trolig grus),
        residential/living_street = 4 («bolig», trolig asfalt)."""
        til_utm = Transformer.from_crs(4326, 25833, always_xy=True)
        ax, ay, bx, by, typ, sett = [], [], [], [], [], set()
        for f in sorted(Path(mappe).glob("*.json")):
            for w in json.loads(f.read_text()):
                g = w["g"]
                nokkel = (tuple(g[0]), tuple(g[-1]), len(g))
                if nokkel in sett or len(g) < 2:
                    continue
                sett.add(nokkel)
                x, y = til_utm.transform([p[0] for p in g], [p[1] for p in g])
                x, y = np.asarray(x), np.asarray(y)
                # underlag per bit; Overture kan gi ulikt underlag på deler av veien (between = andel av lengden)
                d = np.hypot(np.diff(x), np.diff(y))
                midt = (np.cumsum(d) - d / 2) / max(d.sum(), 1e-9)
                kl = w.get("c")
                t = np.full(len(d), 0 if not spor or w["u"] else 3 if kl == "track" else 4 if kl in ("residential", "living_street") else 0, np.int8)
                for verdi, fra, til in w["u"]:
                    kode = 1 if verdi in OSM_ASFALT else 2 if verdi in OSM_GRUS else 0
                    t[(midt >= fra) & (midt <= til)] = kode
                ax += x[:-1].tolist(); ay += y[:-1].tolist(); bx += x[1:].tolist(); by += y[1:].tolist()
                typ += t.tolist()
        a = np.column_stack([ax, ay]); b = np.column_stack([bx, by]); typ = np.array(typ, np.int8)
        # del lange biter i høyst 25 m
        n = np.maximum(1, np.ceil(np.hypot(*(b - a).T) / self.CELLE)).astype(int)
        rep = np.repeat(np.arange(len(a)), n)
        k = np.arange(len(rep)) - np.repeat(np.cumsum(n) - n, n)
        f0, f1 = k / n[rep], (k + 1) / n[rep]
        d = b[rep] - a[rep]
        self.a, self.b, self.typ = a[rep] + d * f0[:, None], a[rep] + d * f1[:, None], typ[rep]
        m = (self.a + self.b) / 2
        cx, cy = np.floor(m[:, 0] / self.CELLE).astype(np.int64), np.floor(m[:, 1] / self.CELLE).astype(np.int64)
        key = cx * 10_000_000 + cy
        o = np.argsort(key, kind="stable")
        self.a, self.b, self.typ, key = self.a[o], self.b[o], self.typ[o], key[o]
        u, start, cnt = np.unique(key, return_index=True, return_counts=True)
        self.celler = dict(zip(u.tolist(), zip(start.tolist(), (start + cnt).tolist())))
        self.cos_min = math.cos(math.radians(OSM_VINKEL))
        print(f"  {len(sett)} OSM-veier, {int((typ > 0).sum())} av {len(typ)} biter med surface")

    def __call__(self, x, y, rx, ry):
        """Underlag i punktet (x, y) med veiretning (rx, ry): 'asfalt', 'grus' eller None."""
        cx, cy = int(math.floor(x / self.CELLE)), int(math.floor(y / self.CELLE))
        best, bt = OSM_AVST_M, 0
        for i in (cx - 1, cx, cx + 1):
            for j in (cy - 1, cy, cy + 1):
                r = self.celler.get(i * 10_000_000 + j)
                if not r:
                    continue
                a, b = self.a[r[0]:r[1]], self.b[r[0]:r[1]]
                d = b - a
                L = np.hypot(d[:, 0], d[:, 1])
                ok = L > 0.01
                if not ok.any():
                    continue
                a, d, L, t = a[ok], d[ok], L[ok], self.typ[r[0]:r[1]][ok]
                s = np.clip(((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / L ** 2, 0, 1)
                avst = np.hypot(a[:, 0] + s * d[:, 0] - x, a[:, 1] + s * d[:, 1] - y)
                cos = np.abs(d[:, 0] * rx + d[:, 1] * ry) / L
                avst[cos < self.cos_min] = np.inf
                k = int(np.argmin(avst))
                if avst[k] < best:
                    best, bt = avst[k], int(t[k])
        return "asfalt" if bt == 1 else "grus" if bt == 2 else "spor" if bt == 3 else "bolig" if bt == 4 else None


_ARB = None  # data som deles med regneprosessene (arves ved fork)


def _beregn(rng):
    """Finner klatringer på strekningene kj[rng[0]:rng[1]] (kjøres i egne prosesser)."""
    g = _ARB
    kj, H, osm, dekke, til_ll = g["kj"], g["H"], g["osm"], g["dekke"], g["til_ll"]
    radius, cx, cy, kjerne = g["radius"], g["cx"], g["cy"], g["kjerne"]
    alle, n_bt, km_vei, n_osm = [], 0, 0.0, defaultdict(int)
    for k in kj[rng[0]:rng[1]]:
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
        bitlen = {bi: np.hypot(*np.diff(b["g"][:, :2], axis=0).T).sum() for bi, b in enumerate(k["biter"])}
        bitstart, acc = {}, 0.0
        for bi in range(len(k["biter"])):
            bitstart[bi] = acc
            acc += bitlen[bi]
        pbit = np.searchsorted(d0, t, side="right") - 1
        pbit = np.clip(pbit, 0, len(bit_ix) - 1)
        und = []
        for ti, pi in zip(t, pbit):
            bi = bit_ix[pi]
            frac = (ti - bitstart[bi]) / bitlen[bi] if bitlen[bi] > 0 else 0
            und.append(dekke_for(k["biter"][bi], min(1, max(0, frac)), dekke))
        und = np.array(und)
        if osm is not None:
            rx, ry = np.gradient(rp[:, 0]), np.gradient(rp[:, 1])
            rl = np.hypot(rx, ry) + 1e-9
            for i in np.nonzero(und == "ukjent")[0]:
                v = osm(rp[i, 0], rp[i, 1], rx[i] / rl[i], ry[i] / rl[i])
                n_osm[v] += 1
                if v:
                    und[i] = v

        for retning in (1, -1):
            e = z if retning == 1 else z[::-1]
            # e[i] = høyde i enden av bit i; bit 0 er startpunktet
            for c in klatringer(e, steg):
                i0, i1 = c["a"] - 1, c["b"]  # profilpunkter fra bunn til topp
                idx = np.arange(i0, i1 + 1) if retning == 1 else (len(z) - 1 - np.arange(i0, i1 + 1))
                bx, by = rp[idx[0], 0], rp[idx[0], 1]
                if radius and math.hypot(bx - cx, by - cy) > radius:
                    continue
                if kjerne and not (kjerne[0] <= bx < kjerne[2] and kjerne[1] <= by < kjerne[3]):
                    continue  # starter utenfor blokkens kjerne (se del_blokker.py)
                prof = e[i0:i1 + 1]
                # bratteste 100 m
                w = max(1, int(round(100 / steg)))
                maks = float(np.max((prof[w:] - prof[:-w]) / (w * steg))) if len(prof) > w else c["g"]
                u = und[idx]
                # veiene klatringen går på, i rekkefølge, med andel av lengden
                bis = [bit_ix[pbit[j]] for j in idx]
                veier = []
                for bi in bis:
                    b = k["biter"][bi]
                    nk = (b["kort"], b["navn"], b["kat"])
                    if veier and veier[-1][0] == nk:
                        veier[-1][1] += 1
                    else:
                        veier.append([nk, 1])
                tot = {}
                for nk, n in veier:
                    tot[nk] = tot.get(nk, 0) + n
                hoved = max(tot, key=tot.get)
                rekke = []
                for nk, n in veier:  # slå sammen og dropp korte stubber under 5 %
                    if n / len(bis) >= .05 and (not rekke or rekke[-1]["navn"] != nk[1] or rekke[-1]["vei"] != nk[0]):
                        rekke.append({"vei": nk[0], "navn": nk[1], "kat": nk[2]})
                bit = {"kort": hoved[0], "navn": hoved[1], "kat": hoved[2]}
                lon0, lat0 = til_ll.transform(bx, by)
                lon1, lat1 = til_ll.transform(rp[idx[-1], 0], rp[idx[-1], 1])
                alle.append({
                    "vei": bit["kort"], "navn": bit["navn"], "vegkategori": bit["kat"], "veier": rekke,
                    "lengde_m": round(c["len"]), "hoydemeter": round(c["gain"]), "snitt_pst": round(c["g"] * 100, 1),
                    "maks100_pst": round(maks * 100, 1), "kategori": c["kat"] or "liten",
                    "topp_moh": round(float(prof[-1])), "bunn_moh": round(float(prof[0])),
                    "asfalt_pst": round(100 * float(np.mean(u == "asfalt"))),
                    "grus_pst": round(100 * float(np.mean(u == "grus"))),
                    "ukjent_pst": round(100 * float(np.mean((u == "ukjent") | (u == "annet")))),
                    "start": [round(lat0, 5), round(lon0, 5)], "topp": [round(lat1, 5), round(lon1, 5)],
                    "avstand_km": round(math.hypot(bx - cx, by - cy) / 1000, 1),
                    "profil_m": [round(float(v), 1) for v in prof[::2]], "profil_steg_m": round(steg * 2, 1),
                    "linje": [[round(la, 5), round(lo, 5)] for lo, la in zip(*til_ll.transform(rp[idx[::2], 0], rp[idx[::2], 1]))]
                    + [[round(lat1, 5), round(lon1, 5)]],
                    "_celler": {(int(rp[j, 0] // 25), int(rp[j, 1] // 25)) for j in idx},
                })

    return alle, n_bt, km_vei, dict(n_osm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.expanduser("~/segdata/kongsvinger"))
    ap.add_argument("--prosesser", type=int, default=os.cpu_count() or 1, help="antall prosesser som regner samtidig")
    ap.add_argument("--uten-osm", action="store_true", help="bare underlag fra NVDB (til sammenligning)")
    a = ap.parse_args()
    data = Path(a.data)
    omr = json.loads((data / "omrade.json").read_text())
    cx, cy = omr.get("sentrum_utm33", (0, 0))
    radius = omr.get("radius_m")
    til_ll = Transformer.from_crs(25833, 4326, always_xy=True)

    print("Leser høyde ...")
    H = Hoyde(data / "dtm10")
    print("Leser veinett og dekke ...")
    # To måter å sette sammen veiene på. Klatringer fra begge tas med, og der de overlapper,
    # beholdes den største.
    kj = strekninger(les_kanter(data / "veglenker.jsonl")) + vegkjeder(les_veglenker(data / "veglenker.jsonl"))
    dekke = les_dekke(data / "vegdekke.jsonl")
    osm = None
    if not a.uten_osm and (data / "osm").is_dir() and any((data / "osm").glob("*.json")):
        print("Leser OpenStreetMap ...")
        osm = OsmUnderlag(data / "osm")
    n_osm = defaultdict(int)
    # behandle strekningene omtrent geografisk ordnet, så høydeflisene gjenbrukes
    kj.sort(key=lambda k: (int(k["biter"][0]["g"][0, 0] // 20000), int(k["biter"][0]["g"][0, 1] // 20000)))
    print(f"  {len(kj)} strekninger")

    global _ARB
    _ARB = dict(kj=kj, H=H, osm=osm, dekke=dekke, til_ll=til_ll, radius=radius, cx=cx, cy=cy,
                kjerne=omr.get("kjerne_utm33"))
    # strekningene er sortert geografisk, så hver bit gjenbruker de samme høydeflisene
    n_bit = max(1, min(200, len(kj) // 500))
    deler = [(len(kj) * j // n_bit, len(kj) * (j + 1) // n_bit) for j in range(n_bit)]
    alle, n_bt, km_vei = [], 0, 0.0
    with mp.get_context("fork").Pool(a.prosesser) as pool:
        for j, (a_, nb, km, no) in enumerate(pool.imap(_beregn, deler)):
            alle += a_
            n_bt += nb
            km_vei += km
            for kk, v in no.items():
                n_osm[kk] += v
            print(f"  {j + 1}/{len(deler)} deler, {len(alle)} kandidater", end="\r")
    print()

    # Samme bakke kan komme flere ganger (fra begge sammensetningene, eller der to vegnummer
    # deler trasé). Overlapper to klatringer med mer enn halvparten, beholdes den største.
    alle.sort(key=lambda c: (-c["hoydemeter"] * 100, -c["lengde_m"]))
    ut, indeks = [], defaultdict(set)
    for c in alle:
        cel = c.pop("_celler")
        treff = defaultdict(int)
        for q in cel:
            for j in indeks[q]:
                treff[j] += 1
        if any(n > .5 * min(len(cel), ut[j]["_n"]) for j, n in treff.items()):
            continue
        c["_n"] = len(cel)
        for q in cel:
            indeks[q].add(len(ut))
        ut.append(c)
    for c in ut:
        del c["_n"]
    n_km = len(kj)

    kilder = {"veinett_og_dekke": "NVDB, Statens vegvesen (NLOD)", "hoyde": "Kartverket, nasjonal høydemodell DTM, 10 m (CC BY 4.0)"}
    if osm is not None:
        kilder["underlag_der_nvdb_mangler"] = "© OpenStreetMap-bidragsytere (ODbL), via Overture Maps"
        tot = sum(n_osm.values())
        print(f"  OSM: {tot} punkter uten NVDB-dekke, asfalt {n_osm['asfalt']}, grus {n_osm['grus']}, ingen {n_osm[None]}")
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
