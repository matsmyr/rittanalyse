# Treningsplanlegger (privat prøve)

Ikke lenket fra forsiden og ikke i `main`. Alt regnes i nettleseren og lagres i `localStorage`.
Personlige planer (vekt, tester, egne tall) legges aldri i repoet. De lastes inn med «Hent fra fil».

## Hva den kan
- Perioder med mål (fremgang, vektnedgang, holde formen, restitusjon), rytme 3:1 / 2:1 / jevn (lette uker = deload) og enten egen ukemal eller automatisk forslag ut fra timer, intensitetsfordeling, styrke og alternativ trening.
- Ukemaler, minimumsuke (fest/reise), økter med aktivitet, minutter, intensitet, tid på dagen, km, kcal og innhold.
- Regler som varsler (to harde dager / løpedager / styrkedager på rad, sykkel og styrke samme dag, høyst X løpeøkter, høyst X harde dager, høyst X % økning i løpe-km).
- Tester, ritt, camp og reiser, timemål per år og aktivitet, vektmål med tempo.

## To formater i localStorage

### 1. `utholden.treningsuke.v1` – leses av Middagsplanleggeren
Skrives for inneværende uke hver gang planen lagres eller siden åpnes.

```json
{ "days": [ [ {"type":"sykkel","int":2,"min":75,"kcal":0,"when":"for"} ], ... 7 dager, mandag først ],
  "uke": "2026-12-14", "periode": "off", "kilde": "treningsplanlegger" }
```
- `type`: sykkel | lop | ski | styrke | svom | ga | annet (stakemaskin sendes som `ski`).
- `int`: 0 rolig, 1 moderat, 2 hard.
- `when`: `"etter"` hvis økta er på kvelden (etter middag), ellers `"for"`.
- `periode` (tillegg): `off` (vektnedgang), `grunn`, `sesong` eller `vedl`. Lette uker i en vektnedgangsperiode sendes som `vedl` (deload på vedlikehold).

### 2. `trening.v1` – hele planen
Inneholder `perioder`, `uker`, `maler`, `hendelser`, `timemaal`, `vektmaal`, `regler`, `notater`, `kg` og en utregnet `dager`:

```json
"dager": { "2026-12-15": { "trening": "hard", "maal": "prestasjon", "middag": "etter", "kcal": 900,
           "okter": [ {"type":"sykkel","min":75,"km":0,"int":"hard","tid":"ettermiddag","kcal":700,"notat":""} ] } }
```
- `trening`: hvile | rolig | hard | lang. `maal`: prestasjon | restitusjon | underskudd. `middag`: for | etter.
- Dager utenfor planen finnes ikke i `dager`.

Regler for dagstype og mål står i fanen «Metode og kilder».
