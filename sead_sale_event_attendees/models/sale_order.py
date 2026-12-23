from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    attendee_ids = fields.One2many(
        'event.registration', 'sale_order_id', string='Asistentes',
        context={'sale_order_attendees': True},
    )
    attendee_event_ids = fields.Many2many(
        'event.event', compute='_compute_attendee_events', compute_sudo=True,
        string='Eventos vendidos',
    )
    has_attendee_events = fields.Boolean(compute='_compute_attendee_events', compute_sudo=True)
    next_attendee_event_id = fields.Many2one(
        'event.event', compute='_compute_attendee_events', compute_sudo=True,
        string='Evento con entradas por registrar',
    )

    @api.depends(
        'order_line.event_id', 'order_line.product_uom_qty',
        'attendee_ids.event_id', 'attendee_ids.state',
    )
    def _compute_attendee_events(self):
        for order in self:
            lines = order.order_line.filtered('event_id')
            attendees = order.attendee_ids.filtered(lambda reg: reg.state != 'cancel')
            next_event = self.env['event.event']
            for event in lines.event_id:
                sold = sum(lines.filtered(lambda l: l.event_id == event).mapped('product_uom_qty'))
                if len(attendees.filtered(lambda reg: reg.event_id == event)) < int(sold):
                    next_event = event
                    break
            order.attendee_event_ids = lines.event_id
            order.has_attendee_events = bool(lines)
            order.next_attendee_event_id = next_event

    def action_confirm(self):
        res = super().action_confirm()
        # Los asistentes se registran en la pestaña "Eventos", no en la ventana estándar.
        if isinstance(res, dict) and res.get('xml_id') == 'event_sale.action_sale_order_event_registration':
            return True
        return res

    def _get_attendee_order_line(self, event, assigned=None):
        """ Línea de venta del evento con entradas por registrar.

        :param assigned: asistentes por línea que aún no están en base de datos.
        :return: línea vacía si ninguna línea de la venta tiene evento.
        """
        self.ensure_one()
        assigned = assigned or {}
        event_lines = self.order_line.filtered('event_id')
        if not event_lines:
            return event_lines
        lines = event_lines.filtered(lambda line: line.event_id == event)
        if not lines:
            raise ValidationError(_(
                'El evento "%(event)s" no está en las líneas de la venta %(order)s.',
                event=event.name, order=self.name,
            ))
        for line in lines:
            registered = len(line.registration_ids.filtered(lambda reg: reg.state != 'cancel'))
            if registered + assigned.get(line, 0) < int(line.product_uom_qty):
                return line
        raise ValidationError(_(
            'La venta %(order)s tiene %(qty)s entrada(s) para "%(event)s" y ya están todas registradas.',
            order=self.name, qty=int(sum(lines.mapped('product_uom_qty'))), event=event.name,
        ))
