# 天冬智选数据库设计文档

1.0.18 · 无需迁移。商品规格、出售、分级、每日价格、订单快照的存储单位保持不变。禁止直接翻倍改写存量数据。

1.0.18 · 2026-12-26 · 统一按斤计量

1.0.16 · 2026-12-25 · 收购单号、种植基地、每日参考价和出售人查看分级

1.0.15 · 2026-12-20 · 收购批号二维码和微信扫码追溯

1.0.14 · 2026-12-20 · 收购分级、录入人、批号追溯及首页宣传素材更新

1.0.13 · 2026-12-17 · 直径估算优化及毫米显示

1.0.12 · 2026-12-17 · 新增鲜天冬第 4 档

原基线 1.0.11 · 2026-12-16 · 前端 c0b4dab · 后端 188ad83


MySQL 8.4，库 tiandong，utf8mb4/utf8mb4_bin。Alembic 0001 → 0002（新增 product_orders） → 0003（新增 purchase_grade_batches） → 0004（每日单号及价格） 由一次性迁移 Job 执行，API/Worker 不在启动时改表；唯一迁移版本表 alembic_version 归初始化账号管理。实际模型以 services/models.py、common/db.py 为准。

## 服务与表

| 领域/账号 | 表 |
| --- | --- |
| auth / td_auth | 无业务表，通过用户服务 ensure，不直接读用户库表 |
| user / td_user | users、user_role_guard、user_role_changes |
| product / td_product | product_categories、products、product_specs、product_orders |
| purchase / td_purchase | purchase_intents、purchase_status_events、purchase_idempotency、purchase_grade_batches、purchase_daily_sequences、purchase_daily_prices |
| industry / td_industry | lands、articles、experts、customer_service_settings |
| diagnosis / td_diagnosis | diagnosis_tasks、diagnosis_outbox、diagnosis_attempts |
| file / td_file | files、file_references |

scripts/bootstrap.py 对各领域自身基础表授予 SELECT/INSERT/UPDATE/DELETE，product_orders 单独只授予 td_product SELECT/INSERT；API 不使用 root、不跨服务查表。跨领域 OpenID/fileId 是逻辑引用，不建立跨领域外键。

## 字段

products/product_categories/purchase_intents/lands/articles/experts/customer_service_settings/diagnosis_tasks 继承 Record：id VARCHAR(128) 主键；name VARCHAR(200)；status VARCHAR(32)；owner VARCHAR(128) 索引；payload JSON；version INT；created_at DATETIME 索引；updated_at DATETIME。时间统一 UTC。可变展示资料、图片 ID 数组、业务字段位于 payload，返回 API 时展开；未单建各业务图片表，文件引用统一保存在 file_references。

- users：id VARCHAR(128) 为真实 OpenID 主键；name/phone/avatar/role/version/created_at。role 默认普通用户，avatar 为文件服务生成的公开 URL。user_role_guard 单行 id=1、version 用于角色修改串行化；user_role_changes 记录 actor/target/before_role/after_role/created_at。
- product_categories：name 唯一。products.payload 保存 categoryId 等展示字段；product_specs 独立记录 id/product_id/name/price/minimum/stock，价格/起订量/库存均 NUMERIC(14,2)，(product_id,name) 唯一，product_id 索引。写入按规格 id 增改删，未提供有效原 id 时新建。
- purchase_intents.payload 保存 category/phone/weight/price/region/address/supplyDate/fileIds；公斤与预售价以校验后的两位小数字符串保存 JSON，业务计算用 Decimal，避免浮点误差。purchase_status_events 保存 purchase_id/actor/previous/status/created_at；purchase_idempotency 记录 owner/idem_key/body_hash/record_id，(owner,idem_key) 唯一。
- lands.payload 保存 name/region/operator/area/contact/phone/fileIds。清单记录另有 directory 对象，保存序号、来源、日期、备注及示意图文件 ID。area 保留文字说明，缺失项存空字符串。复用 0004 表结构。旧地块状态维持原值，补全保存后新字段覆盖原租赁资料，状态改为已登记；articles.payload 保存 summary/body/date/fileIds/bodyFileIds；experts.payload 保存 title/specialty/phone/wechat/description/fileIds；customer_service_settings 固定 id=default，payload 为客服配置。
- files：id VARCHAR(64) 主键，owner 索引，object_key VARCHAR(512) 唯一，mime/size/width/height/created_at。file_references：id/file_id/service/record_id/slot，(file_id,service,record_id,slot) 唯一，file_id 索引；只维护引用不自动删除公开对象。跨服务引用更新失败记录日志；不以引用表为依据自动清理文件，因此不会因引用同步失败删掉业务图片。
- diagnosis_tasks 除 Record 外：scope/idem_key/body_hash/attempts/lease_until/next_retry_at/deleted_at；(owner,scope,idem_key) 唯一，(status,lease_until) 索引；payload 保存 fileIds/images/sourceTaskId 与结果/错误。scope 区分首次创建和针对某任务的重试。
- diagnosis_outbox：id/task_id/available_at/sent_at/lease_until，task_id、available_at 索引；与任务在同一事务创建，租约防并发投递，允许消息重复但 Worker 幂等。
- diagnosis_attempts：id/task_id/number/detail JSON/created_at；detail 保存 RUNNING/SUCCEEDED/FAILED、错误代码与耗时，不保存密钥或图片二进制。

