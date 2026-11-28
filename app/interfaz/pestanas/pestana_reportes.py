"""
pestana_reportes.py
===================
Módulo unificado de Informes Operativos y Reportes Gerenciales con exportación
a Excel (.xlsx), PDF (.pdf) y CSV (.csv).

Organizado en dos sub-pestañas claras:
    1. Reportes Gerenciales: 5 tableros analíticos para toma de decisiones multi-sucursal
       (Benchmarking, Tendencias Mensuales/Trimestrales, Rentabilidad & Matriz ABC,
       Eficiencia Logística/Fill Rate/P90 y Salud de Inventario/Rotación/DOH), con
       tarjetas KPI, hallazgos automáticos, filtros rápidos de trimestre y exportación
       individual o en Paquete Gerencial Completo.
    2. Informes Operativos: los 5 listados detallados base del sistema (recaudación,
       ranking, existencias críticas, mermas por bulto y valorización/tránsito), también
       con descarga en Excel, PDF y CSV.
"""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from app.dominio.excepciones import ErrorNegocio
from app.interfaz.componentes import Tabla, titulo_seccion
from app.interfaz.estilos import ESPACIO_MD, ESPACIO_SM, ESPACIO_XS, Paleta, Tipografia, tarjeta
from app.interfaz.pestanas.base import PestanaBase
from app.servicios.servicio_exportacion import (
    DocumentoExportacion,
    construir_doc_gerencial,
    construir_doc_operativo,
)
from app.utilidades import formatear_moneda

TODAS_LAS_UBICACIONES = "Todas las ubicaciones"
TODA_LA_RED = "Toda la red"

FORMATOS_EXPORTACION = [
    ("Excel (.xlsx)", "xlsx", [("Libro de Excel", "*.xlsx")]),
    ("PDF (.pdf)", "pdf", [("Documento PDF", "*.pdf")]),
    ("CSV (.csv)", "csv", [("Archivo CSV", "*.csv")]),
]

PRESETS_PERIODO = {
    "Todo el historial": ("", ""),
    "Q1 2026 (Ene–Mar)": ("2026-01-01", "2026-03-31"),
    "Q2 2026 (Abr–Jun)": ("2026-04-01", "2026-06-30"),
    "Q3 2026 (Jul–Sep)": ("2026-07-01", "2026-09-30"),
    "1er Semestre 2026": ("2026-01-01", "2026-06-30"),
}

REPORTES_GERENCIALES = [
    "1. Resumen Ejecutivo y Benchmarking de Sucursales",
    "2. Evolución Temporal y Tendencias (Mensual / Trimestral)",
    "3. Rentabilidad, Mix por Categoría y Matriz ABC (Pareto)",
    "4. Eficiencia Logística, Nivel de Servicio y Calidad",
    "5. Salud de Inventario, Rotación y Riesgo de Quiebre",
]

INFORMES_OPERATIVOS = [
    "1. Ventas e ingresos por período, local y medio de pago",
    "2. Ranking de productos y margen de contribución",
    "3. Existencias y alertas de stock crítico",
    "4. Bultos rechazados y mermas logísticas",
    "5. Tránsito CD-locales, movimientos y valorización del inventario",
]


