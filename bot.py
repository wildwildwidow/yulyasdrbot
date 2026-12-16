import asyncio, logging, random
from html import escape
from aiohttp import ClientSession, ClientTimeout, FormData
from core import *
log=logging.getLogger(__name__)
MENU='🏠 Главное меню'; REPEAT='❤️ Повторить поздравление'; OPEN='🎀 Открыть подарок'
SECTIONS={'letter':('💌 Письмо от Кирилла',LETTER),'love':('♡ 19 причин любви',REASONS),'wishes':('🌷 19 пожеланий',WISHES),'future':('🏡 Наше будущее в Краснодаре',FUTURE),'promise':('🎁 Моё обещание тебе',PROMISE),'gallery':('📷 Наши фотографии',[]),'surprise':('✨ Маленькие сюрпризы',[]),'molly':('🐾 Привет от Молли',[MOLLY]),'quest':('🗝 Три ключа от будущего',[a+'\n\n'+b for a,b in QUEST]),'final':('💖 Самое главное послание',FINAL),'support':('🤍 Когда хочется тепла',SUPPORT)}
SURPRISE_LABELS=['💌 Случайное послание','🌷 Букет','🤍 Виртуальные объятия','Обними меня','Напомни, как сильно ты меня любишь']
COMMANDS=[('start','Начать'),('menu','Главное меню'),('help','Помощь'),('letter','Письмо от Кирилла'),('love','19 причин любви'),('wishes','19 пожеланий'),('future','Наше будущее'),('promise','Обещание'),('gallery','Фотоальбом'),('surprise','Сюрпризы'),('molly','Молли'),('quest','Три ключа от будущего'),('final','Финальное послание'),('settings','Уведомления'),('card','Отдельная открытка')]
def kb(rows):
    return {'inline_keyboard':[[{'text':t,'callback_data':v} for t,v in row] for row in rows]}
def web_button(base,path='/'):
    return {'text':'🎀 Открыть подарок' if path=='/' else '💌 Открытка', 'web_app':{'url':base+path}}