用户、守卫、订单、固定配置和种子记录采用专用标识，其他记录通常使用服务端生成的 ID；种子资料使用 seed-* 等稳定标识，初始化幂等，不覆盖已编辑内容。业务 payload 受各类型白名单和字段校验，不接受任意身份/角色字段。

## 一致性

出售状态/编辑和角色变更使用事务与行锁，version 防覆盖；禁止降级最后一位超级管理员。诊断任务与 outbox 同事务写入，Worker 通过租约、attempt 次数和 version 隔离过期执行结果；终态逻辑删除。角色、出售变更记录领域审计。购物车只有设备本地按 OpenID 分区的数据，不建购物车表。提交后，product_orders 按 owner 和 created_at 建索引。id 由用户和幂等键生成，body_hash 校验重试内容，snapshot 保存商品、规格、数量、单价、小计和总额。

各领域业务写入与 file_references 不构成跨服务事务；暂时失败的引用同步仅记日志，当前不运行自动文件回收。MySQL 和 MinIO 单副本、本地 PV Retain，无自动备份或跨节点高可用；schema downgrade 不自动删除业务表。

## 订单、辨别与个人统计

- product_orders.id 取 digest([owner, key]) 前 24 个字符转大写。body_hash 对请求 items 求摘要，顺序参与比较。重复键并发插入冲突时读取已提交行并比对摘要。snapshot 含 status、items、total。明细保存 productId、specId、name、specName、quantity、price、amount，不回查当前规格计算历史金额。
- diagnosis_tasks.payload.kind 取 diagnosis 或 grade，旧数据缺少 kind 时归入病虫任务。初次 scope 分别为 create 和 grade，手动重试用 retry:<原任务ID>，sourceTaskId 指向原任务。deleted_at 非空的记录从列表和详情排除。
- 辨别结果在 payload 展开保存 resultImage、resultFileId、numbered、pixelsPerCm、counts、measurements。每项记录 grade、diameterCm、x、y，非鲜样品的直径为 JSON null。新增 counts["4"] 及 4 级 measurements 项的 defect（irregular、broken、both），diameterCm 仍为数值。旧记录无此计数键，与已检查但件数为零区分。新增可选的整数 diameterMm，仅供 1–4 级逐根明细和图片显示，原 diameterCm 保持兼容。旧记录无需回填，无新增表或迁移。文件本体在 MinIO。
- 个人统计复用订单分页和出售、病虫、分级列表总数。无统计表、购物车表、单独的分级任务表或订单明细表。角色变更和收购状态变更各自有事件记录。

## 物理字段字典

以下 22 张业务表按 SQLAlchemy 元数据以 MySQL 方言展开。PK 为主键，NULL 为可空，其他列必填。列出主键之外的索引与唯一约束。迁移管理表 alembic_version 另计。

### users

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(100) | NOT NULL |
| phone | VARCHAR(32) | NOT NULL |
| avatar | TEXT | NOT NULL |
| role | VARCHAR(20) | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |

### user_role_guard

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | INTEGER | PK |
| version | INTEGER | NOT NULL |

### user_role_changes

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| actor | VARCHAR(128) | NOT NULL |
| target | VARCHAR(128) | NOT NULL |
| before_role | VARCHAR(20) | NOT NULL |
| after_role | VARCHAR(20) | NOT NULL |
| created_at | DATETIME | NOT NULL |

### product_categories

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

唯一约束（name）

索引（owner）

### products

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

索引（owner）

### product_orders

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| owner | VARCHAR(128) | NOT NULL |
| body_hash | VARCHAR(64) | NOT NULL |
| snapshot | JSON | NOT NULL |
| created_at | DATETIME | NOT NULL |

索引（owner, created_at）

### product_specs

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| product_id | VARCHAR(128) | NOT NULL |
| name | VARCHAR(100) | NOT NULL |
| price | NUMERIC(14, 2) | NOT NULL |
| minimum | NUMERIC(14, 2) | NOT NULL |
| stock | NUMERIC(14, 2) | NOT NULL |

唯一约束（product_id, name）

索引（product_id）

### purchase_intents

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

索引（owner）

