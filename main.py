import asyncio,logging
from aiohttp import web
from core import Config,Store
from bot import Service,AiogramAPI,HTTPAPI
from webserver import make_app
async def main():
    cfg=Config(); db=Store(cfg.path); api=AiogramAPI(cfg.token) if cfg.transport=='aiogram' else HTTPAPI(cfg.token)
    await api.open(); runner=None; tasks=[]
    try:
        service=Service(cfg,db,api); await service.setup()
        runner=web.AppRunner(make_app(cfg,db),access_log=None); await runner.setup(); await web.TCPSite(runner,'0.0.0.0',cfg.port).start()
        logging.info('Ready Birthday 19 v4.0. Web port %s; domain configured: %s',cfg.port,bool(cfg.base))
        tasks=[asyncio.create_task(service.poll()),asyncio.create_task(service.scheduler())]
        await asyncio.gather(*tasks)
    finally:
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        if runner: await runner.cleanup()
        await api.close()
if __name__=='__main__':
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    try: asyncio.run(main())
    except KeyboardInterrupt: pass
    except Exception as e:
        logging.error("Startup/runtime failure: %s. Проверь переменные, доступ к Telegram и отсутствие второго экземпляра.",type(e).__name__)
        raise SystemExit(1) from None
