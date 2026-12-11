# Status og videre arbeid (11.12.2026)

## Forside og navn
- verktoy.utholden.no har en forside med de tre verktøyene. «Utholden» står øverst på alle sidene.
- Rittanalyse heter nå Rittplanlegger og ligger på /rittplanlegger/. Rittplanlegger for lag heter Lagplanlegger.

## Rittplanlegger (tidligere Rittanalyse)
- `main`: versjon 1.4 (energi, karbo og væske; varme trekker ned kapasiteten).
- `utvikling`: 1.4 + «Margin i klatringene» i stedet for «Krav mot kraftkurven», med en setning som peker ut klatringene der planen ligger på grensen.

- «Hent fra filer» under «Min rytterprofil»: leser .fit, .zip (Garmin), .gz (Strava), GPX og TCX i nettleseren, finner beste watt for 5 sek–60 min og tid og snittwatt i bevegelse, og foreslår de tre hardeste øktene som ritt. Brukeren godtar før noe legges inn. Testet av Mats med egen Birken-fil (4:09, 202 W).

## Lagplanlegger
- 2.0 (test), vises som «kommer» på forsiden. Neste: karbo og væske per rytter, varmetrekket fra Rittplanleggeren.

## Notert, ikke besluttet
- Klatretabellen som plan (tid + watt) og margin, med «maks du tåler» bak «vis mer».
- Valgfri kobling til intervals.icu (gratis API, krever OAuth og personvernerklæring).
- Instruksjon om snittwatt eller NP for tidligere ritt.
- Kort for rittdagen og GPX med punkter ved klatringene.
- Valg for tilvenning til varme; luftfuktighet.
- Kalibrering av rulle/rekke i lagplanleggeren; tidsestimat på fin høydeprofil.

## Segmentsøk (arbeidsnavn)
- Plan i Claude-dokumentet «Segmentsøk (arbeidsnavn)». Pilot rundt Kongsvinger. Segmentdata deles åpent under ODbL.

## Repo
- Plan: ett felles repo `utholden` med mapper per app og en felles motor. Ikke startet.
