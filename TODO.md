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

| T10 | 外币口径修正：报关/收汇/进项发票/退税统一折算本位币 | 1000 USD 对 7200 CNY 恒判 mismatch | pgt_trade 19 例全过 | 已完成 |
| T11 | 单据影像档案 `pgt.document`（附件绑定 + 到期提醒） | 单据附件 0，报关/提单/合同无处挂 | 上传附件能在档案里按单据检索到 | 已完成 |
| T12 | 银行流水 CSV 导入 + 去重 | 银行流水单 0，对账纯手工 | 重复导入不产生重复流水 | 已完成 |
| T13 | 汇率中间价导入（100 外币折人民币口径） | 汇率靠手维护，口径易错 | 中间价 876 落库为 rate 1/8.76 | 已完成 |
| T14 | 数电票开票池 + 20 位号码校验 + CSV 导出 | 无任何开票登记 | 号码非法被拒、待开票可导出 | 已完成 |
| T15 | 单一窗口回执导入与状态回写 | 无回执表 | CSV 回执生成记录并挂到报关单 | 已完成 |
| T16 | 报关单审批（提交 → 财务复核 → 才可退税/结算） | 无审批，任何人都能出退税台账 | 未复核调用被 UserError 拦住 | 已完成 |
| T17 | 安装 hr_holidays / project / maintenance | 请假、项目核算、设备维护缺位 | 三模块 installed | 已完成 |
| T18 | 启用支付渠道（银行转账） | payment_provider 0 启用 | 门户发票可走转账 | 已完成 |
| T19 | 角色账号 + 复核组 | 仅 2 个内部账号 | finance/trade/warehouse 三账号可登录 | 已完成 |
| T20 | 自研固定资产（卡片 + 直线法月折旧 + 凭证） | account_asset 属企业版，源码不在 | 折旧按幂等生成且过账 | 已完成 |
| T21 | IQC 扩展：检验项目 / 不良处置 / COA 导出 | 只有整行判定，无检测项与处置 | 合格单可导出 COA CSV | 已完成 |
| T22 | HTTPS 终止（自签 + LaunchAgent） | 只有 http://8069 | https://127.0.0.1:8443 返回 303 | 已完成 |
| T23 | 备份恢复演练脚本 | 只验证了「能备份」 | 恢复后逐表条数一致 | 已完成 |
| T24 | 上线自检脚本 | 无上线前检查清单 | 一条命令给出 BLOCKER/WARN | 已完成 |
| T25 | 数据量压力抽样 | 单量 1–9，无性能结论 | 1000 单灌入 0.4s，80 行列表 <1ms | 已完成 |

| T26 | 单票利润看板：毛利 / 毛利率 / 资金占用天数，pivot + 月度柱图 | 四张自研表齐全却无决策指标 | 匹配前不显示毛利，A/B 路线口径各自正确 | 已完成 |
| T27 | 期初数据导入：往来单位 / 产品 / 期初库存 / 未结应收应付 | 上线首日只能手敲 Excel | 四类均可导入，重复行跳过 | 已完成 |
| T28 | 中文 PDF：报关单、综服结算单、COA（reportlab + Arial Unicode） | 无 wkhtmltopdf，QWeb PDF 不可用；中文会成方块 | PDF 页内中文正常、含利润与明细 | 已完成 |
| T29 | 权限负向验证：复核动作加 Python 层群组守卫 | 只靠视图 groups 隐藏按钮，RPC 可绕过 | 业务员调用复核/退税被 UserError 拦住 | 已完成 |
| T30 | 五表实操贯通：档案 / 银行流水 / 数电票 / 回执 / 资产 | 五张表全 0 条，功能未经真实流程验证 | 各表有数据，资产计提 19 期并过账 | 已完成 |

| T31 | 汇率补齐：USD/EUR/HKD/JPY 多期中间价（走导入向导） | 汇率仅 1 行，外币单无历史折算 | 10 行汇率，USD 0.1404 与中间价 711.52 对齐 | 已完成 |
| T32 | 备份异地副本（iCloud），失败只告警不阻断 | 备份与数据库同盘，盘坏即双丢 | 本地 11M + 云端同名副本 | 已完成 |
| T33 | 外部集成：JSON-RPC 实测 + 集成账号 | 无对外接口验证 | 接口可登录并读出报关单毛利 | 已完成 |
| T34 | 存量数据重算迁移（19.0.1.0.1） | 利润口径变更后历史行留脏值（99.5% 假毛利） | 迁移脚本重算，单据不全归零 | 已完成 |
| T35 | 客户自助门户：报关单/数电票查询 + PDF 下载 + token 分享 | 客户只能靠微信问进度 | 门户只见自己的单证，猜 id 与伪造 token 均 303 | 已完成 |
| T36 | 服务端只服务 pgt_erp + 门户 HTTP 冒烟脚本 | db_name 同时列 odoo_demo，匿名链接落到错库返 404 | `deploy/portal-smoke.sh` 六项全 PASS | 已完成 |
| T37 | 审计留痕：新建/改动/删除写 pgt.audit.log | 复核、退税、结算动作无操作人痕迹 | 只记变更字段，写同值不刷日志，22 用例通过 | 已完成 |
| T38 | 多主体 + 保税仓：香港离岸主体、HK/BND 仓、按主体隔离 | 单主体单仓，境内与离岸业务混账 | 香港主体可见 0 单、境内 8 单 | 已完成 |

## 外部依赖（需对方开通，不算系统缺口）

| 项 | 现状 | 开通后动作 |
| --- | --- | --- |
| 真实 SMTP 凭据 | 仍指向本地收件槽，`production-check.py` 报 1 个 BLOCKER | 跑 `deploy/smtp_setup.py` 并填环境变量 |
| 银企直连 | 已支持 CSV 导入；直连需银行开通 | 换成银行 API 轮询写 `account.bank.statement.line` |
| 税局数电票 API | 已支持开票池导出；开具需税局/服务商接口 | 接服务商后把返回号码回写 `pgt.cn.invoice` |
| 单一窗口申报 API | 已支持回执导入；申报仍在单一窗口端 | 开通后改为 API 拉取回执 |
| 正式 TLS 证书 | 自签证书仅供内网/开发 | 换 nginx/caddy + 正式证书 + HSTS |

## 运维对象

| 项 | 值 |
| --- | --- |
| Odoo 服务 | `launchctl kickstart -k gui/$(id -u)/local.odoo` |
| 邮件收件槽 | `local.odoo-smtp`（127.0.0.1:1025），邮件落 `odoo-data/mailbox/` |
| 每日备份 | `local.odoo-backup`（02:30），产物在 `odoo-backups/` |
| HTTPS 入口 | https://127.0.0.1:8443（自签，`local.odoo-https`） |
| 期初导入 | 芯片贸易 → 单证与本地化 → 期初数据导入 |
| 单票利润 | 芯片贸易 → 出口报关 → 单票利润 |
| 集成账号 | `api` / `Api@2026#Pgt`（JSON-RPC，测试用） |
| 异地备份 | `~/Library/Mobile Documents/com~apple~CloudDocs/pgt-erp-backups` |
| 上线自检 | `odoo-venv/bin/python deploy/production-check.py` |
| 恢复演练 | `deploy/restore-drill.sh` |
| 菜单中文重放 | `odoo-venv/bin/python deploy/i18n/apply_menu_overrides.py` |
| 开发管理员 | `pgt`（密码已重置为本轮开发口令，生产环境需再改） |
