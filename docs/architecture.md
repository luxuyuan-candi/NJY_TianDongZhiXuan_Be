# 天冬智选后端架构设计文档

版本：V1.0 第一版  
更新日期：2026-12-06

## 1. 设计依据与业务范围

产品需求以《天冬智选产品功能文档.md》为准，架构组织参考同目录的《backend-architecture-design.md》。参考项目中的技术选型、域名、密钥、服务拆分和数据库配置均不自动视为本项目决策。

本文包含架构设计与 2026-12-06 实施记录；原设计条目与实际实现差异见第 16 节。交互中明确的业务、身份、公开读取和部署方案均保留；工程规则由本版补全。版本、节点、磁盘目录、容量、证书实际来源和 AI 厂商等环境参数见第 15 节。

后端承载微信身份与用户资料、角色管理、商品及分类、收购登记、土地、资讯、专家、客服配置、文件存储，以及病虫智诊和个人诊断记录。

管理功能位于微信小程序内。用户角色为普通用户、管理员、超级管理员，不细分管理员的业务权限。业务查询按请求中提供的 OpenID 对应角色及数据归属过滤；因采用第 6 节的免会话校验方案，无法保证请求者确为该 OpenID 本人。

购物车保存在用户当前设备；后端提供最新商品、规格、价格和库存供前端校验。用户提交后由商品服务保存订单，支持查询本人历史订单。不包含支付、物流跟踪、确认收货及售后服务。

首页宣传图片、视频及公司简介为静态内容，不提供后台编辑入口。具体 AI 服务在开发时确定。

## 2. 已确认的部署环境

| 项目 | 决策 |
| --- | --- |
| 部署平台 | 已有 Kubernetes 集群 |
| 项目 Namespace | `tiandong` |
| 后端语言 | Python |
| Web 框架 | FastAPI |
| 应用架构 | 微服务，各业务服务独立部署 |

项目工作负载部署到独立的 `tiandong` namespace。MySQL、Redis 和 MinIO 均在该 namespace 中新建本项目独立实例，不与其他项目共用实例。复用集群已有的 Ingress Controller，并在 `tiandong` 中创建本项目的 Ingress 和 TLS 证书 Secret，按第 5 节配置路由。

## 3. 微服务划分

第一版包含以下 7 个服务，各服务独立部署：

| 服务 | 代码标识 | 职责 |
| --- | --- | --- |
| 认证服务 | `auth-service` | 自动获取微信 OpenID，不签发访问凭证或维护登录会话 |
| 用户服务 | `user-service` | 用户资料、角色管理 |
| 商品服务 | `product-service` | 商品分类、规格、价格、库存 |
| 收购服务 | `purchase-service` | 出售登记、修改撤回、收购进度 |
| 产业内容服务 | `industry-service` | 土地、资讯、专家、客服配置 |
| 智诊服务 | `diagnosis-service` | AI 调用、诊断结果及历史记录 |
| 文件服务 | `file-service` | 文件上传、存储、公开读取地址及资源引用管理 |

收购服务处理种植户向公司提交的出售意向，不承载销售订单。商品服务提供当前价格和库存，不因加入本地购物车扣减库存。

```mermaid
flowchart TD
  Mini[微信小程序] --> Ingress["已有 Ingress Controller<br/>项目 Ingress 位于 tiandong"]
  Ingress --> Auth[auth-service]
  Ingress --> User[user-service]
  Ingress --> Product[product-service]
  Ingress --> Purchase[purchase-service]
  Ingress --> Industry[industry-service]
  Ingress --> Diagnosis[diagnosis-service]
  Ingress --> File[file-service]
  Ingress --> Public[MinIO 公开对象读取]
  Auth --> WX[微信 code2Session]
  Auth --> User
  Purchase --> User
  Diagnosis --> User
  Product --> User
  Industry --> User
  File --> User
  User --> DB[("MySQL tiandong<br/>按服务分表")]
  Product --> DB
  Purchase --> DB
  Industry --> DB
  Diagnosis --> DB
  File --> DB
  Diagnosis --> Queue[(Redis 诊断队列)]
  Queue --> Worker[诊断 Worker]
  Worker --> DB
  Worker --> AI[可配置 AI 识别服务]
  File --> Storage[(MinIO public-assets)]
  Public --> Storage
```

图中数据库连线均表示访问本服务所属表；Worker 与诊断 API 属于同一领域，可访问同一组智诊表。公开对象读取直接到 MinIO，写操作经文件服务。

### 3.1 数据归属与服务间调用

各微服务维护归属于自身的数据表。需要其他服务的数据或业务操作时，通过集群内部 HTTP 接口调用归属服务，不直接读取或修改其他服务的表。共用一个 MySQL 数据库不改变服务的数据归属边界。

内部微服务通过集群内 HTTP 接口访问时不携带服务调用凭证。内部专用接口不配置公网 Ingress 路由；对外的小程序接口按提供的 OpenID 查询角色与数据归属，不执行会话校验。

内部服务使用 Kubernetes Service DNS，例如 `http://tiandong-user-service:8000/internal/v1/users/{openid}`，不绕行公网域名。只使用调用方所需字段，不返回 MinIO 写入密钥、微信会话密钥等秘密。

内部 HTTP 默认连接超时 2 秒、读取超时 5 秒；只读查询遇到暂时网络错误最多重试 1 次，写请求须具备幂等键后才能重试。用户角色查询失败时拒绝管理操作，不按缓存或客户端声明提升权限。需要多人资料时提供批量接口，避免列表每行各调用一次。

所有内部专用接口统一放在 `/internal/v1` 下，Ingress 只允许第 5 节列出的外部路径。API Service 使用 ClusterIP，不另开 NodePort。以 NetworkPolicy 限制来自 Ingress Controller 和本项目服务的访问，并限制数据库、Redis、MinIO 写入端口的来源；实际生效取决于集群 CNI 支持，部署前验证。内部免凭证不等于 Kubernetes namespace 自带网络隔离。

### 3.2 数据写入与角色规则

服务仅写入自身表，跨服务副作用通过接口和补偿流程处理，不开启跨服务共享数据库事务。共享代码只放配置、错误格式、日志、OpenID 取值与 HTTP 客户端，不放可被其他服务直接调用的领域 Repository。

用户角色以用户服务保存的 `USER`、`ADMIN`、`SUPER_ADMIN` 为准。普通用户只按声明的 OpenID 操作自己的业务记录；管理员拥有业务管理功能；仅超级管理员可以变更人员角色。普通用户资料更新不能接受角色字段。

