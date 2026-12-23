{
    'name': 'Ventas - Registro de asistentes a eventos',
    'version': '17.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Registra asistentes de eventos desde la orden de venta confirmada',
    'description': """
Agrega la pestaña "Eventos" en la orden de venta confirmada:
- El vendedor registra una línea por asistente
- Creado en, contacto, evento y origen se completan automáticamente
- El correo se toma del contacto elegido como asistente
- No permite registrar más asistentes que entradas vendidas
- Al cancelar la venta, sus asistentes pasan a cancelados y se libera el cupo

Reemplaza la creación automática de asistentes de Odoo al confirmar la venta.
    """,
    'depends': ['event_sale'],
    'data': [
        'views/sale_order_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
