import cv2 as cv
import numpy as np
import pytest
from fastapi.testclient import TestClient
from common.application import create_app
from services.diagnosis.grading import grade, measure, annotate, AIError


def test_boundaries():
    assert [grade(v, True) for v in (.99,1,1.5,1.501)] == ['3','2','2','1']
    assert grade(2, False) == '×'


def test_scale_and_measurements():
    im = np.full((600,700,3),250,np.uint8)
    with pytest.raises(AIError,match='刻度'):
        measure(im)
    cv.line(im,(50,50),(50,210),(0,0,0),2)
    for i in range(21):
        cv.line(im,(50,50+8*i),(50+(30 if i%5==0 else 18),50+8*i),(0,0,0),2)
    for i,r in enumerate([30,50,72,38]):
        cv.ellipse(im,(350,80+140*i),(168,r),0,0,360,(69,142,187),-1)
    scale, objects = measure(im)
    assert abs(scale-80)<1 and len(objects)==4
    result = annotate(im,objects,['fresh']*3+['other'])
    assert [r['grade'] for r in result]==['3','2','1','×']
    assert im[80,350,2]>180


def test_grade_history(monkeypatch):
    from services.diagnosis.worker import process
    c=TestClient(create_app('diagnosis'))
    path='/tiandong/api/diagnoses'
    h={'X-Openid':'user','Idempotency-Key':'grade-1'}
    assert c.post(path+'/grade/tasks',headers=h,json={'fileIds':['image','image']}).status_code==422
    task=c.post(path+'/grade/tasks',headers=h,json={'fileIds':['image']}).json()['data']
    assert task['kind']=='grade'
    assert c.get(path,headers=h).json()['data']['total']==0
    assert c.get(path+'/grade/tasks',headers={'X-Openid':'other'}).json()['data']['total']==0
    monkeypatch.setattr('services.diagnosis.grading.grade_photo',lambda p,o,t:dict(name='分级',resultImage='photo'))
    process.run(task['id'])
    row=c.get(path+'/grade/tasks',headers=h).json()['data']['items'][0]
    assert row['resultImage']=='photo' and row['status']=='SUCCEEDED'


def test_grade_photo_pipeline(monkeypatch):
    import httpx
    from services.diagnosis import grading
    photo = np.full((520,600,3),255,np.uint8)
    cv.line(photo,(50,50),(50,210),(0,0,0),2)
    for i in range(21):
        cv.line(photo,(50,50+8*i),(50+(30 if i%5==0 else 18),50+8*i),(0,0,0),2)
    for y in [140,350]:
        cv.ellipse(photo,(330,y),(165,48),0,0,360,(69,142,187),-1)
    saved = []
    def handle(request):
        path = request.url.path
        if path.endswith('/batch'):
            return httpx.Response(200,json={'data':[{'objectKey':'input.jpg'}]})
        if path.endswith('input.jpg'):
            return httpx.Response(200,content=grading.jpeg(photo))
        if path.endswith('/chat/completions'):
            return httpx.Response(200,json={'choices':[{'message':{'content':'{"labels":["fresh","other"]}'}}]})
        if path.endswith('/images'):
            assert request.headers['X-Openid']=='owner'
            raw=request.content
            image=cv.imdecode(np.frombuffer(raw[raw.index(bytes([255,216])):],np.uint8),1)
            assert image.shape==photo.shape
            assert np.count_nonzero(image[:,:,0]<45)>200
            saved.append(True)
            return httpx.Response(201,json={'data':{'url':'marked','fileId':'output'}})
        assert path.endswith('/references')
        return httpx.Response(200,json={})
    orig=httpx.Client
    monkeypatch.setattr(grading.settings,'ai_key','test')
    monkeypatch.setattr(grading.settings,'ai_base','https://example.test')
    monkeypatch.setattr(httpx,'Client',lambda **kw:orig(transport=httpx.MockTransport(handle),**kw))
    out=grading.grade_photo({'fileIds':['input']},'owner','task')
    assert saved and out['resultImage']=='marked'
    assert out['counts']=={'1':0,'2':1,'3':0,'×':1}
