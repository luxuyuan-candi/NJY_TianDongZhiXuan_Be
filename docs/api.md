# 天冬智选 API

基础地址：https://www.njwjxy.cn:30443/tiandong/api。JSON 请求；需要身份的请求携带 X-Openid（直接声明，无 Token）。成功格式 {data, requestId}，失败 {error:{code,message,fields?},requestId}，响应头 X-Request-Id。公开列表支持 page/pageSize/q，默认 20、最大 100，返回 {items,page,pageSize,total}。时间为 UTC ISO8601，金额和公斤数量为两位小数字符串。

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
| GET /admin/purchases、/admin/purchases/{id} | 管理员收购列表/详情 |
| PATCH /admin/purchases/{id}/status | {version,status}；待联系/洽谈中/已完成 |
| GET /customer-service；PATCH /admin/customer-service | 公开客服资料；管理员修改 phone/wechat/hours/description |
| POST /files/images | multipart 的 file、business；返回 fileId/url/objectKey/mimeType/size/width/height；身份必填，管理类图片要求管理员 |
| GET、POST /diagnoses；GET /diagnoses/{id} | 本人历史、提交、状态详情；POST {fileIds} 及 Idempotency-Key，返回 202 |
| POST /diagnoses/{id}/retry | 仅失败任务，带 Idempotency-Key，新建任务引用原图，返回 202 |
| DELETE /diagnoses/{id} | 本人终态任务逻辑删除，处理中返回 409 |

创建通常返回 201，重复幂等提交返回原结果；冲突 409，权限不足 403，不存在 404，字段校验 422，上传过大 413，不支持图片 415，依赖不可用 503。id 为服务端字符串，更新必须带当前 version，过期返回 VERSION_CONFLICT。

## 业务字段

- 商品：name/categoryId/origin/status/description/parameters/logistics/fileIds/specs。specs 为 [{id?,name,price,min,stock}]，最少 1 个、最多 30，规格名不重复，stock 可为 0，其余金额/公斤数须大于 0。修改已有规格保留其 id，删除规格后购物车项失效。
- 分类：name/description，名称唯一。
- 出售：name/category（鲜天冬或干天冬）/phone/weight/price/region（三段）/address/supplyDate（YYYY-MM-DD）/fileIds。状态待联系、洽谈中、已完成、已撤回；已完成只读，撤回后可编辑并重新提交。
- 土地：name/region/address/area/price/years/type（租赁/流转）/status（可咨询/已流转）/description/facilities/fileIds；面积为亩、价格为元/亩/年，年限正整数。
- 资讯：name/summary/body/status（发布/下架）/fileIds（封面）/bodyFileIds（正文图）。
- 专家：name/title/specialty/phone/wechat/description/fileIds，电话微信至少一项。
- fileIds 保存文件服务标识，images/bodyImages 为服务端装配的公开 URL，不将客户端 URL 直接作为上传文件保存。商品/出售/土地最多 9 张，资讯/专家封面最多 1 张，资讯正文最多 9 张，诊断 1～3 张；商品/出售/土地/资讯至少 1 张。
- 图片 PNG/JPEG/WebP，最大 10 MiB、4000 万像素；business 为 avatar/product/purchase/land/article/expert/diagnosis。

## 异步诊断

状态 QUEUED/RUNNING/SUCCEEDED/FAILED。前端在处理中每 3 秒查详情，离开页面停止，查询失败退避至 10 秒。结果含 name/basis/advice/model/generatedAt，失败含 error/errorCode。超时/临时错误最多共执行 3 次；用户重新诊断产生新 id/sourceTaskId，不覆盖原记录。SUCCEEDED 仅表示 AI 调用完成，不表示病害已确诊。

内部接口不设调用凭证：POST /internal/v1/users/ensure，GET /internal/v1/users/{openid}，POST /internal/v1/files/batch（最多 200）、/references。仅 ClusterIP 调用，公网 Ingress 不配置这些路径；Flannel 当前不强制执行 NetworkPolicy。每个服务内部 /openapi.json 提供机器可读定义，公网不暴露。

## 我的订单

- POST /tiandong/api/orders 携带 X-Openid 和 Idempotency-Key。items 包含 1 至 100 项，每项传 productId、specId、quantity（公斤）、price（元/公斤）。服务端复核上架状态、规格、起订量、库存及价格，逐行四舍五入到分再合计。订单线下处理，不扣库存。同一用户同一键重试返回原订单，变更请求内容返回 409。
- GET /tiandong/api/orders 携带 X-Openid，按时间倒序返回当前身份的 items 和 hasMore。page 从 1 开始，pageSize 默认 10，最多 50。
- 上线前执行 alembic upgrade head，授予 td_product 对 tiandong.product_orders 的 SELECT 和 INSERT 权限，更新商品服务及 /tiandong/api/orders 入口路由。

## 鲜天冬智能辨别

POST /tiandong/api/diagnoses/grade/tasks 使用 X-Openid 和 Idempotency-Key，fileIds 仅传一个已上传的 diagnosis 图片 ID。GET 同路径分页查本人辨别记录。GET /tiandong/api/diagnoses/{id} 查询状态，成功后返回 resultImage、measurements、counts，原图在 images。原病虫诊断列表排除分级任务。

部署时先更新 diagnosis-worker 再更新 diagnosis-service，复用诊断任务表、文件服务、队列和视觉模型配置。照片需白底俯拍，同平面放一把 0 至 2 厘米的完整毫米尺（21 条刻度线），每根分开。以轮廓最大内切圆直径估计最粗处，非鲜样品由视觉模型判别。受透视、阴影、遮挡和模型误判影响，临界值需实测复核。

分级复核策略：对多个对比度阈值校验刻度一致性。允许缺少最多两条不相邻的小刻度，必须保留五条半厘米主刻度。模型同时接收全景与编号特写，初判非鲜或不确定时独立复核，仅两次明确返回 other 才标 ×。结果冲突或仍不确定时提示重拍。确认样本的外观特征写入分类提示，不随程序保存或发送用户的历史照片。
