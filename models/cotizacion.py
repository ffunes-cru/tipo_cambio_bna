"""@file
Cotizaciones del dólar billete del Banco Nación, guardadas por día."""
import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from . import bna_service

_logger = logging.getLogger(__name__)

## Parámetro del sistema que activa la carga del tipo de cambio de Odoo (Ajustes › Opciones generales).
PARAMETRO_TIPO_CAMBIO = 'tipo_cambio_bna.actualizar_tipo_cambio'


class Cotizacion(models.Model):
    """Cotización del dólar billete del Banco Nación de un día (`tipo_cambio_bna.cotizacion`).

    Se llena de tres formas: una tarea programada diaria (_cron_actualizar()), el pedido de otro módulo que
    necesita la de un día que todavía no está (_ultima_hasta()) y la carga a mano de un administrador, para cuando
    la página del banco no responde.

    No es la tabla de tipos de cambio de Odoo (`res.currency.rate`), que es la de la contabilidad: acá queda
    lo que publicó el banco, comprador y vendedor, para los documentos que tienen que citar esa cotización.
    Si se activa en los ajustes, la cotización vendedor de cada día se copia además a esa tabla
    (_actualizar_tipo_cambio()), para que Odoo convierta dólares a pesos con un valor real.
    """
    _name = 'tipo_cambio_bna.cotizacion'
    _description = 'Cotización del dólar billete del Banco Nación'
    _order = 'fecha desc'
    _rec_name = 'fecha'

    fecha = fields.Date(string='Fecha', required=True, default=fields.Date.context_today)
    compra = fields.Float(string='Comprador', digits=(16, 4))
    venta = fields.Float(string='Vendedor', digits=(16, 4), required=True)
    origen = fields.Selection([('bna', 'Banco Nación'), ('manual', 'Cargada a mano')], string='Origen',
                              default='manual', required=True, readonly=True)

    _fecha_unica = models.Constraint('UNIQUE(fecha)', 'Ya hay una cotización del Banco Nación para ese día.')
    _venta_positiva = models.Constraint('CHECK(venta > 0)', 'La cotización vendedor tiene que ser mayor que cero.')

    @api.model_create_multi
    def create(self, vals_list):
        """Crea las cotizaciones y, si está activado, las copia al tipo de cambio de Odoo.

        @param vals_list Lista de valores.
        @return Los registros creados.
        """
        cotizaciones = super().create(vals_list)
        cotizaciones._actualizar_tipo_cambio()
        return cotizaciones

    def write(self, vals):
        """Escribe y, si cambió la fecha o el vendedor y está activado, actualiza el tipo de cambio de Odoo.

        @param vals Valores a escribir.
        @return True.
        """
        res = super().write(vals)
        if {'fecha', 'venta'} & set(vals):
            self._actualizar_tipo_cambio()
        return res

    @api.model
    def _tipo_cambio_activado(self):
        """@return True si los ajustes piden copiar la cotización al tipo de cambio de Odoo."""
        return self.env['ir.config_parameter'].sudo().get_param(PARAMETRO_TIPO_CAMBIO, 'False') == 'True'

    def _actualizar_tipo_cambio(self):
        """Si está activado, deja la cotización **vendedor** de estos días como tipo de cambio del dólar de Odoo.

        Escribe `res.currency.rate` del dólar, con la fecha de la cotización, en cada compañía que lleva sus
        cuentas en pesos argentinos. Si ese día ya tenía un tipo de cambio, lo reemplaza: con la opción activada,
        la fuente es el banco. Odoo convierte con el último tipo de cambio de la fecha o anterior, así que un fin
        de semana vale el del viernes.

        Nunca borra: eliminar una cotización, o cambiarle la fecha, deja el tipo de cambio que ya se había
        escrito. Lo hace con sudo, porque la cotización de un día la puede pedir cualquier usuario
        (_ultima_hasta()).

        @return Los tipos de cambio (`res.currency.rate`) creados o modificados.
        """
        TipoCambio = self.env['res.currency.rate'].sudo()
        dolar = self.env.ref('base.USD', raise_if_not_found=False)
        peso = self.env.ref('base.ARS', raise_if_not_found=False)
        if not self or not dolar or not peso or not self._tipo_cambio_activado():
            return TipoCambio
        # Los tipos de cambio viven en la compañía principal; las sucursales usan los de ella
        companias = self.env['res.company'].sudo().search([('currency_id', '=', peso.id), ('parent_id', '=', False)])
        escritos = TipoCambio
        for cotizacion in self.sudo():
            for compania in companias:
                existente = TipoCambio.search([('currency_id', '=', dolar.id), ('company_id', '=', compania.id),
                                               ('name', '=', cotizacion.fecha)], limit=1)
                if existente:
                    existente.inverse_company_rate = cotizacion.venta
                else:
                    existente = TipoCambio.create({
                        'currency_id': dolar.id, 'company_id': compania.id, 'name': cotizacion.fecha,
                        'inverse_company_rate': cotizacion.venta})
                escritos |= existente
        return escritos

    @api.model
    def _guardar(self, leidas):
        """Guarda las cotizaciones leídas del banco que todavía no están. Las cargadas a mano no se pisan.

        @param leidas dict {fecha (date): (compra, venta)}.
        @return Los registros creados.
        """
        propio = self.sudo()
        existentes = set(propio.search([('fecha', 'in', list(leidas))]).mapped('fecha'))
        return propio.create([{'fecha': dia, 'compra': compra, 'venta': venta, 'origen': 'bna'}
                              for dia, (compra, venta) in sorted(leidas.items()) if dia not in existentes])

    @api.model
    def _ultima_hasta(self, fecha):
        """Última cotización de un día o anterior, consultando al banco si ese día no está guardado.

        Con la cotización de ese mismo día guardada (leída antes, o cargada a mano) no se consulta nada. Si no,
        se le pide al banco y se guarda lo que informe: si ese día no hubo cotización (fin de semana o feriado),
        vale la del último día hábil anterior.

        @param fecha Fecha (date) límite.
        @return Registro con la cotización (leído con sudo: lo puede usar cualquier usuario).
        @throws UserError Si no está guardada y el banco no responde o no informa ninguna en esos días.
        """
        propio = self.sudo()
        guardada = propio.search([('fecha', '=', fecha)], limit=1)
        if guardada:
            return guardada
        try:
            self._guardar(bna_service.ultimas_hasta(fecha))
        except bna_service.BnaError as error:
            raise UserError(_(
                "No se pudo obtener la cotización del dólar del Banco Nación del %(fecha)s: %(error)s\n"
                "Probá de nuevo en unos minutos. Si sigue sin responder, un administrador puede cargarla a mano "
                "en Cotizaciones Banco Nación.",
                fecha=fecha.strftime('%d/%m/%Y'), error=error)) from error
        ultima = propio.search([('fecha', '<=', fecha), ('fecha', '>=', fecha - timedelta(
            days=bna_service.BNA_DIAS_ATRAS))], order='fecha desc', limit=1)
        if not ultima:
            raise UserError(_("No hay cotización del dólar del Banco Nación hasta el %s.",
                              fecha.strftime('%d/%m/%Y')))
        return ultima

    @api.model
    def _cron_actualizar(self):
        """Tarea programada: trae las cotizaciones que el banco informa hasta hoy. Si el banco no responde, lo
        anota en el registro y sigue: la de un día que falte se pide sola cuando alguien la necesita.

        @return True.
        """
        try:
            creadas = self._guardar(bna_service.ultimas_hasta(fields.Date.context_today(self)))
        except bna_service.BnaError as error:
            _logger.warning("Tipo de cambio BNA: no se pudo actualizar: %s", error)
            return True
        _logger.info("Tipo de cambio BNA: %s cotización(es) nueva(s)", len(creadas))
        return True

    def action_actualizar(self):
        """Botón *Traer del Banco Nación* de la lista: lo mismo que la tarea programada, pero avisa si falla.

        @return Acción que recarga la lista.
        @throws UserError Si el banco no responde.
        """
        try:
            self._guardar(bna_service.ultimas_hasta(fields.Date.context_today(self)))
        except bna_service.BnaError as error:
            raise UserError(_("No se pudo consultar al Banco Nación: %s", error)) from error
        return {'type': 'ir.actions.client', 'tag': 'reload'}
