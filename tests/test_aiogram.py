import importlib.util, unittest
from bot import AiogramAPI,Service,photo_path,reply
from core import Config,Store
from test_project import config
from pathlib import Path
import tempfile
@unittest.skipUnless(importlib.util.find_spec('aiogram'),'aiogram is not installed')
class AiogramSchemaTests(unittest.IsolatedAsyncioTestCase):
    async def test_method_models(self):
        class FakeBot:
            async def __call__(self,method):
                self.methods.append(type(method).__name__)
                if type(method).__name__ in ('SendMessage','SendPhoto'): return {'message_id':1}
                return [] if type(method).__name__=='GetUpdates' else True
            methods=[]
        with tempfile.TemporaryDirectory() as d:
            cfg=config(Path(d)/'db');api=AiogramAPI(cfg.token);api.bot=FakeBot();s=Service(cfg,Store(cfg.path),api)
            await s.setup();await s.send(22,'test',reply());await s.send(22,'test',photo=0);await s.show(22,'menu');await s.show(22,'letter',1);await s.show(22,'letter:1',1);await api.call('getUpdates',offset=0,timeout=25,allowed_updates=['message','callback_query'])
            self.assertIn('SendPhoto',api.bot.methods);self.assertIn('SetMyCommands',api.bot.methods);self.assertIn('EditMessageMedia',api.bot.methods);self.assertIn('EditMessageCaption',api.bot.methods)
