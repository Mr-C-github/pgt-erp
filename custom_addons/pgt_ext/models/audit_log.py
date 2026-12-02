"""审计留痕：谁、什么时候、改了哪条、改了哪些字段。

为什么要自研而不是打开 mail.thread：业务表没有 chatter，`tracking=True` 只在
有 mail.thread 的模型上生效；而复核、退税、结算这些动作恰恰是最需要留痕的地方。

口径：
- 只记「人改的」，系统计算（compute / 折旧批量生成）也记，但 action 标 compute 无法区分，
  所以统一记 write，靠 user_id 是否 root/定时任务来分辨。
- 字段级差异以 JSON 存 `changes`，不做结构化查询表——查询需求用 res_id + 日期即可。
"""

import json
import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

TRACKED_SKIP = {
    'create_date', 'create_uid', 'write_date', 'write_uid',
    '__last_update', 'display_name', 'access_token', 'access_url',
}


class PgtAuditLog(models.Model):
    _name = 'pgt.audit.log'
    _description = '审计日志'
    _order = 'id desc'

    model_name = fields.Char('模型', required=True, index=True, readonly=True)
    res_id = fields.Integer('记录 ID', required=True, index=True, readonly=True)
    res_name = fields.Char('记录名称', readonly=True)
    action = fields.Selection([
        ('create', '新建'),
        ('write', '修改'),
        ('unlink', '删除'),
    ], '动作', required=True, readonly=True, index=True)
    user_id = fields.Many2one('res.users', '操作人', readonly=True, index=True)
    company_id = fields.Many2one('res.company', '公司', readonly=True, index=True)
    changes = fields.Text('字段变更', readonly=True)
    ip_address = fields.Char('来源 IP', readonly=True)

    _res_index = models.Index('(model_name, res_id)')

    @api.model
    def log(self, model_name, res_id, action, res_name=None, changes=None):
        """写入一条留痕。审计表只增不改，任何写入失败都不回滚业务。"""
        try:
            ip = False
            try:
                from odoo.http import request
                ip = request.httprequest.remote_addr if request else False
            except Exception:  # noqa: BLE001  非 HTTP 上下文（定时任务 / shell）
                ip = False
            values = {
                'model_name': model_name,
                'res_id': res_id,
                'res_name': res_name,
                'action': action,
                'user_id': self.env.uid,
                'company_id': self.env.company.id,
                'changes': json.dumps(changes, ensure_ascii=False, default=str) if changes else False,
                'ip_address': ip,
            }
            return self.sudo().create(values)
        except Exception:  # noqa: BLE001
            self.env.cr.rollback()
            return self.browse()


class PgtAuditMixin(models.AbstractModel):
    """给业务模型挂上留痕能力。

    用法：
        class PgtExportDeclaration(models.Model):
            _name = 'pgt.export.declaration'
            _inherit = ['pgt.export.declaration', 'pgt.audit.mixin']
            _audit_fields = ['approval_state', 'state', 'match_state']
    """

    _name = 'pgt.audit.mixin'
    _description = '审计留痕混入'

    _audit_fields = []          # 空 = 记录所有非技术字段
    _audit_model_label = None   # 日志里展示的业务名，缺省用 _description

    def _register_hook(self):
        """启动时校验留痕字段名，写错一个名字不该静默变成「没记」"""
        res = super()._register_hook()
        missing = [name for name in self._audit_fields if name not in self._fields]
        if missing:
            _logger.warning(
                "%s 的 _audit_fields 有不存在字段：%s（这些字段不会被留痕）",
                self._name, ", ".join(missing))
        return res

    def _audit_label(self):
        self.ensure_one()
        return self.display_name

    def _audit_snapshot(self):
        self.ensure_one()
        allowed = self._audit_fields or [
            name for name, field in self._fields.items()
            if name not in TRACKED_SKIP and not field.compute and field.store
            and field.type not in ('binary', 'one2many', 'many2many')
        ]
        snapshot = {}
        for name in allowed:
            if name not in self._fields:
                continue
            value = self[name]
            if self._fields[name].type == 'many2one':
                value = value.id
            snapshot[name] = value
        return snapshot

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            self.env['pgt.audit.log'].log(
                record._name, record.id, 'create', record._audit_label(),
                record._audit_snapshot(),
            )
        return records

    def write(self, vals):
        before = {rec.id: rec._audit_snapshot() for rec in self} if self else {}
        result = super().write(vals)
        for record in self:
            after = record._audit_snapshot()
            old = before.get(record.id, {})
            diff = {
                key: [old.get(key), after.get(key)]
                for key in after
                if old.get(key) != after.get(key)
            }
            if diff:
                self.env['pgt.audit.log'].log(
                    record._name, record.id, 'write', record._audit_label(), diff,
                )
        return result

    def unlink(self):
        for record in self:
            self.env['pgt.audit.log'].log(
                record._name, record.id, 'unlink', record._audit_label(),
            )
        return super().unlink()
