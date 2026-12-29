import logging
import threading
import time
from ast import literal_eval

import psycopg2
from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.osv import expression
from odoo.tools import email_normalize

_logger = logging.getLogger(__name__)

BATCH_SIZE = 50
BATCH_PAUSE = 1  # segundos de descanso entre lotes
RUN_SECONDS = 40  # por debajo del limite de tiempo de los cron de Odoo (120 s)


class MarketingDomainConversion(models.Model):
    _name = "marketing.domain.conversion"
    _description = "Conversion de asistentes en oportunidades"
    _order = "id desc"

    name = fields.Char(string="Conversion", required=True, readonly=True)
    filter_id = fields.Many2one(
        "marketing.domain", string="Filtro", required=True, readonly=True,
        ondelete="cascade", index=True,
    )
    event_id = fields.Many2one(
        "event.event", string="Evento a ofrecer", required=True, readonly=True,
        ondelete="cascade",
    )
    user_id = fields.Many2one("res.users", string="Vendedor", readonly=True)
    team_id = fields.Many2one("crm.team", string="Equipo de ventas", readonly=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True)
    company_ids = fields.Many2many(
        "res.company", string="Companias activas", readonly=True
    )
    # Copia de las condiciones al confirmar: editar el filtro no altera el proceso.
    domain = fields.Char(required=True, readonly=True)
    last_id = fields.Integer(readonly=True)
    max_id = fields.Integer(readonly=True)

    state = fields.Selection(
        [
            ("pending", "En cola"),
            ("running", "En proceso"),
            ("done", "Terminado"),
            ("cancelled", "Cancelado"),
            ("failed", "Fallido"),
        ],
        string="Estado", default="pending", required=True, readonly=True, index=True,
    )
    total_count = fields.Integer(string="Asistentes", readonly=True)
    processed_count = fields.Integer(string="Revisados", readonly=True)
    created_count = fields.Integer(string="Oportunidades creadas", readonly=True)
    skipped_count = fields.Integer(string="Omitidos por repetidos", readonly=True)
    error_count = fields.Integer(string="Con error", readonly=True)
    error_message = fields.Text(string="Ultimo error", readonly=True)
    progress = fields.Float(string="Progreso", compute="_compute_progress")

    @api.depends("state", "processed_count", "total_count")
    def _compute_progress(self):
        for rec in self:
            if rec.state == "done":
                rec.progress = 100
            else:
                rec.progress = min(100 * rec.processed_count / (rec.total_count or 1), 100)

    def action_cancel(self):
        self.check_access_rule("read")
        self.sudo().filtered(lambda c: c.state in ("pending", "running")).write(
            {"state": "cancelled"}
        )

    def action_view_leads(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("crm.crm_lead_opportunities")
        action["domain"] = [("marketing_conversion_id", "=", self.id)]
        action["context"] = {"create": False}
        return action

    # ------------------------------------------------------------------
    # Proceso en segundo plano
    # ------------------------------------------------------------------

    @api.model
    def _cron_process(self):
        """Avanza las conversiones en lotes pequenos, guardando tras cada uno."""
        testing = getattr(threading.current_thread(), "testing", False)
        deadline = time.monotonic() + RUN_SECONDS
        while True:
            conversion = self.search(
                [("state", "in", ("pending", "running"))], order="id", limit=1
            )
            if not conversion:
                return
            if time.monotonic() > deadline:
                self.env.ref(
                    "sead_seminarium_filter_contact.ir_cron_marketing_domain_conversion"
                )._trigger()
                return
            try:
                conversion._process_batch()
                self.env.flush_all()
            except psycopg2.OperationalError:
                # Choque con otra transaccion (p. ej. al cancelar): se reintenta.
                if testing:
                    raise
                self.env.cr.rollback()
                self.env.invalidate_all()
            except Exception as error:
                _logger.exception("Fallo la conversion %s", conversion.id)
                if testing:
                    raise
                self.env.cr.rollback()
                self.env.invalidate_all()
                conversion.write({"state": "failed", "error_message": str(error)})
            if not testing:
                self.env.cr.commit()
                self.env.invalidate_all()
                time.sleep(BATCH_PAUSE)

    def _process_batch(self):
        self.ensure_one()
        # El bloqueo hace que cancelar espere a que termine el lote en curso.
        self.env.cr.execute(
            """SELECT id FROM marketing_domain_conversion
                WHERE id = %s AND state IN ('pending', 'running')
                  FOR NO KEY UPDATE""",
            [self.id],
        )
        if not self.env.cr.fetchone():
            self.invalidate_recordset()
            return

        # Se trabaja con los permisos, idioma y companias de quien lo pidio.
        companies = self.company_id | self.company_ids
        runner = self.with_user(self.create_uid).with_context(
            lang=self.create_uid.lang,
            allowed_company_ids=companies.ids,
            # Sin un correo de "se le ha asignado" por cada oportunidad.
            mail_auto_subscribe_no_notify=True,
            mail_create_nosubscribe=True,
        )
        base_domain = literal_eval(self.domain)
        registrations = runner.env["event.registration"].search(
            expression.AND([
                base_domain, [("id", ">", self.last_id), ("id", "<=", self.max_id)],
            ]),
            order="id", limit=BATCH_SIZE,
        )
        if not registrations:
            self.state = "done"
            return

        people = {}
        for registration, person in runner._identify_people(registrations).items():
            people.setdefault(person, registration)
        existing = self._existing_person_keys([key for key, _partner in people])
        attended = runner._get_attended_events(registrations, base_domain)
        vals_list = [
            runner._prepare_lead_vals(registration, key, partner, attended.get(key, []))
            for (key, partner), registration in people.items()
            if key not in existing
        ]
        created, errors, message = runner._create_leads(vals_list)

        vals = {
            "state": "running",
            "last_id": registrations[-1].id,
            "processed_count": self.processed_count + len(registrations),
            "created_count": self.created_count + created,
            "error_count": self.error_count + errors,
            "skipped_count": self.skipped_count + len(registrations) - created - errors,
        }
        if message:
            vals["error_message"] = message
        if len(registrations) < BATCH_SIZE:
            vals["state"] = "done"
        self.write(vals)

    def _create_leads(self, vals_list):
        """Crea el lote; si falla, uno a uno para aislar los que dan error."""
        Lead = self.env["crm.lead"]
        if not vals_list:
            return 0, 0, False
        try:
            with self.env.cr.savepoint():
                Lead.create(vals_list)
            return len(vals_list), 0, False
        except psycopg2.OperationalError:
            raise
        except Exception:
            _logger.info("Lote con errores en la conversion %s; se crea uno a uno", self.id)
        created, errors, message = 0, 0, False
        for vals in vals_list:
            try:
                with self.env.cr.savepoint():
                    Lead.create([vals])
                created += 1
            except psycopg2.OperationalError:
                raise
            except Exception as error:
                errors += 1
                message = "%s: %s" % (vals["name"], error)
        return created, errors, message

    def _existing_person_keys(self, keys):
        """Personas con oportunidad de este filtro y evento, aunque este perdida o
        sea de otro vendedor (self viene del cron, sin restricciones)."""
        leads = self.env["crm.lead"].sudo().with_context(active_test=False).search([
            ("marketing_person_key", "in", keys),
            ("marketing_conversion_id.filter_id", "=", self.filter_id.id),
            ("marketing_conversion_id.event_id", "=", self.event_id.id),
        ])
        return set(leads.mapped("marketing_person_key"))

    @api.model
    def _identify_people(self, registrations):
        """Devuelve {asistencia: (clave de la persona, contacto)}.

        El contacto es el del asistente, nunca la empresa que compro. Si no esta
        vinculado se busca por correo y nombre; varias personas pueden compartir
        el correo de su empresa, por lo que el correo solo no basta.
        """
        def normalize(name):
            return " ".join((name or "").split()).casefold()

        Partner = self.env["res.partner"]
        # Campo de sead_sale_event_attendees, que puede no estar instalado.
        has_attendee = "attendee_partner_id" in registrations._fields
        emails = {reg: email_normalize(reg.email) or "" for reg in registrations}
        by_identity = {}
        wanted = {email for email in emails.values() if email}
        if wanted:
            for partner in Partner.search(
                [("email_normalized", "in", list(wanted)), ("is_company", "=", False)],
                order="id",
            ):
                by_identity.setdefault(
                    (partner.email_normalized, normalize(partner.name)), partner
                )

        result = {}
        for reg in registrations:
            email, name = emails[reg], normalize(reg.name)
            partner = reg.attendee_partner_id if has_attendee else Partner
            if not partner and email:
                partner = by_identity.get((email, name), Partner)
            if not partner and name and not reg.partner_id.is_company \
                    and normalize(reg.partner_id.name) == name:
                partner = reg.partner_id
            if partner:
                key = "partner:%s" % partner.id
            elif email:
                key = "email:%s|%s" % (email, name)
            elif reg.phone and name:
                key = "phone:%s|%s" % ("".join(filter(str.isdigit, reg.phone)), name)
            else:
                key = "registration:%s" % reg.id
            result[reg] = (key, partner)
        return result

    @api.model
    def _get_attended_events(self, registrations, domain):
        """{clave: [eventos]} con todas las asistencias del filtro de cada persona,
        aunque esten fuera del lote actual."""
        people = self._identify_people(registrations)
        partners = self.env["res.partner"].union(*(p for _key, p in people.values()))
        emails = {reg.email for reg in registrations if reg.email}
        emails |= {partner.email for partner in partners if partner.email}
        matches = [("email", "in", list(emails))]
        if "attendee_partner_id" in registrations._fields:
            matches = expression.OR([matches, [("attendee_partner_id", "in", partners.ids)]])
        related = registrations | registrations.search(expression.AND([domain, matches]))
        attended = {}
        for reg, (key, _partner) in self._identify_people(related).items():
            label = reg.event_id.name
            if reg.registration_type_id:
                label = "%s (%s)" % (label, reg.registration_type_id.name)
            labels = attended.setdefault(key, [])
            if label not in labels:
                labels.append(label)
        return attended

    def _prepare_lead_vals(self, registration, key, partner, attended):
        self.ensure_one()
        person = registration.name or partner.name or registration.email or _("Asistente")
        vals = {
            "type": "opportunity",
            "name": "%s - %s" % (self.event_id.name, person),
            "partner_id": partner.id,
            "contact_name": person,
            "email_from": registration.email or partner.email,
            "phone": registration.phone or partner.phone or partner.mobile,
            "event_id": self.event_id.id,
            "user_id": self.user_id.id,
            "team_id": self.team_id.id,
            "company_id": self.company_id.id,
            "description": Markup("<p>%s</p><ul>%s</ul>") % (
                _("Eventos en los que se registro:"),
                Markup("").join(Markup("<li>%s</li>") % label for label in attended),
            ),
            "marketing_conversion_id": self.id,
            "marketing_person_key": key,
        }
        if "iap_enrich_done" in self.env["crm.lead"]._fields:
            # Evita gastar creditos de Odoo enriqueciendo cada oportunidad del lote.
            vals["iap_enrich_done"] = True
        return vals