首次超级管理员通过用户服务的一次性初始化 Job 指定 OpenID 并建立用户记录。角色变更写入审计记录；并发降级时在用户服务事务中锁定角色保护记录，再检查剩余超级管理员数量，不能仅在前端或事务外检查最后一位超级管理员。

## 4. 数据存储方案

第一版采用 MySQL、Redis 和 MinIO，不引入 MongoDB。

| 中间件 | 用途 |
| --- | --- |
| MySQL | 用户、角色、商品及规格、收购登记、土地、资讯、专家、客服配置、诊断记录等业务数据 |
| Redis | 缓存、临时状态与智诊任务队列；按当前身份方案不保存登录会话 |
| MinIO | 图片、视频等文件 |

MySQL 保存业务记录及文件引用，MinIO 保存文件内容。购物车仍保存在前端当前设备，不迁移至 MySQL 或 Redis。

MySQL、Redis 和 MinIO 各部署一个本项目独立实例，均位于 `tiandong` namespace，不与其他项目共用实例；第一版各运行 1 个副本，不构建中间件多副本高可用集群。

项目内部使用一个 MySQL 数据库，库名为 `tiandong`，按微服务职责划分数据表，不为每个服务单独创建数据库。各表归属见第 9 节；服务数据库账号按所属表授权，迁移 Job 使用单独的迁移账号。

MySQL 使用 InnoDB 和 `utf8mb4`。金额和重量使用定点数，接口按十进制字符串传输，禁止使用二进制浮点作为业务金额存储。数据库时间保存 UTC，API 返回带时区的 ISO 8601，前端按 Asia/Shanghai 展示。日期类供货时间使用 DATE，不进行时区换日。

Redis 队列与缓存使用独立逻辑 DB 和键名前缀；队列 DB 不执行缓存清理。采用 AOF 持久化与 `noeviction`，容量不足时报错，由 MySQL 投递记录补偿，不通过淘汰队列键释放空间。公开列表缓存默认 60 秒、详情 120 秒，写入提交后删除相关缓存；管理端、角色判断、出售与诊断个人记录直接读取归属服务数据，不依赖长时权限缓存。Redis 缓存故障可回源，Redis 队列故障由智诊投递补偿处理。

第一版不配置 MySQL 和 MinIO 每日自动备份，见第 8.2 节。

### 4.1 文件公开读取

所有业务文件统一存入 MinIO 的公开读取桶，包括用户头像、商品图片、土地图片、资讯配图、专家图片、宣传图片与视频、出售图片及诊断图片。不划分私有桶，不为读取生成临时签名地址。

| 项目 | 已确认配置 |
| --- | --- |
| 公开桶名称 | `public-assets` |
| 对外资源路径前缀 | `/tiandong-minio` |
| 文件访问地址 | `https://www.njwjxy.cn:30443/tiandong-minio/public-assets/...` |

接口返回的公开文件 URL 使用上述 HTTPS 地址，不返回 MinIO 集群内地址。数据库以 `file_id`、bucket 和对象 key 作为资源引用基础，公开 URL 根据配置生成。MinIO Kubernetes Service 为 `tiandong-minio`，S3 API 端口 9000；外部资源路径按第 5 节去掉 `/tiandong-minio` 前缀后转发。

MinIO 桶策略仅允许匿名读取对象，不开放匿名上传、覆盖、删除或对象列表枚举。文件写入与资源维护经后端文件服务执行；该服务的小程序请求沿用第 6 节的 OpenID 直接识别规则。

访问边界：任何获得文件链接的人都可直接读取文件，页面或记录接口的用户筛选无法限制文件本身的访问。出售图片和诊断图片同样适用此规则，不具备仅本人或公司人员可读取的文件级隔离。

### 4.2 图片上传流程

图片统一经后端文件服务上传，小程序不直接向 MinIO 写入文件，也不持有 MinIO 写入密钥。

1. 小程序将图片提交到文件服务。
2. 文件服务检查图片格式和大小，不合规则拒绝上传并返回错误说明。
3. 校验通过后由文件服务写入 MinIO 的 `public-assets` 桶。
4. 写入成功后返回公开 HTTPS 地址，供业务记录引用。

允许的图片格式为 JPG、JPEG、PNG、WebP，单张图片最大 10 MB。后端检查实际图片格式与文件大小，不仅依据文件扩展名判断。

10 MB 在上传配置中统一按 `10 × 1024 × 1024` 字节执行，使用 multipart 文件上传，不使用 Base64 膨胀传输。每次请求上传 1 张图片，页面按出售 1～9 张、诊断 1～3 张组合；封面与头像单张，资讯正文配图最多 9 张。Ingress 请求体上限预设 12 MiB，文件服务仍独立执行 10 MB 文件校验。

文件服务检查实际 MIME 与图片可解码性、大小和像素数量；像素上限初始为 4000 万，参数可配置。文件名由服务端生成，使用 `images/{business}/{yyyy}/{mm}/{random-id}.{ext}`，business 取 avatar、product、purchase、land、article、expert、diagnosis，key 中不拼接 OpenID、手机号或原文件名。JPG/JPEG 对应同一 JPEG MIME 类型。

上传返回 `fileId`、`url`、`mimeType`、`size`、`width`、`height`。业务接口仅接受文件服务产生的 fileId，不允许将任意外链交给后端下载或交给 Worker 读取。图片写入 MinIO 成功后再创建可用文件元数据；若元数据保存失败则尝试删除刚写入的对象，清理失败记录日志供人工处理。

文件服务维护业务引用，同一图片可同时被失败任务与重新诊断任务引用。删除记录或替换图片先解除对应引用，不直接删除其他记录仍在使用的对象。第一版不自动按时间物理删除未引用对象，提供清理候选日志供人工核对；这与诊断历史默认长期保留相容。重新诊断绑定原 fileId，无需重新上传。

宣传视频和静态宣传图片由运维一次性导入 `public-assets/static/` 并配置地址，不新增小程序视频上传或视频管理页面。视频编码、大小及域名在素材接入时验证。

## 5. 对外访问入口

| 项目 | 已确认配置 |
| --- | --- |
| HTTPS 入口 | `https://www.njwjxy.cn:30443` |
| 本项目 API 路径前缀 | `/tiandong/api` |
| API 地址形式 | `https://www.njwjxy.cn:30443/tiandong/api/...` |

本项目通过独立路径与同域名下其他项目区分。该地址已在 2026-12-06 完成部署与 HTTPS 连通性验证。

