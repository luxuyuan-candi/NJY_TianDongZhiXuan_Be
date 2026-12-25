from datetime import date
from decimal import Decimal
from fastapi import APIRouter,Request,Body
from fastapi.responses import JSONResponse
from sqlalchemy import select,delete,func
from sqlalchemy.exc import IntegrityError
from common.db import Session,now
from common.api import actor,require,result,validate,uid,digest,resolve_files,internal,log,Problem
from common.config import settings
from common import cache
from services.purchase.batches import attach_batches, owner_grades, filter_purchases, recorder_snapshot, save_grades
from services.models import Category,Product,Spec,Purchase,PurchaseEvent,Land,Article,Expert,CustomerService,Idempotency

MODELS={'categories':Category,'products':Product,'sales':Purchase,'lands':Land,'articles':Article,'experts':Expert}
FIELDS={
 'categories':['name','description'],
 'products':['name','categoryId','origin','status','description','parameters','logistics','fileIds','specs'],
 'sales':['name','category','phone','weight','price','region','address','supplyDate','fileIds'],
 'lands':['name','region','operator','area','contact','phone','fileIds','directory'],
 'articles':['name','summary','body','status','fileIds','bodyFileIds'],
 'experts':['name','title','specialty','phone','wechat','description','fileIds']}
P='/tiandong/api'

def record_json(row):
    return {**row.payload,'id':row.id,'name':row.name,'status':row.status,'owner':row.owner,'version':row.version,'createdAt':row.created_at.isoformat()+'Z','updatedAt':row.updated_at.isoformat()+'Z'}

async def present(kind,rows,db):
    data=[record_json(r) for r in rows]
    all_ids=list(dict.fromkeys(f for d in data for f in d.get('fileIds',[])+d.get('bodyFileIds',[])))
    lookup={x['fileId']:x['url'] for x in await resolve_files(all_ids)}
    for d in data:
        d['images']=[lookup[x] for x in d.get('fileIds',[]) if x in lookup]
        d['bodyImages']=[lookup[x] for x in d.get('bodyFileIds',[]) if x in lookup]
    if kind=='lands':
        for item in data:
            item['needsUpdate'] = item['status'] != '已登记'
            directory = item.get('directory')
            if directory:
                item['illustrated'] = directory.get('illustrationId') in item.get('fileIds', [])
    if kind=='products':
        cats={c.id:c.name for c in db.scalars(select(Category)).all()}
        specs=db.scalars(select(Spec).where(Spec.product_id.in_([r.id for r in rows]))).all() if rows else []
        for d in data:
            d['category']=cats.get(d.get('categoryId'),'')
            d['specs']=[{'id':s.id,'name':s.name,'price':format(s.price,'.2f'),'min':format(s.minimum,'.2f'),'stock':format(s.stock,'.2f')} for s in specs if s.product_id==d['id']]
    return data

async def bind_files(kind,rowid,data):
    if settings.testing or kind=='categories': return
    try:
        await internal(settings.file_url,'POST','/internal/v1/files/references',{'service':settings.domain,'recordId':rowid,'slots':{'images':data.get('fileIds',[]),'body':data.get('bodyFileIds',[])}})
    except Problem: log.warning('file_reference_pending',extra={'recordId':rowid})

