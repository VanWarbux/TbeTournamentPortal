import re
import os, secrets, time, threading, json
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import create_engine, text, URL
from argon2 import PasswordHasher
from itsdangerous import URLSafeTimedSerializer, BadSignature
from contextlib import asynccontextmanager
from schedules import backfill_schedules
from importer import allowed_event, run_import, parse, AGES
from pathlib import Path
import hashlib
import base64
import hmac
from cryptography.fernet import Fernet, InvalidToken
from fastapi.responses import JSONResponse
import csv

from sqlalchemy.engine import make_url

if os.getenv('DATABASE_URL'):
    database = make_url(os.environ['DATABASE_URL']).set(drivername='postgresql+psycopg')
else:
    database = URL.create('postgresql+psycopg', username='postgres', password=os.environ['DB_PASSWORD'],
                          host=os.getenv('DB_HOST','localhost'), database='portal')
engine = create_engine(database, pool_pre_ping=True)
club_cipher = Fernet(base64.urlsafe_b64encode(hmac.digest(
    os.environ['SESSION_SECRET'].encode(), b'tbe/club-code/v1', 'sha256')))
ph=PasswordHasher(); signer=URLSafeTimedSerializer(os.environ['SESSION_SECRET']); lock=threading.Lock(); attempts={}
def query(sql, **params):
    with engine.begin() as c:
        r=c.execute(text(sql),params)
        return [dict(x) for x in r.mappings()] if r.returns_rows else []
def initialize():
    for sql in ["CREATE TABLE IF NOT EXISTS users(id SERIAL PRIMARY KEY, first TEXT NOT NULL,last TEXT NOT NULL, login TEXT UNIQUE NOT NULL, password TEXT NOT NULL, admin BOOLEAN DEFAULT false)","CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)","CREATE TABLE IF NOT EXISTS tournaments(id SERIAL PRIMARY KEY, source TEXT UNIQUE NOT NULL, name TEXT NOT NULL, place TEXT NOT NULL, dates TEXT NOT NULL, minutes INTEGER, pdf TEXT, competitions JSONB DEFAULT '[]', recommended BOOLEAN DEFAULT false, hidden BOOLEAN DEFAULT false, note TEXT DEFAULT '', fingerprint TEXT DEFAULT '')","CREATE TABLE IF NOT EXISTS registrations(user_id INTEGER REFERENCES users ON DELETE CASCADE,tournament_id INTEGER REFERENCES tournaments ON DELETE CASCADE, age TEXT NOT NULL, discipline TEXT NOT NULL, partner TEXT DEFAULT '', status TEXT DEFAULT 'Möchte spielen', PRIMARY KEY(user_id,tournament_id,age,discipline))"]: query(sql)
    query("ALTER TABLE registrations ALTER COLUMN status SET DEFAULT 'Möchte spielen'")
    query("""UPDATE registrations SET status=CASE WHEN status IN ('Interessiert','Bestätigt')
             THEN 'Möchte spielen' ELSE 'Gemeldet' END
             WHERE status IN ('Interessiert','Bestätigt','Zugelassen','Warteliste','Abgeschlossen')""")
    query('ALTER TABLE tournaments ADD COLUMN IF NOT EXISTS tournament_link TEXT, ADD COLUMN IF NOT EXISTS start_date DATE')
    query('ALTER TABLE tournaments ADD COLUMN IF NOT EXISTS category TEXT, ADD COLUMN IF NOT EXISTS deadline DATE, ADD COLUMN IF NOT EXISTS distance_km DOUBLE PRECISION, ADD COLUMN IF NOT EXISTS state TEXT, ADD COLUMN IF NOT EXISTS event_type TEXT, ADD COLUMN IF NOT EXISTS organizer TEXT')
    query('ALTER TABLE settings ADD COLUMN IF NOT EXISTS encrypted_code TEXT')
    query('INSERT INTO settings VALUES (:k,:v) ON CONFLICT DO NOTHING',k='code',v=ph.hash(os.environ['REGISTRATION_CODE']))
    first=os.environ['ADMIN_FIRST']; last=os.environ['ADMIN_LAST']; query('INSERT INTO users(first,last,login,password,admin) VALUES (:f,:l,:n,:p,true) ON CONFLICT DO NOTHING',f=first,l=last,n=login(first,last),p=ph.hash(os.environ['ADMIN_PASSWORD']))
