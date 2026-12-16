# 商用交付就绪清单（Odoo 19 CE + pgt_*）

面向「给客户做私有化 / 托管运维」时的最低标准。技术自检脚本与法务/合同项分开：本节 **P0** 可由仓库脚本自动验，**P1/P2** 需在交付前人工勾选。

## 一条命令自检

| 环境 | 命令 |
|------|------|
| **本机 / 库内状态** | `python3 deploy/production-check.py` |
| **商用严格模式** | `COMMERCIAL=1 python3 deploy/production-check.py` |
| **壳层冒烟** | `bash deploy/pgt-nav-accept.sh` |
| **白标冒烟** | `bash deploy/branding-accept.sh` |
| **商用收口** | `bash deploy/commercial-bootstrap.sh` |
| **ECS 外围** | `DOMAIN=erp.example.com ODOO_CONF=/mnt/erp/odoo.conf bash deploy/prod/preflight.sh` |
| **现网升级** | `peng-ge-tou/server/scripts/deploy-erp-upgrade.sh`（需 `PG_PASS`） |

`COMMERCIAL=1` 会把弱口令、未开 `proxy_mode`/`workers`/`dbfilter`、审计长期无写入等从 WARN 升为 **BLOCKER**。

---

## P0 — 白标与对外触点

- [ ] 已安装 **`pgt_branding`**（去 Powered by Odoo、统一 `<title>`、登录页 LGPL 一行声明）。
- [ ] `pgt.product_title` / 公司 logo / `web.base.url` 与正式域名一致（`production-check` 商用模式）。
- [ ] `bash deploy/branding-accept.sh` 通过；门户 PDF/邮件页脚无 odoo.com（人工抽验）。
- [ ] 报关单 **「重置门户分享链接」** 已培训业务员（token 泄露应急）。

## P0 — 许可与产品边界

- [ ] 交付形态已书面确认：**托管 SaaS** vs **可安装私有化**（LGPL 义务不同，找法务定稿）。
- [ ] 运行栈为 **Odoo Community**；`production-check` **无 OEEL/OPL 已装模块**。
- [ ] 对外品牌不暗示「官方 Odoo」；界面/合同使用自有产品名。
- [ ] 全部 `pgt_*` 模块 `__manifest__.py` 中 `license: LGPL-3`（脚本自动验）。
- [ ] 第三方依赖清单（Python/npm 镜像与社区模块）有归档位置：`deploy/licenses/`（SBOM 按需补充）。

## P0 — 安全与隔离

- [ ] `list_db = False`；`/web/database/manager` 对外 403/404（`preflight.sh`）。
- [ ] `admin_passwd` 强口令；不进 Git（仅 `odoo.conf` / 密钥管理）。
- [ ] `dbfilter` 绑定生产库名；`proxy_mode = True`；`workers >= 1`（生产）。
- [ ] `auth_signup.invitation_scope` 不为 `b2c`（禁止开放自助注册后门）。
- [ ] 门户单证 **ir.rule** 含 `commercial_partner_id`；多公司模型 **company_ids** 规则齐备（`production-check`）。
- [ ] 未安装 IAP 挖掘类模块（`crm_iap_mine` 等）。
- [ ] SSH / Odoo 端口仅内网或白名单；8069 不直接对公网（Docker 映射 `127.0.0.1:8070` + nginx）。
- [ ] nginx：**登录 + xmlrpc/jsonrpc 限流**、HSTS、X-Frame-Options（`deploy/prod/nginx/`）。
- [ ] **auth_passkey** 未安装；系统管理员 **≤3**；无 **demo/test** 支付渠道启用（`production-check`）。
- [ ] 门户 `access_token` 链接视为密码；代理日志避免记录 query string（运维约定）。

## P0 — 工程可重复安装

- [ ] 复核组定义在 **`pgt_trade`**，源码树无 `pgt_ext.group_approver` 引用（避免全新库循环依赖；**勿再依赖**历史 patch）。
- [ ] 自研包打 tar：`custom_addons/pgt_{trade,ext,asset,industry,intercompany,portal,nav,branding}`。
- [ ] 升级顺序：解压 addons → `-u` 全量 `pgt_*`；**首次**环境需 `-i pgt_nav`。
- [ ] Odoo 镜像 **钉版本**（如 `odoo:19.0` + digest 或私有镜像），禁止生产无声 `pull latest`。

## P0 — 备份与恢复

- [ ] 逻辑备份 + filestore **成对**；财务场景配置 WAL/基备（见 `peng-ge-tou/server/scripts/backup-erp.sh`）。
- [ ] 定时任务退出码正常（非仅「备份文件存在」；macOS 注意 launchd 读 `~/Documents` 权限）。
- [ ] 每季度做一次 **恢复演练**（`deploy/restore-drill.sh` 或 ECS 等价流程），记录 RPO/RTO。

## P1 — 业务验收（芯片外贸）

- [ ] 角色矩阵：`deploy/setup_role_matrix.py` + `release-check-roles.py` 通过。
- [ ] 报关单审批 → 退税/综服链路；多主体科目与汇率（`production-check` 多公司段）。
- [ ] 合同免责：系统为**记录与流程**，税务/海关效力以主管机关与客户人工复核为准。
- [ ] 全电发票 / 金税若不在范围，方案单列第三方对接，不默认 CE 自带。

## P1 — 运维与 SLA 附件

- [ ] 变更日志：各 `pgt_*` `version` 与发布说明。
- [ ] 管理员手册：备份恢复、模块升级、用户与组。
- [ ] 监控：容器 health、磁盘、备份日志、HTTPS 证书剩余天数（`preflight.sh`）。

## P2 — 法务与数据

- [ ] 数据处理协议（客户主数据、联系人、门户账号）。
- [ ] 员工/外包 **著作权** 与定制归属条款。
- [ ] 演示环境使用**脱敏库**，禁止生产 PG 直连公网 demo。

---

## 发布流水线（建议）

```
git 定版 → production-check (+ COMMERCIAL=1) → pgt-nav-accept → tar addons
    → scp ECS → backup-erp → deploy-erp-upgrade.sh → docker healthy
    → preflight.sh(DOMAIN) → 客户验收签字
```

## 历史说明

2026-12 之前现网曾使用 `/root/pgt-addons-依赖修复.patch`；**2026-12-16 起**组定义已并入 `pgt_trade` 源码，新交付**不再需要**该补丁。旧环境若在 DB 中仍为 `pgt_ext.group_*` 外部 ID，升级 `-u pgt_trade,pgt_ext` 即可与现树对齐。