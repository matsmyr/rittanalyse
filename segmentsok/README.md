# Segmentsøk (arbeidsnavn) – pilot rundt Kongsvinger

Skript som lager en liste over klatringer innen 50 km fra Kongsvinger. Rådata lagres utenfor repoet.

1. `python3 pipeline/hent_data.py` – henter veinett og vegdekke (NVDB), terrenghøyde (Kartverket, 10 m) og veier fra OpenStreetMap.
2. `python3 pipeline/finn_klatringer.py` – setter sammen veiene, legger på høyde og finner klatringene med samme regler som Rittanalyse.

Krever Python 3 med `requests`, `numpy`, `rasterio` og `pyproj`.

Kilder: NVDB, Statens vegvesen (NLOD) · Kartverket DTM (CC BY 4.0) · OpenStreetMap (ODbL).

## Siden
`index.html` viser klatringene fra `klatringer.json` (laget av `finn_klatringer.py`). Siden gjør ingen nettverkskall utenom å hente sin egen datafil.