def reply(): return {'remove_keyboard':True}
def photo_path(i): return i if isinstance(i,Path) else ROOT/'assets/photos'/PHOTO_NAMES[i]
def card_path(key): return ROOT/'assets/cards'/(key+'.jpg')
def _screen(key,base='',prefs=(0,1)):
    home=[(MENU,'menu')]; back=[('⬅️ Назад','menu')]; photo=None
    if key=='waiting':
        markup=kb([[('🔔 Настройки уведомлений','settings')],home])
        if base: markup['inline_keyboard'].insert(0,[{'text':'До открытия ♡','web_app':{'url':base+'/'} }])
        return 'Зай, у меня для тебя кое-что есть. ♡\n\nПодарок откроется в день рождения. До встречи!',markup,None
    if key=='menu':
        markup=kb([[('🎂 Твой день','birthday'),('📷 Наши моменты','moments')],[('💌 Письма','letters'),('🏡 Наше будущее','dreams')],[('💖 Самое главное послание','final')],[('🔔 Настройки','settings')]])
        if base: markup['inline_keyboard'].insert(0,[web_button(base)])
        return '<b>Для моей Юли ♡</b>\n───── ♡ ─────\n17 декабря · Глава 19\n\nЗай, это твой маленький мир. Открывай главы в любом порядке или начни с подарка.\n<i>От Кирилла, с любовью.</i>',markup,None
    if key in ('birthday','moments','letters','dreams'):
        groups={
            'birthday':('Твой день рождения',[[('🌷 19 пожеланий','wishes'),('♡ 19 причин','love')],[('✨ Нежности','surprise'),('💌 Открытка','card')]]),
            'moments':('Наши моменты',[[('📷 Фотоальбом','gallery'),('🐾 Молли','molly')]]),
            'letters':('Письма от Кирилла',[[('💌 Письмо','letter'),('♡ 19 причин','love')],[('💖 Главное послание','final')]]),
            'dreams':('Наше будущее',[[('🏡 Краснодар','future'),('🎁 Обещание','promise')],[('🤍 Тепло','support'),('🗝 Три ключа','quest')]])}
        title,rows=groups[key]; markup=kb(rows+[home])
        if base:
            links={'birthday':[('🎂 Загадать желание','cake'),('🎁 Сюрпризы','boxes'),('🌷 Собрать букет','bouquet')],'moments':[('▷ Маленький фильм','film')],'letters':[('💌 Секретная открытка','scratch')],'dreams':[]}
            markup['inline_keyboard'][:0]=[[{'text':t,'web_app':{'url':base+'/?open='+v}}] for t,v in links[key]]
        return f'<b>{title} ♡</b>\n\nВыбери, чего хочется сейчас, зай.',markup,None
    if key=='welcome':
        markup=kb([[('Начать ➜','letter')],home]);
        if base: markup['inline_keyboard'].insert(0,[web_button(base)])
        return WELCOME,markup,None
    if key=='settings':
        d,b=prefs; return '<b>Твои уведомления</b>\n\nМожно включать и выключать нежности в любой момент. После дня рождения — не чаще одного сообщения в день, только если ты сама включишь.',kb([[(('Выключить' if d else 'Включить')+' ежедневные нежности',f'pref:daily:{1-d}')],[(('Выключить' if b else 'Включить')+' поздравления в день рождения',f'pref:birthday:{1-b}')],home]),None
    if key=='love': return '<b>19 причин, почему я тебя люблю</b>\n\nОткрой любое сердечко, зай.',kb([[(f'♡ {i+1}',f'love:{i}') for i in range(j,min(j+4,19))] for j in range(0,19,4)]+[back]),None
    if key=='surprise': return '<b>Маленькие сюрпризы</b>\nВыбери, чего хочется сейчас.',kb([[(t,f's:{i}:0')] for i,t in enumerate(SURPRISE_LABELS)]+[back]),None
    if key.startswith('s:'):
        _,a,b=key.split(':'); a,b=int(a),int(b)
        if not 0<=a<len(SURPRISES) or not 0<=b<len(SURPRISES[a]): raise ValueError('surprise')
        return SURPRISES[a][b],kb([[('Ещё ♡',f's:{a}:{(b+1)%len(SURPRISES[a])}')],[('⬅️ Назад','surprise')],home]),None
    if key=='gallery' or key.startswith('gallery:'):
        i=int(key.partition(':')[2] or 0)
        if not 0<=i<len(PHOTO_NAMES): raise ValueError('photo')
        return f'<b>Наши фотографии · {i+1}/{len(PHOTO_NAMES)}</b>\n\n{escape(PHOTO_CAPTIONS[i])}',kb([[('⬅️ Назад',f'gallery:{i-1}' if i else 'menu'),('Дальше ➜',f'gallery:{i+1}' if i+1<len(PHOTO_NAMES) else 'future')],home]),i
    section,_,idx=key.partition(':'); i=int(idx or 0); title,pages=SECTIONS[section]
    if not 0<=i<len(pages): raise ValueError('page')
    rows=[[('⬅️ Назад',f'{section}:{i-1}' if i else ('love' if section=='love' else 'menu'))]]
    if i+1<len(pages): rows[0].append(('Дальше ➜',f'{section}:{i+1}'))
    else: rows.append([('Продолжить ➜',{'letter':'love','love':'wishes','wishes':'gallery','future':'promise','promise':'molly','molly':'quest','quest':'final','final':'welcome','support':'menu'}[section])])
    if section=='love': rows.append([('Все 19 причин','love')])
    rows.append(home)
    if section=='molly': photo=6
    if section=='final' and i==len(pages)-1: photo=1
    text=f'<b>{title}</b> · {i+1}/{len(pages)}\n───── ♡ ─────\n\n{escape(pages[i])}'
    if photo is not None and len(text)>1000: photo=None
    return text,kb(rows),photo
