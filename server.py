"""Elder Emergency Assistant - backend (Python standard library only).
Services: alert API, NLP intent engine + evaluation, risk scoring, audit trail, escalation,
medicine adherence monitor, daily check-in monitor, SMS gateway (Twilio or simulated).
Run: python server.py   Elder app: http://localhost:8000   Caregiver: http://localhost:8000/caregiver
Env: ESCALATE_AFTER (s, 60)  MED_GRACE_MIN (30)  CHECKIN_HOURS (0=off)  TWILIO_SID TWILIO_TOKEN TWILIO_FROM"""
import json, os, re, sqlite3, threading, time, base64, urllib.request, urllib.parse
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'emergency.db')
PORT = int(os.getenv('PORT', 8000))
ESCALATE_AFTER = float(os.getenv('ESCALATE_AFTER', 60))
MED_GRACE = float(os.getenv('MED_GRACE_MIN', 30))
CHECKIN_HOURS = float(os.getenv('CHECKIN_HOURS', 0))
TW = (os.getenv('TWILIO_SID'), os.getenv('TWILIO_TOKEN'), os.getenv('TWILIO_FROM'))

def db():
    c = sqlite3.connect(DB, timeout=10); c.row_factory = sqlite3.Row; return c

def init():
    c = db()
    c.executescript('''
    CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL, person TEXT, type TEXT,
      level TEXT, source TEXT, message TEXT, lat REAL, lng REAL, address TEXT, status TEXT DEFAULT 'new',
      ack_by TEXT, ack_action TEXT, ack_at REAL, escalated INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, phone TEXT, role TEXT, priority INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS checkins(id INTEGER PRIMARY KEY AUTOINCREMENT, person TEXT, ts REAL);
    CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, phone TEXT, body TEXT, mode TEXT);
    CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER, ts REAL, kind TEXT, detail TEXT);
    CREATE TABLE IF NOT EXISTS meds(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, due TEXT, last_taken TEXT, alerted_on TEXT);
    CREATE TABLE IF NOT EXISTS profile(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS med_log(id INTEGER PRIMARY KEY AUTOINCREMENT, med_id INTEGER, day TEXT, ts REAL);''')
    for col in ("risk INTEGER DEFAULT 0", "priority TEXT DEFAULT 'LOW'"):
        try: c.execute('ALTER TABLE alerts ADD COLUMN ' + col)
        except sqlite3.OperationalError: pass
    try: c.execute('ALTER TABLE checkins ADD COLUMN mood TEXT')
    except sqlite3.OperationalError: pass
    c.commit(); c.close()

# ---------------- NLP intent engine (keyword + context rules; EN / HI / TE) ----------------
W = {
 'critical': ['help','emergency','can’t breathe','cannot breathe','chest pain','heart attack','unconscious','bleeding','i fell','fallen','fall down','stroke','bachao','madad','sahayata','बचाओ','मदद','सहायता','सीने में दर्द','सांस','గుండె','సహాయం','కాపాడండి','ఎమర్జెన్సీ','ఊపిరి','పడిపోయాను'],
 'distress': ['pain','dizzy','weak','not well','scared','vomit','fever','tired','hurts','दर्द','चक्कर','कमज़ोर','నొప్పి','తల తిరుగుతోంది','నీరసం','భయం'],
 'fire': ['fire','smoke','aag','आग','धुआं','నిప్పు','మంటలు','పొగ'],
 'police': ['police','thief','robber','intruder','chor','पुलिस','चोर','పోలీస్','దొంగ'],
 'family': ['son','daughter','family','beta','बेटा','बेटी','बेटे','కొడుకు','కూతురు','కొడుకుని'],
 'caregiver': ['caregiver','nurse','doctor','डॉक्टर','నర్స్','డాక్టర్'],
 'medicine': ['medicine','tablet','pills','dawai','दवा','दवाई','మందులు','మాత్రలు'],
 'medical': ['chest','breath','bleed','fell','fall','ambulance','stroke','अस्पताल','एम्बुलेंस','అంబులెన్స్','గుండె','ఊపిరి','పడి']}
BENIGN = ['help you','helped','can help','will help','happy to help']   # context rule: offering help is not asking for it

