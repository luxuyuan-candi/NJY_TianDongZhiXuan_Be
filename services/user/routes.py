from fastapi import APIRouter,Request,Body
from sqlalchemy import select,update
from common.db import Session
from common.api import actor,require,result,user_json,uid,Problem,resolve_files
from services.models import User,RoleGuard,RoleEvent
import re

router=APIRouter()
P='/tiandong/api'

@router.post('/internal/v1/users/ensure')
def ensure(body:dict=Body(...)):
    openid=body.get('openid','');require(bool(openid) and len(openid)<=128,'OpenID 无效')
    with Session.begin() as db:
        u=db.get(User,openid)
        if not u:
            u=User(id=openid);db.add(u);db.flush()
        return result(user_json(u))

@router.get('/internal/v1/users/{openid}')
def internal_user(openid:str):
    with Session() as db:
        u=db.get(User,openid);require(u is not None,'用户不存在',404,'USER_NOT_FOUND');return result(user_json(u))

@router.get(P+'/users/me')
async def me(request:Request): return result(await actor(request))

@router.patch(P+'/users/me')
async def profile(request:Request,body:dict=Body(...)):
    a=await actor(request)
    require(not any(k in body for k in ['role','id','openid']),'不能通过个人资料修改身份或角色')
    phone=str(body.get('phone',a['phone'])).strip()
    require(not phone or bool(re.fullmatch(r'1\d{10}',phone)),'手机号格式错误')
    avatar=a['avatar']
    if body.get('avatarFileId'): avatar=(await resolve_files([body['avatarFileId']]))[0]['url']
    name=str(body.get('name',a['name'])).strip();require(len(name)<=30,'昵称最多 30 字')
    with Session.begin() as db:
        u=db.get(User,a['id']);u.name=name;u.phone=phone;u.avatar=avatar;u.version+=1;db.flush();return result(user_json(u))

@router.get(P+'/admin/users')
async def users(request:Request,page:int=1,pageSize:int=20,q:str=''):
    await actor(request,'super');page=max(page,1);pageSize=min(max(pageSize,1),100)
    with Session() as db:
        rows=db.scalars(select(User).order_by(User.created_at.desc())).all()
        rows=[u for u in rows if not q or q in u.name or q in u.id or q in u.phone]
        return result({'items':[user_json(u) for u in rows[(page-1)*pageSize:page*pageSize]],'page':page,'pageSize':pageSize,'total':len(rows)})

@router.patch(P+'/admin/users/{openid}/role')
async def role(openid:str,request:Request,body:dict=Body(...)):
    a=await actor(request,'super');value=body.get('role');require(value in ['普通用户','管理员','超级管理员'],'角色无效')
    with Session.begin() as db:
        db.execute(update(RoleGuard).where(RoleGuard.id==1).values(version=RoleGuard.version+1))
        current=db.get(User,a['id']);require(current.role=='超级管理员','无权修改角色',403)
        u=db.get(User,openid);require(u is not None,'用户不存在',404)
        if u.role=='超级管理员' and value!='超级管理员':
            admins=db.scalars(select(User).where(User.role=='超级管理员')).all();require(len(admins)>1,'不能降级最后一位超级管理员',409,'LAST_SUPER_ADMIN')
        db.add(RoleEvent(id=uid(),actor=a['id'],target=openid,before_role=u.role,after_role=value));u.role=value;u.version+=1;db.flush();return result(user_json(u))
