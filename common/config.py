import os
from functools import lru_cache

class Settings:
    domain = os.getenv('DOMAIN', 'auth')
    database_url = os.getenv('DATABASE_URL', 'sqlite:///./tiandong.db')
    redis_url = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
    cache_redis_url = os.getenv('CACHE_REDIS_URL', 'redis://localhost:6379/1')
    user_url = os.getenv('USER_SERVICE_URL', 'http://tiandong-user-service:8000')
    file_url = os.getenv('FILE_SERVICE_URL', 'http://tiandong-file-service:8000')
    appid = os.getenv('WECHAT_APPID', '')
    app_secret = os.getenv('WECHAT_APPSECRET', '')
    minio_endpoint = os.getenv('MINIO_ENDPOINT', 'tiandong-minio:9000')
    minio_user = os.getenv('MINIO_ACCESS_KEY', '')
    minio_password = os.getenv('MINIO_SECRET_KEY', '')
    bucket = os.getenv('MINIO_BUCKET', 'public-assets')
    public_base = os.getenv('PUBLIC_ASSET_BASE', 'https://www.njwjxy.cn:30443/tiandong-minio/public-assets')
    trace_base = os.getenv('TRACE_BASE', 'https://www.njwjxy.cn:30443/tiandong/api/purchases/trace').rstrip('/')
    ai_base = os.getenv('AI_BASE_URL', 'https://api.deepseek.com')
    ai_model = os.getenv('AI_MODEL', 'deepseek-flash')
    ai_key = os.getenv('AI_API_KEY', '')
    ai_timeout = float(os.getenv('AI_READ_TIMEOUT', '90'))
    testing = os.getenv('TESTING', '') == '1'
    version = os.getenv('APP_VERSION', 'dev')

settings = Settings()
