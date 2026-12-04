from config import *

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
      'id': pid, 'test': name, 'tid': row.get('timestamp', ''),
      'stimulus': stimulus, 'response': value, 'correct': row.get('correct', ''),
      'elapsed_ms': row.get('elapsed_ms', row.get('reaction_time_ms', '')),
      'input_method': row.get('input_method', ''),
      'trial': row.get('trial', row.get('sequence_position', row.get('position', ''))),
      'round': row.get('round', ''),
      'device': ('mobile' if 'iPhone' in ua or 'Mobile' in ua else 'tablet' if 'iPad' in ua or 'Tablet' in ua else 'computer'),
      'operating': ('Windows' if 'Windows' in ua else 'Android' if 'Android' in ua else 'Apple' if 'Mac' in ua or 'iPhone' in ua or 'iPad' in ua else 'other'),
      'browser': ('Edge' if 'Edg/' in ua else 'Firefox' if 'Firefox/' in ua else 'Chrome' if 'Chrome/' in ua else 'Safari' if 'Safari/' in ua else 'other'),
      'total_duration': duration if duration is not None else '',
      'row_type': row.get('row_type', ''), 'stop_reason': row.get('stop_reason', ''),
      'session': sid
    }


# ------------------------------------------------------------------- Excel
def excel_column(n):
    label = ''
    while n:
        n, remainder = divmod(n - 1, 26)
        label = chr(65 + remainder) + label
    return label


def excel_cell(value, ref, header=False):
    if value is None: value = ''
    if isinstance(value, bool): value = int(value)
    if not header and isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}" s="1"><v>{value}</v></c>'
    # Deltager-id, tidsstempler og kategorier bevares som tekst.
    content = xml_escape(str(value), {'"': '&quot;', "'": '&apos;'})
    return f'<c r="{ref}" t="inlineStr" s="{2 if header else 0}"><is><t xml:space="preserve">{content}</t></is></c>'


def write_excel_atomic(records):
    # Standardkompatibel XLSX kun med standardbiblioteket. Atomisk erstatning sikrer,
    # at en afbrudt skrivning ikke ødelægger den forrige fil.
    all_data = [dict(zip(COLUMNS, COLUMNS))] + records
    xml_rows = []
    for row_number, item in enumerate(all_data, 1):
        cells = ''.join(excel_cell(item.get(col, ''), f'{excel_column(j)}{row_number}',
                                   header=(row_number == 1))
                        for j, col in enumerate(COLUMNS, 1))
        xml_rows.append(f'<row r="{row_number}">{cells}</row>')
    last_col = excel_column(len(COLUMNS))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
             'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
             '<sheetFormatPr defaultRowHeight="17"/>'
             '<cols><col min="1" max="1" width="23" customWidth="1"/>'
             '<col min="2" max="17" width="19" customWidth="1"/></cols>'
             '<sheetData>' + ''.join(xml_rows) + '</sheetData>'
             f'<autoFilter ref="A1:{last_col}{len(all_data)}"/>'
             '</worksheet>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
             '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
             '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Testsvar" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
               '</Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill>'
              '<fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF54720A"/></patternFill></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0"/></cellXfs>'
              '</styleSheet>')
    tmp = RESULTS_DIR / ('results_excel_' + uuid.uuid4().hex + '.tmp')
    try:
        with zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED) as z:
            for path, contents in [('[Content_Types].xml', types), ('_rels/.rels', rels),
                                   ('xl/workbook.xml', workbook), ('xl/_rels/workbook.xml.rels', wb_rels),
                                   ('xl/worksheets/sheet1.xml', sheet), ('xl/styles.xml', styles)]:
                z.writestr(path, contents)
        os.replace(tmp, RESULTS_FILE)
    finally:
        if tmp.exists(): tmp.unlink()


def refresh_excel(db):
    records = []
    for pid, sid, payload, dev, duration in db.execute('''
        SELECT r.participant_id,r.session_id,r.row_json,s.device_json,s.total_duration_ms
        FROM responses r LEFT JOIN sessions s ON r.session_id=s.session_id
        ORDER BY r.participant_id,r.session_id,r.row_index'''):
        row = json.loads(payload)
        if row.get('row_type') == 'RESPONSE':
            records.append(csv_record(pid, sid, row, json.loads(dev or '{}'), duration))
    write_excel_atomic(records)


def try_refresh_excel(db):
    """Excel er kun en kopi. Fejl (fx fil åben i Excel) må ikke miste svar."""
    try:
        refresh_excel(db)
        return True
    except Exception as exc:
        print(f'ADVARSEL: Excel kunne ikke opdateres ({exc}). '
              'Luk results.xlsx i Excel. Alle svar er gemt i databasen.')
        return False

with LOCK, connect() as db:
    try_refresh_excel(db)


