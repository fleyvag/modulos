# Copyright 2017 Tecnativa - Jairo Llopis
# Copyright 2018 Tecnativa - David Vidal
# Copyright 2019 Tecnativa - Victor Martin
# Portado a Odoo 17 (autocontenido) por SEAD TEAM
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Seminarium - Filtro de contactos",
    "summary": "Segmentacion de contactos mediante filtros guardados (marketing.domain)",
    "version": "17.0.1.0.0",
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
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/menuitems.xml",
        "views/marketing_domain_views.xml",
    ],
}