def screen(key,base='',prefs=(0,1)):
    if key=='help':
        return '<b>Твой путеводитель ♡</b>\n\n/menu — вернуть красивую панель вниз чата.\n/settings — настроить уведомления.\n/card — личная открытка.\n\nНажимай кнопки под фото — экран меняется на месте. Кнопка «Подарок ♡» возле поля ввода открывает Mini App.',kb([[('🏠 Главное меню','menu')],[('🔔 Настройки','settings')]]),card_path('help')
    if key=='card':
        return '<b>Личная открытка ♡</b>\n\nОдин конверт, только для тебя.',kb([[(MENU,'menu')]]),card_path('card')
    t,markup,photo=_screen(key,base,prefs)
    family=key.split(':',1)[0]
    if family=='gallery': name=f'gallery-{photo}'
    elif family=='s': name='surprise'
    else: name={'birthday':'wishes','moments':'gallery-0','letters':'letter','dreams':'future'}.get(family,family)
    return t,markup,card_path(name)
class APIError(Exception):
    def __init__(self,code,description='',retry=0): super().__init__(description); self.code=code; self.retry=retry
class HTTPAPI:
    """Direct Bot API transport; also used by integration tests against a local fake."""
    def __init__(self,token,base=None): self.base=base or f'https://api.telegram.org/bot{token}'; self.session=None
    async def open(self): self.session=ClientSession(timeout=ClientTimeout(total=70))
    async def close(self):
        if self.session: await self.session.close()
    async def call(self,method,**args):
        uploads={}
        if isinstance(args.get('photo'),Path): uploads['photo']=args.pop('photo')
        if isinstance(args.get('media'),dict) and isinstance(args['media'].get('media'),Path):
            args['media']=dict(args['media']); uploads['card_file']=args['media']['media']; args['media']['media']='attach://card_file'
        if uploads:
            form=FormData()
            for k,v in args.items(): form.add_field(k,json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list,bool)) else str(v))
            for name,p in uploads.items(): form.add_field(name,p.read_bytes(),filename=p.name,content_type='image/jpeg')
            kwargs={'data':form}
        else: kwargs={'json':args}
        async with self.session.post(self.base+'/'+method,**kwargs) as r:
            data=await r.json(content_type=None)
        if not data.get('ok'): raise APIError(data.get('error_code',500),data.get('description',''),data.get('parameters',{}).get('retry_after',0))
        return data['result']
class AiogramAPI:
    def __init__(self,token): self.token=token
    async def open(self):
        from aiogram import Bot
        self.bot=Bot(self.token)
    async def close(self): await self.bot.session.close()
    async def call(self,method,**args):
        import aiogram.methods as methods
        from aiogram.types import FSInputFile, InputMediaPhoto
        from aiogram.exceptions import TelegramBadRequest,TelegramForbiddenError,TelegramRetryAfter,TelegramNotFound,TelegramUnauthorizedError,TelegramConflictError
        if isinstance(args.get('photo'),Path): args['photo']=FSInputFile(args['photo'])
        if isinstance(args.get('media'),dict) and isinstance(args['media'].get('media'),Path):
            args['media']=InputMediaPhoto(**{**args['media'],'media':FSInputFile(args['media']['media'])})
        cls=getattr(methods,method[0].upper()+method[1:])
        try: result=await self.bot(cls(**args))
        except TelegramRetryAfter as e: raise APIError(429,e.message,e.retry_after) from None
        except (TelegramBadRequest,TelegramForbiddenError,TelegramNotFound,TelegramUnauthorizedError,TelegramConflictError) as e:
            raise APIError({TelegramBadRequest:400,TelegramForbiddenError:403,TelegramNotFound:404,TelegramUnauthorizedError:401,TelegramConflictError:409}.get(type(e),400),e.message) from None
        def dump(x): return x.model_dump(mode='json',exclude_none=True,by_alias=True) if hasattr(x,'model_dump') else x
        return [dump(x) for x in result] if isinstance(result,list) else dump(result)
