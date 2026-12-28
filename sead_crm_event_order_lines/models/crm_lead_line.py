from odoo import api, fields, models


class CrmLeadLine(models.Model):
    _name = 'crm.lead.line'
    _description = 'Línea de Pedido de CRM'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    lead_id = fields.Many2one(
        'crm.lead', string='Oportunidad', ondelete='cascade', index=True, required=True,
    )
    product_id = fields.Many2one(
        'product.product', string='Producto', required=True,
        domain=[('sale_ok', '=', True)],
    )
    name = fields.Text(
        string='Descripción',
        compute='_compute_name', store=True, readonly=False, precompute=True,
    )
    quantity = fields.Float(
        string='Cantidad', default=1.0, required=True, digits='Product Unit of Measure',
    )
    price_unit = fields.Float(
        string='Precio Unitario', required=True, digits='Product Price',
        compute='_compute_price_unit', store=True, readonly=False, precompute=True,
    )
    tax_ids = fields.Many2many(
        'account.tax', string='Impuestos',
        domain=[('type_tax_use', '=', 'sale')],
        compute='_compute_tax_ids', store=True, readonly=False, precompute=True,
    )
    currency_id = fields.Many2one(
        'res.currency', string='Moneda', compute='_compute_currency_id',
    )
    subtotal = fields.Monetary(
        string='Subtotal',
        compute='_compute_subtotal',
        currency_field='currency_id',
        store=True,
    )

    @api.depends('product_id')
    def _compute_name(self):
        for line in self:
            if line.product_id:
                line.name = line.product_id.get_product_multiline_description_sale()

    @api.depends('product_id', 'quantity', 'lead_id.pricelist_id')
    def _compute_price_unit(self):
        for line in self:
            product = line.product_id
            if not product:
                continue
            pricelist = line.lead_id.pricelist_id
            if pricelist:
                line.price_unit = pricelist._get_product_price(
                    product, line.quantity or 1.0, uom=product.uom_id,
                    date=fields.Date.context_today(line),
                )
            else:
                line.price_unit = product.lst_price

    @api.depends('product_id', 'lead_id.company_id')
    def _compute_tax_ids(self):
        for line in self:
            company = line.lead_id.company_id or self.env.company
            line.tax_ids = line.product_id.taxes_id.filtered(
                lambda tax: tax.company_id == company
            )

    @api.depends('lead_id.pricelist_id', 'lead_id.company_id')
    def _compute_currency_id(self):
        for line in self:
            line.currency_id = (
                line.lead_id.pricelist_id.currency_id
                or line.lead_id.company_id.currency_id
                or self.env.company.currency_id
            )

    @api.depends('quantity', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.quantity * line.price_unit
