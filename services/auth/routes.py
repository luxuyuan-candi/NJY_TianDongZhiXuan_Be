from fastapi import APIRouter,Body
import httpx
from common.config import settings
from common.api import require,result,internal,Problem
router=APIRouter()
@router.post('/tiandong/api/auth/login')
async def login(body:dict=Body(...)):
    code=body.get('code','');require(isinstance(code,str) and 0<len(code)<=256,'缺少微信 code')
    require(bool(settings.appid and settings.app_secret),'微信登录尚未配置',503,'WECHAT_NOT_CONFIGURED')
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r=await client.get('https://api.weixin.qq.com/sns/jscode2session',params={'appid':settings.appid,'secret':settings.app_secret,'js_code':code,'grant_type':'authorization_code'})
            value=r.json()
    except (httpx.HTTPError,ValueError): raise Problem('微信身份服务暂不可用',503,'WECHAT_UNAVAILABLE')
    require(bool(value.get('openid')),'微信身份获取失败，请重试',400,'WECHAT_LOGIN_FAILED')
    user=await internal(settings.user_url,'POST','/internal/v1/users/ensure',{'openid':value['openid']})
    return result({'openid':value['openid'],'user':user})