class Service:
    def __init__(self,cfg,db,api): self.cfg=cfg; self.db=db; self.api=api; self.locks={}; self.retry_until={}; self.photo_ids={}
    def lock(self,uid): return self.locks.setdefault(uid,asyncio.Lock())
    def remember_photo(self,path,result):
        if isinstance(path,Path) and isinstance(result,dict):
            photos=result.get('photo') or []
            if photos and photos[-1].get('file_id'): self.photo_ids[path]=photos[-1]['file_id']
    async def with_photo(self,method,path,**args):
        path=photo_path(path)
        cached=self.photo_ids.get(path)
        def payload(value):
            if method=='sendPhoto': return {**args,'photo':value}
            return {**args,'media':{**args['media'],'media':value}}
        try: result=await self.api.call(method,**payload(cached or path))
        except APIError as e:
            # Retry a rejected cached identifier once, never an ambiguous network error.
            if not cached or e.code!=400 or not any(x in str(e).lower() for x in ('file_id','file identifier','file reference','wrong file','file not found')): raise
            self.photo_ids.pop(path,None)
            result=await self.api.call(method,**payload(path))
        self.remember_photo(path,result)
        return result
    async def send(self,uid,text,markup=None,photo=None,html=False):
        args={'chat_id':uid,'protect_content':True}
        if markup: args['reply_markup']=markup
        if html: args['parse_mode']='HTML'
        if photo is not None: return await self.with_photo('sendPhoto',photo,**args,caption=text)
        return await self.api.call('sendMessage',**args,text=text)
    async def retire_panel(self,uid,mid):
        if not mid: return
        try: await self.api.call('deleteMessage',chat_id=uid,message_id=mid)
        except Exception:
            try: await self.clear(uid,mid)
            except Exception: log.warning('Could not retire previous panel')
    async def remove_old_keyboard(self,uid):
        if self.db.keyboard_migrated(uid): return False
        await self.send(uid,'♡ Для моей Юли. Подарок — в меню ниже.',reply())
        self.db.mark_keyboard_migrated(uid)
        return True
    async def clear(self,uid,mid):
        if not mid: return
        try: await self.api.call('editMessageReplyMarkup',chat_id=uid,message_id=mid,reply_markup={'inline_keyboard':[]})
        except APIError as e:
            if e.code not in (400,403): raise
    def record_screen(self,uid,key):
        self.db.visit(uid,key)
        if not self.cfg.unlocked(uid): return
        family,_,idx=key.partition(':')
        if family=='love' and idx:
            self.db.complete(uid,key)
        elif family=='gallery' and idx==str(len(PHOTO_NAMES)-1):
            self.db.complete(uid,'gallery')
        elif family in ('letter','wishes','future','promise','molly','quest','final'):
            pages=SECTIONS[family][1]
            if int(idx or 0)==len(pages)-1: self.db.complete(uid,family)
    async def show(self,uid,key,old=None,custom=None,fresh=False):
        text,markup,photo=custom or screen(key,self.cfg.base,self.db.prefs(uid))
        # Never reveal personal photos or texts on pre-birthday utility screens.
        if not self.cfg.unlocked(uid): photo=card_path('waiting' if key=='waiting' else 'guide')
        if key=='love' and self.cfg.unlocked(uid):
            seen=set(self.db.progress(uid)); count=sum(f'love:{i}' in seen for i in range(len(REASONS)))
            text+=f'\n\nОткрыто: {count} из 19 ♡'
            for row in markup['inline_keyboard']:
                for button in row:
                    if button.get('callback_data') in seen: button['text']=button['text'].replace('♡','✓',1)
        previous=self.db.active(uid); art=photo.name
        if previous and not fresh:
            try:
                args={'chat_id':uid,'message_id':previous,'reply_markup':markup}
                if self.db.active_card(uid)==art:
                    await self.api.call('editMessageCaption',**args,caption=text,parse_mode='HTML')
                else:
                    await self.with_photo('editMessageMedia',photo,**args,media={'type':'photo','caption':text,'parse_mode':'HTML'})
                self.db.set_active(uid,previous,art); self.record_screen(uid,key); return
            except APIError as e:
                desc=str(e).lower()
                if 'message is not modified' in desc:
                    self.db.set_active(uid,previous,art); self.record_screen(uid,key); return
                # Replace only when Telegram explicitly rejects editing this message.
                if e.code!=400 or not any(x in desc for x in ('message to edit not found',"message can't be edited",'message cannot be edited','message_id_invalid','message is not a media message','there is no media','there is no caption','there is no photo')): raise
        msg=await self.send(uid,text,markup,photo,True)
        self.db.set_active(uid,msg['message_id'],art); self.record_screen(uid,key)
        if previous and previous!=msg['message_id']: await self.retire_panel(uid,previous)
    async def card(self,uid,fresh=False):
        if not self.cfg.base:
            await self.show(uid,'card',custom=('Открытка появится после подключения HTTPS-домена Railway.',kb([[(MENU,'menu')]]),card_path('card')),fresh=fresh); return
        nonce=self.db.issue_link(uid)
        await self.show(uid,'card',custom=('<b>Личная открытка в браузере ♡</b>\n\nСсылка действует 15 минут и открывается один раз. Не пересылай её.',{'inline_keyboard':[[{'text':'Открыть в браузере','url':self.cfg.base+'/card#'+nonce}],[web_button(self.cfg.base,'/card')],[{'text':MENU,'callback_data':'menu'}]]},card_path('card')),fresh=fresh)
    async def delivery(self,event,uid,markup=None):
        if self.retry_until.get(event.key,0)>time.monotonic() or not self.db.claim(event.key): return False
        art=event.photo
        if event.key.startswith('birthday:'):
            name={'midnight':'welcome','morning':'wishes','molly':'molly','evening':'love','night':'final','bouquet':'wishes','film':'gallery-0','closing':'final'}.get(event.key.rsplit(':',1)[-1])
            if name: art=card_path(name)
        try: await self.send(uid,event.text,markup,art)
        except APIError as e:
            if e.code==429:
                self.retry_until[event.key]=time.monotonic()+max(e.retry,1); self.db.release(event.key); return False
            self.db.mark(event.key,'blocked' if e.code in (400,403,404) else 'uncertain'); return False
        except Exception:
            self.db.mark(event.key,'uncertain'); log.warning('Delivery uncertain: %s',event.key); return False
        self.db.mark(event.key,'sent'); return True
    async def tick(self,now=None):
        uid=self.cfg.girl
        async with self.lock(uid):
            if not self.db.started(uid): return
            now=now or self.cfg.now()
            daily,birthday=self.db.prefs(uid)
            for event in due_events(self.cfg,now,daily,birthday):
                markup=kb([[(MENU,'menu')]])
                if self.cfg.base:
                    target={'morning':'cake','bouquet':'bouquet','molly':'molly','film':'film','evening':'love','night':'scratch','closing':'final'}.get(event.key.rsplit(':',1)[-1])
                    button=web_button(self.cfg.base) if not target else {'text':'🎀 Открыть сюрприз','web_app':{'url':self.cfg.base+'/?open='+target}}
                    markup['inline_keyboard'].insert(0,[button])
                await self.delivery(event,uid,markup)
    async def handle(self,update):
        q=update.get('callback_query'); m=update.get('message') if not q else q.get('message')
        if not m: return
        uid=(q or m).get('from',{}).get('id'); chat=m.get('chat',{})
        if chat.get('type')!='private' or chat.get('id')!=uid or not self.cfg.allowed(uid):
            if q: await self.api.call('answerCallbackQuery',callback_query_id=q['id'],text='Недоступно')
            return
        if q:
            async with self.lock(uid):
                stale=q.get('data','') not in ('menu','settings') and not q.get('data','').startswith('admin:') and self.db.active(uid)!=m['message_id']
                await self.api.call('answerCallbackQuery',callback_query_id=q['id'],**({'text':'Это старая карточка. Открой /menu ♡'} if stale else {}))
                if not stale: await self.callback(uid,q,m)
        else:
            async with self.lock(uid): await self.message(uid,m)
    async def callback(self,uid,q,m):
        data=q.get('data',''); mid=m['message_id']
        if data.startswith('admin:'):
            if uid!=self.cfg.admin: return
            if data=='admin:cancel': await self.clear(uid,mid); return
            if data=='admin:resend' and self.db.started(self.cfg.girl):
                async with self.lock(self.cfg.girl):
                    event=Event(f'manual:{uid}:{mid}',self.cfg.now(),self.cfg.now(),WELCOME)
                    ok=await self.delivery(event,self.cfg.girl,{'inline_keyboard':[[web_button(self.cfg.base)]]} if self.cfg.base else None)
                await self.clear(uid,mid); await self.send(uid,'Отправлено.' if ok else 'Не отправлено; проверь /admin.'); return
            return
        if data.startswith('pref:'):
            if self.db.active(uid)!=mid: return
            _,key,value=data.split(':');
            if key in ('daily','birthday') and value in ('0','1'): self.db.pref(uid,key,value=='1'); await self.show(uid,'settings',mid)
            return
        if data=='settings': await self.show(uid,'settings',mid,fresh=self.db.active(uid)!=mid); return
        if not self.cfg.unlocked(uid): await self.show(uid,'waiting',fresh=self.db.active(uid)!=mid); return
        if data!='menu' and self.db.active(uid)!=mid: return
        if data=='card': await self.card(uid); return
        try: await self.show(uid,data,mid,fresh=data=='menu' and self.db.active(uid)!=mid)
        except (KeyError,ValueError,IndexError): await self.show(uid,'menu')
    async def message(self,uid,m):
        text=m.get('text',''); cmd=text.split(maxsplit=1)[0].split('@')[0] if text.strip() else ''
        previous=self.db.active(uid)
        fresh=bool(previous and m['message_id']>previous)
        legacy=text in (MENU,OPEN,REPEAT)
        if cmd=='/start' or (uid==self.cfg.admin and cmd=='/test') or legacy:
            migrated=await self.remove_old_keyboard(uid)
            fresh=fresh or migrated
            try: await self.configure_chat(uid)
            except Exception: log.warning('Chat menu setup deferred')
        if cmd=='/start':
            already=self.db.started(uid); self.db.start(uid); unlocked=self.cfg.unlocked(uid)
            key='waiting' if not unlocked else ('menu' if already or (uid==self.cfg.girl and self.cfg.now().date()==self.cfg.day) else 'welcome')
            await self.show(uid,key,fresh=fresh); return
        if uid==self.cfg.admin:
            if cmd=='/admin':
                status=f'Юля: {self.db.status(self.cfg.girl)}\nMini App: {self.cfg.base or "домен не задан"}\nВремя: {self.cfg.when.isoformat()}\nФото: {len(PHOTO_NAMES)}\nДоставки: {self.db.deliveries()} '
                await self.show(uid,'admin',custom=('<b>Панель Кирилла · Birthday 19</b>\n\n'+escape(status[:720])+'\n\n/test — безопасный тест\n/send текст — реальное сообщение\n/resend — подтверждение отправки',kb([[('Тестовый подарок','welcome')],[(MENU,'menu')]]),card_path('admin')),fresh=fresh); return
            if cmd=='/test':
                self.db.start(uid); await self.show(uid,'welcome',fresh=fresh); return
            if cmd=='/send':
                payload=text.partition(' ')[2].strip()
                if not payload or len(payload)>4000 or not self.db.started(self.cfg.girl): await self.send(uid,'Нужен текст до 4000 символов и /start Юли.'); return
                async with self.lock(self.cfg.girl):
                    event=Event(f'adminmsg:{uid}:{m["message_id"]}',self.cfg.now(),self.cfg.now(),payload)
                    ok=await self.delivery(event,self.cfg.girl)
                await self.send(uid,'Отправлено.' if ok else 'Не отправлено. Проверь /admin.'); return
            if cmd=='/resend': await self.send(uid,'Отправить Юле реальное поздравление?',kb([[('Подтвердить','admin:resend')],[('Отмена','admin:cancel')]])); return
        if cmd=='/help': await self.show(uid,'help',fresh=fresh); return
        if cmd=='/settings': await self.show(uid,'settings',fresh=fresh); return
        if not legacy and cmd not in {'/'+k for k,_ in COMMANDS}: return
        if not self.cfg.unlocked(uid): await self.show(uid,'waiting',fresh=fresh)
        elif cmd=='/card': await self.card(uid,fresh=fresh)
        elif text==REPEAT: await self.show(uid,'welcome',fresh=fresh)
        elif text==OPEN:
            # Old text buttons cannot launch an authenticated Mini App themselves.
            await self.show(uid,'menu',fresh=fresh)
        else:
            key=cmd.lstrip('/')
            await self.show(uid,key if key in SECTIONS else 'menu',fresh=fresh)
        if legacy:
            # Remove only the obsolete navigation tap, never ordinary messages or commands.
            try: await self.api.call('deleteMessage',chat_id=uid,message_id=m['message_id'])
            except Exception: log.info('Legacy navigation message could not be removed')
    async def configure_chat(self,uid):
        # A newly-created bot may not know a private chat until its first /start.
        if uid==self.cfg.admin:
            commands=[{'command':k,'description':v} for k,v in COMMANDS]
            try:
                await self.api.call('setMyCommands',commands=commands+[{'command':'admin','description':'Панель Кирилла'},{'command':'test','description':'Безопасный тест'},{'command':'resend','description':'Повторная отправка'}],scope={'type':'chat','chat_id':uid})
            except APIError as e:
                if e.code not in (400,403): raise
        if self.cfg.base:
            try: await self.api.call('setChatMenuButton',chat_id=uid,menu_button={'type':'web_app','text':'Подарок ♡','web_app':{'url':self.cfg.base}})
            except APIError as e:
                if e.code not in (400,403): raise
    async def setup(self):
        await self.api.call('deleteWebhook',drop_pending_updates=False)
        commands=[{'command':k,'description':v} for k,v in COMMANDS]
        await self.api.call('setMyCommands',commands=commands,scope={'type':'all_private_chats'})
        for uid in (self.cfg.admin,self.cfg.girl): await self.configure_chat(uid)
    async def poll(self):
        offset=self.db.offset()
        while True:
            try:
                updates=await self.api.call('getUpdates',offset=offset,timeout=25,allowed_updates=['message','callback_query'])
                for update in updates:
                    try: await self.handle(update)
                    except APIError as e: log.warning('Update failed (id=%s): Telegram API %s',update.get('update_id'),e.code)
                    except Exception as e: log.warning('Update failed (id=%s): %s',update.get('update_id'),type(e).__name__)
                    offset=update['update_id']+1; self.db.save_offset(offset)
            except APIError as e:
                if e.code in (401,409): raise RuntimeError('Токен недействителен или другой экземпляр бота уже работает') from None
                await asyncio.sleep(min(max(e.retry,2),60))
            except Exception: log.warning('Polling temporarily unavailable'); await asyncio.sleep(3)
    async def scheduler(self):
        while True:
            try: await self.tick()
            except Exception as e: log.warning('Scheduler error: %s',type(e).__name__)
            await asyncio.sleep(2)
