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
# Kun numre på listen kan starte og gemme en test. Listen kan angives her og/eller
# i tekstfilen nedenfor (ét nummer pr. linje, evt. flere adskilt af komma/semikolon;
# tomme linjer og tekst efter # ignoreres; ingen overskriftsrække).
# Filen læses forfra ved hvert tjek, så du kan tilføje numre uden at genstarte.
# Er begge tomme, accepteres alle numre med gyldigt format (der vises en advarsel).
ALLOWED_IDS = re.split(r"[,;\s]+", os.environ.get("ALLOWED_IDS", ""))        # fx ['1001', '1002', 'A-17']
ALLOWED_IDS_FILE = RESULTS_DIR / 'tilladte_deltagernumre.txt'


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


HTML_TEMPLATE = r'''<div id="__APP__">
<div class="logo"><img alt="Steno Diabetes Center Odense" src="__LOGO__"></div>
<section id="home" class="screen"><div class="content"><div class="eyebrow">KOGNITIV UNDERSØGELSE</div><h1>Velkommen</h1>
<p>Du skal gennemføre fire korte opgaver om hukommelse, opmærksomhed og mental hastighed.</p>
<p><strong>Før hver rigtig test får du et tydeligt markeret prøveforsøg.</strong> Prøveforsøget har ingen tidsfrist, tæller ikke med i resultatet, og du kan gentage det, indtil du føler dig klar.</p>
<p>Følg instruktionerne på skærmen. Resultaterne gemmes automatisk. Du får ikke vist nogen score.</p><div id="participant-strip"><label for="pid-input">INDTAST DIT DELTAGERNUMMER</label><input id="pid-input" type="text" maxlength="32" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="Fx 1234"><div id="pid-msg">Brug det nummer, du har fået af undersøgelsens personale. Bogstaver (A-Z), tal, bindestreg og understreg er tilladt.</div></div><button id="begin" disabled>START UNDERSØGELSEN</button></div></section>
<section id="stage" class="screen hidden"><div id="progress"></div><div id="test"></div></section></div>
<style>
#__APP__{--green:#86A10B;--line:#DDE4D5;font:16px Arial,Helvetica,sans-serif;color:#111;background:#F5F7EC;border-radius:24px;min-height:760px;position:relative;overflow:hidden}
#__APP__ *{box-sizing:border-box}#__APP__ .hidden{display:none!important}#__APP__ .screen{padding:42px;min-height:760px}
#__APP__ .content{max-width:850px;margin:auto;padding-top:110px}#__APP__ .logo{position:absolute;right:25px;top:18px;width:195px;pointer-events:none}#__APP__ .logo img{width:100%}#__APP__ .logo img[src=""]{display:none}
#__APP__ h1{font-size:clamp(30px,4vw,48px);margin:12px 0 20px}#__APP__ p{line-height:1.65}#__APP__ button{background:#1B211D;color:white;border:1px solid #1B211D;border-radius:12px;padding:14px 20px;font-size:16px;font-weight:bold;cursor:pointer;margin:8px}#__APP__ button:disabled{opacity:.45;cursor:default}
#__APP__ .eyebrow{font-size:12px;letter-spacing:2px;font-weight:800}#__APP__ .card,#__APP__ #progress{background:white;border:1px solid var(--line);border-radius:16px;padding:20px;margin:14px auto;max-width:900px}#__APP__ #progress{border-left:5px solid var(--green);font-weight:bold}
#__APP__ .wrap{max-width:900px;margin:35px auto}#__APP__ .center{text-align:center;display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:420px}#__APP__ .row{display:flex;flex-wrap:wrap;gap:12px;justify-content:center}
#__APP__ #participant-strip{max-width:900px;margin:12px auto;background:#e7f0cf;border:2px solid #86A10B;border-radius:14px;padding:15px 20px;text-align:center;font-size:19px;font-weight:700}#__APP__ #participant-strip label{display:block;margin-bottom:10px}#__APP__ #pid-input{font:inherit;font-size:24px;font-weight:700;letter-spacing:1px;text-align:center;text-transform:uppercase;width:100%;max-width:380px;padding:10px 14px;border:2px solid #86A10B;border-radius:10px;background:white}#__APP__ #pid-msg{font-size:13px;font-weight:normal;margin-top:8px}#__APP__ #pid-msg.err{color:#B42318;font-weight:700}#__APP__ .practice{background:#fff4ce;border:3px solid #a36c00;border-radius:14px;padding:15px;margin:12px 0;text-align:center;font-size:20px;font-weight:800;color:#503500}
#__APP__ .feedback{text-align:center;font-size:19px;font-weight:bold;min-height:30px;margin:12px}#__APP__ .corsi-board{position:relative;width:650px;max-width:100%;height:460px;margin:16px auto;background:#fff;border:1px solid #bbb;border-radius:18px}
#__APP__ .cblock{position:absolute;width:64px;height:64px;background:#444;border:3px solid #222;border-radius:9px;padding:0;margin:0}#__APP__ .cblock.active{background:#3084ed;border-color:#1758a4}
#__APP__ .tmt-board{position:relative;width:850px;max-width:100%;aspect-ratio:17/12;background:white;border:1px solid #bbb;border-radius:16px;margin:auto;overflow:hidden;touch-action:manipulation}
#__APP__ .tmt-svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:1}#__APP__ .tmt-targets{position:absolute;inset:0;z-index:2}#__APP__ .tmt-target{position:absolute;transform:translate(-50%,-50%);width:clamp(28px,4.8vw,48px);height:clamp(28px,4.8vw,48px);padding:0;margin:0;border-radius:50%;background:white;color:black;border:2px solid #222;display:flex;align-items:center;justify-content:center;font-size:clamp(11px,1.7vw,17px)}#__APP__ .tmt-target.ok{background:#28a44b;color:white}#__APP__ .tmt-target.err{background:#df4949;color:white}
#__APP__ .arrow-card{background:white;border:2px solid var(--green);border-radius:20px;margin:20px auto;padding:40px 8px;text-align:center;max-width:760px;touch-action:none;user-select:none}#__APP__ .arrow-row{font-size:clamp(32px,7vw,66px);letter-spacing:5px;white-space:nowrap}#__APP__ .object{font-size:100px;margin:25px}#__APP__ .pspic{font-size:42px;min-width:75px;min-height:75px}#__APP__ .subtle{font-size:14px;color:#555}
@media(max-width:700px){#__APP__ .screen{padding:16px}#__APP__ .content{padding-top:100px}#__APP__ .logo{width:145px}#__APP__ .corsi-board{height:340px}#__APP__ .cblock{width:43px;height:43px}#__APP__ .tmt-board{min-height:320px}#__APP__ .pspic{font-size:30px;min-width:55px;min-height:55px}}
</style>
<script>(function(){
const root=document.getElementById('__APP__'),q=s=>root.querySelector(s),home=q('#home'),stage=q('#stage'),test=q('#test'),progress=q('#progress');
const VERSION='2.1-study-specific-csv';
// Study-specific fixed stimuli. Do not change after starting data collection.
const P={corsi:{on:700,gap:250,first:2,max:9,perSpan:2,seq:{2:[[2,5],[7,3]],3:[[1,5,9],[8,4,2]],4:[[3,7,1,5],[9,2,6,4]],5:[[2,8,4,1,7],[6,3,9,5,2]],6:[[1,6,3,8,5,2],[7,4,9,1,6,3]],7:[[2,7,4,9,1,6,3],[8,5,2,7,4,1,9]],8:[[1,5,9,3,7,2,6,4],[8,4,2,6,1,5,9,3]],9:[[3,7,1,8,4,9,2,6,5],[6,2,9,5,1,8,4,7,3]]}},
 tmt:{a:Array.from({length:25},(_,i)=>String(i+1)),b:Array.from({length:25},(_,i)=>i%2===0?String((i/2)+1):String.fromCharCode(65+(i-1)/2)),
 // Coordinates indexed by sequence position; normalized 0..100, fixed for every participant.
 positionsA:[[9,13],[32,9],[62,14],[87,10],[77,29],[51,26],[23,33],[10,49],[34,52],[62,43],[87,51],[76,68],[52,62],[27,74],[10,87],[35,90],[61,82],[87,89],[90,34],[62,94],[46,39],[13,68],[42,13],[70,56],[21,17]],
 positionsB:[[12,12],[42,9],[73,14],[88,29],[61,33],[31,26],[10,44],[35,48],[65,53],[89,51],[78,71],[51,67],[25,76],[11,89],[37,90],[61,88],[88,88],[80,13],[50,19],[18,59],[43,39],[68,75],[91,68],[54,47],[24,14]]},
 flanker:{trials:20,isi:350},psmt:{show:850,rounds:3,seq:[['🍎','🚗','🔑','🏠','🚲','🎸'],['🚲','🏠','🍎','🎸','🚗','🔑'],['🔑','🎸','🚲','🍎','🏠','🚗']]}};
let pid='',sid='',rows=[],events=[],session=0,cleanup=()=>{},studyStart=0,completed=false,pausedAt=null,pauseMs=0,saveRunning=null,saveAgain=false,saveError=null,saveTimer=null,lastInput='mouse';
const now=()=>new Date().toISOString();
function schedule(fn,ms){let s=session;return setTimeout(()=>{if(s===session)fn()},ms)}
function stop(){session++;cleanup();cleanup=()=>{}}
function screen(el){home.classList.add('hidden');stage.classList.add('hidden');el.classList.remove('hidden')}
function add(r){rows.push({participant_id:pid,phase:'test',...r,timestamp:now(),test_version:VERSION,input_method:r.input_method||lastInput});queueSave()}
function device(){return {user_agent:navigator.userAgent,screen_width:window.screen.width,screen_height:window.screen.height,viewport_width:innerWidth,viewport_height:innerHeight,pixel_ratio:devicePixelRatio}}
let saving=false,saveRequested=false,saveRetryTimer=null,unsaved=false;
async function save(){
  if(!pid||!studyStart)return;
  saveRequested=true;
  if(saving)return;
  saving=true;
  try{
    while(saveRequested){
      saveRequested=false;
      const snapshot=rows.slice();
      const payload={participant_id:pid,session_id:sid,rows:snapshot,events,device:device(),version:VERSION,
        completed_at:completed?now():null,
        total_duration_ms:completed?Math.round(performance.now()-studyStart):null,
        pause_duration_ms:Math.round(pauseMs)};

      const response=await fetch('__API__',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      let result={};try{result=await response.json()}catch(_){}
      if(!response.ok||!result.ok)throw Error(result.error||'Serverfejl HTTP '+response.status);
      unsaved=false;saveError=null;

    }
  }catch(e){
    unsaved=true;saveError=e;saveRequested=true;

    clearTimeout(saveRetryTimer);
    saveRetryTimer=setTimeout(()=>{save().catch(()=>{})},3000);
    throw e;
  }finally{saving=false}
}
function queueSave(){
  unsaved=true;
  clearTimeout(saveTimer);
  saveTimer=setTimeout(()=>{saveTimer=null;save().catch(()=>{})},100);
}
root.addEventListener('pointerdown',e=>{lastInput=e.pointerType||'mouse'},true);root.addEventListener('keydown',()=>{lastInput='keyboard'},true);
// Deltageren indtaster selv sit deltagernummer. Knappen er låst, til nummeret er gyldigt.
const PID_OK=/^[A-Z0-9_-]{1,32}$/,pidInput=q('#pid-input'),pidMsg=q('#pid-msg'),HINT=pidMsg.textContent;
function readPid(){const v=pidInput.value.trim().toUpperCase();return PID_OK.test(v)?v:''}
pidInput.addEventListener('input',()=>{const v=pidInput.value.trim().toUpperCase(),ok=PID_OK.test(v);q('#begin').disabled=!ok;pidMsg.classList.toggle('err',v!==''&&!ok);pidMsg.textContent=(v!==''&&!ok)?'Ugyldigt nummer: brug kun bogstaver (A-Z), tal, bindestreg og understreg.':HINT});
pidInput.addEventListener('keydown',e=>{if(e.key==='Enter'&&!q('#begin').disabled)q('#begin').click()});
q('#begin').onclick=async()=>{const v=readPid();if(!v)return;q('#begin').disabled=true;let j;try{const r=await fetch('/check?pid='+encodeURIComponent(v));j=await r.json()}catch(_){pidMsg.textContent='Kunne ikke kontrollere deltagernummeret. Kontrollér forbindelsen, og prøv igen.';pidMsg.classList.add('err');q('#begin').disabled=false;return}if(!j.allowed){pidMsg.textContent='Dette deltagernummer findes ikke. Kontrollér nummeret, og prøv igen.';pidMsg.classList.add('err');q('#begin').disabled=false;pidInput.focus();return}if(j.exists&&!confirm('Dette deltagernummer er allerede brugt. Er du sikker på, at du vil fortsætte med samme nummer?')){q('#begin').disabled=false;return}pid=v;sid='S'+Date.now().toString(36).toUpperCase()+Math.random().toString(36).slice(2,9).toUpperCase();rows=[];events=[];completed=false;studyStart=performance.now();screen(stage);save().then(()=>corsi()).catch(()=>{test.innerHTML='<div class="center"><h2>Kunne ikke oprette forbindelse til gemning</h2><p>Undersøgelsen er ikke startet. Kontrollér din internetforbindelse, og prøv igen.</p><p class="subtle" id="start-error"></p><button id="retry-start">PRØV IGEN</button></div>';q('#start-error').textContent=String(saveError&&saveError.message||saveError||'Ukendt forbindelsesfejl');q('#retry-start').onclick=()=>save().then(()=>corsi()).catch(e=>{q('#start-error').textContent=String(e.message||e)})})};
document.addEventListener('visibilitychange',()=>{if(!studyStart||completed)return;if(document.hidden){pausedAt=performance.now();events.push({event:'tab_hidden',at:now()})}else if(pausedAt!==null){pauseMs+=performance.now()-pausedAt;pausedAt=null;events.push({event:'tab_visible',at:now()})}queueSave()});
function banner(){return '<div class="practice">PRØVEFORSØG – IKKE DEN RIGTIGE TEST<br><small>Ingen tidsfrist · tæller ikke med i resultatet</small></div>'}
function intro(name,description,go){test.innerHTML=`<div class="wrap"><div class="eyebrow">INSTRUKTION</div><h1>${name}</h1><div class="card">${description}</div><p>Du begynder med et prøveforsøg, som du kan gentage uden tidsfrist.</p><button id="go">START PRØVEFORSØG</button></div>`;q('#go').onclick=go}
function practiceDone(repeat,real){test.innerHTML=`<div class="center">${banner()}<h2>Prøveforsøget er afsluttet</h2><p>Det tæller ikke med i dit resultat.</p><div class="row"><button id="again">GENTAG PRØVEFORSØG</button><button id="real">START DEN RIGTIGE TEST</button></div></div>`;q('#again').onclick=repeat;q('#real').onclick=real}
function next(n){stop();if(n===2)tmt();else if(n===3)flanker();else if(n===4)psmt();else finish()}
function nextButton(n){test.innerHTML='<div class="center"><h1>Opgaven er afsluttet</h1><button id="continue">FORTSÆT</button></div>';q('#continue').onclick=()=>next(n)}
async function finish(){
  completed=true;progress.textContent='Undersøgelsen afsluttet';
  test.innerHTML='<div class="center"><h1>Tak for deltagelsen</h1><p>Gemmer de sidste svar…</p></div>';
  clearTimeout(saveTimer);
  try{
    // A previous autosave may still be running; request a final save and wait.
    await save();
    while(saving)await new Promise(resolve=>setTimeout(resolve,50));
    if(saveError||unsaved)throw(saveError||Error('Afventer gemning'));
    test.innerHTML='<div class="center"><h1>Tak for deltagelsen!</h1><p>Alle dine svar er gemt. Du kan lukke vinduet.</p></div>';
  }catch(e){
    test.innerHTML='<div class="center"><h1>Gemningen er ikke bekræftet</h1><p>Lad vinduet være åbent. Systemet forsøger automatisk igen.</p><button id="retry">GEM NU</button></div>';
    q('#retry').onclick=finish;
  }
}
// CORSI: fixed coordinates, two sequences per span; stop after two failed sequences at one span.
function corsi(){progress.textContent='Test 1 af 4 · Corsi Block Tapping';let span=2,trialAtSpan=0,trial=0,best=0,correctN=0,errors=0,seq=[],resp=[],accept=false,last=0,practice=false;
cleanup=()=>accept=false;
function board(){test.innerHTML=`<div class="wrap">${practice?banner():''}<div class="feedback" id="msg">Se på blokkene</div><div class="corsi-board">${[1,2,3,4,5,6,7,8,9].map((i)=>{let coords=[[8,12],[42,7],[76,18],[23,38],[58,34],[6,67],[42,62],[78,69],[65,51]][i-1];return `<button class="cblock" data-b="${i}" style="left:${coords[0]}%;top:${coords[1]}%" aria-label="Blok ${i}"></button>`}).join('')}</div></div>`}
function show(s,isPractice){practice=isPractice;seq=s;resp=[];accept=false;board();let i=0;function step(){if(i===seq.length){q('#msg').textContent='Din tur – tryk på blokkene';accept=true;last=performance.now();return}let b=q(`[data-b="${seq[i]}"]`);b.classList.add('active');schedule(()=>{b.classList.remove('active');i++;schedule(step,P.corsi.gap)},P.corsi.on)}schedule(step,500)}
function tap(e){let b=e.target.closest('.cblock');if(!b||!accept)return;let n=+b.dataset.b,rt=Math.round(performance.now()-last);last=performance.now();resp.push(n);if(!practice)add({test:'corsi_forward',row_type:'RESPONSE',trial,span,position:resp.length,stimulus:seq[resp.length-1],response:n,correct:+(n===seq[resp.length-1]),reaction_time_ms:rt});b.classList.add('active');schedule(()=>{if(b.isConnected)b.classList.remove('active')},130);if(resp.length===seq.length){accept=false;if(practice){q('#msg').textContent=resp.every((v,i)=>v===seq[i])?'Rigtigt!':'Prøv gerne igen';schedule(()=>practiceDone(()=>show([4,8],true),real),550)}else{let ok=resp.every((v,i)=>v===seq[i]);add({test:'corsi_forward',row_type:'TRIAL',trial,span,correct:+ok,stimulus:seq.join('|'),response:resp.join('|')});if(ok){correctN++;best=Math.max(best,span)}else errors++;q('#msg').textContent=ok?'KORREKT – du huskede rækkefølgen!':'FORKERT – rækkefølgen var ikke korrekt.';q('#msg').style.color=ok?'#176B32':'#B42318';schedule(()=>advance(ok),1450)}}}
let failures=0;
function advance(ok){if(ok){if(span>=P.corsi.max){add({test:'corsi_forward',row_type:'SUMMARY',corsi_span:best,correct_sequences:correctN,errors});return nextButton(2)}span++;trialAtSpan=0;failures=0;return realRound()}failures++;trialAtSpan++;if(failures>=P.corsi.perSpan){add({test:'corsi_forward',row_type:'SUMMARY',corsi_span:best,correct_sequences:correctN,errors});return nextButton(2)}realRound()}
function realRound(){trial++;let s=P.corsi.seq[span][trialAtSpan];show(s,false)}
function real(){trial=0;span=2;trialAtSpan=0;failures=0;best=0;correctN=0;errors=0;realRound()}
intro('Corsi Block Tapping','<p>Husk de blokke, som lyser blåt, og tryk på dem i samme rækkefølge. Vent, indtil hele sekvensen er vist.</p>',()=>show([4,8],true));
test.addEventListener('click',tap);const old=cleanup;cleanup=()=>{old();test.removeEventListener('click',tap)}}
// TRAIL MAKING: fixed positions for each participant. Separate untimed examples A and B.
function tmt(){progress.textContent='Test 2 af 4 · Trail Making Test';let results={},part='A',practice=false,seq=[],idx=0,errors=0,consecutive=0,start=0,last=0,running=false,prev=null;
cleanup=()=>running=false;
function draw(p,isPractice){part=p;practice=isPractice;seq=isPractice?(p==='A'?['1','2','3','4','5']:['1','A','2','B','3']):P.tmt[p.toLowerCase()];idx=0;errors=0;consecutive=0;prev=null;running=false;let coords=isPractice?[[16,20],[39,39],[68,17],[79,73],[28,79]]:P.tmt[p==='A'?'positionsA':'positionsB'];test.innerHTML=`<div class="wrap">${isPractice?banner():''}<h2>Trail Making – del ${p}</h2><p>${p==='A'?'Tryk på tallene i rækkefølge.':'Skift mellem tal og bogstaver: 1, A, 2, B, 3…'}</p><div class="tmt-board"><svg class="tmt-svg"></svg><div class="tmt-targets">${seq.map((s,i)=>`<button class="tmt-target" data-label="${s}" style="left:${coords[i][0]}%;top:${coords[i][1]}%">${s}</button>`).join('')}</div></div><div class="feedback" id="msg"></div></div>`;let board=q('.tmt-board');board.querySelectorAll('button').forEach(el=>{el.onclick=()=>hit(el)});requestAnimationFrame(()=>requestAnimationFrame(()=>{start=performance.now();last=start;running=true}))}
function line(a,b){let br=q('.tmt-board').getBoundingClientRect(),ar=a.getBoundingClientRect(),cr=b.getBoundingClientRect(),l=document.createElementNS('http://www.w3.org/2000/svg','line');for(let [k,v] of Object.entries({x1:ar.left-br.left+ar.width/2,y1:ar.top-br.top+ar.height/2,x2:cr.left-br.left+cr.width/2,y2:cr.top-br.top+cr.height/2,stroke:'#2878d0','stroke-width':'3'}))l.setAttribute(k,v);q('.tmt-svg').appendChild(l)}
function hit(el){if(!running)return;let t=performance.now(),expected=seq[idx],clicked=el.dataset.label,ok=clicked===expected;if(!practice)add({test:'trail_making',row_type:'RESPONSE',part,sequence_position:idx+1,stimulus:expected,response:clicked,correct:+ok,elapsed_ms:Math.round(t-start),reaction_time_ms:Math.round(t-last)});last=t;if(!ok){errors++;consecutive++;q('#msg').textContent='Forkert – prøv den rigtige cirkel';el.classList.add('err');schedule(()=>el.classList.remove('err'),250);if(!practice&&consecutive>=5){running=false;endPart(true,t)}return}consecutive=0;q('#msg').textContent='';el.classList.add('ok');el.disabled=true;if(prev)line(prev,el);prev=el;idx++;if(idx===seq.length){running=false;if(practice)practiceDone(()=>draw(part,true),()=>draw(part,false));else endPart(false,t)}}
function endPart(stopped,t){let elapsed=Math.round(t-start);results[part]={elapsed,errors,stopped};add({test:'trail_making',row_type:'SUMMARY_PART',part,elapsed_ms:elapsed,wrong_clicks:errors,stop_reason:stopped?'five_consecutive_errors':'completed'});if(stopped){add({test:'trail_making',row_type:'SUMMARY',part,stop_reason:'five_consecutive_errors'});nextButton(3)}else if(part==='A'){intro('Trail Making – del B','<p>Nu skal du skifte mellem tal og bogstaver: 1, A, 2, B, 3…</p>',()=>draw('B',true))}else{add({test:'trail_making',row_type:'SUMMARY',tmt_a_seconds:results.A.elapsed/1000,tmt_b_seconds:elapsed/1000,errors_a:results.A.errors,errors_b:errors});nextButton(3)}}
intro('Trail Making – del A','<p>Tryk på cirklerne fra 1 til 25 i rækkefølge. Prøveforsøget har kun fem cirkler og ingen tidsfrist.</p>',()=>draw('A',true))}
// FLANKER: 5 each congruent/incongruent × left/right, fixed balanced order.
function flanker(){progress.textContent='Test 3 af 4 · Flanker';let conditions=[['left',true],['right',false],['right',true],['left',false],['right',false],['left',true],['left',false],['right',true],['left',true],['right',false],['left',false],['right',true],['right',true],['left',false],['right',false],['left',true],['left',false],['right',true],['left',true],['right',false]];let trial=0,correct=0,rts=[],locked=true,target='',dirs=[],onset=0,practice=false;
cleanup=()=>locked=true;
function arrow(d){return d==='left'?'←':'→'}
function present(t,congruent,isPractice){practice=isPractice;target=t;let flank=congruent?t:(t==='left'?'right':'left');dirs=[flank,flank,t,flank,flank];locked=false;test.innerHTML=`<div class="wrap">${practice?banner():''}<h2>Flanker</h2>${!practice?`<p>Forsøg ${trial+1} af 20</p>`:''}<div class="arrow-card"><div class="arrow-row">${dirs.map(arrow).join(' ')}</div></div><p style="text-align:center">Svar kun efter pilen i midten. Ingen tidsfrist i prøveforsøget.</p><div class="row"><button id="left">← VENSTRE</button><button id="right">HØJRE →</button></div><div class="feedback" id="msg"></div></div>`;requestAnimationFrame(()=>requestAnimationFrame(()=>{onset=performance.now();q('#left').onclick=()=>answer('left');q('#right').onclick=()=>answer('right')}))}
function answer(r){if(locked)return;locked=true;let rt=Math.round(performance.now()-onset),ok=r===target;if(practice){q('#msg').textContent=ok?'Rigtigt – du valgte den midterste pil':'Det var ikke den midterste pils retning';schedule(()=>practiceDone(()=>present('right',false,true),real),450);return}trial++;if(ok)correct++;rts.push(rt);add({test:'arrow_swipe',row_type:'RESPONSE',trial,stimulus:dirs.join('|'),target_direction:target,response_direction:r,congruency:dirs[0]===target?'congruent':'incongruent',correct:+ok,reaction_time_ms:rt,input_method:'button'});if(trial===20){add({test:'arrow_swipe',row_type:'SUMMARY',trials:20,correct,errors:20-correct,accuracy_pct:correct*5,mean_reaction_time_ms:Math.round(rts.reduce((a,b)=>a+b,0)/20)});nextButton(4)}else schedule(realTrial,P.flanker.isi)}
function realTrial(){present(...conditions[trial],false)}function real(){trial=0;correct=0;rts=[];realTrial()}
intro('Flanker','<p>Der vises fem pile. Du skal kun reagere på pilen i midten. Brug knapperne VENSTRE eller HØJRE. Prøveforsøget har ingen tidsfrist.</p>',()=>present('right',false,true))}
// PICTURE SEQUENCE: fixed order, 3 rounds; emoji rendering depends on OS (limitation).
function psmt(){progress.textContent='Test 4 af 4 · Picture Sequence Memory';let round=0,seq=[],resp=[],results=[],last=0,practice=false;
cleanup=()=>{};
function present(s,isPractice){practice=isPractice;seq=s;resp=[];let i=0;function show(){if(i===seq.length){choose();return}test.innerHTML=`<div class="center">${practice?banner():`<h3>Runde ${round+1} af 3</h3>`}<div class="object">${seq[i]}</div><p>Objekt ${i+1} af ${seq.length}</p></div>`;i++;schedule(show,P.psmt.show)}show()}
function choose(){last=performance.now();let options=practice?['🚗','🍎','🔑']:['🍎','🚗','🔑','🏠','🚲','🎸'];test.innerHTML=`<div class="wrap">${practice?banner():''}<h2>Tryk på billederne i den viste rækkefølge</h2><p id="count">0 / ${seq.length}</p><div class="row">${options.map(x=>`<button class="pspic" data-p="${x}">${x}</button>`).join('')}</div><div class="feedback" id="msg"></div></div>`;test.querySelectorAll('.pspic').forEach(b=>b.onclick=()=>{let t=performance.now(),pos=resp.length;resp.push(b.dataset.p);if(!practice)add({test:'picture_sequence_memory',row_type:'RESPONSE',round:round+1,position:pos+1,stimulus:seq[pos],response:b.dataset.p,correct:+(seq[pos]===b.dataset.p),reaction_time_ms:Math.round(t-last)});last=t;b.disabled=true;q('#count').textContent=`${resp.length} / ${seq.length}`;if(resp.length===seq.length){if(practice){q('#msg').textContent=seq.every((x,i)=>x===resp[i])?'Rigtigt':'Du kan prøve igen';schedule(()=>practiceDone(()=>present(['🍎','🚗','🔑'],true),real),400)}else{let c=seq.filter((x,i)=>x===resp[i]).length;results.push(c);add({test:'picture_sequence_memory',row_type:'ROUND',round:round+1,target_sequence:seq.join('|'),response_sequence:resp.join('|'),correct_positions:c,total:6});round++;if(round<3){test.innerHTML=`<div class="center"><h2>Runde ${round} afsluttet</h2><button id="next-round">NÆSTE RUNDE</button></div>`;q('#next-round').onclick=realRound}else{add({test:'picture_sequence_memory',row_type:'SUMMARY',rounds:3,round_1_correct:results[0],round_2_correct:results[1],round_3_correct:results[2],correct_positions:results.reduce((a,b)=>a+b,0),total:18});nextButton(5)}}}})}
function realRound(){present(P.psmt.seq[round],false)}function real(){round=0;results=[];realRound()}
intro('Picture Sequence Memory','<p>Se billederne ét ad gangen. Når de er færdige med at blive vist, trykker du på dem i samme rækkefølge. Du kan bruge så lang tid, du vil på at svare i prøveforsøget.</p>',()=>present(['🍎','🚗','🔑'],true))}
})();</script>'''