W['critical'] += ['ಸಹಾಯ','ಕಾಪಾಡಿ','ಎಮರ್ಜೆನ್ಸಿ','ಎದೆ ನೋವು','ಉಸಿರಾಟ','ಬಿದ್ದೆ','ಹೃದಯಾಘಾತ',
  'உதவி','காப்பாற்று','காப்பாத்துங்க','எமர்ஜென்சி','நெஞ்சு வலி','மூச்சு','விழுந்துவிட்டேன்','மாரடைப்பு']
W['distress'] += ['ನೋವು','ತಲೆ ಸುತ್ತು','ಆಯಾಸ','ಭಯ','ಜ್ವರ','ದುರ್ಬಲ','வலி','தலைசுற்றல்','சோர்வு','பயம்','காய்ச்சல்']
W['fire'] += ['ಬೆಂಕಿ','ಹೊಗೆ','தீ பிடித்','தீப்பிடி','நெருப்பு','புகை']
W['police'] += ['ಪೊಲೀಸ್','ಕಳ್ಳ','போலீஸ்','திருடன்']
W['family'] += ['ಮಗ','ಮಗಳು','ಕುಟುಂಬ','மகன்','மகள்','குடும்பம்']
W['caregiver'] += ['ನರ್ಸ್','ವೈದ್ಯ','ಡಾಕ್ಟರ್','நர்ஸ்','மருத்துவர்','டாக்டர்']
W['medicine'] += ['ಔಷಧ','ಮಾತ್ರೆ','ಗುಳಿಗೆ','மருந்து','மாத்திரை']
W['medical'] += ['ಆಂಬ್ಯುಲೆನ್ಸ್','ಎದೆ','ರಕ್ತ','ஆம்புலன்ஸ்','நெஞ்சு','இரத்தம்']
W['medicine'] += ['ಮೆಡಿಸಿನ್','ಮೆಡಿಸಿನ','ಟ್ಯಾಬ್ಲೆಟ್','మెడిసిన్','ట్యాబ్లెట్','मेडिसिन','டேப்லெட்','மெடிசின்']
W['critical'] += ['इमरजेंसी','एमरजेंसी','ఎమర్జెన్సీ','எமர்ஜென்சி','ಎಮರ್ಜೆನ್ಸಿ']

def matches(s, k):
    out = []
    for w in W[k]:
        if w.isascii():
            if re.search(r'(?<![a-z])' + re.escape(w) + r'(?![a-z])', s): out.append(w)
        elif w in s: out.append(w)
    return out

def classify(raw):
    s = raw.lower().replace("'", '’')
    for b in BENIGN: s = s.replace(b, ' ')
    m = {k: matches(s, k) for k in W}
    if m['medicine']: t, lvl = 'medicine', 'normal'
    else:
        t, lvl = 'ambulance', 'normal'
        if m['fire']: t = 'fire'
        elif m['police']: t = 'police'
        elif m['medical'] or m['critical'] or m['distress']: t = 'ambulance'
        elif m['caregiver']: t = 'caregiver'
        elif m['family']: t = 'family'
        if m['critical'] or m['fire'] or m['police']: lvl = 'critical'
        elif m['distress'] or m['medical']: lvl = 'distress'
        elif m['family'] or m['caregiver']: lvl = 'distress'
    hits = sorted({w for k, v in m.items() for w in v})
    return {'type': t, 'level': lvl, 'matched': hits}

