import json,os
N='tiandong';IMAGE=os.environ.get('IMAGE','ghcr.io/luxuyuan-candi/njy-tiandongzhixuan-be:REPLACE_WITH_COMMIT');NODE=os.environ.get('NODE_NAME','REPLACE_WITH_NODE');ROOT=os.environ.get('DATA_ROOT','/data/tiandong')
resources=[]
def add(kind,name,spec=None,**kwargs):
    r={'apiVersion':'apps/v1' if kind in ['Deployment','StatefulSet'] else 'networking.k8s.io/v1' if kind in ['Ingress','NetworkPolicy'] else 'batch/v1' if kind=='Job' else 'v1','kind':kind,'metadata':{'name':name,**({} if kind in ['Namespace','PersistentVolume'] else {'namespace':N})}}
    if spec is not None:r['spec']=spec
    r.update(kwargs);resources.append(r);return r
add('Namespace',N)
add('ConfigMap','tiandong-app-config',data={'USER_SERVICE_URL':'http://tiandong-user-service:8000','FILE_SERVICE_URL':'http://tiandong-file-service:8000','WECHAT_APPID':'wx4eb96faa6d110e4c','MINIO_ENDPOINT':'tiandong-minio:9000','MINIO_BUCKET':'public-assets','PUBLIC_ASSET_BASE':'https://www.njwjxy.cn:30443/tiandong-minio/public-assets','AI_BASE_URL':'https://api.deepseek.com','AI_MODEL':'deepseek-flash','APP_VERSION':IMAGE.rsplit(':',1)[-1]})
def secret_env(name,key,secret):return {'name':name,'valueFrom':{'secretKeyRef':{'name':secret,'key':key}}}
def svc(name,port):add('Service',name,{'selector':{'app':name},'ports':[{'name':'http' if port==8000 else 'tcp','port':port,'targetPort':port}]})
for domain in ['auth','user','product','purchase','industry','diagnosis','file','worker']:
    name='tiandong-'+('diagnosis-worker' if domain=='worker' else domain+'-service');actual='diagnosis' if domain=='worker' else domain
    env=[{'name':'DOMAIN','value':actual},secret_env('DATABASE_URL','DATABASE_URL','tiandong-'+actual+'-db-secret')]
    if actual in ['product','industry']:env+=[secret_env('CACHE_REDIS_URL','CACHE_REDIS_URL','tiandong-redis-secret')]
    if actual=='diagnosis':env+=[secret_env('REDIS_URL','REDIS_URL','tiandong-redis-secret')]
    if domain=='auth':env+=[secret_env('WECHAT_APPSECRET','WECHAT_APPSECRET','tiandong-wechat-secret')]
    if domain=='file':env+=[secret_env('MINIO_ACCESS_KEY','MINIO_ACCESS_KEY','tiandong-file-secret'),secret_env('MINIO_SECRET_KEY','MINIO_SECRET_KEY','tiandong-file-secret')]
    if domain=='worker':env+=[secret_env('AI_API_KEY','AI_API_KEY','tiandong-ai-secret')]
    command=['celery','-A','services.diagnosis.worker:celery_app','worker','--loglevel=INFO','--concurrency=1'] if domain=='worker' else ['uvicorn','services.'+domain+'.main:app','--host','0.0.0.0','--port','8000','--no-access-log']
    container={'name':'app','image':IMAGE,'imagePullPolicy':'IfNotPresent','command':command,'env':env,'envFrom':[{'configMapRef':{'name':'tiandong-app-config'}}],'resources':{'requests':{'cpu':'20m','memory':'64Mi'},'limits':{'cpu':'500m','memory':'384Mi' if domain=='worker' else '256Mi'}},'securityContext':{'allowPrivilegeEscalation':False}}
    if domain!='worker':
        container.update({'ports':[{'containerPort':8000}],'startupProbe':{'httpGet':{'path':'/health/live','port':8000},'periodSeconds':5,'failureThreshold':24},'readinessProbe':{'httpGet':{'path':'/health/ready','port':8000},'periodSeconds':10},'livenessProbe':{'httpGet':{'path':'/health/live','port':8000},'periodSeconds':10,'failureThreshold':5}})
        svc(name,8000)
    add('Deployment',name,{'replicas':1 if domain=='worker' else 2,'selector':{'matchLabels':{'app':name}},'strategy':{'type':'Recreate'} if domain=='worker' else {'type':'RollingUpdate','rollingUpdate':{'maxUnavailable':0,'maxSurge':1}},'template':{'metadata':{'labels':{'app':name,'project':N,'domain':actual}},'spec':{'terminationGracePeriodSeconds':150 if domain=='worker' else 30,'containers':[container]}}})
