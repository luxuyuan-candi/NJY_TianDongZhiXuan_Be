from fastapi import APIRouter,Request,Body
from fastapi.responses import JSONResponse
from sqlalchemy import select,func
from sqlalchemy.exc import IntegrityError
from common.db import Session,now
from common.api import actor,require,result,uid,digest,resolve_files,internal,Problem
from common.config import settings
from services.models import Diagnosis,Outbox
from services.catalog import record_json,bind_files
router=APIRouter();P='/tiandong/api/diagnoses'

def view(r):
    d=record_json(r);d['attempts']=r.attempts;d['nextRetryAt']=r.next_retry_at.isoformat()+'Z' if r.next_retry_at else None;d['mock']=False;return d

async def create_task(request,body,source=None):
    a=await actor(request);ids=body.get('fileIds',[]);require(isinstance(ids,list) and 1<=len(ids)<=3,'请上传 1～3 张图片')
    grading=body.get('kind')=='grade'
    require(not grading or len(ids)==1,'请上传一张分级图片')
    files=await resolve_files(ids);key=request.headers.get('idempotency-key','');require(0<len(key)<=100,'缺少有效幂等键',400,'IDEMPOTENCY_REQUIRED')
    scope='retry:'+source if source else ('grade' if grading else 'create');signature=digest({'fileIds':ids,'source':source})
    with Session.begin() as db:
        existing=db.scalar(select(Diagnosis).where(Diagnosis.owner==a['id'],Diagnosis.scope==scope,Diagnosis.idem_key==key))
        if existing:
            require(existing.body_hash==signature,'幂等键与请求不一致',409,'IDEMPOTENCY_CONFLICT');return JSONResponse(result(view(existing)),202)
        r=Diagnosis(id=uid(),name='天冬等级辨别' if grading else '天冬病虫诊断',owner=a['id'],status='QUEUED',scope=scope,idem_key=key,body_hash=signature,payload={'kind':'grade' if grading else 'diagnosis','fileIds':ids,'images':[f['url'] for f in files],'sourceTaskId':source,'basis':'','advice':''})
        db.add(r);db.flush();db.add(Outbox(id=uid(),task_id=r.id,available_at=now()));value=view(r)
    await bind_files('diagnoses',r.id,r.payload)
    return JSONResponse(result(value),202)

@router.post(P+'/grade/tasks')
async def grade(request:Request,body:dict=Body(...)):
    return await create_task(request,{**body,'kind':'grade'})

@router.get(P+'/grade/tasks')
async def grades(request:Request,page:int=1,pageSize:int=20):
    return await listing(request,page,pageSize,'grade')

@router.post(P)
async def create(request:Request,body:dict=Body(...)):return await create_task(request,body)

@router.get(P)
async def listing(request:Request,page:int=1,pageSize:int=20,kind:str='diagnosis'):
    a=await actor(request);page=max(page,1);pageSize=min(max(pageSize,1),100)
    with Session() as db:
        stmt=select(Diagnosis).where(Diagnosis.owner==a['id'],Diagnosis.deleted_at.is_(None))
        kind_field=Diagnosis.payload['kind'].as_string()
        if kind=='grade':
            stmt=stmt.where(kind_field=='grade')
        else:
            stmt=stmt.where((kind_field.is_(None)) | (kind_field!='grade'))
        total=db.scalar(select(func.count()).select_from(stmt.subquery()));rows=db.scalars(stmt.order_by(Diagnosis.created_at.desc()).offset((page-1)*pageSize).limit(pageSize)).all()
        return result({'items':[view(r) for r in rows],'page':page,'pageSize':pageSize,'total':total})

@router.get(P+'/{id}')
async def detail(id:str,request:Request):
    a=await actor(request)
    with Session() as db:
        r=db.get(Diagnosis,id);require(r and not r.deleted_at and r.owner==a['id'],'任务不存在',404,'NOT_FOUND');return result(view(r))

@router.post(P+'/{id}/retry')
async def retry(id:str,request:Request):
    a=await actor(request)
    with Session() as db:
        r=db.get(Diagnosis,id);require(r and not r.deleted_at and r.owner==a['id'],'任务不存在',404)
        require(r.status=='FAILED','仅失败任务可重新诊断',409,'STATE_CONFLICT');ids=r.payload['fileIds'];kind=r.payload.get('kind','diagnosis')
    return await create_task(request,{'fileIds':ids,'kind':kind},id)

@router.delete(P+'/{id}')
async def remove(id:str,request:Request):
    a=await actor(request)
    with Session.begin() as db:
        r=db.scalar(select(Diagnosis).where(Diagnosis.id==id).with_for_update());require(r and not r.deleted_at and r.owner==a['id'],'任务不存在',404)
        require(r.status in ['FAILED','SUCCEEDED'],'处理中任务不可删除',409,'STATE_CONFLICT');r.deleted_at=now();r.version+=1
    await bind_files('diagnoses',id,{'fileIds':[]});return result({'deleted':True})
