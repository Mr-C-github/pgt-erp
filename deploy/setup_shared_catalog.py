"""把贸易类产品改为主数据共享（company_id 置空）。

为什么必须做：Odoo 的 stock.move 不允许跨公司引用产品。产品挂在境内主体下时，
离岸主体那条调入调拨一律报 company inconsistencies，票能过账、货动不了。

口径：芯片型号是全集团共用目录，只有「采购价 / 库存」按主体分开。
跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/setup_shared_catalog.py
"""

Product = env["product.template"]
locked = Product.with_context(active_test=False).search([("company_id", "!=", False)])
if not locked:
    print("产品主数据已是共享，无需处理")
else:
    names = locked.mapped("name")[:3]
    locked.write({"company_id": False})
    env.cr.commit()
    print("改为共享主数据 %s 个（如 %s）" % (len(locked), ", ".join(names)))

for product in env["product.product"].search([("tracking", "!=", "none")], limit=5):
    lots = env["stock.lot"].search([("product_id", "=", product.id)], limit=3)
    print("  %s | 追踪 %s | 批次 %s" % (
        product.display_name, product.tracking, ", ".join(lots.mapped("name")) or "无"))
