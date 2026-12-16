"""UI tests in Chromium with signed test Telegram initData; no real Telegram calls."""
import os,tempfile,unittest
from pathlib import Path
from aiohttp.test_utils import TestServer,TestClient
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
from test_project import config,signed
from core import Store
from webserver import make_app
class BrowserTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.cfg=config(Path(self.tmp.name)/'db',BIRTHDAY_DATE='2020-12-17');self.db=Store(self.cfg.path)
        self.server=TestServer(make_app(self.cfg,self.db));self.client=TestClient(self.server);await self.client.start_server();self.addAsyncCleanup(self.client.close)
        self.pw=await async_playwright().start();self.addAsyncCleanup(self.pw.stop)
        self.browser=await self.pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox']);self.addAsyncCleanup(self.browser.close)
    async def new_page(self,width=390,uid=22,auth=True):
        p=await self.browser.new_page(viewport={'width':width,'height':844},device_scale_factor=1,is_mobile=True,has_touch=True,reduced_motion='reduce')
        self.errors=[];p.on('pageerror',lambda e:self.errors.append(str(e)));p._test_uid=uid;p._test_auth=auth;return p
    async def mount(self,p,card=False,nonce='',session='',target=''):
        import base64
        from pathlib import Path
        if not hasattr(p,'_bridge'):
            async def local(source,path,opts):
                opts=opts or {};r=await self.client.request(opts.get('method','GET'),path,headers=opts.get('headers',{}),data=opts.get('body'));return {'status':r.status,'body':base64.b64encode(await r.read()).decode(),'headers':dict(r.headers)}
            await p.expose_binding('localApi',local);p._bridge=True
        await p.set_content('<!doctype html><html lang="ru"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body><main id="app" class="shell"></main><div id="toast" class="toast" hidden></div></body></html>')
        await p.add_style_tag(content=Path('web/style.css').read_text())
        await p.evaluate("""({auth,nonce,session})=>{window.Telegram=auth?{WebApp:{initData:auth,ready(){},expand(){},BackButton:{show(){},hide(){},onClick(){}}}}:undefined;window.fetch=async(path,opts)=>{const r=await window.localApi(path,opts||{});return new Response(Uint8Array.from(atob(r.body),c=>c.charCodeAt(0)),{status:r.status,headers:r.headers})};window._session=session;Object.defineProperty(window,'sessionStorage',{configurable:true,value:{setItem(k,v){window._session=v},getItem(){return window._session}}});window.history.replaceState=()=>{};window._nonce=nonce;}""",{'auth':signed(p._test_uid,self.cfg.token) if p._test_auth else '', 'nonce':nonce,'session':session})
        js=Path('web/app.js').read_text().replace("cardMode=location.pathname==='/card'",'cardMode='+('true' if card else 'false')).replace('location.hash.slice(1)','window._nonce').replace("new URLSearchParams(location.search).get('open')",repr(target))
        # Fixture substitutes only browser location; all user interaction and API calls use the app code.
        await p.add_script_tag(content=js)
    async def click(self,p,action):
        target=p.locator(f'[data-action="{action}"]')
        if not await target.count() and action.startswith('view:'):
            groups={'gifts':['boxes','bouquet','love','scratch','surprise'],'moments':['film','gallery','molly'],'letters':['letter','wishes','final'],'dreams':['future','promise','support','quest']}
            group=next((k for k,v in groups.items() if action[5:] in v),None)
            if group: await p.locator(f'[data-action="view:{group}"]').click()
        await target.first.click();await p.wait_for_timeout(120)
    async def test_complete_mobile_journey(self):
        p=await self.new_page();await self.mount(p);await p.get_by_role('button',name='Открыть конверт ♡').wait_for()
        if os.environ.get('PREVIEW_DIR'):
            await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0");await p.screenshot(path=str(Path(os.environ['PREVIEW_DIR'])/'intro.png'),full_page=True)
        await self.click(p,'open');await p.locator('[data-action="view:gifts"]').wait_for();await p.wait_for_function("document.querySelectorAll('.tile-photo img').length===4 && [...document.querySelectorAll('.tile-photo img')].every(i=>i.naturalWidth>0)")
        self.assertTrue(await p.evaluate("[...document.querySelectorAll('.tile-photo img')].every(i=>{const a=i.getBoundingClientRect(),b=i.parentElement.getBoundingClientRect();return a.width>0&&a.height>0&&a.left>=b.left&&a.right<=b.right+1&&a.top>=b.top&&a.bottom<=b.bottom+1&&getComputedStyle(i).objectFit==='contain'})"))
        if os.environ.get('PREVIEW_DIR'):
            await p.wait_for_timeout(250);await p.screenshot(path=str(Path(os.environ['PREVIEW_DIR'])/'home.png'),full_page=True)
        await self.click(p,'view:love');await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0")
        for i in range(19): await self.click(p,'heart:'+str(i))
        await p.get_by_text('Все 19 — для тебя.').wait_for();self.assertEqual(len([s for s in self.db.progress(22) if s.startswith('love:')]),19)
        await self.click(p,'home');await self.click(p,'view:quest');await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0")
        for _ in range(3): await self.click(p,'questnext')
        await self.click(p,'questfinal');await p.locator('[data-action="next"]').wait_for();self.assertIn('quest',self.db.progress(22));await self.click(p,'home')
        for name,n in [('letter',3),('future',3),('promise',2),('final',3)]:
            await self.click(p,'view:'+name);await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0")
            if os.environ.get('PREVIEW_DIR') and name in ('letter','future','final'): await p.screenshot(path=str(Path(os.environ['PREVIEW_DIR'])/(name+'.png')),full_page=True)
            for i in range(n-1): await self.click(p,'next')
            await self.click(p,'prev');await self.click(p,'next');await self.click(p,'finish:'+name)
        await self.click(p,'view:wishes');await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0");self.assertEqual(await p.locator('.wishes li').count(),19);await self.click(p,'finish:wishes')
        await self.click(p,'view:gallery')
        for i in range(8):
            await self.click(p,'photo:'+str(i));await p.locator('#photo img').wait_for();await p.wait_for_function("document.querySelector('#photo img').naturalWidth>0")
        await self.click(p,'finish:gallery');await self.click(p,'view:molly');await p.locator('#photo img').wait_for();await self.click(p,'mollyhug');await self.click(p,'finish:molly')
        await self.click(p,'view:surprise');await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0")
        for i in range(5): await self.click(p,'surprise:'+str(i));await self.click(p,'again')
        await self.click(p,'home');await self.click(p,'view:support');await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0");await self.click(p,'supportnext');await self.click(p,'home');await self.click(p,'settings');await p.wait_for_function("document.querySelector('.chapter-cover img')?.naturalWidth>0");await self.click(p,'pref:daily');self.assertEqual(self.db.prefs(22),(1,1));await self.click(p,'pref:daily');self.assertEqual(self.db.prefs(22),(0,1));await self.click(p,'home')
        p=await self.new_page();await self.mount(p);await p.locator('[data-action="view:gifts"]').wait_for();self.assertFalse(self.errors);self.assertEqual(await p.evaluate('document.documentElement.scrollWidth <= innerWidth'),True)
    async def test_browser_card_and_narrow(self):
        p=await self.new_page(320,auth=False);nonce=self.db.issue_link(22);await self.mount(p,card=True,nonce=nonce);await p.locator('[data-action="open"]').first.wait_for();await self.click(p,'open');await p.get_by_text('С днём рождения, моя любимая Юля!',exact=False).wait_for();self.assertTrue(await p.evaluate('document.documentElement.scrollWidth<=innerWidth'));await self.click(p,'cardclose');session=await p.evaluate('window._session');p=await self.new_page(320,auth=False);await self.mount(p,card=True,session=session);await p.locator('[data-action="open"]').first.wait_for();self.assertFalse(self.errors)
    async def test_denial_and_locked(self):
        p=await self.new_page(uid=33);await self.mount(p);await p.get_by_text('Это личный подарок',exact=False).wait_for();self.assertFalse(self.errors)
        from datetime import timedelta
        self.cfg.when=self.cfg.now()+timedelta(days=1);p=await self.new_page();await self.mount(p);await p.locator('#count').wait_for();self.assertFalse(self.errors)

    async def test_birthday_surprises(self):
        p=await self.new_page(320);await self.mount(p);await self.click(p,'open');await p.locator('[data-action="view:cake"]').wait_for()
        self.assertEqual(await p.locator('.nav-grid .tile').count(),4)
        await self.click(p,'view:cake');
        if os.environ.get('PREVIEW_DIR'): await p.screenshot(path=str(Path(os.environ['PREVIEW_DIR'])/'cake.png'),full_page=True)
        await self.click(p,'blow');self.assertIn('cake',self.db.progress(22));await self.click(p,'relight');await self.click(p,'blow');await self.click(p,'home')
        await self.click(p,'view:boxes')
        for i in range(3): await self.click(p,'gift:'+str(i))
        self.assertEqual(len([v for v in self.db.progress(22) if v.startswith('gift:')]),3)
        await self.click(p,'home');await self.click(p,'view:bouquet')
        for i in range(19): await self.click(p,'bloom')
        self.assertEqual(await p.locator('.petal.bloom').count(),19);
        if os.environ.get('PREVIEW_DIR'): await p.screenshot(path=str(Path(os.environ['PREVIEW_DIR'])/'bouquet.png'),full_page=True)
        await self.click(p,'home')
        await self.click(p,'view:scratch');await p.locator('#scratch').wait_for();await self.click(p,'reveal');self.assertIn('scratch',self.db.progress(22));await self.click(p,'home')
        await self.click(p,'view:film');await p.locator('.film-frame img').wait_for();await self.click(p,'filmplay');await self.click(p,'filmplay')
        for i in range(8): await self.click(p,'filmnext')
        self.assertIn('film',self.db.progress(22));await self.click(p,'home')
        self.assertTrue(await p.evaluate('document.documentElement.scrollWidth <= innerWidth'));self.assertFalse(self.errors)
        p=await self.new_page();await self.mount(p);await p.locator('[data-action="view:cake"]').wait_for();await self.click(p,'view:cake');await p.get_by_text('Пусть сбудется, зай.').wait_for();self.assertFalse(self.errors)

    async def test_deep_link_and_scratch_gesture(self):
        p=await self.new_page();await self.mount(p,target='scratch');await self.click(p,'open');c=p.locator('#scratch');await c.wait_for();await c.scroll_into_view_if_needed();box=await c.bounding_box();x,y,w,ht=[box[k] for k in ('x','y','width','height')]
        for row in range(7):
            if not await c.count(): break
            await p.mouse.move(x+8,y+12+row*(ht-24)/6);await p.mouse.down();await p.mouse.move(x+w-8,y+12+row*(ht-24)/6,steps=14);await p.mouse.up()
            await p.wait_for_timeout(70)
        await p.locator('[data-action="view:gifts"]').wait_for();self.assertIn('scratch',self.db.progress(22));self.assertFalse(self.errors)
        p=await self.new_page();await self.mount(p,target='bouquet');await p.locator('[data-action="bloom"]').wait_for();await self.click(p,'bloom');self.assertIn('flower:0',self.db.progress(22));self.assertFalse(self.errors)
