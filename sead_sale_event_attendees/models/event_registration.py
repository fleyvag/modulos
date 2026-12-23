from collections import Counter

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EventRegistration(models.Model):
    _inherit = 'event.registration'

    attendee_partner_id = fields.Many2one(
        'res.partner', string='Nombre asistente', index='btree_not_null',
        help='Contacto que asistirá al evento. Puede ser distinto del cliente de la venta.',
    )
    sale_order_name = fields.Char(related='sale_order_id.name', string='Origen')

    # El contexto 'sale_order_attendees' identifica las líneas de la pestaña
    # "Eventos" de la venta; el resto de flujos conserva el estándar.

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get('sale_order_attendees') and 'create_date' in fields_list:
            # Solo para mostrarla en la línea nueva: al guardar, Odoo pone la real.
            res['create_date'] = fields.Datetime.now()
        return res

    def _sync_from_attendee(self, fname, partner_fnames):
        """ Copia el dato del contacto asistente y devuelve los registros que
        deben seguir el cálculo estándar (basado en el cliente). """
        with_attendee = self.filtered('attendee_partner_id')
        for registration in with_attendee:
            partner = registration.attendee_partner_id
            registration[fname] = next((partner[f] for f in partner_fnames if partner[f]), False)
        others = self - with_attendee
        if self.env.context.get('sale_order_attendees'):
            # Sin asistente elegido no se muestran los datos del cliente.
            for registration in others:
                registration[fname] = registration[fname]
            return self.browse()
        return others

    @api.depends('attendee_partner_id')
    def _compute_name(self):
        others = self._sync_from_attendee('name', ['name'])
        super(EventRegistration, others)._compute_name()

    @api.depends('attendee_partner_id')
    def _compute_email(self):
        others = self._sync_from_attendee('email', ['email'])
        super(EventRegistration, others)._compute_email()

    @api.depends('attendee_partner_id')
    def _compute_phone(self):
        others = self._sync_from_attendee('phone', ['phone', 'mobile'])
        super(EventRegistration, others)._compute_phone()

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get('sale_order_attendees'):
            assigned = Counter()
            for vals in vals_list:
                if not vals.get('sale_order_id') or vals.get('sale_order_line_id'):
                    continue
                order = self.env['sale.order'].browse(vals['sale_order_id'])
                if order.state != 'sale':
                    raise ValidationError(_('Solo se pueden registrar asistentes en ventas confirmadas.'))
                event = self.env['event.event'].browse(vals.get('event_id'))
                line = order._get_attendee_order_line(event, assigned)
                assigned[line] += 1
                vals['partner_id'] = order.partner_id.id
                vals['sale_order_line_id'] = line.id
        return super().create(vals_list)

    def write(self, vals):
        if (
            not self.env.context.get('sale_order_attendees')
            or not vals.get('event_id')
            or 'sale_order_line_id' in vals
        ):
            return super().write(vals)
        # Al cambiar de evento se enlaza con la línea de venta que le corresponde.
        event = self.env['event.event'].browse(vals['event_id'])
        for registration in self:
            reg_vals = dict(vals)
            if registration.sale_order_id and registration.event_id != event:
                line = registration.sale_order_id._get_attendee_order_line(event)
                reg_vals.update(sale_order_line_id=line.id, event_ticket_id=line.event_ticket_id.id)
            super(EventRegistration, registration).write(reg_vals)
        return True
