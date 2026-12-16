import asyncio, hashlib,hmac,json,tempfile,time,unittest
from datetime import datetime,timedelta
from pathlib import Path
from urllib.parse import urlencode
from aiohttp.test_utils import TestClient,TestServer
from aiohttp import web
from core import *
from bot import *
from webserver import make_app

def config(path,**kw): return Config({'BOT_TOKEN':'123456:example-token-not-real','ADMIN_ID':'11','GIRLFRIEND_ID':'22','DB_PATH':str(path),'PUBLIC_URL':'https://example.invalid',**kw})
def signed(uid,token,when=None):
    fields={'auth_date':str(int(time.time() if when is None else when)),'user':json.dumps({'id':uid},separators=(',',':')),'query_id':'test'}
    msg='\n'.join(f'{k}={v}' for k,v in sorted(fields.items())); fields['hash']=hmac.new(hmac.digest(b'WebAppData',token.encode(),'sha256'),msg.encode(),hashlib.sha256).hexdigest(); return urlencode(fields)
class FakeAPI:
    def __init__(self): self.calls=[]; self.mid=0; self.fail=None; self.edit_fail=None
    async def call(self,method,**args):
        self.calls.append((method,args))
        if self.fail and method in ('sendMessage','sendPhoto'): raise self.fail
        if self.edit_fail and method in ('editMessageMedia','editMessageCaption'): raise self.edit_fail
        if method in ('sendMessage','sendPhoto'): self.mid+=1; return {'message_id':self.mid}
        return True
    def sent(self,uid): return [args for method,args in self.calls if method in ('sendMessage','sendPhoto') and args['chat_id']==uid]

def message(uid,text,mid=1,chat=None): return {'message':{'message_id':mid,'from':{'id':uid},'chat':{'id':uid if chat is None else chat,'type':'private' if chat is None else 'group'},'text':text}}
def callback(uid,data,mid): return {'callback_query':{'id':'q','from':{'id':uid},'data':data,'message':{'message_id':mid,'chat':{'id':uid,'type':'private'}}}}
class CoreTests(unittest.TestCase):
    def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.cfg=config(Path(self.tmp.name)/'db'); self.db=Store(self.cfg.path)
    def test_config(self):
        self.assertEqual(self.cfg.when.hour,0); self.assertEqual(str(self.cfg.tz),'Europe/Moscow')
        with self.assertRaises(ValueError): config(self.cfg.path,GIRLFRIEND_ID='11')
        with self.assertRaises(ValueError): config(self.cfg.path,PUBLIC_URL='http://bad')
    def test_start_progress_prefs_restart(self):
        self.db.visit(22,'waiting'); self.assertFalse(self.db.started(22)); self.db.start(22); self.db.visit(22,'letter'); self.db.complete(22,'love:0'); self.db.complete(22,'love:0'); self.db.pref(22,'daily',True); self.db.set_active(22,9); self.db.save_offset(55)
        fresh=Store(self.cfg.path); self.assertTrue(fresh.started(22)); self.assertEqual(fresh.progress(22),['love:0']); self.assertEqual(fresh.progress(11),[]); self.assertEqual(fresh.prefs(22),(1,1)); self.assertEqual(fresh.active(22),9); self.assertEqual(fresh.offset(),55)
    def test_claim_restart(self):
        self.assertTrue(self.db.claim('a')); self.assertFalse(Store(self.cfg.path).claim('a')); self.db.mark('a','sent'); self.assertEqual(self.db.deliveries()['a'],'sent')
    def test_auth(self):
        token=self.cfg.token; s=signed(22,token); self.assertEqual(verify_init(s,token),22); self.assertIsNone(verify_init(s+'x',token)); self.assertIsNone(verify_init(s+'&user=bad',token)); self.assertIsNone(verify_init(signed(22,token,time.time()-86401),token)); self.assertIsNone(verify_init(signed(22,token,time.time()+100),token)); self.assertIsNone(verify_init(s,'bad'))
    def test_one_time_link(self):
        nonce=self.db.issue_link(22,100); self.assertEqual(self.db.redeem_link(nonce,101),22); self.assertIsNone(self.db.redeem_link(nonce,102)); self.assertIsNone(self.db.redeem_link(self.db.issue_link(22,100),1001))
    def test_schedule(self):
        w=self.cfg.when; self.assertEqual(due_events(self.cfg,w-timedelta(seconds=1),0,1),[])
        self.assertEqual([x.key.split(':')[-1] for x in due_events(self.cfg,w,0,1)],['midnight']); self.assertEqual([x.key.split(':')[-1] for x in due_events(self.cfg,w+timedelta(hours=13,minutes=19),0,1)],['midnight','molly']); self.assertEqual(due_events(self.cfg,w+timedelta(days=1),0,1),[])
        self.assertEqual(due_events(self.cfg,w,0,0),[]); self.assertEqual(len(due_events(self.cfg,w+timedelta(days=1,hours=19,minutes=19),1,1)),1)
    def test_all_callback_targets(self):
        keys=['menu','waiting','welcome','settings','help','card','love','surprise','gallery','birthday','moments','letters','dreams']+list(SECTIONS)+[f'{k}:{i}' for k,(_,a) in SECTIONS.items() for i in range(len(a))]+[f'gallery:{i}' for i in range(8)]+[f's:{i}:{j}' for i,a in enumerate(SURPRISES) for j in range(len(a))]
        for k in keys:
            with self.subTest(k=k):
                t,markup,p=screen(k,self.cfg.base); self.assertTrue(t); self.assertLessEqual(len(t),1024 if p is not None else 4096)
                self.assertIsInstance(p,Path); self.assertTrue(p.is_file()); self.assertGreater(p.stat().st_size,1000)
                for row in markup['inline_keyboard']:
                    for button in row:
                        if 'callback_data' in button:
                            c=button['callback_data']; self.assertLessEqual(len(c.encode()),64)
                            if c=='card' or c.startswith('pref:'): continue
                            screen(c,self.cfg.base)
        self.assertEqual(len(REASONS),19); self.assertEqual(len(WISHES),19); self.assertEqual(len(PHOTO_NAMES),8)
