import asyncio
import importlib
import logging
import time
from contextlib import asynccontextmanager,suppress
from uuid import uuid4
from fastapi import FastAPI,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError,SQLAlchemyError
from common.db import engine
from common.api import Problem,request_id
from common.config import settings

logging.basicConfig(level=logging.INFO,format='%(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)

def create_app(domain):
    @asynccontextmanager
    async def lifespan(app):
        task=None
        if domain=='diagnosis' and not settings.testing:
            from services.diagnosis.worker import relay_loop
            task=asyncio.create_task(relay_loop())
        yield
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):await task
    app=FastAPI(title='天冬智选 '+domain,version='1.0.0',lifespan=lifespan)
    @app.middleware('http')
    async def trace(request,call_next):
        request.state.request_id=uuid4().hex;start=time.monotonic()
        token=request_id.set(request.state.request_id)
        try:response=await call_next(request)
        finally:request_id.reset(token)
        response.headers['X-Request-Id']=request.state.request_id
        logging.info(__import__('json').dumps({'requestId':request.state.request_id,'service':domain,'version':settings.version,'method':request.method,'route':getattr(request.scope.get('route'),'path','unknown'),'status':response.status_code,'durationMs':round((time.monotonic()-start)*1000)},ensure_ascii=False))
        return response
    @app.exception_handler(Problem)
    async def problem(request,exc):return JSONResponse({'error':{'code':exc.code,'message':exc.message},'requestId':getattr(request.state,'request_id','')},exc.status)
    @app.exception_handler(RequestValidationError)
    async def validation(request,exc):return JSONResponse({'error':{'code':'VALIDATION_ERROR','message':'请求参数格式错误','fields':[{'field':'.'.join(str(x) for x in e['loc']),'message':e['msg']} for e in exc.errors()]},'requestId':request.state.request_id},422)
    @app.exception_handler(IntegrityError)
    async def conflict(request,exc):return JSONResponse({'error':{'code':'CONFLICT','message':'记录已存在或请求重复，请刷新后重试'},'requestId':request.state.request_id},409)
    @app.exception_handler(Exception)
    async def unexpected(request,exc):
        logging.error(__import__('json').dumps({'requestId':getattr(request.state,'request_id',''),'service':domain,'errorType':type(exc).__name__}))
        return JSONResponse({'error':{'code':'INTERNAL_ERROR','message':'服务暂不可用，请稍后重试'},'requestId':getattr(request.state,'request_id','')},500)
    @app.get('/health/live')
    def live():return {'status':'ok','service':domain,'version':settings.version}
    @app.get('/health/ready')
    def ready():
        try:
            with engine.connect() as c:c.execute(text('SELECT 1'))
            return {'status':'ready','service':domain}
        except SQLAlchemyError:return JSONResponse({'status':'not-ready'},503)
    if domain in ['product','purchase','industry']:
        from services.catalog import build_catalog
        app.include_router(build_catalog(domain))
    else:app.include_router(importlib.import_module('services.'+domain+'.routes').router)
    return app
