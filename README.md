# Sistema Integrado de Ventas, Logística e Inventario (CD y Sucursales)

Aplicación de escritorio en **Python (Tkinter / ttk + SQLite)** para gestionar de punta a punta la operación comercial, logística y de inventario de una red minorista abastecida desde un **Centro de Distribución (CD)** hacia múltiples **sucursales**, con **módulo de Analítica Gerencial** y exportación ejecutiva en **Excel (`.xlsx`), PDF (`.pdf`) y CSV (`.csv`)**.

> Proyecto evolucionado a partir del Trabajo Práctico Integrador de **Diseño y Arquitectura de Objetos (DAO)** — Universidad Tecnológica Nacional, Facultad Regional Córdoba (UTN FRC).

---

## Arquitectura y Características Principales

1. **Segregación de Stock en 4 Baldes:** el inventario por ubicación se particiona estrictamente en `Disponible`, `Reservado`, `En Tránsito` y `Rechazado` (mermas/siniestros).
2. **Seguridad Física Logística y Máquina de Estados:** la mercadería se despacha en bultos con remito formal y precinto único numerado (`Preparado → Precintado → En Tránsito → Recibido → Verificado / Rechazado`, o `Anulado` antes de salir del CD), con trazabilidad histórica inmutable protegida mediante triggers en SQLite. El stock **nunca ingresa a Disponible sin verificación fehaciente**; un precinto violado deriva automáticamente a `Rechazado`.
3. **Punto de Venta (POS) y Cobro Polimórfico:** ventas con control estricto de stock disponible, patrón **Factory Method** para medios de pago (Efectivo con vuelto, Débito, Crédito en cuotas con recargos, Transferencia QR), emisión de comprobantes y devoluciones con plazo reglamentario de 30 días, Nota de Crédito y reintegro proporcional de recargos.
4. **Módulo de Informes Operativos y Reportes Gerenciales:**
   - **5 Reportes Gerenciales** diseñados para la toma de decisiones de un gerente general a cargo de toda la red de sucursales (KPIs consolidados, comparativas entre sucursales y períodos, evolución mensual/trimestral, matriz ABC de Pareto, Fill Rate/Lead Time P90 y salud/rotación de inventario), con bloque de **hallazgos automáticos**.
   - **5 Informes Operativos** detallados para el seguimiento diario de caja, ranking, alertas de stock, rechazos logísticos y valorización.
   - **Exportación profesional desde la GUI** a **Excel (`.xlsx` multi-hoja con formatos numéricos y gráficos nativos)**, **PDF (`.pdf` vectorial A4 apaisado)** y **CSV (`.csv` UTF-8 BOM)**, además de un **Paquete Gerencial Completo** que consolida los 5 reportes gerenciales en un único entregable.
5. **Persistencia Transaccional y Reactividad:** SQLite en 3FN bajo patrón **DAO** (9 módulos, 14 clases) y **DatabaseSingleton** con transacciones anidadas atómicas, sincronizado en tiempo real con la interfaz mediante **Observer (`GuiRefreshObserver`)** y soporte de **modo claro / oscuro**.

---

## Base de Datos de Demostración (9 Meses / 3 Trimestres)

El repositorio incluye `datos/sistema_ventas.db` precargada con un escenario histórico determinista de **9 meses (Enero–Septiembre 2026, Q1–Q3)** generado a través de todos los servicios de negocio reales ([`app/datos_portafolio.py`](app/datos_portafolio.py)):

- **Red comercial:** 1 Centro de Distribución Central + **5 sucursales** (*Centro, Nueva Córdoba, Cerro de las Rosas, General Paz y Villa Allende*) con perfiles de demanda, ticket promedio y tiempos de traslado diferenciados.
- **Catálogo:** **6 categorías** (*Golosinas, Bebidas, Almacén, Limpieza, Desayuno y Lácteos, Perfumería*), **6 proveedores** (CUITs validados por Módulo 11) y **24 productos**.
- **Volumen histórico:** más de **520 ventas** en los 4 medios de pago con estacionalidad y crecimiento trimestral, devoluciones (aptas y dañadas con Nota de Crédito), compras periódicas al CD, reposiciones (incluyendo cierres parciales con faltante), más de **75 bultos** (verificados, rechazados por precinto roto, en tránsito y reservados) y alertas activas de stock crítico y sobrestock.

*Para regenerar la base desde cero, eliminá `datos/sistema_ventas.db` y ejecutá `python main.py` (o usá otra base con `python main.py --db datos/otra.db`).*

---

## Reportes Gerenciales e Informes Operativos

La pestaña **Informes y Reportes** se divide en dos sub-pestañas con filtros de período (incluyendo accesos rápidos por trimestre `Q1`, `Q2`, `Q3` y semestre), alcance por sucursal/red y botones de exportación:

### Reportes Gerenciales (Toma de Decisiones)
1. **Resumen Ejecutivo y Benchmarking de Sucursales:** comparativa entre sucursales de facturación bruta, devoluciones, ingreso neto, ganancia bruta, margen %, ticket promedio, tasa de devolución, participación en red y variación porcentual frente al período comparable anterior.
2. **Evolución Temporal y Tendencias (Mensual / Trimestral):** serie agrupada por mes o trimestre con variación inter-período (MoM / QoQ), acumulado, estacionalidad y mix de medios de pago + recargos financieros.
3. **Rentabilidad, Mix por Categoría y Matriz ABC (Pareto):** contribución marginal por categoría y proveedor, clasificación automática **ABC (80 / 15 / 5)** y cuadrante estratégico (*Estrella, Alto tráfico, Nicho rentable, Revisión*).
4. **Eficiencia Logística, Nivel de Servicio y Calidad:** integridad de precintos %, tasa de rechazo %, **Fill Rate** de reposición %, **Lead Time** de tránsito CD → local (promedio, mínimo, máximo y **P90** en horas), impacto económico de mermas y evolución mensual.
5. **Salud de Inventario, Rotación y Riesgo de Quiebre:** días de cobertura estimados (**DOH**), rotación anualizada, capital inmovilizado al costo por balde, clasificación accionable (*Quiebre / Crítico, Atención, Óptimo, Sobrestock / Lento*) e inversión sugerida de reposición.

