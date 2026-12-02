# 碰个头 ERP（Odoo 19.0 二次开发）

基于 Odoo 19.0 Community 自建，芯片贸易场景：采购 → IQC → 批号 → 销售 → 交付 → 报关 → 退税。

## 结构

```
addons/pgt_trade        报关单、退税、代理对账单
addons/pgt_industry     行业基础数据
custom_addons/          自研模块（addons_path 第三级）
deploy/                 odoo.conf.example、launchd 启动项
```

## 本地运行

```bash
python3 -m venv ~/odoo-venv && ~/odoo-venv/bin/pip install -r requirements.txt
cp deploy/odoo.conf.example odoo.conf   # 填数据库密码与 admin_passwd
~/odoo-venv/bin/python odoo-bin -c odoo.conf
```

`addons_path` 必须包含 `addons`、`odoo/addons`、`custom_addons` 三级。

## 与上游同步

上游为 `odoo/odoo` 的 `19.0` 分支，本仓**不保留其提交历史**（浅克隆无法推送到 GitHub），
同步按三方合并做：

```bash
git fetch upstream 19.0 --depth 1
git diff upstream/19.0 --stat                # 看本仓与上游的差异
git diff upstream/19.0 > /tmp/ours.patch     # 留底
git merge --allow-unrelated-histories upstream/19.0   # 冲突时以本仓改动为准
```

`addons_path` 必须包含 `addons`、`odoo/addons`、`custom_addons` 三级。

- 精简：移除 665 个语种中除 `zh_CN` 外的 20,063 个 `.po` 与全部 `tests`（省 912 MB）
- 汉化：数据库管理页、404 页、大写锁定提示、主密码错误提示改为中文
- 补译：35 个模块的 `zh_CN.po` 新增 441 条译文
- 自研：`custom_addons/` 两个模块

## 许可

上游代码遵循 LGPL-3，保留原版权声明；`custom_addons/` 为自有代码。
