# 天冬智选API接口设计文档

1.0.18 · 小程序展示和录入按斤，追溯 HTML 的本级实收重量按斤。JSON 接口继续使用原单位，客户端读取时重量乘 2、单价除 2，提交时反向换算。例如 2.50 kg × 12.01 元/kg 在界面为 5.00 斤 × 6.005 元/斤，金额保持 30.03 元。

1.0.18 · 2026-12-26 · 统一按斤计量

1.0.16 · 2026-12-25 · 收购单号、种植基地、每日参考价和出售人查看分级

1.0.15 · 2026-12-20 · 收购批号二维码和微信扫码追溯

1.0.14 · 2026-12-20 · 收购分级、录入人、批号追溯及首页宣传素材更新

1.0.13 · 2026-12-17 · 直径估算优化及毫米显示

1.0.12 · 2026-12-17 · 新增鲜天冬第 4 档

原基线 1.0.11 · 2026-12-16 · 前端 c0b4dab · 后端 188ad83


基础地址：https://www.njwjxy.cn:30443/tiandong/api。除扫码 HTML 和二维码 PNG 外，使用 JSON 请求；需要身份的请求携带 X-Openid（直接声明，无 Token）。成功格式 {data, requestId}，失败 {error:{code,message,fields?},requestId}，响应头 X-Request-Id。公开列表支持 page/pageSize/q，默认 20、最大 100，返回 {items,page,pageSize,total}。时间为 UTC ISO8601，金额和公斤数量为两位小数字符串。

以下业务路径均相对基础地址。内部路径直接相对服务根地址。

## 接口

| 方法与路径 | 用途/权限 |
| --- | --- |
| POST /auth/login | {code}，后端用微信 AppID/AppSecret 交换身份，返回 {openid,user}，不返回 session_key |
| GET、PATCH /users/me | 个人信息；修改 name、phone、avatarFileId；禁止 role/id/openid |
| GET /admin/users；PATCH /admin/users/{openid}/role | 超级管理员；{role} 为普通用户/管理员/超级管理员；最后一位超级管理员不可降级 |
| GET /categories、/products、/lands、/articles、/experts | 公开列表，支持对应 /{id} 详情；商品仅上架、文章仅发布可见 |
| POST /products/batch-query | {ids:[商品ID]}，最多 100；返回 available 与最新规格商品，不泄露下架详情 |
| GET、POST /admin/categories、/admin/products、/admin/lands、/admin/articles、/admin/experts | 管理列表/创建；GET、PATCH 对应 /{id} 读取/更新；管理员 |
| GET、POST /purchases；GET、PATCH /purchases/{id} | 本人出售记录/创建/编辑；POST 必须 Idempotency-Key |
| POST /purchases/{id}/withdraw、/resubmit | 本人撤回/重新提交，{version} |
| GET /admin/purchases、/admin/purchases/{id} | 管理员收购列表和详情，返回分级及首次来源 |
| PATCH /admin/purchases/{id}/grades | 管理员按版本保存四级实收结果 |
| PATCH /admin/purchases/{id}/status | {version,status}；待联系/洽谈中/已完成 |
| GET /customer-service；PATCH /admin/customer-service | 公开客服资料；管理员修改 phone/wechat/hours/description |
| POST /files/images | multipart 的 file、business；返回 fileId/url/objectKey/mimeType/size/width/height；身份必填，管理类图片要求管理员 |
| GET、POST /diagnoses；GET /diagnoses/{id} | 本人历史、提交、状态详情；POST {fileIds} 及 Idempotency-Key，返回 202 |
| POST /diagnoses/{id}/retry | 仅失败任务，带 Idempotency-Key，新建任务引用原图，返回 202 |
| DELETE /diagnoses/{id} | 本人终态任务逻辑删除，处理中返回 409 |