# (phrase, expected level, expected type or None for "no alert"). Last 5 are deliberately hard cases.
TESTSET = [
 ("Help, I fell down","critical","ambulance"),("I have chest pain","critical","ambulance"),("I can't breathe","critical","ambulance"),
 ("There is a fire in the kitchen","critical","fire"),("A thief is in my house","critical","police"),("I feel dizzy","distress","ambulance"),
 ("I am not well","distress","ambulance"),("I need my regular medicine","normal","medicine"),("Call my son","distress","family"),
 ("Please send the nurse","distress","caregiver"),("Emergency please send an ambulance","critical","ambulance"),("I am bleeding badly","critical","ambulance"),
 ("My head hurts and I feel weak","distress","ambulance"),
 ("बचाओ मुझे मदद चाहिए","critical","ambulance"),("सीने में दर्द है","critical","ambulance"),("घर में आग लग गई है","critical","fire"),
 ("मुझे चक्कर आ रहे हैं","distress","ambulance"),("मुझे दवाई चाहिए","normal","medicine"),("बेटे को बुलाओ","distress","family"),
 ("సహాయం చేయండి","critical","ambulance"),("నాకు నొప్పిగా ఉంది","distress","ambulance"),("ఇంట్లో మంటలు వచ్చాయి","critical","fire"),
 ("నాకు మందులు కావాలి","normal","medicine"),("కొడుకుని పిలవండి","distress","family"),("దొంగ వచ్చాడు","critical","police"),
 ("bachao bachao","critical","ambulance"),("mujhe dawai chahiye","normal","medicine"),
 ("What time is it","normal",None),("The TV is too loud","normal",None),("I will help you cook","normal",None),("Good morning","normal",None),
 ("Switch on the light","normal",None),("मौसम अच्छा है","normal",None),("ఈ రోజు వర్షం పడుతోంది","normal",None),
 ("I am going to the market","normal",None),("My reason for calling is the weather","normal",None),
 ("I am not in pain","normal",None),("The fire safety class was good","normal",None),("I fell asleep on the sofa","normal",None),
 ("mujhe seene mein dard hai","critical","ambulance"),("ambulance bulao","critical","ambulance"),
 ("ಸಹಾಯ ಮಾಡಿ","critical","ambulance"),("ನನಗೆ ಎದೆ ನೋವು ಇದೆ","critical","ambulance"),("ನನಗೆ ತಲೆ ಸುತ್ತು ಬರುತ್ತಿದೆ","distress","ambulance"),
 ("ಮನೆಯಲ್ಲಿ ಬೆಂಕಿ ಹತ್ತಿದೆ","critical","fire"),("ನನಗೆ ಮಾತ್ರೆ ಬೇಕು","normal","medicine"),("ಇಂದು ಹವಾಮಾನ ಚೆನ್ನಾಗಿದೆ","normal",None),
 ("உதவி செய்யுங்கள்","critical","ambulance"),("எனக்கு நெஞ்சு வலிக்கிறது","critical","ambulance"),("எனக்கு தலைசுற்றல் வருகிறது","distress","ambulance"),
 ("வீட்டில் தீ பிடித்தது","critical","fire"),("எனக்கு மாத்திரை வேண்டும்","normal","medicine"),("இன்று வானிலை நன்றாக இருக்கிறது","normal",None),
 ("ನನಗೆ ಮೆಡಿಸಿನ್ ಬೇಕು","normal","medicine"),("எனக்கு மெடிசின் வேண்டும்","normal","medicine"),("मुझे मेडिसिन चाहिए","normal","medicine"),("इमरजेंसी","critical","ambulance")]

def evaluate():
    L = ['critical', 'distress', 'normal']; cm = {a: {b: 0 for b in L} for a in L}
    ok = emer = emer_hit = quiet = quiet_fp = tcount = tok = 0; fails = []
    for text, el, et in TESTSET:
        p = classify(text); cm[el][p['level']] += 1
        good = p['level'] == el; ok += good
        if el != 'normal': emer += 1; emer_hit += p['level'] != 'normal'
        if et is None: quiet += 1; quiet_fp += p['level'] != 'normal'
        if et is not None: tcount += 1; tok += p['type'] == et; good = good and p['type'] == et
        if not good: fails.append({'text': text, 'expected': el + (' / ' + et if et else ''), 'got': p['level'] + ' / ' + p['type'] if p['level'] != 'normal' or p['type'] == 'medicine' else 'normal'})
    n = len(TESTSET); r = lambda x: round(100 * x, 1)
    return {'n': n, 'level_accuracy': r(ok / n), 'emergency_recall': r(emer_hit / emer), 'false_alarm_rate': r(quiet_fp / quiet),
            'type_accuracy': r(tok / tcount), 'confusion': cm, 'failures': fails, 'emergency_phrases': emer, 'quiet_phrases': quiet}

