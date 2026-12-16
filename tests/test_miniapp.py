import hashlib,hmac,json
from urllib.parse import urlencode
import pytest
from miniapp import authenticate,summary

def signed():
    d={'auth_date':'1000','user':json.dumps({'id':123})}
    key=hmac.new(b'WebAppData',b'token',hashlib.sha256).digest()
    d['hash']=hmac.new(key,'\n'.join(f'{k}={v}' for k,v in sorted(d.items())).encode(),hashlib.sha256).hexdigest()
    return urlencode(d)

def test_auth():
    assert authenticate(signed(),'token',1001)==123
    with pytest.raises(ValueError): authenticate(signed(),'wrong',1001)
    with pytest.raises(ValueError): authenticate(signed(),'token',5000)
    with pytest.raises(ValueError): authenticate(signed()+'&auth_date=1001','token',1001)

def test_wr():
    assert summary([{'outcome':1},{'outcome':2},{'outcome':3}])['wr']==50
    assert summary([])['wr'] is None

def test_invalid_user():
    with pytest.raises((ValueError,KeyError)):
        authenticate('auth_date=1000','token',1000)

def test_dashboard_pagination(tmp_path):
    import sqlite3,time
    from miniapp import dashboard
    from types import SimpleNamespace
    db=tmp_path/'db.sqlite'
    def connect(): return sqlite3.connect(db)
    with connect() as c:
        c.execute('CREATE TABLE matches(match_id INTEGER PRIMARY KEY,start_time INTEGER,outcome INTEGER,kills INTEGER,deaths INTEGER,assists INTEGER,hero_id INTEGER,duration INTEGER,net_worth INTEGER)')
        c.executemany('INSERT INTO matches VALUES(?,?,?,?,?,?,?,?,?)',[(i,int(time.time())-i,1,2,3,4,5,600,1000) for i in range(1,62)])
    b=SimpleNamespace(connect_db=connect,hero_name=str,ACCOUNT_ID=1,current_activity_snapshot=lambda:{})
    d=dashboard(b,'all',0,1)
    assert d['stats']['games']==61 and len(d['matches'])==11 and d['pages']==2
    assert dashboard(b,'ranked',0)['stats']['games']==0
    assert dashboard(b,'all',0,999)['page']==1
