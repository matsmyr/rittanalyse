"""Deler klatringene i kartruter (ca. 22 x 22 km) som Segmentsøk-siden laster etter behov.

Bruk:  python3 lag_ruter.py ~/segdata/fylke34/klatringer.json ~/segdata/fylke3_32/klatringer.json ../data
(én eller flere klatringer.json, den siste er mappen dataene skrives til)
"""
import json, math, sys
from collections import defaultdict
from pathlib import Path

DLAT, DLON = 0.2, 0.4  # rutestørrelse i grader (ca. 22 km nord-sør, 20–24 km øst-vest i Sør-Norge)


def navnerekke(c):
    rekke = []
    for v in c.get("veier", []):
        l = v["navn"] or v["vei"] or "vei uten navn"
        if not rekke or rekke[-1] != l:
            rekke.append(l)
    return rekke


def main():
    inn, ut = [Path(a) for a in sys.argv[1:-1]], Path(sys.argv[-1])
    ds = [json.loads(f.read_text()) for f in inn]
    d = ds[0]
    ruter = defaultdict(list)
    for c in (c for x in ds for c in x["klatringer"]):
        r = dict(v=c["vei"] or "", n=c["navn"] or "", w=navnerekke(c), k=c["vegkategori"], c=c["kategori"],
                 L=c["lengde_m"], h=c["hoydemeter"], g=c["snitt_pst"], m=c["maks100_pst"], b=c["bunn_moh"],
                 t=c["topp_moh"], a=c["asfalt_pst"], gr=c["grus_pst"], u=c["ukjent_pst"], s=c["start"],
                 e=c["topp"], l=c["linje"], p=[round(x) for x in c["profil_m"]], ps=c["profil_steg_m"])
        key = f"{math.floor(c['start'][0] / DLAT)}_{math.floor(c['start'][1] / DLON)}"
        ruter[key].append(r)
    (ut / "ruter").mkdir(parents=True, exist_ok=True)
    for f in (ut / "ruter").glob("*.json"):
        f.unlink()
    for key, cs in ruter.items():
        (ut / "ruter" / f"{key}.json").write_text(json.dumps(cs, ensure_ascii=False, separators=(",", ":")))
    indeks = {"dlat": DLAT, "dlon": DLON, "ruter": {k: len(v) for k, v in sorted(ruter.items())},
              "kilder": d["kilder"], "laget": d.get("laget")}
    (ut / "indeks.json").write_text(json.dumps(indeks, ensure_ascii=False, indent=0))
    print(f"{sum(len(v) for v in ruter.values())} klatringer i {len(ruter)} ruter")


if __name__ == "__main__":
    main()