class PestanaReportes(PestanaBase):
    titulo = "Informes y Reportes"

    def construir(self) -> None:
        titulo_seccion(
            self,
            "Informes operativos y Reportes gerenciales",
            "Analítica ejecutiva multi-sucursal con exportación a Excel, PDF y CSV, "
            "junto a los cinco informes operativos detallados.",
        ).pack(fill="x", pady=(0, ESPACIO_SM))

        self.sub_notebook = ttk.Notebook(self)
        self.sub_notebook.pack(fill="both", expand=True)

        self.tab_gerencial = ttk.Frame(self.sub_notebook, style="TFrame", padding=(0, ESPACIO_SM, 0, 0))
        self.tab_operativo = ttk.Frame(self.sub_notebook, style="TFrame", padding=(0, ESPACIO_SM, 0, 0))

        self.sub_notebook.add(self.tab_gerencial, text="  Reportes Gerenciales  ")
        self.sub_notebook.add(self.tab_operativo, text="  Informes Operativos  ")

        self._ubicaciones_todas: dict[str, int] = {}
        self._ubicaciones_locales: dict[str, int] = {}
        self._ultimo_doc_gerencial: DocumentoExportacion | None = None
        self._ultimo_doc_operativo: DocumentoExportacion | None = None

        self._construir_gerenciales()
        self._construir_operativos()

        self._cargar_ubicaciones()
        self._generar_gerencial(avisar=False)
        self._generar_operativo(avisar=False)

    # ==================================================================
    # UTILIDADES COMUNES
    # ==================================================================
    @staticmethod
    def _etiqueta(padre: tk.Misc, texto: str) -> None:
        tk.Label(
            padre,
            text=texto,
            bg=Paleta.SUPERFICIE,
            fg=Paleta.TEXTO_SUAVE,
            font=Tipografia.negrita(Tipografia.PEQUENO),
        ).pack(side="left", padx=(0, ESPACIO_XS))

    def _tabla(
        self,
        padre: tk.Misc,
        columnas: list[tuple],
        alto: int,
        titulo: str | None = None,
        **empaquetado,
    ) -> Tabla:
        tabla = Tabla(padre, columnas, alto=alto, titulo=titulo)
        tabla.pack(**(empaquetado or {"fill": "both", "expand": True}))
        return tabla

    def _cargar_ubicaciones(self) -> None:
        ubicaciones = self.ctx.servicio_maestros.listar_ubicaciones()
        self._ubicaciones_todas = {
            f"{u.nombre} ({'CD' if u.es_centro_distribucion else 'local'})": u.id
            for u in ubicaciones
        }
        self._ubicaciones_locales = {
            u.nombre: u.id for u in ubicaciones if not u.es_centro_distribucion
        }

        # Combo operativos (todas las ubicaciones)
        vals_op = [TODAS_LAS_UBICACIONES, *self._ubicaciones_todas]
        act_op = self.combo_op_ubicacion.get()
        self.combo_op_ubicacion["values"] = vals_op
        self.combo_op_ubicacion.set(act_op if act_op in vals_op else TODAS_LAS_UBICACIONES)

        # Combo gerenciales (depende de si es reporte 5 o 1..4)
        self._actualizar_combo_ubicacion_gerencial()

    def _actualizar_combo_ubicacion_gerencial(self) -> None:
        es_inv = self.combo_ger.current() == 4
        mapa = self._ubicaciones_todas if es_inv else self._ubicaciones_locales
        vals = [TODA_LA_RED, *mapa]
        actual = self.combo_ger_ubicacion.get()
        self.combo_ger_ubicacion["values"] = vals
        self.combo_ger_ubicacion.set(actual if actual in vals else TODA_LA_RED)

    def _dialogo_exportar(
        self,
        doc: DocumentoExportacion | None,
        combo_fmt: ttk.Combobox,
        prefijo_archivo: str,
    ) -> None:
        if doc is None:
            messagebox.showinfo("Sin datos", "Genere primero un reporte válido antes de exportar.")
            return
        idx = max(0, combo_fmt.current())
        _, ext, filetypes = FORMATOS_EXPORTACION[idx]
        ruta = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar exportación",
            defaultextension=f".{ext}",
            initialfile=f"{prefijo_archivo}.{ext}",
            filetypes=filetypes,
        )
        if not ruta:
            return
        try:
            generado = self.ctx.servicio_exportacion.exportar(doc, ruta, ext)
        except (ErrorNegocio, OSError) as exc:
            messagebox.showerror("Error al exportar", f"No se pudo generar el archivo:\n{exc}")
            return
        self.ventana.registrar_evento(f"Exportación generada: {Path(generado).name}")
        messagebox.showinfo("Exportación completada", f"Archivo guardado correctamente en:\n{generado}")

    # ==================================================================
    # SUB-PESTAÑA 1: REPORTES GERENCIALES
    # ==================================================================
    def _construir_gerenciales(self) -> None:
        barra = tarjeta(self.tab_gerencial, fill="x", pady=(0, ESPACIO_SM))

        # Fila 1: Selector de reporte + acciones de generación y exportación
        fila1 = tk.Frame(barra, bg=Paleta.SUPERFICIE, padx=ESPACIO_MD)
        fila1.pack(fill="x", pady=(ESPACIO_SM, ESPACIO_XS))
        self._etiqueta(fila1, "REPORTE GERENCIAL")
        self.combo_ger = ttk.Combobox(
            fila1, state="readonly", width=50, font=Tipografia.normal(), values=REPORTES_GERENCIALES
        )
        self.combo_ger.current(0)
        self.combo_ger.pack(side="left", padx=(0, ESPACIO_SM))
        self.combo_ger.bind("<<ComboboxSelected>>", lambda _: self._al_cambiar_reporte_gerencial())

        ttk.Button(
            fila1, text="Generar", command=self._generar_gerencial, style="Accion.TButton"
        ).pack(side="left", padx=(0, ESPACIO_MD))

        # Controles de exportación a la derecha
        ttk.Button(
            fila1,
            text="Paquete completo",
            command=self._exportar_paquete_gerencial,
            style="Accion.TButton",
        ).pack(side="right")
        ttk.Button(
            fila1,
            text="Exportar reporte",
            command=self._exportar_gerencial_actual,
            style="Exito.TButton",
        ).pack(side="right", padx=(0, ESPACIO_XS))
        self.combo_ger_fmt = ttk.Combobox(
            fila1,
            state="readonly",
            width=13,
            font=Tipografia.normal(),
            values=[f[0] for f in FORMATOS_EXPORTACION],
        )
        self.combo_ger_fmt.current(0)
        self.combo_ger_fmt.pack(side="right", padx=(0, ESPACIO_XS))
        tk.Label(
            fila1, text="FORMATO", bg=Paleta.SUPERFICIE, fg=Paleta.TEXTO_SUAVE,
            font=Tipografia.negrita(Tipografia.PEQUENO),
        ).pack(side="right", padx=(ESPACIO_SM, ESPACIO_XS))

        # Fila 2: Filtros analíticos (preset de período, desde/hasta, granularidad y sucursal)
        fila2 = tk.Frame(barra, bg=Paleta.SUPERFICIE, padx=ESPACIO_MD)
        fila2.pack(fill="x", pady=(0, ESPACIO_SM))

        self._etiqueta(fila2, "PERÍODO")
        self.combo_ger_preset = ttk.Combobox(
            fila2,
            state="readonly",
            width=18,
            font=Tipografia.normal(),
            values=list(PRESETS_PERIODO.keys()),
        )
        self.combo_ger_preset.current(0)
        self.combo_ger_preset.pack(side="left", padx=(0, ESPACIO_SM))
        self.combo_ger_preset.bind("<<ComboboxSelected>>", lambda _: self._aplicar_preset_periodo())

        self._etiqueta(fila2, "DESDE")
        self.ger_desde = ttk.Entry(fila2, width=11, font=Tipografia.normal())
        self.ger_desde.pack(side="left", padx=(0, ESPACIO_SM))

        self._etiqueta(fila2, "HASTA")
        self.ger_hasta = ttk.Entry(fila2, width=11, font=Tipografia.normal())
        self.ger_hasta.pack(side="left", padx=(0, ESPACIO_SM))

        self._etiqueta(fila2, "AGRUPACIÓN")
        self.combo_ger_gran = ttk.Combobox(
            fila2, state="disabled", width=11, font=Tipografia.normal(), values=["Mensual", "Trimestral"]
        )
        self.combo_ger_gran.current(0)
        self.combo_ger_gran.pack(side="left", padx=(0, ESPACIO_SM))
        self.combo_ger_gran.bind("<<ComboboxSelected>>", lambda _: self._generar_gerencial())

        self._etiqueta(fila2, "ALCANCE")
        self.combo_ger_ubicacion = ttk.Combobox(fila2, state="readonly", width=26, font=Tipografia.normal())
        self.combo_ger_ubicacion.pack(side="left", padx=(0, ESPACIO_SM))
        self.combo_ger_ubicacion.bind("<<ComboboxSelected>>", lambda _: self._generar_gerencial())

        ttk.Button(fila2, text="Limpiar", command=self._limpiar_filtros_gerenciales).pack(side="left")

        # Franja de tarjetas KPI
        self.marco_kpis_ger = ttk.Frame(self.tab_gerencial, style="TFrame")
        self.marco_kpis_ger.pack(fill="x", pady=(0, ESPACIO_SM))

        # Tarjeta de hallazgos ejecutivos automáticos
        tarjeta_hall = tarjeta(self.tab_gerencial, fill="x", pady=(0, ESPACIO_SM))
        tk.Frame(tarjeta_hall, bg=Paleta.PRIMARIO, width=4).pack(side="left", fill="y")
        cuerpo_hall = tk.Frame(tarjeta_hall, bg=Paleta.SUPERFICIE, padx=ESPACIO_MD, pady=ESPACIO_XS)
        cuerpo_hall.pack(side="left", fill="both", expand=True)
        tk.Label(
            cuerpo_hall,
            text="HALLAZGOS EJECUTIVOS",
            bg=Paleta.SUPERFICIE,
            fg=Paleta.PRIMARIO,
            font=Tipografia.negrita(Tipografia.PEQUENO),
        ).pack(anchor="w")
        self.lbl_hallazgos = tk.Label(
            cuerpo_hall,
            text="",
            bg=Paleta.SUPERFICIE,
            fg=Paleta.TEXTO,
            font=Tipografia.normal(Tipografia.PEQUENO),
            justify="left",
            anchor="w",
        )
        self.lbl_hallazgos.pack(fill="x", pady=(2, 0))

        # Contenedor dinámico de tablas del reporte gerencial
        self.contenedor_ger = ttk.Frame(self.tab_gerencial, style="TFrame")
        self.contenedor_ger.pack(fill="both", expand=True)

    def _al_cambiar_reporte_gerencial(self) -> None:
        es_evolucion = self.combo_ger.current() == 1
        self.combo_ger_gran.configure(state="readonly" if es_evolucion else "disabled")
        self._actualizar_combo_ubicacion_gerencial()
        self._generar_gerencial()

    def _aplicar_preset_periodo(self) -> None:
        desde, hasta = PRESETS_PERIODO.get(self.combo_ger_preset.get(), ("", ""))
        self.ger_desde.delete(0, "end")
        self.ger_hasta.delete(0, "end")
        if desde:
            self.ger_desde.insert(0, desde)
        if hasta:
            self.ger_hasta.insert(0, hasta)
        self._generar_gerencial()

    def _limpiar_filtros_gerenciales(self) -> None:
        self.combo_ger_preset.current(0)
        self.ger_desde.delete(0, "end")
        self.ger_hasta.delete(0, "end")
        self.combo_ger_gran.current(0)
        self.combo_ger_ubicacion.set(TODA_LA_RED)
        self._generar_gerencial()

    def _filtros_gerenciales(self) -> tuple[str | None, str | None, int | None, str]:
        desde = self.ger_desde.get().strip() or None
        hasta = self.ger_hasta.get().strip() or None
        es_inv = self.combo_ger.current() == 4
        mapa = self._ubicaciones_todas if es_inv else self._ubicaciones_locales
        ubic_id = mapa.get(self.combo_ger_ubicacion.get())
        gran = "TRIMESTRAL" if self.combo_ger_gran.get() == "Trimestral" else "MENSUAL"
        return desde, hasta, ubic_id, gran

    def _pintar_kpis(self, items: list[tuple[str, str, str | None]]) -> None:
        for w in self.marco_kpis_ger.winfo_children():
            w.destroy()
        for idx, (titulo, valor, color) in enumerate(items):
            col_final = color or Paleta.PRIMARIO
            padx = (0, ESPACIO_XS) if idx == 0 else (ESPACIO_XS, 0) if idx == len(items) - 1 else ESPACIO_XS
            marco = tarjeta(self.marco_kpis_ger, side="left", fill="both", expand=True, padx=padx)
            tk.Frame(marco, bg=col_final, height=3).pack(fill="x")
            cuerpo = tk.Frame(marco, bg=Paleta.SUPERFICIE, padx=ESPACIO_SM, pady=ESPACIO_SM)
            cuerpo.pack(fill="both", expand=True)
            tk.Label(
                cuerpo, text=titulo.upper(), bg=Paleta.SUPERFICIE, fg=Paleta.TEXTO_SUAVE,
                font=Tipografia.negrita(8),
            ).pack(anchor="w")
            tk.Label(
                cuerpo, text=valor, bg=Paleta.SUPERFICIE, fg=col_final,
                font=Tipografia.negrita(13),
            ).pack(anchor="w", pady=(2, 0))

    def _generar_gerencial(self, avisar: bool = True) -> None:
        op = self.combo_ger.current()
        for w in self.contenedor_ger.winfo_children():
            w.destroy()

        desde, hasta, ubic_id, gran = self._filtros_gerenciales()
        try:
            if op == 0:
                datos = self.ctx.servicio_reportes.gerencial_resumen_sucursales(desde, hasta, ubic_id)
                self._render_ger_sucursales(datos)
            elif op == 1:
                datos = self.ctx.servicio_reportes.gerencial_evolucion_temporal(desde, hasta, ubic_id, gran)
                self._render_ger_evolucion(datos)
            elif op == 2:
                datos = self.ctx.servicio_reportes.gerencial_rentabilidad_y_abc(desde, hasta, ubic_id)
                self._render_ger_rentabilidad(datos)
            elif op == 3:
                datos = self.ctx.servicio_reportes.gerencial_eficiencia_logistica(desde, hasta, ubic_id)
                self._render_ger_logistica(datos)
            else:
                datos = self.ctx.servicio_reportes.gerencial_salud_inventario(desde, hasta, ubic_id)
                self._render_ger_inventario(datos)

            self._ultimo_doc_gerencial = construir_doc_gerencial(datos)
            hallazgos = datos.get("hallazgos", [])
            self.lbl_hallazgos.config(text="\n".join(f"• {h}" for h in hallazgos) if hallazgos else "—")
        except ErrorNegocio as exc:
            self._ultimo_doc_gerencial = None
            self.lbl_hallazgos.config(text=f"No se pudo generar el reporte: {exc}")
            if avisar:
                messagebox.showwarning("Revise los filtros", str(exc))

    def _render_ger_sucursales(self, d: dict[str, Any]) -> None:
        k = d["kpis"]
        var = k["variacion_red_pct"]
        var_txt = f"{var:+.1f}%" if var is not None else "—"
        var_col = Paleta.EXITO if (var is not None and var >= 0) else Paleta.PELIGRO if var is not None else Paleta.PRIMARIO
        self._pintar_kpis([
            ("Ingreso Neto Red", formatear_moneda(k["ingreso_neto_total"]), Paleta.PRIMARIO),
            ("Ganancia Bruta", formatear_moneda(k["ganancia_bruta_total"]), Paleta.EXITO),
            ("Margen Global", f"{k['margen_global_pct']:.1f}%", Paleta.INFO),
            ("Ticket Promedio", formatear_moneda(k["ticket_promedio_red"]), Paleta.PRIMARIO),
            ("Variación Período", var_txt, var_col),
            ("Tasa Devolución", f"{k['tasa_devolucion_global_pct']:.2f}%",
             Paleta.AVISO if k["tasa_devolucion_global_pct"] >= 4 else Paleta.EXITO),
        ])

        tabla = self._tabla(
            self.contenedor_ger,
            [
                ("local", "Sucursal", 180),
                ("ops", "Ventas", 65),
                ("bruto", "Fact. Bruta", 120),
                ("dev", "Devol.", 100),
                ("neto", "Ingreso Neto", 125),
                ("ganancia", "Ganancia", 120),
                ("margen", "Margen %", 85),
                ("ticket", "Ticket Prom.", 110),
                ("tasa_dev", "Dev. %", 75),
                ("part", "Partic. %", 80),
                ("var", "Var. %", 80),
                ("estado", "Estado", 110),
            ],
            alto=12,
            titulo=f"Benchmarking de Sucursales · {d['filtros'].get('etiqueta_comparativa', '')}",
        )
        filas, tags = [], []
        for s in d["sucursales"]:
            var_s = f"{s['variacion_pct']:+.1f}%" if s["variacion_pct"] is not None else "—"
            filas.append((
                s["local"], s["operaciones"], formatear_moneda(s["facturacion_bruta"]),
                formatear_moneda(s["devoluciones"]), formatear_moneda(s["ingreso_neto"]),
                formatear_moneda(s["ganancia_bruta"]), f"{s['margen_pct']:.1f}%",
                formatear_moneda(s["ticket_promedio"]), f"{s['tasa_devolucion_pct']:.2f}%",
                f"{s['participacion_ingresos_pct']:.1f}%", var_s, s["estado"],
            ))
            tag = "ok" if s["estado"] in ("Líder", "En crecimiento") else "alerta" if s["estado"] == "Atención" else ""
            tags.append(tag)
        tabla.cargar(filas, tags)

    def _render_ger_evolucion(self, d: dict[str, Any]) -> None:
        k = d["kpis"]
        tend = k["tendencia_general_pct"]
        tend_txt = f"{tend:+.1f}%" if tend is not None else "—"
        tend_col = Paleta.EXITO if (tend is not None and tend >= 0) else Paleta.PELIGRO if tend is not None else Paleta.PRIMARIO
        self._pintar_kpis([
            ("Períodos", str(k["periodos_analizados"]), Paleta.PRIMARIO),
            ("Ingreso Neto Total", formatear_moneda(k["ingreso_neto_total"]), Paleta.PRIMARIO),
            ("Promedio / Período", formatear_moneda(k["promedio_por_periodo"]), Paleta.INFO),
            ("Tendencia", tend_txt, tend_col),
            ("Mejor Período", str(k["mejor_periodo"]), Paleta.EXITO),
            ("Recargos Financ.", formatear_moneda(k["recargos_totales"]), Paleta.AVISO),
        ])

        izq = ttk.Frame(self.contenedor_ger, style="TFrame")
        izq.pack(side="left", fill="both", expand=True, padx=(0, ESPACIO_SM))
        der = ttk.Frame(self.contenedor_ger, style="TFrame")
        der.pack(side="left", fill="both")

        t_serie = self._tabla(
            izq,
            [
                ("periodo", "Período", 85),
                ("ops", "Ventas", 65),
                ("neto", "Ingreso Neto", 120),
                ("cmv", "CMV", 110),
                ("ganancia", "Ganancia", 115),
                ("margen", "Margen %", 80),
                ("ticket", "Ticket Prom.", 105),
                ("var", "Var. %", 80),
                ("acum", "Acumulado", 125),
            ],
            alto=11,
            titulo="Serie Temporal de Ingresos y Rentabilidad",
        )
        filas_s, tags_s = [], []
        for s in d["serie"]:
            v_txt = f"{s['variacion_ingresos_pct']:+.1f}%" if s["variacion_ingresos_pct"] is not None else "—"
            filas_s.append((
                s["periodo"], s["operaciones"], formatear_moneda(s["ingreso_neto"]),
                formatear_moneda(s["costo_total"]), formatear_moneda(s["ganancia_bruta"]),
                f"{s['margen_pct']:.1f}%", formatear_moneda(s["ticket_promedio"]),
                v_txt, formatear_moneda(s["ingreso_acumulado"]),
            ))
            tag = (
                "ok" if s["variacion_ingresos_pct"] is not None and s["variacion_ingresos_pct"] >= 5
                else "aviso" if s["variacion_ingresos_pct"] is not None and s["variacion_ingresos_pct"] < 0
                else ""
            )
            tags_s.append(tag)
        t_serie.cargar(filas_s, tags_s)

        t_medios = self._tabla(
            der,
            [
                ("medio", "Medio de Pago", 140),
                ("ops", "Ops.", 55),
                ("monto", "Cobrado", 115),
                ("part", "Partic. %", 75),
            ],
            alto=11,
            titulo="Mix de Medios de Pago",
        )
        t_medios.cargar([
            (m["medio"], m["operaciones"], formatear_moneda(m["monto_total"]), f"{m['participacion_pct']:.1f}%")
            for m in d["resumen_medios"]
        ])

    def _render_ger_rentabilidad(self, d: dict[str, Any]) -> None:
        k = d["kpis"]
        self._pintar_kpis([
            ("Ganancia Bruta", formatear_moneda(k["ganancia_total"]), Paleta.EXITO),
            ("Margen Promedio", f"{k['margen_promedio_pct']:.1f}%", Paleta.PRIMARIO),
            ("SKUs Clase A", f"{k['skus_clase_a']} / {k['skus_activos_vendidos']}", Paleta.INFO),
            ("Aporte Clase A", f"{k['pct_ganancia_clase_a']:.1f}%", Paleta.EXITO),
            ("Categoría Líder", str(k["categoria_lider"]), Paleta.PRIMARIO),
        ])

        sup = ttk.Frame(self.contenedor_ger, style="TFrame")
        sup.pack(fill="x", pady=(0, ESPACIO_SM))

        t_cat = self._tabla(
            sup,
            [
                ("cat", "Categoría", 150),
                ("skus", "SKUs", 55),
                ("unids", "Unid. Netas", 90),
                ("ing", "Ingreso Neto", 125),
                ("gan", "Ganancia", 120),
                ("margen", "Margen %", 85),
                ("p_ing", "% Ingresos", 85),
                ("p_gan", "% Ganancia", 85),
                ("dev", "% Devol.", 75),
            ],
            alto=6,
            titulo="Rentabilidad y Mix por Categoría",
            fill="x",
        )
        t_cat.cargar([
            (
                c["categoria"], c["skus_vendidos"], c["unidades_netas"],
                formatear_moneda(c["ingreso_neto"]), formatear_moneda(c["ganancia_bruta"]),
                f"{c['margen_pct']:.1f}%", f"{c['part_ingresos_pct']:.1f}%",
                f"{c['part_ganancia_pct']:.1f}%", f"{c['tasa_devolucion_pct']:.1f}%",
            )
            for c in d["por_categoria"]
        ])

        t_abc = self._tabla(
            self.contenedor_ger,
            [
                ("sku", "SKU", 85),
                ("prod", "Producto", 220),
                ("cat", "Categoría", 125),
                ("unids", "Unid.", 65),
                ("ing", "Ingreso Neto", 115),
                ("gan", "Ganancia", 115),
                ("margen", "Margen %", 80),
                ("acum", "% Acum.", 75),
                ("abc", "ABC", 55),
                ("cuad", "Cuadrante", 125),
            ],
            alto=8,
            titulo="Matriz ABC de Productos (Pareto 80 / 15 / 5)",
        )
        filas_abc, tags_abc = [], []
        for p in d["matriz_abc"]:
            filas_abc.append((
                p["codigo"], p["nombre"], p["categoria"], p["unidades_netas"],
                formatear_moneda(p["ingreso_neto"]), formatear_moneda(p["ganancia_bruta"]),
                f"{p['margen_pct']:.1f}%", f"{p['acumulado_pct']:.1f}%",
                p["clase_abc"], p["cuadrante"],
            ))
            tag = "ok" if p["clase_abc"] == "A" else "aviso" if p["cuadrante"] == "Revisión" else ""
            tags_abc.append(tag)
        t_abc.cargar(filas_abc, tags_abc)

    def _render_ger_logistica(self, d: dict[str, Any]) -> None:
        k = d["kpis"]
        self._pintar_kpis([
            ("Integridad Precintos", f"{k['tasa_integridad_global_pct']:.1f}%",
             Paleta.EXITO if k["tasa_integridad_global_pct"] >= 90 else Paleta.AVISO),
            ("Tasa de Rechazo", f"{k['tasa_rechazo_global_pct']:.1f}%",
             Paleta.PELIGRO if k["tasa_rechazo_global_pct"] >= 10 else Paleta.AVISO),
            ("Fill Rate Global", f"{k['fill_rate_global_pct']:.1f}%", Paleta.PRIMARIO),
            ("Tránsito Prom.", f"{k['lead_time_promedio_h']:.1f} h", Paleta.INFO),
            ("Tránsito P90", f"{k['lead_time_p90_h']:.1f} h", Paleta.INFO),
            ("Merma Total", formatear_moneda(k["merma_total_economica"]), Paleta.PELIGRO),
        ])

        sup = ttk.Frame(self.contenedor_ger, style="TFrame")
        sup.pack(fill="both", expand=True, pady=(0, ESPACIO_SM))
        t_suc = self._tabla(
            sup,
            [
                ("local", "Sucursal Destino", 175),
                ("desp", "Desp.", 55),
                ("verif", "Verif.", 55),
                ("rech", "Rech.", 55),
                ("integ", "Integridad", 85),
                ("t_rech", "Rechazo %", 85),
                ("fill", "Fill Rate", 80),
                ("lt_p", "Prom (h)", 75),
                ("lt_90", "P90 (h)", 75),
                ("merma", "Merma Total", 115),
                ("alerta", "Estado", 95),
            ],
            alto=6,
            titulo="Eficiencia Logística y Calidad por Sucursal",
        )
        filas_s, tags_s = [], []
        for s in d["por_sucursal"]:
            filas_s.append((
                s["local"], s["bultos_despachados"], s["bultos_verificados"],
                s["bultos_rechazados"], f"{s['tasa_integridad_pct']:.1f}%",
                f"{s['tasa_rechazo_pct']:.1f}%", f"{s['fill_rate_pct']:.1f}%",
                f"{s['lead_time_promedio_h']:.1f}", f"{s['lead_time_p90_h']:.1f}",
                formatear_moneda(s["merma_total_monto"]), s["nivel_alerta"],
            ))
            tag = (
                "alerta" if s["nivel_alerta"] == "Crítico"
                else "aviso" if s["nivel_alerta"] == "Monitorear"
                else "ok"
            )
            tags_s.append(tag)
        t_suc.cargar(filas_s, tags_s)

        t_ev = self._tabla(
            self.contenedor_ger,
            [
                ("mes", "Mes", 90),
                ("eval", "Bultos Evaluados", 120),
                ("rech", "Rechazados", 95),
                ("tasa", "Rechazo %", 95),
                ("lt", "Tránsito Prom (h)", 130),
                ("merma", "Merma Logística ($)", 145),
            ],
            alto=6,
            titulo="Evolución Mensual de Calidad y Tiempos de Entrega",
            fill="x",
        )
        t_ev.cargar([
            (
                m["periodo"], m["bultos_evaluados"], m["bultos_rechazados"],
                f"{m['tasa_rechazo_pct']:.1f}%", f"{m['lead_time_promedio_h']:.1f}",
                formatear_moneda(m["merma_logistica_monto"]),
            )
            for m in d["evolucion_mensual"]
        ], ["alerta" if m["bultos_rechazados"] >= 2 else "" for m in d["evolucion_mensual"]])

    def _render_ger_inventario(self, d: dict[str, Any]) -> None:
        k = d["kpis"]
        self._pintar_kpis([
            ("Capital al Costo", formatear_moneda(k["capital_total_costo"]), Paleta.PRIMARIO),
            ("Capital a Venta", formatear_moneda(k["capital_disponible_venta"]), Paleta.EXITO),
            ("Capital en Merma", formatear_moneda(k["capital_en_merma"]), Paleta.PELIGRO),
            ("SKUs Críticos", str(k["skus_criticos"]), Paleta.PELIGRO if k["skus_criticos"] else Paleta.EXITO),
            ("SKUs Sobrestock", str(k["skus_sobrestock"]), Paleta.AVISO),
            ("Rep. Sugerida", formatear_moneda(k["inversion_reposicion_total"]), Paleta.INFO),
        ])

        t_ubic = self._tabla(
            self.contenedor_ger,
            [
                ("ubic", "Ubicación", 180),
                ("tipo", "Tipo", 65),
                ("unid", "Unid. Disp.", 90),
                ("crit", "Críticos", 75),
                ("sobre", "Sobrestock", 85),
                ("c_disp", "Cap. Disp.", 120),
                ("c_tr", "Cap. Tránsito", 115),
                ("c_mer", "Cap. Merma", 110),
                ("inv", "Rep. Sugerida", 120),
            ],
            alto=5,
            titulo="Capital Inmovilizado y Riesgo por Ubicación",
            fill="x",
            pady=(0, ESPACIO_SM),
        )
        t_ubic.cargar([
            (
                u["ubicacion"], u["tipo"], u["unidades_disponibles"], u["skus_criticos"],
                u["skus_sobrestock"], formatear_moneda(u["capital_disponible_costo"]),
                formatear_moneda(u["capital_transito_costo"]), formatear_moneda(u["capital_merma_costo"]),
                formatear_moneda(u["inversion_reposicion_estimada"]),
            )
            for u in d["por_ubicacion"]
        ], ["alerta" if u["skus_criticos"] >= 3 else "" for u in d["por_ubicacion"]])

        t_det = self._tabla(
            self.contenedor_ger,
            [
                ("ubic", "Ubicación", 155),
                ("sku", "SKU", 80),
                ("prod", "Producto", 200),
                ("disp", "Disp.", 60),
                ("min", "Mín.", 55),
                ("cons", "Cons/Día", 75),
                ("doh", "Cobert (d)", 80),
                ("rot", "Rotación", 75),
                ("cap", "Cap. Costo", 110),
                ("est", "Estado Salud", 130),
            ],
            alto=8,
            titulo="Detalle por SKU y Ubicación (ordenado por prioridad de riesgo)",
        )
        filas_d, tags_d = [], []
        for r in d["detalle"]:
            doh_txt = f"{r['dias_cobertura']:.1f}" if r["dias_cobertura"] is not None else "—"
            filas_d.append((
                r["ubicacion"], r["codigo"], r["nombre"], r["disponible"], r["stock_minimo"],
                f"{r['consumo_diario']:.2f}", doh_txt, f"{r['rotacion_anualizada']:.1f}x",
                formatear_moneda(r["capital_disponible_costo"]), r["estado_salud"],
            ))
            tag = (
                "alerta" if r["estado_salud"] == "Quiebre / Crítico"
                else "aviso" if r["estado_salud"] in ("Atención", "Sobrestock / Lento", "Sin movimiento")
                else "ok"
            )
            tags_d.append(tag)
        t_det.cargar(filas_d, tags_d)

    def _exportar_gerencial_actual(self) -> None:
        prefijos = [
            "reporte_gerencial_sucursales",
            "reporte_gerencial_evolucion",
            "reporte_gerencial_rentabilidad_abc",
            "reporte_gerencial_logistica",
            "reporte_gerencial_inventario",
        ]
        idx = max(0, self.combo_ger.current())
        self._dialogo_exportar(self._ultimo_doc_gerencial, self.combo_ger_fmt, prefijos[idx])

    def _exportar_paquete_gerencial(self) -> None:
        idx_fmt = max(0, self.combo_ger_fmt.current())
        _, ext, _ = FORMATOS_EXPORTACION[idx_fmt]
        if ext == "csv":
            ext = "xlsx"
            filetypes = [("Libro de Excel", "*.xlsx")]
        elif ext == "pdf":
            filetypes = [("Documento PDF", "*.pdf")]
        else:
            filetypes = [("Libro de Excel", "*.xlsx")]

        ruta = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar Paquete Gerencial Completo",
            defaultextension=f".{ext}",
            initialfile=f"paquete_gerencial_completo.{ext}",
            filetypes=filetypes,
        )
        if not ruta:
            return
        desde, hasta, ubic_id, gran = self._filtros_gerenciales()
        try:
            docs = [
                construir_doc_gerencial(
                    self.ctx.servicio_reportes.gerencial_resumen_sucursales(desde, hasta, ubic_id)
                ),
                construir_doc_gerencial(
                    self.ctx.servicio_reportes.gerencial_evolucion_temporal(desde, hasta, ubic_id, gran)
                ),
                construir_doc_gerencial(
                    self.ctx.servicio_reportes.gerencial_rentabilidad_y_abc(desde, hasta, ubic_id)
                ),
                construir_doc_gerencial(
                    self.ctx.servicio_reportes.gerencial_eficiencia_logistica(desde, hasta, ubic_id)
                ),
                construir_doc_gerencial(
                    self.ctx.servicio_reportes.gerencial_salud_inventario(desde, hasta, ubic_id)
                ),
            ]
            generado = self.ctx.servicio_exportacion.exportar_paquete_gerencial(docs, ruta, formato=ext)
        except (ErrorNegocio, OSError) as exc:
            messagebox.showerror("Error al exportar", f"No se pudo generar el paquete:\n{exc}")
            return
        self.ventana.registrar_evento(f"Paquete gerencial exportado: {Path(generado).name}")
        messagebox.showinfo(
            "Paquete gerencial generado",
            f"Los 5 reportes gerenciales se consolidaron correctamente en:\n{generado}",
        )

    # ==================================================================
    # SUB-PESTAÑA 2: INFORMES OPERATIVOS (LOS 5 INFORMES BASE)
    # ==================================================================
    def _construir_operativos(self) -> None:
        barra = tarjeta(self.tab_operativo, fill="x", pady=(0, ESPACIO_MD))

        fila1 = tk.Frame(barra, bg=Paleta.SUPERFICIE, padx=ESPACIO_MD, pady=ESPACIO_SM)
        fila1.pack(fill="x")
        self._etiqueta(fila1, "INFORME OPERATIVO")
        self.combo_op = ttk.Combobox(
            fila1, state="readonly", width=56, font=Tipografia.normal(), values=INFORMES_OPERATIVOS
        )
        self.combo_op.current(0)
        self.combo_op.pack(side="left", padx=(0, ESPACIO_SM))
        self.combo_op.bind("<<ComboboxSelected>>", lambda _: self._generar_operativo())
        ttk.Button(
            fila1, text="Generar informe", command=self._generar_operativo, style="Accion.TButton"
        ).pack(side="left")

        ttk.Button(
            fila1, text="Exportar informe", command=self._exportar_operativo_actual, style="Exito.TButton"
        ).pack(side="right")
        self.combo_op_fmt = ttk.Combobox(
            fila1,
            state="readonly",
            width=13,
            font=Tipografia.normal(),
            values=[f[0] for f in FORMATOS_EXPORTACION],
        )
        self.combo_op_fmt.current(0)
        self.combo_op_fmt.pack(side="right", padx=(0, ESPACIO_XS))

        fila2 = tk.Frame(barra, bg=Paleta.SUPERFICIE, padx=ESPACIO_MD)
        fila2.pack(fill="x", pady=(0, ESPACIO_SM))
        self._etiqueta(fila2, "DESDE")
        self.entrada_desde = ttk.Entry(fila2, width=12, font=Tipografia.normal())
        self.entrada_desde.pack(side="left", padx=(0, ESPACIO_MD))
        self._etiqueta(fila2, "HASTA")
        self.entrada_hasta = ttk.Entry(fila2, width=12, font=Tipografia.normal())
        self.entrada_hasta.pack(side="left", padx=(0, ESPACIO_MD))
        self._etiqueta(fila2, "UBICACIÓN")
        self.combo_op_ubicacion = ttk.Combobox(fila2, state="readonly", width=32, font=Tipografia.normal())
        self.combo_op_ubicacion.pack(side="left", padx=(0, ESPACIO_SM))
        self.combo_op_ubicacion.bind("<<ComboboxSelected>>", lambda _: self._generar_operativo())
        ttk.Button(fila2, text="Quitar filtros", command=self._quitar_filtros_op).pack(side="left")

        fila3 = tk.Frame(barra, bg=Paleta.SUPERFICIE, padx=ESPACIO_MD)
        fila3.pack(fill="x", pady=(0, ESPACIO_SM))
        tk.Label(
            fila3,
            text="Fechas AAAA-MM-DD (vacío = sin límite). Período: informes 1, 2, 4 y 5. "
                 "Ubicación: informes 1 a 4.",
            bg=Paleta.SUPERFICIE,
            fg=Paleta.TEXTO_SUAVE,
            font=Tipografia.normal(Tipografia.PEQUENO),
        ).pack(side="left")

        pie = tarjeta(self.tab_operativo, side="bottom", fill="x", pady=(ESPACIO_MD, 0))
        tk.Frame(pie, bg=Paleta.PRIMARIO, height=3).pack(fill="x")
        self.lbl_resumen_op = tk.Label(
            pie,
            text="",
            bg=Paleta.SUPERFICIE,
            fg=Paleta.PRIMARIO,
            font=Tipografia.negrita(Tipografia.SUBTITULO),
            anchor="w",
            justify="left",
            padx=ESPACIO_MD,
            pady=ESPACIO_SM,
        )
        self.lbl_resumen_op.pack(fill="x")

        self.contenedor_op = ttk.Frame(self.tab_operativo, style="TFrame")
        self.contenedor_op.pack(fill="both", expand=True)

    def _filtros_op(self) -> tuple[str | None, str | None, int | None]:
        desde = self.entrada_desde.get().strip() or None
        hasta = self.entrada_hasta.get().strip() or None
        ubicacion_id = self._ubicaciones_todas.get(self.combo_op_ubicacion.get())
        return desde, hasta, ubicacion_id

    def _quitar_filtros_op(self) -> None:
        self.entrada_desde.delete(0, "end")
        self.entrada_hasta.delete(0, "end")
        self.combo_op_ubicacion.set(TODAS_LAS_UBICACIONES)
        self._generar_operativo()

    def _generar_operativo(self, avisar: bool = True) -> None:
        op = self.combo_op.current()
        for widget in self.contenedor_op.winfo_children():
            widget.destroy()

        desde, hasta, ubic_id = self._filtros_op()
        filtros_dict = {
            "desde": desde or "Sin límite",
            "hasta": hasta or "Sin límite",
            "ubicacion": self.combo_op_ubicacion.get() or TODAS_LAS_UBICACIONES,
        }
        informes = [
            self._informe_1,
            self._informe_2,
            self._informe_3,
            self._informe_4,
            self._informe_5,
        ]
        try:
            datos = informes[op](desde, hasta, ubic_id)
            self._ultimo_doc_operativo = construir_doc_operativo(op + 1, datos, filtros_dict)
        except ErrorNegocio as exc:
            self._ultimo_doc_operativo = None
            self.lbl_resumen_op.config(text=f"No se pudo generar el informe: {exc}")
            if avisar:
                messagebox.showwarning("Revise los filtros", str(exc))

    def _exportar_operativo_actual(self) -> None:
        prefijos = [
            "informe_operativo_1_ventas",
            "informe_operativo_2_ranking",
            "informe_operativo_3_existencias",
            "informe_operativo_4_rechazos",
            "informe_operativo_5_transito_valorizacion",
        ]
        idx = max(0, self.combo_op.current())
        self._dialogo_exportar(self._ultimo_doc_operativo, self.combo_op_fmt, prefijos[idx])

    def _informe_1(self, desde, hasta, ubicacion_id):
        rep = self.ctx.servicio_reportes.ventas_e_ingresos(desde, hasta, ubicacion_id)
        tabla = self._tabla(
            self.contenedor_op,
            [
                ("local", "Local", 200),
                ("medio", "Medio de pago", 170),
                ("operaciones", "Ventas", 80, "e"),
                ("cobrado", "Cobrado ($)", 150, "e"),
                ("devuelto", "Devuelto ($)", 150, "e"),
                ("neto", "Ingreso neto ($)", 160, "e"),
            ],
            alto=14,
            titulo="Ingresos por local y medio de pago",
        )
        filas = rep["por_local_y_medio"]
        tabla.cargar(
            [
                (
                    f["local"], f["medio"], f["operaciones"], formatear_moneda(f["cobrado"]),
                    formatear_moneda(f["devuelto"]), formatear_moneda(f["neto"]),
                )
                for f in filas
            ],
            ["aviso" if f["devuelto"] else "" for f in filas],
        )
        self.lbl_resumen_op.config(
            text=f"COBRADO: {formatear_moneda(rep['total_ingresos'])}  |  DEVUELTO: "
                 f"{formatear_moneda(rep['total_devoluciones'])}  |  INGRESO NETO: "
                 f"{formatear_moneda(rep['ingreso_neto'])}  |  VENTAS: {rep['total_operaciones']}"
        )
        return rep

    def _informe_2(self, desde, hasta, ubicacion_id):
        ranking = self.ctx.servicio_reportes.productos_mas_vendidos_y_margen(
            desde, hasta, ubicacion_id, top_n=25
        )
        tabla = self._tabla(
            self.contenedor_op,
            [
                ("sku", "SKU", 90),
                ("producto", "Producto", 250),
                ("vendidas", "Vendidas", 90, "e"),
                ("devueltas", "Devueltas", 95, "e"),
                ("netas", "Netas", 80, "e"),
                ("facturado", "Total facturado ($)", 150, "e"),
                ("ganancia", "Ganancia estimada ($)", 160, "e"),
                ("margen", "Margen (%)", 110, "e"),
            ],
            alto=14,
        )
        tabla.cargar(
            [
                (
                    r["codigo"], r["nombre"], r["unidades_brutas"], r["unidades_devueltas"],
                    r["unidades_vendidas"], formatear_moneda(r["total_facturado"]),
                    formatear_moneda(r["ganancia_estimada"]), f"{r['margen_porcentaje']}%",
                )
                for r in ranking
            ],
            ["alerta" if r["ganancia_estimada"] < 0 else "" for r in ranking],
        )
        ganancia = round(sum(r["ganancia_estimada"] for r in ranking), 2)
        self.lbl_resumen_op.config(
            text=f"Productos en el ranking: {len(ranking)}  |  Ganancia estimada total: "
                 f"{formatear_moneda(ganancia)}"
        )
        return ranking

    def _informe_3(self, desde, hasta, ubicacion_id):
        existencias = self.ctx.servicio_reportes.existencias_y_stock_critico(ubicacion_id=ubicacion_id)
        tabla = self._tabla(
            self.contenedor_op,
            [
                ("ubicacion", "Ubicación", 190),
                ("sku", "SKU", 90),
                ("producto", "Producto", 230),
                ("disponible", "Disponible", 100, "e"),
                ("transito", "En tránsito", 100, "e"),
                ("minimo", "Mínimo en la ubicación", 170, "e"),
                ("estado", "Estado", 110),
            ],
            alto=14,
        )
        cant_criticos = sum(1 for c in existencias if c["es_critico"])
        tabla.cargar(
            [
                (
                    c["ubicacion"], c["codigo"], c["nombre"], c["disponible"], c["en_transito"],
                    c["stock_minimo"], "CRÍTICO" if c["es_critico"] else "Normal",
                )
                for c in existencias
            ],
            ["alerta" if c["es_critico"] else "" for c in existencias],
        )
        self.lbl_resumen_op.config(
            text=f"Productos monitoreados: {len(existencias)}  |  Críticos: {cant_criticos}  "
                 "(en el CD el mínimo es mayor: abastece a todos los locales)"
        )
        return existencias

    def _informe_4(self, desde, hasta, ubicacion_id):
        rep = self.ctx.servicio_reportes.bultos_rechazados_y_mermas(desde, hasta, ubicacion_id)
        tabla = self._tabla(
            self.contenedor_op,
            [
                ("bulto", "Bulto", 110),
                ("remito", "Remito", 140),
                ("precinto", "Precinto", 120),
                ("destino", "Destino", 170),
                ("producto", "Producto mermado", 210),
                ("cantidad", "Cantidad", 90, "e"),
                ("perdida", "Pérdida al costo ($)", 150, "e"),
                ("motivo", "Motivo del rechazo", 230),
            ],
            alto=14,
        )
        tabla.cargar(
            [
                (
                    d["bulto_codigo"], d["remito"], d["precinto"], d["destino"], d["producto"],
                    d["cantidad"], formatear_moneda(d["perdida_estimada"]), d["motivo"],
                )
                for d in rep["detalles"]
            ],
            ["alerta"] * len(rep["detalles"]),
        )
        self.lbl_resumen_op.config(
            text=f"BULTOS RECHAZADOS: {rep['total_bultos_rechazados']}  |  UNIDADES PERDIDAS: "
                 f"{rep['total_unidades_merma']}  |  IMPACTO ECONÓMICO: "
                 f"{formatear_moneda(rep['total_perdida_economica'])}"
        )
        return rep

    def _informe_5(self, desde, hasta, ubicacion_id):
        rep = self.ctx.servicio_reportes.transito_y_valorizacion_inventario(desde, hasta)

        izquierda = ttk.Frame(self.contenedor_op, style="TFrame")
        izquierda.pack(side="left", fill="both", expand=True, padx=(0, ESPACIO_SM))
        derecha = ttk.Frame(self.contenedor_op, style="TFrame")
        derecha.pack(side="left", fill="both")

        valorizacion = self._tabla(
            izquierda,
            [
                ("balde", "Balde de inventario", 190),
                ("criterio", "Criterio de valorización", 270),
                ("unidades", "Unidades", 100, "e"),
                ("monto", "Monto valorizado ($)", 170, "e"),
            ],
            alto=5,
            titulo="Valorización actual del inventario",
            fill="x",
        )
        valorizacion.cargar([
            (
                "DISPONIBLE", "Al costo histórico de compra", rep["total_unidades_disponibles"],
                formatear_moneda(rep["valor_disponible_al_costo"]),
            ),
            (
                "DISPONIBLE", "Al precio de venta en mostrador", rep["total_unidades_disponibles"],
                formatear_moneda(rep["valor_disponible_a_la_venta"]),
            ),
            (
                "RESERVADO (CD)", "Al costo (empaquetado, sin despachar)", rep["total_unidades_reservadas"],
                formatear_moneda(rep["valor_reservado_al_costo"]),
            ),
            (
                "EN TRÁNSITO", "Al costo (viajando o esperando el remito)", rep["total_unidades_en_transito"],
                formatear_moneda(rep["valor_en_transito_al_costo"]),
            ),
            (
                "RECHAZADO (MERMA)", "Al costo (precinto roto o devolución dañada)",
                rep["total_unidades_rechazadas"], formatear_moneda(rep["valor_mermas_rechazadas"]),
            ),
        ])

        movimientos = self._tabla(
            izquierda,
            [
                ("tipo", "Movimiento", 340),
                ("cantidad", "Movimientos", 110, "e"),
                ("unidades", "Unidades", 100, "e"),
                ("valor", "Valor al costo ($)", 170, "e"),
            ],
            alto=8,
            titulo="Movimientos del inventario en el período",
            fill="both",
            expand=True,
            pady=(ESPACIO_SM, 0),
        )
        movimientos.cargar([
            (m["descripcion"], m["cantidad"], m["unidades"], formatear_moneda(m["valor_costo"]))
            for m in rep["movimientos"]
        ])

        transito = self._tabla(
            derecha,
            [
                ("local", "Local destino", 190),
                ("remitos", "Remitos", 80, "e"),
                ("horas", "Promedio (h)", 110, "e"),
            ],
            alto=13,
            titulo="Tránsito CD → local",
        )
        transito.cargar([
            (t["local"], t["remitos"], t["promedio_horas"]) for t in rep["transito_por_local"]
        ])

        self.lbl_resumen_op.config(
            text=f"TIEMPO PROMEDIO DE TRÁNSITO CD → LOCALES: {rep['tiempo_promedio_transito_horas']} "
                 f"HORAS ({rep['remitos_computados']} remitos verificados)  |  MOVIMIENTOS: "
                 f"{sum(m['cantidad'] for m in rep['movimientos'])}"
        )
        return rep

    def refrescar(self) -> None:
        self._cargar_ubicaciones()
        self._generar_gerencial(avisar=False)
        self._generar_operativo(avisar=False)
