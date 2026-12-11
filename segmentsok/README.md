# Segmentsøk (arbeidsnavn)

Finner klatringer i veinettet og viser dem på kart. Dekker foreløpig Innlandet. Rådata lagres utenfor repoet.

1. `python3 pipeline/hent_data.py --fylke 34` – henter veinett og vegdekke (NVDB), terrenghøyde (Kartverket, 10 m) og veier fra OpenStreetMap.
2. `python3 pipeline/finn_klatringer.py --data ~/segdata/fylke34` – setter sammen veiene, legger på høyde og finner klatringene med samme regler som Rittanalyse.
3. `python3 pipeline/lag_ruter.py ~/segdata/fylke34/klatringer.json data` – deler klatringene i kartruter som siden laster etter behov.

Uten `--fylke` hentes 50 km rundt Kongsvinger (piloten). Nedlastingen kan avbrytes og startes igjen.

Krever Python 3 med `requests`, `numpy`, `rasterio` og `pyproj`.

Kilder: NVDB, Statens vegvesen (NLOD) · Kartverket DTM (CC BY 4.0) · OpenStreetMap (ODbL).

## Siden
`index.html` viser et kart (Leaflet, lagt i `lib/`) med Kartverkets topokart i gråtone som bakgrunn. Brukeren trykker for å velge sted og radius. Siden henter bare kartbilder fra Kartverket og sine egne datafiler i `data/`. Brukerens data sendes ingen steder.
