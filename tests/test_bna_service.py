"""Lectura de la página del Banco Nación (funciones puras): ningún test sale a la red."""
from datetime import date

from odoo.tests import BaseCase, tagged
from odoo.tools import mute_logger

from ..models import bna_service

## Respuesta de la página del banco, como la devuelve hoy.
HTML_BNA = """
<table class="table">
  <thead><tr><th>Monedas</th><th>Compra</th><th>Venta</th><th>Fecha</th></tr></thead>
  <tbody>
    <tr><td>Dolar U.S.A</td><td>1.600,0000</td><td>1.650,0000</td><td>15/12/2026</td></tr>
    <tr><td>Dolar U.S.A</td><td class="dest">1595,0000</td><td>1645,5000</td><td>16/12/2026</td></tr>
  </tbody>
</table>"""


@tagged('post_install', '-at_install')
class TestBnaService(BaseCase):

    def test_lee_la_tabla(self):
        self.assertEqual(bna_service.leer_tabla(HTML_BNA), {
            date(2026, 12, 15): (1600.0, 1650.0), date(2026, 12, 16): (1595.0, 1645.5)})

    def test_lee_los_dos_formatos_de_numero(self):
        self.assertEqual(bna_service._numero('1.650,0000'), 1650.0)
        self.assertEqual(bna_service._numero('1650,50'), 1650.5)
        self.assertEqual(bna_service._numero(' 1650.2500 '), 1650.25)

    def test_una_respuesta_sin_la_tabla_es_un_error_no_una_cotizacion(self):
        for html in ('', None, '<html>Mantenimiento</html>', '<table><tr><td>Dolar</td><td>1</td></tr></table>'):
            with self.assertRaises(bna_service.BnaError):
                bna_service.leer_tabla(html)
        with self.assertRaises(bna_service.BnaError):
            bna_service.leer_tabla(HTML_BNA.replace('1.650,0000', '0,0000'))
        with self.assertRaises(bna_service.BnaError):
            bna_service.leer_tabla(HTML_BNA.replace('15/12/2026', 'ayer'))
        with self.assertRaises(bna_service.BnaError):
            bna_service.leer_tabla(HTML_BNA.replace('1.650,0000', 's/c'))

    def test_una_tabla_sin_filas_del_dolar_no_es_un_error(self):
        """El banco contesta la tabla vacía cuando no hay cotización cerca de esa fecha."""
        vacia = '<table><tr><th>Monedas</th><th>Compra</th><th>Venta</th><th>Fecha</th></tr></table>'
        self.assertEqual(bna_service.leer_tabla(vacia), {})
        otra = vacia.replace('</table>', '<tr><td>Euro</td><td>1,0</td><td>2,0</td><td>15/12/2026</td></tr></table>')
        self.assertEqual(bna_service.leer_tabla(otra), {})

    def test_un_dia_sin_cotizacion_toma_el_ultimo_dia_habil_anterior(self):
        """El banco contesta con los días hábiles cercanos: para un domingo, el lunes siguiente."""
        lunes = {date(2026, 12, 14): (1605.0, 1655.0)}
        respuestas = {date(2026, 12, 13): lunes, date(2026, 12, 12): lunes,
                      date(2026, 12, 11): {date(2026, 12, 10): (1590.0, 1640.0),
                                           date(2026, 12, 11): (1600.0, 1650.0), **lunes}}
        pedidas = []

        def consultar(fecha):
            pedidas.append(fecha)
            return respuestas[fecha]

        leidas = bna_service.ultimas_hasta(date(2026, 12, 13), consultar=consultar)
        self.assertEqual(max(leidas), date(2026, 12, 11))
        self.assertNotIn(date(2026, 12, 14), leidas, "nunca una cotización posterior a la fecha pedida")
        self.assertEqual(pedidas, [date(2026, 12, 13), date(2026, 12, 12), date(2026, 12, 11)])

    def test_sin_cotizacion_en_varios_dias_es_un_error(self):
        with self.assertRaises(bna_service.BnaError):
            bna_service.ultimas_hasta(date(2026, 12, 13), consultar=lambda fecha: {}, dias=3)

    def test_la_consulta_real_esta_bloqueada_en_los_tests(self):
        """Odoo bloquea las llamadas externas en los tests: se ve como "el banco no responde"."""
        with mute_logger('odoo.addons.tipo_cambio_bna.models.bna_service'), self.assertRaises(bna_service.BnaError):
            bna_service.consultar_billete_dolar(date(2026, 12, 16))
