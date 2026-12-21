# Tipo de cambio BNA

Módulo de Odoo 19 que trae la cotización del **dólar billete del Banco de la Nación Argentina** (comprador y
vendedor) y la guarda por día, para los documentos que tienen que citarla: por ejemplo, una factura pro-forma que
lleva «dólar vendedor billete del Banco Nación del día anterior».

Por defecto no toca los tipos de cambio de Odoo (`res.currency.rate`). Se puede activar que además los cargue:
ver [Usarlo como tipo de cambio de Odoo](#usarlo-como-tipo-de-cambio-de-odoo).

## De dónde sale

El banco no publica una API. Se lee la tabla del histórico de su página pública:

```
https://www.bna.com.ar/Cotizador/HistoricoPrincipales?id=billetes&fecha=dd/mm/aaaa&idMoneda=22
```

Devuelve las cotizaciones de los días hábiles cercanos a la fecha pedida. Como es una página y no una API, puede
cambiar sin aviso: si no responde o no trae la tabla esperada, el módulo informa el error y **nunca inventa un
valor**. Para ese caso está la carga a mano.

## Cómo se llena la tabla

| Forma | Cuándo |
|---|---|
| Tarea programada *Tipo de cambio BNA: traer la cotización del dólar billete* | Una vez por día. Si el banco no responde, lo anota en el registro y sigue. |
| A pedido de otro módulo | Cuando necesita la cotización de un día que todavía no está guardada. |
| Botón **Traer del Banco Nación** | En la lista de cotizaciones. |
| A mano | Un administrador la carga en la lista. Una cotización cargada a mano no se pisa con la del banco. |

La lista está en **Ajustes › Técnico › Cotizaciones Banco Nación** (modo desarrollador). Todos los usuarios
internos la leen; la modifica el grupo *Administración / Ajustes*. Un módulo que la use puede sumar su propio menú
a la acción `tipo_cambio_bna.action_cotizacion` y dar permiso de escritura a su grupo.

## Usarlo desde otro módulo

```python
cotizacion = self.env['tipo_cambio_bna.cotizacion']._ultima_hasta(fecha)
cotizacion.venta   # vendedor
cotizacion.compra  # comprador
cotizacion.fecha   # día al que corresponde
```

`_ultima_hasta(fecha)` devuelve la cotización de ese día o, si ese día no hubo (fin de semana o feriado), la del
último día hábil anterior, buscando hasta siete días atrás. Si no está guardada y el banco no responde, levanta
`UserError` con un mensaje para el usuario.

## Usarlo como tipo de cambio de Odoo

Odoo convierte entre monedas con su propia tabla de tipos de cambio. Si esa tabla tiene un valor de prueba o
viejo, todo lo que Odoo pasa de dólares a pesos sale mal: por ejemplo, el ingreso esperado de una oportunidad
del CRM cuando la cotización está en dólares.

Con **Ajustes › Opciones generales › Integraciones › Dólar del Banco Nación como tipo de cambio** activado:

| Qué pasa | Detalle |
|---|---|
| Cada cotización que se guarda queda como tipo de cambio del dólar de ese día. | Se usa el **vendedor**. Vale para la tarea diaria, el pedido de otro módulo, el botón y la carga a mano. |
| En qué compañías | Las que llevan sus cuentas en pesos argentinos. |
| Si ese día ya había un tipo de cambio cargado | Lo reemplaza: con la opción activada, la fuente es el banco. Los de otros días no se tocan. |
| Fines de semana y feriados | No hay cotización: Odoo usa la del último día anterior. |
| Al activarlo | Copia las cotizaciones que ya estaban guardadas. |
| Corregir una cotización | Corrige el tipo de cambio. Borrarla no lo borra. |

Viene apagado. Antes de activarlo conviene saber que es el dólar **billete**: si la contabilidad de la compañía
tiene que usar otro (por ejemplo, el divisa), no es este. Lo ya convertido no se recalcula: los documentos
guardan el valor con el que se convirtieron.

## Alcance

Solo el dólar billete. La página del banco publica también euro y real, y las cotizaciones divisa: no se traen.

## Tests

```
odoo-bin -d <base> -i tipo_cambio_bna --test-tags /tipo_cambio_bna --stop-after-init
```

Ningún test sale a la red: la consulta al banco se reemplaza, y los que no la reemplazan comprueban que Odoo la
bloquea.

## Licencia

LGPL-3. Ver [LICENSE](LICENSE).
