# Treningsplanlegger (privat prøve)

Ikke lenket fra forsiden og ikke i `main`. Alt regnes i nettleseren og lagres i `localStorage` under nøkkelen `trening.v1`.

## Felles format med Middagsplanleggeren

Middagsplanleggeren (`middag/`) ligger på samme adresse (origin) og kan lese `localStorage["trening.v1"]`.
Den trenger bare feltet `dager`, som Treningsplanleggeren skriver på nytt hver gang planen lagres:

```json
{
  "v": 1,
  "kg": 75,
  "perioder": [ ... ],
  "uker": { "2026-12-14": { "maal": "tekst", "okter": [ ... ] } },
  "dager": {
    "2026-12-15": {
      "trening": "hard",
      "maal": "prestasjon",
      "middag": "etter",
      "kcal": 900,
      "okter": [ { "type": "sykkel", "min": 75, "int": "hard", "tid": "ettermiddag", "kcal": 700 } ]
    }
  },
  "oppdatert": "2026-12-13T16:30:00.000Z"
}
```

- Nøkkel i `dager`: dato `ÅÅÅÅ-MM-DD` (lokal tid).
- `trening`: `hvile` | `rolig` | `hard` | `lang` – samme verdier som Middagsplanleggerens «Trening».
- `maal`: `prestasjon` | `restitusjon` | `underskudd` – samme verdier som Middagsplanleggerens mål per dag.
- `middag`: `for` | `etter` – om middagen kommer før eller etter dagens økt(er).
- `kcal`: anslått energi brukt på trening (netto, over hvile), kan erstattes av kJ fra wattmåler.
- `okter`: detaljer, valgfritt å bruke.

Dager uten økter har `trening: "hvile"`. Datoer utenfor planen finnes ikke i `dager`; da bruker Middagsplanleggeren sine egne valg.

Regler for dagstype og mål står i fanen «Metode og kilder».
