# Cognitive Test Battery – SDCO

Studiespecifikt digitalt kognitivt testbatteri udviklet til forskningsbrug ved Steno Diabetes Center Odense (SDCO).

Applikationen er udviklet i Python, HTML, CSS og JavaScript og kan hostes på Render med Gunicorn. Undersøgelsen gennemføres direkte i deltagerens browser uden installation af software.

## Cognitive tests

Applikationen indeholder fire kognitive tests:

1. Corsi Block Tapping
2. Trail Making Test (Part A and B)
3. Flanker Task
4. Picture Sequence Memory

Alle tests indeholder prøveforsøg inden den egentlige test. Teststimuli, sekvenser og tidsintervaller er studiespecifikke og standardiserede.

## Features

- Browserbaseret applikation.
- Understøttelse af computer, tablet og mobiltelefon.
- Validering af deltagernumre.
- Unikt sessions-ID for hver gennemførsel.
- Automatisk lagring af testbesvarelser.
- Registrering af reaktionstider og korrekte svar.
- Registrering af enhed, operativsystem og browser.
- SQLite-database med automatisk Excel-eksport.
- Understøttelse af samtidige deltagere.
- Ingen visning af testresultater til deltageren.

## Repository structure

```
.
├── app.py
├── requirements.txt
├── README.md
├── sdco_logo_farve_png_rgb.png
└── tilladte_deltagernumre.txt
```

## Requirements

- Python 3
- Gunicorn

Python-applikationen anvender primært standardbiblioteket og kræver ikke Flask eller Django.

## Deployment on Render

Opret en Web Service på Render og forbind den til GitHub-repositoriet.

### Build Command

```
pip install -r requirements.txt
```

### Start Command

```
gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120
```

### Health Check Path

```
/health
```

Anvend én Gunicorn-worker, da samtidige database- og Excel-skrivninger koordineres med en trådlås inden for samme proces.

## Persistent storage

For at bevare data mellem genstarter og redeployments skal der konfigureres en Persistent Disk på Render.

Mount Path:

```
/var/data
```

Environment Variable:

```
DATA_DIR=/var/data
```

Uden permanent disk kan gemte data gå tabt ved genstart eller redeployment.

## Participant IDs

Tilladte deltagernumre angives i filen `tilladte_deltagernumre.txt`.

Eksempel:

```
1001
1002
1003
1004
```

Deltagernumrene kontrolleres på serveren.

Hvis deltagerlisten er tom, accepterer applikationen alle deltagernumre med gyldigt format.

## Data storage

Applikationen genererer automatisk følgende filer:

```
cognitive_results/
├── autosave_responses_v4.sqlite3
└── results.xlsx
```

Ved anvendelse af `DATA_DIR` gemmes filerne direkte i den angivne mappe.

SQLite-databasen fungerer som den primære datakilde, mens Excel-filen automatisk opdateres på baggrund af databasen.

## Recorded variables

| Variable | Description |
|---|---|
| id | Participant ID |
| test | Cognitive test |
| tid | Response timestamp |
| stimulus | Presented stimulus |
| response | Participant response |
| correct | Response correctness |
| elapsed_ms | Elapsed time or reaction time in milliseconds, depending on the test |
| input_method | Input method |
| trial | Trial or sequence position |
| round | Test round |
| device | Device type |
| operating | Operating system |
| browser | Browser |
| total_duration | Total test battery duration in milliseconds |
| row_type | Observation type |
| stop_reason | Reason for test termination, if recorded on the exported row |
| session | Unique session ID |

Excel-filen indeholder individuelle responsobservationer. SQLite-databasen indeholder desuden testopsummeringer.

## API endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Cognitive test application |
| GET | `/health` | Application health check |
| GET | `/check` | Participant ID validation |
| POST | `/save` | Automatic storage of test responses |

## Data protection

Applikationen er designet til at anvende pseudonyme deltagernumre frem for direkte personidentificerende oplysninger såsom navn og CPR-nummer.

Pseudonymiserede forskningsdata kan fortsat være personoplysninger. Hosting, adgangskontrol, datalagring og informationssikkerhed skal derfor godkendes institutionelt inden egentlig dataindsamling.

## Development status

- Version: 2.1
- Status: Research prototype
- Deployment: Render / Gunicorn
- Clinical validation: Not validated
- Production security validation: Pending
- Render deployment testing: Pending

## Institution

Steno Diabetes Center Odense (SDCO)

Odense University Hospital (OUH), Denmark.
