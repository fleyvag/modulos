from odoo import models


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def _init_registrations(self):
        # No se llama a super a propósito: Odoo crearía un asistente por entrada
        # con los datos del cliente, y aquí los registra el vendedor.
        return True
