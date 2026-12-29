from odoo import fields, models


class CrmLead(models.Model):
    _inherit = "crm.lead"

    marketing_conversion_id = fields.Many2one(
        "marketing.domain.conversion",
        string="Conversion de origen",
        ondelete="set null",
        index="btree_not_null",
        copy=False,
        readonly=True,
    )
    # Identifica a la persona para no crearle dos oportunidades.
    marketing_person_key = fields.Char(index="btree_not_null", copy=False, readonly=True)
