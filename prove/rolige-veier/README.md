# Prøve: rolige veier

Ikke publisert. hent.py henter ÅDT (540), fartsgrense (105) og gang- og sykkelveier fra NVDB rundt Kongsvinger. klass.py lager rolig.json. index.html viser kartet (kopier inn segmentsok/lib og rolig.json, og server over http).

Regel (antakelse): ÅDT under 500 = rolig, 500–2000 = middels, over 2000 = travel. 25 % eller flere lange kjøretøy gir ett hakk opp. Kommunale veier uten ÅDT regnes som rolige ved fartsgrense 60 eller lavere. Private veier og skogsbilveier regnes som rolige.
