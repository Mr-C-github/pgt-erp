# pgt-erp 待办跟踪

更新：2026-12-02 · 依据上一轮「已实现 / 待完善」盘点

状态说明：`未开始` / `进行中` / `已完成` / `阻塞`（附原因）

## P0

| 编号 | 事项 | 证据 | 验收 | 状态 |
| --- | --- | --- | --- | --- |
| T01 | 本地 SMTP 收件槽 + Odoo 发件服务器配置 | ir_mail_server 0 条，邀请/门户/单据邮件全部发不出 | 发出测试邮件能在本地收件目录看到 | 已完成 |
| T02 | pgt_trade 补单元测试（三单匹配、A 退税计税、B 综服对账） | pgt_trade 无 tests 目录，pgt_industry 有 6 个 | 至少 8 个测试通过 | 已完成 |
| T03 | B 综服代理路径端到端实跑 | pgt_agent_statement 0 条，两个按钮无测试覆盖 | 造一条结算单走完待对账到已对账 | 已完成 |
| T04 | 报关单 CSV 导入向导 | 报关单 41 字段全手录，无导入 | 样例 CSV 导入后三单状态自动算出 | 已完成 |

## P1

| 编号 | 事项 | 证据 | 验收 | 状态 |
| --- | --- | --- | --- | --- |
| T05 | 安装 hr + hr_expense | 两模块未装，报关费运费差旅无报销单 | 能建员工与报销单 | 已完成 |
| T06 | 安装 crm | crm 未装，商机与报价历史断档 | 商机转报价可用 | 已完成 |
| T07 | 安装 mrp | mrp 未装，委外加工与封装测试无 BOM | 能建 BOM 与工单 | 已完成 |

## P2

| 编号 | 事项 | 证据 | 验收 | 状态 |
| --- | --- | --- | --- | --- |
| T08 | 定时备份脚本 | data_dir 无备份任务 | 每日 pg_dump 加附件归档 | 已完成 |
| T09 | 清理界面英文残留 | Apps 与部分设置项仍为英文 | 主菜单无英文 | 已完成 |

## 备注

- P0 不依赖新模块，可当天落地；P1 需要 `-i` 安装模块，会改动菜单与权限。
- 本地模型已用于把盘点条目结构化为 JSON（入 462 / 出 776 tok），未参与判断。

## 完成记录

| 编号 | 落地内容 | 验证方式 |
| --- | --- | --- |
| T01 | `deploy/dev-smtp-sink.py`（纯标准库收件槽，1025 端口）+ `local.odoo-smtp` LaunchAgent + `ir.mail_server` 指向 127.0.0.1:1025 | 测试邮件 `state=sent`，`.eml` 落到 `odoo-data/mailbox/` |
| T02 | `pgt_trade/tests/`（11 个用例：三单匹配 4、退税 3、综服 4）+ 修 `action_reconcile` 抛异常导致状态回滚的问题 | `--test-tags /pgt_trade` → 15 个用例 0 failed（含导入 4 个） |
| T03 | 真实数据跑通 B 路线：报关单 `EXP/2026/0013` → 结算单 `AGT/2026/0004`（费 50、应结 9950）→ 实结 9910 → `已对账` | 库内 `pgt_agent_statement` 1 条 `reconciled`，差额 -40 在 1% 容差内 |
| T04 | `pgt.declaration.import` 向导：CSV 按报关单号聚合、列名与数值强校验、B 路线必填综服；菜单「芯片贸易 › 出口报关 › 导入报关单」 | 4 个导入用例通过；菜单记录 314 已生成 |
| T05 | 安装 `hr` + `hr_expense`；建「报关费」费用类目（`can_be_expensed`），跑通报销单 | 报销单 1200 元 → `action_submit` 后 `approved`，员工档案 1 条 |
| T06 | 安装 `crm` + `sale_crm`；卸载会连外网 IAP 的 `crm_iap_mine` | 商机「HK 客户 MCU 询价」`action_sale_quotations_new()` → `sale.order` 表单 |
| T07 | 安装 `mrp`；用现有两颗 MCU 建 BOM 与工单 | BOM 1 行（GD32×4）；工单 `WH/MO/00001` 确认后组件用量 40 |
| T08 | `deploy/backup.sh`（pg_dump -Fc + filestore，保留 7 份）+ `local.odoo-backup`（每日 02:30） | 手工试跑生成 9.1M 备份目录 |
| T09 | 菜单中文：283 条映射固化到 `deploy/i18n/zh_CN_menu_overrides.json`，`apply_menu_overrides.py` 可重放 | `load_menus` 191 节点全中文，仅留 `root` 内部节点与 A/B 路线字母 |
| T10 | 外币口径修正：报关/收汇/进项发票/退税全部换算本位币后再比对，新增 `tests/test_currency.py` 4 例 | `pgt_trade` 19 例全过；USD 单 1000 报关对 7200 收汇不再误判 mismatch |

## 运维对象

| 项 | 值 |
| --- | --- |
| Odoo 服务 | `launchctl kickstart -k gui/$(id -u)/local.odoo` |
| 邮件收件槽 | `local.odoo-smtp`（127.0.0.1:1025），邮件落 `odoo-data/mailbox/` |
| 每日备份 | `local.odoo-backup`（02:30），产物在 `odoo-backups/` |
| 菜单中文重放 | `odoo-venv/bin/python deploy/i18n/apply_menu_overrides.py` |
| 开发管理员 | `pgt`（密码已重置为本轮开发口令，生产环境需再改） |