def login(f,l): return ' '.join((f+' '+l).casefold().split())
def verify(h,p):
    try: return ph.verify(h,p)
    except Exception: return False
def job(data):
    try:
        # Do network work before opening the write transaction.
        pending = []
        def stage(sql, **params):
            if sql.startswith('SELECT'):
                return query(sql, **params)
            pending.append((text(sql), params))
        run_import(stage, parse(data), hashlib.sha256(data).hexdigest())
        with engine.begin() as conn:
            for stmt, params in pending:
                conn.execute(stmt, params)
            conn.execute(text("INSERT INTO settings VALUES ('organizer_filter_v1','1') ON CONFLICT DO NOTHING"))
    except (ValueError, csv.Error) as e:
        query("INSERT INTO settings VALUES ('import_status',:v) ON CONFLICT(key) DO UPDATE SET value=excluded.value",v='CSV-Fehler: '+str(e)[:500])
    except Exception:
        query("INSERT INTO settings VALUES ('import_status','Import abgebrochen') ON CONFLICT(key) DO UPDATE SET value=excluded.value")
        raise
    finally:
        lock.release()

def start_import(data):
    if not lock.acquire(False):
        raise HTTPException(409,'Ein Import läuft bereits')
    try:
        threading.Thread(target=job,args=(data,),daemon=True).start()
    except Exception:
        lock.release()
        raise

@asynccontextmanager
async def lifespan(app):
    initialize()
    backfill_schedules(query)
    source = Path(__file__).with_name('Turniere.csv')
    if source.exists():
        data = source.read_bytes()
        if not query("SELECT 1 FROM settings WHERE key='csv_digest' AND value=:v AND EXISTS (SELECT 1 FROM settings WHERE key='organizer_filter_v1')",
                     v=hashlib.sha256(data).hexdigest()):
            start_import(data)
    yield
app=FastAPI(lifespan=lifespan)
@app.get('/healthz')
def health():
    query('SELECT 1')
    return {'ok': True}

