# 天冬智选后端

Python + FastAPI 七个独立服务，单仓库单镜像；MySQL 按服务分表，Redis + Celery 执行异步诊断，MinIO 公开读取文件。

## 本地检查

安装 Python 3.11 后使用 pip install -r requirements.lock，执行 python -m pytest -q。测试使用临时 SQLite，不连接生产数据库。

启动示例：uvicorn services.product.main:app --host 0.0.0.0 --port 8000。各服务分别设置 DOMAIN 和对应数据库账号；按 .env.example 注入配置，应用不自动加载真实密钥文件。

## 迁移和初始化

部署前通过一次性 Job 执行 alembic upgrade head，然后 python -m scripts.bootstrap、python -m scripts.seed。bootstrap 使用一次性初始化账号创建各领域数据库账号与文件服务 MinIO 子账号；业务服务不使用 root 账号。

seed 只导入可编辑的示例商品、分类、待补全的旧地块、文章和专家图文，不创建虚构微信用户，不导入模拟出售信息或诊断结果。旧地块须在基地管理核实名称、面积，补全经营主体、联系人和电话后公开。真实客服电话和微信由管理员填入。

1.0.16 功能须执行 Alembic 0004，为 td_purchase 授予 purchase_daily_sequences 和 purchase_daily_prices 表的查询、插入及更新权限，更新收购与产业服务。详见 [运维说明](docs/deployment.md)。

## API

前缀 /tiandong/api。微信 code 交给 /auth/login 换 OpenID；按已确认方案，后续请求使用 X-Openid 声明身份，不使用 Token 或登录会话。此方案不能防止 OpenID 冒用，角色与归属判断不等同于身份真实性验证。

图片经 /files/images 上传，最多 10 MiB，接受 JPG/JPEG/PNG/WebP，返回 fileId 和公开 URL。所有对象匿名读取，不开放匿名上传、删除或桶列表。

诊断创建返回 202，使用 Idempotency-Key 防重复；MySQL 保存状态和 outbox，API 进程投递到 Redis，Worker 领取并调用支持图片输入的 AI。超时或临时错误最多重试 2 次；失败手动重试创建新任务；排队和识别中不可删除。API Key 配置错误返回明确失败，不伪造结果。

## 部署

scripts/render_k8s.py 根据 IMAGE、NODE_NAME、DATA_ROOT 输出不含密钥的 Kubernetes List。MySQL、Redis、MinIO 使用各自 StatefulSet 和本地 PV；7 个 API 各 2 副本，Worker 1 副本。所有持久化与业务资源在 tiandong 项目范围内。

实际 Secret 从本地私密配置注入，不提交仓库；Docker 构建上下文排除 .env 和私钥。GitHub Actions 对 main 和版本标签自动测试构建推送 GHCR，集群部署由用户单独执行。

现有集群是 Flannel，NetworkPolicy 清单需配套策略执行能力才能强制生效；第一版不安装影响其他 namespace 的网络组件。内部接口未通过公网 Ingress 路由。MySQL 和 MinIO 不设置自动备份，持久化不等于备份。

详细架构位于工作区“设计/设计文档/天冬智选后端架构设计文档.md”。部署结果与环境参数另见 docs/deployment.md。

## 1.0.11 功能与文档

首页、客服、智能辨别、购物车、我的构成五项导航。中央辨别按钮上浮并区分选中态。购物车提交选中项生成只读订单快照，支持历史与详情，线下处理。我的提供订单、出售、诊断、辨别四个统计入口。病虫智诊与鲜天冬分级共用异步任务系统，分别保存历史。分级按 2 厘米尺校准，返回标注图、等级数量和逐根直径，临界值建议实测。

每次功能变更同步维护工作区“设计/设计文档/README.md”所列相关文档，并检查代码与文档一致性。

[架构](docs/architecture.md) · [API](docs/api.md) · [数据库](docs/database.md) · [部署](docs/deployment.md)

[设计文档索引与版本记录](docs/README.md)
