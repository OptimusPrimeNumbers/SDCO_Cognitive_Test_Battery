# Cognitive Test Battery

Studiespecifik kognitiv testapplikation med dansk brugerflade. Lokal demonstration, ikke klinisk valideret og ikke beregnet til internetdrift.

## Tests

- Corsi Block Tapping (forward)
- Trail Making Test (A og B)
- Flanker (20 forsøg)
- Picture Sequence Memory (3 runder)

Stimuli, rækkefølge og timing er bevaret fra originalkoden. Prøveforsøg indgår ikke i resultaterne.

## Installation og start

Kræver Python 3.9+ og en moderne browser. Ingen eksterne pakker.

```bash
python app.py
```

Browseren åbnes automatisk på localhost med en ledig port. Stop med Ctrl+C. Kør fra terminalen, ikke som en enkelt notebook-celle.

Kopiér `tilladte_deltagernumre.example.txt` til `tilladte_deltagernumre.txt` for at begrænse adgangen til fiktive demo-ID'er. Uden en udfyldt liste accepteres alle ID'er med gyldigt format (som i originalen). Listen er ikke autentifikation.

Placér eventuelt et godkendt logo i `assets/sdco_logo.png`. Logoet er ikke medleveret.

## Struktur

- `app.py`: start af lokal server
- `config.py`: stier, kolonner og deltager-ID-konfiguration
- `server.py`: HTTP-endpoints `/`, `/check` og `/save`
- `storage.py`: SQLite og Excel-eksport
- `templates/index.html`: HTML
- `static/style.css`: layout
- `static/app.js`: testprotokol og autosave

## Data

`cognitive_results/` oprettes automatisk. SQLite (`autosave_responses_v4.sqlite3`) er den primære datakilde og indeholder svar og opsummeringer. Excel (`results.xlsx`) indeholder kun RESPONSE-rækker. Begge filer samt deltagerlisten er udelukket fra Git. Browserens events og pausevarighed sendes, men gemmes ikke særskilt af den oprindelige backend.

## Sikkerhed og begrænsninger

Kun lokal demonstration med syntetiske data. GitHub er til kildekode, ikke deltagerdata. GitHub Pages kan ikke køre Python-backend. Før forskningsdrift kræves godkendt hosting, autentifikation, adgangskontrol, TLS, sikker datalagring og validering af testprotokol og timing på tværs af enheder. Emoji-visning kan variere med operativsystem. Ingen licens er valgt; afklar rettigheder med institutionen før offentliggørelse.
