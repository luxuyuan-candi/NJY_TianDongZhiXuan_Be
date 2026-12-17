import cv2 as cv
import numpy as np
import pytest
from fastapi.testclient import TestClient
from common.application import create_app
from services.diagnosis.grading import grade, measure, annotate, AIError


def test_boundaries():
    assert [grade(v, True) for v in (.99,1,1.5,1.501)] == ['3','2','2','1']
    assert grade(2, False) == '×'
    assert grade(2, False, defect=True) == '×'
    for cm in (.7, 1, 1.5, 2):
        assert grade(cm, True, defect=True) == '4'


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
    # Check the red badge at the actual measured centre, not the ellipse
    # centre, which may now be covered by the adjacent diameter label.
    for row in result:
        x,y=row['x'],row['y']
        badge=im[y-10:y+10,x-10:x+10]
        assert np.count_nonzero((badge[:,:,2]>180)&(badge[:,:,0]<50))>80
    assert np.count_nonzero(np.all(im==[46,65,23],axis=2))>200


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
    details = [dict(grade='4', defect='broken', diameterCm=1.8, x=80, y=90)]
    monkeypatch.setattr('services.diagnosis.grading.grade_photo',lambda p,o,t:dict(
        name='分级',resultImage='photo', measurements=details, counts={'4':1}))
    process.run(task['id'])
    row=c.get(path+'/grade/tasks',headers=h).json()['data']['items'][0]
    assert row['resultImage']=='photo' and row['status']=='SUCCEEDED'
    assert row['counts']['4']==1
    assert c.get(path+'/'+task['id'],headers=h).json()['data']['measurements']==details


@pytest.mark.parametrize('label,mark', [('fresh','2'),('irregular','4'),('broken','4'),('both','4')])
def test_grade_photo_pipeline(monkeypatch, label, mark):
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
            import json
            content = json.loads(request.content)['messages'][0]['content']
            assert len(content)==3
            assert '正常弯曲' in content[0]['text'] and 'broken' in content[0]['text']
            labels = [label,'other']
            if '独立复核' in content[0]['text'] and label == 'fresh':
                labels = ['other']
            return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'labels':labels})}}]})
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
    assert out['counts']=={'1':0,'2':int(mark=='2'),'3':0,'4':int(mark=='4'),'×':1}
    root, other = out['measurements']
    assert root['grade']==mark and 1 < root['diameterCm'] < 1.5
    assert root.get('defect') == (label if mark=='4' else None)
    assert other['diameterCm'] is None and 'defect' not in other


def test_faint_rotated_ruler_and_missing_ticks():
    from services.diagnosis.grading import ruler
    def make(missing):
        gray=np.full((500,600),162,np.uint8)
        cv.rectangle(gray,(10,10),(580,480),30,3)
        cv.line(gray,(150,150),(350,150),138,2)
        for i in range(21):
            if i not in missing:
                cv.line(gray,(150+i*10,150),(150+i*10,150+(40 if i%5==0 else 24)),110,2)
        return cv.warpAffine(gray,cv.getRotationMatrix2D((300,250),6,1),(600,500),borderValue=162)
    for missing in [[],[2],[2,13]]:
        assert ruler(make(missing))[0] == pytest.approx(100,abs=1)
    for missing in [[0],[10],[3,4],[1,3,7]]:
        with pytest.raises(AIError):
            ruler(make(missing))


@pytest.mark.parametrize('first,second,expected',[
    ('other','other','other'),('other','fresh',None),('other','unsure',None),
    ('irregular','irregular','irregular'), ('broken','broken','broken'), ('both','both','both'),
    ('broken','fresh',None), ('irregular','other',None), ('other','broken',None),
    ('broken','unsure',None), ('irregular','broken',None),
    ('unsure','fresh','fresh'),('unsure','other',None)])
def test_review(monkeypatch,first,second,expected):
    from services.diagnosis import grading
    image=np.full((100,100,3),255,np.uint8)
    def fake(client,overview,img,objects,review):
        assert len(objects)==(1 if review else 2)
        return [second] if review else ['fresh',first]
    monkeypatch.setattr(grading,'predict',fake)
    if expected:
        assert grading.classify(None,image,[{},{}])==['fresh',expected]
    else:
        with pytest.raises(AIError) as err:
            grading.classify(None,image,[{},{}])
        assert err.value.code=='UNCLEAR'


def test_detail_preserves_texture():
    from services.diagnosis.grading import detail_sheet
    image=np.full((1200,360,3),160,np.uint8)
    obj={'box':(40,40,272,1118)}
    sheet=detail_sheet(image,[obj],False)
    assert sheet.shape[1]>=896 and sheet.shape[0]>240


