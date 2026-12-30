# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    'name': 'Competencia',
    'version': '19.0.1.10.0',
    'category': 'Ventas/Ventas',
    'summary': 'Comparar precios de la competencia con el catálogo propio y el margen.',
    'description': """
Competencia
===========

Módulo para lanzar a mano la lectura de un sitio competidor, emparejar ofertas
con productos propios y guardar la comparación como reporte histórico.

En bases con ``company_onboarding``, se activa por compañía en la pestaña
Aplicaciones (apagada por defecto).
    """,
    'depends': ['product', 'order_bridge'],
    'data': [
        'security/competitor_watch_security.xml',
        'security/ir.model.access.csv',
        'views/site_views.xml',
        'views/report_views.xml',
        'views/competitor_watch_menu.xml',
    ],
    'license': 'LGPL-3',
    'installable': True,
    'application': True,
}
