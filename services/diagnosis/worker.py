import asyncio
import base64
import json
import logging
import threading
import time
from datetime import timedelta
import httpx
from celery import Celery
from sqlalchemy import select,update,or_
from common.config import settings
from common.db import Session,now
from common.api import uid
from services.models import Diagnosis,Outbox,Attempt

celery_app=Celery('tiandong',broker=settings.redis_url)
celery_app.conf.update(task_ignore_result=True,task_serializer='json',accept_content=['json'],task_acks_late=True,task_reject_on_worker_lost=True,worker_prefetch_multiplier=1,broker_connection_retry_on_startup=True,broker_connection_timeout=2,broker_transport_options={'socket_connect_timeout':2,'socket_timeout':2,'visibility_timeout':600})
class AIError(Exception):
    def __init__(self,code,message,retry=False):self.code,self.message,self.retry=code,message,retry

def infer(payload):
    if not settings.ai_key:raise AIError('AI_NOT_CONFIGURED','AI 服务未配置，请联系公司')
    content=[{'type':'text','text':'请分析这些天冬植株图片。不是天冬或证据不足时明确不确定，不捏造病害。返回 JSON：name（疑似病虫害或不确定）、basis（依据）、advice（防治及进一步确认建议）。不要输出未经确认的具体施药剂量。'}]
    try:
        with httpx.Client(timeout=httpx.Timeout(settings.ai_timeout,connect=10)) as client:
            r=client.post(settings.file_url+'/internal/v1/files/batch',json={'ids':payload['fileIds']});r.raise_for_status();files=r.json()['data']
            for f in files:
                image=client.get('http://'+settings.minio_endpoint+'/'+settings.bucket+'/'+f['objectKey']);image.raise_for_status()
                if len(image.content)>10*1024*1024:raise AIError('IMAGE_TOO_LARGE','图片过大')
                mime=f.get('mimeType','image/jpeg');encoded=base64.b64encode(image.content).decode()
                content.append({'type':'image_url','image_url':{'url':'data:'+mime+';base64,'+encoded}})
            response=client.post(settings.ai_base.rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+settings.ai_key},json={'model':settings.ai_model,'messages':[{'role':'system','content':'你是天冬病虫害观察助手。仅依据可见证据谨慎判断，以 JSON 输出，不声称确诊。'},{'role':'user','content':content}],'response_format':{'type':'json_object'},'thinking':{'type':'disabled'},'max_tokens':2000})
            if response.status_code in [429,500,502,503,504]:raise AIError('AI_TEMPORARY','AI 服务暂时繁忙',True)
            if response.status_code in [401,403]:raise AIError('AI_CREDENTIAL_ERROR','AI 服务配置不可用，请联系公司')
            if response.status_code>=400:raise AIError('AI_REQUEST_ERROR','AI 服务未能处理图片，请重新选择图片')
            value=response.json()['choices'][0]['message']['content'];result=json.loads(value.strip().removeprefix(chr(96)*3+'json').removesuffix(chr(96)*3).strip())
            if not all(isinstance(result.get(k),str) and 0<len(result[k])<=8000 for k in ['name','basis','advice']):raise ValueError('invalid result')
            return {**result,'model':settings.ai_model}
    except AIError:raise
    except (httpx.TimeoutException,httpx.NetworkError):raise AIError('AI_TIMEOUT','AI 识别超时或网络暂不可用',True)
    except httpx.HTTPStatusError:raise AIError('IMAGE_READ_ERROR','图片读取暂不可用',True)
    except (ValueError,KeyError,TypeError,IndexError):raise AIError('AI_RESULT_INVALID','AI 结果格式无效，请重新诊断')

