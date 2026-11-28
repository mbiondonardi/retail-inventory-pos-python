# Guía de uso y prueba manual

Esta guía explica qué hace el sistema, para qué sirve cada pantalla y cómo recorrerlo de
punta a punta para comprobar a mano que cumple el enunciado. Está pensada para que cualquier
integrante del grupo (o el profesor) pueda probarlo sin haber leído el código.

El recorrido de la sección 4 está verificado: se ejecutaron las mismas operaciones, con los
mismos datos, sobre una base con la demo recién cargada, y dieron los resultados que figuran
acá.

---

## 1. Qué hace el sistema, en una página

Una cadena de comercios tiene **un Centro de Distribución (CD)** y **varios locales**.

- El **CD** le compra mercadería a los proveedores y la guarda.
- Cuando a un **local** le falta mercadería, le pide reposición al CD.
- El CD arma **bultos** (cajas), les pone un **precinto de seguridad** numerado y los manda
  al local con un **remito**.
- El local recibe el bulto y revisa el precinto:
  - **Precinto intacto** → el bulto queda verificado. Cuando están verificados **todos** los
    bultos del remito, la mercadería se puede vender.
  - **Precinto roto** → la mercadería se descarta como **merma**. Nunca se vende.
- El local **vende** al público y acepta **devoluciones**.

La regla más importante del enunciado es: **nada se puede vender si no pasó por la
verificación del precinto**.

### Los 4 "baldes" de stock

Para cumplir esa regla, el stock de cada producto en cada lugar se divide en cuatro:

| Balde | Qué significa | ¿Se puede vender? |
|---|---|---|
| **Disponible** | Mercadería verificada, en góndola | Sí |
| **Reservado** | (solo CD) Ya está metida en un bulto, esperando salir | No |
| **En tránsito** | (solo locales) Viene viajando en el camión | No |
| **Merma** | Llegó con precinto roto, o el cliente la devolvió rota | Nunca |

La pantalla **Inventario** muestra los cuatro baldes. Es la forma más directa de ver que
cada operación movió la mercadería al lugar correcto.

### El ciclo de vida de un bulto

```
PREPARADO ──► PRECINTADO ──► EN TRÁNSITO ──► RECIBIDO ──► VERIFICADO   (precinto intacto)
    │              │                                 └──► RECHAZADO    (precinto roto)
    └──────────────┴──► ANULADO   (el CD lo desarma antes de despacharlo)
```

Cada paso queda registrado con fecha y motivo, y ese historial no se puede modificar.

El **remito** que acompaña a los bultos también se verifica: cuando se controlaron todos sus
bultos queda `VERIFICADO` (o `VERIFICADO C/ RECHAZO` si alguno llegó roto). Recién ahí lo de
los bultos verificados pasa a *disponible*: "remito y contenedor verificados".

---

## 2. Cómo arrancar

### Requisitos
- Python 3.11 o superior.
- `pip install pytest` (sólo para los tests automáticos).

### Abrir el sistema con una base limpia (recomendado para probar)

```powershell
cd <carpeta del proyecto>\TP-DAO
python main.py --db datos\prueba_manual.db
```

Si ese archivo no existe, el sistema lo crea y carga una **demo**: 1 CD, 3 locales,
3 proveedores, 6 productos, compras recibidas, un bulto verificado, un bulto rechazado,
3 ventas y una devolución. La ventana abre maximizada.

**Para volver a empezar de cero**: cerrá el programa y borrá `datos\prueba_manual.db`.

### Tests automáticos

```powershell
pytest -v
```

Tienen que pasar los 181.

---

## 3. Las pantallas

Algunas cosas funcionan igual en todo el sistema:

- **Las listas desplegables sólo ofrecen lo que tiene sentido.** Por ejemplo, en Compras, al
  elegir un proveedor sólo aparecen sus productos; en Logística, el paso "Despachar" sólo
  ofrece bultos ya precintados. Si una lista dice **"— sin opciones —"**, es que todavía no
  hay nada en condiciones para ese paso.
