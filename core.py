import os, sqlite3, hmac, hashlib, json, time, base64, secrets
from contextlib import contextmanager, closing
from datetime import datetime, date, time as clock, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from dataclasses import dataclass
from content import *
ROOT=Path(__file__).resolve().parent
class Config:
    def __init__(self, env=None):
        e=os.environ if env is None else env
        self.token=e['BOT_TOKEN'].strip(); self.admin=int(e['ADMIN_ID']); self.girl=int(e['GIRLFRIEND_ID'])
        if not self.token or ':' not in self.token or min(self.admin,self.girl)<=0 or self.admin==self.girl: raise ValueError('Проверь BOT_TOKEN и два разных числовых ID')
        from zoneinfo import ZoneInfo
        self.tz=ZoneInfo(e.get('TIMEZONE','Europe/Moscow'))
        self.day=date.fromisoformat(e.get('BIRTHDAY_DATE','2026-12-17'))
        self.when=datetime.combine(self.day,clock.fromisoformat(e.get('BIRTHDAY_TIME','00:00')),self.tz)
        self.daily_time=clock.fromisoformat(e.get('DAILY_TIME','19:19'))
        self.path=Path(e.get('DB_PATH',str(Path(e.get('RAILWAY_VOLUME_MOUNT_PATH','data'))/'birthday.sqlite3')))
        self.port=int(e.get('PORT','8080')); self.base=e.get('PUBLIC_URL','').strip().rstrip('/') or ('https://'+e['RAILWAY_PUBLIC_DOMAIN'].strip().rstrip('/') if e.get('RAILWAY_PUBLIC_DOMAIN') else '')
        if self.base:
            u=urlsplit(self.base)
            if u.scheme!='https' or not u.hostname or u.path or u.query or u.fragment or u.username: raise ValueError('PUBLIC_URL — HTTPS origin без пути')
        self.transport=e.get('BOT_TRANSPORT','aiogram')
        if self.transport not in ('aiogram','http'): raise ValueError('BOT_TRANSPORT: aiogram или http')
    def now(self): return datetime.now(self.tz)
    def allowed(self,uid): return uid in (self.admin,self.girl)
    def unlocked(self,uid,now=None): return uid==self.admin or (now or self.now())>=self.when
