"""La tabla de cotizaciones: qué se guarda, cuándo se consulta al banco y qué pasa si no responde."""
from datetime import date, timedelta
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import mute_logger

from ..models import bna_service

VIERNES, SABADO, DOMINGO, LUNES = (date(2026, 12, 11) + timedelta(days=dias) for dias in range(4))


@tagged('post_install', '-at_install')
class TestCotizacion(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Cotizacion = cls.env['tipo_cambio_bna.cotizacion']
        cls.Cotizacion.search([]).unlink()
        cls.usuario = new_test_user(cls.env, login='usuario.bna@example.com', groups='base.group_user')

    def _banco(self, respuestas=None, error=False):
        """Reemplaza la consulta al banco.

        @param respuestas dict {fecha: (compra, venta)} que devuelve para cualquier fecha.
        @param error Si el banco no responde.
        @return El patch, para usar con `with`: da el mock con las llamadas."""
        if error:
            return patch.object(bna_service, 'consultar_billete_dolar', side_effect=bna_service.BnaError('caído'))
        return patch.object(bna_service, 'consultar_billete_dolar', return_value=respuestas)

    def test_trae_y_guarda_la_del_dia_pedido(self):
        with self._banco({VIERNES: (1600.0, 1650.0), LUNES: (1605.0, 1655.0)}) as banco:
            cotizacion = self.Cotizacion.with_user(self.usuario)._ultima_hasta(VIERNES)
        banco.assert_called_once_with(VIERNES)
        self.assertEqual((cotizacion.fecha, cotizacion.compra, cotizacion.venta, cotizacion.origen),
                         (VIERNES, 1600.0, 1650.0, 'bna'))
        self.assertFalse(self.Cotizacion.search([('fecha', '=', LUNES)]), "no guarda una posterior a la pedida")
        # La segunda vez ya está guardada: no se vuelve a consultar
        with self._banco(error=True) as banco:
            self.assertEqual(self.Cotizacion._ultima_hasta(VIERNES), cotizacion)
        banco.assert_not_called()

    def test_un_dia_sin_cotizacion_devuelve_la_del_ultimo_dia_habil(self):
        with self._banco({VIERNES: (1600.0, 1650.0), LUNES: (1605.0, 1655.0)}):
            cotizacion = self.Cotizacion._ultima_hasta(DOMINGO)
        self.assertEqual((cotizacion.fecha, cotizacion.venta), (VIERNES, 1650.0))
        self.assertEqual(self.Cotizacion.search([]).mapped('fecha'), [VIERNES])

    def test_si_el_banco_no_responde_avisa_y_no_inventa(self):
        self.Cotizacion.create({'fecha': VIERNES - timedelta(days=1), 'venta': 1500})
        with self._banco(error=True), self.assertRaisesRegex(UserError, 'Banco Nación'):
            self.Cotizacion._ultima_hasta(VIERNES)
        with self._banco({}), self.assertRaisesRegex(UserError, 'Banco Nación'):
            self.Cotizacion._ultima_hasta(VIERNES)
        # Sin reemplazar la consulta: Odoo bloquea la salida a la red en los tests, y es el mismo aviso
        with mute_logger('odoo.addons.tipo_cambio_bna.models.bna_service'), \
                self.assertRaisesRegex(UserError, 'Banco Nación'):
            self.Cotizacion._ultima_hasta(VIERNES)

    def test_la_cargada_a_mano_vale_y_no_se_pisa(self):
        manual = self.Cotizacion.create({'fecha': VIERNES, 'venta': 1700})
        self.assertEqual(manual.origen, 'manual')
        with self._banco(error=True) as banco:
            self.assertEqual(self.Cotizacion._ultima_hasta(VIERNES).venta, 1700)
        banco.assert_not_called()
        with self._banco({VIERNES: (1600.0, 1650.0), LUNES: (1605.0, 1655.0)}):
            self.assertEqual(self.Cotizacion._ultima_hasta(LUNES).venta, 1655.0)
        self.assertEqual(manual.venta, 1700, "la del viernes sigue siendo la cargada a mano")
        self.assertEqual(self.Cotizacion.search_count([('fecha', '=', VIERNES)]), 1)

    def test_una_por_dia_y_con_valor(self):
        self.Cotizacion.create({'fecha': VIERNES, 'venta': 1700})
        with mute_logger('odoo.sql_db'), self.assertRaises(Exception), self.env.cr.savepoint():
            self.Cotizacion.create({'fecha': VIERNES, 'venta': 1701})
        with mute_logger('odoo.sql_db'), self.assertRaises(Exception), self.env.cr.savepoint():
            self.Cotizacion.create({'fecha': SABADO, 'venta': 0})

    def test_la_tarea_programada_trae_lo_nuevo_y_no_falla_si_el_banco_no_responde(self):
        hoy = self.Cotizacion._fields['fecha'].context_today(self.Cotizacion)
        ayer = hoy - timedelta(days=1)
        with self._banco({ayer: (1600.0, 1650.0), hoy: (1605.0, 1655.0)}):
            self.assertTrue(self.Cotizacion._cron_actualizar())
        self.assertEqual(self.Cotizacion.search([]).mapped('fecha'), [hoy, ayer])
        with self._banco(error=True), mute_logger('odoo.addons.tipo_cambio_bna.models.cotizacion'):
            self.assertTrue(self.Cotizacion._cron_actualizar())
        self.assertEqual(self.Cotizacion.search_count([]), 2)
        self.assertEqual(self.env.ref('tipo_cambio_bna.cron_actualizar').code, 'model._cron_actualizar()')

    def test_el_boton_avisa_si_el_banco_no_responde(self):
        with self._banco(error=True), self.assertRaisesRegex(UserError, 'Banco Nación'):
            self.Cotizacion.action_actualizar()
        hoy = self.Cotizacion._fields['fecha'].context_today(self.Cotizacion)
        with self._banco({hoy: (1605.0, 1655.0)}):
            self.assertEqual(self.Cotizacion.action_actualizar()['tag'], 'reload')
        self.assertEqual(self.Cotizacion.search([]).venta, 1655.0)

    def test_un_usuario_las_lee_pero_no_las_cambia(self):
        cotizacion = self.Cotizacion.create({'fecha': VIERNES, 'venta': 1700})
        self.assertEqual(cotizacion.with_user(self.usuario).venta, 1700)
        with self.assertRaises(AccessError):
            cotizacion.with_user(self.usuario).venta = 1
        with self.assertRaises(AccessError):
            self.Cotizacion.with_user(self.usuario).create({'fecha': SABADO, 'venta': 1})