- **Los números de ticket, bulto, precinto, remito y nota de crédito se proponen solos.** Se
  pueden cambiar, pero no hace falta.
- **Las acciones que no se pueden deshacer** (cancelar una orden, rechazar un bulto, eliminar
  una categoría) y las bajas de maestros piden confirmación.
- **Las tablas se actualizan solas** después de cada operación. Arriba a la derecha, en la
  cabecera, se ve el **último evento** del sistema: es el patrón **Observer** funcionando.
  Cada operación (altas de maestros, órdenes de compra y de reposición, cada paso logístico,
  ventas, devoluciones, ajustes y movimientos de stock) deja ahí una frase que la describe,
  y la lista completa queda en la bitácora del Inicio.
- **Colores en las tablas**: verde = terminado bien, amarillo = en curso, rojo = problema
  (rechazado, cancelado o stock crítico).
- **Fila seleccionada**: se marca con un **recuadro** (negro en modo claro, blanco en modo
  oscuro), no con color, para no confundirla con los colores de estado.
- **Tablas**: todo el contenido va centrado; se desplazan en vertical (rueda del mouse) y en
  horizontal (Shift + rueda, o la barra inferior).
- **Modo oscuro**: botón **"Modo claro / Modo oscuro"** arriba a la derecha (o menú Archivo).
  La elección se recuerda para la próxima vez. El sistema arranca en modo oscuro.
- **Listas desplegables**: la lista se abre tan ancha como la opción más larga, así se lee
  completa aunque el campo sea angosto.

### Inicio
Muestra el **recorrido de trabajo en 4 pasos** (Compras → Reposición → Logística → Ventas),
con un botón para ir a cada pantalla. Abajo: ingresos netos (lo cobrado menos lo devuelto),
tickets, bultos por verificar (en viaje o recibidos sin inspeccionar), alertas de stock mínimo y la bitácora de eventos.

### Maestros
Cuatro solapas, y en cada una se puede **dar de alta, modificar y dar de baja**. Tocando una
fila de la tabla, se carga sola en el formulario "Modificar o dar de baja". Lo dado de baja
sigue en la tabla (en amarillo, estado *De baja*) y se puede **Reactivar**.
- **Locales y CD**: alta de sucursales; se modifican nombre y dirección (el código no). El CD
  es uno solo, ya viene creado y no se puede dar de baja. Un local sólo se da de baja si no
  tiene stock, bultos en camino ni órdenes de reposición abiertas; dado de baja, no vende, no
  recibe bultos ni pide reposición.
- **Proveedores**: el CUIT se valida (11 dígitos, tipo de contribuyente y dígito verificador
  por Módulo 11) y no puede repetirse; se modifican razón social y contacto (el CUIT no). Sólo
  se da de baja sin productos activos ni órdenes de compra pendientes.
- **Productos**: alta (SKU único) y modificación de nombre, categoría, proveedor, precios y
  stock mínimo. Sólo se da de baja si no quedan unidades en la red ni pedidos abiertos que lo
  incluyan. Un stock mínimo de `0` significa "sin punto de reposición": ese producto nunca
  aparece como crítico ni se sugiere reponerlo.
- **Categorías**: alta y modificación; se pueden **eliminar** sólo si no tienen productos.

### Inventario
Elegís una ubicación y ves los 4 baldes de cada producto. En rojo, los que están en su
mínimo o por debajo (en el CD el mínimo es el triple del de un local, porque abastece a
todos; es la misma regla que usa Compras para sugerir qué comprar). A la izquierda, el **ajuste por conteo físico**: si contaste la
mercadería y no coincide, cargás lo que contaste y el sistema corrige el disponible.

### Compras
- **Nueva orden de compra**: elegís proveedor (aparecen sólo sus productos) y el costo se
  completa solo. La orden queda `PENDIENTE`: todavía no entra nada al stock.
