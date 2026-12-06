from fastapi.testclient import TestClient
from common.application import create_app
from common.db import Session
from services.models import Diagnosis,Outbox
from common.api import uid
from sqlalchemy import select

def client(domain):return TestClient(create_app(domain))
def h(user='user',**extra):return {'X-Openid':user,**extra}

def test_profile_and_role_boundaries():
    c=client('user')
    assert c.get('/tiandong/api/users/me').status_code==400
    assert c.patch('/tiandong/api/users/me',headers=h(),json={'name':'种植户','phone':''}).json()['data']['name']=='种植户'
    assert c.patch('/tiandong/api/users/me',headers=h(),json={'role':'超级管理员'}).status_code==422
    assert c.get('/tiandong/api/admin/users',headers=h()).status_code==403
    assert c.patch('/tiandong/api/admin/users/super/role',headers=h('super'),json={'role':'普通用户'}).status_code==409
    assert c.patch('/tiandong/api/admin/users/admin/role',headers=h('super'),json={'role':'超级管理员'}).status_code==200

def test_catalog_specs_and_visibility():
    c=client('product')
    cat=c.post('/tiandong/api/admin/categories',headers=h('admin'),json={'name':'鲜天冬'}).json()['data']
    body={'name':'产品','categoryId':cat['id'],'origin':'四川','status':'上架','fileIds':['image'],'specs':[{'name':'大果','price':'2.01','min':'0.5','stock':'20'}]}
    assert c.post('/tiandong/api/admin/products',headers=h(),json=body).status_code==403
    response=c.post('/tiandong/api/admin/products',headers=h('admin'),json=body)
    assert response.status_code==201,response.text
    p=response.json()['data'];assert p['specs'][0]['price']=='2.01'
    assert len(c.get('/tiandong/api/products').json()['data']['items'])==1
    assert c.patch('/tiandong/api/admin/products/'+p['id'],headers=h('admin'),json={**p,'version':0}).status_code==409
    assert c.patch('/tiandong/api/admin/products/'+p['id'],headers=h('admin'),json={**p,'status':'下架'}).status_code==200
    assert c.get('/tiandong/api/products/'+p['id']).status_code==404
    assert c.post('/tiandong/api/products/batch-query',json={'ids':[p['id']]}).json()['data'][0]['available']==False

def sale():return {'name':'联系人','category':'鲜天冬','phone':'13800000000','weight':'30.50','price':'20','region':['四川','内江','东兴'],'address':'地址','supplyDate':'2026-12-20','fileIds':['image']}

def test_purchase_idempotency_ownership_and_state():
    c=client('purchase');body=sale();headers=h(**{'Idempotency-Key':'one'})
    r=c.post('/tiandong/api/purchases',headers=headers,json=body);assert r.status_code==201,r.text;p=r.json()['data']
    assert c.post('/tiandong/api/purchases',headers=headers,json=body).json()['data']['id']==p['id']
    assert c.post('/tiandong/api/purchases',headers=headers,json={**body,'weight':'40'}).status_code==409
    assert c.get('/tiandong/api/purchases/'+p['id'],headers=h('other')).status_code==404
    r=c.patch('/tiandong/api/admin/purchases/'+p['id']+'/status',headers=h('admin'),json={'version':p['version'],'status':'洽谈中'});assert r.status_code==200,r.text;p=r.json()['data']
    p=c.patch('/tiandong/api/purchases/'+p['id'],headers=h(),json={**body,'version':p['version'],'weight':'35'}).json()['data'];assert p['status']=='洽谈中'
    p=c.post('/tiandong/api/purchases/'+p['id']+'/withdraw',headers=h(),json={'version':p['version']}).json()['data'];assert p['status']=='已撤回'
    p=c.post('/tiandong/api/purchases/'+p['id']+'/resubmit',headers=h(),json={'version':p['version']}).json()['data'];assert p['status']=='待联系'
    p=c.patch('/tiandong/api/admin/purchases/'+p['id']+'/status',headers=h('admin'),json={'version':p['version'],'status':'已完成'}).json()['data']
    assert c.patch('/tiandong/api/purchases/'+p['id'],headers=h(),json={**body,'version':p['version']}).status_code==409

def test_diagnosis_idempotency_retries_and_delete():
    c=client('diagnosis');headers=h(**{'Idempotency-Key':'diag1'})
    r=c.post('/tiandong/api/diagnoses',headers=headers,json={'fileIds':['image']});assert r.status_code==202,r.text;p=r.json()['data']
    assert c.post('/tiandong/api/diagnoses',headers=headers,json={'fileIds':['image']}).json()['data']['id']==p['id']
    assert c.delete('/tiandong/api/diagnoses/'+p['id'],headers=h()).status_code==409
    assert c.get('/tiandong/api/diagnoses/'+p['id'],headers=h('other')).status_code==404
    with Session.begin() as db:
        t=db.get(Diagnosis,p['id']);t.status='FAILED'
    retry=c.post('/tiandong/api/diagnoses/'+p['id']+'/retry',headers=h(**{'Idempotency-Key':'new'})).json()['data'];assert retry['id']!=p['id'];assert retry['sourceTaskId']==p['id']
    assert c.delete('/tiandong/api/diagnoses/'+p['id'],headers=h()).status_code==200
    assert c.get('/tiandong/api/diagnoses/'+retry['id'],headers=h()).status_code==200

def test_worker_completion_and_duplicate_execution(monkeypatch):
    from services.diagnosis.worker import process
    from common.db import now
    c=client('diagnosis');p=c.post('/tiandong/api/diagnoses',headers=h(**{'Idempotency-Key':'worker'}),json={'fileIds':['image']}).json()['data']
    calls=[]
    def fake(payload):calls.append(1);return {'name':'疑似叶斑','basis':'示例依据','advice':'请专家确认'}
    monkeypatch.setattr('services.diagnosis.worker.infer',fake)
    process.run(p['id']);process.run(p['id'])
    assert len(calls)==1
    assert c.get('/tiandong/api/diagnoses/'+p['id'],headers=h()).json()['data']['status']=='SUCCEEDED'

def test_worker_retry_budget(monkeypatch):
    from services.diagnosis.worker import process,AIError
    c=client('diagnosis');p=c.post('/tiandong/api/diagnoses',headers=h(**{'Idempotency-Key':'retry'}),json={'fileIds':['image']}).json()['data']
    calls=[]
    def bad(payload):calls.append(1);raise AIError('TEMP','超时',True)
    monkeypatch.setattr('services.diagnosis.worker.infer',bad)
    for i in range(4):
        with Session.begin() as db:
            t=db.get(Diagnosis,p['id']);t.next_retry_at=None
        process.run(p['id'])
    assert len(calls)==3
    assert c.get('/tiandong/api/diagnoses/'+p['id'],headers=h()).json()['data']['status']=='FAILED'
