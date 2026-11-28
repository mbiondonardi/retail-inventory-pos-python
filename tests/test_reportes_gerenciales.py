"""
test_reportes_gerenciales.py
============================
Pruebas analíticas de los 5 Reportes Gerenciales multi-sucursal:
    1. Resumen Ejecutivo y Benchmarking de Sucursales.
    2. Evolución Temporal y Tendencias (Mensual / Trimestral).
    3. Rentabilidad, Mix por Categoría y Matriz ABC (Pareto).
    4. Eficiencia Logística, Nivel de Servicio (Fill Rate) y Calidad.
    5. Salud de Inventario, Rotación, Cobertura (DOH) y Riesgo de Quiebre.
"""

import pytest

from app.dominio.excepciones import ValidacionError


def test_gerencial_1_benchmarking_sucursales_y_comparativa(contexto_portafolio):
    ctx, resumen = contexto_portafolio
    rep = ctx.servicio_reportes.gerencial_resumen_sucursales()

    assert rep["clave"] == "gerencial_sucursales"
    assert len(rep["sucursales"]) == 5
    assert rep["kpis"]["sucursales_activas"] == 5
    assert rep["kpis"]["operaciones_totales"] >= 400
    assert rep["kpis"]["ingreso_neto_total"] > 0
    assert rep["kpis"]["ganancia_bruta_total"] > 0
    assert 0 < rep["kpis"]["margen_global_pct"] < 100
    assert rep["kpis"]["variacion_red_pct"] is not None
    assert len(rep["hallazgos"]) >= 2

    # La suma por sucursal coincide exactamente con el consolidado de red
    suma_neto = round(sum(s["ingreso_neto"] for s in rep["sucursales"]), 2)
    assert suma_neto == rep["kpis"]["ingreso_neto_total"]
    suma_part = sum(s["participacion_ingresos_pct"] for s in rep["sucursales"])
    assert 99.5 <= suma_part <= 100.5

    # Ordenado de mayor a menor ingreso neto
    ingresos = [s["ingreso_neto"] for s in rep["sucursales"]]
    assert ingresos == sorted(ingresos, reverse=True)

    # Comparativa explícita Q3 vs período anterior (Q2)
    q3 = ctx.servicio_reportes.gerencial_resumen_sucursales(desde="2026-07-01", hasta="2026-09-30")
    assert q3["kpis"]["variacion_red_pct"] is not None
    assert "vs. período previo" in q3["filtros"]["etiqueta_comparativa"]

    # Filtro por sucursal específica
    loc1 = resumen["locales"][0]
    solo_loc1 = ctx.servicio_reportes.gerencial_resumen_sucursales(local_id=loc1.id)
    assert len(solo_loc1["sucursales"]) == 1
    assert solo_loc1["sucursales"][0]["local"] == loc1.nombre

    # Período vacío sin fallar
    vacio = ctx.servicio_reportes.gerencial_resumen_sucursales(desde="2099-01-01", hasta="2099-03-31")
    assert vacio["kpis"]["operaciones_totales"] == 0
    assert vacio["kpis"]["ingreso_neto_total"] == 0.0


def test_gerencial_2_evolucion_mensual_y_trimestral(contexto_portafolio):
    ctx, _ = contexto_portafolio

    mensual = ctx.servicio_reportes.gerencial_evolucion_temporal(granularidad="MENSUAL")
    assert len(mensual["serie"]) == 9
    assert [s["periodo"] for s in mensual["serie"]] == [f"2026-{m:02d}" for m in range(1, 10)]
    assert mensual["serie"][0]["variacion_ingresos_pct"] is None
    assert all(s["variacion_ingresos_pct"] is not None for s in mensual["serie"][1:])
    assert mensual["serie"][-1]["ingreso_acumulado"] == mensual["kpis"]["ingreso_neto_total"]
    assert len(mensual["resumen_medios"]) == 4
    assert 99.5 <= sum(m["participacion_pct"] for m in mensual["resumen_medios"]) <= 100.5

    trimestral = ctx.servicio_reportes.gerencial_evolucion_temporal(granularidad="TRIMESTRAL")
    assert [s["periodo"] for s in trimestral["serie"]] == ["2026-Q1", "2026-Q2", "2026-Q3"]
    assert trimestral["kpis"]["ingreso_neto_total"] == mensual["kpis"]["ingreso_neto_total"]
    assert trimestral["kpis"]["tendencia_general_pct"] > 0

    with pytest.raises(ValidacionError, match="granularidad"):
        ctx.servicio_reportes.gerencial_evolucion_temporal(granularidad="SEMANAL")