- **Recibir mercadería**: seleccionás la orden en la tabla. Pasa a `RECIBIDA` y el stock del
  CD sube.
- **Ver faltantes del CD y sugerir compras**: lista lo que le falta al CD. Elegís qué
  productos comprar (Ctrl/Shift + clic, o **Seleccionar todos**) y el botón emite una orden
  por proveedor sólo con los seleccionados.

### Reposición
- **Nuevo pedido de un local**: queda `SOLICITADA`.
- **¿Qué le falta a este local?**: lista los faltantes. Elegís cuáles pedir (Ctrl/Shift +
  clic; también hay **Seleccionar todos** y **Ninguno**) y **Emitir orden de reposición con
  los seleccionados** crea una sola orden con esos productos.
- La orden avanza sola: `EN_PREPARACION` cuando el CD arma el bulto, `DESPACHADA` cuando
  sale, `COMPLETADA` cuando el local la verifica. La columna **Enviado** muestra cuánto se
  mandó contra cuánto se pidió.
- Si el CD despacha sólo una parte (por ejemplo, porque no tenía stock de todo), la orden
  queda `DESPACHADA` y sigue abierta: en Logística se le puede armar otro bulto con lo que
  falta, y se completa cuando se envió y verificó todo.
- **Cancelar** sólo se puede mientras la orden está `SOLICITADA`. Cuando el CD ya armó un
  bulto para ella, esa mercadería está reservada y la orden ya no se cancela (si el CD anula
  todos sus bultos, la orden vuelve a `SOLICITADA` y ahí sí se puede cancelar).
- **Cerrar orden con faltante**: para una orden `DESPACHADA` en parte cuando el CD no va a
  mandar el resto. Sólo se permite si no le quedan bultos en camino; pasa a `COMPLETADA` y el
  faltante queda anotado en sus observaciones.

### Logística
El corazón del enunciado. La pantalla tiene **5 pasos numerados** a la izquierda, que siguen
el recorrido físico del bulto:

1. **Armar un bulto en el CD**: local destino, producto, cantidad y (opcional) la orden de
   reposición que se está atendiendo. El stock del CD pasa de *disponible* a *reservado*.
   Si elegís una orden, el bulto sólo puede llevar productos de esa orden y no más de lo que
   falta armar (una orden de 20 se puede atender, por ejemplo, con dos bultos de 10).
2. **Precintar**: elegís el bulto preparado; el número de precinto se propone solo y no se
   puede repetir nunca.
3. **Despachar desde el CD**: elegís el bulto precintado. Se emite el remito y el bulto pasa a
   *en tránsito*, las dos cosas en una sola operación: si algo falla, no queda un remito
   suelto. En el local todavía **no** se puede vender. Con la casilla **"Incluir en el mismo
   remito los demás bultos precintados para ese local"**, un solo remito ampara varios bultos.
4. **Recibir en el local**: elegís el bulto en tránsito → **Registrar llegada**. El bulto
   queda *recibido*; la mercadería sigue *en tránsito* hasta inspeccionar el precinto.
5. **Verificar el precinto**: elegís el bulto recibido y uno de dos botones:
   - **Precinto intacto: ingresar** → el bulto queda *verificado*. Si era el último bulto del
     remito, el remito queda verificado y la mercadería pasa a *disponible*. Si faltan otros
     bultos del remito, sigue *en tránsito* (en la tabla figura `VERIFICADO (espera remito)`).
   - **Precinto roto: rechazar** → pide confirmación y la mercadería va a *merma*.

