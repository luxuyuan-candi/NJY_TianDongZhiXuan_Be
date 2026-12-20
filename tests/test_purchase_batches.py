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


def test_recorder_is_immutable_private_and_cannot_be_supplied_by_client():
    from common.db import Session
    from services.models import User, PurchaseBatch
    from sqlalchemy import select
    c = TestClient(create_app('purchase'))
    path = create(c)
    url = ADMIN + path + '/grades'
    with Session.begin() as db:
        db.get(User, 'admin').name = '陈师傅'
    draft = c.get(ADMIN+path, headers=admin).json()['data']
    assert draft['pendingEnteredBy'] == '陈师傅'
    assert c.patch(url, headers=admin, json={**payload(), 'enteredBy':'代填'}).status_code == 422
    saved = c.patch(url, headers=admin, json=payload()).json()['data']
    assert saved['enteredBy'] == '陈师傅'
    with Session.begin() as db:
        db.get(User, 'admin').name = '新昵称'
    updated = c.patch(url, headers={'X-Openid':'super'}, json=payload(2)).json()['data']
    assert updated['enteredBy'] == '陈师傅'
    assert [r['batchNo'] for r in updated['grades']] == [r['batchNo'] for r in saved['grades']]
    for route in (ADMIN, ADMIN+path):
        r = c.get(route, headers=admin)
        record = r.json()['data'] if route != ADMIN else r.json()['data']['items'][0]
        assert record['enteredBy'] == '陈师傅'
        assert 'pendingEnteredBy' not in record and 'enteredByRef' not in r.text
    for route in (USER, USER+path):
        r = c.get(route, headers=owner)
        assert '陈师傅' not in r.text and 'enteredBy' not in r.text
    with Session() as db:
        rows = db.scalars(select(PurchaseBatch)).all()
        assert len(rows) == 4 and all(r.actor == 'super' for r in rows)
        assert len({r.source['enteredByRef'] for r in rows}) == 1


def test_no_nickname_and_legacy_grades_never_attribute_last_editor():
    from common.db import Session
    from services.models import PurchaseBatch
    from sqlalchemy import select
    c = TestClient(create_app('purchase'))
    path = create(c)
    url = ADMIN + path + '/grades'
    draft = c.get(ADMIN+path, headers=admin).json()['data']
    saved = c.patch(url, headers=admin, json=payload()).json()['data']
    assert saved['enteredBy'].startswith('管理员 · ')
    assert saved['enteredBy'] == draft['pendingEnteredBy']
    with Session.begin() as db:
        for row in db.scalars(select(PurchaseBatch)):
            row.source = saved['batchSource']
    assert c.get(ADMIN+path, headers=admin).json()['data']['enteredBy'] is None
    edited = c.patch(url, headers={'X-Openid':'super'}, json=payload(2)).json()['data']
    assert edited['enteredBy'] is None


def test_scan_all_labels_without_login_and_preserve_privacy(monkeypatch):
    import cv2
    import numpy as np
    from common.config import settings
    # Fixed IDs make the QR mask and decoder fixture reproducible across CI runs.
    monkeypatch.setattr('services.catalog.uid', lambda: 'd' * 32)
    monkeypatch.setattr('services.purchase.batches.uid', lambda: 'a' * 32)
    c = TestClient(create_app('purchase'))
    path = create(c)
    saved = c.patch(ADMIN+path+'/grades', headers=admin, json=payload()).json()['data']
    rows = saved['grades']
    assert len({r['qrUrl'] for r in rows}) == 4
    assert 'qrUrl' not in c.get(USER+path, headers=owner).text
    for row in rows:
        png = c.get(row['qrUrl'])
        assert png.status_code == 200 and png.headers['content-type'] == 'image/png'
        image = cv2.imdecode(np.frombuffer(png.content, np.uint8), cv2.IMREAD_GRAYSCALE)
        detector = cv2.QRCodeDetector()
        decoded, _, _ = detector.detectAndDecode(image)
        assert decoded
        assert decoded.startswith(settings.trace_base + '/')
        assert decoded + '/qr.png' == row['qrUrl']
        page = c.get(decoded)
        assert page.status_code == 200 and page.headers['cache-control'] == 'no-store'
        for field in (row['batchNo'], str(row['grade'])+' 级', row['weight'], '鲜天冬',
                      '四川省 内江市 东兴区', sale['supplyDate'], '分级日期'):
            assert field in page.text
        assert ('暂无实收重量' in page.text) == (row['weight'] == '0.00')
        for field in (sale['name'], sale['phone'], sale['address'], saved['enteredBy'],
                      '单价', '金额', '12.30', '管理员', path[1:]):
            assert field not in page.text
        assert all(other['batchNo'] not in page.text for other in rows if other != row)


def test_trace_integrity_corrections_and_withdrawal():
    from common.db import Session
    from services.models import PurchaseBatch
    c = TestClient(create_app('purchase'))
    path = create(c)
    url = ADMIN+path+'/grades'
    saved = c.patch(url, headers=admin, json=payload()).json()['data']
    first, second = saved['grades'][:2]
    png = first['qrUrl']
    link = png.removesuffix('/qr.png')
    for invalid in (link.replace(first['batchNo'], second['batchNo']), link+'0',
                    link[:-32]+'0'*32, link[:-32]+'错误'):
        for suffix in ('', '/qr.png'):
            res = c.get(invalid+suffix)
            assert res.status_code == 404 and first['batchNo'] not in res.text
    with Session.begin() as db:
        db.get(PurchaseBatch, first['batchNo']).source = {
            **saved['batchSource'], 'region':['甲省','乙市','<script>bad()</script>']}
    legacy = c.get(ADMIN+path, headers=admin).json()['data']['grades'][0]
    assert legacy['qrUrl'] == png
    body = payload(2)
    body['grades'][0]['weight'] = '17.23'
    assert c.patch(url, headers=admin, json=body).json()['data']['grades'][0]['qrUrl'] == png
    page = c.get(link)
    assert '17.23' in page.text and '<script>' not in page.text and '未记录' in page.text
    assert c.post(USER+path+'/withdraw', headers=owner, json={'version':3}).status_code == 200
    assert c.get(png).status_code == 410
    page = c.get(link)
    assert page.status_code == 410 and '已撤回' in page.text and first['batchNo'] not in page.text
