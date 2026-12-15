# Utholden-verktøy – instruksjoner for Claude

Mats er produkteier, ikke utvikler, og ny på GitHub. Forklar tekniske steg enkelt og ett om gangen.

## Verktøyene i dette repoet
- Alt publiseres på GitHub Pages fra `main` via GitHub Actions (verktoy.utholden.no). «Utholden» er navnet som står øverst på alle sidene og lenker til forsiden.
- `index.html` – forsiden: Utholden med tre verktøy (Rittplanlegger, Segmentsøk, Lagplanlegger som «kommer», uten lenke).
- `rittplanlegger/index.html` – Rittplanlegger (én rytter, merket «test» til modellen er sjekket mot flere ryttere), tidligere «Rittanalyse» på rotadressen. Lagrede profiler ligger i localStorage under `rittanalyse.v2`; ikke endre nøkkelen.
- `lag/index.html` – Lagplanlegger (versjon 2.0 test, ikke ferdig; ikke lenket fra forsiden).
- `beta/` – skrinlagt kode («Mål og avstand»), med instruksjon for å legge den inn igjen.
- `segmentsok/` – Segmentsøk (test): klatringer på kart, og visningen «Rolige veier» i `segmentsok/rolige/`. Se `segmentsok/README.md`. Klatringsdataene (`segmentsok/data/`) ligger ikke i `main`, men på grenen `segmentsok-data`, som overskrives ved hver ny kjøring. Nettsiden publiseres av `.github/workflows/pages.yml`, som setter sammen `main` og dataene.
- `felles/utholden.css` – felles stil (farger, topp, tavle, faner, knapper) for forsiden, Lagplanlegger og Segmentsøk. Rittplanleggeren har sin egen kopi for å være én selvstendig fil; endres farger eller skrift, oppdater begge.
- `docs/` – status, beslutninger og videre planer.

## Prinsipper
- Modellene bygger på forskning, med kildene åpent i appens kildeliste. Antakelser merkes som antakelser.
- Ingen data sendes noe sted. Alt regnes ut i nettleseren. Ingen nettverkskall fra sidene, med ett unntak: Segmentsøk henter bakgrunnskart fra Kartverket.
- Enkelt for nye brukere. Avanserte data er valgfrie, og målte data går foran FTP.
- Grensesnittet er på norsk. Bruk «klatring» om bakker og «stigning» om bratthet.
- Ingen produktanbefalinger (gels, sportsdrikke) – bare g karbo og liter væske per time.
- Versjonsnummer endres bare når Mats ber om det.
- Test i nettleser (Playwright) før levering, og si tydelig fra om det som ikke er testet.

## Arbeidsflyt
- `main` er det som ligger ute. Jobb på en egen gren (`utvikling`), og flett inn i `main` bare når Mats sier ja.
- Ingen personlige data (vekt, rittresultater, helse) i repoet – det er offentlig.