复用集群已有的 Ingress Controller，不重复部署控制器。在 `tiandong` namespace 中创建本项目的 Ingress 资源及 TLS 证书 Secret，证书 Secret 名为 `tiandong-ingress-tls`。部署时填入实际 Ingress Class，证书须覆盖 `www.njwjxy.cn`；沿用已有域名的证书来源，并在本 namespace 创建引用所需的 Secret，具体续期责任在部署参数表中记录。

### 5.1 路由分工

API 服务监听 8000 端口并保留完整 `/tiandong/api` 路径，不做 API 前缀重写。小程序管理操作仍由同一小程序发起，按 `/admin` 分组不增加独立管理站点或管理员账号密码体系。

| 外部路径前缀 | Kubernetes Service |
| --- | --- |
| `/tiandong/api/auth` | `tiandong-auth-service:8000` |
| `/tiandong/api/users`、`/tiandong/api/admin/users` | `tiandong-user-service:8000` |
| `/tiandong/api/products`、`/tiandong/api/categories`、`/tiandong/api/admin/products`、`/tiandong/api/admin/categories` | `tiandong-product-service:8000` |
| `/tiandong/api/purchases`、`/tiandong/api/admin/purchases` | `tiandong-purchase-service:8000` |
| `/tiandong/api/lands`、`/tiandong/api/articles`、`/tiandong/api/experts`、`/tiandong/api/customer-service` 及对应 `/admin` 路径 | `tiandong-industry-service:8000` |
| `/tiandong/api/diagnoses` | `tiandong-diagnosis-service:8000` |
| `/tiandong/api/files` | `tiandong-file-service:8000` |
| `/tiandong-minio/public-assets/...` | `tiandong-minio:9000` |

为避免重写规则相互影响，业务 API 使用 `tiandong-api-ingress`，MinIO 公开对象使用 `tiandong-assets-ingress`。资源请求只移除 `/tiandong-minio`，保留 `/public-assets/{object-key}`；按实际控制器配置边界匹配，不把 `/tiandong-minio-console` 或 `/internal/v1` 一并开放。MinIO 写入走集群内地址，不通过公开读取入口。

MinIO Console 9001 端口第一版不公开，运维通过手动端口转发进入。七个业务服务的内部接口、健康检查及 OpenAPI 文档不配置公网路由；不设置吞掉其他项目路径的通配路由。微信 request、uploadFile、downloadFile 合法域名、HTTPS 证书链和 30443 端口访问均需真机验证。

### 5.2 路由与鉴权责任

第一版由 Ingress 按 API 路径直接将请求转发到对应微服务的 Kubernetes Service，不额外部署 API 网关。各微服务按第 6 节处理 OpenID，并根据该 OpenID 对应的角色及记录归属执行逻辑权限判断；Ingress 不提供用户身份真实性验证。

## 6. 微信身份识别

已确认自动获取 OpenID 以区分用户，无需手动注册或账号密码登录。获取后的小程序业务请求直接提供 OpenID，不签发 Token，不进行签名或会话校验，也不采用“随机 Token + Redis 会话”。内部服务调用同样免凭证。

微信接口区分小程序的 AppID 与用户的 OpenID：前端调用 `wx.login` 获取临时 code，后端以 AppID、AppSecret 和该 code 调用 `code2Session` 获取 OpenID。AppID 本身不能区分不同微信用户。UnionID 只在符合下发条件时返回，不作为本项目必须取得的标识。