logo_data = ('data:image/png;base64,' + base64.b64encode(LOGO_PATH.read_bytes()).decode('ascii')
             if LOGO_PATH.is_file() else '')
app_id = 'cog_' + uuid.uuid4().hex
html = (HTML_TEMPLATE.replace('__APP__', app_id)
                     .replace('__LOGO__', logo_data)
                     .replace('__API__', '/save'))          # samme oprindelse, ingen CORS

PAGE = ('<!doctype html><html lang="da"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Kognitiv undersøgelse</title>'
        '<style>html,body{margin:0;background:#F5F7EC}</style></head><body>'
        + html + '</body></html>').encode('utf-8')

app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 3_000_000
server = app

# Empty allowlist is permitted only with explicit demo mode.
def participant_allowed(pid, allowed):
    return pid in allowed if allowed else os.environ.get('DEMO_MODE') == '1'

@app.after_request
def no_cache(response):
    response.headers['Cache-Control'] = 'no-store'
    return response

@app.get('/')
@app.get('/index.html')
def index():
    return Response(PAGE, content_type='text/html; charset=utf-8')

@app.get('/check')
def check():
    pid = request.args.get('pid', '').strip().upper()
    allowed = bool(PID_RE.fullmatch(pid)) and participant_allowed(pid, load_allowed())
    exists = False
    if allowed:
        with LOCK, connect() as db:
            exists = db.execute('SELECT 1 FROM sessions WHERE participant_id=? LIMIT 1', (pid,)).fetchone() is not None
    return jsonify(allowed=allowed, exists=exists)

@app.errorhandler(RequestEntityTooLarge)
def too_large(exc):
    return jsonify(ok=False, error='Ugyldig størrelse på data'), 413

@app.post('/save')
def save():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError('Ugyldige JSON-data')
        pid, sid, rows = data.get('participant_id'), data.get('session_id'), data.get('rows')
        if not isinstance(pid, str) or not PID_RE.fullmatch(pid) or not isinstance(rows, list):
            raise ValueError('Ugyldigt deltagernummer eller svar')
        if not isinstance(sid, str) or not SID_RE.fullmatch(sid):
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
            if not existing and not participant_allowed(pid, allow_list):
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

        return jsonify(ok=True, saved_rows=len(rows), excel_updated=excel_ok)
    except RequestEntityTooLarge:
        raise
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    except Exception:
        app.logger.exception('Save failed')
        return jsonify(ok=False, error='Serverfejl ved gemning'), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', '10000')), debug=False)