### Informes Operativos
1. Ventas e ingresos por período, local y medio de pago (cobrado, devuelto y neto).
2. Ranking de productos más vendidos y margen de contribución.
3. Existencias actuales y alertas de stock crítico.
4. Auditoría de bultos rechazados por rotura de precinto y mermas económicas.
5. Tiempo promedio de tránsito CD → locales, movimientos y valorización del inventario.

---

## Inicio Rápido

### 1. Requisitos e Instalación
- **Python 3.11 o superior** (con **Tkinter**, incluido en el instalador oficial de Python para Windows).
- Instalar dependencias:

```powershell
pip install -r requirements.txt
```

### 2. Ejecutar la Aplicación (GUI)

```powershell
python main.py
```

Las **8 pestañas** de la aplicación:
1. **Inicio:** flujo guiado en 4 pasos, métricas en vivo, alertas de stock mínimo y bitácora del Observer.
2. **Maestros:** ABM de locales, proveedores (CUIT Módulo 11), categorías y productos con validación de integridad al dar de baja.
3. **Inventario:** los 4 baldes de stock por ubicación y ajuste atómico por conteo físico.
4. **Compras:** órdenes de compra al proveedor, recepción en CD y compras sugeridas por faltantes.
5. **Reposición:** solicitudes de locales al CD con sugerencia automática y cierre parcial con faltante.
6. **Logística:** ciclo de vida del bulto en 5 pasos (armar, precintar, despachar con remito, recibir y verificar precinto).
7. **Ventas:** POS multi-ítem con Factory Method de pagos, tickets y devoluciones con Nota de Crédito.
8. **Informes y Reportes:** 5 Reportes Gerenciales + 5 Informes Operativos con exportación a `.xlsx`, `.pdf`, `.csv` y Paquete Gerencial Completo.

### 3. Ejecutar la Suite de Pruebas (Pytest)

```powershell
python -m pytest -v
```

Resultado verificado: **195 pruebas automatizadas pasando (100%)** sobre bases SQLite en memoria (`:memory:`), cubriendo reglas de dominio, patrones de diseño, validaciones de borde, seed histórico de 9 meses, los 5 informes operativos, los 5 reportes gerenciales y la exportación a Excel, PDF y CSV.

---

## Patrones de Diseño Aplicados

| Patrón | Implementación | Propósito |
|---|---|---|
| **Singleton** | `DatabaseSingleton` (`app/persistencia/conexion.py`) | Única conexión SQLite con transacciones anidadas atómicas. |
| **Factory Method** | `FabricaMedioPago` / `MedioPagoFactory` (`app/dominio/medios_pago.py`) | Creación polimórfica desacoplada de medios de pago en mostrador. |
| **Observer** | `Subject`, `AlertaStockMinimoObserver`, `AuditoriaLogisticaObserver`, `GuiRefreshObserver` (`app/patrones/observer.py`) | Reactividad 1-a-N para alertas, auditoría y refresco automático de la GUI. |
| **DAO (Data Access Object)** | 9 módulos DAO (`app/persistencia/dao_*.py`) | Aislamiento total del SQL respecto del dominio y los servicios. |
| **State** | `EstadoBulto` y subclases (`app/dominio/estados_bulto.py`) | Ciclo de vida polimórfico del bulto con transiciones válidas e historial inmutable. |

---

## Estructura del Proyecto

```text
dao-ventas-logistica/
├── main.py                              # Punto de entrada GUI (soporta --db <ruta>)
├── requirements.txt                     # Dependencias (openpyxl, pymupdf, pytest)
├── app/
│   ├── config.py                        # Constantes y parámetros de negocio
│   ├── contexto.py                      # Composition Root (inyección de dependencias)
│   ├── datos_demo.py                    # Escenario mínimo determinista para tests unitarios
│   ├── datos_portafolio.py              # Seed histórico de 9 meses / 3 trimestres (5 sucursales, 24 SKUs)
│   ├── utilidades.py                    # Formateo ARS y reloj simulado para seeds históricos
│   ├── dominio/                         # Entidades, validaciones, Factory de pagos, State de bultos
│   ├── patrones/                        # Implementación de Observer
│   ├── persistencia/                    # DDL SQLite (3FN + triggers), Singleton y 9 DAOs
│   ├── servicios/                       # Capa de aplicación: compras, logística, ventas, reportes y exportación
│   └── interfaz/                        # GUI Tkinter/ttk (tema claro/oscuro, componentes y 8 pestañas)
├── datos/
│   ├── sistema_ventas.db                # Base SQLite precargada con 9 meses de operación
│   └── comprobantes/                    # Muestra de comprobantes emitidos (.txt)
├── tests/                               # Suite Pytest (195 pruebas unitarias y de integración)
├── DOCUMENTACION.md                     # Documentación técnica y diagramas Mermaid
└── GUIA_DE_PRUEBA_MANUAL.md             # Guía paso a paso para recorridos manuales
```

---

## Documentación Complementaria

- [`DOCUMENTACION.md`](DOCUMENTACION.md): arquitectura detallada, diagramas de clases/secuencia en Mermaid y mapa de módulos.
- [`GUIA_DE_PRUEBA_MANUAL.md`](GUIA_DE_PRUEBA_MANUAL.md): recorrido manual guiado pantalla por pantalla.
