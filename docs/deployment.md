# 天冬智选部署与运维（1.0.18）

1.0.18 · 2026-12-26 已部署收购服务 ae9da2e，2 个副本就绪，8 个已有追溯链接均返回 200，逐项校验斤数通过。前端 0e69ccc 已上传微信开发版 1.0.18，未提审，未真机核验。

先更新收购服务以切换追溯网页，再上传小程序。无需数据库变更。核对旧二维码、历史订单、已有购物车和每日价格的重量翻倍、单价减半、金额不变。回退时恢复客户端与收购镜像即可。

初始环境记录为 2026-12-06，170.106.150.85，Kubernetes 1.30.12，节点 vm-0-14-ubuntu，namespace tiandong。应用镜像按 Git commit 标记，当前实际版本以 kubectl -n tiandong get deploy -o wide 中的各容器镜像及 Pod imageID 为准。

## 1.0.17 · 基地目录

2026-12-26 已部署产业服务 8195fb1，两个副本就绪，数据库版本保持 0004。已覆盖原有两条基地资料，公开列表共 17 条，逐条核对字段并抽查 4 条详情，4 张共用示意图均可访问。已清理指定账号的 3 条测试出售记录、12 个关联批号及 3 张独占图片，旧图链接均返回 404，其他账号的 3 条记录保留。前端 96a15f8 已上传微信开发版 1.0.17，未提审。

仅滚动更新产业服务，数据库沿用 0004。核对清单条数、原始面积说明与图片引用后再切换，清除 planting-bases 目录缓存，复查公开列表和详情。回退至旧客户端可能重复显示面积单位，旧产业服务无法编辑缺少联系方式的记录。

## 1.0.16 · 每日价格与收购编号、种植基地、出售人查价

1. 备份数据库和当前镜像，尤其是旧地块原始资料。迁移账号执行 alembic upgrade 0004。仅对 td_purchase 授予 purchase_daily_sequences、purchase_daily_prices 两表的 SELECT、INSERT、UPDATE 权限。全新初始化按 bootstrap.py 执行。不得重置或清空计数表。
2. 更新收购和产业服务，复用 purchases、admin/purchases、lands 和 admin/lands 的 Ingress 前缀。验证参考价读写和权限、首次分级跨日编号、原二维码、个人详情隔离及基地电话公开范围。公开端只读已登记基地。管理员须核实旧地块资料、补齐字段并确认联系人同意公开后保存。
3. 后端就绪后再更新小程序。回退时保留新表和批次，旧服务不能解析新码，旧土地页也不兼容新基地资料。优先修复并前滚。

2026-12-25　[前端 15f5ec1](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Fe/commit/15f5ec19b7614b8f08b2fd5b2ebb8db1d308ecf6) 已上传微信开发版 1.0.16（1,882,280 字节）。[后端 ba73f57](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/commit/ba73f57074f2e35cf7509c048fa37fc544c3a7ed) [构建通过](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/actions/runs/51770985074)，收购与产业服务各 2/2 就绪，探针正常。MySQL 已迁移至 0004。开发版上传回执不代表审核或正式发布，未做微信真机验收。

服务器 /var/backups/tiandong 中保存迁移前的数据库和两个 Deployment 配置，前缀为 pre-purchase-0004-20261225T103223Z。已验证压缩、21 张表的建表语句、导出结束标记和 SHA-256，未进行整库还原演练。迁移 Job tiandong-purchase-0004-ba73f57 已完成。新增两表授权仅限 SELECT、INSERT 和 UPDATE。迁移前后均有 16 个批号及 2 条原地块。

在收购服务独立进程中用模拟角色及真实 MySQL 回滚事务验证了价格新增与更新、连续两单及各四级批号、出售人明细，确认测试数据未保留。公网核对当日价格与管理端一致，抽测 4 个旧二维码均可解码、匿名查看，未展示单价。核验时当日价格未配置，两条旧地块待补全，公开列表为空。

## 1.0.15 批次追溯