# ---------------- Risk scoring ----------------
def score_risk(a, recent):
    base = {'critical': 60, 'distress': 35, 'normal': 10}.get(a.get('level'), 10); why = [f"level {a.get('level')}: {base}"]
    t = {'fall': 20, 'fire': 25, 'police': 20, 'ambulance': 15, 'inactivity': 15, 'missed_checkin': 15, 'missed_dose': 5}.get(a.get('type'), 0)
    if t: base += t; why.append(f"type {a.get('type')}: +{t}")
    if recent: add = min(20, 10 * recent); base += add; why.append(f'{recent} alert(s) in last 10 min: +{add}')
    h = datetime.now().hour
    if h >= 22 or h < 6: base += 10; why.append('night time: +10')
    if a.get('lat') is None and not a.get('address'): base += 5; why.append('no location: +5')
    s = min(100, base); return s, ('HIGH' if s >= 70 else 'MEDIUM' if s >= 40 else 'LOW'), '; '.join(why)

# ---------------- Messaging ----------------
def send_sms(phone, body):
    mode = 'simulated'
    if all(TW) and phone:
        try:
            data = urllib.parse.urlencode({'To': '+' + phone.lstrip('+'), 'From': TW[2], 'Body': body}).encode()
            req = urllib.request.Request(f'https://api.twilio.com/2010-04-01/Accounts/{TW[0]}/Messages.json', data=data)
            req.add_header('Authorization', 'Basic ' + base64.b64encode(f'{TW[0]}:{TW[1]}'.encode()).decode())
            urllib.request.urlopen(req, timeout=10); mode = 'twilio'
        except Exception as e: mode = 'twilio-failed: %s' % e
    c = db(); c.execute('INSERT INTO outbox(ts,phone,body,mode) VALUES(?,?,?,?)', (time.time(), phone, body, mode)); c.commit(); c.close()
    print(f'[SMS {mode}] to {phone}: {body[:90]}')

def notify(priority, text):
    c = db(); rows_ = c.execute('SELECT phone FROM contacts WHERE priority=?', (priority,)).fetchall(); c.close()
    for r in rows_: send_sms(r['phone'], text)
    return len(rows_)

def log_event(aid, kind, detail=''):
    c = db(); c.execute('INSERT INTO events(alert_id,ts,kind,detail) VALUES(?,?,?,?)', (aid, time.time(), kind, detail)); c.commit(); c.close()

def create_alert(d):
    now = time.time(); c = db()
    recent = c.execute('SELECT COUNT(*) n FROM alerts WHERE created>?', (now - 600,)).fetchone()['n']
    risk, prio, why = score_risk(d, recent)
    cur = c.execute('INSERT INTO alerts(created,person,type,level,source,message,lat,lng,address,risk,priority) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
        (now, d.get('person', 'Elder'), d.get('type', 'ambulance'), d.get('level', 'critical'), d.get('source', ''), d.get('message', ''),
         d.get('lat'), d.get('lng'), d.get('address', ''), risk, prio))
    c.commit(); aid = cur.lastrowid; c.close()
    log_event(aid, 'created', f"source: {d.get('source', '')}"); log_event(aid, 'risk', f'score {risk} ({prio}). {why}')
    n = notify(1, f"[{prio}] " + d.get('message', 'Emergency alert') + f' (alert #{aid})')
    log_event(aid, 'notified', f'{n} priority-1 contact(s)')
    return aid, n, risk, prio

def med_status(m, now=None):
    now = now or time.time(); today = datetime.now().strftime('%Y-%m-%d')
    hh, mm = map(int, m['due'].split(':')); due = datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
    if m['last_taken'] == today: return 'taken'
    return 'upcoming' if now < due else 'due' if now < due + MED_GRACE * 60 else 'missed'