A la derecha, las tablas de **Bultos** (con los botones "Ver historial" y "Anular bulto
seleccionado") y de **Remitos** (con el botón para ver el comprobante). Un bulto que todavía
no salió del CD (preparado, o precintado sin remito) se puede **anular**: pasa a `ANULADO`, su
mercadería vuelve a *disponible* en el CD y, si tenía precinto, ese número queda inutilizado.

### Ventas
- **Nueva venta**, en dos partes:
  1. **Armar el pedido**: elegís el local y vas agregando productos (aparecen sólo los que
     tienen stock disponible en ese local). Podés agregar varios productos distintos. Cada
     local tiene su propio pedido en curso: si cambiás de local y volvés, el pedido sigue ahí.
  2. **Cobrar**: elegís el medio de pago y el formulario se adapta:

  | Medio | Qué se completa | Qué muestra antes de cobrar |
  |---|---|---|
  | Efectivo | Monto que entrega el cliente | El vuelto (o cuánto falta) |
  | Tarjeta de débito | Últimos 4 dígitos | El total |
  | Tarjeta de crédito | Últimos 4 dígitos y **cuotas** (1, 3 o 6) | El recargo (0 %, 10 % o 20 %) y el valor de cada cuota |
  | Transferencia / QR | Código de la operación bancaria | El total |

  Las cuotas sólo se habilitan con tarjeta de crédito; al pasar a otro medio vuelven a **1**.
  El **DNI** del cliente es opcional, pero si se carga debe tener sólo números (7 u 8; se
  aceptan los puntos de miles, por ejemplo `33.444.555`).

- **Ventas realizadas**: historial y botón para ver el ticket.
- **Devoluciones**: elegís la venta original y aparecen sólo **sus** productos, con cuántos
  quedan por devolver. Si el producto vuelve **apto** va a *disponible*; si vuelve
  **dañado**, a *merma*. La plata se devuelve por el mismo medio con que se pagó, y si la
  venta fue en cuotas con recargo, se devuelve también la parte del recargo que corresponde a
  lo devuelto (la nota de crédito lo muestra en un renglón aparte).

### Reportes
Los 5 reportes del enunciado. Arriba hay filtros de **período** (desde / hasta, con la forma
`AAAA-MM-DD`; vacío = sin límite) y de **ubicación**:
1. **Ventas e ingresos**: por local y medio de pago, lo cobrado, lo devuelto en notas de
   crédito y el ingreso neto.
2. **Ranking de productos** con unidades vendidas, devueltas y netas, y su margen.
3. **Existencias críticas**, con el mínimo que corresponde a cada ubicación.
4. **Bultos rechazados** con su pérdida al costo.
5. **Tránsito y valorización**: tiempo promedio CD → locales (total y por local), los
   movimientos del inventario por tipo y la valorización de los 4 baldes.

---

## 4. Recorrido de prueba completo, paso a paso

Hacé los pasos **en orden**: cada uno usa lo que creó el anterior. Arrancá con una base limpia
(sección 2). Los números que figuran (bulto `BUL-00003`, orden `#2`, etc.) son los que salen
con la demo recién cargada.

### Paso 1. Maestros: crear los datos base

**1.1. Local** (Maestros → Locales y CD): código `LOC04`, nombre `Sucursal Prueba`, dirección
`Calle 1` → **Registrar local**.
- ✅ Aparece en la tabla.
- 🔁 Registralo de nuevo → *"Ya existe una ubicación con el código 'LOC04'"*.

**1.2. Proveedor** (Maestros → Proveedores). Primero probá estos CUIT inválidos:

| CUIT | Mensaje esperado |
|---|---|
| `20-12345678-7` | *el dígito verificador debería ser 6 y no 7* |
| `99-12345678-0` | *el prefijo 99 no corresponde a ningún tipo de contribuyente* |
| `12345` | *debe tener 11 dígitos* |

Ahora el válido: CUIT `20-12345678-6`, razón social `Lácteos del Sur` → **Registrar**.
- 🔁 Probá `20123456786` (el mismo, sin guiones) → *"Ya existe un proveedor registrado con el CUIT..."*.

**1.3. Categoría y producto**
- Maestros → **Categorías**: `Lácteos` → **Registrar categoría**.
- Maestros → **Productos**: SKU `LEC-01`, nombre `Leche entera 1L`, categoría `Lácteos`, proveedor
  `Lácteos del Sur`, costo `500`, venta `900`, mínimo `10` → **Registrar producto**.
- 🔁 Otro producto con SKU `LEC-01` → *"Ya existe un producto con el código 'LEC-01'"*.
- 🔁 Escribí letras en el precio → *"El campo 'Precio de costo ($)' debe ser un número"*.

**1.4. Modificar precios.** Tocá `Leche entera 1L` en el catálogo: se carga sola en
"Modificar o dar de baja". Cambiá la venta a `950` → **Guardar** → la tabla muestra $ 950.
**Volvé a ponerla en `900`** para que coincidan las cuentas de los pasos siguientes.

**1.5. Modificar y dar de baja un local** (Maestros → Locales y CD). Registrá el local
`LOC05`, `Sucursal Temporal`. Tocalo en la tabla, cambiá el nombre a `Sucursal Temporal Norte`
→ **Guardar**.
- ✅ La tabla muestra el nombre nuevo; el código sigue siendo `LOC05`.

**Dar de baja** → confirmá.
- ✅ Queda en amarillo con estado *De baja* y ya no aparece en los combos de Ventas,
  Reposición ni Logística. **Reactivar** → vuelve a *Activo*.
- 🔁 Elegí `Sucursal Centro` → **Dar de baja** → *"No se puede dar de baja 'Sucursal Centro':
  todavía tiene 154 unidad(es) en stock..."*.
- 🔁 Elegí el Centro de Distribución → **Dar de baja** → *"El Centro de Distribución no se
  puede dar de baja..."*.

**1.6. Bajas con reglas en proveedores y categorías.**
- 🔁 Maestros → Proveedores: `Lácteos del Sur` → **Dar de baja** → *"...tiene 1 producto(s)
  activo(s); dalos de baja o pasalos a otro proveedor"*.
- Maestros → Categorías: registrá `Temporada` y, con ella elegida, **Eliminar** → ✅ desaparece.
- 🔁 Elegí `Lácteos` → **Eliminar** → *"...tiene 1 producto(s). Pasalos a otra categoría primero"*.

### Paso 2. Compras: llenar el CD

**2.1.** Proveedor `Lácteos del Sur`.
- 👀 El combo de productos muestra **sólo** `Leche entera 1L`, y el costo se completó solo con `500`.

Cantidad `100` → **Emitir orden de compra**.
- ✅ La orden aparece `PENDIENTE`.
- 👀 Inventario → CD: la leche **no tiene stock** todavía.

**2.2.** Seleccioná la orden en la tabla → **Recibir mercadería**.
- ✅ Pasa a `RECIBIDA` al instante.
- 👀 Inventario → CD: leche **disponible 100**.

**2.3.** Emití otra orden de `5` unidades, seleccionala → **Cancelar** → confirmá.
- ✅ Pasa a `CANCELADA` al instante.

### Paso 3. Reposición: el local pide

Local `Sucursal Prueba`, producto `Leche entera 1L`, cantidad `30` → **Crear orden**.
- ✅ Orden **#2** en `SOLICITADA`, enviado `0 / 30`.

### Paso 4. Logística: armar, precintar, despachar y recibir

**4.1. Armar** (paso 1 de la pantalla): local `Sucursal Prueba`.
- 👀 En "Atiende la orden de reposición" aparece la **Orden #2**. Elegila.

Producto `Leche entera 1L`, cantidad `30` → **Armar bulto**.
- ✅ Se creó `BUL-00003` en `PREPARADO`.
- 👀 Inventario → CD: **disponible 70, reservado 30**.
- 👀 Reposición: la orden #2 pasó a `EN_PREPARACION`.

**4.2. Precintar** (paso 2): bulto `BUL-00003`, precinto propuesto `PREC-00003` → **Colocar precinto**.
- ✅ `BUL-00003` pasa a `PRECINTADO` y ahora aparece en el paso 3.

**4.3. Un segundo bulto (va a llegar roto).** Paso 1: mismo local y producto, cantidad `10`,
orden `(ninguna)` → **Armar bulto** → `BUL-00004`. En el paso 2, elegilo y escribí a mano
`PREC-00003` (el precinto del otro bulto).
- 🔁 *"El precinto 'PREC-00003' ya fue utilizado en el bulto BUL-00003"*.

Dejá el número que propone el sistema (`PREC-00004`) y precintalo.

**4.4. Despachar** (paso 3): bulto `BUL-00003` → **Emitir remito y despachar**.
- ✅ Pasa a `EN_TRANSITO` y aparece en el paso 4.
- 👀 Inventario → Sucursal Prueba: **disponible 0, en tránsito 30**.
- 👀 Reposición: la orden #2 pasó a `DESPACHADA`, enviado `30 / 30`.

**4.5. 🔑 La validación clave del enunciado.** Andá a **Ventas → Nueva venta**, local
`Sucursal Prueba`.
- 🔁 La leche **no aparece** entre los productos para vender: está en el camión, no disponible.

**4.6. Recibir con precinto intacto.** Paso 4: bulto `BUL-00003` → **Registrar llegada**.
- ✅ Pasa a `RECIBIDO` y aparece en el paso 5. 👀 Inventario: sigue **en tránsito 30**.

Paso 5: bulto `BUL-00003` → **Precinto intacto: ingresar**.
- ✅ `BUL-00003` pasa a `VERIFICADO`.
- 👀 Inventario → Sucursal Prueba: **disponible 30**. Ahora sí se puede vender.
- 👀 Reposición: la orden #2 está `COMPLETADA`.

**4.7. Recibir con precinto roto.** Despachá `BUL-00004` (paso 3). En el paso 4 registrá su
llegada y en el paso 5 elegilo → **Precinto roto: rechazar** → confirmá.
- ✅ `BUL-00004` pasa a `RECHAZADO`.
- 👀 Inventario → Sucursal Prueba: **disponible sigue en 30, merma 10**.

**4.8. Trazabilidad.** En la tabla de Bultos seleccioná `BUL-00003` → **Ver historial**.
- ✅ Se ven los 5 pasos (PREPARADO, PRECINTADO, EN_TRANSITO, RECIBIDO, VERIFICADO) con fecha y motivo.

En la solapa **Remitos**, seleccioná un remito → **Ver remito seleccionado**.

### Paso 5. Ventas

**5.1. Sobreventa.** Ventas → Nueva venta, local `Sucursal Prueba`, leche, cantidad `50` →
**Agregar al pedido**. Medio Efectivo, monto `999999` → **Cobrar**.
- 🔁 *"Stock insuficiente... disponible verificado: 30, solicitado: 50"*.

**Vaciar pedido**.

**5.2. Venta en efectivo.** Agregá leche `3` y después leche `2` otra vez.
- 👀 El pedido muestra **un solo renglón con 5** (se suman).

Monto que entrega el cliente: `1000`.
- 👀 Abajo dice *"Faltan $ 3.500,00"*.
- 🔁 **Cobrar** → *"El monto recibido ($ 1000.00) es menor al total a pagar ($ 4500.00)"*.

Cambiá el monto a `5000`.
- 👀 *"Vuelto: $ 500,00"*.

**Cobrar** → se abre el ticket (anotá el número; con la demo es `TIK-00004`).
- 👀 Inventario → Sucursal Prueba: **disponible 25**.

**5.3. Venta con varios productos y en cuotas.** Local `Sucursal Centro`. Agregá `Alfajor` × 2
y `Cerveza` × 1. Medio **Tarjeta de crédito**:
- 👀 El campo **Cuotas** se habilita (con efectivo está deshabilitado).

Cuotas `3`, últimos 4 dígitos `4321`.
- 👀 El resumen muestra el **recargo del 10 %** y el valor de cada cuota.
- 🔁 Pasá a **Efectivo** y volvé: el campo Cuotas muestra **1** (no quedó el 3).
- 🔁 DNI `12345` → *"debe tener 7 u 8 números"*; DNI `33A44555` → *"sólo puede tener números"*.

**Cobrar**: total **$ 4.840,00** (2 × $ 950 + $ 2.500 = $ 4.400, más 10 %).

**5.4.** Solapa **Ventas realizadas**: seleccioná una venta → **Ver ticket**.

### Paso 6. Devoluciones

Ventas → Devoluciones. Venta original: `TIK-00004`.
- 👀 El combo de productos muestra **sólo** `Leche entera 1L (puede devolver 5)`.

| Prueba | Datos | Resultado |
|---|---|---|
| Producto en buen estado | cantidad `1`, estado **Apto** | ✅ Inventario: disponible **26** |
| Producto roto | cantidad `1`, estado **Dañado** | ✅ Inventario: merma **11**. El combo ahora dice *(puede devolver 3)* |
| Devolver de más | cantidad `10` | 🔁 *"Cantidad a devolver (10) supera el remanente disponible (3)"* |

- 👀 En Ventas realizadas, `TIK-00004` quedó `DEVUELTA_PARCIAL`.
- La regla de los 30 días no se puede probar a mano sin esperar un mes; la cubre el test
  automático `test_rechazo_devolucion_fuera_del_plazo_de_30_dias`.

**Devolución de una venta en cuotas.** Venta original: `TIK-00005` (la del paso 5.3, con
tarjeta de crédito en 3 cuotas). Producto `Alfajor`, cantidad `1`, **Apto**.
- ✅ La nota de crédito (`NC-00004`) muestra *Productos devueltos $ 950,00*, *Recargo
  financiero reintegrado $ 95,00* y *Total reintegrado $ 1.045,00*: el cliente recupera lo
  que pagó por ese alfajor, incluido su 10 % de recargo.

### Paso 7. Inventario y alertas (Observer)

Inventario → `Sucursal Prueba`. Ajuste: producto `LEC-01`, cantidad contada `8` → **Aplicar ajuste**.
- ✅ Disponible **8**, la fila se pone roja (8 ≤ mínimo 10).
- 👀 **Inicio**: apareció la alerta de la leche. Nadie la cargó: la creó el Observer al detectar el cambio.
- 🔁 Probá cantidad contada `-3` → *"no puede ser negativo"*.

### Paso 8. Reportes

1. **Ventas e ingresos**: tus ventas sumadas a las de la demo, por local y medio de pago,
   con lo devuelto y el ingreso neto. Totales: cobrado **$ 52.040,00**, devuelto
   **$ 3.795,00**, neto **$ 48.245,00**. Elegí la ubicación `Sucursal Prueba (local)`: queda
   una sola fila, efectivo, cobrado $ 4.500,00, devuelto $ 1.800,00, neto $ 2.700,00.
   🔁 Escribí `31/10/2026` en *Desde* → *"La fecha 'desde' debe tener el formato AAAA-MM-DD"*.
   Tocá **Quitar filtros**.
2. **Ranking**: aparece la leche con sus columnas **Vendidas**, **Devueltas** y **Netas**
   (vendidas menos devueltas) y su margen. Con los pasos de esta guía: vendidas 5, devueltas
   2, netas 3. Si en el paso 6 devolviste las 5 unidades, la leche **igual aparece**, con
   netas 0 (antes de esta corrección desaparecía del ranking).
3. **Existencias**: la leche en `Sucursal Prueba` aparece como crítica. En el CD la leche
   figura con mínimo **30** (el triple de 10) y no es crítica (hay 60).
4. **Bultos rechazados**: aparece `BUL-00004` con 10 unidades y su pérdida al costo.
5. **Tránsito y valorización**: el tiempo de tránsito da cerca de **0 horas** porque en la
   prueba despachaste y recibiste en el mismo minuto; a la derecha, el promedio por local. La
   tabla de movimientos muestra cada tipo (compras, reservas, despachos, ingresos verificados,
   rechazos, ventas, devoluciones y ajustes) con sus unidades y su valor al costo.

### Paso 9. Un remito con dos bultos (remito y contenedor verificados)

**9.1.** Logística, paso 1: local `Sucursal Prueba`, leche, cantidad `5`, orden `(ninguna)`
→ **Armar bulto** (`BUL-00005`). Repetí para armar `BUL-00006`. Precintá los dos (paso 2).

**9.2.** Paso 3: bulto `BUL-00005`, **marcá la casilla** "Incluir en el mismo remito los
demás bultos precintados para ese local" → **Emitir remito y despachar**.
- ✅ El remito `RMT-00005` ampara **2 bultos**; los dos pasan a `EN_TRANSITO`.
- 👀 Inventario → Sucursal Prueba: **disponible 8, en tránsito 10**.

**9.3. 🔑** Paso 4: registrá la llegada de `BUL-00005` y `BUL-00006`. Paso 5: `BUL-00005` →
**Precinto intacto: ingresar**.
- ✅ El aviso dice que falta 1 bulto del remito. En la tabla, `BUL-00005` figura
  `VERIFICADO (espera remito)`.
- 👀 Inventario: **disponible sigue en 8** y en tránsito 10. El contenedor está verificado,
  pero el remito todavía no: no se puede vender.

**9.4.** Paso 5: `BUL-00006` → **Precinto intacto: ingresar**.
- ✅ El remito `RMT-00005` queda `VERIFICADO`.
- 👀 Inventario: **disponible 18**, en tránsito 0. En el CD quedan 50.

---

## 5. Checklist contra el enunciado

| Exigencia del enunciado | Dónde se comprueba |
|---|---|
| 1. Administrar locales y CD | Pasos 1.1 y 1.5 |
| 2. Productos, categorías, precios, mínimos y proveedores | Pasos 1.2 a 1.4 y 1.6 |
| 3. Orden de reposición con origen y destino | Paso 3; se completa sola en el 4.6 |
| 4. Bultos con remito y precinto | Pasos 4.1 a 4.4 |
| 5. Despacho desde el CD | Paso 4.4 |
| 6. Recepción verificando el precinto | Pasos 4.6 y 4.7 |
| 7. Ventas con uno o más productos, medios de pago, comprobante y devoluciones | Pasos 5 y 6 (incluida la devolución en cuotas) |
| Stock no disponible hasta verificar remito y contenedor; precinto roto no habilita venta | Pasos 4.5, 4.6, 4.7 y 9 |
| Trazabilidad inmutable del bulto | Paso 4.8 |
| No vender más que el stock verificado | Pasos 4.5 y 5.1 |
| Sin productos ni proveedores duplicados | Pasos 1.2 y 1.3 |
| Devoluciones sólo de ventas válidas y dentro de las reglas | Paso 6 |
| Al menos 2 patrones de diseño | Factory Method (5.3), Observer (7), State (4.8), Singleton (conexión única a la base) |
| Al menos 4 reportes no triviales | Paso 8 (son 5) |
| Opcional: compras sugeridas por faltantes | Compras → Ver faltantes del CD |
| Opcional: inventario físico y conciliación | Paso 7 |

---

## 6. Limitaciones conocidas

- **Un producto por bulto y un producto por orden de compra o de reposición desde la
  pantalla.** El sistema por dentro admite varios (la demo y los tests lo usan), pero los
  formularios cargan uno por vez. La venta sí admite varios productos, y un remito puede
  amparar varios bultos (paso 9). Las compras y reposiciones sugeridas también arman órdenes
  con varios productos.
- **Plazo de 30 días de devolución.** No se puede probar a mano sin esperar; lo cubre un
  test automático que simula una venta de hace 45 días.
