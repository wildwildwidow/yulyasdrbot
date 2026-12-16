import time, hmac, hashlib, json, base64
from aiohttp import web
from core import *
WEB=ROOT/'web'
def card_session(cfg,uid,now=None):
    exp=int(time.time() if now is None else now)+3600; payload=f'{uid}.{exp}'
    return payload+'.'+hmac.new(cfg.token.encode(),('card-session:'+payload).encode(),hashlib.sha256).hexdigest()
def validate_session(cfg,value,now=None):
    try:
        uid,exp,sig=value.split('.'); now=int(time.time() if now is None else now)
        if int(exp)<now or int(exp)>now+3600: return None
        expected=hmac.new(cfg.token.encode(),f'card-session:{uid}.{exp}'.encode(),hashlib.sha256).hexdigest()
        return int(uid) if hmac.compare_digest(sig,expected) else None
    except (ValueError,TypeError): return None

def make_app(cfg,db):
    @web.middleware
    async def headers(request,handler):
        try: response=await handler(request)
        except web.HTTPException as e: response=web.Response(status=e.status,text=e.text,headers=e.headers)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex, nofollow','Content-Security-Policy':"default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'"})
        return response
    app=web.Application(middlewares=[headers],client_max_size=16*1024)
    def user(r,unlocked=True):
        auth=r.headers.get('Authorization',''); uid=None
        if auth.startswith('tma '): uid=verify_init(auth[4:],cfg.token)
        elif auth.startswith('card '): uid=validate_session(cfg,auth[5:])
        if not cfg.allowed(uid): raise web.HTTPUnauthorized(text='Открой подарок из Telegram.')
        if unlocked and not cfg.unlocked(uid): raise web.HTTPForbidden(text='Подарок пока закрыт.')
        return uid
    async def shell(r): return web.FileResponse(WEB/'index.html')
    async def asset(r):
        name=r.match_info['name']
        if name not in ('style.css','app.js'): raise web.HTTPNotFound()
        return web.FileResponse(WEB/name)
    async def health(r): return web.json_response({'status':'ok'})
    async def exchange(r):
        try: body=await r.json(); nonce=body['nonce']
        except (ValueError,KeyError,TypeError): raise web.HTTPBadRequest()
        if not isinstance(nonce,str) or not 30<=len(nonce)<=80: raise web.HTTPBadRequest()
        uid=db.redeem_link(nonce)
        if not cfg.allowed(uid) or not cfg.unlocked(uid): raise web.HTTPUnauthorized()
        return web.json_response({'session':card_session(cfg,uid)})
    async def data(r):
        uid=user(r,False)
        if not cfg.unlocked(uid): return web.json_response({'locked':True,'unlock':cfg.when.isoformat(),'serverNow':cfg.now().isoformat()})
        daily,birthday=db.prefs(uid)
        return web.json_response({'locked':False,'admin':uid==cfg.admin,'welcome':WELCOME,'letter':LETTER,'reasons':REASONS,'wishes':WISHES,'future':FUTURE,'futureCards':FUTURE_CARDS,'quest':QUEST,'promise':PROMISE,'final':FINAL,'molly':MOLLY,'support':SUPPORT,'surprises':SURPRISES,'photos':[{'id':i,'caption':c} for i,c in enumerate(PHOTO_CAPTIONS)],'progress':db.progress(uid),'daily':bool(daily),'birthday':bool(birthday)})
    async def progress(r):
        uid=user(r)
        try: body=await r.json(); db.complete(uid,body['item'])
        except (ValueError,KeyError,TypeError): raise web.HTTPBadRequest()
        return web.json_response({'progress':db.progress(uid)})
    async def prefs(r):
        uid=user(r)
        try:
            body=await r.json(); key=body['key']; value=body['value']
            if type(value) is not bool: raise ValueError()
            db.pref(uid,key,value)
        except (ValueError,KeyError,TypeError): raise web.HTTPBadRequest()
        d,b=db.prefs(uid); return web.json_response({'daily':bool(d),'birthday':bool(b)})
    async def photo(r):
        user(r)
        try: i=int(r.match_info['idx'])
        except ValueError: raise web.HTTPNotFound()
        if not 0<=i<len(PHOTO_NAMES): raise web.HTTPNotFound()
        return web.FileResponse(ROOT/'assets/photos'/PHOTO_NAMES[i])
    async def cover(r):
        user(r)
        name=r.match_info['name']
        if name not in {'welcome','menu','letter','love','wishes','future','promise','molly','surprise','support','quest','final','settings','card'}: raise web.HTTPNotFound()
        return web.FileResponse(ROOT/'assets/cards'/(name+'.jpg'))
    app.add_routes([web.get('/',shell),web.get('/card',shell),web.get('/static/{name}',asset),web.get('/health',health),web.post('/api/exchange',exchange),web.get('/api/data',data),web.post('/api/progress',progress),web.post('/api/prefs',prefs),web.get('/api/photo/{idx}',photo),web.get('/api/cover/{name}',cover)])
    return app
