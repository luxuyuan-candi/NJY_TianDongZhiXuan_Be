# 天冬智选设计文档索引

**1.0.11 · 2026-12-16**　微信小程序 [c0b4dab](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Fe/commit/c0b4dabfa33aef5fa905d79e1e81b7e670d5170b) · 后端 [188ad83](https://github.com/luxuyuan-candi/NJY_TianDongZhiXuan_Be/commit/188ad83b3a7a365815baf2917727de44ec5e8887)

版本号取自前端 package.json。这里记录源码行为，审核、正式上线和运行中镜像需分别核验。

| 文档 | 适用范围 | 后端仓库对应文件 |
| --- | --- | --- |
| [产品功能](product.md) | 用户流程、角色、字段、边界与验收 | — |
| [页面概图](pages.svg) | 五个导航入口、典型路径、共享页与管理入口 | — |
| [后端架构](architecture.md) | 服务边界、异步状态机、分级算法 | docs/architecture.md |
| [API 接口](api.md) | 契约、报文示例、61 个业务及内部方法与路径组合，另计探针 | docs/api.md |
| [数据库](database.md) | 19 张业务表、字段、索引及迁移 | docs/database.md |
| [部署运维](deployment.md) | 构建、更新顺序、检查和回滚 | docs/deployment.md |

## 版本变化

| 版本 | 小程序功能演进 |
| --- | --- |
| 1.0.11 | 强化智能辨别选中态，与未选中态区分，支持减少动效 |
| 1.0.10 | 我的四项统计、主要页面视觉更新、中央按钮上浮 |
| 1.0.9 | 标注图与明细逐根显示直径，提示临界值复核 |
| 1.0.8 | 采用五项导航，新增智能辨别、分级标注和个人辨别历史 |
| 1.0.7 | 订单详情与列表返回位置保留 |
| 1.0.6 | 购物车提交订单、查看本人历史 |
| 1.0.5 | 继续购物移入购物车总计框 |
| 1.0.4 | 商品详情内客服和购物车浮层，支持删除商品 |
| 1.0.3 | 搜索、继续购物入口、示例图和关于页优化 |
| 1.0.2 | 草本视觉更新、数量加减组件、个人页优化 |
| 1.0.1 | 微信身份、商品与出售、产业服务、病虫智诊及管理工具接入真实服务 |

## 页面清单

按前端 app.json 注册顺序列出。五个底部入口由 custom-tab-bar 实现。商品浮层与管理模式复用已有页面，不另计路由。

| 页面 | 路由 | 用途 |
| --- | --- | --- |
| 首页 | `pages/index/index` | 搜索、买卖、种植服务、产品、资讯、视频与关于 |
| 客服 | `pages/service/index` | 公司电话、微信、服务时间及说明 |
| 智能辨别 | `pages/grade/index` | 拍照或选图，进入辨别记录和结果 |
| 辨别记录 | `pages/grade-history/index` | 本人分级历史，分页查看 |
| 购物车 | `pages/cart/index` | 选中、加减、删除、合计、继续购物和提交 |
| 我的订单 | `pages/orders/index` | 按提交时间倒序，保持返回位置 |
| 订单详情 | `pages/order-detail/index` | 订单快照、明细、总额与复制单号 |
| 我的 | `pages/profile/index` | 资料卡、四项统计、常用工具、管理工作台 |
| 分类列表 | `pages/catalog/index` | 按类型浏览商品、资讯、土地或专家 |
| 内容详情 | `pages/detail/index` | 四类内容共用，商品含客服与购物车浮层 |
| 综合搜索 | `pages/search/index` | 全部与四个分类标签 |
| 出售信息 | `pages/sales/index` | 本人出售列表，管理模式用于收购 |
| 出售详情 | `pages/sale-detail/index` | 编辑、撤回、重新提交或管理联系状态 |
| 通用编辑 | `pages/editor/index` | 出售登记及管理员各类资料表单 |
| 病虫智诊 | `pages/diagnosis/index` | 选择 1–3 张图片并提交任务 |
| 诊断记录 | `pages/history/index` | 病虫历史，终态可删除 |
| 任务结果 | `pages/result/index` | 智诊与分级共用，轮询、预览、失败重试 |
| 个人资料 | `pages/account/index` | 头像、昵称、手机号 |
| 关于天冬智选 | `pages/info/index` | 静态公司与产业服务介绍 |
| 宣传视频 | `pages/video/index` | 从首页主图进入 |
| 管理列表 | `pages/admin/index` | 管理员维护商品、分类、土地、资讯和专家 |
| 人员管理 | `pages/users/index` | 超级管理员调整用户角色 |
| 演示设置 | `pages/demo/index` | 仅 mock 模式启用，真实环境关闭 |

## 维护与核验

每次新增、修改或移除功能，在同一任务中同步相关文档。更新索引变更记录，记录真实版本或标为待发布，核对前端 app.json、FastAPI 路由、SQLAlchemy 模型与 Alembic 迁移。后端四份对应文档保持内容一致。前端仓库 README.md 维护运行入口和验证命令。项目根目录 AGENTS.md 记录执行要求。

本次本地验证通过 23 条路由、28 个模板、43 项前端测试和 21 项后端测试。未做本次生产环境发布或真实图片精度评估。

仓库内产品文档和页面图分别保存为 product.md 和 pages.svg，维护时同步工作区原稿并核对相对链接。历史归档和外部参考模板仅在本地保留。