2026-12-20　[前端 2bee11c](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Fe/commit/2bee11c055e5f5041f73b64128d3ee092b3f962e) 已通过微信开发者工具上传 1.0.15 开发版，包大小 1,872,067 字节，未提审或正式发布。[后端 26fb19e](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/commit/26fb19e922cad24afb027dca0ff996e38d90bd3d) 的[镜像构建](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/actions/runs/50638735767)通过。收购服务 2/2 就绪，存活和就绪探针正常，未变更数据库。线上只读检查 3 条历史收购记录的 12 个不同二维码，全部解码并匿名打开对应批次网页，核对公开字段与隐私隔离，错误标识返回 404。

仅更新收购服务，沿用数据库 0003 和现有 Ingress。镜像需包含 qrcode 8.2、Pillow 和 services/purchase/trace.html。TRACE_BASE 默认为 https://www.njwjxy.cn:30443/tiandong/api/purchases/trace，使用可信 HTTPS 固定地址。更换域名须保留旧链接。访问日志按路由模板记录，避免在工单中附带真实二维码链接。

部署后用管理端读取既有批号，下载并解码 PNG，匿名请求详情核对字段与隐私，检查错码返回 404。用测试环境验证撤回和改重。开发版需另用真机检查长按保存与微信扫码。回滚到 1.0.14 收购镜像会暂停扫码，批号及原始数据不变，恢复新版后旧码仍可使用。

## 1.0.14 小程序上传与部署核验（2026-12-20）

[前端 aafd9b8](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Fe/commit/aafd9b8aeecf62c76737b375ba5d23d773f0f3e3) 采用真实服务配置。前端 52 项和后端 43 项测试通过，微信模板编译通过。已核对 23 条小程序路由、62 项接口与 20 张业务表。宣传片分段读取返回 206。

本次核对 8 个业务部署和 3 个中间件均就绪，收购服务两个副本运行 c35b646，健康检查通过。数据库仍为 0003，没有重复迁移或滚动重启。微信开发者工具上传 1.0.14 开发版成功，包大小为 1,868,927 字节。上传回执仅存工作区，提审和发布单独核验。

## 录入人变更

[构建 50635815089](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/actions/runs/50635815089) 已通过。仅滚动更新 tiandong-purchase-service，镜像标签和 APP_VERSION 为 `sha-c35b6468f65c9160bb8642b4581707dafbb51e0a`，两个副本就绪。未执行数据库迁移。公网管理接口返回的旧分级记录 enteredBy 为空，未用最近操作人回填。部署后通过独立进程和真实 MySQL 回滚事务核对自动带出录入人、拒绝代填、修改后保留、列表与详情一致。该次后端部署未同步上传小程序，后续开发版上传记录见上节。

沿用 Alembic 0003。先更新收购服务，再使用新版小程序。检查新分级预览、首次保存、其他管理员修改后原录入人不变、旧记录不回填及个人接口隔离。若需回退，避免使用直接透传完整 source 的旧服务，防止返回内部账号摘要。

## 收购分级上线记录（2026-12-20 UTC）

旧版收购服务没有 PATCH /admin/purchases/{id}/grades，入口返回 404 和通用 Not Found，小程序显示“服务暂不可用”。核对服务路由并完成以下修复。

- [后端 7dbb05c](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/commit/7dbb05c4385c22b05862ea591bd278b0748d2954) 已通过 [GitHub Actions 构建](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/actions/runs/50634782559)。仅更新 tiandong-purchase-service 的镜像和 APP_VERSION，完整标签为 `sha-7dbb05c4385c22b05862ea591bd278b0748d2954`。两个副本就绪，健康探针正常。
- 迁移前已在服务器 /var/backups/tiandong 下备份数据库和原 Deployment，前缀为 pre-purchase-0003-20261220T140255Z。已检查 gzip、SHA-256、建表语句和导出结束标记，未做整库还原演练。
- Job `tiandong-purchase-0003-7dbb05c` 将 Alembic 从 0002 升至 0003。仅为 td_purchase 授予新表 SELECT、INSERT、UPDATE，核对主键和出售 ID 与等级的组合唯一约束。未重置业务数据或重跑种子脚本。
- 通过公网入口验证管理员列表、供货日期与状态组合查询、分级参数校验及不存在记录的业务错误。在新镜像独立进程中通过 FastAPI TestClient 和真实 MySQL 回滚事务验证已完成记录补录、四个唯一批号、旧版本冲突、改价保号及批号检索。事务回滚后核实无测试记录。未发布小程序，未验证手机端点击操作。
- 如需恢复本次升级前的服务，先核对修订 3 的镜像为 sha-c03eb76d0d8735ab5bc72f53d781d2af7d6a078d，再执行 `kubectl -n tiandong rollout undo deployment/tiandong-purchase-service --to-revision=3` 并复查就绪状态。保留新表。旧服务不支持分级保存。