资料参考：[code2Session 参数与返回值](https://wdk-docs.github.io/wxadev-docs/api-backend/auth/auth.code2Session.html)。

首次取得 OpenID 时建立或读取对应用户记录，新用户默认普通用户。后续接口按传入的 OpenID 读取服务器保存的角色及记录归属，不直接接受客户端提交的角色值。

用户表直接以 OpenID 作为主键，不另生成用户 UUID；出售信息、诊断记录等个人业务数据通过该 OpenID 关联所属用户。该主键用于本小程序内的用户识别，不作为跨小程序的统一用户标识。

方案限制：获取 OpenID 时调用微信接口，不等于对后续请求验证身份。客户端可替换所提交的 OpenID，因此无法防止冒用其他用户或管理员身份，也不能保证出售信息、诊断记录和管理操作的真实身份隔离。此处记录该方案的实际边界，不将 OpenID 当作已验证的访问凭证。

## 7. 病虫智诊异步流程

病虫智诊采用异步任务，提交请求不等待 AI 完成后才返回结果。

1. 小程序先经文件服务上传 1～3 张图片，再向智诊服务提交诊断请求。
2. 智诊服务保存任务及对应 OpenID、图片引用，返回任务编号。
3. 后台执行 AI 识别，生成疑似病虫害、判断依据和防治建议。
4. 小程序通过任务编号查询进度，任务完成后展示结果。
5. 退出页面不取消后台任务，用户可从诊断记录中重新查看任务进度或结果。

诊断记录默认长期保留，用户可删除自己已完成或失败的记录，不设置每日诊断次数上限。

### 7.1 任务状态

| 状态 | 接口编码 | 含义 |
| --- | --- | --- |
| 排队中 | `QUEUED` | 任务已提交，等待后台执行 |
| 识别中 | `RUNNING` | 后台正在调用 AI 或等待自动重试 |
| 已完成 | `SUCCEEDED` | 识别结果已保存，可查看 |
| 失败 | `FAILED` | 本次任务未完成识别，展示失败提示 |

正常流程为“排队中 → 识别中 → 已完成”；执行失败时进入“失败”。失败任务提供“重新诊断”入口。

重新诊断新建一条任务，生成新的任务编号，初始状态为排队中；保留原失败任务记录，默认复用原图片，不覆盖原记录或要求重复上传图片。

排队中和识别中的任务不允许删除，前端不给出可执行的删除操作，后端也需根据当前任务状态拒绝删除。仅已完成或失败的任务允许删除，沿用产品功能文档中的二次确认规则。

AI 调用遇到超时或临时错误时，最多自动重试 2 次，即首次调用后最多再调用 2 次；仍未成功则将任务标为失败。自动重试属于同一任务的执行过程，复用任务编号；用户点击“重新诊断”仍按上述规则创建新任务。

连接超时、读取超时、网络断开、厂商 429 或 5xx 归为可重试错误；图片不支持、请求格式错误、密钥配置错误及明确不可重试的业务错误直接失败。默认连接超时 10 秒、单次读取超时 90 秒、单次执行硬上限 120 秒；重试间隔 10 秒、30 秒，若厂商返回 Retry-After，则结合厂商协议限制等待时间。AI 厂商接入时可调整这些配置，但仍保留最多 2 次自动重试的上限。

### 7.2 任务队列与执行组件

采用 Redis 任务队列和独立 Worker 进程。智诊服务接收诊断请求、保存任务、投递任务编号并提供状态与结果查询接口；Worker 从队列领取任务，执行 AI 调用并更新任务状态与结果。

任务状态和诊断结果统一持久化到 MySQL，作为任务查询及诊断历史的主数据来源。智诊任务中的 Redis 数据仅用于排队与临时协调，不作为长期记录的唯一存储；清理临时协调数据不能删除 MySQL 中的诊断记录。

Worker 属于智诊服务的后台执行组件，不增加新的业务服务领域，第一版运行 1 个副本，使用独立 Deployment。工程采用 Celery + Redis broker，Worker 并发数初始为 1，后续由部署参数调整；不启用 Redis 结果后端，业务状态和结果仍以 MySQL 为准。[Celery Redis 支持说明](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html)。

不使用 FastAPI 请求内的 BackgroundTasks 作为持久诊断任务机制，诊断执行不绑定某个 API Pod 的生命周期。[FastAPI 后台任务说明](https://fastapi.tiangolo.com/tutorial/background-tasks/)。

### 7.3 投递补偿与重复执行

1. 提交任务时，在同一 MySQL 事务内插入 `diagnosis_tasks` 和 `diagnosis_outbox`。提交成功即返回 202、任务编号和排队中状态；Redis 暂时不可用时仍保留待投递记录，不谎报任务已经执行。
2. 智诊 API 的生命周期中运行轻量投递与恢复循环，每 5 秒扫描到期投递记录。两副本通过数据库条件更新及短期领取租约协调，队列消息只携带任务编号和投递编号，不携带图片二进制、密钥或个人联系电话。
3. MySQL 与 Redis 不具有跨系统原子提交，投递可能重复。Worker 领取后先检查数据库状态，已完成、失败或已删除的任务直接结束；活动租约未过期的重复消息不再次调用 AI，nextRetryAt 未到期时也不提前执行。
4. Worker 通过数据库条件更新取得执行租约并生成执行版本号，记录尝试次数和心跳。租约默认 180 秒、心跳每 30 秒；外部调用完成后，只有当前租约持有者能写回结果，旧执行的迟到结果不能覆盖新状态。
5. 需要自动重试时，尝试明细写入失败原因，在同一事务中增加带 available_at 的投递记录，沿用原任务编号。重试等待期间对外保持“识别中”，返回 nextRetryAt；只有排队中、识别中、已完成、失败四种展示状态，不增加独立展示状态。
6. 恢复循环扫描长期未领取的排队任务和租约过期的识别任务，补建投递记录；执行次数已耗尽则标为失败。MySQL 才是恢复依据，不能只依赖 Redis 消息仍然存在。
7. 使用消息执行后确认，队列可重复投递；数据库幂等检查负责避免重复写入和并行执行。[Celery 任务确认与幂等说明](https://docs.celeryq.dev/en/stable/userguide/tasks.html)。

AI 调用尝试次数由 MySQL 统一计数，禁止同时打开另一套框架自动重试造成次数叠加。队列重新投递不自动重置尝试数。厂商不支持请求幂等时，进程在调用后、落库前异常仍可能引起重复外部调用或计费，本设计不承诺外部调用严格一次。

任务提交使用 `Idempotency-Key`，同一 OpenID、同一路径、同一键和相同请求体返回原任务，不重复排队；相同键配不同请求体返回 409。手动“重新诊断”使用新的幂等键，创建新的 taskId 并保存 sourceTaskId。

### 7.4 查询、结果与删除

任务列表和详情读取 MySQL。前台初始每 3 秒查询一次，可退避至 10 秒；退出页面停止轮询，进入历史记录时重新查询，不发送取消任务。接口不伪造精确进度百分比。

结果保存疑似病虫害、判断依据、防治建议、厂商及模型标识、提示词版本和生成时间。AI 原始返回先经过结构校验；不把未校验的原始 HTML 交给前端直接渲染。识别失败返回可读错误，不写入模拟结果冒充真实识别。

删除操作在同一事务内检查 OpenID、终态和删除标记，使用条件更新防止状态竞争；只对已完成或失败任务执行逻辑删除，前端列表和详情随即不可见。物理数据清理按后续运维安排执行，不设置自动到期删除。图片解除本任务引用，若被重新诊断任务复用则继续保留；公开链接的可读性遵循第 4.1 节，不因隐藏记录立即失效。

## 8. 第一版部署规模

以下为 `tiandong` namespace 内的目标副本数：

| 组件 | 副本数 |
| --- | --- |
| 认证、用户、商品、收购、产业内容、智诊、文件共 7 个业务服务 | 每个服务 2 个，共 14 个 |
| 智诊 Worker | 1 个 |
| MySQL | 1 个 |
| Redis | 1 个 |
| MinIO | 1 个 |

业务服务副本数不代表已完成跨节点容灾。资源请求与上限根据节点可用容量和压测结果配置，不在没有核实容量时填入实际配额。

| 工作负载 | Kubernetes 资源 | 访问及持久化 |
| --- | --- | --- |
| 7 个业务服务 | 各自 Deployment + ClusterIP Service | 容器端口 8000，无本地业务数据 |
| `tiandong-diagnosis-worker` | Deployment，replicas 为 1 | 不建对外 Service，使用诊断领域数据库账号 |
| `tiandong-mysql` | StatefulSet + Service + PVC | 3306，仅集群内访问 |
| `tiandong-redis` | StatefulSet + Service + PVC | 6379，仅集群内访问，启用 AOF |
| `tiandong-minio` | StatefulSet + Service + PVC | 9000 对象 API，9001 运维 Console |
| 数据库迁移、用户初始化 | 一次性 Job | 执行完成后保留结果供核查，不占常驻副本 |

每个 API Pod 运行一个 Uvicorn 进程，横向副本由 Kubernetes 管理；不在 API Pod 内运行 AI 识别。HTTP 服务滚动更新初始采用 maxUnavailable=0、maxSurge=1；Worker 使用 Recreate 更新策略，避免更新时同时运行两个 Worker Pod，更新前等候当前任务结束，意外终止由租约恢复机制处理。

### 8.1 持久化存储

现有集群使用 `local-storage` 本地 PV，不依赖动态卷供给。部署 MySQL、Redis 和 MinIO 前需手动准备本项目的本地 PV，由 `tiandong` namespace 中相应 PVC 绑定使用。

为三个中间件分别准备本地 PV，使用匹配的 PVC，不共用同一数据目录；StorageClass 为 `local-storage`，访问模式初始采用 ReadWriteOnce，PV 回收策略采用 Retain。PV 声明对应节点亲和性，PVC 由 StatefulSet 引用。PV 是集群级资源，PVC 位于 `tiandong`，不能将 PV 本身描述为 namespace 资源。

节点名、宿主机绝对目录、容量及已有 StorageClass 配置由部署时核实填写。节点上的目录权限必须匹配容器运行用户，不通过开放所有目录写权限解决挂载问题。本地 PV 依赖对应节点，不提供跨节点数据复制或备份。[Kubernetes local volume 说明](https://kubernetes.io/docs/concepts/storage/volumes/#local)。

### 8.2 自动备份范围

第一版不配置 MySQL 和 MinIO 的每日自动备份，不实施此前提出的“保留最近 7 天、存放在业务 PV 之外”的自动备份方案。持久化仍使用第 8.1 节的本地 PV，不将其视为独立备份。

### 8.3 密钥与配置管理

数据库密码、MinIO 密钥、微信 AppSecret 和 AI API Key 统一通过 `tiandong` namespace 下的 Kubernetes Secret 注入相应工作负载，不写入代码、文档、配置模板或提交记录。

仓库仅保存配置模板及占位值，部署清单引用 Secret 名称和键名，不包含真实值；Base64 编码的真实密钥同样不提交。AppSecret、MinIO 写入密钥和 AI API Key 仅由后端使用，不返回小程序。

| 配置资源 | 内容和注入范围 |
| --- | --- |
| `tiandong-app-config` ConfigMap | AppID、端点、公开 URL、缓存 TTL、重试与超时、日志级别等非秘密参数 |
| `tiandong-mysql-secret` | MySQL 初始化与迁移账号，仅 MySQL 及迁移 Job |
| 各领域数据库 Secret | 各服务所属表的账号密码，仅对应 API 和同领域 Worker |
| `tiandong-redis-secret` | Redis 密码及队列连接配置，按实际使用注入 |
| `tiandong-minio-secret` | MinIO 运维 root 凭据，仅 MinIO 初始化使用 |
| `tiandong-file-secret` | 文件服务专用 MinIO 写入凭据，仅文件服务使用 |
| `tiandong-wechat-secret` | 微信 AppSecret，仅认证服务 |
| `tiandong-ai-secret` | AI API Key，仅诊断 Worker |
| `tiandong-ingress-tls` | 域名 TLS 证书和私钥，仅相关 Ingress 引用 |

通过环境变量或挂载文件注入，名称在应用配置层显式映射；不用客户端传入值覆盖这些配置。Redis、MySQL、MinIO 自身的访问密钥与“内部 HTTP 服务调用免凭证”是不同范围，不因后者取消中间件密码。

### 8.4 仓库、镜像与服务启动

全部后端代码位于 `代码/NJY_TianDongZhiXuan_Be`，由同一个后端仓库构建一个业务镜像。7 个微服务和诊断 Worker 使用该镜像，通过各自不同的启动命令运行，分别独立部署，副本数遵循第 8 节。

镜像内包含各服务及 Worker 的代码，不在一个容器中同时启动全部服务。MySQL、Redis 和 MinIO 使用各自的中间件镜像，不合并到业务镜像。

业务镜像规划地址为 `ghcr.io/luxuyuan-candi/njy-tiandongzhixuan-be`，使用 GitHub Container Registry，与参考项目的 `ghcr.io/luxuyuan-candi/njy-zuoti-be` 分开。本阶段仅记录目标地址，尚未创建、构建或推送镜像。

镜像标签采用 Git 提交号或版本号，使每次部署对应明确的代码版本。已发布标签不覆盖为另一份代码；部署清单引用具体标签，记录部署版本以便回滚。

例如 `ghcr.io/luxuyuan-candi/njy-tiandongzhixuan-be:sha-<git-sha>` 或 `ghcr.io/luxuyuan-candi/njy-tiandongzhixuan-be:v1.0.0`，示例不代表已发布版本。启动模块按第 11 节的工程结构组织：API 使用 `uvicorn services.<domain>.main:app --host 0.0.0.0 --port 8000`，Worker 使用 `celery -A services.diagnosis.worker:celery_app worker --loglevel=INFO --concurrency=1`。实际模块路径在实现时与 Dockerfile、Deployment 同步。

### 8.5 构建与部署流程

采用 GitHub Actions 自动构建业务镜像并推送到规划的 GitHub Container Registry 地址。工程默认 main 分支 push 生成 `sha-<完整提交号>` 标签，推送 `v*` Git 标签时生成对应版本标签；Pull Request 只检查和构建，不推送。发布前必须通过测试和镜像构建。

工作流仅获得仓库读取和 packages:write 等必要权限，使用 GitHub 提供的工作流凭证推送 GHCR，不在仓库保存令牌或 kubeconfig。若镜像设为私有，集群侧独立配置 imagePullSecret；镜像公开性以仓库实际设置为准。具体依赖和基础镜像版本在开发时锁定，不把浮动 latest 作为部署版本。

Kubernetes 部署由用户手动执行。GitHub Actions 不自动连接集群、不自动更新 Deployment 或触发上线；用户选择镜像版本后，更新部署清单并手动应用、检查工作负载状态与核心接口。

本阶段仅记录构建和部署方案，不创建工作流、推送镜像或执行部署。

## 9. 数据模型与领域规则

### 9.1 表归属

下表为逻辑表设计，具体 DDL、字段长度、约束和索引同步落到后端迁移脚本，不以此表替代完整数据库设计。

| 归属服务 | 表 | 主要内容 |
| --- | --- | --- |
| 用户 | `users` | `openid` 主键、昵称、手机号、头像 fileId、角色、时间及 version |
| 用户 | `user_role_changes`、`user_role_guard` | 角色变更审计和最后一位超级管理员的并发保护 |
| 商品 | `product_categories`、`products` | 分类、名称、产地、上下架、描述、参数、物流说明 |
| 商品 | `product_specs`、`product_images` | 规格、单价、起订量、库存、图片 fileId 与排序 |
| 收购 | `purchase_intents`、`purchase_images` | 所属 OpenID、类型、联系人电话、重量、预售价、区域地址、供货日期、状态和图片引用 |
| 收购 | `purchase_status_events` | 状态变更前后值、操作者声明的 OpenID、时间 |
| 产业内容 | `lands`、`land_images` | 土地名称、区域地址、面积、类型、年单价、年限、状态、说明与图片 |
| 产业内容 | `articles`、`article_images` | 标题、摘要、正文、封面、正文配图、发布状态与时间 |
| 产业内容 | `experts`、`customer_service_settings` | 专家资料、电话微信；公司客服资料及服务时间 |
| 智诊 | `diagnosis_tasks` | 任务、所属 OpenID、状态、幂等键、重试源任务、尝试次数、执行租约、version、结果与错误信息 |
| 智诊 | `diagnosis_task_images`、`diagnosis_attempts` | 输入图片引用及每次 AI 调用的耗时、状态、厂商请求号和错误分类 |
| 智诊 | `diagnosis_outbox` | 待投递事件、到期时间、领取租约、投递状态与重试次数 |
| 文件 | `files`、`file_references` | 对象 key、类型大小、上传声明人、引用服务、引用记录及使用位置 |

认证服务不直接写用户表；成功向微信换取 OpenID 后，通过用户服务内部幂等“确保用户存在”接口创建或读取用户。它不保存登录 Token 或 Redis 会话。

领域内允许外键和本地事务；跨服务关联使用 OpenID、业务 id、fileId 的逻辑引用，不跨服务直接 JOIN，也不建立导致其他服务无法独立写入的跨领域级联删除。

用户主键采用大小写敏感的 OpenID 字符串。其他业务对象由服务端生成 UUID，禁止把“用户不用 UUID”错误扩大为所有任务和文件都不用唯一 id。

### 9.2 数值、索引与并发

- 单价、重量、起订量、库存、土地面积初始使用 DECIMAL(14,2)；总参考金额在后端需要计算时用 Decimal 及明确的四舍五入到分规则。商品单价和起订量大于 0，库存可为 0；出售重量及预售价大于 0。
- 土地年限为正整数；类型、状态、用户角色以服务端枚举校验，拒绝任意状态值。前后端均执行产品文档里的必填项和图片数量校验。
- 用户 OpenID、分类名称、同一商品下规格名称设置对应唯一约束。智诊创建设置 `(owner_openid, request_scope, idempotency_key)` 唯一约束，并保存请求摘要检查键冲突。
- 为公开内容状态与发布时间、商品分类与状态、出售 `(owner_openid, status, created_at)`、智诊 `(owner_openid, deleted_at, created_at)`、任务状态与租约时间、outbox 状态与 available_at 建索引。
- 可编辑记录提供 version；客户端提交旧 version 时返回 409，避免两个管理员同时编辑时后一次无提示覆盖。角色、出售状态、终态删除使用数据库事务和条件更新。

### 9.3 出售状态与商品记录

出售状态编码为 `PENDING_CONTACT`、`NEGOTIATING`、`COMPLETED`、`WITHDRAWN`，分别对应待联系、洽谈中、已完成、已撤回。

新建为待联系；本人可修改未完成记录，修改保留原状态。本人的待联系或洽谈中记录可撤回；已撤回记录可编辑并重新提交，重新提交恢复待联系。管理员可在待联系、洽谈中之间调整，或将其设为已完成；不直接将已撤回记录恢复或将已完成记录重新打开。已完成记录只读。所有操作结合声明的 OpenID、数据库角色、记录归属和 version 判断。

商品与资讯通过下架保留历史；已流转土地继续公开显示。商品分类改名通过分类 id 关联，不在商品里维护必须批量替换的分类名称副本；被商品引用的分类不直接物理删除。第一版不提供订单扣库存逻辑，商品库存由管理员维护。

## 10. API 与前端适配

### 10.1 通用约定

- API 根路径为 `/tiandong/api`，请求响应使用 UTF-8 JSON，上传使用 multipart/form-data。
- 自动身份接口接收微信 code；其余需要区分用户的接口统一使用 `X-Openid` 请求头。该请求头只是客户端声明的标识，不是认证凭证，不引入 Token、签名或会话校验。
- OpenID 不同时从查询参数和请求体取值，避免来源冲突；请求体中不得指定操作者 role。缺少必需的 OpenID 返回 400，查不到对应用户返回 404；权限判断不满足返回 403。
- 公共商品、分类、土地、资讯、专家及客服读取不强制提供 OpenID。管理和个人记录接口根据头部声明的用户执行逻辑角色与归属判断。
- 成功响应统一包含 `data`、`requestId`；失败包含 `error.code`、`error.message`、可选 `error.fields`、`requestId`。列表 data 为 `{items, page, pageSize, total}`，默认 pageSize=20，最大 100。
- 错误 HTTP 状态使用 400 参数错误、403 角色或归属不满足、404 不存在或不可见、409 冲突、413 上传过大、415 不支持的格式、422 字段校验失败、503 依赖暂不可用。返回消息不泄露原始数据库异常或密钥。
- 创建返回 201，异步诊断返回 202；更新用 PATCH，状态变更用明确 action。接口定义由每个服务的 OpenAPI 描述维护，公开 Ingress 不暴露文档路径。

任务创建、出售发布及手动重新诊断使用幂等键；前端同一次操作重试复用同一键，用户主动发起另一操作才生成新键。不能通过“按钮禁用”替代后端防重复。

### 10.2 主要接口

表内省略统一的 `/tiandong/api` 前缀；完整请求仍携带该前缀。

| 方法与路径 | 服务 | 作用 |
| --- | --- | --- |
| `POST /auth/login` | 认证 | 接收 code，换取 OpenID，确保用户存在，不返回 Token |
| `GET /users/me`、`PATCH /users/me` | 用户 | 当前声明用户资料读取与头像昵称手机号更新 |
| `GET /admin/users`、`PATCH /admin/users/{openid}/role` | 用户 | 超级管理员人员列表与角色管理 |
| `GET /categories`、`GET /products`、`GET /products/{id}` | 商品 | 公开分类、搜索分页及上架商品详情 |
| `POST /products/batch-query` | 商品 | 按商品及规格 id 批量刷新购物车，单次最多 100 项 |
| `/admin/products`、`/admin/products/{id}` | 商品 | GET/POST/PATCH 管理列表、新建、编辑与上下架 |
| `/admin/categories`、`/admin/categories/{id}` | 商品 | GET/POST/PATCH 分类管理 |
| `POST /purchases`、`GET /purchases`、`GET /purchases/{id}`、`PATCH /purchases/{id}` | 收购 | 创建、本人列表、详情和编辑 |
| `POST /purchases/{id}/withdraw`、`POST /purchases/{id}/resubmit` | 收购 | 撤回与重新提交 |
| `GET /admin/purchases`、`GET /admin/purchases/{id}`、`PATCH /admin/purchases/{id}/status` | 收购 | 管理员收购跟进 |
| `GET /lands`、`GET /lands/{id}`、`GET /articles`、`GET /articles/{id}`、`GET /experts`、`GET /experts/{id}` | 产业内容 | 公开内容搜索、列表与详情 |
| `/admin/lands`、`/admin/articles`、`/admin/experts` 及对应 `/{id}` | 产业内容 | GET/POST/PATCH 管理列表、新建与编辑 |
| `GET /customer-service`、`PATCH /admin/customer-service` | 产业内容 | 客服配置读取与维护 |
| `POST /files/images` | 文件 | 上传单张图片并返回 fileId 和公开 URL |
| `POST /diagnoses`、`GET /diagnoses`、`GET /diagnoses/{id}` | 智诊 | 提交、本人任务列表、状态与结果查询 |
| `POST /diagnoses/{id}/retry`、`DELETE /diagnoses/{id}` | 智诊 | 失败任务重新诊断、终态记录删除 |

内部接口覆盖用户确保存在、单人或批量角色资料查询、文件元数据及引用绑定解除。仅通过集群 Service 调用，路径放在 `/internal/v1`，对外不配置路由。

### 10.3 综合搜索与购物车

保持现有七服务边界，不新增搜索微服务。商品、产业内容各公开列表支持 `q` 查询及分页，第一版使用 MySQL 参数化匹配，输入的通配符按约定转义；没有选择全文搜索引擎。前端综合搜索“全部”标签并行请求四类数据，其余标签请求相应类型。分组显示各类型结果与 total，不伪造跨类型相关性排序；某组失败只提示该组失败，不覆盖其他已成功结果。

购物车只保存商品 id、规格 id、公斤数量和勾选状态等本地意向信息。批量接口返回最新价格、起订量、库存、商品状态与规格存在性；不可见项返回不可用标识，不返回下架详情。前端以最新有效项合计参考金额，确认提交后由商品服务复核并生成订单，仅从设备移除已提交的条目。

### 10.4 现有模拟前端的替换

现有前端通过 `services/index.js` 调用 Promise 服务。新增 HTTP 适配器对接本章 API，按需完成 snake_case 与 camelCase、状态编码与中文标签、fileId 与展示 URL 的转换；不能只改一个 baseURL 就认为接口已兼容。

实际接入需要：自动调用 `wx.login` 并保存 OpenID；请求携带 `X-Openid`；图片从本地持久路径改为上传后引用 fileId；个人资料、出售与诊断历史改为服务端数据；诊断提交改为 202 任务流程和轮询；保留本地购物车。模拟身份切换、重置数据和固定诊断结果入口不接入真实环境。

## 11. 工程组织与迁移

后端采用 FastAPI、Pydantic 数据校验、SQLAlchemy 数据访问、Alembic 迁移、HTTPX 服务与厂商 HTTP 客户端、Celery 任务执行；具体兼容版本在开发时锁定并写入依赖文件，不在镜像构建时无约束升级。

```text
NJY_TianDongZhiXuan_Be/
  services/
    auth/       # main.py、路由、服务逻辑
    user/
    product/
    purchase/
    industry/
    diagnosis/  # API、worker.py、AI 适配器、outbox 与恢复
    file/
  common/       # 配置、错误、日志、HTTP 客户端，不含跨域 Repository
  migrations/   # 单库迁移顺序，各领域表由对应模块维护
  db/           # 当前结构说明、初始化模板
  tests/        # 单元、数据库集成、服务契约、任务恢复测试
  k8s/base/     # 资源模板与 kustomization.yaml
  k8s/overlays/ # 环境参数及镜像版本，不含真实密钥
  scripts/      # 初始化、检查与手动运维辅助
  .github/workflows/
  .env.example
  Dockerfile
  README.md
```

迁移由用户手动触发的一次性 Job 执行，使用同一指定版本业务镜像。API 两副本启动时不自动执行建表或迁移，防止并发修改结构。首次顺序为中间件可用、迁移、初始化公开桶及服务账号、初始化指定超级管理员、启动应用。

兼容滚动发布的结构变更先增加可兼容字段或索引，再发布代码；删除字段等破坏性变更单独安排。应用镜像回滚不自动等于数据库迁移回滚，不执行未经确认的破坏性降级。

## 12. 可用性、日志与配置默认值

以下是本版工程默认值，不是已验证的集群容量或外部厂商能力；部署时可通过配置调整，产品明确的最大重试次数、图片数量和每日次数规则保持不变。

| 项目 | 初始规则 |
| --- | --- |
| API 健康端点 | `/health/live` 检查进程；`/health/ready` 检查关键依赖及必要初始化 |
| 启动探针 | 初始最多等待约 120 秒；未启动完成不接受流量 |
| 存活与就绪检查 | 10 秒间隔，连接依赖异常影响 readiness，不因外部 AI 暂不可用直接重启全部 API |
| Worker | 进程存活检查及心跳；AI 请求超时由任务规则控制，不以短周期探针杀死正常推理 |
| 连接池 | 按服务限制最大连接数，总数结合 14 个 API Pod、Worker 和迁移预留计算，禁止每 Pod 无上限扩张 |
| 任务查询 | 前台 3 秒起，退避至 10 秒，离开页面停止 |
| 公开缓存 | 列表 60 秒，详情 120 秒，写后删除相关键 |
| 内部 HTTP | 连接 2 秒、读取 5 秒，只读暂时故障最多重试 1 次 |
| AI 调用 | 连接 10 秒、读取 90 秒、执行硬上限 120 秒，失败重试等待 10 秒、30 秒 |
| 任务执行租约 | 180 秒，心跳 30 秒，带执行版本号条件写回 |
| 基础请求保护 | 限制单请求大小、分页、并发连接及上传；不设置用户每日智诊配额 |

业务日志写 stdout，格式为 JSON，包含 requestId、服务、版本、路由模板、HTTP 状态、耗时；智诊日志附 taskId、attempt、厂商请求号和错误类别。只记录必要字段，不记录 AppSecret、API Key、数据库连接密码、图片二进制、完整手机号或完整带查询参数的请求 URL。

角色变更、收购状态变化记录对应领域审计表；审计中的操作者 OpenID 仅表示请求声明，不声称已验证真实微信身份。记录上传失败、投递积压、租约过期、AI 超时及未知错误，面向前端返回可读错误与 requestId。

首版使用集群已有日志与监控设施（如有），不额外部署一套监控平台。验收至少查看请求错误率与时延、Pod 重启、MySQL 连接数、Redis 内存与队列积压、MinIO 磁盘、诊断排队时长和成功率；外部告警渠道后续按环境配置。

## 13. 手动部署与验证

1. 核实节点、磁盘目录容量、local-storage、Ingress Class、CNI NetworkPolicy 支持和域名证书，填写第 15 节参数。
2. 准备 namespace、本地 PV/PVC、ConfigMap、Secret 及需要的 imagePullSecret；不重复安装 Ingress Controller。
3. 部署 MySQL、Redis 和 MinIO，确认 PVC 绑定、读写权限、数据重启后保留；不将失败或 Pending 的中间件继续视为可用。
4. 选择 Actions 构建成功的明确镜像标签，手动运行迁移与初始化 Job。
5. 手动应用 7 个 API Deployment 与 Service、1 个 Worker Deployment、NetworkPolicy 和两个项目 Ingress。
6. 检查全部工作负载就绪，API 两副本不依赖本地内存保存身份、任务或业务记录。
7. 验证 HTTPS、API 路由、微信 code 换 OpenID、公开对象读取、上传、公开与管理列表、出售流程、任务异步查询和最后一位超级管理员保护。
8. 验证 `/internal/v1`、健康检查、MinIO Console 和 S3 写入接口未被公网路由意外开放，检查同域名其他项目路由未受影响。
9. 验证 Redis 暂停后的任务待投递与恢复、Worker 中断后的租约恢复、重复消息幂等、AI 自动重试最多 2 次、失败重新诊断新建任务、终态删除和共享图片引用。
10. 真机验证微信合法域名、上传、头像、公开图片、视频播放和 30443 访问；验证前端模拟入口已关闭。

部署及验收操作已执行，命令与实际环境见后端 docs/deployment.md；实际 Secret 不保存在本文或仓库。

## 14. 实施顺序与文档同步

第一步建立单仓库工程、配置与统一错误、迁移、七服务入口及基本部署模板；实现用户初始化和微信 OpenID 交换，再实现文件上传、公开内容和商品管理。

第二步实现出售状态及归属规则、产业内容管理、角色保护和前端 HTTP 适配；购物车继续保留本地存储。

第三步实现 MySQL 智诊任务、outbox、Redis 队列、Worker、AI 适配、恢复及重试，完成真机和故障场景验证。

详细接口说明保存为 `设计/设计文档/天冬智选API接口设计文档.md`，完整数据库设计保存为 `设计/设计文档/天冬智选数据库设计文档.md`，由后续开发生成；实际迁移脚本和部署清单位于后端仓库。本阶段不额外创建空文档或后端实现。

后续服务边界、路径、表归属、状态、配置、部署或媒体访问方式发生变化时，同步修改本文及对应产品/API/数据库文档。异步智诊等本轮补充的前端交互在后端接入时更新到产品文档与页面代码；本轮只完成架构文档。

## 15. 开发部署时填写的实际参数

| 参数 | 确定阶段 |
| --- | --- |
| Python、FastAPI、ORM、Celery、数据库、中间件及基础镜像的锁定版本 | 开发初始化与兼容测试 |
| 本项目微信 AppID 与 AppSecret 注入值 | 与当前前端 project.config.json 和微信平台核对；Secret 不写入文档 |
| AI 厂商、端点、模型、支持图片输入方式、API Key 与实际超时适配 | AI 接入；密钥只通过 Secret |
| 节点名、三个 PV 的宿主机目录与容量、StorageClass 实际参数 | 部署前核实 |
| 现有 Ingress Class、重写注解、证书来源、续期责任 | 部署前核实，不推断控制器类型 |
| 集群 CNI 与 NetworkPolicy 实际支持 | 部署前核实并验证生效 |
| CPU/内存 requests 和 limits、MySQL 连接预算、磁盘告警阈值 | 根据真实节点余量和测试配置 |
| GHCR 包的可见性、拉取 Secret、Actions 触发权限 | 镜像发布前确认 |
| 静态宣传素材与公司、专家真实资料 | 内容接入阶段 |
| 首位超级管理员的实际 OpenID | 用户初始化阶段 |

这些参数不改变已确认的七服务、单库分表、免会话识别、公开文件、异步智诊、副本数和手动部署方案。本文不要求再次逐项确认已有决策。

## 16. 代码与文档位置

- 后端代码：`代码/NJY_TianDongZhiXuan_Be`。
- 后端仓库：https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be.git
- 前端代码：`代码/NJY_TianDongZhiXuan_Fe`。
- 本文档：`设计/设计文档/天冬智选后端架构设计文档.md`。

后端开发与部署已于 2026-12-06 执行，详细交付状态见后端 docs/deployment.md。


## 16. 2026-12-06 实施记录

七个 FastAPI 服务、独立 Celery Worker、MySQL/Redis/MinIO 已部署到 tiandong namespace；七个 API 各 2 副本，Worker 1 副本。Kubernetes 1.30.12，单节点 vm-0-14-ubuntu，PV 为 /data/tiandong/mysql（5 GiB）、redis（1 GiB）、minio（5 GiB），local-storage、Retain。IngressClass nginx，TLS 从 zuoti/ingress-tls 复制为本 namespace 的 tiandong-ingress-tls，续期需同步。CNI 为 Flannel，无策略执行组件，NetworkPolicy 当前只是声明，不能视为已强制隔离。

AI 接入 DeepSeek 官方 deepseek-flash，真实图片任务已验证成功；微信 code 换 OpenID 已验证，首位超级管理员使用当前开发者工具真实微信身份。前端默认 mock=false，HTTP 适配器接真实接口，失败不回退模拟结果，异步诊断有轮询、失败重试与处理中禁止删除交互。初始商品/土地/资讯/专家仍为示例资料，客服电话与微信需管理员填写。

实际数据模型采用领域 Record 结构及 payload JSON 保存可变展示字段、图片 ID 数组，统一 files/file_references 保存文件元数据和引用，不另外创建各业务图片表。商品规格独立 NUMERIC(14,2) 列；出售重量和预售价存为校验后的两位小数字符串并使用 Decimal，未使用浮点数。出售状态接口直接返回中文枚举，诊断状态使用 QUEUED/RUNNING/SUCCEEDED/FAILED。完整字段、索引及接口见本目录新建的 API 接口设计、数据库设计文档，以实际迁移和模型为准。

图片跨服务引用更新失败只记日志，当前不自动回收对象，避免同步故障误删文件。业务事务与文件引用不是跨服务事务。无自动备份，免 Token/OpenID 声明及公开文件读取保持原确认方案；不能将角色检查当作真实身份认证。构建使用锁定依赖，GitHub Actions 测试后推送 SHA 镜像，服务部署与小程序上传均由本次用户明确授权执行。
