from storage import *

logo_data = ('data:image/png;base64,' + base64.b64encode(LOGO_PATH.read_bytes()).decode('ascii')) if LOGO_PATH.is_file() else ''
PAGE = (BASE_DIR / "templates/index.html").read_text(encoding="utf-8").replace("__LOGO__", logo_data).encode("utf-8")

class Receiver(BaseHTTPRequestHandler):
    def _send(self, status, body, ctype):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ('/', '/index.html'):
            self._send(200, PAGE, 'text/html; charset=utf-8')
        elif parsed.path in ('/static/style.css', '/static/app.js'):
            name = parsed.path.rsplit('/', 1)[-1]
            ctype = 'text/css' if name.endswith('.css') else 'application/javascript'
            self._send(200, (BASE_DIR / 'static' / name).read_bytes(), ctype + '; charset=utf-8')
        elif parsed.path == '/check':
            # Er nummeret tilladt, og er det allerede brugt? (Listen sendes aldrig til browseren.)
            pid = urllib.parse.parse_qs(parsed.query).get('pid', [''])[0].strip().upper()
            allowed = exists = False
            if PID_RE.match(pid):
                allow_list = load_allowed()
                allowed = (not allow_list) or pid in allow_list
                if allowed:
                    with LOCK, connect() as db:
                        exists = db.execute('SELECT 1 FROM sessions WHERE participant_id=? LIMIT 1',
                                            (pid,)).fetchone() is not None
            self._send(200, json.dumps({'allowed': allowed, 'exists': exists}).encode(),
                       'application/json; charset=utf-8')
        else:
            self._send(404, b'Not found', 'text/plain; charset=utf-8')

    def do_POST(self):
        if self.path != '/save':
            return self._send(404, b'{}', 'application/json')
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 3_000_000:
                raise ValueError('Ugyldig størrelse på data')
            data = json.loads(self.rfile.read(length))
            pid, sid, rows = data.get('participant_id'), data.get('session_id'), data.get('rows')
            if not isinstance(pid, str) or not PID_RE.match(pid) or not isinstance(rows, list):
                raise ValueError('Ugyldigt deltagernummer eller svar')
            if not isinstance(sid, str) or not SID_RE.match(sid):
                raise ValueError('Ugyldigt sessions-id')
            if not all(isinstance(r, dict) for r in rows):
                raise ValueError('Ugyldigt svar')
            with LOCK, connect() as db:
                db.execute('BEGIN IMMEDIATE')
                existing = db.execute('SELECT participant_id FROM sessions WHERE session_id=?',
                                      (sid,)).fetchone()
                if existing and existing[0] != pid:
                    raise ValueError('Sessionen tilhører et andet deltagernummer')
                allow_list = load_allowed()
                # En allerede startet session må gerne gemme færdig, selv hvis listen ændres undervejs.
                if allow_list and pid not in allow_list and not existing:
                    raise ValueError('Deltagernummeret er ikke på listen over tilladte numre')
                for idx, row in enumerate(rows):
                    db.execute('''INSERT OR REPLACE INTO responses
                        (session_id,row_index,participant_id,row_json) VALUES (?,?,?,?)''',
                        (sid, idx, pid, json.dumps(row, ensure_ascii=False)))
                db.execute('''INSERT INTO sessions(session_id,participant_id,completed_at,total_duration_ms,device_json)
                    VALUES(?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET
                    completed_at=excluded.completed_at,total_duration_ms=excluded.total_duration_ms,
                    device_json=excluded.device_json''',
                    (sid, pid, data.get('completed_at'), data.get('total_duration_ms'),
                     json.dumps(data.get('device', {}), ensure_ascii=False)))
                db.commit()                       # data er nu sikkert gemt
                excel_ok = try_refresh_excel(db)  # må ikke vælte svaret
            body = json.dumps({'ok': True, 'saved_rows': len(rows), 'excel_updated': excel_ok}).encode()
            status = 200
        except Exception as exc:
            body = json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False).encode('utf-8')
            status = 500
        self._send(status, body, 'application/json; charset=utf-8')

    def log_message(self, *args): pass


