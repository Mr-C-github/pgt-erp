# 第三方与许可证归档

商用交付前在此目录补充：

- Odoo Community Edition 版本号与镜像 digest（或私有镜像标签）
- `pip freeze` / 容器内 `pip list` 导出（部署用 venv 或 Docker 镜像）
- 额外安装的 **社区** Odoo 模块列表及各自 `license` 字段
- 字体、图标、CDN 资源来源与授权说明

自检：`COMMERCIAL=1 python3 deploy/production-check.py` 会校验 **无 OEEL/OPL 已装模块** 与 **pgt_* 均为 LGPL-3**。