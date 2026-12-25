from contextvars import ContextVar
request_id=ContextVar("request_id",default="")
import hashlib
import json
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4
import httpx
from fastapi import Request
from common.config import settings
from common.db import Session
from services.models import User

log = logging.getLogger('tiandong')

def uid(): return uuid4().hex
class Problem(Exception):
    def __init__(self, message, status=422, code='VALIDATION_ERROR'):
        self.message, self.status, self.code = message, status, code

def require(ok, message, status=422, code='VALIDATION_ERROR'):
    if not ok: raise Problem(message, status, code)

def digest(value): return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def result(value): return {'data': value,'requestId':request_id.get()}
def user_json(u): return {'id':u.id,'openid':u.id,'name':u.name,'phone':u.phone,'avatar':u.avatar,'role':u.role,'version':u.version}

async def internal(base, method, route, body=None):
    for attempt in range(2 if method=='GET' else 1):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5,connect=2)) as client:
                r=await client.request(method,base+route,json=body)
            if r.status_code>=400:
                if method=='GET' and attempt==0 and r.status_code>=500:continue
                raise Problem('依赖服务请求失败',503,'DEPENDENCY_UNAVAILABLE')
            return r.json()['data']
        except httpx.HTTPError as exc:
            if method=='GET' and attempt==0:continue
            raise Problem('依赖服务暂不可用',503,'DEPENDENCY_UNAVAILABLE') from exc

async def actor(request:Request, role='user'):
    openid=request.headers.get('x-openid','').strip()
    require(bool(openid) and len(openid)<=128,'缺少 OpenID',400,'OPENID_REQUIRED')
    if settings.domain=='user' or settings.testing:
        with Session() as db:
            u=db.get(User,openid)
            require(u is not None,'用户不存在，请重新获取微信身份',404,'USER_NOT_FOUND')
            data=user_json(u)
    else:
        data=await internal(settings.user_url,'GET','/internal/v1/users/'+openid)
    if role=='admin': require(data['role'] in ['管理员','超级管理员'],'需要管理员权限',403,'FORBIDDEN')
    if role=='super': require(data['role']=='超级管理员','需要超级管理员权限',403,'FORBIDDEN')
    return data

def decimal_value(value,label,zero=False):
    raw=str(value).strip()
    require(bool(re.fullmatch(r'(0|[1-9]\d*)(\.\d{1,2})?',raw)),label+'最多保留两位小数')
    n=Decimal(raw)
    require(n>=0 if zero else n>0,label+('不可小于 0' if zero else '须大于 0'))
    require(n<Decimal('1000000000000'),label+'超出范围')
    return format(n,'.2f')

def fields(data,names):
    for name in names: require(str(data.get(name,'')).strip()!='','请填写 '+name)

def validate(kind,data):
    d=dict(data)
    for k,v in d.items():
        if isinstance(v,str):
            require(len(v)<=20000,'文本过长');d[k]=v.strip()
    if kind=='categories': fields(d,['name'])
    elif kind=='products':
        fields(d,['name','categoryId','origin','status'])
        require(d['status'] in ['上架','下架'],'商品状态无效')
        require(isinstance(d.get('specs'),list) and 1<=len(d['specs'])<=30,'请填写 1～30 个规格')
        names=set()
        for s in d['specs']:
            fields(s,['name']);s['name']=str(s['name']).strip()
            require(s['name'] not in names,'规格名称重复'); names.add(s['name'])
            for key,label in [('price','价格'),('min','起订量'),('stock','库存')]: s[key]=decimal_value(s.get(key,''),label,key=='stock')
    elif kind in ['sales','lands']:
        if kind=='sales': fields(d,['name','address'])
        require(isinstance(d.get('region'),list) and len(d['region'])==3 and all(d['region']),'请选择省、市、区县')
        if kind=='sales':
            fields(d,['phone','category','supplyDate'])
            require(bool(re.fullmatch(r'1\d{10}',str(d['phone']))),'手机号格式不正确')
            require(d['category'] in ['鲜天冬','干天冬'],'天冬类型无效')
            try: date.fromisoformat(d['supplyDate'])
            except ValueError: raise Problem('供货日期格式错误')
            d['weight']=decimal_value(d.get('weight',''),'重量');d['price']=decimal_value(d.get('price',''),'预售价')
        else:
            imported = bool(d.get('directory'))
            require(isinstance(d.get('name'),str) and bool(d['name']), '请填写基地名称')
            for key in ('operator','contact','phone'):
                value = d.get(key, '')
                require(isinstance(value, str) and len(value) <= 200 and (imported or value),
                        '请填写完整的基地资料')
                d[key] = value
            require(all(isinstance(x, str) and x.strip() for x in d['region']), '请选择有效区县')
            if imported:
                require(isinstance(d.get('area'), str) and len(d['area']) <= 200, '请填写不超过 200 字的面积说明')
            else:
                d['area']=decimal_value(d.get('area',''),'种植面积')
    elif kind=='articles':
        fields(d,['name','body']);require(d.get('status') in ['发布','下架'],'资讯状态无效')
    elif kind=='experts':
        fields(d,['name','specialty']);require(bool(d.get('phone') or d.get('wechat')),'电话与微信至少填一项')
    elif kind=='service': fields(d,['phone','wechat','hours'])
    if kind in ['experts','service','lands'] and d.get('phone'):
        require(bool(re.fullmatch(r'(1\d{10}|0\d{2,3}-?\d{7,8}|400-?\d{3}-?\d{4})',str(d['phone']))),'电话号码格式错误')
    if kind in ['products','sales','lands','articles','experts']:
        ids=d.get('fileIds',[]);max_images=1 if kind in ['articles','experts'] else 9
        require(isinstance(ids,list) and len(ids)<=max_images,'图片数量超出限制')
        if kind not in ['experts','lands']: require(len(ids)>0,'至少上传一张图片')
        require(all(isinstance(x,str) and len(x)<=64 for x in ids),'图片引用无效')
        body=d.get('bodyFileIds',[]);require(isinstance(body,list) and len(body)<=9,'正文图片最多 9 张')
    return d

async def resolve_files(ids):
    if not ids: return []
    if settings.testing:
        from services.models import File
        with Session() as db:
            rows=[db.get(File,x) for x in ids]
            require(all(rows),'图片引用无效')
            return [{'fileId':r.id,'url':settings.public_base+'/'+r.object_key,'objectKey':r.object_key} for r in rows]
    items=[]
    for start in range(0,len(ids),200):
        items.extend(await internal(settings.file_url,'POST','/internal/v1/files/batch',{'ids':ids[start:start+200]}))
    return items

async def decorate_images(data):
    ids=data.get('fileIds',[]);body=data.get('bodyFileIds',[])
    if ids: data['images']=[f['url'] for f in await resolve_files(ids)]
    else: data['images']=[]
    if body: data['bodyImages']=[f['url'] for f in await resolve_files(body)]
    return data
