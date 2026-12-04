"""Studiespecifikt kognitivt testbatteri – Flask/Render demonstration."""
from pathlib import Path
from flask import Flask, request, jsonify, Response
from werkzeug.exceptions import RequestEntityTooLarge
import base64, contextlib, json, os, re, sqlite3, threading, time, urllib.parse, uuid, webbrowser, zipfile
from xml.sax.saxutils import escape as xml_escape

BASE_DIR = Path(__file__).resolve().parent
LOGO_PATH = BASE_DIR / "assets" / "sdco_logo.png"
RESULTS_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR / "cognitive_results")))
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
# Prioritet: eksplicit filsti, Render Secret File, lokal fil, datamappe.
ALLOWED_IDS = re.split(r"[,;\s]+", os.environ.get("ALLOWED_IDS", ""))

def participant_file():
    explicit = os.environ.get("ALLOWED_IDS_FILE")
    if explicit:
        return Path(explicit).expanduser().resolve()
    candidates = [Path("/etc/secrets/tilladte_deltagernumre.txt"),
                  BASE_DIR / "tilladte_deltagernumre.txt",
                  RESULTS_DIR / "tilladte_deltagernumre.txt"]
    return next((p for p in candidates if p.is_file()), candidates[1])

ALLOWED_IDS_FILE = participant_file()


def parse_allowed():
    """Returnerer (gyldige numre som store bogstaver, liste over ugyldige poster)."""
    raw = [str(x) for x in ALLOWED_IDS]
    try:
        path = participant_file()
        if path.is_file():
            for line in path.read_text(encoding='utf-8-sig').splitlines():
                raw += re.split(r'[;,\t]+', line.split('#', 1)[0])
    except (OSError, UnicodeError) as exc:
        print(f'ADVARSEL: Kunne ikke læse {path} ({exc})', flush=True)
        return set(), []
    valid, invalid = set(), []
    for item in raw:
        item = item.strip().upper()
        if not item: continue
        (valid.add(item) if PID_RE.match(item) else invalid.append(item))
    return valid, invalid


def load_allowed():
    return parse_allowed()[0]


valid_ids, invalid_ids = parse_allowed()
print(f"Deltagerfil: {participant_file()}", flush=True)
print(f"Fil fundet: {participant_file().is_file()}", flush=True)
print(f"Gyldige deltagernumre: {len(valid_ids)}; ugyldige: {len(invalid_ids)}", flush=True)
if not valid_ids:
    print("ADVARSEL: Ingen gyldige deltagernumre; nye deltagere afvises.", flush=True)

# ---------------------------------------------------------------- database
def connect():
    # closing() sikrer, at forbindelsen lukkes (sqlite3's egen "with" lukker den ikke).
    return contextlib.closing(sqlite3.connect(DB_FILE, timeout=20))

# SQLite er den varige kilde. Excel genopbygges atomisk herfra, så et svar
# aldrig markeres som gemt, før data er sikkert lagret.
with connect() as db:
    # Hver gennemførsel har sit eget session_id, så to deltagere, der ved en fejl
    # indtaster samme nummer, aldrig overskriver hinanden.
    db.execute('''CREATE TABLE IF NOT EXISTS responses (
        session_id TEXT NOT NULL, row_index INTEGER NOT NULL,
        participant_id TEXT NOT NULL, row_json TEXT NOT NULL,
        PRIMARY KEY(session_id,row_index))''')
    db.execute('''CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY, participant_id TEXT NOT NULL,
        completed_at TEXT, total_duration_ms INTEGER, device_json TEXT)''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_sessions_pid ON sessions(participant_id)')
    db.commit()


def csv_record(pid, sid, row, meta, duration):
    ua = str(meta.get('user_agent', ''))
    name = str(row.get('test', ''))
    if name == 'trail_making': name += '_' + str(row.get('part', ''))
    value = row.get('response_direction', row.get('response', ''))
    stimulus = row.get('stimulus', '')
    if isinstance(value, (list, dict)): value = json.dumps(value, ensure_ascii=False)
    if isinstance(stimulus, (list, dict)): stimulus = json.dumps(stimulus, ensure_ascii=False)
    return {
