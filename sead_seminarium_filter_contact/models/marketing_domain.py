from ast import literal_eval

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError

# Condiciones con las que empieza un filtro nuevo. El usuario puede cambiarlas,
# quitarlas o agregar otras desde el editor.
DEFAULT_DOMAINS = {
    "event.registration": "[('event_id', 'ilike', ''), ('state', '!=', 'cancel')]",
    "res.partner": "[]",
}


class MarketingDomain(models.Model):
    _name = "marketing.domain"
    _description = "Filtro de contactos"
    _inherit = ["mail.thread"]

    name = fields.Char(string="Nombre del Filtro", required=True)
    model_name = fields.Selection(
        [("event.registration", "Asistentes de eventos"), ("res.partner", "Contactos")],
        string="Buscar en",
        required=True,
        default=lambda self: self._default_model_name(),
    )
    domain = fields.Char(
        string="Filtro",
        default=lambda self: DEFAULT_DOMAINS[self._default_model_name()],
    )
    conversion_ids = fields.One2many(
        "marketing.domain.conversion", "filter_id", string="Conversiones"
    )
    conversion_count = fields.Integer(compute="_compute_conversion_count")

    @api.model
    def _default_model_name(self):
        can_read = self.env["event.registration"].check_access_rights(
            "read", raise_exception=False
        )
        return "event.registration" if can_read else "res.partner"

    @api.depends("conversion_ids")
    def _compute_conversion_count(self):
        for rec in self:
            rec.conversion_count = len(rec.conversion_ids)

    @api.onchange("model_name")
    def _onchange_model_name(self):
        # Los campos de un modelo no existen en el otro: se empieza de nuevo.
        if self.model_name != self._origin.model_name:
            self.domain = DEFAULT_DOMAINS.get(self.model_name, "[]")
        else:
            self.domain = self._origin.domain

    def _get_domain(self):
        """Condiciones del filtro como lista. Lanza ValueError si no lo son."""
        self.ensure_one()
        domain = literal_eval(self.domain or "[]")
        if not isinstance(domain, list):
            raise ValueError(_("El filtro debe ser una lista de condiciones"))
        return domain

    @api.constrains("domain", "model_name")
    def _check_domain(self):
        for rec in self:
            try:
                # Basta un registro para saber si el filtro es valido. El savepoint
                # evita que un error SQL deje inservible la transaccion.
                with self.env.cr.savepoint():
                    self.env[rec.model_name].search(rec._get_domain(), limit=1)
            except AccessError:
                raise
            except Exception as error:
                raise ValidationError(_("El filtro no es valido: %s", error)) from error

    def action_view_records(self):
        """Abre los resultados en su lista normal, que carga por paginas."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.name,
            "res_model": self.model_name,
            "view_mode": "tree,form",
            "domain": self._get_domain(),
            "context": {"create": False},
        }

    def action_convert(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Convertir en oportunidades"),
            "res_model": "marketing.domain.convert",
            "view_mode": "form",
            "target": "new",
            "context": {"default_filter_id": self.id},
        }

    def action_view_conversions(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Conversiones"),
            "res_model": "marketing.domain.conversion",
            "view_mode": "tree,form",
            "domain": [("filter_id", "=", self.id)],
        }
