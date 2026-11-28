"""
test_datos_portafolio.py
========================
Pruebas de integridad, volumen e idempotencia del seed histórico enriquecido
de 9 meses / 3 trimestres (`cargar_datos_portafolio`).
"""

from app.datos_portafolio import cargar_datos_portafolio


def test_seed_portafolio_maestros_completos(contexto_portafolio):
    ctx, resumen = contexto_portafolio

    assert resumen["cd"] is not None
    assert len(resumen["locales"]) == 5
    assert len(resumen["categorias"]) == 6
    assert len(resumen["proveedores"]) == 6
    assert len(resumen["productos"]) == 24

    # Todas las categorías y todos los proveedores tienen productos activos asociados
    cat_ids_usadas = {p.categoria_id for p in resumen["productos"]}
    prov_ids_usados = {p.proveedor_id for p in resumen["productos"]}
    assert cat_ids_usadas == {c.id for c in resumen["categorias"]}
    assert prov_ids_usados == {pr.id for pr in resumen["proveedores"]}


def test_seed_portafolio_horizonte_9_meses_y_volumen(contexto_portafolio):
    ctx, resumen = contexto_portafolio
    metricas = resumen["metricas_carga"]

    assert metricas["ventas"] >= 400
    assert metricas["devoluciones"] >= 10
    assert metricas["ordenes_compra"] >= 20
    assert metricas["ordenes_reposicion"] >= 40
    assert metricas["bultos"] >= 50
    assert metricas["bultos_rechazados"] >= 5

    meses = [
        r["m"]
        for r in ctx.conexion.fetch_all(
            "SELECT DISTINCT substr(fecha, 1, 7) AS m FROM ventas ORDER BY m"
        )
    ]
    assert meses == [f"2026-{m:02d}" for m in range(1, 10)]

    # Todas las sucursales tienen ventas registradas
    locales_con_ventas = {
        r["local_id"]
        for r in ctx.conexion.fetch_all("SELECT DISTINCT local_id FROM ventas")
    }
    assert locales_con_ventas == {loc.id for loc in resumen["locales"]}

    # Los 4 medios de pago están representados
    medios = {
        r["tipo_medio_pago"]
        for r in ctx.conexion.fetch_all("SELECT DISTINCT tipo_medio_pago FROM pagos_venta")
    }
    assert medios == {"EFECTIVO", "TARJETA_DEBITO", "TARJETA_CREDITO", "TRANSFERENCIA_QR"}


def test_seed_portafolio_cuatro_baldes_activos(contexto_portafolio):
    ctx, _ = contexto_portafolio
    fila = ctx.conexion.fetch_one(
        "SELECT SUM(disponible) AS d, SUM(reservado) AS r, "
        "SUM(en_transito) AS t, SUM(rechazado) AS m FROM existencias"
    )
    assert fila["d"] > 0
    assert fila["r"] > 0
    assert fila["t"] > 0
    assert fila["m"] > 0


def test_seed_portafolio_es_idempotente(contexto_portafolio):
    ctx, _ = contexto_portafolio
    ventas_antes = ctx.conexion.fetch_one("SELECT COUNT(*) AS c FROM ventas")["c"]
    cargar_datos_portafolio(ctx, guardar_comprobantes_recientes=False)
    ventas_despues = ctx.conexion.fetch_one("SELECT COUNT(*) AS c FROM ventas")["c"]
    assert ventas_despues == ventas_antes
