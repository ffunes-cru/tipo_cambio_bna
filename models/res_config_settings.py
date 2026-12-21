"""@file
Ajuste que activa la copia de la cotización del Banco Nación al tipo de cambio de Odoo."""
from odoo import fields, models

from .cotizacion import PARAMETRO_TIPO_CAMBIO


class ResConfigSettings(models.TransientModel):
    """Ajustes › Opciones generales › Integraciones: dólar del Banco Nación como tipo de cambio."""
    _inherit = 'res.config.settings'

    tipo_cambio_bna_actualizar = fields.Boolean(
        string='Dólar del Banco Nación como tipo de cambio',
        config_parameter=PARAMETRO_TIPO_CAMBIO,
        help='La cotización vendedor billete del Banco Nación de cada día queda como tipo de cambio del dólar '
             'en las compañías que llevan sus cuentas en pesos argentinos. Reemplaza el tipo de cambio que ese '
             'día tuviera cargado.')

    def set_values(self):
        """Guarda los ajustes; al activar la opción, copia las cotizaciones que ya estaban guardadas.

        @return Lo que devuelve el estándar.
        """
        Cotizacion = self.env['tipo_cambio_bna.cotizacion']
        estaba = Cotizacion._tipo_cambio_activado()
        res = super().set_values()
        if self.tipo_cambio_bna_actualizar and not estaba:
            Cotizacion.sudo().search([])._actualizar_tipo_cambio()
        return res
