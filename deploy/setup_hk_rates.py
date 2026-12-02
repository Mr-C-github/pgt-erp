"""给离岸主体补汇率：交叉盘从境内主体的中间价推出来，按日对齐。

为什么必须补：Odoo 的汇率按「公司」存，香港主体没有自己的 USD/CNY 汇率时，
`_convert` 直接返回原值——实测 12,000 USD 记成 12,000 HKD，不报错但全错。

为什么必须按日对齐：境内主体 11-03 更新过 USD 中间价、离岸主体却只到 10-01，
两张内部发票就会用不同汇率折算，合并时内部往来凭空差 266 元（0.3%），
看起来像差错，实际是汇率生效日没同步。这里把 HKD 比值向前填充到每一天。

口径：境内主体 1 CNY = r 外币，1 CNY = r_hkd HKD
      → 离岸主体 1 HKD = r / r_hkd 外币，1 HKD = 1 / r_hkd CNY。
"""

main = env["res.company"].search([("name", "=", "碰个头科技")], limit=1)
hk = env["res.company"].search([("name", "like", "香港")], limit=1)
if not (main and hk):
    raise SystemExit("先跑 deploy/setup_multicompany.py")

Rate = env["res.currency.rate"]
hkd = hk.currency_id
cny = main.currency_id

main_rates = Rate.search([("company_id", "=", main.id)], order="name")
if not main_rates:
    raise SystemExit("境内主体没有任何汇率记录，先跑汇率导入")

# 境内主体每一期的「1 CNY = 外币」比值，以及 HKD 比值的按日索引
by_date = {}
for rate in main_rates:
    by_date.setdefault(rate.name, {})[rate.currency_id] = rate.rate
hkd_dates = sorted(d for d, ratios in by_date.items() if ratios.get(hkd))


def hkd_ratio_at(date):
    """取不晚于 date 的最近一期 HKD 比值；没有就返回 None。"""
    usable = [d for d in hkd_dates if d <= date]
    return by_date[usable[-1]][hkd] if usable else None


created = 0
for date, ratios in sorted(by_date.items()):
    base = hkd_ratio_at(date)
    if not base:
        continue
    targets = {currency: ratio / base for currency, ratio in ratios.items()
               if currency != hkd}
    targets[cny] = 1.0 / base          # 报告币种也要有，否则折回人民币退化成 1:1
    for currency, cross in targets.items():
        exists = Rate.search([
            ("company_id", "=", hk.id),
            ("currency_id", "=", currency.id),
            ("name", "=", date),
        ], limit=1)
        if exists:
            continue
        Rate.create({
            "company_id": hk.id,
            "currency_id": currency.id,
            "name": date,
            "rate": cross,
        })
        created += 1

env.cr.commit()
print("离岸主体新增汇率 %s 条，覆盖 %s 个汇率日期" % (created, len(hkd_dates)))

# 同一天折回人民币应一致（只允许分位差）
sample_date = hkd_dates[-1]
usd = env.ref("base.USD")
usd_rate = main_rates.filtered(
    lambda r: r.currency_id == usd and r.name <= sample_date)[-1]
print("校验 %s：1 USD = %.4f CNY（境内） / %.4f CNY（离岸）" % (
    sample_date,
    1.0 / usd_rate.rate,
    usd._convert(1.0, cny, hk, sample_date)))