创建通常返回 201，重复幂等提交返回原结果；冲突 409，权限不足 403，不存在 404，字段校验 422，上传过大 413，不支持图片 415，依赖不可用 503。id 为服务端字符串，通用资源编辑及出售状态操作必须带当前 version，个人资料、角色及客服配置不要求此字段，过期返回 VERSION_CONFLICT。

## 每日参考价

GET /purchases/prices/today 公开返回北京时间当日数据。管理员可通过 GET /admin/purchases/prices/{day} 指定 YYYY-MM-DD，PUT 同路径保存。返回 data 示例为 `{"date":"2026-12-20","version":1,"prices":["20.00","16.00","12.00","8.00"]}`。未发布时 version 为 0，prices 为空数组。写入请求仅需 version 和 prices，按 1 至 4 级顺序提供四个正数，单位元/公斤，最大 999999.99，最多两位小数。保存后版本加一，冲突返回 409，权限不足 403，非法日期或价格 422。

## 微信扫码追溯

保存分级及管理端列表、详情的 grades 每项均返回 qrUrl。首次生成和历史批号采用同一规则。二维码内容是详情页 HTTPS 地址。以下两个 GET 无需登录，直接返回内容，不使用 JSON 外层。

| 路径 | 响应 |
| --- | --- |
| /purchases/trace/{batch_no}/{tag} | 200 text/html。仅限本批号、类型、等级、本级最新重量、产地到区县、供货日期、分级日期（北京时间） |
| /purchases/trace/{batch_no}/{tag}/qr.png | 200 image/png。黑白二维码和可读批号 |

新批号如 TD20261220-01-S1。北京时间每日首次分级按单递增，四级共用最少两位单号，末段为 S1 至 S4。保留历史随机批号。batch_no 为完整大写批号，tag 为该批号专属的 32 位小写十六进制标识。不存在、格式错误或标识不匹配返回 404。已撤回返回 410。错误页不展示业务数据，图片错误为空响应。响应禁用缓存。个人出售接口不下发 qrUrl。

## 收购分级与检索

管理员列表在分页前按 q、supplyDate（YYYY-MM-DD）、status 取交集。q 对出售联系人、省市区县与详细地址连续文本、供货日期、批号取部分匹配，批号忽略大小写。列表按创建时间和 id 降序。状态可选待联系、洽谈中、已完成和已撤回。个人列表不返回分级。GET /purchases/{id} 校验所属用户后返回 ownerGrades，未录入为空数组，已录入仅含 grade、weight、price、amount。其他用户读详情返回 404。

未分级且未撤回的管理详情返回 pendingEnteredBy 供预览。首次保存由服务端读取当前管理员身份。请求体仅允许 version 和 grades，提交录入人字段会返回 422。保存响应、已分级的管理列表和详情返回只读 enteredBy（首次昵称或角色加 8 位识别码，旧记录无快照时为 null）。个人出售接口不返回这些字段，管理接口也不返回内部录入人账号引用。

PATCH /admin/purchases/{id}/grades 请求示例

```json
{
  "version": 2,
  "grades": [
    {"grade": 1, "weight": "12.50", "price": "20.00"},
    {"grade": 2, "weight": "8.00", "price": "16.50"},
    {"grade": 3, "weight": "0.00", "price": "0.00"},
    {"grade": 4, "weight": "2.00", "price": "5.00"}
  ]
}
```

grade 为 1–4 的整数，各一次。weight（公斤）和 price（元/公斤）为非负十进制数，最多六位整数、两位小数。至少一项重量为正，有重量的等级必须填正单价。零重量等级也分配批号。每行仅接受这三个字段。

成功时 data 返回 id、version、updatedAt、batchSource 和 grades。batchSource 记录首次分级时的 name、category、region、address、supplyDate。grades 按等级升序，每项含 grade、weight、price、amount（元，四舍五入到分）、batchNo 和 qrUrl（只读的二维码 PNG 绝对地址）。例中共 22.50 公斤，合计 392.00 元。管理员列表和详情尚未录入时 grades 为空数组，无 batchSource。