def install(kind,router):
    model=MODELS[kind];route='purchases' if kind=='sales' else kind
    cache_scope = 'planting-bases' if kind == 'lands' else kind
    async def listing(request:Request,page:int=1,pageSize:int=20,q:str='',management=False,supply_date='',status=''):
        user=await actor(request,'admin' if management else 'user') if kind=='sales' or management else None
        page=max(page,1);pageSize=min(max(pageSize,1),100)
        cache_key=cache.key(cache_scope,['list',page,pageSize,q]) if kind!='sales' and not management else None
        if cache_key:
            cached=await cache.read(cache_key)
            if cached is not None:return result(cached)
        stmt=select(model)
        if kind=='sales' and not management: stmt=stmt.where(model.owner==user['id'])
        if kind in ['products','articles'] and not management: stmt=stmt.where(model.status==('上架' if kind=='products' else '发布'))
        if kind=='lands' and not management:
            stmt=stmt.where(model.status=='已登记')
        if kind=='sales' and management:
            stmt=filter_purchases(stmt,q,supply_date,status)
        elif kind=='lands' and q:
            p=model.payload
            stmt=stmt.where(model.name.contains(q,autoescape=True)
                | p['operator'].as_string().contains(q,autoescape=True)
                | p['contact'].as_string().contains(q,autoescape=True)
                | p['region'][2].as_string().contains(q,autoescape=True))
        elif q: stmt=stmt.where(model.name.contains(q,autoescape=True) | model.payload.cast(__import__('sqlalchemy').String).contains(q,autoescape=True))
        with Session() as db:
            total=db.scalar(select(func.count()).select_from(stmt.subquery()))
            rows=db.scalars(stmt.order_by(model.created_at.desc(),model.id.desc()).offset((page-1)*pageSize).limit(pageSize)).all()
            value={'items':await present(kind,rows,db),'page':page,'pageSize':pageSize,'total':total}
            if kind=='sales' and management: attach_batches(db,value['items'])
            if cache_key:await cache.write(cache_key,value,60)
            return result(value)
    async def detail(id:str,request:Request,management=False):
        cache_key=cache.key(cache_scope,['detail',id]) if kind!='sales' and not management else None
        if cache_key:
            cached=await cache.read(cache_key)
            if cached is not None:return result(cached)
        user=await actor(request,'admin' if management else 'user') if kind=='sales' or management else None
        with Session() as db:
            r=db.get(model,id);require(r is not None,'内容不存在',404,'NOT_FOUND')
            if kind=='lands' and not management: require(r.status=='已登记','基地资料待完善',404,'NOT_FOUND')
            if kind=='sales' and not management: require(r.owner==user['id'],'内容不存在',404,'NOT_FOUND')
            if kind in ['products','articles'] and not management: require(r.status==('上架' if kind=='products' else '发布'),'内容不存在或已下架',404,'NOT_FOUND')
            value=(await present(kind,[r],db))[0]
            if kind=='sales' and not management:
                value['ownerGrades'] = owner_grades(db, r.id)
            if kind=='sales' and management:
                attach_batches(db, [value])
                if not value['grades'] and r.status != '已撤回':
                    value['pendingEnteredBy'] = recorder_snapshot(user)['enteredBy']
            if cache_key:await cache.write(cache_key,value,120)
            return result(value)
    async def save(request:Request,body:dict,id=None):
        user=await actor(request,'user' if kind=='sales' else 'admin')
        body={**body};idem=request.headers.get('idempotency-key','');body_hash=digest(body)
        if kind=='sales' and id is None:
            require(bool(idem) and len(idem)<=100,'缺少有效幂等键',400,'IDEMPOTENCY_REQUIRED')
            with Session() as db:
                old_idem=db.scalar(select(Idempotency).where(Idempotency.owner==user['id'],Idempotency.idem_key==idem))
                if old_idem:
                    require(old_idem.body_hash==body_hash,'幂等键与请求不一致',409,'IDEMPOTENCY_CONFLICT')
                    r=db.get(model,old_idem.record_id);return result((await present(kind,[r],db))[0])
        with Session.begin() as db:
            r=db.scalar(select(model).where(model.id==id).with_for_update()) if id else None
            if id: require(r is not None,'记录不存在',404,'NOT_FOUND');require(body.get('version')==r.version,'资料已更新，请重新加载',409,'VERSION_CONFLICT')
            if kind=='sales' and r:
                require(r.owner==user['id'],'只能编辑本人记录',403,'FORBIDDEN');require(r.status!='已完成','已完成记录不可修改',409,'STATE_CONFLICT')
            # Only a trusted import may supply provenance and allow partial base records.
            if kind == 'lands':
                body.pop('directory', None)
            merged={**(r.payload if r else {}),**body}
            d=validate(kind,merged)
            d={k:d[k] for k in FIELDS[kind] if k in d}
            require(len(d.get('name',''))<=200,'名称最多 200 字')
            await resolve_files(d.get('fileIds',[])+d.get('bodyFileIds',[]))
            if kind=='products': require(db.get(Category,d['categoryId']) is not None,'商品分类不存在')
            if r is None:
                r=model(id=uid(),owner=user['id']);db.add(r)
            else: r.version+=1
            r.name=d['name'];r.status=r.status if kind=='sales' and id else ('待联系' if kind=='sales' else d.get('status',''))
            if kind=='lands':r.status='已登记'
            if kind=='articles':d['date']=merged.get('date') or date.today().isoformat()
            if kind=='products':
                specs=d.pop('specs');existing={s.id:s for s in db.scalars(select(Spec).where(Spec.product_id==r.id)).all()};keep=[]
                for s in specs:
                    sid=s.get('id');spec=existing.get(sid)
                    if spec is None:spec=Spec(id=uid(),product_id=r.id);db.add(spec)
                    spec.name=s['name'];spec.price=Decimal(s['price']);spec.minimum=Decimal(s['min']);spec.stock=Decimal(s['stock']);keep.append(spec.id)
                for sid,s in existing.items():
                    if sid not in keep: db.delete(s)
            r.payload=d;r.updated_at=now();db.flush()
            if kind=='sales' and not id:db.add(Idempotency(id=uid(),owner=user['id'],idem_key=idem,body_hash=body_hash,record_id=r.id))
            response=(await present(kind,[r],db))[0]
        await bind_files(kind,r.id,d)
        if kind!='sales':await cache.clear(cache_scope)
        if kind=='categories':await cache.clear('products')
        return JSONResponse(result(response),status_code=200 if id else 201)
    async def public_list(request:Request,page:int=1,pageSize:int=20,q:str=''):return await listing(request,page,pageSize,q)
    async def public_detail(id:str,request:Request):return await detail(id,request)
    async def admin_list(request:Request,page:int=1,pageSize:int=20,q:str=''):return await listing(request,page,pageSize,q,True)
    async def purchase_list(request:Request,page:int=1,pageSize:int=20,q:str='',supplyDate:str='',status:str=''):
        return await listing(request,page,pageSize,q,True,supplyDate,status)
    async def admin_detail(id:str,request:Request):return await detail(id,request,True)
    async def create(request:Request,body:dict=Body(...)):return await save(request,body)
    async def patch(id:str,request:Request,body:dict=Body(...)):return await save(request,body,id)
    router.add_api_route(P+'/'+route,public_list,methods=['GET'],name=kind+'_list')
    router.add_api_route(P+'/'+route+'/{id}',public_detail,methods=['GET'],name=kind+'_detail')
    if kind=='sales':
        router.add_api_route(P+'/'+route,create,methods=['POST'])
        router.add_api_route(P+'/'+route+'/{id}',patch,methods=['PATCH'])
    else:
        router.add_api_route(P+'/admin/'+route,create,methods=['POST'])
        router.add_api_route(P+'/admin/'+route+'/{id}',patch,methods=['PATCH'])
    router.add_api_route(P+'/admin/'+route,purchase_list if kind=='sales' else admin_list,methods=['GET'])
    router.add_api_route(P+'/admin/'+route+'/{id}',admin_detail,methods=['GET'])

