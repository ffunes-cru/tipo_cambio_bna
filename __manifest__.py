{
    'name': 'Tipo de cambio BNA',
    'summary': 'Cotización del dólar billete del Banco de la Nación Argentina, traída de su página y guardada por día',
    'version': '19.0.1.1.0',
    'category': 'Accounting/Localizations',
    'license': 'LGPL-3',
    'author': 'Franco Funes',
    'depends': ['base_setup'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_cron.xml',
        'views/cotizacion_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': True,
    'application': False,
}
