运行 IMAGE=<镜像标签> NODE_NAME=<节点名> DATA_ROOT=/data/tiandong python scripts/render_k8s.py 生成部署清单。真实 Secret 从仓库之外的本地私密文件注入。PV 使用 Retain；禁止将其他项目 PV 或 PVC 改绑给本项目。
