from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PgtProductAlternative(models.Model):
    """替代料关系。

    芯片行业的核心销售能力：缺货时给客户推等效型号。
    社区版没有这个模型（Odoo 的 mrp 里也没有双向替代料），自建一张关系表最省事。
    """

    _name = 'pgt.product.alternative'
    _description = '替代料关系'
    _rec_name = 'alternative_tmpl_id'
    _order = 'priority, id'

    product_tmpl_id = fields.Many2one('product.template', '主料号', required=True,
                                      ondelete='cascade', index=True)
    alternative_tmpl_id = fields.Many2one('product.template', '替代料号', required=True,
                                          ondelete='cascade', index=True)
    relation_type = fields.Selection([
        ('equivalent', '完全等效'),
        ('upgrade', '可替代（升级）'),
        ('downgrade', '可替代（降级）'),
        ('pin2pin', 'Pin-to-Pin 兼容'),
    ], '替代类型', default='equivalent', required=True)
    priority = fields.Integer('推荐优先级', default=10,
                              help='数字越小越优先推荐')
    note = fields.Text('说明')

    _sql_constraints = [
        ('unique_pair', 'unique(product_tmpl_id, alternative_tmpl_id)',
         '同一对替代关系只能存在一条记录。'),
    ]

    @api.constrains('product_tmpl_id', 'alternative_tmpl_id')
    def _check_not_self(self):
        for rec in self:
            if rec.product_tmpl_id == rec.alternative_tmpl_id:
                raise ValidationError('主料号与替代料号不能相同。')

    def action_create_reverse(self):
        """一键生成反向关系（A→B 与 B→A）。"""
        for rec in self:
            exists = self.search_count([
                ('product_tmpl_id', '=', rec.alternative_tmpl_id.id),
                ('alternative_tmpl_id', '=', rec.product_tmpl_id.id),
            ])
            if exists:
                continue
            self.create({
                'product_tmpl_id': rec.alternative_tmpl_id.id,
                'alternative_tmpl_id': rec.product_tmpl_id.id,
                'relation_type': rec.relation_type,
                'priority': rec.priority,
                'note': rec.note,
            })


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    alternative_ids = fields.One2many('pgt.product.alternative', 'product_tmpl_id', '替代料')
    replaced_by_ids = fields.One2many('pgt.product.alternative', 'alternative_tmpl_id', '被以下料号替代')
    alternative_count = fields.Integer('替代料数量', compute='_compute_alternative_count')

    @api.depends('alternative_ids')
    def _compute_alternative_count(self):
        for rec in self:
            rec.alternative_count = len(rec.alternative_ids)