def watcher():
    while True:
        time.sleep(3)
        try:
            c = db(); now = time.time()
            for a in c.execute("SELECT * FROM alerts WHERE status='new' AND escalated=0").fetchall():
                limit = ESCALATE_AFTER / 2 if (a['risk'] or 0) >= 70 else ESCALATE_AFTER
                if now - a['created'] > limit:
                    c.execute("UPDATE alerts SET escalated=1,status='escalated' WHERE id=?", (a['id'],)); c.commit()
                    n = notify(2, f"[ESCALATION] No response for {a['person']}. {a['message']}")
                    log_event(a['id'], 'escalated', f'no response in {int(limit)}s (risk-based limit); {n} priority-2 contact(s) notified')
            today = datetime.now().strftime('%Y-%m-%d')
            for m in c.execute('SELECT * FROM meds').fetchall():
                if med_status(m, now) == 'missed' and m['alerted_on'] != today:
                    c.execute('UPDATE meds SET alerted_on=? WHERE id=?', (today, m['id'])); c.commit()
                    create_alert({'person': 'Elder', 'type': 'missed_dose', 'level': 'distress', 'source': 'medicine monitor',
                                  'message': f"Missed medicine: {m['name']} (due {m['due']})."})
            if CHECKIN_HOURS > 0:
                last = c.execute('SELECT MAX(ts) t FROM checkins').fetchone()['t']
                open_missed = c.execute("SELECT 1 FROM alerts WHERE type='missed_checkin' AND status IN ('new','escalated') LIMIT 1").fetchone()
                if last and now - last > CHECKIN_HOURS * 3600 and not open_missed:
                    create_alert({'type': 'missed_checkin', 'level': 'distress', 'source': 'server', 'message': 'Daily check-in missed.'})
            c.close()
        except Exception as e: print('watcher error', e)

def analytics():
    c = db()
    by = {r['type']: r['n'] for r in c.execute('SELECT type, COUNT(*) n FROM alerts GROUP BY type').fetchall()}
    resp = [{'id': r['id'], 'type': r['type'], 'seconds': round(r['s'], 1)} for r in c.execute('SELECT id,type,ack_at-created s FROM alerts WHERE ack_at IS NOT NULL ORDER BY id DESC LIMIT 8').fetchall()][::-1]
    nm = c.execute('SELECT COUNT(*) n FROM meds').fetchone()['n']; days = []
    for i in range(6, -1, -1):
        d = datetime.now() - timedelta(days=i); key = d.strftime('%Y-%m-%d')
        taken = c.execute('SELECT COUNT(DISTINCT med_id) n FROM med_log WHERE day=?', (key,)).fetchone()['n']
        days.append({'day': d.strftime('%a %d'), 'taken': taken, 'expected': nm})
    moods = [{'ts': r['ts'], 'mood': r['mood']} for r in c.execute('SELECT ts,mood FROM checkins WHERE mood IS NOT NULL ORDER BY id DESC LIMIT 7').fetchall()][::-1]
    c.close(); return {'by_type': by, 'response': resp, 'adherence': days, 'moods': moods}

