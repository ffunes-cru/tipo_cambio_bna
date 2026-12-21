"""El ajuste que copia la cotización vendedor al tipo de cambio de Odoo: apagado no toca nada; prendido escribe
el dólar de cada día en las compañías en pesos, y Odoo convierte con eso."""
from datetime import date, timedelta
from unittest.mock import patch

from odoo.tests import TransactionCase, new_test_user, tagged

from ..models import bna_service
from ..models.cotizacion import PARAMETRO_TIPO_CAMBIO

VIERNES, SABADO, DOMINGO, LUNES = (date(2026, 12, 11) + timedelta(days=dias) for dias in range(4))


@tagged('post_install', '-at_install')
class TestTipoCambioOdoo(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Cotizacion = cls.env['tipo_cambio_bna.cotizacion']
        cls.Cotizacion.search([]).unlink()
        cls.dolar, cls.peso, cls.euro = (cls.env.ref(f'base.{codigo}') for codigo in ('USD', 'ARS', 'EUR'))
        (cls.dolar | cls.peso | cls.euro).active = True
        cls.en_pesos = cls.env['res.company'].create({'name': 'Compañía en pesos', 'currency_id': cls.peso.id})
        cls.en_euros = cls.env['res.company'].create({'name': 'Compañía en euros', 'currency_id': cls.euro.id})
        cls.TipoCambio = cls.env['res.currency.rate']
        cls.TipoCambio.search([('currency_id', '=', cls.dolar.id)]).unlink()
        cls.usuario = new_test_user(cls.env, login='usuario.tc@example.com', groups='base.group_user')

    def _activar(self):
        self.env['ir.config_parameter'].set_param(PARAMETRO_TIPO_CAMBIO, 'True')

    def _del_dolar(self, compania=None):
        """@return dict {fecha: pesos por dólar} de los tipos de cambio del dólar de esa compañía."""
        tipos = self.TipoCambio.search([('currency_id', '=', self.dolar.id),
                                        ('company_id', '=', (compania or self.en_pesos).id)])
        return {tipo.name: round(tipo.inverse_company_rate, 4) for tipo in tipos}

    def test_apagado_no_toca_el_tipo_de_cambio(self):
        self.assertFalse(self.Cotizacion._tipo_cambio_activado(), "viene apagado")
        self.Cotizacion.create({'fecha': VIERNES, 'compra': 1600, 'venta': 1650})
        self.Cotizacion._guardar({LUNES: (1605.0, 1655.0)})
        self.assertFalse(self.TipoCambio.search([('currency_id', '=', self.dolar.id)]))

    def test_prendido_cada_cotizacion_queda_como_tipo_de_cambio(self):
        self._activar()
        respuesta = {VIERNES: (1600.0, 1650.0)}
        with patch.object(bna_service, 'consultar_billete_dolar', return_value=respuesta):
            # La pide un usuario cualquiera, que no puede escribir tipos de cambio: se escribe igual
            self.Cotizacion.with_user(self.usuario)._ultima_hasta(VIERNES)
        self.assertEqual(self._del_dolar(), {VIERNES: 1650.0}, "el vendedor, no el comprador")
        self.assertFalse(self._del_dolar(self.en_euros), "solo las compañías en pesos")
        # Odoo convierte con eso; el fin de semana vale el del viernes
        for dia in (VIERNES, SABADO, DOMINGO):
            self.assertAlmostEqual(self.dolar._convert(100, self.peso, self.en_pesos, dia), 165000.0, 2, dia)
        self.Cotizacion._guardar({LUNES: (1605.0, 1655.0)})
        self.assertEqual(self._del_dolar(), {VIERNES: 1650.0, LUNES: 1655.0})
        self.assertAlmostEqual(self.dolar._convert(100, self.peso, self.en_pesos, LUNES), 165500.0, 2)
        self.assertAlmostEqual(self.dolar._convert(100, self.peso, self.en_pesos, DOMINGO), 165000.0, 2)

    def test_corregir_una_cotizacion_corrige_el_tipo_de_cambio(self):
        self._activar()
        cotizacion = self.Cotizacion.create({'fecha': VIERNES, 'compra': 1600, 'venta': 1650})
        cotizacion.compra = 1610
        self.assertEqual(self._del_dolar(), {VIERNES: 1650.0})
        cotizacion.venta = 1660
        self.assertEqual(self._del_dolar(), {VIERNES: 1660.0})
        # Borrarla no borra el tipo de cambio: ya pudo haberse usado
        cotizacion.unlink()
        self.assertEqual(self._del_dolar(), {VIERNES: 1660.0})

    def test_reemplaza_el_que_ese_dia_estaba_cargado(self):
        """Un tipo de cambio de prueba cargado a mano (p. ej. 5 pesos por dólar) no sobrevive al del banco."""
        de_prueba = self.TipoCambio.create({'currency_id': self.dolar.id, 'company_id': self.en_pesos.id,
                                            'name': VIERNES, 'company_rate': 0.2})
        otro_dia = self.TipoCambio.create({'currency_id': self.dolar.id, 'company_id': self.en_pesos.id,
                                           'name': VIERNES - timedelta(days=30), 'company_rate': 0.2})
        self._activar()
        self.Cotizacion.create({'fecha': VIERNES, 'compra': 1600, 'venta': 1650})
        self.assertAlmostEqual(de_prueba.inverse_company_rate, 1650.0, 4)
        self.assertAlmostEqual(otro_dia.inverse_company_rate, 5.0, 4, msg="los de otros días no se tocan")
        self.assertAlmostEqual(self.dolar._convert(100, self.peso, self.en_pesos, VIERNES), 165000.0, 2)

    def test_al_activarlo_copia_las_que_ya_estaban(self):
        self.Cotizacion.create([{'fecha': VIERNES, 'compra': 1600, 'venta': 1650},
                                {'fecha': LUNES, 'compra': 1605, 'venta': 1655}])
        self.assertFalse(self._del_dolar())
        self.env['res.config.settings'].create({'tipo_cambio_bna_actualizar': True}).set_values()
        self.assertTrue(self.Cotizacion._tipo_cambio_activado())
        self.assertEqual(self._del_dolar(), {VIERNES: 1650.0, LUNES: 1655.0})
        # Apagarlo deja lo escrito y no escribe más
        self.env['res.config.settings'].create({'tipo_cambio_bna_actualizar': False}).set_values()
        self.assertFalse(self.Cotizacion._tipo_cambio_activado())
        self.Cotizacion.create({'fecha': DOMINGO, 'venta': 1700})
        self.assertEqual(self._del_dolar(), {VIERNES: 1650.0, LUNES: 1655.0})

    def test_el_ajuste_esta_en_la_pantalla(self):
        arch = self.env['res.config.settings'].get_view(view_type='form')['arch']
        self.assertIn('tipo_cambio_bna_actualizar', arch)
