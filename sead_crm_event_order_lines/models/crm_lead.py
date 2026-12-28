from odoo import _, api, fields, models
from odoo.exceptions import UserError


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    event_id = fields.Many2one('event.event', string='Evento')
    pricelist_id = fields.Many2one(
        'product.pricelist', string='Lista de precios',
        compute='_compute_pricelist_id', store=True, readonly=False,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        help='Se propone la del cliente y se respeta al crear la cotización.',
    )
    custom_order_line_ids = fields.One2many(
        'crm.lead.line', 'lead_id', string='Líneas de Pedido', copy=True,
    )

    @api.depends('partner_id')
    def _compute_pricelist_id(self):
        for lead in self:
            if lead.partner_id:
                lead.pricelist_id = lead.partner_id.property_product_pricelist

    def _prepare_custom_quotation_vals(self):
        self.ensure_one()
        return {
            'partner_id': self.partner_id.id,
            'pricelist_id': self.pricelist_id.id or self.partner_id.property_product_pricelist.id,
            'opportunity_id': self.id,
            'company_id': self.company_id.id or self.env.company.id,
            'campaign_id': self.campaign_id.id,
            'medium_id': self.medium_id.id,
            'source_id': self.source_id.id,
            'tag_ids': [(6, 0, self.tag_ids.ids)],
            'user_id': self.user_id.id or self.env.user.id,
            'team_id': self.team_id.id,
            'origin': self.name,
        }

    def _prepare_custom_sale_line_vals(self, sale_order):
        self.ensure_one()
        vals_list = []
        for line in self.custom_order_line_ids:
            vals = {
                'order_id': sale_order.id,
                'product_id': line.product_id.id,
                'product_uom_qty': line.quantity,
                'product_uom': line.product_id.uom_id.id,
                'price_unit': line.price_unit,
                'tax_id': [(6, 0, line.tax_ids.ids)],
            }
            # Si no hay descripción, Odoo calcula la estándar del producto.
            if line.name:
                vals['name'] = line.name
            vals_list.append(vals)
        return vals_list

    def action_new_quotation(self):
        self.ensure_one()
        if not self.custom_order_line_ids:
            action = super().action_new_quotation()
            if self.pricelist_id and isinstance(action.get('context'), dict):
                action['context']['default_pricelist_id'] = self.pricelist_id.id
            return action
        if not self.partner_id:
            raise UserError(_(
                'Debe asignar un cliente a la oportunidad antes de crear la cotización.'
            ))

        sale_order = self.env['sale.order'].create(self._prepare_custom_quotation_vals())
        self.env['sale.order.line'].create(self._prepare_custom_sale_line_vals(sale_order))

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'res_id': sale_order.id,
            'view_mode': 'form',
            'view_id': self.env.ref('sale.view_order_form').id,
            'target': 'current',
        }