def rows(q, args=()):
    c = db(); r = [dict(x) for x in c.execute(q, args).fetchall()]; c.close(); return r

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, obj, ctype='application/json'):
        b = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(b)))
        self.send_header('Access-Control-Allow-Origin', '*'); self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers(); self.wfile.write(b)
    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        try: return json.loads(self.rfile.read(n) or b'{}')
        except Exception: return {}
    def do_OPTIONS(self): self.send(204, b'')
    def page(self, name):
        try: self.send(200, open(os.path.join(HERE, 'static', name), 'rb').read(), 'text/html; charset=utf-8')
        except OSError: self.send(404, {'error': 'not found'})
    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path.rstrip('/') or '/'
        if p == '/': return self.page('index.html')
        if p in ('/caregiver', '/caregiver.html'): return self.page('caregiver.html')
        if p == '/api/alerts':
            a = rows('SELECT * FROM alerts ORDER BY id DESC LIMIT 30')
            for x in a: x['events'] = rows('SELECT ts,kind,detail FROM events WHERE alert_id=? ORDER BY id', (x['id'],))
            return self.send(200, a)
        if p.startswith('/api/alerts/'):
            r = rows('SELECT * FROM alerts WHERE id=?', (p.split('/')[-1],)); return self.send(200 if r else 404, r[0] if r else {})
        if p == '/api/contacts': return self.send(200, rows('SELECT * FROM contacts ORDER BY priority,id'))
        if p == '/api/outbox': return self.send(200, rows('SELECT * FROM outbox ORDER BY id DESC LIMIT 30'))
        if p == '/api/evaluate': return self.send(200, evaluate())
        if p == '/api/analytics': return self.send(200, analytics())
        if p == '/api/profile': return self.send(200, {r['key']: r['value'] for r in rows('SELECT * FROM profile')})
        if p == '/api/meds':
            m = rows('SELECT * FROM meds ORDER BY due')
            for x in m: x['status'] = med_status(x); x['taken_today'] = x['status'] == 'taken'
            return self.send(200, m)
        if p == '/api/stats':
            s = rows("SELECT COUNT(*) total, SUM(status='acknowledged') acked, SUM(escalated) escalated, AVG(CASE WHEN ack_at IS NOT NULL THEN ack_at-created END) avg_response, AVG(risk) avg_risk FROM alerts")[0]
            last = rows('SELECT MAX(ts) t FROM checkins')[0]['t']
            s['last_checkin_minutes_ago'] = round((time.time() - last) / 60, 1) if last else None
            return self.send(200, s)
        self.send(404, {'error': 'not found'})
    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path.rstrip('/'); d = self.body()
        if p == '/api/classify': return self.send(200, classify(str(d.get('text', ''))))
        if p == '/api/alerts':
            aid, n, risk, prio = create_alert(d); return self.send(200, {'id': aid, 'notified': n, 'risk': risk, 'priority': prio})
        if p.startswith('/api/alerts/') and p.endswith('/ack'):
            aid = p.split('/')[-2]; by, act = d.get('by', 'Family'), d.get('action', 'Seen'); c = db()
            c.execute("UPDATE alerts SET status='acknowledged',ack_by=?,ack_action=?,ack_at=? WHERE id=?", (by, act, time.time(), aid)); c.commit(); c.close()
            log_event(aid, 'acknowledged', f'{by}: {act}'); return self.send(200, {'ok': True})
        if p == '/api/contacts':
            c = db(); c.execute('INSERT INTO contacts(name,phone,role,priority) VALUES(?,?,?,?)',
                (d.get('name', ''), ''.join(ch for ch in str(d.get('phone', '')) if ch.isdigit()), d.get('role', 'family'), int(d.get('priority', 1))))
            c.commit(); c.close(); return self.send(200, {'ok': True})
        if p == '/api/meds':
            c = db(); c.execute('INSERT INTO meds(name,due) VALUES(?,?)', (d.get('name', 'Medicine'), d.get('due', '08:00'))); c.commit(); c.close(); return self.send(200, {'ok': True})
        if p.startswith('/api/meds/') and p.endswith('/taken'):
            mid = p.split('/')[-2]; day = datetime.now().strftime('%Y-%m-%d'); c = db(); c.execute('UPDATE meds SET last_taken=? WHERE id=?', (day, mid)); c.execute('INSERT INTO med_log(med_id,day,ts) VALUES(?,?,?)', (mid, day, time.time())); c.commit(); c.close(); return self.send(200, {'ok': True})
        if p.startswith('/api/meds/') and p.endswith('/delete'):
            c = db(); c.execute('DELETE FROM meds WHERE id=?', (p.split('/')[-2],)); c.commit(); c.close(); return self.send(200, {'ok': True})
        if p == '/api/checkin':
            mood = d.get('mood'); c = db(); c.execute('INSERT INTO checkins(person,ts,mood) VALUES(?,?,?)', (d.get('person', 'Elder'), time.time(), mood)); c.commit(); c.close()
            if mood == 'not_well':
                create_alert({'person': d.get('person', 'Elder'), 'type': 'wellbeing', 'level': 'distress', 'source': 'daily check-in', 'message': f"{d.get('person', 'Elder')} says they are not feeling well today."})
            return self.send(200, {'ok': True})
        if p == '/api/profile':
            c = db()
            for k, v in d.items(): c.execute('INSERT OR REPLACE INTO profile(key,value) VALUES(?,?)', (str(k), str(v)))
            c.commit(); c.close(); return self.send(200, {'ok': True})
        if p == '/api/reset':
            c = db(); c.executescript("DELETE FROM alerts; DELETE FROM checkins; DELETE FROM outbox; DELETE FROM events; DELETE FROM med_log; UPDATE meds SET last_taken=NULL, alerted_on=NULL; DELETE FROM sqlite_sequence WHERE name IN ('alerts','checkins','outbox','events');"); c.commit(); c.close()
            return self.send(200, {'ok': True})
        self.send(404, {'error': 'not found'})

if __name__ == '__main__':
    init(); threading.Thread(target=watcher, daemon=True).start()
    print(f'Backend running. Elder app: http://localhost:{PORT}   Caregiver: http://localhost:{PORT}/caregiver')
    print('SMS mode:', 'Twilio' if all(TW) else 'simulated (see outbox)')
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()