class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self): self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.cfg=config(Path(self.tmp.name)/'db',BIRTHDAY_DATE='2020-12-17'); self.db=Store(self.cfg.path); self.api=FakeAPI(); self.s=Service(self.cfg,self.db,self.api)
    async def test_access_admin_and_start(self):
        await self.s.handle(message(33,'/start')); await self.s.handle(message(22,'/start',chat=-10)); self.assertEqual(self.api.calls,[])
        await self.s.handle(message(11,'/test')); self.assertEqual(self.api.sent(22),[]); self.assertTrue(self.db.started(11)); await self.s.handle(message(22,'/start')); self.assertTrue(self.db.started(22)); await self.s.handle(message(22,'/admin')); self.assertFalse(any('Доставки:' in x.get('text','') for x in self.api.sent(22)))
    async def test_prebirthday_and_commands(self):
        self.cfg.when=self.cfg.now()+timedelta(days=2); await self.s.handle(message(22,'/start')); self.assertEqual(self.db.status(22)[1],'waiting'); await self.s.handle(message(22,'/letter')); self.assertEqual(self.db.status(22)[1],'waiting'); await self.s.handle(message(11,'/test')); self.assertEqual(self.db.status(11)[1],'welcome')
        self.cfg.when=self.cfg.now()-timedelta(seconds=1)
        for k,_ in COMMANDS:
            await self.s.handle(message(22,'/'+k)); self.assertTrue(self.api.sent(22))
    async def test_all_routes_and_preferences(self):
        await self.s.handle(message(22,'/start'))
        await self.s.handle(message(22,'/menu')); mid=self.db.active(22)
        await self.s.handle(callback(22,'gallery',mid)); photo_mid=self.db.active(22); self.assertEqual(mid,photo_mid); count=len(self.api.sent(22)); await self.s.handle(callback(22,'gallery:1',mid)); self.assertEqual(len(self.api.sent(22)),count); self.assertEqual(self.db.active_card(22),'gallery-1.jpg')
        for i in range(1,8): await self.s.handle(callback(22,f'gallery:{i}',self.db.active(22)))
        await self.s.handle(message(22,'/settings')); await self.s.handle(callback(22,'pref:daily:1',self.db.active(22))); self.assertEqual(self.db.prefs(22),(1,1)); await self.s.handle(callback(22,'pref:daily:0',self.db.active(22))); self.assertEqual(self.db.prefs(22),(0,1))
        for k,(_,arr) in SECTIONS.items():
            await self.s.handle(message(22,'/'+k))
            for i in range(len(arr)): await self.s.handle(callback(22,f'{k}:{i}',self.db.active(22)))
        for i,arr in enumerate(SURPRISES):
            for j in range(len(arr)): await self.s.handle(callback(22,f's:{i}:{j}',self.db.active(22)))
        await self.s.handle(callback(22,'invalid',self.db.active(22))); self.assertEqual(self.db.status(22)[1],'menu'); self.assertEqual(self.db.active(22),mid); self.assertEqual(len(self.api.sent(22)),count)
    async def test_same_message_repeated_restart_and_repair(self):
        await self.s.handle(message(22,'/start')); mid=self.db.active(22); count=len(self.api.sent(22))
        await self.s.handle(message(22,'/letter')); await self.s.handle(callback(22,'letter:1',mid)); await self.s.handle(callback(22,'letter:1',mid)); await self.s.handle(message(22,'/start')); await self.s.handle(message(22,'/card'))
        self.assertEqual(self.db.active(22),mid); self.assertEqual(len(self.api.sent(22)),count)
        self.assertTrue(any(m=='editMessageCaption' for m,_ in self.api.calls)); self.assertTrue(any(m=='editMessageMedia' for m,_ in self.api.calls))
        self.s=Service(self.cfg,Store(self.cfg.path),self.api); await self.s.handle(message(22,'/menu')); self.assertEqual(self.db.active(22),mid)
        self.api.edit_fail=APIError(400,'Bad Request: message is not modified'); await self.s.handle(message(22,'/menu')); self.assertEqual(len(self.api.sent(22)),count)
        self.api.edit_fail=APIError(429,'retry',1)
        with self.assertRaises(APIError): await self.s.show(22,'letter')
        self.assertEqual(len(self.api.sent(22)),count); self.assertEqual(self.db.status(22)[1],'menu')
        self.api.edit_fail=APIError(400,'Bad Request: message to edit not found'); await self.s.handle(message(22,'/menu')); self.assertNotEqual(self.db.active(22),mid); self.assertEqual(len(self.api.sent(22)),count+1)
        self.api.edit_fail=None; current=self.db.active(22); await self.s.handle(callback(22,'letter',mid)); self.assertEqual(self.db.active(22),current); self.assertEqual(self.db.status(22)[1],'menu')
    async def test_waiting_covers_private_and_admin(self):
        self.cfg.when=self.cfg.now()+timedelta(days=2); await self.s.handle(message(22,'/start')); mid=self.db.active(22)
        self.assertEqual(self.db.active_card(22),'waiting.jpg'); await self.s.handle(message(22,'/settings')); self.assertEqual(self.db.active_card(22),'guide.jpg'); await self.s.handle(message(22,'/help')); self.assertEqual(self.db.active_card(22),'guide.jpg'); self.assertEqual(self.db.active(22),mid)
        await self.s.handle(message(11,'/test')); await self.s.handle(message(11,'/admin')); self.assertEqual(self.db.active_card(11),'admin.jpg'); self.assertEqual(self.db.active(22),mid)
    async def test_delivery_retry_and_uncertain(self):
        w=self.cfg.when; await self.s.tick(w); self.assertEqual(self.api.sent(22),[]); self.db.start(22); self.api.fail=APIError(429,'retry',1); await self.s.tick(w); self.assertEqual(self.db.deliveries(),{}); self.api.fail=None; self.s.retry_until.clear(); await self.s.tick(w); before=len(self.api.sent(22)); self.s=Service(self.cfg,Store(self.cfg.path),self.api); await self.s.tick(w); self.assertEqual(len(self.api.sent(22)),before)
        self.api.fail=RuntimeError('network'); await self.s.tick(w+timedelta(hours=9)); self.assertIn('uncertain',self.db.deliveries().values()); self.api.fail=None; before=len(self.api.sent(22)); await self.s.tick(w+timedelta(hours=9)); self.assertEqual(len(self.api.sent(22)),before)
    async def test_manual_send_and_resend(self):
        self.db.start(22); await self.s.handle(message(11,'/send Привет',mid=99)); await self.s.handle(message(11,'/send Привет',mid=99)); self.assertEqual(len(self.api.sent(22)),1); await self.s.handle(message(11,'/resend')); mid=self.api.mid; await self.s.handle(callback(11,'admin:resend',mid)); await self.s.handle(callback(11,'admin:resend',mid)); self.assertEqual(len(self.api.sent(22)),2)
    async def test_migrate_old_panel_and_keyboard(self):
        self.db.start(22); self.db.set_active(22,40,'menu.jpg'); self.api.mid=50
        await self.s.handle(message(22,'/start',mid=50)); active=self.db.active(22)
        self.assertGreater(active,50); self.assertTrue(self.db.keyboard_migrated(22))
        self.assertIn(('deleteMessage',{'chat_id':22,'message_id':40}),self.api.calls)
        self.assertEqual(self.api.sent(22)[0]['reply_markup'],{'remove_keyboard':True})
        self.assertEqual(self.api.sent(22)[-1]['photo'],card_path('menu'))
        self.s=Service(self.cfg,Store(self.cfg.path),self.api); self.api.mid=60
        await self.s.handle(message(22,'/menu',mid=60)); current=self.db.active(22)
        self.assertGreater(current,60); self.assertNotEqual(current,active)
        self.assertEqual(sum(x.get('reply_markup')=={'remove_keyboard':True} for x in self.api.sent(22)),1)
        count=len(self.api.sent(22))
        await self.s.handle(callback(22,'letter',current)); await self.s.handle(callback(22,'menu',current))
        self.assertEqual(self.db.active(22),current); self.assertEqual(len(self.api.sent(22)),count)
    async def test_legacy_keyboard_recovery_and_stale_toast(self):
        self.db.start(22); self.db.set_active(22,10,'menu.jpg'); self.api.mid=20
        await self.s.handle(message(22,OPEN,mid=20)); current=self.db.active(22)
        self.assertGreater(current,20); self.assertIn(('deleteMessage',{'chat_id':22,'message_id':20}),self.api.calls)
        self.assertTrue(self.api.sent(22)[-1]['reply_markup']['inline_keyboard'][0][0]['web_app'])
        await self.s.handle(callback(22,'letter',10)); self.assertEqual(self.db.active(22),current)
        self.assertIn('старая карточка',self.api.calls[-1][1]['text'])
        calls=len(self.api.calls); await self.s.handle(message(22,'обычное сообщение',mid=99)); self.assertEqual(len(self.api.calls),calls)
    async def test_notification_menu_reanchors_without_deleting_notification(self):
        await self.s.handle(message(22,'/start')); old=self.db.active(22)
        await self.s.tick(self.cfg.when); notification=self.api.mid
        await self.s.handle(callback(22,'menu',notification)); active=self.db.active(22)
        self.assertGreater(active,notification); self.assertIn(('deleteMessage',{'chat_id':22,'message_id':old}),self.api.calls)
        self.assertNotIn(('deleteMessage',{'chat_id':22,'message_id':notification}),self.api.calls)
    async def test_failed_fresh_panel_preserves_old_panel(self):
        await self.s.handle(message(22,'/start')); old=self.db.active(22); self.api.fail=APIError(429,'retry',1)
        with self.assertRaises(APIError): await self.s.handle(message(22,'/menu',mid=99))
        self.assertEqual(self.db.active(22),old); self.assertFalse(any(m=='deleteMessage' for m,_ in self.api.calls))
    async def test_photo_id_cache_and_invalid_reference_fallback(self):
        class PhotoAPI(FakeAPI):
            async def call(self,method,**args):
                value=args.get('photo') or (args.get('media') or {}).get('media')
                if value=='cached-photo' and self.fail_cache:
                    self.calls.append((method,args)); self.fail_cache=False; raise APIError(400,'wrong file identifier')
                result=await super().call(method,**args)
                if method in ('sendPhoto','editMessageMedia'):
                    return {'message_id':self.mid,'photo':[{'file_id':'cached-photo'}]}
                return result
            fail_cache=False
        api=PhotoAPI(); self.s=Service(self.cfg,self.db,api)
        await self.s.show(22,'menu'); await self.s.show(22,'letter'); await self.s.show(22,'menu')
        self.assertEqual(api.calls[-1][1]['media']['media'],'cached-photo')
        api.fail_cache=True; await self.s.show(22,'letter')
        self.assertEqual(api.calls[-1][1]['media']['media'],card_path('letter'))
    async def test_shared_heart_progress(self):
        await self.s.handle(message(22,'/start')); mid=self.db.active(22)
        await self.s.handle(callback(22,'love',mid)); await self.s.handle(callback(22,'love:3',mid)); await self.s.handle(callback(22,'love',mid))
        self.assertIn('love:3',self.db.progress(22)); self.assertIn('1 из 19',self.api.calls[-1][1]['caption'])
        self.assertTrue(any(b['text']=='✓ 4' for row in self.api.calls[-1][1]['reply_markup']['inline_keyboard'] for b in row))
    async def test_setup_unknown_chat(self):
        class UnknownChat(FakeAPI):
            async def call(self,method,**args):
                if method=='setChatMenuButton' or method=='setMyCommands' and args.get('scope',{}).get('type')=='chat':
                    raise APIError(400,'Bad Request: chat not found')
                return await super().call(method,**args)
        api=UnknownChat(); service=Service(self.cfg,self.db,api)
        await service.setup(); await service.handle(message(11,'/start')); await service.handle(message(22,'/start'))
        self.assertTrue(self.db.active(11)); self.assertTrue(self.db.active(22))
    async def test_scheduled_art_without_panel_replacement(self):
        await self.s.handle(message(22,'/start')); mid=self.db.active(22); w=self.cfg.when
        for hours,minutes,name in [(0,0,'welcome'),(9,0,'wishes'),(11,19,'wishes'),(13,19,'molly'),(16,0,'gallery-0'),(19,19,'love'),(22,0,'final'),(23,50,'final')]:
            await self.s.tick(w+timedelta(hours=hours,minutes=minutes))
            self.assertEqual(self.api.sent(22)[-1]['photo'],card_path(name)); self.assertEqual(self.db.active(22),mid)
        self.assertEqual(len([v for v in self.db.deliveries().values() if v=='sent']),8)
    async def test_setup(self):
        await self.s.setup(); self.assertEqual(len([x for x in self.api.calls if x[0]=='setMyCommands']),2); self.assertEqual(len([x for x in self.api.calls if x[0]=='setChatMenuButton']),2)
    async def test_http_transport(self):
        async def handler(r):
            if r.content_type.startswith('multipart'):
                form=await r.post(); self.assertEqual(form['chat_id'],'22'); 
                if 'media' in form:
                    media=json.loads(form['media']); self.assertEqual(media['media'],'attach://card_file'); self.assertEqual(media['type'],'photo'); self.assertEqual(media['caption'],'hello'); self.assertEqual(form['card_file'].file.read(),card_path('letter').read_bytes())
                else: self.assertGreater(len(form['photo'].file.read()),100)
                return web.json_response({'ok':True,'result':{'message_id':3}})
            payload=await r.json(); return web.json_response({'ok':True,'result':payload})
        app=web.Application();app.router.add_post('/{method}',handler); server=TestServer(app); await server.start_server(); api=HTTPAPI(self.cfg.token,str(server.make_url('/')).rstrip('/')); await api.open()
        try:
            self.assertEqual(await api.call('sendMessage',chat_id=22,text='hi'),{'chat_id':22,'text':'hi'}); self.assertEqual((await api.call('sendPhoto',chat_id=22,photo=photo_path(0)))['message_id'],3)
            self.assertEqual((await api.call('editMessageMedia',chat_id=22,message_id=3,media={'type':'photo','media':card_path('letter'),'caption':'hello'}))['message_id'],3)
        finally: await api.close();await server.close()
class StartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_lifecycle(self):
        import main
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            cfg=config(Path(d)/'db',BOT_TRANSPORT='http',PORT='0');api=FakeAPI()
            async def no_op(): pass
            api.open=no_op;api.close=no_op
            with patch.object(main,'Config',return_value=cfg),patch.object(main,'HTTPAPI',return_value=api),patch.object(Service,'poll',no_op_service),patch.object(Service,'scheduler',no_op_service):
                await main.main()
            self.assertTrue(any(method=='setMyCommands' for method,_ in api.calls))
            self.assertTrue(cfg.path.is_file())
async def no_op_service(self): pass
class WebTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self): self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.cfg=config(Path(self.tmp.name)/'db',BIRTHDAY_DATE='2020-12-17'); self.db=Store(self.cfg.path); self.client=TestClient(TestServer(make_app(self.cfg,self.db))); await self.client.start_server(); self.addAsyncCleanup(self.client.close)
    def auth(self,uid): return {'Authorization':'tma '+signed(uid,self.cfg.token)}
    async def test_private_data_and_photos(self):
        for p in ['/api/data','/api/photo/0']:
            self.assertEqual((await self.client.get(p)).status,401); self.assertEqual((await self.client.get(p,headers=self.auth(33))).status,401)
        r=await self.client.get('/api/data',headers=self.auth(22)); self.assertEqual(r.status,200); self.assertEqual(len((await r.json())['reasons']),19); self.assertEqual(r.headers['Cache-Control'],'no-store')
        for i in range(8):
            r=await self.client.get(f'/api/photo/{i}',headers=self.auth(22)); self.assertEqual(await r.read(),photo_path(i).read_bytes())
        self.assertEqual((await self.client.get('/api/photo/8',headers=self.auth(22))).status,404); self.assertEqual((await self.client.get('/assets/photos/01-yulia.jpg')).status,404)
    async def test_private_section_covers(self):
        for name in ('welcome','menu','letter','love','wishes','future','promise','molly','surprise','support','quest','final','settings','card'):
            url='/api/cover/'+name
            self.assertEqual((await self.client.get(url)).status,401)
            self.assertEqual((await self.client.get(url,headers=self.auth(33))).status,401)
            r=await self.client.get(url,headers=self.auth(22)); self.assertEqual(r.status,200); self.assertEqual(await r.read(),card_path(name).read_bytes()); self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual((await self.client.get('/api/cover/admin',headers=self.auth(22))).status,404)
        self.assertEqual((await self.client.get('/assets/cards/letter.jpg')).status,404)
        self.cfg.when=self.cfg.now()+timedelta(days=1)
        self.assertEqual((await self.client.get('/api/cover/letter',headers=self.auth(22))).status,403)
    async def test_lock_and_admin(self):
        self.cfg.when=self.cfg.now()+timedelta(days=1); r=await self.client.get('/api/data',headers=self.auth(22)); self.assertTrue((await r.json())['locked']); self.assertEqual((await self.client.get('/api/photo/0',headers=self.auth(22))).status,403); self.assertFalse((await (await self.client.get('/api/data',headers=self.auth(11))).json())['locked'])
    async def test_progress_and_prefs(self):
        a=self.auth(22); self.assertEqual((await self.client.post('/api/progress',json={'item':'bad'},headers=a)).status,400); self.assertEqual((await self.client.post('/api/progress',json={'item':'love:1'},headers=a)).status,200); self.assertEqual(self.db.progress(22),['love:1']); self.assertEqual((await self.client.post('/api/prefs',json={'key':'daily','value':True},headers=a)).status,200); self.assertEqual(self.db.prefs(22),(1,1)); self.assertEqual((await self.client.post('/api/prefs',json={'key':'daily','value':'true'},headers=a)).status,400)
    async def test_card_exchange(self):
        nonce=self.db.issue_link(22); r=await self.client.post('/api/exchange',json={'nonce':nonce}); session=(await r.json())['session']; self.assertEqual((await self.client.get('/api/data',headers={'Authorization':'card '+session})).status,200); self.assertEqual((await self.client.post('/api/exchange',json={'nonce':nonce})).status,401); self.assertEqual((await self.client.get('/api/data',headers={'Authorization':'card '+session+'x'})).status,401)
    async def test_shell_assets_health(self):
        for path in ['/','/card','/static/style.css','/static/app.js','/health']: self.assertEqual((await self.client.get(path)).status,200)
        self.assertEqual((await self.client.get('/static/../core.py')).status,404)
if __name__=='__main__': unittest.main()