for kind,size,image,port,args,env,extra in [
 ('mysql','5Gi','mysql:8.4',3306,['--character-set-server=utf8mb4','--collation-server=utf8mb4_bin','--max-connections=120','--innodb-buffer-pool-size=134217728','--mysqlx=OFF'],[{'name':'MYSQL_DATABASE','value':N},secret_env('MYSQL_ROOT_PASSWORD','MYSQL_ROOT_PASSWORD','tiandong-mysql-secret')],{}),
 ('redis','1Gi','redis:7-alpine',6379,[],[secret_env('REDIS_PASSWORD','REDIS_PASSWORD','tiandong-redis-secret')],{'command':['sh','-c','exec redis-server --appendonly yes --maxmemory 128mb --maxmemory-policy noeviction --requirepass "$REDIS_PASSWORD"']}),
 ('minio','5Gi','minio/minio:RELEASE.2025-02-03T21-03-04Z',9000,['server','/data','--console-address',':9001'],[{'name':'MINIO_ROOT_USER','value':'tdzx-root'},secret_env('MINIO_ROOT_PASSWORD','MINIO_ROOT_PASSWORD','tiandong-minio-secret')],{})]:
    name='tiandong-'+kind
    affinity={'required':{'nodeSelectorTerms':[{'matchExpressions':[{'key':'kubernetes.io/hostname','operator':'In','values':[NODE]}]}]}}
    add('PersistentVolume',name+'-pv',{'capacity':{'storage':size},'accessModes':['ReadWriteOnce'],'persistentVolumeReclaimPolicy':'Retain','storageClassName':'local-storage','local':{'path':ROOT+'/'+kind},'nodeAffinity':affinity})
    svc(name,port)
    if kind=='minio':
        svc('tiandong-minio-console',9001)
        resources[-1]['spec']['selector']={'app':name}
        env+=[{'name':'MINIO_BROWSER_REDIRECT_URL','value':'https://www.njwjxy.cn:30443/tiandong-minio-console/'}]
    mount='/var/lib/mysql' if kind=='mysql' else '/data'
    container={'name':kind,'image':image,'imagePullPolicy':'IfNotPresent','ports':[{'containerPort':port}],'env':env,'volumeMounts':[{'name':'data','mountPath':mount}],'resources':{'requests':{'cpu':'50m','memory':'256Mi' if kind=='mysql' else '64Mi'},'limits':{'cpu':'1','memory':'768Mi' if kind=='mysql' else '384Mi'}},'readinessProbe':{'tcpSocket':{'port':port},'periodSeconds':10},**extra}
    if args:container['args']=args
    add('StatefulSet',name,{'serviceName':name,'replicas':1,'selector':{'matchLabels':{'app':name}},'template':{'metadata':{'labels':{'app':name,'project':N,'domain':kind}},'spec':{'containers':[container]}},'volumeClaimTemplates':[{'metadata':{'name':'data'},'spec':{'accessModes':['ReadWriteOnce'],'storageClassName':'local-storage','volumeName':name+'-pv','resources':{'requests':{'storage':size}}}}]})
paths=[]
for domain,prefixes in {'auth':['auth'],'user':['users','admin/users'],'product':['orders','products','categories','admin/products','admin/categories'],'purchase':['purchases','admin/purchases'],'industry':['lands','articles','experts','customer-service','admin/lands','admin/articles','admin/experts','admin/customer-service'],'diagnosis':['diagnoses'],'file':['files']}.items():
    for prefix in prefixes:paths.append({'path':'/tiandong/api/'+prefix,'pathType':'Prefix','backend':{'service':{'name':'tiandong-'+domain+'-service','port':{'number':8000}}}})
base={'ingressClassName':'nginx','tls':[{'hosts':['www.njwjxy.cn'],'secretName':'tiandong-ingress-tls'}]}
r=add('Ingress','tiandong-api-ingress',{**base,'rules':[{'host':'www.njwjxy.cn','http':{'paths':paths}}]});r['metadata']['annotations']={'nginx.ingress.kubernetes.io/proxy-body-size':'12m','nginx.ingress.kubernetes.io/proxy-read-timeout':'30'}
r=add('Ingress','tiandong-assets-ingress',{**base,'rules':[{'host':'www.njwjxy.cn','http':{'paths':[{'path':'/tiandong-minio/public-assets(/|$)(.*)','pathType':'ImplementationSpecific','backend':{'service':{'name':'tiandong-minio','port':{'number':9000}}}}]}}]});r['metadata']['annotations']={'nginx.ingress.kubernetes.io/use-regex':'true','nginx.ingress.kubernetes.io/rewrite-target':'/public-assets/$2'}
r=add('Ingress','tiandong-minio-console-ingress',{**base,'rules':[{'host':'www.njwjxy.cn','http':{'paths':[{'path':'/tiandong-minio-console(/|$)(.*)','pathType':'ImplementationSpecific','backend':{'service':{'name':'tiandong-minio-console','port':{'number':9001}}}}]}}]});r['metadata']['annotations']={'nginx.ingress.kubernetes.io/use-regex':'true','nginx.ingress.kubernetes.io/rewrite-target':'/$2','nginx.ingress.kubernetes.io/proxy-body-size':'100m','nginx.ingress.kubernetes.io/proxy-read-timeout':'300','nginx.ingress.kubernetes.io/proxy-send-timeout':'300'}
add('NetworkPolicy','tiandong-internal-boundary',{'podSelector':{},'policyTypes':['Ingress'],'ingress':[{'from':[{'podSelector':{}},{'namespaceSelector':{'matchLabels':{'kubernetes.io/metadata.name':'ingress-nginx'}}}]}]})
print(json.dumps({'apiVersion':'v1','kind':'List','items':resources},ensure_ascii=False,indent=2))
