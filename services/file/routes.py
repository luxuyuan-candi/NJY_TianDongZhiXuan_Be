import io
import json
from datetime import datetime
from PIL import Image,UnidentifiedImageError
from minio import Minio
from fastapi import APIRouter,Request,UploadFile,File as Upload,Body,Form
from sqlalchemy import select,delete
from common.config import settings
from common.db import Session
from common.api import actor,require,result,uid,Problem
from services.models import File,FileReference
router=APIRouter()
Image.MAX_IMAGE_PIXELS=40000000

def storage(): return Minio(settings.minio_endpoint,access_key=settings.minio_user,secret_key=settings.minio_password,secure=False)
def meta(r):return {'fileId':r.id,'url':settings.public_base+'/'+r.object_key,'objectKey':r.object_key,'mimeType':r.mime,'size':r.size,'width':r.width,'height':r.height}

@router.post('/tiandong/api/files/images',status_code=201)
async def upload(request:Request,file:UploadFile=Upload(...),business:str=Form('diagnosis')):
    a=await actor(request);require(business in ['avatar','product','purchase','land','article','expert','diagnosis'],'图片用途无效')
    if business in ['product','land','article','expert']: await actor(request,'admin')
    data=await file.read(10*1024*1024+1);require(len(data)<=10*1024*1024,'单张图片最大 10 MB',413,'FILE_TOO_LARGE')
    try:
        image=Image.open(io.BytesIO(data));fmt=image.format;width,height=image.size;image.verify()
        require(fmt in ['JPEG','PNG','WEBP'],'仅支持 JPG、PNG、WebP',415,'IMAGE_FORMAT')
        require(0<width*height<=40000000,'图片像素过大')
    except (UnidentifiedImageError,OSError,Image.DecompressionBombError):raise Problem('图片无法解码或像素过大',415,'INVALID_IMAGE')
    ext={'JPEG':'jpg','PNG':'png','WEBP':'webp'}[fmt];mime={'JPEG':'image/jpeg','PNG':'image/png','WEBP':'image/webp'}[fmt];id=uid();key=f'images/{business}/{datetime.utcnow():%Y/%m}/{id}.{ext}'
    try: storage().put_object(settings.bucket,key,io.BytesIO(data),len(data),content_type=mime)
    except Exception:raise Problem('文件存储暂不可用，请重试',503,'STORAGE_UNAVAILABLE')
    try:
        with Session.begin() as db:
            r=File(id=id,owner=a['id'],object_key=key,mime=mime,size=len(data),width=width,height=height);db.add(r);db.flush();value=meta(r)
    except Exception:
        try:storage().remove_object(settings.bucket,key)
        except Exception:pass
        raise
    return result(value)

@router.post('/internal/v1/files/batch')
def batch(body:dict=Body(...)):
    ids=body.get('ids',[]);require(isinstance(ids,list) and len(ids)<=200 and all(isinstance(x,str) for x in ids),'文件引用无效')
    with Session() as db:
        rows={r.id:r for r in db.scalars(select(File).where(File.id.in_(ids))).all()}
        require(all(x in rows for x in ids),'文件引用不存在',422,'FILE_NOT_FOUND');return result([meta(rows[x]) for x in ids])

@router.post('/internal/v1/files/references')
def references(body:dict=Body(...)):
    service=body.get('service');record=body.get('recordId');slots=body.get('slots',{})
    require(service in ['user','product','purchase','industry','diagnosis'] and isinstance(record,str) and len(record)<=128,'资源归属无效')
    require(isinstance(slots,dict) and sum(len(ids) for ids in slots.values())<=30,'图片引用过多')
    with Session.begin() as db:
        db.execute(delete(FileReference).where(FileReference.service==service,FileReference.record_id==record))
        for slot,ids in slots.items():
            for id in set(ids):
                require(db.get(File,id) is not None,'文件引用不存在');db.add(FileReference(id=uid(),file_id=id,service=service,record_id=record,slot=slot))
    return result({'saved':True})
