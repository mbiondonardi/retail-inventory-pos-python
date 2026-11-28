"""
test_exportacion.py
===================
Pruebas del servicio de exportación (`ServicioExportacion`) para:
    - Los 5 Reportes Gerenciales en Excel (.xlsx), PDF (.pdf) y CSV (.csv).
    - Los 5 Informes Operativos en Excel (.xlsx), PDF (.pdf) y CSV (.csv).
    - El Paquete Gerencial Consolidado en Excel (.xlsx) y PDF (.pdf).
    - Validaciones de formatos y parámetros inválidos.
"""

import csv
import unicodedata
from openpyxl import load_workbook
import pymupdf
import pytest

from app.dominio.excepciones import ValidacionError
from app.servicios.servicio_exportacion import (
    construir_doc_gerencial,
    construir_doc_operativo,
)


def _todos_docs_gerenciales(ctx):
    return [
        construir_doc_gerencial(ctx.servicio_reportes.gerencial_resumen_sucursales()),
        construir_doc_gerencial(ctx.servicio_reportes.gerencial_evolucion_temporal(granularidad="MENSUAL")),
        construir_doc_gerencial(ctx.servicio_reportes.gerencial_rentabilidad_y_abc()),
        construir_doc_gerencial(ctx.servicio_reportes.gerencial_eficiencia_logistica()),
        construir_doc_gerencial(ctx.servicio_reportes.gerencial_salud_inventario()),
    ]


def test_exportar_todos_los_reportes_gerenciales_en_tres_formatos(contexto_portafolio, tmp_path):
    ctx, _ = contexto_portafolio
    docs = _todos_docs_gerenciales(ctx)

    for idx, doc in enumerate(docs, start=1):
        # 1. Excel (.xlsx)
        ruta_xlsx = ctx.servicio_exportacion.exportar(doc, tmp_path / f"ger_{idx}.xlsx", "xlsx")
        assert ruta_xlsx.exists() and ruta_xlsx.stat().st_size > 0
        wb = load_workbook(ruta_xlsx)
        try:
            assert "Resumen Ejecutivo" in wb.sheetnames
            assert len(wb.sheetnames) == 1 + len(doc.tablas)
            # La hoja principal del reporte gerencial incluye gráfico nativo de Excel
            hoja_datos = wb[wb.sheetnames[1]]
            assert len(hoja_datos._charts) >= 1
        finally:
            wb.close()

        # 2. PDF (.pdf)
        ruta_pdf = ctx.servicio_exportacion.exportar(doc, tmp_path / f"ger_{idx}.pdf", "pdf")
        assert ruta_pdf.exists() and ruta_pdf.stat().st_size > 0
        pdf = pymupdf.open(ruta_pdf)
        try:
            assert len(pdf) >= 1
            texto_p1 = unicodedata.normalize("NFKC", pdf[0].get_text())
            assert doc.titulo[:20] in texto_p1
        finally:
            pdf.close()

        # 3. CSV (.csv UTF-8 BOM)
        ruta_csv = ctx.servicio_exportacion.exportar(doc, tmp_path / f"ger_{idx}.csv", "csv")
        assert ruta_csv.exists() and ruta_csv.stat().st_size > 0
        with ruta_csv.open("r", encoding="utf-8-sig", newline="") as f:
            filas = list(csv.reader(f))
        assert len(filas) >= 2
        assert filas[0] == [c.titulo for c in doc.tablas[0].columnas]


def test_exportar_todos_los_informes_operativos(contexto_portafolio, tmp_path):
    ctx, _ = contexto_portafolio
    filtros = {"desde": "Sin límite", "hasta": "Sin límite", "ubicacion": "Todas"}
    informes = [
        (1, ctx.servicio_reportes.ventas_e_ingresos()),
        (2, ctx.servicio_reportes.productos_mas_vendidos_y_margen(top_n=15)),
        (3, ctx.servicio_reportes.existencias_y_stock_critico()),
        (4, ctx.servicio_reportes.bultos_rechazados_y_mermas()),
        (5, ctx.servicio_reportes.transito_y_valorizacion_inventario()),
    ]

    for num, datos in informes:
        doc = construir_doc_operativo(num, datos, filtros)
        for ext in ("xlsx", "pdf", "csv"):
            ruta = ctx.servicio_exportacion.exportar(doc, tmp_path / f"op_{num}.{ext}", ext)
            assert ruta.exists() and ruta.stat().st_size > 0


def test_exportar_paquete_gerencial_consolidado(contexto_portafolio, tmp_path):
    ctx, _ = contexto_portafolio
    docs = _todos_docs_gerenciales(ctx)

    paq_xlsx = ctx.servicio_exportacion.exportar_paquete_gerencial(
        docs, tmp_path / "paquete.xlsx", formato="xlsx"
    )
    assert paq_xlsx.exists()
    wb = load_workbook(paq_xlsx)
    try:
        assert "Resumen Ejecutivo" in wb.sheetnames
        # 1 portada + todas las tablas de los 5 reportes gerenciales (10 hojas de datos)
        assert len(wb.sheetnames) >= 10
    finally:
        wb.close()

    paq_pdf = ctx.servicio_exportacion.exportar_paquete_gerencial(
        docs, tmp_path / "paquete.pdf", formato="pdf"
    )
    assert paq_pdf.exists()
    pdf = pymupdf.open(paq_pdf)
    try:
        assert len(pdf) >= 5
    finally:
        pdf.close()


def test_exportacion_validaciones_errores(contexto_portafolio, tmp_path):
    ctx, _ = contexto_portafolio
    doc = construir_doc_gerencial(ctx.servicio_reportes.gerencial_resumen_sucursales())

    with pytest.raises(ValidacionError, match="no soportado"):
        ctx.servicio_exportacion.exportar(doc, tmp_path / "x.docx", "docx")

    with pytest.raises(ValidacionError, match="xlsx"):
        ctx.servicio_exportacion.exportar_paquete_gerencial([doc], tmp_path / "p.csv", formato="csv")

    with pytest.raises(ValidacionError):
        ctx.servicio_exportacion.exportar_paquete_gerencial([], tmp_path / "p.xlsx", formato="xlsx")

    with pytest.raises(ValidacionError):
        construir_doc_gerencial({"clave": "desconocido"})

    with pytest.raises(ValidacionError):
        construir_doc_operativo(99, {}, {})