@app.middleware('http')
async def csrf(request,call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        if request.headers.get('x-portal')!='1':
            from fastapi.responses import JSONResponse
            return JSONResponse({'detail':'Ungültige Anfrage'},403)
    return await call_next(request)
def user(r,admin=False):
    try: uid=signer.loads(r.cookies.get('session',''),max_age=86400*7)
    except BadSignature: raise HTTPException(401,'Bitte anmelden')
    rows=query('SELECT id,first,last,admin FROM users WHERE id=:id',id=uid)
    if not rows or (admin and not rows[0]['admin']): raise HTTPException(403,'Kein Zugriff')
    return rows[0]
def throttle(r):
    key=r.client.host; now=time.monotonic(); a=[t for t in attempts.get(key,[]) if now-t<300]
    if len(a)>=15: raise HTTPException(429,'Bitte später erneut versuchen')
    attempts[key]=a+[now]
@app.post('/api/register')
def register(r:Request,d:dict):
    throttle(r); f=str(d.get('first','')).strip(); l=str(d.get('last','')).strip(); p=str(d.get('password',''))
    if not f or not l or len(f)>80 or len(l)>80 or not p: raise HTTPException(400,'Name und Passwort erforderlich')
    current=query("SELECT value FROM settings WHERE key='code'")[0]['value']
    if not verify(current,str(d.get('code',''))): raise HTTPException(403,'Falscher Vereinscode')
    rows=query('INSERT INTO users(first,last,login,password) VALUES (:f,:l,:n,:p) ON CONFLICT DO NOTHING RETURNING id',f=f,l=l,n=login(f,l),p=ph.hash(p))
    if not rows: raise HTTPException(409,'Name bereits registriert')
    remember_club_code(str(d['code']),current)
    return {'ok':True}
@app.post('/api/login')
def sign_in(r:Request,d:dict):
    throttle(r); rows=query('SELECT * FROM users WHERE login=:n',n=login(str(d.get('first','')),str(d.get('last',''))))
    if not rows or not verify(rows[0]['password'],str(d.get('password',''))): raise HTTPException(401,'Anmeldung fehlgeschlagen')
    from fastapi.responses import JSONResponse
    res=JSONResponse({'ok':True}); res.set_cookie('session',signer.dumps(rows[0]['id']),httponly=True,secure=os.getenv('COOKIE_SECURE','true')=='true',samesite='strict',max_age=604800); return res
@app.post('/api/logout')
def logout():
    from fastapi.responses import JSONResponse
    r=JSONResponse({'ok':True}); r.delete_cookie('session'); return r
@app.get('/api/me')
def me(r:Request): return user(r)
ELIGIBLE = "lower(trim(coalesce(event_type,''))) <> 'meisterschaft' OR upper(trim(coalesce(organizer,''))) = 'HES'"

def limits():
    rows = query("SELECT value FROM settings WHERE key='registration_limits'")
    return json.loads(rows[0]['value']) if rows else {'signup':6, 'withdraw':24}

@app.post('/api/admin/limits')
def save_limits(r:Request, d:dict):
    user(r,True)
    values = {k:d.get(k) for k in ('signup','withdraw')}
    if any(type(v) is not int or not 0 <= v <= 8760 for v in values.values()):
        raise HTTPException(400,'Bitte gib ganze Stunden zwischen 0 und 8760 ein.')
    query("INSERT INTO settings (key,value) VALUES ('registration_limits',:v) ON CONFLICT(key) DO UPDATE SET value=excluded.value",v=json.dumps(values))
    return values

# CSV deadlines include the entire local calendar day.
END_SQL = "((deadline + 1)::timestamp AT TIME ZONE 'Europe/Berlin')"
def cutoff(hours):
    return f"({END_SQL} - make_interval(hours => {hours}))"

@app.get('/api/tournaments')
def tournaments(r:Request):
    u=user(r)
    hours = limits()
    sql = f"""SELECT t.*, {cutoff(hours['signup'])} AS signup_until,
              {cutoff(hours['withdraw'])} AS withdraw_until
              FROM tournaments t WHERE ({ELIGIBLE})"""
    order = ' ORDER BY start_date ASC NULLS LAST,name,id'
    if u['admin']:
        return query(sql+order)
    return query(sql+""" AND ((hidden=false AND minutes<120) OR EXISTS (
        SELECT 1 FROM registrations r WHERE r.tournament_id=t.id AND r.user_id=:uid
        AND r.status!='Entfernt'))"""+order,uid=u['id'])
@app.get('/api/registrations')
def registrations(r:Request):
    u=user(r)
    sql = f"""SELECT r.*,u.first,u.last FROM registrations r JOIN users u ON u.id=r.user_id
              JOIN tournaments t ON t.id=r.tournament_id AND ({ELIGIBLE})"""
    if u['admin']:
        return query(sql)
    return query(sql+" WHERE r.status!='Entfernt' OR r.user_id=:uid", uid=u['id'])

@app.post('/api/admin/tournaments/{tid}/mark-registered')
def mark_registered(r:Request,tid:int):
    user(r,True)
    rows=query(f"UPDATE registrations SET status='Gemeldet' WHERE tournament_id=:tid AND EXISTS (SELECT 1 FROM tournaments WHERE id=:tid AND ({ELIGIBLE})) AND status='Möchte spielen' RETURNING user_id,age,discipline",tid=tid)
    return {'count':len(rows),'updated':rows}

CONTACT_TRAINER = 'Du kannst diese Meldung nicht mehr selbst ändern. Bitte melde dich per WhatsApp beim Trainer.'

@app.post('/api/registration')
def registration(r:Request,d:dict):
    u=user(r); tid=int(d['tournament_id']); age=d['age']; disc=d['discipline']; uid=int(d.get('user_id',u['id'])) if u['admin'] else u['id']
    if age not in AGES or disc not in ['Einzel','Doppel','Mixed']: raise HTTPException(400,'Ungültige Konkurrenz')
    t=query(f'SELECT * FROM tournaments WHERE id=:id AND ({ELIGIBLE})',id=tid)
    if not t or (not d.get('remove') and not u['admin'] and (t[0]['hidden'] or t[0]['minutes'] is None or t[0]['minutes']>=120)): raise HTTPException(400,'Turnier nicht verfügbar')
    args=dict(u=uid,t=tid,a=age,d=disc)
    if d.get('remove') or (u['admin'] and d.get('status')):
        status = 'Entfernt' if d.get('remove') else d['status']
        if status not in ('Möchte spielen','Gemeldet','Entfernt'):
            raise HTTPException(400,'Ungültiger Status')
        sql = """UPDATE registrations AS reg SET status=:s
                 WHERE user_id=:u AND tournament_id=:t AND age=:a AND discipline=:d"""
        if not u['admin']:
            sql += f""" AND reg.status='Möchte spielen' AND EXISTS (
                SELECT 1 FROM tournaments WHERE id=reg.tournament_id
                AND (deadline IS NULL OR {cutoff(limits()['withdraw'])} > CURRENT_TIMESTAMP))"""
        if not query(sql+' RETURNING 1',**args,s=status):
            raise HTTPException(409,CONTACT_TRAINER if not u['admin'] else 'Meldung nicht gefunden')
    else:
        if not any(c.get('age') == age and c.get('discipline') == disc for c in t[0]['competitions']):
            raise HTTPException(400,'Diese Konkurrenz wird nicht angeboten')
        partner = ''
        if disc in ('Doppel','Mixed'):
            name = d.get('partner')
            if not isinstance(name, str) or not name.strip():
                raise HTTPException(400,'Bitte gib den Vornamen des Partners an.')
            partner = name.strip()[:150]
        saved=query(f"""INSERT INTO registrations SELECT :u,:t,:a,:d,:p,'Möchte spielen'
                       FROM tournaments WHERE id=:t AND (deadline IS NULL OR {cutoff(limits()['signup'])} > CURRENT_TIMESTAMP)
                       ON CONFLICT(user_id,tournament_id,age,discipline)
                       DO UPDATE SET partner=excluded.partner,status=excluded.status
                       WHERE registrations.status!='Gemeldet' RETURNING 1""",**args,p=partner)
        if not saved:
            raise HTTPException(409,'Online-Anmeldung nicht möglich. Bitte melde dich direkt per WhatsApp beim Trainer.')
    return {'ok':True}
@app.get('/api/admin/users')
def users(r:Request): user(r,True); return query('SELECT id,first,last,admin FROM users ORDER BY last,first')
@app.post('/api/admin/user')
def edit_user(r:Request,d:dict):
    u=user(r,True); uid=int(d['id'])
    if d.get('delete') and uid!=u['id']: query('DELETE FROM users WHERE id=:id AND admin=false',id=uid)
    elif isinstance(d.get('password'), str) and d['password']: query('UPDATE users SET password=:p WHERE id=:id',p=ph.hash(d['password']),id=uid)
    else: raise HTTPException(400,'Ungültige Aktion')
    return {'ok':True}
def encrypt_club_code(value):
    return club_cipher.encrypt(value.encode()).decode()


def remember_club_code(value, current_hash):
    query("UPDATE settings SET encrypted_code=:encrypted WHERE key='code' AND value=:hash",
          encrypted=encrypt_club_code(value), hash=current_hash)


@app.get('/api/admin/code')
def read_club_code(r:Request):
    user(r,True)
    row=query("SELECT value,encrypted_code FROM settings WHERE key='code'")[0]
    value = os.environ['REGISTRATION_CODE']
    if row['encrypted_code']:
        try:
            value = club_cipher.decrypt(row['encrypted_code'].encode()).decode()
        except InvalidToken:
            pass
    if not verify(row['value'],value):
        value = None
    return JSONResponse({'code':value},headers={'Cache-Control':'private, no-store'})


@app.post('/api/admin/code')
def code(r:Request,d:dict):
    user(r,True)
    value=d.get('code')
    if not isinstance(value,str) or not value:
        raise HTTPException(400,'Vereinscode erforderlich')
    if d.get('confirm_only'):
        current=query("SELECT value FROM settings WHERE key='code'")[0]['value']
        if not verify(current,value):
            raise HTTPException(400,'Der eingegebene Code stimmt nicht mit dem aktiven Vereinscode überein.')
        remember_club_code(value,current)
    else:
        if len(value)<8:
            raise HTTPException(400,'Mindestens 8 Zeichen')
        query("UPDATE settings SET value=:v,encrypted_code=:encrypted WHERE key='code'",
              v=ph.hash(value),encrypted=encrypt_club_code(value))
    return {'ok':True}

MAIL_FILE = Path('/run/secrets/tbe_gmail.json')

def mail_recipient(conn, fallback):
    saved = conn.execute(text("SELECT value FROM settings WHERE key='mail_to'")).scalar()
    return saved or fallback

def current_recipient():
    with engine.connect() as conn:
        return mail_recipient(conn, os.getenv('TBE_MAIL_TO'))

@app.post('/api/admin/mail-recipient')
def save_recipient(r:Request, d:dict):
    user(r,True)
    address = d.get('recipient')
    address = address.strip() if isinstance(address, str) else ''
    local, _, domain = address.partition('@')
    label = r'[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?'
    if (len(address)>254 or len(local)>64 or
            not re.fullmatch(r"[a-zA-Z0-9_+%-]+(?:\.[a-zA-Z0-9_+%-]+)*", local) or
            not re.fullmatch(rf"{label}(?:\.{label})+", domain)):
        raise HTTPException(400,'Bitte gib eine gültige E-Mail-Adresse ein.')
    query("INSERT INTO settings (key,value) VALUES ('mail_to',:v) ON CONFLICT(key) DO UPDATE SET value=excluded.value",v=address)
    return {'mail_to':address}

@app.post('/api/admin/mail/{mode}')
def admin_mail(r:Request, mode:str, d:dict):
    user(r,True)
    if mode not in ('test','reminder'):
        raise HTTPException(400,'Ungültige Versandart')
    from deadline_mail import send_manual
    recipient = current_recipient()
    if d.get('recipient') != recipient:
        raise HTTPException(409,'Empfänger wurde geändert. Bitte lade die Seite neu.')
    if not recipient or not MAIL_FILE.is_file():
        raise HTTPException(503,'Der E-Mail-Versand ist auf diesem Server nicht eingerichtet.')
    try:
        credentials = json.loads(MAIL_FILE.read_text(encoding='utf-8'))
        return {'message':send_manual(mode, recipient, credentials)}
    except (OSError, ValueError, KeyError):
        raise HTTPException(502,'Versand fehlgeschlagen. Bitte Gmail-Zugang und Verbindung prüfen.') from None

@app.get('/api/admin/status')
def status(r:Request):
    user(r,True)
    running = lock.locked()
    values = query("SELECT key,value FROM settings WHERE key IN ('import_status','last_import','last_start')")
    return {'limits':limits(),'mail_to':current_recipient(),'mail_ready':MAIL_FILE.is_file(),'running':running, **{x['key']:x['value'] for x in values}}
@app.post('/api/admin/tournament')
def edit(r:Request,d:dict):
    user(r,True)
    organizer = str(d.get('organizer') or '').strip().upper()
    if not allowed_event(str(d.get('event_type') or ''), organizer):
        raise HTTPException(400,'Bei Meisterschaften muss der Veranstalter HES sein.')
    try:
        start = datetime.strptime(d['dates'].strip()[:10], '%d.%m.%Y').date()
        deadline = datetime.strptime(d['deadline'], '%Y-%m-%d').date() if d.get('deadline') else None
        km = float(d['distance_km']) if d.get('distance_km') not in ('', None) else None
    except (ValueError,TypeError):
        raise HTTPException(400,'Bitte Startdatum (TT.MM.JJJJ), Meldeschluss und Entfernung prüfen')
    query('INSERT INTO tournaments(source,name,place,dates,minutes,pdf,competitions,recommended,hidden,note,start_date,category,deadline,distance_km,event_type,organizer) VALUES (:s,:n,:p,:dt,:m,:pdf,CAST(:c AS jsonb),:r,:h,:note,:start,:category,:deadline,:km,:kind,:org) ON CONFLICT(source) DO UPDATE SET name=excluded.name,place=excluded.place,dates=excluded.dates,minutes=excluded.minutes,pdf=excluded.pdf,competitions=excluded.competitions,recommended=excluded.recommended,hidden=excluded.hidden,note=excluded.note,start_date=excluded.start_date,category=excluded.category,deadline=excluded.deadline,distance_km=excluded.distance_km,event_type=excluded.event_type,organizer=excluded.organizer',org=organizer,kind=d.get('event_type',''),start=start,category=str(d.get('category') or '').strip().upper(),deadline=deadline,km=km,s=d['source'],n=d['name'],p=d['place'],dt=d['dates'],m=d.get('minutes'),pdf=d.get('pdf'),c=json.dumps(d.get('competitions',[])),r=bool(d.get('recommended')),h=bool(d.get('hidden')),note=d.get('note','')); return {'ok':True}
app.mount('/',StaticFiles(directory='static',html=True),name='static')