非管理员返回 403，记录不存在返回 404。已撤回返回 409 STATE_CONFLICT，旧版本返回 409 VERSION_CONFLICT，需重新加载。参数错误返回 422。已完成记录允许补录和纠正。服务端保留每级首次批号，不接受客户端指定批号。

## 业务字段

- 商品：name/categoryId/origin/status/description/parameters/logistics/fileIds/specs。specs 为 [{id?,name,price,min,stock}]，最少 1 个、最多 30，规格名不重复，stock 可为 0，其余金额/公斤数须大于 0。修改已有规格保留其 id，删除规格后购物车项失效。
- 分类：name/description，名称唯一。
- 出售：name/category（鲜天冬或干天冬）/phone/weight/price/region（三段）/address/supplyDate（YYYY-MM-DD）/fileIds。状态待联系、洽谈中、已完成、已撤回；已完成只读，撤回后可编辑并重新提交。
- 种植基地沿用 /lands。手工创建必填 name、region（省市区县三段）、operator、area（亩）、contact、phone。fileIds 可选。保存后状态为已登记。管理端显示 needsUpdate 待补全标记，公开端仅显示已登记资料，含已填写的联系人及电话。
- 清单导入的基地含只读 directory（sequence、source、date、remark、illustrationId）。通过普通创建或更新请求无法设置此标记。此类记录 area 为含单位的面积原文，允许空字符串，operator、contact、phone 亦可为空。填写电话时仍须校验。illustrated 表示当前图片含生成的示意图。
- 资讯：name/summary/body/status（发布/下架）/fileIds（封面）/bodyFileIds（正文图）。
- 专家：name/title/specialty/phone/wechat/description/fileIds，电话微信至少一项。
- fileIds 保存文件服务标识，images/bodyImages 为服务端装配的公开 URL，不将客户端 URL 直接作为上传文件保存。商品/出售/种植基地最多 9 张，资讯/专家封面最多 1 张，资讯正文最多 9 张，诊断 1～3 张；商品/出售/资讯至少 1 张。
- 图片 PNG/JPEG/WebP，最大 10 MiB、4000 万像素；business 为 avatar/product/purchase/land/article/expert/diagnosis。

## 异步诊断

状态 QUEUED/RUNNING/SUCCEEDED/FAILED。前端在处理中每 3 秒查详情，离开页面停止，查询失败退避至 10 秒。结果含 name/basis/advice/model/generatedAt，失败含 error/errorCode。超时/临时错误最多共执行 3 次；用户重新诊断产生新 id/sourceTaskId，不覆盖原记录。SUCCEEDED 仅表示 AI 调用完成，不表示病害已确诊。

内部接口不设调用凭证：POST /internal/v1/users/ensure，GET /internal/v1/users/{openid}，POST /internal/v1/files/batch（最多 200）、/references。仅 ClusterIP 调用，公网 Ingress 不配置这些路径；Flannel 当前不强制执行 NetworkPolicy。每个服务内部 /openapi.json 提供机器可读定义，公网不暴露。

## 我的订单

- POST /orders 携带 X-Openid 和 Idempotency-Key。items 包含 1 至 100 项，每项传 productId、specId、quantity（公斤）、price（元/公斤）。服务端复核上架状态、规格、起订量、库存及价格，逐行四舍五入到分再合计。订单线下处理，不扣库存。同一用户同一键重试返回原订单，变更请求内容返回 409。
- GET /orders 携带 X-Openid，按时间倒序返回当前身份的 items 和 hasMore。page 从 1 开始，pageSize 默认 10，最多 50。
- 上线前执行 alembic upgrade head，授予 td_product 对 tiandong.product_orders 的 SELECT 和 INSERT 权限，更新商品服务及 /tiandong/api/orders 入口路由。

## 鲜天冬智能辨别

POST /diagnoses/grade/tasks 使用 X-Openid 和 Idempotency-Key，fileIds 仅传一个已上传的 diagnosis 图片 ID。新任务返回 202，data 包含 id、kind、status、attempts、nextRetryAt 及原图信息。GET 同路径分页查本人辨别记录。GET /diagnoses/{id} 查询状态，成功后返回 resultImage、measurements、counts，原图在 images。原病虫诊断列表排除分级任务。

