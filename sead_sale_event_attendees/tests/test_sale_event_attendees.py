from datetime import timedelta

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged('post_install', '-at_install')
class TestSaleEventAttendees(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.product = cls.env['product.product'].create({
            'name': 'Entrada', 'detailed_type': 'event', 'list_price': 100,
        })
        cls.service = cls.env['product.product'].create({
            'name': 'Asesoría', 'detailed_type': 'service', 'list_price': 50,
        })
        extra = {}
        if 'analytic_account_id' in cls.env['event.event']._fields:
            # Obligatorio si está instalado sead_event_analytic_account.
            plan = cls.env['account.analytic.plan'].create({'name': 'Eventos'})
            extra['analytic_account_id'] = cls.env['account.analytic.account'].create({
                'name': 'Eventos', 'plan_id': plan.id,
            }).id
        cls.event_1, cls.event_2 = cls.env['event.event'].create([{
            'name': name,
            'date_begin': fields.Datetime.now() + timedelta(days=5),
            'date_end': fields.Datetime.now() + timedelta(days=6),
            'seats_limited': True,
            'seats_max': 10,
            'event_ticket_ids': [(0, 0, {'name': 'General', 'product_id': cls.product.id})],
            **extra,
        } for name in ('Evento 1', 'Evento 2')])
        cls.customer, cls.ana, cls.luis = cls.env['res.partner'].create([
            {'name': 'Empresa', 'email': 'empresa@example.com'},
            {'name': 'Ana', 'email': 'ana@example.com', 'phone': '999111222'},
            {'name': 'Luis'},
        ])
        cls.salesman = new_test_user(
            cls.env, 'vendedor_eventos',
            groups='sales_team.group_sale_salesman,base.group_partner_manager',
        )

    def _order(self, *event_qty):
        return self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'user_id': self.salesman.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'event_id': event.id,
                'event_ticket_id': event.event_ticket_ids.id,
                'product_uom_qty': qty,
            }) for event, qty in event_qty],
        }).with_user(self.salesman)

    def _add(self, order, partner, event=None):
        with Form(order) as form:
            with form.attendee_ids.new() as line:
                line.attendee_partner_id = partner
                if event:
                    line.event_id = event
        return order.attendee_ids.sorted('id')[-1]

    def test_confirm_creates_nothing(self):
        order = self._order((self.event_1, 2))
        self.assertIs(order.action_confirm(), True)
        self.assertFalse(order.attendee_ids)

    def test_defaults(self):
        order = self._order((self.event_1, 2))
        order.action_confirm()
        with Form(order) as form:
            with form.attendee_ids.new() as line:
                self.assertTrue(line.create_date)
                self.assertEqual(line.partner_id, self.customer)
                self.assertEqual(line.event_id, self.event_1)
                self.assertEqual(line.sale_order_name, order.name)
                self.assertFalse(line.email)
                line.attendee_partner_id = self.ana
                self.assertEqual(line.email, 'ana@example.com')
        reg = order.attendee_ids
        self.assertRecordValues(reg, [{
            'name': 'Ana', 'email': 'ana@example.com', 'partner_id': self.customer.id,
            'event_id': self.event_1.id, 'sale_order_line_id': order.order_line.id,
            'event_ticket_id': self.event_1.event_ticket_ids.id,
            'state': 'open', 'sale_status': 'sold',
        }])
        self.assertTrue(reg.phone)
        self.assertEqual(self.event_1.seats_available, 9)

    def test_attendee_without_email(self):
        order = self._order((self.event_1, 1))
        order.action_confirm()
        self.assertFalse(self._add(order, self.luis).email)

    def test_limit(self):
        order = self._order((self.event_1, 2))
        order.action_confirm()
        with Form(order) as form:
            for partner in (self.ana, self.luis):
                with form.attendee_ids.new() as line:
                    line.attendee_partner_id = partner
        self.assertEqual(len(order.attendee_ids), 2)
        with self.assertRaises(ValidationError):
            self._add(order, self.ana, self.event_1)

    def test_two_events(self):
        order = self._order((self.event_1, 1), (self.event_2, 2))
        order.action_confirm()
        self.assertEqual(self._add(order, self.ana).event_id, self.event_1)
        reg = self._add(order, self.luis)
        self.assertEqual(reg.event_id, self.event_2)
        self.assertEqual(reg.sale_order_line_id.event_id, self.event_2)

    def test_change_event(self):
        order = self._order((self.event_1, 1), (self.event_2, 1))
        order.action_confirm()
        reg = self._add(order, self.ana)
        with Form(order) as form:
            with form.attendee_ids.edit(0) as line:
                line.event_id = self.event_2
        self.assertEqual(reg.event_id, self.event_2)
        self.assertEqual(reg.sale_order_line_id.event_id, self.event_2)
        self.assertEqual(reg.event_ticket_id, self.event_2.event_ticket_ids)

    def test_cancel(self):
        order = self._order((self.event_1, 1))
        order.action_confirm()
        reg = self._add(order, self.ana)
        order._action_cancel()
        self.assertTrue(reg.exists())
        self.assertEqual(reg.state, 'cancel')
        self.assertEqual(self.event_1.seats_available, 10)

    def test_service_without_event(self):
        order = self.env['sale.order'].create({
            'partner_id': self.customer.id,
            'user_id': self.salesman.id,
            'order_line': [(0, 0, {'product_id': self.service.id})],
        }).with_user(self.salesman)
        order.action_confirm()
        reg = self._add(order, self.ana, self.event_1)
        self.assertEqual(reg.partner_id, self.customer)
        order._action_cancel()
        self.assertEqual(reg.state, 'cancel')