def test_ambiguous_scale_rejected():
    from services.diagnosis.grading import ruler
    gray = np.full((500,600),180,np.uint8)
    for y,color in [(50,15),(300,155)]:
        cv.line(gray,(100,y),(300,y),color,2)
        for i in range(21):
            cv.line(gray,(100+10*i,y),(100+10*i,y+(35 if i%5==0 else 20)),color,2)
    with pytest.raises(AIError) as error:
        ruler(gray)
    assert error.value.code=='RULER'


def test_detached_ticks_and_shadow_separation():
    im=np.full((600,800,3),180,np.uint8)
    for i in range(21):
        cv.line(im,(70+12*i,35),(70+12*i,35+(46 if i%5==0 else 28)),(80,80,80),3)
    cv.rectangle(im,(220,265),(580,340),(55,55,55),-1)
    for y in (210,390):
        cv.ellipse(im,(400,y),(260,80),0,0,360,(55,115,170),-1)
    for image in (im,cv.rotate(im,0)):
        scale,objs=measure(image)
        assert scale==pytest.approx(120,abs=1)
        assert len(objs)==2
        assert all(1.25<o['cm']<1.4 for o in objs)


def test_touching_parallel_roots():
    from services.diagnosis.grading import separate
    gray=np.full((500,800),170,np.uint8)
    mask=np.zeros_like(gray)
    for y in (165,301):
        cv.ellipse(mask,(400,y),(300,80),0,0,360,255,-1)
    gray[mask>0]=110
    cv.line(gray,(70,233),(730,233),35,12)
    contour=cv.findContours(mask,0,2)[0][0]
    assert len(separate(contour,gray,120))==2


def test_forked_and_truncated_contours_keep_one_badge_each():
    image = np.full((710, 900, 3), 240, np.uint8)
    cv.line(image, (50, 50), (50, 210), (0, 0, 0), 2)
    for i in range(21):
        cv.line(image, (50, 50+8*i), (50+(30 if i%5==0 else 18), 50+8*i), (0, 0, 0), 2)
    color = (69, 142, 187)
    # One continuous fork, one wide truncated root and one intact curved root.
    cv.line(image, (220, 140), (490, 140), color, 90)
    for tip in [(710, 65), (710, 215)]:
        cv.line(image, (475, 140), tip, color, 65)
    cv.ellipse(image, (460, 380), (235, 76), 0, 0, 360, color, -1)
    image[290:465, 530:] = 240
    cv.ellipse(image, (480, 510), (210, 112), 0, 20, 160, color, 50)
    scale, objects = measure(image)
    assert len(objects) == 3 and scale == pytest.approx(80, abs=1)
    assert objects[1]['cm'] > 1.5
    rows = annotate(image, objects, ['irregular', 'broken', 'fresh'])
    assert [r['grade'] for r in rows] == ['4', '4', '3']
    assert [r['diameterCm'] for r in rows] == [round(o['cm'], 3) for o in objects]
    assert [r.get('defect') for r in rows] == ['irregular', 'broken', None]


def test_display_rounds_once_and_keeps_unrounded_grades():
    from services.diagnosis.grading import diameter_label
    image = np.full((820, 520, 3), 255, np.uint8)
    objects = [dict(cm=v, center=(240, 60+100*i))
               for i,v in enumerate([.9499, .95, 1, 1.25, 1.5, 1.5001, 1.54, 2])]
    rows = annotate(image, objects, ['fresh']*6+['broken','other'])
    assert [r['grade'] for r in rows] == ['3','3','2','2','2','1','4','×']
    assert [diameter_label(r) for r in rows[:-1]] == [
        '0.9 cm','<1.0 cm','1.0 cm','1.3 cm','1.5 cm','>1.5 cm','1.5 cm']
    assert rows[-1]['diameterCm'] is None and 'diameterMm' not in rows[-1]


def test_ruler_fit_uses_interior_ticks():
    from services.diagnosis.grading import tick_scale
    indices = np.delete(np.arange(21), [2, 16])
    centers = 6.4 * indices + 2
    centers[0] -= 1
    centers[-1] += 1
    assert abs(tick_scale(indices, centers) - 64) < .35


@pytest.mark.parametrize('scale,blur', [(50,1.2),(70,2),(105,1.5)])
def test_diameter_on_known_width_with_coloured_fringe(scale, blur):
    from services.diagnosis.grading import root_diameter
    for mm in (8,12,17):
        r = round(mm * scale / 20)
        photo = np.full((2*r+60, 8*scale, 3), 220, np.uint8)
        cv.ellipse(photo, (4*scale, r+30), (3*scale, r), 0, 0, 360, (69,142,187), -1)
        photo = cv.GaussianBlur(photo, (0,0), blur)
        rough = np.uint8(photo[:,:,2].astype(float) - photo[:,:,0] > 32) * 255
        rough = cv.dilate(rough, np.ones((7,7),np.uint8))
        width, _ = root_diameter(np.pad(rough, 1), photo, scale)
        assert abs(width - (2*r+1)) * 10 / scale <= 1
