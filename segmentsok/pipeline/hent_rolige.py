"""Henter trafikkmengde (ÅDT), fartsgrenser og gang- og sykkelveier fra NVDB for «Rolige veier».

Bruk: python3 pipeline/hent_rolige.py --fylke 34        (skriver ~/segdata/rolig_34/)
      python3 pipeline/hent_rolige.py --fylke 3,32      (Oslo og Akershus, ~/segdata/rolig_3_32/)
Veglenkene (veglenker.jsonl) kommer fra hent_data.py for samme fylke.
Nedlastingen kan avbrytes og startes igjen.
"""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import hent_data as h

ap = argparse.ArgumentParser()
ap.add_argument("--fylke", required=True, help="fylkesnummer, f.eks. 34, eller flere med komma: 3,32")
ap.add_argument("--ut", default=None, help="mappe (standard ~/segdata/rolig_<fylke>)")
a = ap.parse_args()
ut = Path(a.ut or Path.home() / "segdata" / ("rolig_" + a.fylke.replace(",", "_")))
ut.mkdir(parents=True, exist_ok=True)
u = {"fylke": a.fylke, "srid": 5973, "antall": 1000}
# 540 Trafikkmengde (ÅDT), 105 Fartsgrense
h.hent_sider(f"{h.NVDB}/vegobjekter/api/v4/vegobjekter/540", {**u, "inkluder": "egenskaper,lokasjon"}, ut / "adt.jsonl")
h.hent_sider(f"{h.NVDB}/vegobjekter/api/v4/vegobjekter/105", {**u, "inkluder": "egenskaper,lokasjon"}, ut / "fart.jsonl")
# Gang- og sykkelveier: veinett for trafikantgruppe G
h.hent_sider(f"{h.NVDB}/vegnett/api/v4/veglenkesekvenser/segmentert", {**u, "trafikantgruppe": "G"}, ut / "gs.jsonl")