def test_gerencial_3_rentabilidad_categorias_y_abc(contexto_portafolio):
    ctx, _ = contexto_portafolio
    rep = ctx.servicio_reportes.gerencial_rentabilidad_y_abc()

    assert len(rep["por_categoria"]) == 6
    assert len(rep["por_proveedor"]) == 6
    assert len(rep["matriz_abc"]) == 24
    assert rep["kpis"]["skus_clase_a"] >= 1
    assert rep["kpis"]["pct_ganancia_clase_a"] >= 70.0

    clases = {p["clase_abc"] for p in rep["matriz_abc"]}
    assert {"A", "B", "C"} <= clases

    # Porcentaje acumulado monótono creciente hasta ~100%
    acums = [p["acumulado_pct"] for p in rep["matriz_abc"]]
    assert acums == sorted(acums)
    assert acums[-1] >= 99.5

    # Todos los cuadrantes son válidos
    validos = {"Estrella", "Alto tráfico", "Nicho rentable", "Revisión"}
    assert all(p["cuadrante"] in validos for p in rep["matriz_abc"])


def test_gerencial_4_eficiencia_logistica_y_fill_rate(contexto_portafolio):
    ctx, resumen = contexto_portafolio
    rep = ctx.servicio_reportes.gerencial_eficiencia_logistica()

    assert len(rep["por_sucursal"]) == 5
    k = rep["kpis"]
    assert k["bultos_evaluados"] > 0
    assert k["bultos_rechazados"] >= 5
    assert round(k["tasa_integridad_global_pct"] + k["tasa_rechazo_global_pct"], 1) == 100.0
    assert 0 < k["fill_rate_global_pct"] <= 100.0
    assert k["lead_time_promedio_h"] > 0
    assert k["lead_time_p90_h"] >= k["lead_time_promedio_h"]
    assert k["merma_total_economica"] > 0
    assert len(rep["evolucion_mensual"]) >= 6

    for s in rep["por_sucursal"]:
        assert round(s["tasa_integridad_pct"] + s["tasa_rechazo_pct"], 1) == 100.0
        assert s["lead_time_min_h"] <= s["lead_time_promedio_h"] <= s["lead_time_max_h"]
        assert s["lead_time_min_h"] <= s["lead_time_p90_h"] <= s["lead_time_max_h"]

    # Filtrado por sucursal Villa Allende (la de mayor incidencia logística en el seed)
    villa = next(loc for loc in resumen["locales"] if loc.codigo == "LOC05")
    rep_v = ctx.servicio_reportes.gerencial_eficiencia_logistica(local_id=villa.id)
    assert len(rep_v["por_sucursal"]) == 1
    assert rep_v["por_sucursal"][0]["bultos_rechazados"] >= 3


def test_gerencial_5_salud_inventario_rotacion_y_quiebre(contexto_portafolio):
    ctx, resumen = contexto_portafolio
    rep = ctx.servicio_reportes.gerencial_salud_inventario()

    k = rep["kpis"]
    assert k["capital_total_costo"] > 0
    assert k["capital_disponible_venta"] > k["capital_disponible_costo"]
    assert k["capital_en_merma"] > 0
    assert k["skus_criticos"] > 0
    assert k["inversion_reposicion_total"] > 0
    assert len(rep["por_ubicacion"]) == 6  # 1 CD + 5 sucursales
    assert len(rep["detalle"]) > 0

    estados_presentes = {r["estado_salud"] for r in rep["detalle"]}
    assert "Quiebre / Crítico" in estados_presentes

    # Filtro por CD
    rep_cd = ctx.servicio_reportes.gerencial_salud_inventario(ubicacion_id=resumen["cd"].id)
    assert len(rep_cd["por_ubicacion"]) == 1
    assert rep_cd["por_ubicacion"][0]["tipo"] == "CD"


def test_gerenciales_validan_fechas_invalidas(contexto_portafolio):
    ctx, _ = contexto_portafolio
    with pytest.raises(ValidacionError, match="AAAA-MM-DD"):
        ctx.servicio_reportes.gerencial_resumen_sucursales(desde="01/01/2026")
    with pytest.raises(ValidacionError, match="posterior"):
        ctx.servicio_reportes.gerencial_eficiencia_logistica(desde="2026-09-01", hasta="2026-01-01")
