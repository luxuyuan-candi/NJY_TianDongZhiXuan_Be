import asyncio,json,hashlib,logging
from redis import Redis
from common.config import settings
client=Redis.from_url(settings.cache_redis_url,socket_connect_timeout=0.2,socket_timeout=0.2,decode_responses=True)

def key(kind,parts):return 'tdzx:public:'+kind+':'+hashlib.sha256(json.dumps(parts,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
def _read(k):
    if settings.testing:return None
    try:
        value=client.get(k)
        return json.loads(value) if value else None
    except Exception:return None
def _write(k,value,ttl):
    if settings.testing:return
    try:client.setex(k,ttl,json.dumps(value,ensure_ascii=False))
    except Exception:pass
def _clear(kind):
    if settings.testing:return
    try:
        for k in client.scan_iter(match='tdzx:public:'+kind+':*',count=100):client.delete(k)
    except Exception:logging.warning('public_cache_invalidation_failed')
async def read(k):return await asyncio.to_thread(_read,k)
async def write(k,value,ttl):await asyncio.to_thread(_write,k,value,ttl)
async def clear(kind):await asyncio.to_thread(_clear,kind)
