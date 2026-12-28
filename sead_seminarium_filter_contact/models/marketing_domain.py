import logging
from ast import literal_eval

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class MarketingDomain(models.Model):
    _name = "marketing.domain"
    _description = "Filtro de contactos"
    _inherit = ["mail.thread"]

    name = fields.Char(string="Nombre del Filtro", required=True)
    model_id = fields.Many2one(
        "ir.model",
        string="Modelo",
        index=True,
        required=True,
        # Odoo 17 no admite ondelete="restrict" (valor por defecto) hacia ir.model.
        ondelete="cascade",
        default=lambda self: self.env.ref(
            "base.model_res_partner", raise_if_not_found=False
        ),
        domain="[('is_mail_thread', '=', True), ('model', '!=', 'mail.blacklist')]",
    )
    model_name = fields.Char(
        string="Nombre del modelo",
        related="model_id.model",
        readonly=True,
        store=True,
    )
    domain = fields.Char(string="Filtro", default="[]")
    # Campo calculado (no almacenado): aplica el dominio sobre res.partner en vivo.
    res_partner_ids = fields.One2many(
        comodel_name="res.partner",
        string="Contactos",
        compute="_compute_res_partner",
    )

    def _search_partners(self):
        """Contactos que cumplen el filtro. Lanza una excepcion si no es valido."""
        self.ensure_one()
        domain = literal_eval(self.domain or "[]")
        if not isinstance(domain, list):
            raise ValueError("El filtro debe ser una lista de condiciones")
        # El savepoint evita que un error SQL deje inservible la transaccion.
        with self.env.cr.savepoint():
            return self.env["res.partner"].search(domain)

    @api.constrains("domain")
    def _check_domain(self):
        for rec in self:
            try:
                rec._search_partners()
            except Exception as error:
                raise ValidationError(
                    _("El filtro no es valido para contactos: %s", error)
                ) from error

    @api.depends("domain")
    def _compute_res_partner(self):
        for rec in self:
            try:
                rec.res_partner_ids = rec._search_partners()
            except Exception as error:
                # Un filtro invalido no debe mostrar todos los contactos.
                _logger.warning("Filtro de contactos %s no valido: %s", rec.id, error)
                rec.res_partner_ids = False