async def sale_action(id,request,body,status,management=False):
    a=await actor(request,'admin' if management else 'user')
    with Session.begin() as db:
        r=db.scalar(select(Purchase).where(Purchase.id==id).with_for_update());require(r is not None,'记录不存在',404)
        require(r.version==body.get('version'),'状态已改变，请刷新',409,'VERSION_CONFLICT')
        if management:
            require(status in ['待联系','洽谈中','已完成'] and r.status in ['待联系','洽谈中'],'当前状态不可更新',409,'STATE_CONFLICT')
        else:
            require(r.owner==a['id'],'只能操作本人记录',403)
            require((status=='已撤回' and r.status in ['待联系','洽谈中']) or (status=='待联系' and r.status=='已撤回'),'当前状态不可操作',409,'STATE_CONFLICT')
        db.add(PurchaseEvent(id=uid(),purchase_id=id,actor=a['id'],previous=r.status,status=status));r.status=status;r.version+=1;r.updated_at=now();db.flush();return result((await present('sales',[r],db))[0])

def build_catalog(domain):
    router=APIRouter()
    if domain=='product':
        from services.product.orders import router as orders
        router.include_router(orders)
        @router.post(P+'/products/batch-query')
        async def batch(body:dict=Body(...)):
            ids=body.get('ids',[]);require(isinstance(ids,list) and len(ids)<=100,'最多查询 100 个商品')
            with Session() as db:
                rows=db.scalars(select(Product).where(Product.id.in_(ids),Product.status=='上架')).all();data=await present('products',rows,db);lookup={r['id']:r for r in data};return result([{'id':id,'available':id in lookup,'product':lookup.get(id)} for id in ids])
        for kind in ['categories','products']:install(kind,router)
    elif domain=='purchase':
        from services.purchase.trace import router as trace_router
        from services.purchase.daily import router as daily_router
        router.include_router(daily_router)
        router.include_router(trace_router)
        @router.post(P+'/purchases/{id}/withdraw')
        async def withdraw(id:str,request:Request,body:dict=Body(...)):return await sale_action(id,request,body,'已撤回')
        @router.post(P+'/purchases/{id}/resubmit')
        async def resubmit(id:str,request:Request,body:dict=Body(...)):return await sale_action(id,request,body,'待联系')
        @router.patch(P+'/admin/purchases/{id}/status')
        async def state(id:str,request:Request,body:dict=Body(...)):return await sale_action(id,request,body,body.get('status'),True)
        router.add_api_route(P+'/admin/purchases/{id}/grades',save_grades,methods=['PATCH'])
        install('sales',router)
    elif domain=='industry':
        @router.get(P+'/customer-service')
        def service():
            with Session() as db:
                r=db.get(CustomerService,'default');return result(r.payload if r else {'phone':'','wechat':'','hours':'','description':'客服资料尚未配置'})
        @router.patch(P+'/admin/customer-service')
        async def save_service(request:Request,body:dict=Body(...)):
            await actor(request,'admin');d=validate('service',body)
            with Session.begin() as db:
                r=db.get(CustomerService,'default')
                if not r:r=CustomerService(id='default');db.add(r)
                r.payload={k:d.get(k,'') for k in ['phone','wechat','hours','description']}
            return result(r.payload)
        for kind in ['lands','articles','experts']:install(kind,router)
    return router