## 收购分级与宣传片部署步骤

1. 先备份数据库。使用新版本初始化镜像执行 `alembic upgrade head`，确认版本 0003。执行更新后的 `python -m scripts.bootstrap` 为 td_purchase 授权新表。已有环境也可仅对已有账号授予 tiandong.purchase_grade_batches 的 SELECT、INSERT、UPDATE 权限。检查后再滚动更新 purchase 服务，沿用现有 /admin/purchases 前缀。
2. 管理员检查旧数据、四级保存、按批号回查、完成后修改、撤回拒绝和普通用户隔离。后端就绪后再上传小程序。回滚时先回退前端与服务，保留新表与批号，禁止直接降级删表。
3. 首页图片位于 assets/tiandong-home.jpg。「走进天冬」使用 [公开宣传片](https://www.njwjxy.cn:30443/tiandong-minio/public-assets/promotion/tiandong-c300b82ff889.mp4)，需保持 HTTPS 媒体地址可访问。已验证对象与提供的 MP4 逐字节相同，Range 请求返回 206。发布前用真机验证播放、拖动和重试。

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

## 1.0.13 直径估算优化

仅需更新分级 Worker 和小程序，无需数据库迁移。核验标尺拟合、整毫米读数、1–4 级和 ×、分界值与旧明细兼容性。旧标注图保持生成时的样式。用新拍摄且有卡尺记录的样品验证误差，单独记录未能校准的照片。

## 1.0.12 更新（2026-12-17）

第 4 档仅涉及分级 Worker 和小程序展示。无需数据库迁移或新增接口。先验证小程序兼容旧记录，再协调更新客户端与 diagnosis-worker。旧客户端可能漏计第 4 档，更新窗口内以标注图与新客户端为准。回滚 Worker 后保留新客户端读取已有 4 级记录的能力。

发布前使用已确认的异形、断根、正常弯曲与非鲜对照照片，核对标记、逐根原因、直径、数量和历史重开。自动化测试中的模拟分类不能替代实物验收。

## 1.0.11 更新与验收

文档核对日期为 2026-12-16。前端 c0b4dab，后端代码基线 188ad83。各 Deployment 独立升级，不能用单一镜像标签代表全部服务。

1. 核对 GHCR 镜像和实际更新组件，记录原镜像。订单要求 Alembic 0002 及 td_product 对 product_orders 的 SELECT、INSERT。保留已有业务数据与密钥。
2. 分级首次接入时先更新 diagnosis-worker，再更新 diagnosis-service。仅估径或绘图算法变化时检查 Worker 镜像。确认队列、对象存储、模型配置、健康探针和滚动更新状态。
3. 在隔离环境验证购物车提交、幂等重放、跨用户隔离、订单历史及详情。检查疾病和分级任务分流、横竖尺、失败重试、原图与标注图、逐根直径及临界值提示。
4. 前端运行 node scripts/check.js 和 node --test tests/*.test.js，后端运行 python -m pytest -q。核对 24 条路由、四项统计和五个导航选中态。分别记录开发版上传、审核及正式上线状态。

## MinIO 网页管理入口（2026-12-06）

控制台地址：https://www.njwjxy.cn:30443/tiandong-minio-console/ 。新增独立 ClusterIP Service tiandong-minio-console:9001 及 HTTPS Ingress，配置 MINIO_BROWSER_REDIRECT_URL 支持子路径；S3 文件公开读取入口保持原路径。管理凭据仅保存在本地私密配置和 Kubernetes Secret。已验证登录返回 204、会话建立成功、桶列表返回 public-assets、前端脚本加载 200。
