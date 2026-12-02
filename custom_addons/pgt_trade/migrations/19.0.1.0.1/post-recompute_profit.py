"""单票利润改为受 match_state 约束后，存量记录的 stored 值必须重算。

不重算会出现「单据不全却显示 99% 毛利」的历史脏值。
"""

from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    field = env['pgt.export.declaration']._fields['gross_profit_company']
    records = env['pgt.export.declaration'].search([])
    env.add_to_compute(field, records)
    env.flush_all()
