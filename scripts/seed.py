import json,io
from pathlib import Path
from PIL import Image
from sqlalchemy import select
from common.db import Session
from services.models import Category,Product,Spec,Land,Article,Expert,CustomerService,File
from common.config import settings
from minio import Minio
from decimal import Decimal
root=Path(__file__).resolve().parent.parent/'assets'/'seed'
data=json.loads((root/'content.json').read_text())
client=Minio(settings.minio_endpoint,access_key=settings.minio_user,secret_key=settings.minio_password,secure=False)
with Session.begin() as db:
    files={}
    for src in root.glob('*.png'):
        id='seed-'+src.stem;key='static/seed/'+src.name;value=src.read_bytes();w,h=Image.open(io.BytesIO(value)).size
        if not db.get(File,id):
            client.put_object(settings.bucket,key,io.BytesIO(value),len(value),content_type='image/png');db.add(File(id=id,owner='seed',object_key=key,mime='image/png',size=len(value),width=w,height=h))
        files['/assets/'+src.name]=id
    for c in data['categories']:
        if not db.get(Category,c['id']):db.add(Category(id=c['id'],name=c['name'],payload={'description':c['description']}))
    for kind,model in [('products',Product),('lands',Land),('articles',Article),('experts',Expert)]:
        for old in data[kind]:
            if db.get(model,old['id']):continue
            p=dict(old);p['fileIds']=[files[x] for x in p.pop('images',[])];p['isDemo']=True
            specs=p.pop('specs',[])
            if kind=='products':
                category_name=p.pop('category');p['categoryId']=next(c['id'] for c in data['categories'] if c['name']==category_name)
            db.add(model(id=p.pop('id'),name=p['name'],status=p.get('status',''),owner='seed',payload=p))
            for s in specs:db.add(Spec(id=old['id']+'-'+s['id'],product_id=old['id'],name=s['name'],price=Decimal(s['price']),minimum=Decimal(s['min']),stock=Decimal(s['stock'])))
    if not db.get(CustomerService,'default'):db.add(CustomerService(id='default',payload={'phone':'','wechat':'','hours':'待配置','description':'客服电话和微信尚未配置，请管理员在小程序中填写真实联系方式。'}))
print('Initial example catalog and static images initialized; no sample user identities created.')
