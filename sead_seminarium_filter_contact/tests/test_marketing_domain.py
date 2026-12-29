from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase, new_test_user

CONVERSION = "odoo.addons.sead_seminarium_filter_contact.models.marketing_domain_conversion"


@tagged("post_install", "-at_install")
class TestMarketingDomain(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        extra = {}
        if "analytic_account_id" in cls.env["event.event"]._fields:
            plan = cls.env["account.analytic.plan"].create({"name": "Eventos"})
            extra["analytic_account_id"] = cls.env["account.analytic.account"].create(
                {"name": "Eventos", "plan_id": plan.id}).id
        cls.data20, cls.data21, cls.other, cls.target = cls.env["event.event"].create([{
            "name": name,
            "date_begin": fields.Datetime.now() + timedelta(days=5),
            "date_end": fields.Datetime.now() + timedelta(days=6),
            **extra,
        } for name in ("ZZData 20", "Congreso zzdata 21", "ZZOtro", "ZZNuevo")])
        cls.data20.active = False  # los eventos pasados suelen archivarse
        cls.vip, cls.ponente = cls.env["event.registration.type"].create(
            [{"name": "VIP"}, {"name": "Ponente"}])
        cls.ana = cls.env["res.partner"].create({"name": "Ana Zz", "email": "ana@zz.example"})
        cls.seller = new_test_user(
            cls.env, "zz_vendedor",
            groups="sales_team.group_sale_salesman,event.group_event_registration_desk")
        cls.regs = cls.env["event.registration"].create([
            cls._reg(cls.data20, "Ana Zz", "ana@zz.example", cls.vip),
            cls._reg(cls.data21, "ana  zz", "ANA@zz.example", cls.ponente),
            cls._reg(cls.data21, "Luis Zz", "info@zz.example", cls.vip),
            cls._reg(cls.data21, "Eva Zz", "info@zz.example"),
            cls._reg(cls.other, "Otro Zz", "otro@zz.example", cls.vip),
            cls._reg(cls.data21, "Baja Zz", "baja@zz.example", cls.vip, state="cancel"),
        ])
        cls.filter = cls.env["marketing.domain"].with_user(cls.seller).create({
            "name": "Data",
            "domain": "[('event_id', 'ilike', 'zzdata'), ('state', '!=', 'cancel')]",
        })

    @classmethod
    def _reg(cls, event, name, email, reg_type=None, state="open"):
        return {"event_id": event.id, "name": name, "email": email, "state": state,
                "registration_type_id": reg_type.id if reg_type else False}

    def _convert(self, **values):
        wizard = self.env["marketing.domain.convert"].with_user(self.seller).create({
            "filter_id": self.filter.id, "event_id": self.target.id, **values})
        action = wizard.action_confirm()
        return self.env["marketing.domain.conversion"].browse(action["res_id"])

    def _run(self):
        self.env["marketing.domain.conversion"]._cron_process()

    def _leads(self, conversion):
        return self.env["crm.lead"].search([("marketing_conversion_id", "=", conversion.id)])

    def test_new_filter_defaults(self):
        form = Form(self.env["marketing.domain"].with_user(self.seller))
        self.assertEqual(form.model_name, "event.registration")
        self.assertIn("event_id", form.domain)
        form.name = "x"
        found = self.env["event.registration"].search(form.save()._get_domain())
        self.assertEqual(found & self.regs, self.regs[:5])
        form.model_name = "res.partner"
        self.assertEqual(form.domain, "[]")
        form.save()

    def test_edit_keeps_conditions(self):
        form = Form(self.filter)
        form.name = "Otro nombre"
        self.assertIn("zzdata", form.save().domain)

    def test_search_by_word_and_events(self):
        search = self.env["event.registration"].search
        self.assertEqual(search(self.filter._get_domain(), order="id"), self.regs[:4])
        self.filter.domain = [("event_id", "in", [self.data20.id, self.other.id])]
        self.assertEqual(search(self.filter._get_domain()), self.regs[0] | self.regs[4])

    def test_invalid_filters(self):
        for domain in ("[('nope', '=', 1)]", "[('name',", "5",
                       "[('create_uid', '=', uid)]", "[('create_date', '>', 'abc')]"):
            with self.subTest(domain), self.assertRaises(ValidationError):
                self.filter.domain = domain

    def test_plain_user_defaults_to_contacts(self):
        user = new_test_user(self.env, "zz_basico", groups="base.group_user")
        form = Form(self.env["marketing.domain"].with_user(user))
        form.name = "x"
        self.assertEqual(form.save().model_name, "res.partner")

    def test_convert_all_types(self):
        before = self.env["mail.mail"].search_count([])
        conversion = self._convert()
        self.assertEqual((conversion.state, conversion.total_count), ("pending", 4))
        self._run()
        leads = self._leads(conversion)
        self.assertEqual(sorted(leads.mapped("contact_name")), ["Ana Zz", "Eva Zz", "Luis Zz"])
        self.assertEqual(leads.event_id, self.target)
        self.assertEqual(leads.user_id, self.seller)
        self.assertEqual(set(leads.mapped("type")), {"opportunity"})
        ana = leads.filtered(lambda lead: lead.contact_name == "Ana Zz")
        self.assertEqual(ana.partner_id, self.ana)
        self.assertIn("ZZData 20 (VIP)", ana.description)
        self.assertIn("Congreso zzdata 21 (Ponente)", ana.description)
        self.assertRecordValues(conversion, [{
            "state": "done", "processed_count": 4, "created_count": 3,
            "skipped_count": 1, "error_count": 0, "progress": 100}])
        self.assertEqual(self.env["mail.mail"].search_count([]), before)

    def test_convert_selected_types(self):
        with self.assertRaises(UserError):
            self._convert(type_mode="selected")
        conversion = self._convert(
            type_mode="selected", registration_type_ids=[(6, 0, self.vip.ids)])
        self._run()
        self.assertEqual(sorted(self._leads(conversion).mapped("contact_name")), ["Ana Zz", "Luis Zz"])

    def test_small_batches_and_repeat(self):
        with patch(CONVERSION + ".BATCH_SIZE", 1):
            conversion = self._convert()
            conversion._process_batch()
            self.assertEqual((conversion.state, conversion.progress), ("running", 25))
            self._run()
        leads = self._leads(conversion)
        self.assertEqual((conversion.created_count, len(leads)), (3, 3))
        leads[0].active = False  # perdida: tampoco se vuelve a crear
        again = self._convert()
        self._run()
        self.assertEqual((again.created_count, again.skipped_count), (0, 4))
        other_event = self._convert(event_id=self.other.id)
        self._run()
        self.assertEqual(other_event.created_count, 3)

    def test_cancel_and_single_run(self):
        with patch(CONVERSION + ".BATCH_SIZE", 1):
            conversion = self._convert()
            with self.assertRaises(UserError):
                self._convert()
            conversion._process_batch()
            conversion.with_user(self.seller).action_cancel()
            self._run()
        self.assertEqual((conversion.state, conversion.created_count), ("cancelled", 1))

    def test_errors_do_not_stop(self):
        Lead = type(self.env["crm.lead"])
        create = Lead.create

        def failing(records, vals_list):
            if any(vals.get("contact_name") == "Luis Zz" for vals in vals_list):
                raise ValueError("dato malo")
            return create(records, vals_list)

        conversion = self._convert()
        with patch.object(Lead, "create", failing):
            self._run()
        self.assertEqual((conversion.state, conversion.created_count, conversion.error_count),
                         ("done", 2, 1))
        self.assertIn("dato malo", conversion.error_message)

    def test_seller_cannot_assign_others(self):
        with self.assertRaises(UserError):
            self._convert(user_id=self.env.ref("base.user_admin").id)

    def test_manager_can_assign_others(self):
        manager = new_test_user(
            self.env, "zz_jefe",
            groups="sales_team.group_sale_manager,event.group_event_registration_desk")
        for user, expected in ((self.seller, False), (manager, True)):
            Wizard = self.env["marketing.domain.convert"].with_user(user)
            form = Form(Wizard.with_context(default_filter_id=self.filter.id))
            self.assertEqual(form.can_assign, expected)
        form.event_id = self.target
        form.user_id = self.seller
        conversion = self.env["marketing.domain.conversion"].browse(
            form.save().action_confirm()["res_id"])
        self._run()
        self.assertEqual(self._leads(conversion).user_id, self.seller)