部署时先更新 diagnosis-worker 再更新 diagnosis-service，复用诊断任务表、文件服务、队列和视觉模型配置。照片需白底俯拍，同平面放一把 0 至 2 厘米的完整毫米尺（21 条刻度线），每根分开。以轮廓最大内切圆直径估计最粗处，非鲜样品由视觉模型判别。受透视、阴影、遮挡和模型误判影响，临界值需实测复核。

分级复核策略：对多个对比度阈值校验刻度一致性。允许缺少最多两条不相邻的小刻度，必须保留五条半厘米主刻度。模型同时接收全景与编号特写，初判非鲜、不确定或疑似异形、断根时独立复核，仅两次明确返回 other 才标 ×。结果冲突或仍不确定时提示重拍。确认样本的外观特征写入分类提示，不随程序保存或发送用户的历史照片。

## 客户端与服务端约定

收购管理优先使用服务端日期和状态筛选。旧服务列表项没有 grades，且只处理 q 与分页。指定日期或状态时，若发现旧响应或不匹配的记录，小程序对候选记录按 supplyDate 和 status 精确匹配。多页时用关键词（无关键词时用日期）缩小范围，按每页 100 条遍历，再按每页 20 条展示。仅在本次查询中保留匹配记录，重新筛选后丢弃。此兼容逻辑不提供旧服务缺少的批号写入功能。

| 场景 | 契约 |
| --- | --- |
| 综合搜索 | 客户端合并商品、资讯、土地和专家的公开分页结果，再按标签及关键字筛选 |
| 购物车 | 设备本地保存，按最多 100 个商品 ID 分批查询有效性。同规格先合并，无云购物车接口 |
| 提交订单 | Idempotency-Key 去除首尾空白后 1–100 字符。重复规格拒绝。CART_CHANGED 要求刷新购物车，IDEMPOTENCY_CONFLICT 要求重新确认 |
| 订单详情 | 复用列表条目，缺失时按页查找对应 id，无 GET /orders/{id} |
| 个人统计 | 订单按 pageSize=50 累加到 hasMore 为假，有 total 时可直接取值。出售、诊断、辨别各查第 1 页、pageSize=1 取 total |
| 历史记录 | GET /diagnoses 默认返回病虫任务，含旧记录。辨别用 /diagnoses/grade/tasks。两者默认每页 20、最大 100，排除软删除，详情、失败重试和终态删除共用 |
| 任务错误 | RULER 检查尺子，LAYOUT 分开样品，UNCLEAR 均匀布光重拍，AI_NOT_CONFIGURED 联系管理员。任务失败查 status、errorCode、error，区别于 HTTP 请求失败 |

### 订单报文示例

POST /orders 请求体，示例 ID 仅用于说明。

```json
{"items":[{"productId":"p1","specId":"s1","quantity":"2.50","price":"12.50"}]}
```

响应的 data 与历史 items 中单个对象结构一致。

```json
{
  "id":"0123456789ABCDEF01234567","createdAt":"2026-12-16T02:00:00.000Z",
  "status":"已提交","total":"31.25",
  "items":[{"productId":"p1","specId":"s1","name":"鲜天冬","specName":"精选","quantity":"2.50","price":"12.50","amount":"31.25"}]
}
```

### 辨别成功数据节选

```json
{
  "kind":"grade","status":"SUCCEEDED","numbered":true,
  "images":["https://example.org/source.jpg"],"resultImage":"https://example.org/result.jpg",
  "resultFileId":"result-1","pixelsPerCm":100,
  "measurements":[{"grade":"2","diameterCm":1.25,"diameterMm":13,"x":120,"y":240},{"grade":"4","defect":"broken","diameterCm":1.8,"diameterMm":18,"x":210,"y":285},{"grade":"×","diameterCm":null,"x":310,"y":320}],
  "counts":{"1":0,"2":1,"3":0,"4":1,"×":1}
}
```

