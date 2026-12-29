# Copyright 2017 Tecnativa - Jairo Llopis
# Copyright 2018 Tecnativa - David Vidal
# Copyright 2019 Tecnativa - Victor Martin
# Portado a Odoo 17 (autocontenido) por SEAD TEAM
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Seminarium - Filtro de contactos",
    "summary": "Filtros guardados de asistentes y contactos, con conversion en oportunidades",
    "version": "17.0.2.0.0",
    "category": "Contacts",
    "website": "http://sead.pe",
    "author": "SEAD TEAM, Equipo desarrollador",
    "license": "AGPL-3",
    "application": False,
    "installable": True,
    # Autocontenido: no depende de la suite de marketing automation de la v13.
    "depends": [
        "contacts",
        "mail",
        "crm",
        "sead_registro_tipo",  # tipo de asistente
        "sead_crm_event_order_lines",  # evento en la oportunidad
    ],
    "data": [
        "security/ir.model.access.csv",
        "security/marketing_domain_rules.xml",
        "data/ir_cron.xml",
        "views/menuitems.xml",
        "wizard/marketing_domain_convert_views.xml",
        "views/marketing_domain_conversion_views.xml",
        "views/marketing_domain_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sead_seminarium_filter_contact/static/src/live_progressbar.js",
        ],
    },
}