### purchase_daily_sequences

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| day | DATE PK | 北京时间日期 |
| serial | INTEGER | 最后分配的收购单号。每天从 1 起，显示至少两位，撤回不回收，分级修改不递增 |

### purchase_daily_prices

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| day | DATE PK | 参考价生效日期 |
| prices | JSON | 1 至 4 级价格字符串数组，单位元/公斤 |
| version | INTEGER | 首次保存为 1 |
| actor | VARCHAR(128) | 最后修改人，仅内部保存 |
| updated_at | DATETIME | 最后保存 UTC 时间 |

### purchase_grade_batches

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| batch_no | VARCHAR(32) | PK |
| purchase_id | VARCHAR(128) | NOT NULL |
| grade | INTEGER | NOT NULL |
| weight | NUMERIC(8,2) | NOT NULL |
| price | NUMERIC(8,2) | NOT NULL |
| source | JSON | NOT NULL |
| actor | VARCHAR(128) | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

追溯沿用 0003，不增表或回填。以 batch_no 主键定位，关联 purchase_intents 判断撤回状态。按固定域标识、原 purchase_id 和完整 batch_no 确定性派生 tag，保留前 32 位摘要。历史批号可直接使用。不得修改这些标识或派生规则以免印好的码失效。网页仅取 source 中的 category、region、supplyDate，结合本级 grade、weight、batch_no 和 created_at。二维码图片不入库。

唯一约束（purchase_id, grade）。每条出售第一次保存分级时生成四行，新批号格式为 TD 加北京时间年月日、连字符、至少两位每日收购单号、连字符及 S1 至 S4。已有随机批号不改写。批号和来源快照 source 不随价格、重量或登记资料修改。source.enteredBy 和 source.enteredByRef 分别保存首次录入人展示名和内部账号摘要。actor 为最近操作人，不据此回填缺失的首次录入人。沿用 0003 的 JSON 字段，不新增迁移。金额按各级重量乘单价四舍五入至分后相加，不另存。旧记录在首次保存前没有分级行。

### purchase_status_events

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| purchase_id | VARCHAR(128) | NOT NULL |
| actor | VARCHAR(128) | NOT NULL |
| previous | VARCHAR(32) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| created_at | DATETIME | NOT NULL |

索引（purchase_id）

### lands

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

索引（owner）

### articles

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

索引（owner）

### experts

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

索引（owner）

### customer_service_settings

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

索引（owner）

### files

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| owner | VARCHAR(128) | NOT NULL |
| object_key | VARCHAR(512) | NOT NULL |
| mime | VARCHAR(64) | NOT NULL |
| size | INTEGER | NOT NULL |
| width | INTEGER | NOT NULL |
| height | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |

唯一约束（object_key）

索引（owner）

### file_references

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| file_id | VARCHAR(64) | NOT NULL |
| service | VARCHAR(40) | NOT NULL |
| record_id | VARCHAR(128) | NOT NULL |
| slot | VARCHAR(40) | NOT NULL |

唯一约束（file_id, service, record_id, slot）

索引（file_id）

### diagnosis_tasks

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| scope | VARCHAR(180) | NOT NULL |
| idem_key | VARCHAR(100) | NOT NULL |
| body_hash | VARCHAR(64) | NOT NULL |
| attempts | INTEGER | NOT NULL |
| lease_until | DATETIME | NULL |
| next_retry_at | DATETIME | NULL |
| deleted_at | DATETIME | NULL |
| id | VARCHAR(128) | PK |
| name | VARCHAR(200) | NOT NULL |
| status | VARCHAR(32) | NOT NULL |
| owner | VARCHAR(128) | NOT NULL |
| payload | JSON | NOT NULL |
| version | INTEGER | NOT NULL |
| created_at | DATETIME | NOT NULL |
| updated_at | DATETIME | NOT NULL |

索引（created_at）

唯一约束（owner, scope, idem_key）

索引（owner）

索引（status, lease_until）

### diagnosis_outbox

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| task_id | VARCHAR(128) | NOT NULL |
| available_at | DATETIME | NOT NULL |
| sent_at | DATETIME | NULL |
| lease_until | DATETIME | NULL |

索引（available_at）

索引（task_id）

### diagnosis_attempts

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| task_id | VARCHAR(128) | NOT NULL |
| number | INTEGER | NOT NULL |
| detail | JSON | NOT NULL |
| created_at | DATETIME | NOT NULL |

索引（task_id）

### purchase_idempotency

| 列名 | MySQL 类型 | 约束 |
| --- | --- | --- |
| id | VARCHAR(64) | PK |
| owner | VARCHAR(128) | NOT NULL |
| idem_key | VARCHAR(100) | NOT NULL |
| body_hash | VARCHAR(64) | NOT NULL |
| record_id | VARCHAR(128) | NOT NULL |

唯一约束（owner, idem_key）
