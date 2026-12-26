from decimal import Decimal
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
    from datetime import datetime
    monkeypatch.setattr('services.purchase.batches.now', lambda: datetime(2026, 12, 20))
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
        for field in (row['batchNo'], str(row['grade'])+' 级', f"{Decimal(row['weight']) * 2:.2f} <small>斤</small>", '鲜天冬',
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
    assert '34.46 <small>斤</small>' in page.text and '<script>' not in page.text and '未记录' in page.text
    assert c.post(USER+path+'/withdraw', headers=owner, json={'version':3}).status_code == 200
    assert c.get(png).status_code == 410
    page = c.get(link)
    assert page.status_code == 410 and '已撤回' in page.text and first['batchNo'] not in page.text


def test_daily_serial_midnight_and_legacy(monkeypatch):
    from datetime import datetime, date
    from common.db import Session
    from services.models import PurchaseSequence, PurchaseBatch
    from services.purchase.trace import trace_url
    c = TestClient(create_app('purchase'))
    stamp = datetime(2026,12,19,16)
    monkeypatch.setattr('services.purchase.batches.now', lambda: stamp)

    def grade(key):
        path = create(c,key)
        rows = c.patch(ADMIN+path+'/grades',headers=admin,json=payload()).json()['data']['grades']
        return path, rows

    path, rows = grade('first')
    assert [r['batchNo'] for r in rows] == [f'TD20261220-01-S{i}' for i in range(1,5)]
    assert c.patch(ADMIN+path+'/grades',headers=admin,json=payload(2)).json()['data']['grades']==rows
    assert grade('next')[1][0]['batchNo']=='TD20261220-02-S1'
    with Session.begin() as db:
        db.get(PurchaseSequence,date(2026,12,20)).serial=99
        for r in rows:
            row=db.get(PurchaseBatch,r['batchNo'])
            row.batch_no=f'TD20261220-012345ABCDEF-{row.grade}'
            old_link=trace_url(row)
    assert grade('hundred')[1][0]['batchNo']=='TD20261220-100-S1'
    stamp=datetime(2026,12,20,16)
    assert grade('tomorrow')[1][0]['batchNo']=='TD20261221-01-S1'
    assert c.patch(ADMIN+path+'/grades',headers=admin,json=payload(3)).status_code==200
    assert c.get(old_link).status_code==200 and c.get(old_link+'/qr.png').status_code==200


def test_daily_quotes_and_permissions(monkeypatch):
    from datetime import datetime
    c=TestClient(create_app('purchase'))
    stamp=datetime(2026,12,20,15,59)
    monkeypatch.setattr('services.purchase.daily.now', lambda: stamp)
    public=USER+'/prices/today'
    url=ADMIN+'/prices/2026-12-20'
    body={'prices':['21.5','18','12.01','5'],'version':0}
    assert c.get(public).json()['data']=={'date':'2026-12-20','version':0,'prices':[]}
    assert c.get(url,headers=owner).status_code==403
    assert c.put(url,headers=owner,json=body).status_code==403
    assert c.get(url+'0',headers=admin).status_code==422
    for prices in (['4'],['1','0','2','3'],['1','6.321','2','3'],['1000000']*4):
        assert c.put(url,headers=admin,json={**body,'prices':prices}).status_code==422
    assert c.put(url,headers=admin,json=body).status_code==200
    assert c.put(url,headers=admin,json=body).status_code==409
    assert c.get(public).json()['data']['prices']==['21.50','18.00','12.01','5.00']
    assert c.put(url,headers=admin,json={'version':1,'prices':['12']*4}).status_code==200
    stamp=datetime(2026,12,20,16)
    assert c.get(public).json()['data']['prices']==[]
    assert c.get(url,headers=admin).json()['data']['version']==2


def test_base_contacts_and_unconverted_lands():
    from common.db import Session
    from services.models import Land
    c=TestClient(create_app('industry'))
    url=BASE+'admin/lands'
    with Session.begin() as db:
        db.add(Land(id='old',name='地块',status='可咨询',payload={'price':'80','years':'5'}))
    assert c.get(BASE+'lands').json()['data']['total']==0
    assert c.get(BASE+'lands/old').status_code==404
    assert c.get(url+'/old',headers=admin).json()['data']['needsUpdate']
    data=dict(name='示范基地',region=sale['region'],area='27.1',operator='合作社',
              contact='李老师',phone='0832-1234567',version=1)
    assert c.post(url,headers=owner,json=data).status_code==403
    for change in ({'operator':''},{'area':'0'},{'phone':'abc'},{'contact':''}):
        assert c.post(url,headers=admin,json={**data,**change}).status_code==422
    assert c.patch(url+'/old',headers=admin,json=data).status_code==200
    row=c.get(BASE+'lands/old').json()['data']
    assert row['phone']==data['phone'] and row['area']=='27.10' and 'price' not in row
    assert c.get(BASE+'lands?q=合作社').json()['data']['total']==1


def test_seller_only_sees_own_saved_values():
    c=TestClient(create_app('purchase'))
    path=create(c)
    detail=USER+path
    assert c.get(detail,headers=owner).json()['data']['ownerGrades']==[]
    url=ADMIN+path+'/grades'
    c.patch(url,headers=admin,json=payload())
    data=c.get(detail,headers=owner).json()['data']
    assert len(data['ownerGrades'])==4
    assert data['ownerGrades'][0]=={'grade':1,'weight':'2.01','price':'1.50','amount':'3.02'}
    assert not {'enteredBy','batchSource','grades'} & data.keys()
    assert c.get(detail,headers={'X-Openid':'other'}).status_code==404
    updated=payload(2)
    updated['grades'][0]['price']='12'
    c.patch(url,headers=admin,json=updated)
    assert c.get(detail,headers=owner).json()['data']['ownerGrades'][0]['amount']=='24.12'
    assert c.patch(url,headers=owner,json=payload(3)).status_code==403


def test_imported_bases_keep_source_and_area_text_without_fake_phone():
    from common.db import Session
    from services.models import Land
    c = TestClient(create_app('industry'))
    url = BASE+'admin/lands'
    data = dict(name='基地',region=sale['region'],area='每村约1000亩',operator='',contact='',phone='',
                directory={'sequence':1,'source':'报道','illustrationId':'image'},fileIds=['image'])
    assert c.post(url, headers=admin, json=data).status_code == 422
    with Session.begin() as db:
        db.add(Land(id='import',name='基地',status='已登记',payload=data))
    item = c.get(BASE+'lands/import').json()['data']
    assert item['illustrated'] and not item['needsUpdate'] and item['area']==data['area']
    assert item['phone']==item['contact']==''
    edit = {'version':1,'area':'','directory':{},'fileIds':[],'contact':'李老师','phone':'0832-1234567'}
    updated = c.patch(url+'/import',headers=admin,json=edit).json()['data']
    assert updated['area']=='' and not updated['illustrated']
    assert updated['directory']==data['directory'] and updated['phone']==edit['phone']
    assert c.patch(url+'/import',headers=admin,json={'version':2,'phone':'123'}).status_code==422
