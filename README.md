# Tipo de cambio BNA

Módulo de Odoo 19 que trae la cotización del **dólar billete del Banco de la Nación Argentina** (comprador y
vendedor) y la guarda por día, para los documentos que tienen que citarla: por ejemplo, una factura pro-forma que
lleva «dólar vendedor billete del Banco Nación del día anterior».

No toca los tipos de cambio de la contabilidad (`res.currency.rate`).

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
