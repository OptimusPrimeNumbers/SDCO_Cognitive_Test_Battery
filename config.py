from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import base64, contextlib, json, os, re, sqlite3, threading, time, urllib.parse, uuid, webbrowser, zipfile
from xml.sax.saxutils import escape as xml_escape

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / 'assets' / 'sdco_logo.png'
RESULTS_DIR = BASE_DIR / 'cognitive_results'
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_FILE = RESULTS_DIR / 'results.xlsx'
DB_FILE = RESULTS_DIR / 'autosave_responses_v4.sqlite3'
LOCK = threading.Lock()
COLUMNS = ['id','test','tid','stimulus','response','correct','elapsed_ms',
           'input_method','trial','round','device','operating','browser',
           'total_duration','row_type','stop_reason','session']
PID_RE = re.compile(r'^[A-Z0-9_-]{1,32}$')   # deltagernummer indtastet af deltageren
SID_RE = re.compile(r'^S[A-Z0-9]{3,63}$')    # unikt id pr. gennemførsel (genereres af browseren)

# ---- Tilladte deltagernumre -------------------------------------------------
# Kun numre på listen kan starte og gemme en test. Listen kan angives her og/eller
# i tekstfilen nedenfor (ét nummer pr. linje, evt. flere adskilt af komma/semikolon;
# tomme linjer og tekst efter # ignoreres; ingen overskriftsrække).
# Filen læses forfra ved hvert tjek, så du kan tilføje numre uden at genstarte.
# Er begge tomme, accepteres alle numre med gyldigt format (der vises en advarsel).
ALLOWED_IDS = []        # fx ['1001', '1002', 'A-17']
ALLOWED_IDS_FILE = BASE_DIR / 'tilladte_deltagernumre.txt'


def parse_allowed():
    """Returnerer (gyldige numre som store bogstaver, liste over ugyldige poster)."""
    raw = [str(x) for x in ALLOWED_IDS]
    try:
        if ALLOWED_IDS_FILE.is_file():
            for line in ALLOWED_IDS_FILE.read_text(encoding='utf-8-sig').splitlines():
                raw += re.split(r'[;,\t]+', line.split('#', 1)[0])
    except OSError as exc:
        print(f'ADVARSEL: Kunne ikke læse {ALLOWED_IDS_FILE} ({exc})')
    valid, invalid = set(), []
    for item in raw:
        item = item.strip().upper()
        if not item: continue
        (valid.add(item) if PID_RE.match(item) else invalid.append(item))
    return valid, invalid


def load_allowed():
    return parse_allowed()[0]


