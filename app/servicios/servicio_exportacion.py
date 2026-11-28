"""
servicio_exportacion.py
=======================
Servicio dedicado a la exportación ejecutiva de Reportes Gerenciales e Informes Operativos
en tres formatos profesionales:

    - Excel (.xlsx): libro multi-hoja con resumen de KPIs, hallazgos, hojas tabulares con
      formatos numéricos (moneda/porcentaje/entero), autoajuste de anchos y gráficos nativos
      de Excel (barras / líneas) cuando el reporte incluye serie visualizable.
    - PDF (.pdf): documento A4 vectorial generado desde HTML/CSS mediante PyMuPDF (`pymupdf.Story`),
      con portada/cabecera corporativa, tarjetas de KPIs, tablas estilizadas, badges de estado
      y bloque de hallazgos ejecutivos.
    - CSV (.csv): archivo UTF-8 con BOM (`utf-8-sig`) de la tabla principal para apertura directa
      en Excel o integración con herramientas de BI.

Además permite emitir el **Paquete Gerencial Completo** (.xlsx o .pdf), consolidando los
5 reportes gerenciales en un único entregable para dirección.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from html import escape
import io
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pymupdf

from app.config import CUIT_EMPRESA, RAZON_SOCIAL_EMPRESA
from app.dominio.excepciones import ValidacionError
from app.utilidades import ahora, fecha_a_texto, formatear_moneda


# ---------------------------------------------------------------------------
# Especificación intermedia de exportación (desacopla datos de formato final)
# ---------------------------------------------------------------------------

@dataclass
class ColumnaExportacion:
    clave: str
    titulo: str
    tipo: str = "texto"  # 'texto' | 'entero' | 'moneda' | 'porcentaje' | 'decimal' | 'variacion'


@dataclass
class TablaExportacion:
    nombre_hoja: str
    titulo: str
    columnas: list[ColumnaExportacion]
    filas: list[dict[str, Any]]
    grafico: dict[str, Any] | None = None  # {'tipo': 'bar'|'line', 'titulo': str, 'cat_col': int, 'val_cols': list[int]}


@dataclass
class DocumentoExportacion:
    titulo: str
    subtitulo: str
    categoria: str  # "Reporte Gerencial" | "Informe Operativo"
    filtros: dict[str, Any]
    kpis: list[tuple[str, str]]
    tablas: list[TablaExportacion]
    hallazgos: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Formateo de valores
# ---------------------------------------------------------------------------

def _formatear_texto(valor: Any, tipo: str) -> str:
    if valor is None:
        return "—"
    if tipo == "moneda":
        return formatear_moneda(float(valor))
    if tipo == "porcentaje":
        return f"{float(valor):.1f}%"
    if tipo == "variacion":
        return f"{float(valor):+.1f}%"
    if tipo == "entero":
        return f"{int(valor):,}".replace(",", ".")
    if tipo == "decimal":
        return f"{float(valor):.2f}".replace(".", ",")
    return str(valor)


def _valor_excel(valor: Any, tipo: str) -> tuple[Any, str | None]:
    if valor is None:
        return "—", None
    if tipo == "moneda":
        return float(valor), '"$" #,##0.00'
    if tipo == "porcentaje":
        return float(valor) / 100.0, "0.0%"
    if tipo == "variacion":
        return float(valor) / 100.0, "+0.0%;-0.0%;0.0%"
    if tipo == "entero":
        return int(valor), "#,##0"
    if tipo == "decimal":
        return float(valor), "#,##0.00"
    return str(valor), None


def _clase_badge_html(valor: str) -> str:
    texto = valor.lower()
    if any(k in texto for k in ("líder", "óptimo", "estrella", "en crecimiento", "normal", "clase a")):
        return "badge-ok"
    if any(k in texto for k in ("crítico", "quiebre", "rechaz")):
        return "badge-alerta"
    if any(k in texto for k in ("atención", "monitorear", "sobrestock", "revisión", "sin movimiento")):
        return "badge-aviso"
    return ""


# ---------------------------------------------------------------------------
# Constructores de DocumentoExportacion (5 Gerenciales + 5 Operativos)
# ---------------------------------------------------------------------------

def construir_doc_gerencial(datos: dict[str, Any]) -> DocumentoExportacion:
    clave = datos.get("clave", "")
    filtros = datos.get("filtros", {})
    k = datos.get("kpis", {})
    hallazgos = list(datos.get("hallazgos", []))

    if clave == "gerencial_sucursales":
        var_red = f"{k['variacion_red_pct']:+.1f}%" if k.get("variacion_red_pct") is not None else "—"
        kpis = [
            ("Ingreso Neto Red", formatear_moneda(k["ingreso_neto_total"])),
            ("Ganancia Bruta", formatear_moneda(k["ganancia_bruta_total"])),
            ("Margen Global", f"{k['margen_global_pct']:.1f}%"),
            ("Ticket Promedio", formatear_moneda(k["ticket_promedio_red"])),
            ("Variación Red", var_red),
            ("Tasa Devolución", f"{k['tasa_devolucion_global_pct']:.2f}%"),
        ]
        tablas = [
            TablaExportacion(
                nombre_hoja="Benchmarking Sucursales",
                titulo="Comparativa de Desempeño por Sucursal",
                columnas=[
                    ColumnaExportacion("local", "Sucursal"),
                    ColumnaExportacion("operaciones", "Ventas", "entero"),
                    ColumnaExportacion("unidades_netas", "Unid. Netas", "entero"),
                    ColumnaExportacion("facturacion_bruta", "Facturación Bruta", "moneda"),
                    ColumnaExportacion("devoluciones", "Devoluciones", "moneda"),
                    ColumnaExportacion("ingreso_neto", "Ingreso Neto", "moneda"),
                    ColumnaExportacion("ganancia_bruta", "Ganancia Bruta", "moneda"),
                    ColumnaExportacion("margen_pct", "Margen %", "porcentaje"),
                    ColumnaExportacion("ticket_promedio", "Ticket Prom.", "moneda"),
                    ColumnaExportacion("tasa_devolucion_pct", "Devolución %", "porcentaje"),
                    ColumnaExportacion("participacion_ingresos_pct", "Partic. %", "porcentaje"),
                    ColumnaExportacion("variacion_pct", "Var. %", "variacion"),
                    ColumnaExportacion("estado", "Estado"),
                ],
                filas=datos["sucursales"],
                grafico={
                    "tipo": "bar",
                    "titulo": "Ingreso Neto y Ganancia Bruta por Sucursal ($)",
                    "cat_col": 1,
                    "val_cols": [6, 7],
                },
            )
        ]
        return DocumentoExportacion(
            titulo=datos["titulo"],
            subtitulo=datos["subtitulo"],
            categoria="Reporte Gerencial",
            filtros=filtros,
            kpis=kpis,
            tablas=tablas,
            hallazgos=hallazgos,
        )

    if clave == "gerencial_evolucion":
        tend = f"{k['tendencia_general_pct']:+.1f}%" if k.get("tendencia_general_pct") is not None else "—"
        kpis = [
            ("Períodos Analizados", str(k["periodos_analizados"])),
            ("Ingreso Neto Total", formatear_moneda(k["ingreso_neto_total"])),
            ("Promedio por Período", formatear_moneda(k["promedio_por_periodo"])),
            ("Tendencia Punta a Punta", tend),
            ("Mejor Período", str(k["mejor_periodo"])),
            ("Recargos Financieros", formatear_moneda(k["recargos_totales"])),
        ]
        tablas = [
            TablaExportacion(
                nombre_hoja="Serie Temporal",
                titulo="Evolución de Ingresos, Costos y Rentabilidad",
                columnas=[
                    ColumnaExportacion("periodo", "Período"),
                    ColumnaExportacion("operaciones", "Ventas", "entero"),
                    ColumnaExportacion("unidades_netas", "Unidades", "entero"),
                    ColumnaExportacion("ingreso_bruto", "Ingreso Bruto", "moneda"),
                    ColumnaExportacion("devoluciones", "Devoluciones", "moneda"),
                    ColumnaExportacion("ingreso_neto", "Ingreso Neto", "moneda"),
                    ColumnaExportacion("costo_total", "CMV", "moneda"),
                    ColumnaExportacion("ganancia_bruta", "Ganancia Bruta", "moneda"),
                    ColumnaExportacion("margen_pct", "Margen %", "porcentaje"),
                    ColumnaExportacion("ticket_promedio", "Ticket Prom.", "moneda"),
                    ColumnaExportacion("variacion_ingresos_pct", "Var. Interperíodo", "variacion"),
                    ColumnaExportacion("ingreso_acumulado", "Acumulado", "moneda"),
                ],
                filas=datos["serie"],
                grafico={
                    "tipo": "line",
                    "titulo": "Evolución de Ingreso Neto y Ganancia Bruta ($)",
                    "cat_col": 1,
                    "val_cols": [6, 8],
                },
            ),
            TablaExportacion(
                nombre_hoja="Mix Medios de Pago",
                titulo="Distribución Consolidada por Medio de Pago",
                columnas=[
                    ColumnaExportacion("medio", "Medio de Pago"),
                    ColumnaExportacion("operaciones", "Operaciones", "entero"),
                    ColumnaExportacion("monto_total", "Monto Cobrado", "moneda"),
                    ColumnaExportacion("recargos", "Recargos", "moneda"),
                    ColumnaExportacion("participacion_pct", "Participación %", "porcentaje"),
                ],
                filas=datos["resumen_medios"],
                grafico={
                    "tipo": "bar",
                    "titulo": "Volumen Cobrado por Medio de Pago ($)",
                    "cat_col": 1,
                    "val_cols": [3],
                },
            ),
        ]
        return DocumentoExportacion(
            titulo=datos["titulo"],
            subtitulo=datos["subtitulo"],
            categoria="Reporte Gerencial",
            filtros=filtros,
            kpis=kpis,
            tablas=tablas,
            hallazgos=hallazgos,
        )

    if clave == "gerencial_rentabilidad":
        kpis = [
            ("Ganancia Bruta Total", formatear_moneda(k["ganancia_total"])),
            ("Margen Bruto Promedio", f"{k['margen_promedio_pct']:.1f}%"),
            ("SKUs Clase A (Pareto)", f"{k['skus_clase_a']} de {k['skus_activos_vendidos']}"),
            ("Aporte Clase A", f"{k['pct_ganancia_clase_a']:.1f}%"),
            ("Categoría Líder", str(k["categoria_lider"])),
            ("Proveedor Líder", str(k["proveedor_lider"])),
        ]
        tablas = [
            TablaExportacion(
                nombre_hoja="Mix por Categoría",
                titulo="Rentabilidad y Participación por Categoría",
                columnas=[
                    ColumnaExportacion("categoria", "Categoría"),
                    ColumnaExportacion("skus_vendidos", "SKUs", "entero"),
                    ColumnaExportacion("unidades_netas", "Unid. Netas", "entero"),
                    ColumnaExportacion("ingreso_neto", "Ingreso Neto", "moneda"),
                    ColumnaExportacion("costo_total", "CMV", "moneda"),
                    ColumnaExportacion("ganancia_bruta", "Ganancia Bruta", "moneda"),
                    ColumnaExportacion("margen_pct", "Margen %", "porcentaje"),
                    ColumnaExportacion("part_ingresos_pct", "% Ingresos", "porcentaje"),
                    ColumnaExportacion("part_ganancia_pct", "% Ganancia", "porcentaje"),
                    ColumnaExportacion("tasa_devolucion_pct", "% Devol.", "porcentaje"),
                ],
                filas=datos["por_categoria"],
                grafico={
                    "tipo": "bar",
                    "titulo": "Ingreso Neto y Ganancia Bruta por Categoría ($)",
                    "cat_col": 1,
                    "val_cols": [4, 6],
                },
            ),
            TablaExportacion(
                nombre_hoja="Matriz ABC Productos",
                titulo="Clasificación ABC (Pareto 80/15/5) y Cuadrante Estratégico",
                columnas=[
                    ColumnaExportacion("codigo", "SKU"),
                    ColumnaExportacion("nombre", "Producto"),
                    ColumnaExportacion("categoria", "Categoría"),
                    ColumnaExportacion("unidades_netas", "Unid. Netas", "entero"),
                    ColumnaExportacion("ingreso_neto", "Ingreso Neto", "moneda"),
                    ColumnaExportacion("ganancia_bruta", "Ganancia Bruta", "moneda"),
                    ColumnaExportacion("margen_pct", "Margen %", "porcentaje"),
                    ColumnaExportacion("part_ganancia_pct", "% Contrib.", "porcentaje"),
                    ColumnaExportacion("acumulado_pct", "% Acum.", "porcentaje"),
                    ColumnaExportacion("clase_abc", "Clase ABC"),
                    ColumnaExportacion("cuadrante", "Cuadrante"),
                ],
                filas=datos["matriz_abc"],
            ),
            TablaExportacion(
                nombre_hoja="Desempeño Proveedores",
                titulo="Contribución por Proveedor",
                columnas=[
                    ColumnaExportacion("proveedor", "Proveedor"),
                    ColumnaExportacion("skus_vendidos", "SKUs", "entero"),
                    ColumnaExportacion("unidades_netas", "Unidades", "entero"),
                    ColumnaExportacion("ingreso_neto", "Ingreso Neto", "moneda"),
                    ColumnaExportacion("ganancia_bruta", "Ganancia Bruta", "moneda"),
                    ColumnaExportacion("margen_pct", "Margen %", "porcentaje"),
                    ColumnaExportacion("part_ingresos_pct", "% Ingresos", "porcentaje"),
                ],
                filas=datos["por_proveedor"],
            ),
        ]
        return DocumentoExportacion(
            titulo=datos["titulo"],
            subtitulo=datos["subtitulo"],
            categoria="Reporte Gerencial",
            filtros=filtros,
            kpis=kpis,
            tablas=tablas,
            hallazgos=hallazgos,
        )

    if clave == "gerencial_logistica":
        kpis = [
            ("Integridad Precintos", f"{k['tasa_integridad_global_pct']:.1f}%"),
            ("Tasa de Rechazo", f"{k['tasa_rechazo_global_pct']:.1f}%"),
            ("Fill Rate Global", f"{k['fill_rate_global_pct']:.1f}%"),
            ("Lead Time Promedio", f"{k['lead_time_promedio_h']:.1f} h"),
            ("Lead Time P90", f"{k['lead_time_p90_h']:.1f} h"),
            ("Costo Total Mermas", formatear_moneda(k["merma_total_economica"])),
        ]
        tablas = [
            TablaExportacion(
                nombre_hoja="Logística por Sucursal",
                titulo="Nivel de Servicio, Calidad y Tiempos por Destino",
                columnas=[
                    ColumnaExportacion("local", "Sucursal Destino"),
                    ColumnaExportacion("bultos_despachados", "Despachados", "entero"),
                    ColumnaExportacion("bultos_verificados", "Verificados", "entero"),
                    ColumnaExportacion("bultos_rechazados", "Rechazados", "entero"),
                    ColumnaExportacion("tasa_integridad_pct", "Integridad %", "porcentaje"),
                    ColumnaExportacion("tasa_rechazo_pct", "Rechazo %", "porcentaje"),
                    ColumnaExportacion("fill_rate_pct", "Fill Rate %", "porcentaje"),
                    ColumnaExportacion("lead_time_promedio_h", "Tránsito Prom (h)", "decimal"),
                    ColumnaExportacion("lead_time_p90_h", "Tránsito P90 (h)", "decimal"),
                    ColumnaExportacion("merma_total_monto", "Merma Total", "moneda"),
                    ColumnaExportacion("nivel_alerta", "Estado"),
                ],
                filas=datos["por_sucursal"],
                grafico={
                    "tipo": "bar",
                    "titulo": "Tiempo de Tránsito Promedio y P90 por Sucursal (h)",
                    "cat_col": 1,
                    "val_cols": [8, 9],
                },
            ),
            TablaExportacion(
                nombre_hoja="Evolución Logística",
                titulo="Evolución Mensual de Calidad y Tiempos de Entrega",
                columnas=[
                    ColumnaExportacion("periodo", "Mes"),
                    ColumnaExportacion("bultos_evaluados", "Bultos Evaluados", "entero"),
                    ColumnaExportacion("bultos_rechazados", "Rechazados", "entero"),
                    ColumnaExportacion("tasa_rechazo_pct", "Rechazo %", "porcentaje"),
                    ColumnaExportacion("lead_time_promedio_h", "Tránsito Prom (h)", "decimal"),
                    ColumnaExportacion("merma_logistica_monto", "Merma Logística", "moneda"),
                ],
                filas=datos["evolucion_mensual"],
            ),
        ]
        return DocumentoExportacion(
            titulo=datos["titulo"],
            subtitulo=datos["subtitulo"],
            categoria="Reporte Gerencial",
            filtros=filtros,
            kpis=kpis,
            tablas=tablas,
            hallazgos=hallazgos,
        )

    if clave == "gerencial_inventario":
        kpis = [
            ("Capital Total al Costo", formatear_moneda(k["capital_total_costo"])),
            ("Stock a Precio Venta", formatear_moneda(k["capital_disponible_venta"])),
            ("Capital en Mermas", formatear_moneda(k["capital_en_merma"])),
            ("SKUs Quiebre/Crítico", str(k["skus_criticos"])),
            ("SKUs Sobrestock/Lento", str(k["skus_sobrestock"])),
            ("Reposición Estimada", formatear_moneda(k["inversion_reposicion_total"])),
        ]
        tablas = [
            TablaExportacion(
                nombre_hoja="Resumen por Ubicación",
                titulo="Capital Inmovilizado y Riesgo por Ubicación",
                columnas=[
                    ColumnaExportacion("ubicacion", "Ubicación"),
                    ColumnaExportacion("tipo", "Tipo"),
                    ColumnaExportacion("unidades_disponibles", "Unid. Disp.", "entero"),
                    ColumnaExportacion("skus_criticos", "Críticos", "entero"),
                    ColumnaExportacion("skus_sobrestock", "Sobrestock", "entero"),
                    ColumnaExportacion("capital_disponible_costo", "Cap. Disponible", "moneda"),
                    ColumnaExportacion("capital_transito_costo", "Cap. Tránsito", "moneda"),
                    ColumnaExportacion("capital_merma_costo", "Cap. Merma", "moneda"),
                    ColumnaExportacion("inversion_reposicion_estimada", "Inversión Rep.", "moneda"),
                ],
                filas=datos["por_ubicacion"],
                grafico={
                    "tipo": "bar",
                    "titulo": "Capital Disponible al Costo por Ubicación ($)",
                    "cat_col": 1,
                    "val_cols": [6],
                },
            ),
            TablaExportacion(
                nombre_hoja="Salud por SKU",
                titulo="Detalle de Cobertura (DOH), Rotación y Riesgo por SKU/Ubicación",
                columnas=[
                    ColumnaExportacion("ubicacion", "Ubicación"),
                    ColumnaExportacion("codigo", "SKU"),
                    ColumnaExportacion("nombre", "Producto"),
                    ColumnaExportacion("categoria", "Categoría"),
                    ColumnaExportacion("disponible", "Disp.", "entero"),
                    ColumnaExportacion("en_transito", "Tránsito", "entero"),
                    ColumnaExportacion("stock_minimo", "Mínimo", "entero"),
                    ColumnaExportacion("consumo_diario", "Cons./Día", "decimal"),
                    ColumnaExportacion("dias_cobertura", "Cobertura (d)", "decimal"),
                    ColumnaExportacion("rotacion_anualizada", "Rotación Anual", "decimal"),
                    ColumnaExportacion("capital_disponible_costo", "Capital Costo", "moneda"),
                    ColumnaExportacion("estado_salud", "Estado"),
                    ColumnaExportacion("inversion_reposicion_estimada", "Rep. Sugerida", "moneda"),
                ],
                filas=datos["detalle"],
            ),
        ]
        return DocumentoExportacion(
            titulo=datos["titulo"],
            subtitulo=datos["subtitulo"],
            categoria="Reporte Gerencial",
            filtros=filtros,
            kpis=kpis,
            tablas=tablas,
            hallazgos=hallazgos,
        )

    raise ValidacionError(f"Reporte gerencial desconocido para exportación: '{clave}'.")


def construir_doc_operativo(
    numero_informe: int,
    datos: Any,
    filtros: dict[str, Any],
) -> DocumentoExportacion:
    """Adapta cualquiera de los 5 Informes Operativos al formato común de exportación."""
    if numero_informe == 1:
        return DocumentoExportacion(
            titulo="Informe Operativo 1 · Ventas e Ingresos por Local y Medio de Pago",
            subtitulo="Detalle de recaudación bruta, devoluciones y neto por sucursal y canal de cobro",
            categoria="Informe Operativo",
            filtros=filtros,
            kpis=[
                ("Total Cobrado", formatear_moneda(datos["total_ingresos"])),
                ("Devoluciones", formatear_moneda(datos["total_devoluciones"])),
                ("Ingreso Neto", formatear_moneda(datos["ingreso_neto"])),
                ("Operaciones", str(datos["total_operaciones"])),
            ],
            tablas=[
                TablaExportacion(
                    nombre_hoja="Ventas por Local y Medio",
                    titulo="Ingresos por Local y Medio de Pago",
                    columnas=[
                        ColumnaExportacion("local", "Local"),
                        ColumnaExportacion("medio", "Medio de Pago"),
                        ColumnaExportacion("operaciones", "Ventas", "entero"),
                        ColumnaExportacion("cobrado", "Cobrado", "moneda"),
                        ColumnaExportacion("devuelto", "Devuelto", "moneda"),
                        ColumnaExportacion("neto", "Ingreso Neto", "moneda"),
                    ],
                    filas=datos["por_local_y_medio"],
                )
            ],
        )

    if numero_informe == 2:
        ganancia_tot = round(sum(r["ganancia_estimada"] for r in datos), 2)
        fact_tot = round(sum(r["total_facturado"] for r in datos), 2)
        return DocumentoExportacion(
            titulo="Informe Operativo 2 · Ranking de Productos y Margen",
            subtitulo="Productos más vendidos y contribución bruta estimada contra costo histórico",
            categoria="Informe Operativo",
            filtros=filtros,
            kpis=[
                ("Productos en Ranking", str(len(datos))),
                ("Total Facturado", formatear_moneda(fact_tot)),
                ("Ganancia Estimada", formatear_moneda(ganancia_tot)),
            ],
            tablas=[
                TablaExportacion(
                    nombre_hoja="Ranking Productos",
                    titulo="Ranking de Productos Más Vendidos y Margen",
                    columnas=[
                        ColumnaExportacion("codigo", "SKU"),
                        ColumnaExportacion("nombre", "Producto"),
                        ColumnaExportacion("categoria", "Categoría"),
                        ColumnaExportacion("unidades_brutas", "Vendidas", "entero"),
                        ColumnaExportacion("unidades_devueltas", "Devueltas", "entero"),
                        ColumnaExportacion("unidades_vendidas", "Netas", "entero"),
                        ColumnaExportacion("total_facturado", "Facturado", "moneda"),
                        ColumnaExportacion("costo_total", "Costo CMV", "moneda"),
                        ColumnaExportacion("ganancia_estimada", "Ganancia", "moneda"),
                        ColumnaExportacion("margen_porcentaje", "Margen %", "porcentaje"),
                    ],
                    filas=datos,
                )
            ],
        )

    if numero_informe == 3:
        criticos = sum(1 for r in datos if r["es_critico"])
        filas_fmt = [
            {**r, "estado_txt": "CRÍTICO" if r["es_critico"] else "Normal"}
            for r in datos
        ]
        return DocumentoExportacion(
            titulo="Informe Operativo 3 · Existencias y Alertas de Stock Crítico",
            subtitulo="Monitoreo de stock disponible y en tránsito frente al mínimo de cada ubicación",
            categoria="Informe Operativo",
            filtros=filtros,
            kpis=[
                ("Registros Monitoreados", str(len(datos))),
                ("Alertas Críticas", str(criticos)),
                ("En Nivel Normal", str(len(datos) - criticos)),
            ],
            tablas=[
                TablaExportacion(
                    nombre_hoja="Existencias y Alertas",
                    titulo="Existencias Actuales y Stock Crítico",
                    columnas=[
                        ColumnaExportacion("ubicacion", "Ubicación"),
                        ColumnaExportacion("codigo", "SKU"),
                        ColumnaExportacion("nombre", "Producto"),
                        ColumnaExportacion("disponible", "Disponible", "entero"),
                        ColumnaExportacion("reservado", "Reservado", "entero"),
                        ColumnaExportacion("en_transito", "En Tránsito", "entero"),
                        ColumnaExportacion("rechazado", "Merma", "entero"),
                        ColumnaExportacion("stock_minimo", "Mínimo", "entero"),
                        ColumnaExportacion("estado_txt", "Estado"),
                    ],
                    filas=filas_fmt,
                )
            ],
        )

    if numero_informe == 4:
        return DocumentoExportacion(
            titulo="Informe Operativo 4 · Bultos Rechazados y Mermas Logísticas",
            subtitulo="Auditoría de bultos con precinto violado e impacto económico al costo",
            categoria="Informe Operativo",
            filtros=filtros,
            kpis=[
                ("Bultos Rechazados", str(datos["total_bultos_rechazados"])),
                ("Unidades Perdidas", str(datos["total_unidades_merma"])),
                ("Impacto Económico", formatear_moneda(datos["total_perdida_economica"])),
            ],
            tablas=[
                TablaExportacion(
                    nombre_hoja="Bultos Rechazados",
                    titulo="Detalle de Bultos Rechazados por Rotura de Precinto",
                    columnas=[
                        ColumnaExportacion("bulto_codigo", "Bulto"),
                        ColumnaExportacion("remito", "Remito"),
                        ColumnaExportacion("precinto", "Precinto"),
                        ColumnaExportacion("destino", "Destino"),
                        ColumnaExportacion("producto", "Producto"),
                        ColumnaExportacion("cantidad", "Cantidad", "entero"),
                        ColumnaExportacion("costo_unitario", "Costo Unit.", "moneda"),
                        ColumnaExportacion("perdida_estimada", "Pérdida al Costo", "moneda"),
                        ColumnaExportacion("fecha", "Fecha"),
                        ColumnaExportacion("motivo", "Motivo"),
                    ],
                    filas=datos["detalles"],
                )
            ],
        )

    if numero_informe == 5:
        filas_val = [
            {
                "balde": "DISPONIBLE",
                "criterio": "Al costo histórico de compra",
                "unidades": datos["total_unidades_disponibles"],
                "monto": datos["valor_disponible_al_costo"],
            },
            {
                "balde": "DISPONIBLE",
                "criterio": "Al precio de venta en mostrador",
                "unidades": datos["total_unidades_disponibles"],
                "monto": datos["valor_disponible_a_la_venta"],
            },
            {
                "balde": "RESERVADO (CD)",
                "criterio": "Al costo (empaquetado, sin despachar)",
                "unidades": datos["total_unidades_reservadas"],
                "monto": datos["valor_reservado_al_costo"],
            },
            {
                "balde": "EN TRÁNSITO",
                "criterio": "Al costo (en viaje o esperando verificación)",
                "unidades": datos["total_unidades_en_transito"],
                "monto": datos["valor_en_transito_al_costo"],
            },
            {
                "balde": "RECHAZADO (MERMA)",
                "criterio": "Al costo (precinto roto o devolución dañada)",
                "unidades": datos["total_unidades_rechazadas"],
                "monto": datos["valor_mermas_rechazadas"],
            },
        ]
        return DocumentoExportacion(
            titulo="Informe Operativo 5 · Tránsito CD-Locales, Movimientos y Valorización",
            subtitulo="Valorización del stock por balde, trazabilidad de movimientos y tiempos de tránsito",
            categoria="Informe Operativo",
            filtros=filtros,
            kpis=[
                ("Tránsito Promedio", f"{datos['tiempo_promedio_transito_horas']} h"),
                ("Remitos Computados", str(datos["remitos_computados"])),
                ("Disponible al Costo", formatear_moneda(datos["valor_disponible_al_costo"])),
                ("Disponible a Venta", formatear_moneda(datos["valor_disponible_a_la_venta"])),
            ],
            tablas=[
                TablaExportacion(
                    nombre_hoja="Valorización",
                    titulo="Valorización Actual del Inventario por Balde",
                    columnas=[
                        ColumnaExportacion("balde", "Balde"),
                        ColumnaExportacion("criterio", "Criterio"),
                        ColumnaExportacion("unidades", "Unidades", "entero"),
                        ColumnaExportacion("monto", "Monto Valorizado", "moneda"),
                    ],
                    filas=filas_val,
                ),
                TablaExportacion(
                    nombre_hoja="Movimientos",
                    titulo="Movimientos de Inventario en el Período",
                    columnas=[
                        ColumnaExportacion("descripcion", "Tipo de Movimiento"),
                        ColumnaExportacion("cantidad", "Movimientos", "entero"),
                        ColumnaExportacion("unidades", "Unidades", "entero"),
                        ColumnaExportacion("valor_costo", "Valor al Costo", "moneda"),
                    ],
                    filas=datos["movimientos"],
                ),
                TablaExportacion(
                    nombre_hoja="Tránsito por Local",
                    titulo="Tiempo Promedio de Tránsito CD → Local",
                    columnas=[
                        ColumnaExportacion("local", "Local Destino"),
                        ColumnaExportacion("remitos", "Remitos", "entero"),
                        ColumnaExportacion("promedio_horas", "Promedio (h)", "decimal"),
                    ],
                    filas=datos["transito_por_local"],
                ),
            ],
        )

    raise ValidacionError(f"Número de informe operativo inválido: {numero_informe}.")


# ---------------------------------------------------------------------------
# Servicio de Exportación (Excel, PDF y CSV)
# ---------------------------------------------------------------------------

class ServicioExportacion:
    """Exporta reportes gerenciales e informes operativos a Excel (.xlsx), PDF (.pdf) y CSV (.csv)."""

    FORMATOS_SOPORTADOS = ("xlsx", "pdf", "csv")

    # Paleta corporativa compartida entre Excel y PDF
    COLOR_CABECERA = "1E3A68"
    COLOR_PRIMARIO = "2F5DA8"
    COLOR_ZEBRA = "F4F7FB"
    COLOR_BORDE = "D0D9E6"
    COLOR_TEXTO = "16202F"

    def exportar(self, documento: DocumentoExportacion, ruta_destino: str | Path, formato: str) -> Path:
        fmt = formato.strip().lower().lstrip(".")
        if fmt not in self.FORMATOS_SOPORTADOS:
            raise ValidacionError(
                f"Formato '{formato}' no soportado. Use uno de: {', '.join(self.FORMATOS_SOPORTADOS)}."
            )
        ruta = Path(ruta_destino)
        if ruta.suffix.lower() != f".{fmt}":
            ruta = ruta.with_suffix(f".{fmt}")
        ruta.parent.mkdir(parents=True, exist_ok=True)

        if fmt == "xlsx":
            return self._exportar_excel([documento], ruta)
        if fmt == "pdf":
            return self._exportar_pdf([documento], ruta)
        return self._exportar_csv(documento, ruta)

    def exportar_paquete_gerencial(
        self,
        documentos: list[DocumentoExportacion],
        ruta_destino: str | Path,
        formato: str = "xlsx",
    ) -> Path:
        """Exporta el paquete consolidado de los 5 reportes gerenciales en un solo .xlsx o .pdf."""
        if not documentos:
            raise ValidacionError("No hay reportes para incluir en el paquete gerencial.")
        fmt = formato.strip().lower().lstrip(".")
        if fmt not in ("xlsx", "pdf"):
            raise ValidacionError("El paquete gerencial consolidado se exporta en formato 'xlsx' o 'pdf'.")
        ruta = Path(ruta_destino)
        if ruta.suffix.lower() != f".{fmt}":
            ruta = ruta.with_suffix(f".{fmt}")
        ruta.parent.mkdir(parents=True, exist_ok=True)

        if fmt == "xlsx":
            return self._exportar_excel(documentos, ruta, es_paquete=True)
        return self._exportar_pdf(documentos, ruta, es_paquete=True)

    # ------------------------------------------------------------------ CSV
    def _exportar_csv(self, doc: DocumentoExportacion, ruta: Path) -> Path:
        if not doc.tablas:
            raise ValidacionError("El reporte no contiene tablas para exportar a CSV.")
        tabla = doc.tablas[0]
        with ruta.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow([col.titulo for col in tabla.columnas])
            for fila in tabla.filas:
                writer.writerow([
                    _formatear_texto(fila.get(col.clave), col.tipo)
                    for col in tabla.columnas
                ])
        return ruta

    # ------------------------------------------------------------------ EXCEL (.xlsx)
    def _exportar_excel(
        self,
        documentos: list[DocumentoExportacion],
        ruta: Path,
        es_paquete: bool = False,
    ) -> Path:
        wb = Workbook()
        # Hoja de portada / resumen ejecutivo
        ws_res = wb.active
        ws_res.title = "Resumen Ejecutivo"
        ws_res.views.sheetView[0].showGridLines = True

        fill_cab = PatternFill("solid", fgColor=self.COLOR_CABECERA)
        fill_sub = PatternFill("solid", fgColor=self.COLOR_PRIMARIO)
        fill_zebra = PatternFill("solid", fgColor=self.COLOR_ZEBRA)
        fill_kpi = PatternFill("solid", fgColor="EBF1FA")
        borde_suave = Border(
            left=Side(style="thin", color=self.COLOR_BORDE),
            right=Side(style="thin", color=self.COLOR_BORDE),
            top=Side(style="thin", color=self.COLOR_BORDE),
            bottom=Side(style="thin", color=self.COLOR_BORDE),
        )
        font_titulo = Font(name="Calibri", size=15, bold=True, color="FFFFFF")
        font_sub = Font(name="Calibri", size=10, italic=True, color="DCE7F7")
        font_sec = Font(name="Calibri", size=11, bold=True, color=self.COLOR_CABECERA)
        font_th = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        font_body = Font(name="Calibri", size=10, color=self.COLOR_TEXTO)
        font_kpi_val = Font(name="Calibri", size=12, bold=True, color=self.COLOR_CABECERA)

        titulo_portada = (
            "Paquete Gerencial Consolidado · Red de Sucursales"
            if es_paquete else documentos[0].titulo
        )
        sub_portada = (
            "Consolidación integral de los 5 tableros gerenciales para toma de decisiones"
            if es_paquete else documentos[0].subtitulo
        )

        # Banner superior
        ws_res.merge_cells("A1:F1")
        ws_res["A1"] = f"{RAZON_SOCIAL_EMPRESA} — {titulo_portada}"
        ws_res["A1"].font = font_titulo
        ws_res["A1"].fill = fill_cab
        ws_res["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws_res.row_dimensions[1].height = 30

        ws_res.merge_cells("A2:F2")
        ws_res["A2"] = f"{sub_portada}  |  Emitido: {fecha_a_texto(ahora())}  |  CUIT {CUIT_EMPRESA}"
        ws_res["A2"].font = font_sub
        ws_res["A2"].fill = fill_sub
        ws_res["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws_res.row_dimensions[2].height = 20

        fila_actual = 4
        # Filtros aplicados
        filtros = documentos[0].filtros
        if filtros:
            ws_res.cell(row=fila_actual, column=1, value="Filtros aplicados:").font = font_sec
            fila_actual += 1
            for clave_f, val_f in filtros.items():
                if val_f is None:
                    continue
                ws_res.cell(row=fila_actual, column=1, value=clave_f.replace("_", " ").title()).font = Font(
                    name="Calibri", size=10, bold=True, color="475569"
                )
                ws_res.cell(row=fila_actual, column=2, value=str(val_f)).font = font_body
                fila_actual += 1
            fila_actual += 1

        # KPIs y hallazgos de cada documento incluido
        for doc in documentos:
            if es_paquete:
                ws_res.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=6)
                c = ws_res.cell(row=fila_actual, column=1, value=doc.titulo)
                c.font = font_th
                c.fill = fill_sub
                c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
                ws_res.row_dimensions[fila_actual].height = 22
                fila_actual += 1

            ws_res.cell(row=fila_actual, column=1, value="Indicadores Clave (KPIs)").font = font_sec
            fila_actual += 1
            for i in range(0, len(doc.kpis), 3):
                bloque = doc.kpis[i:i + 3]
                for idx_b, (nombre_k, valor_k) in enumerate(bloque):
                    col_k = idx_b * 2 + 1
                    c_lbl = ws_res.cell(row=fila_actual, column=col_k, value=nombre_k)
                    c_lbl.font = Font(name="Calibri", size=9, bold=True, color="475569")
                    c_lbl.fill = fill_kpi
                    c_lbl.border = borde_suave
                    c_val = ws_res.cell(row=fila_actual, column=col_k + 1, value=valor_k)
                    c_val.font = font_kpi_val
                    c_val.fill = fill_kpi
                    c_val.alignment = Alignment(horizontal="right")
                    c_val.border = borde_suave
                ws_res.row_dimensions[fila_actual].height = 22
                fila_actual += 1

            if doc.hallazgos:
                fila_actual += 1
                ws_res.cell(row=fila_actual, column=1, value="Hallazgos Ejecutivos").font = font_sec
                fila_actual += 1
                for h in doc.hallazgos:
                    ws_res.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=6)
                    c_h = ws_res.cell(row=fila_actual, column=1, value=f"• {h}")
                    c_h.font = font_body
                    c_h.alignment = Alignment(wrap_text=True, vertical="center")
                    ws_res.row_dimensions[fila_actual].height = 24
                    fila_actual += 1
            fila_actual += 1

        for col_idx, ancho in enumerate((26, 22, 26, 22, 26, 22), start=1):
            ws_res.column_dimensions[get_column_letter(col_idx)].width = ancho

        # Hojas de detalle para todas las tablas
        nombres_usados = {"Resumen Ejecutivo"}
        for doc in documentos:
            for tabla in doc.tablas:
                nombre_hoja = self._nombre_hoja_unico(tabla.nombre_hoja, nombres_usados)
                ws = wb.create_sheet(title=nombre_hoja)
                self._poblar_hoja_tabla(ws, tabla, fill_cab, fill_zebra, borde_suave, font_th, font_body, font_sec)

        wb.save(ruta)
        return ruta

    @staticmethod
    def _nombre_hoja_unico(base: str, usados: set[str]) -> str:
        limpio = "".join(c for c in base if c not in r'[]:*?/\\').strip()[:31] or "Datos"
        candidato = limpio
        idx = 2
        while candidato in usados:
            sufijo = f" ({idx})"
            candidato = f"{limpio[:31 - len(sufijo)]}{sufijo}"
            idx += 1
        usados.add(candidato)
        return candidato

    def _poblar_hoja_tabla(
        self,
        ws,
        tabla: TablaExportacion,
        fill_cab: PatternFill,
        fill_zebra: PatternFill,
        borde: Border,
        font_th: Font,
        font_body: Font,
        font_sec: Font,
    ) -> None:
        ncols = max(1, len(tabla.columnas))
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
        c_t = ws.cell(row=1, column=1, value=tabla.titulo)
        c_t.font = font_sec
        c_t.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[1].height = 24

        header_row = 3
        for col_idx, col in enumerate(tabla.columnas, start=1):
            celda = ws.cell(row=header_row, column=col_idx, value=col.titulo)
            celda.font = font_th
            celda.fill = fill_cab
            celda.border = borde
            celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[header_row].height = 24
        ws.freeze_panes = f"A{header_row + 1}"

        anchos = [len(col.titulo) + 4 for col in tabla.columnas]
        for r_idx, fila in enumerate(tabla.filas, start=header_row + 1):
            es_par = (r_idx - header_row) % 2 == 0
            for c_idx, col in enumerate(tabla.columnas, start=1):
                val, num_fmt = _valor_excel(fila.get(col.clave), col.tipo)
                celda = ws.cell(row=r_idx, column=c_idx, value=val)
                celda.font = font_body
                celda.border = borde
                if es_par:
                    celda.fill = fill_zebra
                if num_fmt:
                    celda.number_format = num_fmt
                    celda.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    celda.alignment = Alignment(horizontal="left", vertical="center")
                largo = len(str(_formatear_texto(fila.get(col.clave), col.tipo))) + 3
                if largo > anchos[c_idx - 1]:
                    anchos[c_idx - 1] = min(44, largo)

        for c_idx, ancho in enumerate(anchos, start=1):
            ws.column_dimensions[get_column_letter(c_idx)].width = max(12, ancho)

        # Gráfico nativo de Excel si la tabla tiene filas y configuración visual
        if tabla.grafico and len(tabla.filas) >= 2:
            ultimo_row = header_row + len(tabla.filas)
            tipo_g = tabla.grafico.get("tipo", "bar")
            chart = LineChart() if tipo_g == "line" else BarChart()
            chart.title = tabla.grafico.get("titulo", tabla.titulo)
            chart.style = 10
            chart.width = 18
            chart.height = 10
            cats = Reference(ws, min_col=tabla.grafico["cat_col"], min_row=header_row + 1, max_row=ultimo_row)
            for v_col in tabla.grafico["val_cols"]:
                data_ref = Reference(ws, min_col=v_col, min_row=header_row, max_row=ultimo_row)
                chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats)
            chart.legend.position = "b"
            ws.add_chart(chart, f"A{ultimo_row + 3}")

    # ------------------------------------------------------------------ PDF (.pdf)
    def _exportar_pdf(
        self,
        documentos: list[DocumentoExportacion],
        ruta: Path,
        es_paquete: bool = False,
    ) -> Path:
        # A4 horizontal (landscape) para que las tablas gerenciales anchas se lean impecables
        mediabox = pymupdf.paper_rect("a4-l")
        margen_x = 34
        margen_sup = 34
        margen_inf = 40
        where = pymupdf.Rect(
            margen_x, margen_sup, mediabox.width - margen_x, mediabox.height - margen_inf
        )

        buffer = io.BytesIO()
        writer = pymupdf.DocumentWriter(buffer)
        # Renderizar cada documento como su propia Story garantiza salto de página limpio
        # entre reportes del paquete sin depender de `page-break-before` en CSS.
        for doc in documentos:
            html = self._construir_html_pdf([doc], es_paquete=es_paquete)
            story = pymupdf.Story(html=html)
            more = True
            paginas_doc = 0
            while more and paginas_doc < 50:
                paginas_doc += 1
                device = writer.begin_page(mediabox)
                more, _ = story.place(where)
                story.draw(device)
                writer.end_page()
        writer.close()

        # Estampar pie de página con numeración ("Página X de Y") y guardar una sola vez
        doc_pdf = pymupdf.open(stream=buffer.getvalue(), filetype="pdf")
        try:
            total_pags = len(doc_pdf)
            for idx, page in enumerate(doc_pdf, start=1):
                pie = (
                    f"{RAZON_SOCIAL_EMPRESA} · Sistema de Ventas, Logística e Inventario  |  "
                    f"Emitido: {fecha_a_texto(ahora())}  |  Página {idx} de {total_pags}"
                )
                rect_pie = pymupdf.Rect(
                    margen_x, mediabox.height - 26, mediabox.width - margen_x, mediabox.height - 10
                )
                page.insert_textbox(
                    rect_pie,
                    pie,
                    fontsize=7.5,
                    color=(0.39, 0.45, 0.55),
                    align=pymupdf.TEXT_ALIGN_RIGHT,
                )
            doc_pdf.save(str(ruta), garbage=3, deflate=True)
        finally:
            doc_pdf.close()
        return ruta

    def _construir_html_pdf(self, documentos: list[DocumentoExportacion], es_paquete: bool) -> str:
        css = """
        body { font-family: Helvetica, Arial, sans-serif; font-size: 8.5pt; color: #16202F; margin: 0; }
        .banner { background-color: #1E3A68; color: #FFFFFF; padding: 14px 18px; margin-bottom: 12px; }
        .banner h1 { margin: 0 0 4px 0; font-size: 14pt; color: #FFFFFF; }
        .banner p { margin: 0; font-size: 8.5pt; color: #DCE7F7; }
        .meta { font-size: 8pt; color: #475569; margin: 0 0 10px 0; padding: 6px 10px;
                background-color: #F1F5F9; border-left: 3px solid #2F5DA8; }
        .kpi-table { width: 100%; border-collapse: separate; border-spacing: 6px; margin: 6px 0 12px 0; }
        .kpi-cell { background-color: #F8FAFC; border: 1px solid #CBD5E1; border-top: 3px solid #2F5DA8;
                    padding: 7px 9px; vertical-align: top; }
        .kpi-label { font-size: 7pt; color: #64748B; text-transform: uppercase; font-weight: bold; }
        .kpi-value { font-size: 11.5pt; color: #1E3A68; font-weight: bold; margin-top: 3px; }
        .hallazgos { background-color: #EFF6FF; border: 1px solid #BFDBFE; padding: 8px 12px; margin: 8px 0 12px 0; }
        .hallazgos h3 { margin: 0 0 5px 0; font-size: 9.5pt; color: #1E3A68; }
        .hallazgos ul { margin: 0; padding-left: 16px; }
        .hallazgos li { margin-bottom: 3px; line-height: 1.35; }
        h2.sec-titulo { font-size: 10.5pt; color: #1E3A68; border-bottom: 1.5px solid #2F5DA8;
                        padding-bottom: 3px; margin: 12px 0 6px 0; }
        table.datos { width: 100%; border-collapse: collapse; margin-bottom: 12px; font-size: 7.6pt; }
        table.datos th { background-color: #1E3A68; color: #FFFFFF; font-weight: bold;
                         padding: 5px 5px; border: 1px solid #1E3A68; text-align: center; }
        table.datos td { padding: 4px 5px; border: 1px solid #DCE3EC; }
        table.datos tr.par td { background-color: #F8FAFC; }
        td.num { text-align: right; }
        td.txt { text-align: left; }
        .badge-ok { color: #166534; font-weight: bold; }
        .badge-aviso { color: #92400E; font-weight: bold; }
        .badge-alerta { color: #991B1B; font-weight: bold; }
        .salto { page-break-before: always; }
        """

        secciones: list[str] = []
        for idx_doc, doc in enumerate(documentos):
            bloque = []
            if idx_doc > 0:
                bloque.append('<div class="salto"></div>')

            cat_txt = "PAQUETE GERENCIAL CONSOLIDADO" if es_paquete else doc.categoria.upper()
            bloque.append(
                f'<div class="banner">'
                f'<h1>{escape(doc.titulo)}</h1>'
                f'<p>{escape(RAZON_SOCIAL_EMPRESA)} · {escape(cat_txt)} · {escape(doc.subtitulo)}</p>'
                f'</div>'
            )

            filtros_items = [
                f"<b>{escape(k.replace('_', ' ').title())}:</b> {escape(str(v))}"
                for k, v in doc.filtros.items()
                if v is not None
            ]
            if filtros_items:
                bloque.append(f'<div class="meta">{" &nbsp;|&nbsp; ".join(filtros_items)}</div>')

            if doc.kpis:
                celdas = "".join(
                    f'<td class="kpi-cell"><div class="kpi-label">{escape(lbl)}</div>'
                    f'<div class="kpi-value">{escape(val)}</div></td>'
                    for lbl, val in doc.kpis
                )
                bloque.append(f'<table class="kpi-table"><tr>{celdas}</tr></table>')

            if doc.hallazgos:
                items_h = "".join(f"<li>{escape(h)}</li>" for h in doc.hallazgos)
                bloque.append(
                    f'<div class="hallazgos"><h3>Hallazgos Ejecutivos</h3><ul>{items_h}</ul></div>'
                )

            for tabla in doc.tablas:
                bloque.append(f'<h2 class="sec-titulo">{escape(tabla.titulo)}</h2>')
                if not tabla.filas:
                    bloque.append("<p><i>Sin registros para los filtros seleccionados.</i></p>")
                    continue
                ths = "".join(f"<th>{escape(c.titulo)}</th>" for c in tabla.columnas)
                trs = []
                # Limitar tablas masivas de detalle en PDF a 60 filas prioritarias con nota clara
                max_pdf = 60
                filas_mostrar = tabla.filas[:max_pdf]
                for i_f, fila in enumerate(filas_mostrar):
                    clase_tr = ' class="par"' if i_f % 2 == 1 else ""
                    tds = []
                    for col in tabla.columnas:
                        txt = _formatear_texto(fila.get(col.clave), col.tipo)
                        es_num = col.tipo in ("moneda", "porcentaje", "variacion", "entero", "decimal")
                        clase_td = "num" if es_num else "txt"
                        badge = _clase_badge_html(txt) if not es_num else ""
                        if badge:
                            tds.append(f'<td class="{clase_td} {badge}">{escape(txt)}</td>')
                        else:
                            tds.append(f'<td class="{clase_td}">{escape(txt)}</td>')
                    trs.append(f"<tr{clase_tr}>{''.join(tds)}</tr>")
                bloque.append(
                    f'<table class="datos"><thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table>'
                )
                if len(tabla.filas) > max_pdf:
                    bloque.append(
                        f"<p><i>Mostrando los {max_pdf} registros prioritarios de {len(tabla.filas)} totales. "
                        f"Exporte en Excel (.xlsx) o CSV (.csv) para el detalle completo.</i></p>"
                    )
            secciones.append("\n".join(bloque))

        return f"<html><head><meta charset='utf-8'><style>{css}</style></head><body>{''.join(secciones)}</body></html>"