1.0.12 的分级结果中，counts 增加字符串键 "4"，无此类样品返回 0。历史数据无此键时表示当时未检查该档。grade 为 "4" 的样品保留直径并增加 defect，取 irregular（异形）、broken（断根）或 both（两者兼有），其他档不返回此字段。仅确认鲜品后按形态优先判 4，非鲜仍标 ×。提交、详情、历史和重试路径不变。

measurements 数组下标加一对应新标注图编号。坐标单位为处理图像像素，原点在左上。grade 为字符串，diameterCm 保留原有三位小数精度或 null。新增 diameterMm 为原始估计直接四舍五入后的整数毫米，供 1–4 级显示使用。非鲜样品无该字段。客户端优先用 diameterMm 除以 10 显示一位小数，旧记录回退至 diameterCm。以服务端 grade 为准，不能从已舍入直径反推等级。旧结果缺少 numbered 时不假设图片已有编号。

## 路由核对表

从七个 FastAPI 应用的 OpenAPI 提取。每个服务另有 GET /health/live 和 GET /health/ready，内部访问。下表省略业务前缀 /tiandong/api，保留内部完整路径。

| 服务 | 方法 | 路径 |
| --- | --- | --- |
| auth | POST | `/auth/login` |
| user | POST | `/internal/v1/users/ensure` |
| user | GET | `/internal/v1/users/{openid}` |
| user | GET, PATCH | `/users/me` |
| user | GET | `/admin/users` |
| user | PATCH | `/admin/users/{openid}/role` |
| product | POST, GET | `/orders` |
| product | POST | `/products/batch-query` |
| product | GET | `/categories` |
| product | GET | `/categories/{id}` |
| product | POST, GET | `/admin/categories` |
| product | PATCH, GET | `/admin/categories/{id}` |
| product | GET | `/products` |
| product | GET | `/products/{id}` |
| product | POST, GET | `/admin/products` |
| product | PATCH, GET | `/admin/products/{id}` |
| purchase | POST | `/purchases/{id}/withdraw` |
| purchase | POST | `/purchases/{id}/resubmit` |
| purchase | PATCH | `/admin/purchases/{id}/status` |
| purchase | PATCH | `/admin/purchases/{id}/grades` |
| purchase | GET | `/purchases/prices/today` |
| purchase | GET, PUT | `/admin/purchases/prices/{day}` |
| purchase | GET | `/purchases/trace/{batch_no}/{tag}` |
| purchase | GET | `/purchases/trace/{batch_no}/{tag}/qr.png` |
| purchase | GET, POST | `/purchases` |
| purchase | GET, PATCH | `/purchases/{id}` |
| purchase | GET | `/admin/purchases` |
| purchase | GET | `/admin/purchases/{id}` |
| industry | GET | `/customer-service` |
| industry | PATCH | `/admin/customer-service` |
| industry | GET | `/lands` |
| industry | GET | `/lands/{id}` |
| industry | POST, GET | `/admin/lands` |
| industry | PATCH, GET | `/admin/lands/{id}` |
| industry | GET | `/articles` |
| industry | GET | `/articles/{id}` |
| industry | POST, GET | `/admin/articles` |
| industry | PATCH, GET | `/admin/articles/{id}` |
| industry | GET | `/experts` |
| industry | GET | `/experts/{id}` |
| industry | POST, GET | `/admin/experts` |
| industry | PATCH, GET | `/admin/experts/{id}` |
| diagnosis | POST, GET | `/diagnoses/grade/tasks` |
| diagnosis | POST, GET | `/diagnoses` |
| diagnosis | GET, DELETE | `/diagnoses/{id}` |
| diagnosis | POST | `/diagnoses/{id}/retry` |
| file | POST | `/files/images` |
| file | POST | `/internal/v1/files/batch` |
| file | POST | `/internal/v1/files/references` |
