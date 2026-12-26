# Segmentsøk (arbeidsnavn)

Finner klatringer i veinettet og viser dem på kart. Dekker hele Norge. Rådata lagres utenfor repoet.

## Hele Norge
```
python3 pipeline/hent_data.py --norge                 # ~3 timer, ~15 GB i ~/segdata/norge
python3 pipeline/del_blokker.py ~/segdata/norge        # blokker på 80 x 80 km med 35 km buffer
for b in ~/segdata/norge/blokker/*/; do python3 pipeline/finn_klatringer.py --data $b --prosesser 3; done
python3 pipeline/lag_ruter.py ~/segdata/norge/blokker/*/klatringer.json data
cd .. && sh segmentsok/pipeline/publiser_data.sh "Hele Norge"   # fra roten av repoet
```
Blokkene trengs fordi hele landet ikke får plass i minnet på én gang (Innlandet alene bruker ~6 GB).

1. `python3 pipeline/hent_data.py --fylke 34` og `--fylke 3,32` (Oslo og Akershus sammen, så veier over grensen henger sammen) – henter veinett og vegdekke (NVDB), terrenghøyde (Kartverket, 10 m) og veier med underlag fra OpenStreetMap (via Overture Maps, leses rett fra Amazon S3).
2. `python3 pipeline/finn_klatringer.py --data ~/segdata/fylke34` (og `~/segdata/fylke3_32`) – setter sammen veiene, legger på høyde og underlag og finner klatringene. Underlaget kommer fra NVDB, og fra OpenStreetMap der NVDB mangler det. `--uten-osm` gir bare NVDB, til sammenligning.
3. `python3 pipeline/lag_ruter.py ~/segdata/fylke34/klatringer.json ~/segdata/fylke3_32/klatringer.json data` – deler klatringene i kartruter som siden laster etter behov.

4. `sh segmentsok/pipeline/publiser_data.sh "kort beskrivelse"` (fra roten av repoet) – legger `data/` ut på grenen `segmentsok-data` som én commit som erstatter den forrige, og starter publiseringen.

Nedlastingen kan avbrytes og startes igjen. `--norge` henter alle fylkene samlet (~/segdata/norge), så veier over fylkesgrensene henger sammen. Uten `--fylke` eller `--norge` hentes 50 km rundt Kongsvinger (piloten).

## Rolige veier
Egen visning (`rolige/index.html`) som farger veiene etter trafikk. Bruker veglenkene fra `hent_data.py` og i tillegg trafikkmengde, fartsgrenser og gang- og sykkelveier fra NVDB:
```
python3 pipeline/hent_rolige.py --fylke 34
python3 pipeline/hent_rolige.py --fylke 3,32
python3 pipeline/hent_rolige.py --fylke 56   # Finnmark; veglenker/vegdekke/osm kan tas ut av ~/segdata/norge
python3 pipeline/lag_rolige.py data/rolig ~/segdata/fylke34/veglenker.jsonl,~/segdata/fylke3_32/veglenker.jsonl \
  --adt ~/segdata/rolig_34/adt.jsonl,~/segdata/rolig_3_32/adt.jsonl \
  --fart ~/segdata/rolig_34/fart.jsonl,~/segdata/rolig_3_32/fart.jsonl \
  --gs ~/segdata/rolig_34/gs.jsonl,~/segdata/rolig_3_32/gs.jsonl \
  --dekke ~/segdata/fylke34/vegdekke.jsonl,~/segdata/fylke3_32/vegdekke.jsonl \
  --osm ~/segdata/fylke34/osm,~/segdata/fylke3_32/osm
```
Underlaget finnes på samme måte som for klatringene (NVDB, ellers OpenStreetMap). Tar ~5 min.
Regler (antakelser): 500 kjøretøy i døgnet (ÅDT) eller færre = rolig, 501–2 000 = middels, over 2 000 = travel. Minst 25 % lange kjøretøy gir ett hakk travlere. Kommunale veier uten måling: rolig ved fartsgrense 60 eller lavere, ellers middels. Riks- og fylkesveier uten måling: travel. Private veier og skogsbilveier: rolig. Resultatet legges i `data/rolig/` og publiseres sammen med klatringene.

## Hvor dataene ligger
Klatringsdataene ligger ikke i `main`, men på grenen `segmentsok-data`. Den har bare én commit, som byttes ut hver gang, så repoet ikke fylles med gamle kopier (hele Norge er ~100 MB). Koden og endringene i den ligger i `main` som vanlig. Workflowen `.github/workflows/pages.yml` henter begge og publiserer siden. For å teste lokalt: kjør pipelinen, eller hent dataene med `git fetch origin segmentsok-data && git archive origin/segmentsok-data segmentsok/data | tar -x` (mappen er ignorert av git).

Krever Python 3 med `requests`, `numpy`, `rasterio`, `pyproj`, `pyarrow` og `shapely`.

Kilder: NVDB, Statens vegvesen (NLOD) · Kartverket DTM (CC BY 4.0) · OpenStreetMap-bidragsytere via Overture Maps (ODbL).

## Siden
`index.html` viser et kart (Leaflet, lagt i `lib/`) med Kartverkets topokart i gråtone som bakgrunn. Brukeren trykker for å velge sted og radius. Siden henter bare kartbilder fra Kartverket og sine egne datafiler i `data/`. Brukerens data sendes ingen steder.
