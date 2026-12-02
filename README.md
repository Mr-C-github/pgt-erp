# pgt-erp

面向芯片贸易的全流程 ERP：询价采购 → 到货检验（IQC）→ 批次入库 → 销售出库 → 应收应付 → 出口报关 → 退税申报 → 代理对账。

## 功能范围

| 模块 | 说明 |
| --- | --- |
| 采购管理 | 询价单、采购订单、到货质检、供应商价格表 |
| 库存管理 | 多仓库、多库位、批次/序列号追溯、计量单位换算 |
| 销售管理 | 报价单、销售订单、交货单、价格表与折扣 |
| 财务会计 | 多币种、日记账、应收应付、中国会计准则科目表 |
| 出口报关 | 报关单单据、三单匹配（报关 / 采购发票 / 到货）、报关金额容差校验 |
| 退税申报 | 按采购成本 × 加权 HS 退税率计算退税额，生成退税台账 |
| 代理对账 | 代理服务费结算、对账单生成与审批 |
| 行业主数据 | 芯片型号、封装、品牌、HS 编码、进出口监管条件 |

## 技术栈

- 后端：Python 3.12 / PostgreSQL 16
- 前端：OWL 组件框架（浏览器端渲染，无需额外构建服务）
- 报表：QWeb PDF 引擎
- 部署：单机 systemd / launchd 常驻，Nginx 反向代理 + HTTPS

## 目录结构

```
addons/            业务模块，含报关、退税、行业主数据
custom_addons/     项目自有模块（pgt_trade、pgt_industry）
odoo/              框架核心与基础模块
deploy/            配置文件样例与常驻服务定义
```

## 安装

```bash
python3 -m venv ~/odoo-venv
~/odoo-venv/bin/pip install -r requirements.txt

createdb pgt_erp
cp deploy/odoo.conf.example odoo.conf     # 填数据库密码与 admin_passwd

~/odoo-venv/bin/python odoo-bin -c odoo.conf -d pgt_erp -i base --stop-after-init
~/odoo-venv/bin/python odoo-bin -c odoo.conf -d pgt_erp -i pgt_trade,pgt_industry
```

启动：

```bash
~/odoo-venv/bin/python odoo-bin -c odoo.conf
```

访问 `http://127.0.0.1:8069`，首次登录用 `admin` / `admin`，进入后立即改密码。

## 配置要点

- `addons_path` 需包含 `addons`、`odoo/addons`、`custom_addons` 三级
- `db_name` 列多个库时用逗号分隔
- 生产环境关闭 `list_db`，并设置强 `admin_passwd`
- 中文界面：用户语言设为 `zh_CN`；匿名页语言跟随浏览器 `Accept-Language`

## 日常运维

| 操作 | 命令 |
| --- | --- |
| 备份 | 数据库管理页 `/web/database/manager` → 备份，或 `pg_dump` |
| 升级模块 | `odoo-bin -c odoo.conf -d pgt_erp -u <module>` |
| 重载翻译 | `odoo-bin shell -d pgt_erp` 内调用 `_load_module_terms([...], ['zh_CN'])` |
| 释放磁盘 | 清理 `data_dir/filestore` 下已删除附件 |

## 许可

本项目基于 Odoo Community 19.0（LGPL-3）构建，上游版权声明见 `LICENSE`、`COPYRIGHT`。
`custom_addons/` 下的业务模块为自有代码。
