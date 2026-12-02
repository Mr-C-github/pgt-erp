"""关掉登录页上的死入口，并清掉讨论里的机器人测试会话。

口径（2026-12-02）：
  1) 登录页「还没有账户？」——`_get_signup_invitation_scope()` 默认取
     `auth_signup.invitation_scope`，本库是 b2c，等于自助注册是**开着**的：
     任何人访问 /web/signup?db=pgt_erp 都能建账号。但公司实际是「客户由业务建」
     （portal_a 是手工建的），所以自助注册既用不上又是安全口子。改成 b2b。
  2) 「管理数据库」链接由 list_db 控制，见 odoo.conf（本脚本不改配置）。
  3) 讨论里的 OdooBot / TmpCheck 会话是装库时的测试残留，没人用，归档掉。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/trim_login_and_discuss.py
"""

P = env["ir.config_parameter"].sudo()
before = P.get_param("auth_signup.invitation_scope")
if before != "b2b":
    P.set_param("auth_signup.invitation_scope", "b2b")
    env.cr.commit()   # shell 退出不自动提交，漏了这一行等于没改
    print("OK   自助注册关闭：invitation_scope %s → b2b" % before)
else:
    print("SKIP 自助注册已是 b2b")

# 保留真在用的两个频道，其余含 OdooBot / TmpCheck 的测试会话归档
KEEP = {"全员公告", "管理员频道"}
junk = env["discuss.channel"].search([]).filtered(lambda c: c.name not in KEEP)
if junk:
    junk.action_archive()
    env.cr.commit()
    print("OK   归档测试会话 %d 个：%s" % (len(junk), "、".join(junk.mapped("name"))))
else:
    print("SKIP 无待归档会话")

print("保留频道：", "、".join(env["discuss.channel"].search([]).mapped("name")) or "无")
