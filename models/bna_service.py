"""@file
Cotización del dólar billete del Banco de la Nación Argentina, leída de su página pública.

Funciones puras (sin ORM): las usa `tipo_cambio_bna.cotizacion`, que guarda lo leído.

El banco no publica una API: se lee la tabla del histórico de su cotizador
(`/Cotizador/HistoricoPrincipales?id=billetes&fecha=dd/mm/aaaa&idMoneda=22`), que devuelve las cotizaciones de los
días hábiles cercanos a la fecha pedida, con las columnas *Monedas, Compra, Venta, Fecha*. Si la página cambia o
no responde, **no se sabe** la cotización: se informa el error y nunca se inventa un valor (la carga a mano queda
en `tipo_cambio_bna.cotizacion`).

Se consulta con `requests` para que los tests de Odoo, que bloquean las llamadas externas, no salgan a la red.
"""
import logging
import re
from datetime import datetime, timedelta

import requests

_logger = logging.getLogger(__name__)

## Página del histórico de cotizaciones billete.
BNA_URL = "https://www.bna.com.ar/Cotizador/HistoricoPrincipales"

## Identificador del dólar estadounidense en el cotizador del banco.
BNA_MONEDA_DOLAR = 22

## Tiempo máximo de espera de cada consulta, en segundos.
BNA_TIMEOUT = 8

## Días hacia atrás que se busca la última cotización (fines de semana largos y feriados).
BNA_DIAS_ATRAS = 7


class BnaError(Exception):
    """La página del banco no respondió o no se pudo leer: la cotización es desconocida."""


def _numero(texto):
    """@param texto Importe como lo escribe el banco ("1.650,0000" o "1650.0000").
    @return El importe como float."""
    texto = texto.strip()
    if ',' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    return float(texto)


def leer_tabla(html):
    """Lee la tabla del histórico.

    @param html Respuesta de la página.
    @return dict {fecha (date): (compra, venta)} con las filas del dólar; vacío si no hay ninguna.
    @throws BnaError Si la respuesta no trae la tabla esperada.
    """
    filas = re.findall(r'<tr[^>]*>(.*?)</tr>', html or '', flags=re.S | re.I)
    celdas = [[re.sub(r'<[^>]+>', '', celda).strip()
               for celda in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', fila, flags=re.S | re.I)] for fila in filas]
    if not any(len(fila) == 4 and fila[1].lower() == 'compra' and fila[2].lower() == 'venta' for fila in celdas):
        raise BnaError("La página del Banco Nación no devolvió la tabla de cotizaciones.")
    cotizaciones = {}
    for fila in celdas:
        if len(fila) != 4 or 'dolar' not in fila[0].lower().replace('ó', 'o'):
            continue
        try:
            fecha = datetime.strptime(fila[3], '%d/%m/%Y').date()
            compra, venta = _numero(fila[1]), _numero(fila[2])
        except ValueError as error:
            raise BnaError(f"No se pudo leer la cotización del Banco Nación: {fila}") from error
        if venta <= 0 or compra <= 0:
            raise BnaError(f"El Banco Nación informó una cotización sin valor: {fila}")
        cotizaciones[fecha] = (compra, venta)
    return cotizaciones


def consultar_billete_dolar(fecha, timeout=BNA_TIMEOUT):
    """Cotizaciones del dólar billete de los días hábiles cercanos a una fecha.

    @param fecha Fecha (date) que se consulta.
    @param timeout Segundos de espera.
    @return dict {fecha (date): (compra, venta)}; puede no incluir la fecha pedida (fin de semana o feriado).
    @throws BnaError Si la página no responde o no trae la tabla.
    """
    try:
        respuesta = requests.get(BNA_URL, timeout=timeout, headers={'User-Agent': 'Mozilla/5.0'}, params={
            'id': 'billetes', 'fecha': fecha.strftime('%d/%m/%Y'), 'idMoneda': BNA_MONEDA_DOLAR})
        respuesta.raise_for_status()
    except requests.RequestException as error:
        _logger.warning("Banco Nación: no se pudo consultar la cotización del %s: %s", fecha, error)
        raise BnaError("No se pudo consultar la cotización del Banco Nación.") from error
    return leer_tabla(respuesta.text)


def ultimas_hasta(fecha, consultar=None, dias=BNA_DIAS_ATRAS):
    """Cotizaciones conocidas hasta una fecha, buscando hacia atrás hasta encontrar la última.

    @param fecha Fecha (date) límite: interesa la última cotización de ese día o anterior.
    @param consultar Función que consulta una fecha; por defecto, consultar_billete_dolar().
    @param dias Días hacia atrás que se busca.
    @return dict {fecha: (compra, venta)} con todo lo leído que no es posterior a `fecha`; no vacío.
    @throws BnaError Si la página falla, o no hay cotización en esos días.
    """
    consultar = consultar or consultar_billete_dolar
    leidas = {}
    for atras in range(dias + 1):
        dia = fecha - timedelta(days=atras)
        leidas.update({f: valores for f, valores in consultar(dia).items() if f <= fecha})
        if leidas:
            return leidas
    raise BnaError(f"El Banco Nación no informa cotizaciones entre el {fecha - timedelta(days=dias)} y el {fecha}.")
