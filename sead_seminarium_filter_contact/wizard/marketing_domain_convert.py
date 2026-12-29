from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.osv import expression


class MarketingDomainConvert(models.TransientModel):
    _name = "marketing.domain.convert"
    _description = "Convertir asistentes en oportunidades"

    filter_id = fields.Many2one(
        "marketing.domain", string="Filtro", required=True, readonly=True,
        ondelete="cascade",
    )
    type_mode = fields.Selection(
        [("all", "Todos los tipos"), ("selected", "Solo los tipos que elija")],
        string="Tipos de asistente", required=True, default="all",
    )
    registration_type_ids = fields.Many2many(
        "event.registration.type", string="Tipos elegidos"
    )
    event_id = fields.Many2one("event.event", string="Evento a ofrecer", required=True)
    user_id = fields.Many2one(
        "res.users", string="Vendedor", default=lambda self: self.env.user,
        domain="[('share', '=', False)]",
    )
    team_id = fields.Many2one(
        "crm.team", string="Equipo de ventas",
        compute="_compute_team_id", store=True, readonly=False,
    )
    can_assign = fields.Boolean(compute="_compute_can_assign")
    attendee_count = fields.Integer(
        string="Asistentes encontrados", compute="_compute_attendee_count"
    )

    @api.depends("user_id")
    def _compute_team_id(self):
        for wizard in self:
            wizard.team_id = self.env["crm.team"]._get_default_team_id(
                user_id=wizard.user_id.id
            )

    # Depende de filter_id para que se calcule tambien al abrir la ventana.
    @api.depends("filter_id")
    @api.depends_context("uid")
    def _compute_can_assign(self):
        # Un vendedor sin acceso a todas las oportunidades no puede crearlas para otro.
        self.can_assign = self.env.user.has_group("sales_team.group_sale_salesman_all_leads")

    @api.depends("filter_id", "type_mode", "registration_type_ids")
    def _compute_attendee_count(self):
        for wizard in self:
            wizard.attendee_count = self.env["event.registration"].search_count(
                wizard._get_attendee_domain()
            )

    def _get_attendee_domain(self):
        self.ensure_one()
        domain = self.filter_id._get_domain()
        if self.type_mode == "selected":
            domain = expression.AND([
                domain, [("registration_type_id", "in", self.registration_type_ids.ids)],
            ])
        return domain

    def action_confirm(self):
        self.ensure_one()
        if self.filter_id.model_name != "event.registration":
            raise UserError(_("Solo se pueden convertir filtros de asistentes de eventos."))
        if self.type_mode == "selected" and not self.registration_type_ids:
            raise UserError(_("Elija al menos un tipo de asistente."))
        if not self.can_assign and self.user_id not in (self.env.user, self.env["res.users"]):
            raise UserError(_("Solo puede crear oportunidades asignadas a usted."))
        Conversion = self.env["marketing.domain.conversion"].sudo()
        if Conversion.search_count([
            ("filter_id", "=", self.filter_id.id), ("state", "in", ("pending", "running")),
        ], limit=1):
            raise UserError(_("Este filtro ya se esta convirtiendo. Espere a que termine."))

        domain = self._get_attendee_domain()
        last = self.env["event.registration"].search(domain, order="id desc", limit=1)
        if not last:
            raise UserError(_("No hay asistentes que cumplan el filtro."))
        # sudo: los usuarios solo leen las conversiones; create_uid sigue siendo suyo.
        conversion = Conversion.create({
            "name": "%s - %s" % (self.filter_id.name, self.event_id.name),
            "filter_id": self.filter_id.id,
            "event_id": self.event_id.id,
            "user_id": self.user_id.id,
            "team_id": self.team_id.id,
            "company_id": self.event_id.company_id.id or self.env.company.id,
            "company_ids": [(6, 0, self.env.companies.ids)],
            "domain": repr(domain),
            "max_id": last.id,
            "total_count": self.attendee_count,
        })
        self.env.ref(
            "sead_seminarium_filter_contact.ir_cron_marketing_domain_conversion"
        ).sudo()._trigger()
        return {
            "type": "ir.actions.act_window",
            "name": conversion.name,
            "res_model": "marketing.domain.conversion",
            "res_id": conversion.id,
            "view_mode": "form",
        }
