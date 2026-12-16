运行 IMAGE=<镜像标签> NODE_NAME=<节点名> DATA_ROOT=/data/tiandong python scripts/render_k8s.py 生成部署清单。真实 Secret 从仓库之外的本地私密文件注入。PV 使用 Retain；禁止将其他项目 PV 或 PVC 改绑给本项目。

## 1.0.11 部署核对

先核对 Alembic 0002、订单表权限和各组件镜像。分级任务变更先更新 Worker，再更新诊断 API。清单生成后按实际变更范围应用，核对健康检查与镜像版本。详见[部署运维](../docs/deployment.md)。
