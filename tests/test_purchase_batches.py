from fastapi.testclient import TestClient
from common.application import create_app

BASE = '/tiandong/api/'
ADMIN = BASE + 'admin/purchases'
USER = BASE + 'purchases'
admin = {'X-Openid': 'admin'}
owner = {'X-Openid': 'user'}
sale = {'name':'张师傅','category':'鲜天冬','phone':'13800000000','weight':'30.50',
        'price':'20','region':['四川省','内江市','东兴区'],'address':'向阳村三组',
        'supplyDate':'2026-12-20','fileIds':['image']}


def create(c, key='a', **changes):
    r = c.post(USER, headers={**owner,'Idempotency-Key':key}, json={**sale,**changes})
    assert r.status_code == 201, r.text
    return '/' + r.json()['data']['id']


def payload(version=1):
    return {'version':version, 'grades':[
        {'grade':i,'weight':w,'price':p}
        for i,w,p in [(1,'2.01','1.50'),(2,'10','12.30'),(3,'0','0'),(4,'3','5')]]}


def test_grade_write_and_trace():
    c = TestClient(create_app('purchase'))
    path = create(c)
    url = ADMIN + path + '/grades'
    assert c.patch(url,headers=owner,json=payload()).status_code == 403
    assert c.get(ADMIN,headers=owner).status_code == 403
    res = c.patch(url,headers=admin,json=payload())
    assert res.status_code == 200, res.text
    rows = res.json()['data']['grades']
    numbers = [r['batchNo'] for r in rows]
    assert len(set(numbers)) == 4 and rows[0]['amount'] == '3.02'
    assert c.patch(url,headers=admin,json=payload()).status_code == 409
    assert c.get(ADMIN+path,headers=admin).json()['data']['grades'] == rows
    for route in [USER, USER+path]:
        assert 'batchSource' not in c.get(route,headers=owner).text
        assert 'batchNo' not in c.get(route,headers=owner).text
    updated = c.patch(USER+path,headers=owner,json={'name':'李师傅','version':2,'grades':[]})
    assert updated.status_code == 200
    assert c.patch(ADMIN+path+'/status',headers=admin,json={'status':'已完成','version':3}).status_code == 200
    body=payload(4)
    body['grades'][0].update(weight='5',price='3.3')
    correction=c.patch(url,headers={'X-Openid':'super'},json=body).json()['data']
    assert correction['batchSource']['name']=='张师傅'
    assert [r['batchNo'] for r in correction['grades']]==numbers
    assert correction['grades'][0]['amount']=='16.50'
    assert c.get(ADMIN+path,headers=admin).json()['data']['status']=='已完成'


def test_grades_validate_before_saving():
    c = TestClient(create_app('purchase'))
    path = create(c)
    url = ADMIN+path+'/grades'
    for fields in [{'weight':-1},{'price':0},{'weight':'1.111'},{'price':'nan'},
                   {'batchNo':'fake'},{'grade':4},{'grade':True},{'price':'1000000'}]:
        body=payload()
        body['grades'][0].update(fields)
        assert c.patch(url,headers=admin,json=body).status_code==422
    body=payload()
    for line in body['grades']: line['weight']='0'
    assert c.patch(url,headers=admin,json=body).status_code==422
    body['grades'].pop()
    assert c.patch(url,headers=admin,json=body).status_code==422
    assert not c.get(ADMIN+path,headers=admin).json()['data']['grades']
    assert c.post(USER+path+'/withdraw',headers=owner,json={'version':1}).status_code==200
    assert c.patch(url,headers=admin,json=payload(2)).status_code==409


def test_admin_search_before_pagination():
    c=TestClient(create_app('purchase'))
    first=create(c)
    create(c,'b',name='陈女士',region=['重庆市','重庆市','大足区'],address='村口',supplyDate='2026-12-21')
    batch=c.patch(ADMIN+first+'/grades',headers=admin,json=payload()).json()['data']['grades'][2]['batchNo']
    for key in ['张师','东兴区向阳村','四川省','2026-12-20',batch.lower()]:
        data=c.get(ADMIN,headers=admin,params={'q':key,'pageSize':1}).json()['data']
        assert data['total']==1 and data['items'][0]['id']==first[1:], key
    for params in [{'q':'%'},{'q':'张','supplyDate':'2026-12-21'},{'status':'已完成'}]:
        assert c.get(ADMIN,headers=admin,params=params).json()['data']['total']==0
    assert c.get(ADMIN,headers=admin,params={'supplyDate':'bad'}).status_code==422
    assert c.get(ADMIN,headers=admin,params={'supplyDate':'2026-12-20','status':'待联系'}).json()['data']['total']==1
    assert c.get(ADMIN,headers=admin,params={'page':2,'pageSize':1}).json()['data']['total']==2
