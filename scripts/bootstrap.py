import os,json,io
from sqlalchemy import text,select
from common.db import engine,Session
from services.models import RoleGuard
from minio import Minio

TABLES={
 'auth':[],
 'user':['users','user_role_changes','user_role_guard'],
 'product':['product_categories','products','product_specs'],
 'purchase':['purchase_intents','purchase_status_events','purchase_idempotency','purchase_grade_batches','purchase_daily_sequences','purchase_daily_prices'],
 'industry':['lands','articles','experts','customer_service_settings'],
 'diagnosis':['diagnosis_tasks','diagnosis_outbox','diagnosis_attempts'],
 'file':['files','file_references']}
passwords=json.loads(os.environ['DOMAIN_PASSWORDS'])
with engine.begin() as c:
    for domain,tables in TABLES.items():
        user='td_'+domain
        c.execute(text('CREATE USER IF NOT EXISTS '+user+"@'%' IDENTIFIED BY :p"),{'p':passwords[domain]})
        c.execute(text('ALTER USER '+user+"@'%' IDENTIFIED BY :p"),{'p':passwords[domain]})
        for table in tables:c.execute(text('GRANT SELECT,INSERT,UPDATE,DELETE ON tiandong.'+table+' TO '+user+"@'%'"))
    c.execute(text("GRANT SELECT,INSERT ON tiandong.product_orders TO td_product@'%'"))
with Session.begin() as db:
    if not db.get(RoleGuard,1):db.add(RoleGuard(id=1))
client=Minio(os.environ['MINIO_ENDPOINT'],access_key=os.environ['MINIO_ACCESS_KEY'],secret_key=os.environ['MINIO_SECRET_KEY'],secure=False)
if not client.bucket_exists('public-assets'):client.make_bucket('public-assets')
client.set_bucket_policy('public-assets',json.dumps({'Version':'2012-10-17','Statement':[{'Effect':'Allow','Principal':{'AWS':['*']},'Action':['s3:GetObject'],'Resource':['arn:aws:s3:::public-assets/*']}]}))
print('Schema accounts, role guard and public bucket initialized.')

from minio import MinioAdmin
from minio.credentials import StaticProvider
admin=MinioAdmin(endpoint=os.environ['MINIO_ENDPOINT'],credentials=StaticProvider(os.environ['MINIO_ACCESS_KEY'],os.environ['MINIO_SECRET_KEY']),secure=False)
admin.user_add('tdzx-files',os.environ['MINIO_WRITE_SECRET'])
admin.policy_add('tiandong-files',policy={'Version':'2012-10-17','Statement':[{'Effect':'Allow','Action':['s3:GetObject','s3:PutObject','s3:DeleteObject'],'Resource':['arn:aws:s3:::public-assets/*']},{'Effect':'Allow','Action':['s3:ListBucket','s3:GetBucketLocation'],'Resource':['arn:aws:s3:::public-assets']}]})
from minio.error import MinioAdminException
try:
    admin.attach_policy(['tiandong-files'],user='tdzx-files')
except MinioAdminException as exc:
    if 'XMinioAdminPolicyChangeAlreadyApplied' not in str(exc):raise
print('File service storage account initialized.')

from services.models import User
openid=os.getenv('SUPER_ADMIN_OPENID','')
if openid:
    with Session.begin() as db:
        user=db.get(User,openid)
        if not user:user=User(id=openid);db.add(user)
        user.role='超级管理员'
    print('Designated real WeChat identity initialized as first super administrator.')