class Store:
    def __init__(self,path):
        self.path=Path(path); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db() as c:
            c.executescript('''PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, started INTEGER DEFAULT 0, screen TEXT DEFAULT 'menu');
            CREATE TABLE IF NOT EXISTS seen(id INTEGER, screen TEXT, PRIMARY KEY(id,screen));
            CREATE TABLE IF NOT EXISTS delivery(event TEXT PRIMARY KEY, state TEXT);
            CREATE TABLE IF NOT EXISTS prefs(id INTEGER PRIMARY KEY, daily INTEGER DEFAULT 0, birthday INTEGER DEFAULT 1);
            CREATE TABLE IF NOT EXISTS web_progress(id INTEGER, item TEXT, PRIMARY KEY(id,item));
            CREATE TABLE IF NOT EXISTS active(id INTEGER PRIMARY KEY, message INTEGER);
            CREATE TABLE IF NOT EXISTS active_art(id INTEGER PRIMARY KEY, message INTEGER, card TEXT);
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
            CREATE TABLE IF NOT EXISTS links(nonce TEXT PRIMARY KEY, uid INTEGER, expires INTEGER, used INTEGER DEFAULT 0);
            ''')
    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=10)) as c:
            with c: yield c
    def start(self,uid):
        with self.db() as c: c.execute('INSERT INTO users(id,started) VALUES(?,1) ON CONFLICT(id) DO UPDATE SET started=1',(uid,))
    def visit(self,uid,screen):
        with self.db() as c:
            c.execute('INSERT INTO users(id,screen) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET screen=excluded.screen',(uid,screen)); c.execute('INSERT OR IGNORE INTO seen VALUES(?,?)',(uid,screen))
    def status(self,uid):
        with self.db() as c: return c.execute('SELECT started,screen,(SELECT count(*) FROM seen WHERE id=?) FROM users WHERE id=?',(uid,uid)).fetchone()
    def started(self,uid):
        s=self.status(uid); return bool(s and s[0])
    def claim(self,event):
        with self.db() as c: return c.execute('INSERT OR IGNORE INTO delivery VALUES(?,?)',(event,'sending')).rowcount==1
    def mark(self,event,state):
        with self.db() as c: c.execute('UPDATE delivery SET state=? WHERE event=?',(state,event))
    def release(self,event):
        with self.db() as c: c.execute('DELETE FROM delivery WHERE event=? AND state="sending"',(event,))
    def deliveries(self):
        with self.db() as c: return dict(c.execute('SELECT event,state FROM delivery ORDER BY event'))
    def prefs(self,uid):
        with self.db() as c: return c.execute('SELECT daily,birthday FROM prefs WHERE id=?',(uid,)).fetchone() or (0,1)
    def pref(self,uid,key,value):
        if key not in ('daily','birthday'): raise ValueError('preference')
        with self.db() as c:
            c.execute('INSERT OR IGNORE INTO prefs(id) VALUES(?)',(uid,)); c.execute(f'UPDATE prefs SET {key}=? WHERE id=?',(int(bool(value)),uid))
    def progress(self,uid):
        with self.db() as c: return [r[0] for r in c.execute('SELECT item FROM web_progress WHERE id=? ORDER BY item',(uid,))]
    def complete(self,uid,item):
        if item not in PROGRESS_KEYS: raise ValueError('progress')
        with self.db() as c: c.execute('INSERT OR IGNORE INTO web_progress VALUES(?,?)',(uid,item))
    def active(self,uid):
        with self.db() as c:
            r=c.execute('SELECT message FROM active WHERE id=?',(uid,)).fetchone(); return r[0] if r else None
    def active_card(self,uid):
        with self.db() as c:
            row=c.execute('SELECT a.card FROM active_art a JOIN active b ON a.id=b.id AND a.message=b.message WHERE a.id=?',(uid,)).fetchone()
            return row[0] if row else None
    def set_active(self,uid,msg,card=None):
        with self.db() as c:
            c.execute('INSERT INTO active VALUES(?,?) ON CONFLICT(id) DO UPDATE SET message=excluded.message',(uid,msg))
            c.execute('INSERT INTO active_art VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET message=excluded.message,card=excluded.card',(uid,msg,card))
    def keyboard_migrated(self,uid):
        with self.db() as c:
            return c.execute('SELECT 1 FROM meta WHERE key=?',(f'inline_ui_v2:{uid}',)).fetchone() is not None
    def mark_keyboard_migrated(self,uid):
        with self.db() as c:
            c.execute('INSERT OR IGNORE INTO meta VALUES(?,?)',(f'inline_ui_v2:{uid}','1'))
    def offset(self):
        with self.db() as c:
            r=c.execute("SELECT value FROM meta WHERE key='offset'").fetchone(); return int(r[0]) if r else 0
    def save_offset(self,value):
        with self.db() as c: c.execute("INSERT INTO meta VALUES('offset',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(str(value),))
    def issue_link(self,uid,now=None):
        now=int(time.time() if now is None else now); nonce=secrets.token_urlsafe(32)
        with self.db() as c:
            c.execute('DELETE FROM links WHERE expires<?',(now,)); c.execute('INSERT INTO links VALUES(?,?,?,0)',(hashlib.sha256(nonce.encode()).hexdigest(),uid,now+900))
        return nonce
    def redeem_link(self,nonce,now=None):
        now=int(time.time() if now is None else now); digest=hashlib.sha256(nonce.encode()).hexdigest()
        with self.db() as c:
            row=c.execute('UPDATE links SET used=1 WHERE nonce=? AND used=0 AND expires>=? RETURNING uid',(digest,now)).fetchone()
            return row[0] if row else None
PROGRESS_KEYS={'cake','film','scratch','opened','letter','wishes','future','promise','molly','final','gallery','quest'}|{f'love:{i}' for i in range(19)}|{f'flower:{i}' for i in range(19)}|{f'gift:{i}' for i in range(3)}
def verify_init(raw,token,now=None):
    if not raw or len(raw)>16000: return None
    try:
        pairs=parse_qsl(raw,keep_blank_values=True,strict_parsing=True,max_num_fields=40)
        fields=dict(pairs)
        if len(fields)!=len(pairs): return None
        signature=fields.pop('hash'); msg='\n'.join(f'{k}={v}' for k,v in sorted(fields.items()))
        secret=hmac.digest(b'WebAppData',token.encode(),'sha256')
        if not hmac.compare_digest(hmac.new(secret,msg.encode(),hashlib.sha256).hexdigest(),signature): return None
        age=(time.time() if now is None else now)-int(fields['auth_date'])
        if age < -60 or age>86400: return None
        uid=json.loads(fields['user'])['id']; return uid if type(uid) is int and uid>0 else None
    except (ValueError,TypeError,KeyError,UnicodeError): return None
@dataclass(frozen=True)
class Event:
    key:str; due:datetime; end:datetime; text:str; photo:int|None=None

def due_events(cfg,now,daily,birthday):
    result=[]
    if birthday:
        day=cfg.day; start=cfg.when; midnight=datetime.combine(day+timedelta(days=1),clock(0),cfg.tz)
        slots=[(start,WELCOME,None,'midnight'),(datetime.combine(day,clock(9),cfg.tz),'Доброе утро, именинница. ♡ Надеюсь, сегодня у тебя будет много поводов улыбнуться. Загляни в свой подарок, когда захочешь.',None,'morning'),(datetime.combine(day,clock(11,19),cfg.tz),'Зай, держи девятнадцать цветочков. Собери свой маленький букет внутри подарка. ♡',None,'bouquet'),(datetime.combine(day,clock(13,19),cfg.tz),'У нас тут маленькое поздравление от самой ушастой участницы семьи. 🐾\n\n'+MOLLY,6,'molly'),(datetime.combine(day,clock(16),cfg.tz),'Юля, я собрал несколько наших кадров в маленький фильм. Посмотри, когда захочется. Я тебя люблю.',None,'film'),(datetime.combine(day,clock(19,19),cfg.tz),'Зай, 19:19. Девятнадцать звёзд с причинами моей любви ждут тебя внутри подарка. А ещё один конверт — от меня, тебе.',None,'evening'),(datetime.combine(day,clock(22),cfg.tz),'Зай, у меня для тебя осталась маленькая секретная открытка. Открой её, когда будет минутка. ♡',None,'night'),(datetime.combine(day,clock(23,50),cfg.tz),'Зай, вот и заканчивается твой день рождения. Очень надеюсь, что сегодня смог хотя бы немного тебя порадовать. Хочу, чтобы твои 19 были наполнены счастливыми моментами. Впереди ещё столько всего: мы с тобой, наши мечты и наша ушастая Молли. Очень люблю тебя, Юль. И не только сегодня. ❤️',None,'closing')]
        slots=sorted([s for s in slots if start<=s[0]<midnight],key=lambda s:s[0])
        for i,(due,text,photo,key) in enumerate(slots):
            # Primary message catches up until end of birthday; other slots expire at next slot.
            end=midnight if key=='midnight' or i+1==len(slots) else slots[i+1][0]
            if due<=now<end: result.append(Event('birthday:'+day.isoformat()+':'+key,due,end,text,photo))
    if daily and now.date()>cfg.day:
        due=datetime.combine(now.date(),cfg.daily_time,cfg.tz); end=due+timedelta(hours=2)
        if due<=now<end: result.append(Event('daily:'+now.date().isoformat(),due,end,DAILY[(now.date()-cfg.day).days%len(DAILY)]))
    return result