@celery_app.task(name='tiandong.diagnose',soft_time_limit=115,time_limit=120)
def process(task_id):
    with Session.begin() as db:
        r=db.scalar(select(Diagnosis).where(Diagnosis.id==task_id).with_for_update())
        if not r or r.deleted_at or r.status in ['SUCCEEDED','FAILED']:return
        if (r.lease_until and r.lease_until>now()) or (r.next_retry_at and r.next_retry_at>now()):return
        if r.attempts>=3:r.status='FAILED';r.payload={**r.payload,'error':'任务执行次数已用尽'};return
        r.status='RUNNING';r.attempts+=1;r.version+=1;version=r.version;number=r.attempts;r.lease_until=now()+timedelta(seconds=180);r.next_retry_at=None;r.updated_at=now();payload=dict(r.payload)
        attempt=Attempt(id=uid(),task_id=r.id,number=number,detail={'status':'RUNNING'});db.add(attempt);attempt_id=attempt.id
    stop=threading.Event()
    def heartbeat():
        while not stop.wait(30):
            try:
                with Session.begin() as db:db.execute(update(Diagnosis).where(Diagnosis.id==task_id,Diagnosis.version==version,Diagnosis.status=='RUNNING').values(lease_until=now()+timedelta(seconds=180)))
            except Exception:logging.warning('diagnosis_heartbeat_failed')
    thread=threading.Thread(target=heartbeat,daemon=True);thread.start();output=None;error=None;started=time.monotonic()
    try:
        if payload.get('kind')=='grade':
            from services.diagnosis.grading import grade_photo
            output=grade_photo(payload, r.owner, task_id)
        else:
            output=infer(payload)
    except AIError as exc:error=exc
    except Exception:error=AIError('WORKER_ERROR','任务执行暂时失败',True)
    finally:stop.set()
    with Session.begin() as db:
        r=db.scalar(select(Diagnosis).where(Diagnosis.id==task_id).with_for_update())
        if not r or r.version!=version or r.status!='RUNNING':return
        a=db.get(Attempt,attempt_id);a.detail={'status':'SUCCEEDED' if output else 'FAILED','code':error.code if error else None,'durationMs':round((time.monotonic()-started)*1000)}
        r.lease_until=None;r.updated_at=now()
        if output:r.status='SUCCEEDED';r.name=output['name'];r.payload={**r.payload,**output,'generatedAt':now().isoformat()+'Z','error':''}
        elif error.retry and number<3:
            r.next_retry_at=now()+timedelta(seconds=[10,30][number-1]);r.payload={**r.payload,'error':'正在自动重试'};db.add(Outbox(id=uid(),task_id=r.id,available_at=r.next_retry_at))
        else:r.status='FAILED';r.payload={**r.payload,'error':error.message,'errorCode':error.code}

def relay_once():
    current=now()
    with Session.begin() as db:
        stale=db.scalars(select(Diagnosis).where(Diagnosis.deleted_at.is_(None),Diagnosis.status.in_(['QUEUED','RUNNING']),Diagnosis.updated_at<current-timedelta(seconds=180))).all()
        for r in stale:
            if r.lease_until and r.lease_until>current:continue
            if r.next_retry_at and r.next_retry_at>current:continue
            pending=db.scalar(select(Outbox).where(Outbox.task_id==r.id,Outbox.sent_at.is_(None)))
            if pending:continue
            if r.attempts>=3:r.status='FAILED';r.payload={**r.payload,'error':'任务中断且已达到重试上限'};r.lease_until=None
            else:db.add(Outbox(id=uid(),task_id=r.id,available_at=current));r.updated_at=current
    with Session() as db:
        ids=db.scalars(select(Outbox.id).where(Outbox.sent_at.is_(None),Outbox.available_at<=current,or_(Outbox.lease_until.is_(None),Outbox.lease_until<current)).limit(20)).all()
    for id in ids:
        with Session.begin() as db:
            claimed=db.execute(update(Outbox).where(Outbox.id==id,Outbox.sent_at.is_(None),or_(Outbox.lease_until.is_(None),Outbox.lease_until<now())).values(lease_until=now()+timedelta(seconds=30)))
            if not claimed.rowcount:continue
            event=db.get(Outbox,id);task_id=event.task_id
        try:
            process.apply_async(args=[task_id],task_id=id,retry=False)
            with Session.begin() as db:
                event=db.get(Outbox,id);event.sent_at=now();event.lease_until=None
        except Exception:
            logging.warning('diagnosis_delivery_pending')
            with Session.begin() as db:
                event=db.get(Outbox,id);event.lease_until=None;event.available_at=now()+timedelta(seconds=10)

async def relay_loop():
    while True:
        try:await asyncio.to_thread(relay_once)
        except Exception:logging.warning('diagnosis_relay_unavailable')
        await asyncio.sleep(5)
