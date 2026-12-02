"""把系统语言统一成简体中文（可重复执行）。

为什么需要这一步：Odoo 的语言是「按用户」存的，装库时默认 en_US，
后面建的用户（warehouse / trade / finance / api）都还是英文，
所以同一个按钮有人看到中文、有人看到英文。

除了用户语言，还有两类「数据层的英文」是翻译文件管不到的：
    1. 讨论频道名与描述（general / Administrators）
    2. 公司、往来单位的默认语言字段

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/setup_zh.py
"""

ZH = env.ref("base.lang_zh_CN")
ZH.active = True

# ---------- 1. 内部用户：语言 + 时区 ----------
fixed_users = 0
for user in env["res.users"].with_context(active_test=False).search([("share", "=", False)]):
    if user.login == "__system__":
        continue            # OdooBot 这类系统账号不跟着业务走
    vals = {}
    if user.lang != "zh_CN":
        vals["lang"] = "zh_CN"
    if not user.tz:
        vals["tz"] = "Asia/Shanghai"
    if vals:
        user.write(vals)
        fixed_users += 1
print("用户语言：修正 %s 个" % fixed_users)

# ---------- 2. 新建联系人默认中文 ----------
env["ir.default"].sudo().set("res.partner", "lang", "zh_CN")

# ---------- 3. 往来单位：英文的改成中文 ----------
partners = env["res.partner"].with_context(active_test=False).search([("lang", "!=", "zh_CN")])
partners.filtered(lambda p: p.lang).write({"lang": "zh_CN"})
print("往来单位语言：修正 %s 个" % len(partners))

# ---------- 4. 讨论频道 ----------
CHANNELS = {
    "general": ("全员公告", "公司全员公告与通知。"),
    "Administrators": ("管理员频道", "仅管理员可见的内部沟通频道。"),
}
for old_name, (new_name, desc) in CHANNELS.items():
    channel = env["discuss.channel"].with_context(active_test=False).search(
        [("channel_type", "=", "channel"), ("name", "=", old_name)], limit=1)
    if not channel:
        print("跳过频道 %s（不存在）" % old_name)
        continue
    channel.write({"name": new_name, "description": desc})
    print("OK   频道 %s → %s" % (old_name, new_name))

env.cr.commit()

# ---------- 5. 自检：还有哪些内部用户不是中文 ----------
left = env["res.users"].with_context(active_test=False).search([
    ("share", "=", False), ("lang", "!=", "zh_CN"), ("login", "!=", "__system__")])
print("仍非中文的用户：", ", ".join(left.mapped("login")) or "无")
print("中文语言包已激活：", ZH.active)
