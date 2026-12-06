# 天冬智选部署记录

部署环境：2026-12-06，170.106.150.85，Kubernetes 1.30.12，节点 vm-0-14-ubuntu，namespace tiandong。应用镜像按 Git commit 标记，当前实际版本以 kubectl -n tiandong get deploy -o wide 和 ConfigMap APP_VERSION 为准。

## 访问地址

- API：https://www.njwjxy.cn:30443/tiandong/api
- 公开图片：https://www.njwjxy.cn:30443/tiandong-minio/public-assets/
- 七个 API 每个 2 副本，异步 Worker 1 副本。Service 仅 ClusterIP，内部 /internal/v1 路径不经过公网 Ingress。
- 复用 nginx IngressClass。tiandong-ingress-tls 复制自现有 zuoti/ingress-tls，覆盖既有域名；证书续期后需同步到本项目 namespace。

## 中间件与数据

| 资源 | 配置 | 宿主机目录 | PV |
| --- | --- | --- | --- |
| MySQL | mysql:8.4；单库 tiandong；各领域独立账号按表授权 | /data/tiandong/mysql | 5 GiB |
| Redis | redis:7-alpine；DB 0 队列，DB 1 公开缓存；AOF、noeviction | /data/tiandong/redis | 1 GiB |
| MinIO | RELEASE.2025-02-03T21-03-04Z；公开读 public-assets；文件服务专用写账号 | /data/tiandong/minio | 5 GiB |

均为本项目独立 StatefulSet 单副本，local-storage 静态 PV、Retain，绑定当前节点，无自动备份。公开缓存列表 60 秒、详情 120 秒，写后失效；缓存故障回源数据库。Redis 队列故障由 MySQL outbox 补投递。

集群 CNI 为 Flannel，未安装 NetworkPolicy 执行组件。已提交策略声明，但当前不能声称具有跨 namespace 强制网络隔离；没有修改其他项目的网络组件。

## 密钥与身份

真实凭据只保存在本地工作区“密钥”目录和本项目 Kubernetes Secret，未纳入源码。远端初始化配置在 /home/ubuntu/tiandong-deploy/private，目录权限 700、文件 600。初始化 Job 含领域授权、桶策略、文件写账号和首位超级管理员；重复运行允许策略已存在。

首位超级管理员来自当前微信开发者工具登录账号，通过真实 wx.login/code2session 验证。按用户确认方案，后续 X-Openid 只是身份声明，不存在 Token、会话和签名校验，不能抵御身份冒用。小程序内管理入口按后端角色显示，服务端也检查角色与记录归属。

AI 使用 DeepSeek 官方接口 https://api.deepseek.com，模型 deepseek-flash；实际图片以 base64 发送。任务状态在 MySQL，Celery 只传任务编号。图片公开读取策略也覆盖用户出售和诊断图片。

## 构建与更新

GitHub Actions 在 main/版本标签运行测试并发布 GHCR 镜像。部署须使用完整 commit SHA 标签。首次顺序：创建本地 PV 目录、namespace、Secret、TLS；部署中间件；运行迁移与 bootstrap/seed Job；再应用业务服务与 Ingress。

生成非密钥清单：IMAGE=<镜像> NODE_NAME=vm-0-14-ubuntu python scripts/render_k8s.py > resources.json；kubectl apply -f resources.json。初始化 Job 命令：alembic upgrade head && python -m scripts.bootstrap && python -m scripts.seed。Secret 由私密运维配置注入，不从示例文件生成真实密码。

检查：kubectl -n tiandong get deploy,sts,pods,jobs,pvc；kubectl -n tiandong rollout status deploy/tiandong-product-service；各服务 /health/live、/health/ready 仅内部访问。应用启动不执行迁移。

回滚业务镜像：各 Deployment kubectl rollout undo；Worker 使用 Recreate。迁移不自动回滚，不删除 PV/PVC，不通过重新初始化覆盖业务数据。

## 验收

后端 pytest 6 项场景测试，前端 26 项测试及 19 路由/22 模板编译检查通过。公网 HTTPS、真实微信身份交换、公开图片读取、图片上传、AI 任务成功、角色保护、出售幂等与撤回、前端首页/我的/购物车/诊断结果均完成联调。示例插画诊断返回“不确定”，证明实际识图而非模拟结果。

商品、土地、专家、资讯为可管理的初始示例；客服真实电话和微信待管理员在小程序中填写。小程序上传指开发版本，不等同于提交审核或发布上线。

## MinIO 网页管理入口（2026-12-06）

控制台地址：https://www.njwjxy.cn:30443/tiandong-minio-console/ 。新增独立 ClusterIP Service tiandong-minio-console:9001 及 HTTPS Ingress，配置 MINIO_BROWSER_REDIRECT_URL 支持子路径；S3 文件公开读取入口保持原路径。管理员账号 tdzx-root，密码仅保存在本地私密配置和 Kubernetes Secret。已验证登录返回 204、会话建立成功、桶列表返回 public-assets、前端脚本加载 200。
