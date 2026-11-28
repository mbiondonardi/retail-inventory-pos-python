"""
servicio_reportes.py
====================
Módulo unificado de analítica de negocio, dividido en dos niveles:

A) INFORMES OPERATIVOS (los 5 listados detallados base):
    1. Ventas e ingresos por período, local y medio de pago.
    2. Productos más vendidos y margen de ganancia-pérdida estimado.
    3. Existencias actuales y productos en stock mínimo (alertas críticas).
    4. Bultos rechazados o mermas por rotura de precinto logístico.
    5. Tiempo promedio de tránsito CD-locales y movimientos/valorización del inventario.

B) REPORTES GERENCIALES (5 tableros analíticos para toma de decisiones multi-sucursal):
    1. Resumen Ejecutivo y Benchmarking de Sucursales (con comparativa vs. período anterior).
    2. Evolución Temporal y Tendencias (serie Mensual / Trimestral y mix de medios de pago).
    3. Rentabilidad, Mix por Categoría/Proveedor y Matriz ABC (Pareto 80/20).
    4. Eficiencia Logística, Nivel de Servicio (Fill Rate), Lead Time (P90) y Calidad.
    5. Salud de Inventario, Rotación, Cobertura (DOH) y Riesgo de Quiebre/Sobrestock.

Los filtros de fecha reciben 'AAAA-MM-DD' (o un date/datetime) y son inclusivos: `hasta`
abarca el día completo.
"""

from datetime import date, datetime, timedelta
import math
from statistics import median
from typing import Any

from app.config import FACTOR_REPOSICION
from app.dominio.excepciones import ValidacionError
from app.dominio.stock import TipoMovimiento, esta_en_stock_minimo
from app.persistencia.conexion import DatabaseSingleton
from app.persistencia.dao_ubicacion import UbicacionDAO
from app.utilidades import formatear_moneda, texto_a_fecha

Fecha = date | datetime | str | None

# Estados de venta que cuentan como venta efectiva (cobrada, con o sin devoluciones).
ESTADOS_VENTA_EFECTIVA = "('COBRADA', 'DEVUELTA_PARCIAL', 'DEVUELTA_TOTAL')"

# Cómo se lee cada tipo de movimiento de stock en el reporte 5 (clave: el texto guardado).
DESCRIPCION_MOVIMIENTO = {
    TipoMovimiento.COMPRA.value: "Compra recibida en el CD",
    TipoMovimiento.RESERVA.value: "Reserva al armar un bulto (CD)",
    TipoMovimiento.ANULACION_BULTO.value: "Bulto anulado (vuelve a disponible en el CD)",
    TipoMovimiento.DESPACHO.value: "Despacho (sale del CD / entra en tránsito al local)",
    TipoMovimiento.INGRESO_VERIFICADO.value: "Ingreso a disponible (remito y bulto verificados)",
    TipoMovimiento.RECHAZO_LOGISTICO.value: "Rechazo logístico (precinto roto, a merma)",
    TipoMovimiento.VENTA.value: "Venta en local",
    TipoMovimiento.DEVOLUCION.value: "Devolución apta (vuelve a disponible)",
    TipoMovimiento.DEVOLUCION_MERMA.value: "Devolución dañada (a merma)",
    TipoMovimiento.AJUSTE_INVENTARIO.value: "Ajuste por conteo físico",
}


def _condiciones_periodo(columna: str, desde: Fecha, hasta: Fecha) -> tuple[list[str], list[Any]]:
    """Arma las condiciones SQL de un rango de fechas sobre `columna` (texto ISO)."""
    condiciones, params = [], []
    if desde:
        condiciones.append(f"{columna} >= ?")
        params.append(str(desde)[:10] + " 00:00:00")
    if hasta:
        condiciones.append(f"{columna} <= ?")
        params.append(str(hasta)[:10] + " 23:59:59")
    return condiciones, params


def _validar_periodo(desde: Fecha, hasta: Fecha) -> None:
    """Una fecha mal escrita no puede filtrar en silencio: se avisa con un mensaje claro."""
    for nombre, valor in (("desde", desde), ("hasta", hasta)):
        if valor and not isinstance(valor, (date, datetime)):
            try:
                datetime.strptime(str(valor)[:10], "%Y-%m-%d")
            except ValueError:
                raise ValidacionError(
                    f"La fecha '{nombre}' debe tener el formato AAAA-MM-DD (por ejemplo, 2026-10-31)."
                ) from None
    if desde and hasta and str(desde)[:10] > str(hasta)[:10]:
        raise ValidacionError("La fecha 'desde' no puede ser posterior a la fecha 'hasta'.")


class ServicioReportes:
    """Generación de reportes analíticos y gerenciales."""

    def __init__(self, conexion: DatabaseSingleton | None = None):
        self.conexion = conexion or DatabaseSingleton()
        self.ubicacion_dao = UbicacionDAO(self.conexion)

    # -----------------------------------------------------------------------
    # REPORTE 1: Ventas e ingresos por período, local y medio de pago
    # -----------------------------------------------------------------------
    def ventas_e_ingresos(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        local_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Consolida lo cobrado y lo devuelto, por local y por medio de pago.

            - Cobrado: lo que pagaron los clientes en las ventas del período (incluye recargos).
            - Devuelto: lo reintegrado por notas de crédito emitidas en el período, imputado
              al medio de pago de la venta original (así se devolvió la plata).
            - Neto: cobrado - devuelto. Es el ingreso real del período.
        """
        _validar_periodo(desde, hasta)

        # 1. Cobrado por local y medio de pago (ventas del período)
        condiciones = [f"v.estado IN {ESTADOS_VENTA_EFECTIVA}"]
        params: list[Any] = []
        if local_id:
            condiciones.append("v.local_id = ?")
            params.append(local_id)
        cond_fecha, params_fecha = _condiciones_periodo("v.fecha", desde, hasta)
        condiciones += cond_fecha
        params += params_fecha
        sql_cobrado = f"""
        SELECT u.id AS local_id, u.nombre AS local_nombre, p.tipo_medio_pago AS medio,
               COUNT(DISTINCT v.id) AS operaciones,
               SUM(p.recargo) AS recargo,
               SUM(p.monto_total) AS cobrado
        FROM ventas v
        JOIN pagos_venta p ON p.venta_id = v.id
        JOIN ubicaciones u ON u.id = v.local_id
        WHERE {" AND ".join(condiciones)}
        GROUP BY u.id, p.tipo_medio_pago
        """
        filas_cobrado = self.conexion.fetch_all(sql_cobrado, params)

        # 2. Devuelto por local y medio de pago (notas de crédito del período)
        condiciones = []
        params = []
        if local_id:
            condiciones.append("d.local_id = ?")
            params.append(local_id)
        cond_fecha, params_fecha = _condiciones_periodo("d.fecha", desde, hasta)
        condiciones += cond_fecha
        params += params_fecha
        where_dev = (" WHERE " + " AND ".join(condiciones)) if condiciones else ""
        sql_devuelto = f"""
        SELECT d.local_id, u.nombre AS local_nombre,
               (SELECT p.tipo_medio_pago FROM pagos_venta p
                 WHERE p.venta_id = d.venta_id ORDER BY p.id LIMIT 1) AS medio,
               COUNT(d.id) AS notas,
               SUM(dd.importe + d.recargo_reintegrado) AS devuelto
        FROM devoluciones d
        JOIN ubicaciones u ON u.id = d.local_id
        JOIN (SELECT devolucion_id, SUM(cantidad * precio_unitario) AS importe
                FROM detalles_devolucion GROUP BY devolucion_id) dd ON dd.devolucion_id = d.id
        {where_dev}
        GROUP BY d.local_id, medio
        """
        filas_devuelto = self.conexion.fetch_all(sql_devuelto, params)

        # 3. Se combinan las dos consultas en una fila por (local, medio de pago)
        combinado: dict[tuple[int, str], dict[str, Any]] = {}

        def fila_de(local_id_: int, local_nombre: str, medio: str) -> dict[str, Any]:
            return combinado.setdefault((local_id_, medio), {
                "local": local_nombre, "medio": medio, "operaciones": 0,
                "cobrado": 0.0, "recargos": 0.0, "devuelto": 0.0, "notas_credito": 0,
            })

        for f in filas_cobrado:
            fila = fila_de(f["local_id"], f["local_nombre"], f["medio"])
            fila["operaciones"] = int(f["operaciones"])
            fila["cobrado"] = round(float(f["cobrado"] or 0), 2)
            fila["recargos"] = round(float(f["recargo"] or 0), 2)
        for f in filas_devuelto:
            fila = fila_de(f["local_id"], f["local_nombre"], f["medio"] or "SIN DATO")
            fila["devuelto"] = round(float(f["devuelto"] or 0), 2)
            fila["notas_credito"] = int(f["notas"])
        filas = sorted(combinado.values(), key=lambda x: (x["local"], x["medio"]))
        for fila in filas:
            fila["neto"] = round(fila["cobrado"] - fila["devuelto"], 2)

        # 4. Totales y agrupaciones por medio y por local
        def agrupar(clave: str) -> list[dict[str, Any]]:
            grupos: dict[str, dict[str, Any]] = {}
            for fila in filas:
                g = grupos.setdefault(fila[clave], {clave: fila[clave], "operaciones": 0,
                                                    "cobrado": 0.0, "devuelto": 0.0})
                g["operaciones"] += fila["operaciones"]
                g["cobrado"] += fila["cobrado"]
                g["devuelto"] += fila["devuelto"]
            resultado = []
            for g in grupos.values():
                g["cobrado"] = round(g["cobrado"], 2)
                g["devuelto"] = round(g["devuelto"], 2)
                g["neto"] = round(g["cobrado"] - g["devuelto"], 2)
                g["total"] = g["cobrado"]          # nombre histórico del campo
                resultado.append(g)
            return sorted(resultado, key=lambda g: g["cobrado"], reverse=True)

        por_medio = agrupar("medio")
        por_local = agrupar("local")
        for g in por_local:
            g["ventas"] = g["operaciones"]         # nombre histórico del campo

        total_cobrado = round(sum(f["cobrado"] for f in filas), 2)
        total_devuelto = round(sum(f["devuelto"] for f in filas), 2)
        return {
            "desde": str(desde)[:10] if desde else None,
            "hasta": str(hasta)[:10] if hasta else None,
            "local_id": local_id,
            "total_operaciones": sum(f["operaciones"] for f in filas),
            "total_ingresos": total_cobrado,
            "total_recargos": round(sum(f["recargos"] for f in filas), 2),
            "total_devoluciones": total_devuelto,
            "ingreso_neto": round(total_cobrado - total_devuelto, 2),
            "por_medio_pago": por_medio,
            "por_local": por_local,
            "por_local_y_medio": filas,
        }

    # -----------------------------------------------------------------------
    # REPORTE 2: Productos más vendidos y margen de ganancia-pérdida estimado
    # -----------------------------------------------------------------------
    def productos_mas_vendidos_y_margen(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        local_id: int | None = None,
        top_n: int = 10,
    ) -> list[dict[str, Any]]:
        """
        Calcula el ranking de productos vendidos, comparando
        el ingreso neto obtenido contra el costo histórico de adquisición (CMV)
        para estimar la ganancia bruta y el margen porcentual de cada producto.
        """
        _validar_periodo(desde, hasta)
        condiciones = [f"v.estado IN {ESTADOS_VENTA_EFECTIVA}"]
        params: list[Any] = []
        if local_id:
            condiciones.append("v.local_id = ?")
            params.append(local_id)
        cond_fecha, params_fecha = _condiciones_periodo("v.fecha", desde, hasta)
        condiciones += cond_fecha
        params += params_fecha

        where_clause = " WHERE " + " AND ".join(condiciones)

        sql = f"""
        SELECT p.codigo as producto_codigo,
               p.nombre as producto_nombre,
               c.nombre as categoria_nombre,
               SUM(dv.cantidad) as unidades_brutas,
               SUM(dv.cantidad_devuelta) as unidades_devueltas,
               SUM(dv.cantidad - dv.cantidad_devuelta) as unidades_netas,
               SUM((dv.cantidad - dv.cantidad_devuelta) * dv.precio_unitario) as total_facturado,
               SUM((dv.cantidad - dv.cantidad_devuelta) * dv.costo_unitario) as costo_total
        FROM detalles_venta dv
        JOIN ventas v ON dv.venta_id = v.id
        JOIN productos p ON dv.producto_id = p.id
        JOIN categorias c ON p.categoria_id = c.id
        {where_clause}
        GROUP BY p.id
        HAVING unidades_brutas > 0
        ORDER BY unidades_netas DESC, total_facturado DESC, unidades_brutas DESC
        LIMIT ?
        """
        params.append(top_n)

        filas = self.conexion.fetch_all(sql, params)
        resultado = []
        for f in filas:
            facturado = round(float(f["total_facturado"]), 2)
            costo = round(float(f["costo_total"]), 2)
            ganancia = round(facturado - costo, 2)
            margen_pct = round((ganancia / facturado * 100), 2) if facturado > 0 else 0.0

            resultado.append(
                {
                    "codigo": f["producto_codigo"],
                    "nombre": f["producto_nombre"],
                    "categoria": f["categoria_nombre"],
                    # Netas = vendidas - devueltas. Un producto devuelto en su totalidad
                    # sigue figurando (con 0 netas) para que la devolución quede a la vista.
                    "unidades_vendidas": int(f["unidades_netas"]),
                    "unidades_brutas": int(f["unidades_brutas"]),
                    "unidades_devueltas": int(f["unidades_devueltas"]),
                    "total_facturado": facturado,
                    "costo_total": costo,
                    "ganancia_estimada": ganancia,
                    "margen_porcentaje": margen_pct,
                }
            )
        return resultado

    # -----------------------------------------------------------------------
    # REPORTE 3: Existencias actuales y productos en stock mínimo
    # -----------------------------------------------------------------------
    def existencias_y_stock_critico(
        self, ubicacion_id: int | None = None, solo_criticos: bool = False
    ) -> list[dict[str, Any]]:
        """
        Monitorea el inventario identificando productos en su stock mínimo o por debajo.

        El mínimo depende de la ubicación (polimorfismo de `Ubicacion.stock_minimo_para`):
        en un local es el `stock_minimo` del producto y en el CD, que abastece a todos los
        locales, es mayor. Es la misma regla que usan las sugerencias de compra, así un
        producto que el reporte marca crítico en el CD es uno que Compras sugiere comprar.
        Un mínimo de 0 no es crítico (igual que en `esta_en_stock_minimo`).
        """
        # Se cruzan TODAS las ubicaciones con TODOS los productos (CROSS JOIN) y recién después
        # se busca la existencia (LEFT JOIN), igual que las alertas del Inicio: un producto que
        # nunca llegó a un local no tiene fila en `existencias`, pero tiene 0 disponibles y,
        # si su mínimo es mayor que 0, está crítico.
        sql = """
        SELECT u.id as ubicacion_id,
               u.nombre as ubicacion_nombre,
               u.tipo as ubicacion_tipo,
               p.codigo as producto_codigo,
               p.nombre as producto_nombre,
               COALESCE(e.disponible, 0) as disponible,
               COALESCE(e.reservado, 0) as reservado,
               COALESCE(e.en_transito, 0) as en_transito,
               COALESCE(e.rechazado, 0) as rechazado,
               COALESCE(e.disponible + e.reservado + e.en_transito + e.rechazado, 0) as total_fisico,
               p.stock_minimo,
               e.id IS NOT NULL as tiene_existencia
        FROM ubicaciones u
        CROSS JOIN productos p
        LEFT JOIN existencias e ON e.ubicacion_id = u.id AND e.producto_id = p.id
        WHERE p.activo = 1 AND u.activo = 1
        """
        params = []
        if ubicacion_id:
            sql += " AND u.id = ?"
            params.append(ubicacion_id)

        ubicaciones = {u.id: u for u in self.ubicacion_dao.listar(solo_activos=True)}
        resultado = []
        for f in self.conexion.fetch_all(sql, params):
            ubicacion = ubicaciones.get(f["ubicacion_id"])
            minimo_producto = int(f["stock_minimo"])
            minimo = ubicacion.stock_minimo_para(minimo_producto) if ubicacion else minimo_producto
            disp = int(f["disponible"])
            es_critico = esta_en_stock_minimo(disp, minimo)
            if solo_criticos and not es_critico:
                continue
            # Un producto que nunca pasó por la ubicación sólo se lista si está crítico; si no,
            # el reporte se llenaría de renglones en cero sin información.
            if not f["tiene_existencia"] and not es_critico:
                continue
            resultado.append(
                {
                    "ubicacion": f["ubicacion_nombre"],
                    "tipo_ubicacion": f["ubicacion_tipo"],
                    "codigo": f["producto_codigo"],
                    "nombre": f["producto_nombre"],
                    "disponible": disp,
                    "reservado": int(f["reservado"]),
                    "en_transito": int(f["en_transito"]),
                    "rechazado": int(f["rechazado"]),
                    "total_fisico": int(f["total_fisico"]),
                    "stock_minimo": minimo,
                    "es_critico": es_critico,
                    "diferencia_minimo": disp - minimo,
                }
            )
        # Primero los locales, dentro de cada ubicación los críticos arriba, y por nombre.
        resultado.sort(key=lambda r: (r["tipo_ubicacion"] != "LOCAL", r["ubicacion"],
                                      not r["es_critico"], r["nombre"]))
        return resultado

    # -----------------------------------------------------------------------
    # REPORTE 4: Bultos rechazados o mermas por rotura de precinto logístico
    # -----------------------------------------------------------------------
    def bultos_rechazados_y_mermas(
        self, desde: Fecha = None, hasta: Fecha = None, local_id: int | None = None
    ) -> dict[str, Any]:
        """
        Auditoría de seguridad y pérdidas:
            - Detalla todos los bultos cuyo precinto llegó violado (en el período y local
              destino indicados, si se filtra).
            - Cuantifica las unidades rechazadas y la pérdida económica estimada (al costo).
        """
        _validar_periodo(desde, hasta)
        condiciones = ["b.estado = 'RECHAZADO'"]
        params: list[Any] = []
        if local_id:
            condiciones.append("b.destino_id = ?")
            params.append(local_id)
        cond_fecha, params_fecha = _condiciones_periodo("h.fecha", desde, hasta)
        condiciones += cond_fecha
        params += params_fecha

        sql = f"""
        SELECT b.id as bulto_id,
               b.codigo as bulto_codigo,
               b.numero_precinto,
               r.numero as remito_numero,
               orig.nombre as origen_nombre,
               dest.nombre as destino_nombre,
               p.codigo as prod_codigo,
               p.nombre as prod_nombre,
               ib.cantidad,
               -- Costo del momento del rechazo (el que quedó grabado en el movimiento de stock);
               -- el costo actual del producto pudo haber cambiado desde entonces.
               COALESCE((SELECT m.costo_unitario FROM movimientos_stock m
                          WHERE m.tipo = 'RECHAZO_LOGISTICO'
                            AND m.ubicacion_id = b.destino_id
                            AND m.producto_id = ib.producto_id
                            AND m.referencia LIKE '%Bulto ' || b.codigo || ' %'
                          ORDER BY m.id DESC LIMIT 1), p.precio_costo) as precio_costo,
               h.fecha as fecha_rechazo,
               h.motivo as motivo_rechazo
        FROM bultos b
        JOIN ubicaciones orig ON b.origen_id = orig.id
        JOIN ubicaciones dest ON b.destino_id = dest.id
        LEFT JOIN remitos r ON b.remito_id = r.id
        JOIN items_bulto ib ON b.id = ib.bulto_id
        JOIN productos p ON ib.producto_id = p.id
        JOIN historico_estados_bulto h ON b.id = h.bulto_id AND h.estado_nuevo = 'RECHAZADO'
        WHERE {" AND ".join(condiciones)}
        ORDER BY h.fecha DESC
        """
        filas = self.conexion.fetch_all(sql, params)

        total_unidades_perdidas = 0
        total_perdida_economica = 0.0
        detalles_rechazos = []
        bultos_unicos = set()

        for f in filas:
            cant = int(f["cantidad"])
            costo = float(f["precio_costo"])
            perdida = round(cant * costo, 2)
            total_unidades_perdidas += cant
            total_perdida_economica += perdida
            bultos_unicos.add(f["bulto_id"])

            detalles_rechazos.append(
                {
                    "bulto_codigo": f["bulto_codigo"],
                    "precinto": f["numero_precinto"],
                    "remito": f["remito_numero"] or "S/R",
                    "origen": f["origen_nombre"],
                    "destino": f["destino_nombre"],
                    "producto": f"{f['prod_codigo']} - {f['prod_nombre']}",
                    "cantidad": cant,
                    "costo_unitario": costo,
                    "perdida_estimada": perdida,
                    "fecha": f["fecha_rechazo"],
                    "motivo": f["motivo_rechazo"],
                }
            )

        return {
            "total_bultos_rechazados": len(bultos_unicos),
            "total_unidades_merma": total_unidades_perdidas,
            "total_perdida_economica": round(total_perdida_economica, 2),
            "detalles": detalles_rechazos,
        }

    # -----------------------------------------------------------------------
    # REPORTE 5: Tiempo promedio de tránsito y movimientos/valorización del inventario
    # -----------------------------------------------------------------------
    def transito_y_valorizacion_inventario(
        self, desde: Fecha = None, hasta: Fecha = None
    ) -> dict[str, Any]:
        """
        Combina:
            a) Tiempo promedio entre el despacho del CD y la verificación del remito en el
               local, en total y por local (remitos recibidos en el período).
            b) Movimientos del inventario del período, agrupados por tipo: cantidad de
               movimientos, unidades movidas y su valor al costo.
            c) Valorización actual del stock según sus baldes (al costo y a la venta).
        """
        _validar_periodo(desde, hasta)

        # 1. Tiempos de tránsito de los remitos ya recibidos
        cond_fecha, params = _condiciones_periodo("r.fecha_recepcion", desde, hasta)
        sql_remitos = """
        SELECT r.fecha_despacho, r.fecha_recepcion, u.nombre AS local_nombre
        FROM remitos r
        JOIN ubicaciones u ON u.id = r.destino_id
        WHERE r.fecha_despacho IS NOT NULL AND r.fecha_recepcion IS NOT NULL
        """
        if cond_fecha:
            sql_remitos += " AND " + " AND ".join(cond_fecha)
        tiempos_horas: list[float] = []
        por_local: dict[str, list[float]] = {}
        for f in self.conexion.fetch_all(sql_remitos, params):
            f_desp = texto_a_fecha(f["fecha_despacho"])
            f_rec = texto_a_fecha(f["fecha_recepcion"])
            if f_desp and f_rec:
                horas = max(0.0, (f_rec - f_desp).total_seconds()) / 3600.0
                tiempos_horas.append(horas)
                por_local.setdefault(f["local_nombre"], []).append(horas)

        promedio_horas = (
            round(sum(tiempos_horas) / len(tiempos_horas), 2) if tiempos_horas else 0.0
        )
        transito_por_local = [
            {"local": nombre, "remitos": len(horas), "promedio_horas": round(sum(horas) / len(horas), 2)}
            for nombre, horas in sorted(por_local.items())
        ]

        # 2. Movimientos del inventario por tipo. Las unidades de un movimiento son las que
        #    cambian de balde (ej.: una reserva pasa 10 de disponible a reservado = 10 unidades).
        #    Un despacho graba DOS movimientos con las mismas unidades: la salida del reservado
        #    del CD y la entrada al tránsito del local. Se cuenta sólo la salida del CD; si no,
        #    las unidades y el valor despachados aparecerían duplicados.
        cond_fecha, params = _condiciones_periodo("m.fecha", desde, hasta)
        cond_fecha.append(
            f"NOT (m.tipo = '{TipoMovimiento.DESPACHO.value}' AND m.delta_en_transito <> 0)"
        )
        sql_movimientos = """
        SELECT m.tipo,
               COUNT(*) AS cantidad,
               SUM(MAX(ABS(m.delta_disponible), ABS(m.delta_reservado),
                       ABS(m.delta_en_transito), ABS(m.delta_rechazado))) AS unidades,
               SUM(MAX(ABS(m.delta_disponible), ABS(m.delta_reservado),
                       ABS(m.delta_en_transito), ABS(m.delta_rechazado)) * m.costo_unitario) AS valor
        FROM movimientos_stock m
        """
        if cond_fecha:
            sql_movimientos += " WHERE " + " AND ".join(cond_fecha)
        sql_movimientos += " GROUP BY m.tipo"
        orden_tipos = list(DESCRIPCION_MOVIMIENTO)
        movimientos = sorted(
            (
                {
                    "tipo": f["tipo"],
                    "descripcion": DESCRIPCION_MOVIMIENTO.get(f["tipo"], f["tipo"]),
                    "cantidad": int(f["cantidad"]),
                    "unidades": int(f["unidades"] or 0),
                    "valor_costo": round(float(f["valor"] or 0.0), 2),
                }
                for f in self.conexion.fetch_all(sql_movimientos, params)
            ),
            key=lambda m: orden_tipos.index(m["tipo"]) if m["tipo"] in orden_tipos else len(orden_tipos),
        )

        # 3. Valorización actual del inventario por balde
        sql_valorizacion = """
        SELECT SUM(e.disponible * p.precio_costo) as val_disp_costo,
               SUM(e.disponible * p.precio_venta) as val_disp_venta,
               SUM(e.reservado * p.precio_costo) as val_res_costo,
               SUM(e.en_transito * p.precio_costo) as val_trans_costo,
               SUM(e.rechazado * p.precio_costo) as val_rech_costo,
               SUM(e.reservado) as unids_reservadas,
               SUM(e.disponible) as unids_disponibles,
               SUM(e.en_transito) as unids_en_transito,
               SUM(e.rechazado) as unids_rechazadas
        FROM existencias e
        JOIN productos p ON e.producto_id = p.id
        """
        fila_val = self.conexion.fetch_one(sql_valorizacion)

        return {
            "tiempo_promedio_transito_horas": promedio_horas,
            "remitos_computados": len(tiempos_horas),
            "transito_por_local": transito_por_local,
            "movimientos": movimientos,
            "valor_disponible_al_costo": round(float(fila_val["val_disp_costo"] or 0.0), 2),
            "valor_disponible_a_la_venta": round(float(fila_val["val_disp_venta"] or 0.0), 2),
            "valor_reservado_al_costo": round(float(fila_val["val_res_costo"] or 0.0), 2),
            "valor_en_transito_al_costo": round(float(fila_val["val_trans_costo"] or 0.0), 2),
            "valor_mermas_rechazadas": round(float(fila_val["val_rech_costo"] or 0.0), 2),
            "total_unidades_disponibles": int(fila_val["unids_disponibles"] or 0),
            "total_unidades_reservadas": int(fila_val["unids_reservadas"] or 0),
            "total_unidades_en_transito": int(fila_val["unids_en_transito"] or 0),
            "total_unidades_rechazadas": int(fila_val["unids_rechazadas"] or 0),
        }

    # =======================================================================
    # SECCIÓN B: REPORTES GERENCIALES (TOMA DE DECISIONES MULTI-SUCURSAL)
    # =======================================================================

    @staticmethod
    def _a_date(valor: Fecha) -> date | None:
        if valor is None or valor == "":
            return None
        if isinstance(valor, datetime):
            return valor.date()
        if isinstance(valor, date):
            return valor
        return datetime.strptime(str(valor)[:10], "%Y-%m-%d").date()

    @staticmethod
    def _clave_trimestre(fecha_iso: str) -> str:
        anio = fecha_iso[:4]
        mes = int(fecha_iso[5:7])
        trimestre = (mes - 1) // 3 + 1
        return f"{anio}-Q{trimestre}"

    @staticmethod
    def _percentil(valores: list[float], p: float) -> float:
        if not valores:
            return 0.0
        ordenados = sorted(valores)
        if len(ordenados) == 1:
            return round(ordenados[0], 2)
        pos = (len(ordenados) - 1) * p
        bajo = int(math.floor(pos))
        alto = int(math.ceil(pos))
        if bajo == alto:
            return round(ordenados[bajo], 2)
        frac = pos - bajo
        return round(ordenados[bajo] * (1 - frac) + ordenados[alto] * frac, 2)

    def _rango_efectivo_ventas(
        self, desde: Fecha, hasta: Fecha, local_id: int | None = None
    ) -> tuple[date | None, date | None]:
        """Resuelve el rango [desde, hasta] inferido desde las ventas si falta alguno."""
        d_ini = self._a_date(desde)
        d_fin = self._a_date(hasta)
        if d_ini and d_fin:
            return d_ini, d_fin

        cond = [f"estado IN {ESTADOS_VENTA_EFECTIVA}"]
        params: list[Any] = []
        if local_id:
            cond.append("local_id = ?")
            params.append(local_id)
        fila = self.conexion.fetch_one(
            f"SELECT MIN(substr(fecha, 1, 10)) AS min_f, MAX(substr(fecha, 1, 10)) AS max_f "
            f"FROM ventas WHERE {' AND '.join(cond)}",
            params,
        )
        min_bd = self._a_date(fila["min_f"]) if fila and fila["min_f"] else None
        max_bd = self._a_date(fila["max_f"]) if fila and fila["max_f"] else None
        return d_ini or min_bd, d_fin or max_bd

    def _nombre_ubicacion_filtro(self, ubicacion_id: int | None) -> str:
        if not ubicacion_id:
            return "Toda la red"
        u = self.ubicacion_dao.obtener_por_id(ubicacion_id)
        return u.nombre if u else f"Ubicación #{ubicacion_id}"

    # -----------------------------------------------------------------------
    # REPORTE GERENCIAL 1: Resumen Ejecutivo y Benchmarking de Sucursales
    # -----------------------------------------------------------------------
    def gerencial_resumen_sucursales(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        local_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Consolida el desempeño comercial y de rentabilidad de cada sucursal y de la red
        completa, incorporando la variación porcentual frente al período comparable anterior.
        """
        _validar_periodo(desde, hasta)
        d_ini, d_fin = self._rango_efectivo_ventas(desde, hasta, local_id)

        def _metricas_por_local(f_desde: Fecha, f_hasta: Fecha) -> dict[int, dict[str, Any]]:
            # 1. Ventas, unidades, facturación bruta y CMV por local
            cond = [f"v.estado IN {ESTADOS_VENTA_EFECTIVA}"]
            params: list[Any] = []
            if local_id:
                cond.append("v.local_id = ?")
                params.append(local_id)
            cf, pf = _condiciones_periodo("v.fecha", f_desde, f_hasta)
            cond += cf
            params += pf

            sql_v = f"""
            SELECT u.id AS local_id,
                   u.codigo AS local_codigo,
                   u.nombre AS local_nombre,
                   COUNT(DISTINCT v.id) AS operaciones,
                   COALESCE(SUM(dv.cantidad), 0) AS unidades_brutas,
                   COALESCE(SUM(dv.cantidad - dv.cantidad_devuelta), 0) AS unidades_netas,
                   COALESCE(SUM(dv.cantidad * dv.precio_unitario), 0.0) AS venta_productos_bruta,
                   COALESCE(SUM((dv.cantidad - dv.cantidad_devuelta) * dv.costo_unitario), 0.0) AS cmv
            FROM ventas v
            JOIN ubicaciones u ON u.id = v.local_id
            JOIN detalles_venta dv ON dv.venta_id = v.id
            WHERE {' AND '.join(cond)}
            GROUP BY u.id
            """
            res: dict[int, dict[str, Any]] = {}
            for f in self.conexion.fetch_all(sql_v, params):
                res[int(f["local_id"])] = {
                    "local_id": int(f["local_id"]),
                    "codigo": f["local_codigo"],
                    "local": f["local_nombre"],
                    "operaciones": int(f["operaciones"]),
                    "unidades_brutas": int(f["unidades_brutas"]),
                    "unidades_netas": int(f["unidades_netas"]),
                    "facturacion_bruta": 0.0,
                    "recargos": 0.0,
                    "devoluciones": 0.0,
                    "notas_credito": 0,
                    "costo_total": round(float(f["cmv"]), 2),
                }

            # 2. Cobrado total (incluye recargos de tarjeta)
            sql_p = f"""
            SELECT v.local_id,
                   COALESCE(SUM(p.monto_total), 0.0) AS cobrado,
                   COALESCE(SUM(p.recargo), 0.0) AS recargos
            FROM ventas v
            JOIN pagos_venta p ON p.venta_id = v.id
            WHERE {' AND '.join(cond)}
            GROUP BY v.local_id
            """
            for f in self.conexion.fetch_all(sql_p, params):
                lid = int(f["local_id"])
                if lid in res:
                    res[lid]["facturacion_bruta"] = round(float(f["cobrado"]), 2)
                    res[lid]["recargos"] = round(float(f["recargos"]), 2)

            # 3. Devoluciones del período
            cond_d: list[str] = []
            params_d: list[Any] = []
            if local_id:
                cond_d.append("d.local_id = ?")
                params_d.append(local_id)
            cfd, pfd = _condiciones_periodo("d.fecha", f_desde, f_hasta)
            cond_d += cfd
            params_d += pfd
            where_d = (" WHERE " + " AND ".join(cond_d)) if cond_d else ""
            sql_d = f"""
            SELECT d.local_id,
                   u.codigo AS local_codigo,
                   u.nombre AS local_nombre,
                   COUNT(d.id) AS notas,
                   COALESCE(SUM(dd.importe + d.recargo_reintegrado), 0.0) AS devuelto
            FROM devoluciones d
            JOIN ubicaciones u ON u.id = d.local_id
            JOIN (SELECT devolucion_id, SUM(cantidad * precio_unitario) AS importe
                    FROM detalles_devolucion GROUP BY devolucion_id) dd ON dd.devolucion_id = d.id
            {where_d}
            GROUP BY d.local_id
            """
            for f in self.conexion.fetch_all(sql_d, params_d):
                lid = int(f["local_id"])
                if lid not in res:
                    res[lid] = {
                        "local_id": lid,
                        "codigo": f["local_codigo"],
                        "local": f["local_nombre"],
                        "operaciones": 0,
                        "unidades_brutas": 0,
                        "unidades_netas": 0,
                        "facturacion_bruta": 0.0,
                        "recargos": 0.0,
                        "devoluciones": 0.0,
                        "notas_credito": 0,
                        "costo_total": 0.0,
                    }
                res[lid]["devoluciones"] = round(float(f["devuelto"]), 2)
                res[lid]["notas_credito"] = int(f["notas"])

            for m in res.values():
                m["ingreso_neto"] = round(m["facturacion_bruta"] - m["devoluciones"], 2)
            return res

        actuales = _metricas_por_local(desde, hasta)

        # Ventana de comparación para medir crecimiento/caída
        etiqueta_comparativa = "Sin período comparable"
        comparacion_actual: dict[int, float] = {}
        comparacion_previa: dict[int, float] = {}
        if d_ini and d_fin:
            if desde or hasta:
                duracion = max(1, (d_fin - d_ini).days + 1)
                prev_fin = d_ini - timedelta(days=1)
                prev_ini = prev_fin - timedelta(days=duracion - 1)
                previos = _metricas_por_local(prev_ini, prev_fin)
                comparacion_actual = {k: v["ingreso_neto"] for k, v in actuales.items()}
                comparacion_previa = {k: v["ingreso_neto"] for k, v in previos.items()}
                etiqueta_comparativa = f"vs. período previo ({prev_ini} a {prev_fin})"
            elif (d_fin - d_ini).days >= 2:
                mitad_dias = (d_fin - d_ini).days // 2
                corte = d_ini + timedelta(days=mitad_dias)
                primera = _metricas_por_local(d_ini, corte)
                segunda = _metricas_por_local(corte + timedelta(days=1), d_fin)
                comparacion_previa = {k: v["ingreso_neto"] for k, v in primera.items()}
                comparacion_actual = {k: v["ingreso_neto"] for k, v in segunda.items()}
                etiqueta_comparativa = (
                    f"2ª mitad ({corte + timedelta(days=1)} a {d_fin}) vs. "
                    f"1ª mitad ({d_ini} a {corte})"
                )

        # Incluir todos los locales activos (o el filtrado) aunque no tengan ventas en el período
        locales_activos = [
            u for u in self.ubicacion_dao.listar(solo_activos=True)
            if not u.es_centro_distribucion and (local_id is None or u.id == local_id)
        ]
        for loc in locales_activos:
            if loc.id not in actuales:
                actuales[loc.id] = {
                    "local_id": loc.id,
                    "codigo": loc.codigo,
                    "local": loc.nombre,
                    "operaciones": 0,
                    "unidades_brutas": 0,
                    "unidades_netas": 0,
                    "facturacion_bruta": 0.0,
                    "recargos": 0.0,
                    "devoluciones": 0.0,
                    "notas_credito": 0,
                    "costo_total": 0.0,
                    "ingreso_neto": 0.0,
                }

        ingreso_neto_total = round(sum(m["ingreso_neto"] for m in actuales.values()), 2)
        facturacion_bruta_total = round(sum(m["facturacion_bruta"] for m in actuales.values()), 2)
        devoluciones_total = round(sum(m["devoluciones"] for m in actuales.values()), 2)
        costo_total_red = round(sum(m["costo_total"] for m in actuales.values()), 2)
        ganancia_bruta_total = round(ingreso_neto_total - costo_total_red, 2)
        ops_totales = sum(m["operaciones"] for m in actuales.values())

        sucursales: list[dict[str, Any]] = []
        for lid, m in actuales.items():
            ganancia = round(m["ingreso_neto"] - m["costo_total"], 2)
            margen_pct = round(ganancia / m["ingreso_neto"] * 100, 1) if m["ingreso_neto"] > 0 else 0.0
            ticket_prom = round(m["ingreso_neto"] / m["operaciones"], 2) if m["operaciones"] > 0 else 0.0
            unid_ticket = round(m["unidades_netas"] / m["operaciones"], 2) if m["operaciones"] > 0 else 0.0
            tasa_dev = (
                round(m["devoluciones"] / m["facturacion_bruta"] * 100, 2)
                if m["facturacion_bruta"] > 0 else 0.0
            )
            part_pct = (
                round(m["ingreso_neto"] / ingreso_neto_total * 100, 1)
                if ingreso_neto_total > 0 else 0.0
            )

            base_prev = comparacion_previa.get(lid, 0.0)
            base_act = comparacion_actual.get(lid, m["ingreso_neto"])
            variacion_pct = (
                round((base_act - base_prev) / base_prev * 100, 1)
                if base_prev > 0 else None
            )

            if m["operaciones"] == 0:
                estado = "Sin ventas"
            elif tasa_dev >= 6.0 or (variacion_pct is not None and variacion_pct <= -5.0):
                estado = "Atención"
            elif variacion_pct is not None and variacion_pct >= 12.0:
                estado = "En crecimiento"
            else:
                estado = "Estable"

            sucursales.append({
                "local_id": lid,
                "codigo": m["codigo"],
                "local": m["local"],
                "operaciones": m["operaciones"],
                "unidades_netas": m["unidades_netas"],
                "facturacion_bruta": m["facturacion_bruta"],
                "devoluciones": m["devoluciones"],
                "ingreso_neto": m["ingreso_neto"],
                "costo_total": m["costo_total"],
                "ganancia_bruta": ganancia,
                "margen_pct": margen_pct,
                "ticket_promedio": ticket_prom,
                "unidades_por_ticket": unid_ticket,
                "tasa_devolucion_pct": tasa_dev,
                "participacion_ingresos_pct": part_pct,
                "ingreso_periodo_anterior": round(base_prev, 2),
                "variacion_pct": variacion_pct,
                "estado": estado,
            })

        sucursales.sort(key=lambda s: s["ingreso_neto"], reverse=True)
        if sucursales and sucursales[0]["operaciones"] > 0 and sucursales[0]["estado"] != "Atención":
            sucursales[0]["estado"] = "Líder"

        total_prev_red = sum(comparacion_previa.values())
        total_act_red = sum(comparacion_actual.values())
        variacion_red_pct = (
            round((total_act_red - total_prev_red) / total_prev_red * 100, 1)
            if total_prev_red > 0 else None
        )
        margen_global_pct = (
            round(ganancia_bruta_total / ingreso_neto_total * 100, 1)
            if ingreso_neto_total > 0 else 0.0
        )
        ticket_promedio_red = round(ingreso_neto_total / ops_totales, 2) if ops_totales > 0 else 0.0
        tasa_dev_global = (
            round(devoluciones_total / facturacion_bruta_total * 100, 2)
            if facturacion_bruta_total > 0 else 0.0
        )

        # Hallazgos ejecutivos automáticos
        hallazgos: list[str] = []
        con_ventas = [s for s in sucursales if s["operaciones"] > 0]
        if con_ventas:
            lider = con_ventas[0]
            hallazgos.append(
                f"Líder comercial: {lider['local']} concentra el {lider['participacion_ingresos_pct']}% "
                f"del ingreso neto ({formatear_moneda(lider['ingreso_neto'])}) con {lider['operaciones']} operaciones."
            )
            mejor_margen = max(con_ventas, key=lambda s: s["margen_pct"])
            mejor_ticket = max(con_ventas, key=lambda s: s["ticket_promedio"])
            hallazgos.append(
                f"Mayor rentabilidad: {mejor_margen['local']} ({mejor_margen['margen_pct']}% margen bruto). "
                f"Mayor ticket promedio: {mejor_ticket['local']} ({formatear_moneda(mejor_ticket['ticket_promedio'])})."
            )
            con_var = [s for s in con_ventas if s["variacion_pct"] is not None]
            if con_var:
                mayor_crec = max(con_var, key=lambda s: s["variacion_pct"])
                menor_crec = min(con_var, key=lambda s: s["variacion_pct"])
                hallazgos.append(
                    f"Dinámica ({etiqueta_comparativa}): mayor impulso en {mayor_crec['local']} "
                    f"({mayor_crec['variacion_pct']:+.1f}%) y menor desempeño en {menor_crec['local']} "
                    f"({menor_crec['variacion_pct']:+.1f}%)."
                )
            mayor_dev = max(con_ventas, key=lambda s: s["tasa_devolucion_pct"])
            if mayor_dev["tasa_devolucion_pct"] > 0:
                hallazgos.append(
                    f"Foco en devoluciones: {mayor_dev['local']} registra la tasa más alta "
                    f"({mayor_dev['tasa_devolucion_pct']}% sobre facturación bruta; red: {tasa_dev_global}%)."
                )
        else:
            hallazgos.append("No se registraron ventas efectivas en el período y filtro seleccionados.")

        return {
            "clave": "gerencial_sucursales",
            "titulo": "Resumen Ejecutivo y Benchmarking de Sucursales",
            "subtitulo": f"Comparativa comercial y de rentabilidad · {etiqueta_comparativa}",
            "filtros": {
                "desde": str(d_ini) if d_ini else None,
                "hasta": str(d_fin) if d_fin else None,
                "ubicacion": self._nombre_ubicacion_filtro(local_id),
                "etiqueta_comparativa": etiqueta_comparativa,
            },
            "kpis": {
                "ingreso_neto_total": ingreso_neto_total,
                "facturacion_bruta_total": facturacion_bruta_total,
                "devoluciones_total": devoluciones_total,
                "ganancia_bruta_total": ganancia_bruta_total,
                "margen_global_pct": margen_global_pct,
                "ticket_promedio_red": ticket_promedio_red,
                "tasa_devolucion_global_pct": tasa_dev_global,
                "variacion_red_pct": variacion_red_pct,
                "operaciones_totales": ops_totales,
                "sucursales_activas": len(con_ventas),
            },
            "sucursales": sucursales,
            "hallazgos": hallazgos,
        }

    # -----------------------------------------------------------------------
    # REPORTE GERENCIAL 2: Evolución Temporal y Tendencias (Mensual / Trimestral)
    # -----------------------------------------------------------------------
    def gerencial_evolucion_temporal(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        local_id: int | None = None,
        granularidad: str = "MENSUAL",
    ) -> dict[str, Any]:
        """
        Analiza la evolución temporal de ventas, CMV, ganancia bruta, margen, ticket promedio,
        variación inter-período (MoM o QoQ) y mix de medios de pago.
        """
        _validar_periodo(desde, hasta)
        gran = (granularidad or "MENSUAL").strip().upper()
        if gran not in ("MENSUAL", "TRIMESTRAL"):
            raise ValidacionError("La granularidad debe ser 'MENSUAL' o 'TRIMESTRAL'.")

        def clave_periodo(fecha_iso: str) -> str:
            return fecha_iso[:7] if gran == "MENSUAL" else self._clave_trimestre(fecha_iso)

        # 1. Ventas + detalles por fecha
        cond = [f"v.estado IN {ESTADOS_VENTA_EFECTIVA}"]
        params: list[Any] = []
        if local_id:
            cond.append("v.local_id = ?")
            params.append(local_id)
        cf, pf = _condiciones_periodo("v.fecha", desde, hasta)
        cond += cf
        params += pf

        sql_ventas = f"""
        SELECT v.id AS venta_id,
               substr(v.fecha, 1, 10) AS fecha_dia,
               SUM(dv.cantidad - dv.cantidad_devuelta) AS unidades_netas,
               SUM((dv.cantidad - dv.cantidad_devuelta) * dv.costo_unitario) AS cmv
        FROM ventas v
        JOIN detalles_venta dv ON dv.venta_id = v.id
        WHERE {' AND '.join(cond)}
        GROUP BY v.id
        """
        periodos: dict[str, dict[str, Any]] = {}

        def _obtener_p(clave: str) -> dict[str, Any]:
            return periodos.setdefault(clave, {
                "periodo": clave,
                "operaciones": 0,
                "unidades_netas": 0,
                "ingreso_bruto": 0.0,
                "recargos": 0.0,
                "devoluciones": 0.0,
                "costo_total": 0.0,
            })

        for f in self.conexion.fetch_all(sql_ventas, params):
            p = _obtener_p(clave_periodo(f["fecha_dia"]))
            p["operaciones"] += 1
            p["unidades_netas"] += int(f["unidades_netas"] or 0)
            p["costo_total"] += float(f["cmv"] or 0.0)

        # 2. Pagos y mix de medios por período
        sql_pagos = f"""
        SELECT substr(v.fecha, 1, 10) AS fecha_dia,
               p.tipo_medio_pago AS medio,
               COUNT(DISTINCT v.id) AS operaciones,
               SUM(p.monto_total) AS monto,
               SUM(p.recargo) AS recargo
        FROM ventas v
        JOIN pagos_venta p ON p.venta_id = v.id
        WHERE {' AND '.join(cond)}
        GROUP BY fecha_dia, p.tipo_medio_pago
        """
        medios_por_periodo: dict[tuple[str, str], dict[str, Any]] = {}
        resumen_medios_map: dict[str, dict[str, Any]] = {}

        for f in self.conexion.fetch_all(sql_pagos, params):
            clave = clave_periodo(f["fecha_dia"])
            p = _obtener_p(clave)
            monto = float(f["monto"] or 0.0)
            recargo = float(f["recargo"] or 0.0)
            ops = int(f["operaciones"] or 0)
            p["ingreso_bruto"] += monto
            p["recargos"] += recargo

            mp = medios_por_periodo.setdefault((clave, f["medio"]), {
                "periodo": clave, "medio": f["medio"], "operaciones": 0,
                "monto_total": 0.0, "recargos": 0.0,
            })
            mp["operaciones"] += ops
            mp["monto_total"] += monto
            mp["recargos"] += recargo

            rm = resumen_medios_map.setdefault(f["medio"], {
                "medio": f["medio"], "operaciones": 0, "monto_total": 0.0, "recargos": 0.0,
            })
            rm["operaciones"] += ops
            rm["monto_total"] += monto
            rm["recargos"] += recargo

        # 3. Devoluciones por período
        cond_d: list[str] = []
        params_d: list[Any] = []
        if local_id:
            cond_d.append("d.local_id = ?")
            params_d.append(local_id)
        cfd, pfd = _condiciones_periodo("d.fecha", desde, hasta)
        cond_d += cfd
        params_d += pfd
        where_d = (" WHERE " + " AND ".join(cond_d)) if cond_d else ""
        sql_dev = f"""
        SELECT substr(d.fecha, 1, 10) AS fecha_dia,
               SUM(dd.importe + d.recargo_reintegrado) AS devuelto
        FROM devoluciones d
        JOIN (SELECT devolucion_id, SUM(cantidad * precio_unitario) AS importe
                FROM detalles_devolucion GROUP BY devolucion_id) dd ON dd.devolucion_id = d.id
        {where_d}
        GROUP BY fecha_dia
        """
        for f in self.conexion.fetch_all(sql_dev, params_d):
            p = _obtener_p(clave_periodo(f["fecha_dia"]))
            p["devoluciones"] += float(f["devuelto"] or 0.0)

        # Construir serie ordenada con variación inter-período y acumulado
        serie: list[dict[str, Any]] = []
        acumulado = 0.0
        anterior_neto: float | None = None
        for clave in sorted(periodos.keys()):
            p = periodos[clave]
            bruto = round(p["ingreso_bruto"], 2)
            dev = round(p["devoluciones"], 2)
            neto = round(bruto - dev, 2)
            costo = round(p["costo_total"], 2)
            ganancia = round(neto - costo, 2)
            margen = round(ganancia / neto * 100, 1) if neto > 0 else 0.0
            ticket = round(neto / p["operaciones"], 2) if p["operaciones"] > 0 else 0.0
            var_pct = (
                round((neto - anterior_neto) / anterior_neto * 100, 1)
                if anterior_neto is not None and anterior_neto > 0 else None
            )
            acumulado = round(acumulado + neto, 2)
            anterior_neto = neto
            serie.append({
                "periodo": clave,
                "operaciones": p["operaciones"],
                "unidades_netas": p["unidades_netas"],
                "ingreso_bruto": bruto,
                "devoluciones": dev,
                "ingreso_neto": neto,
                "costo_total": costo,
                "ganancia_bruta": ganancia,
                "margen_pct": margen,
                "ticket_promedio": ticket,
                "recargos": round(p["recargos"], 2),
                "variacion_ingresos_pct": var_pct,
                "ingreso_acumulado": acumulado,
            })

        # Mix de medios de pago enriquecido con % de participación
        totales_por_p = {s["periodo"]: s["ingreso_bruto"] for s in serie}
        mix_medios = []
        for (_, _), mp in sorted(medios_por_periodo.items(), key=lambda x: (x[0][0], -x[1]["monto_total"])):
            total_p = totales_por_p.get(mp["periodo"], 0.0)
            mix_medios.append({
                "periodo": mp["periodo"],
                "medio": mp["medio"],
                "operaciones": mp["operaciones"],
                "monto_total": round(mp["monto_total"], 2),
                "recargos": round(mp["recargos"], 2),
                "participacion_pct": round(mp["monto_total"] / total_p * 100, 1) if total_p > 0 else 0.0,
            })

        total_medios = sum(m["monto_total"] for m in resumen_medios_map.values())
        resumen_medios = sorted(
            [
                {
                    "medio": m["medio"],
                    "operaciones": m["operaciones"],
                    "monto_total": round(m["monto_total"], 2),
                    "recargos": round(m["recargos"], 2),
                    "participacion_pct": round(m["monto_total"] / total_medios * 100, 1) if total_medios > 0 else 0.0,
                }
                for m in resumen_medios_map.values()
            ],
            key=lambda x: x["monto_total"],
            reverse=True,
        )

        ingreso_total = round(sum(s["ingreso_neto"] for s in serie), 2)
        ganancia_total = round(sum(s["ganancia_bruta"] for s in serie), 2)
        recargos_totales = round(sum(s["recargos"] for s in serie), 2)
        promedio_periodo = round(ingreso_total / len(serie), 2) if serie else 0.0
        mejor = max(serie, key=lambda s: s["ingreso_neto"]) if serie else None
        peor = min(serie, key=lambda s: s["ingreso_neto"]) if serie else None
        tendencia_pct = (
            round((serie[-1]["ingreso_neto"] - serie[0]["ingreso_neto"]) / serie[0]["ingreso_neto"] * 100, 1)
            if len(serie) >= 2 and serie[0]["ingreso_neto"] > 0 else None
        )

        hallazgos: list[str] = []
        if serie:
            etiqueta_g = "mes" if gran == "MENSUAL" else "trimestre"
            hallazgos.append(
                f"Pico de ingresos: {mejor['periodo']} con {formatear_moneda(mejor['ingreso_neto'])} "
                f"({mejor['operaciones']} ventas). Piso: {peor['periodo']} ({formatear_moneda(peor['ingreso_neto'])})."
            )
            if tendencia_pct is not None:
                sentido = "crecimiento" if tendencia_pct >= 0 else "contracción"
                hallazgos.append(
                    f"Tendencia punta a punta ({serie[0]['periodo']} → {serie[-1]['periodo']}): "
                    f"{sentido} de {tendencia_pct:+.1f}% por {etiqueta_g}."
                )
            if resumen_medios:
                top_m = resumen_medios[0]
                hallazgos.append(
                    f"Medio de pago predominante: {top_m['medio']} ({top_m['participacion_pct']}% del volumen). "
                    f"Recargos financieros acumulados: {formatear_moneda(recargos_totales)}."
                )
        else:
            hallazgos.append("Sin operaciones registradas para construir la serie temporal.")

        d_ini, d_fin = self._rango_efectivo_ventas(desde, hasta, local_id)
        return {
            "clave": "gerencial_evolucion",
            "titulo": f"Evolución Temporal y Tendencias ({'Mensual' if gran == 'MENSUAL' else 'Trimestral'})",
            "subtitulo": "Seguimiento de ingresos, margen, estacionalidad y mix de cobros",
            "filtros": {
                "desde": str(d_ini) if d_ini else None,
                "hasta": str(d_fin) if d_fin else None,
                "ubicacion": self._nombre_ubicacion_filtro(local_id),
                "granularidad": gran,
            },
            "kpis": {
                "periodos_analizados": len(serie),
                "ingreso_neto_total": ingreso_total,
                "ganancia_bruta_total": ganancia_total,
                "promedio_por_periodo": promedio_periodo,
                "mejor_periodo": mejor["periodo"] if mejor else "—",
                "peor_periodo": peor["periodo"] if peor else "—",
                "tendencia_general_pct": tendencia_pct,
                "recargos_totales": recargos_totales,
            },
            "serie": serie,
            "resumen_medios": resumen_medios,
            "mix_medios_pago": mix_medios,
            "hallazgos": hallazgos,
        }

    # -----------------------------------------------------------------------
    # REPORTE GERENCIAL 3: Rentabilidad, Mix por Categoría y Matriz ABC (Pareto)
    # -----------------------------------------------------------------------
    def gerencial_rentabilidad_y_abc(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        local_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Analiza la estructura de márgenes por categoría y proveedor, y aplica clasificación
        ABC (Pareto 80/15/5) sobre la contribución marginal de los productos.
        """
        _validar_periodo(desde, hasta)
        cond = [f"v.estado IN {ESTADOS_VENTA_EFECTIVA}"]
        params: list[Any] = []
        if local_id:
            cond.append("v.local_id = ?")
            params.append(local_id)
        cf, pf = _condiciones_periodo("v.fecha", desde, hasta)
        cond += cf
        params += pf

        sql = f"""
        SELECT p.id AS producto_id,
               p.codigo,
               p.nombre,
               c.nombre AS categoria,
               pr.razon_social AS proveedor,
               SUM(dv.cantidad) AS unidades_brutas,
               SUM(dv.cantidad_devuelta) AS unidades_devueltas,
               SUM(dv.cantidad - dv.cantidad_devuelta) AS unidades_netas,
               SUM((dv.cantidad - dv.cantidad_devuelta) * dv.precio_unitario) AS ingreso_neto,
               SUM((dv.cantidad - dv.cantidad_devuelta) * dv.costo_unitario) AS costo_total
        FROM detalles_venta dv
        JOIN ventas v ON v.id = dv.venta_id
        JOIN productos p ON p.id = dv.producto_id
        JOIN categorias c ON c.id = p.categoria_id
        JOIN proveedores pr ON pr.id = p.proveedor_id
        WHERE {' AND '.join(cond)}
        GROUP BY p.id
        HAVING unidades_brutas > 0
        """
        filas = self.conexion.fetch_all(sql, params)

        productos_calc: list[dict[str, Any]] = []
        cats_map: dict[str, dict[str, Any]] = {}
        provs_map: dict[str, dict[str, Any]] = {}

        for f in filas:
            brutas = int(f["unidades_brutas"])
            dev = int(f["unidades_devueltas"])
            netas = int(f["unidades_netas"])
            ingreso = round(float(f["ingreso_neto"]), 2)
            costo = round(float(f["costo_total"]), 2)
            ganancia = round(ingreso - costo, 2)
            margen = round(ganancia / ingreso * 100, 1) if ingreso > 0 else 0.0
            tasa_dev_u = round(dev / brutas * 100, 1) if brutas > 0 else 0.0

            productos_calc.append({
                "codigo": f["codigo"],
                "nombre": f["nombre"],
                "categoria": f["categoria"],
                "proveedor": f["proveedor"],
                "unidades_netas": netas,
                "unidades_devueltas": dev,
                "ingreso_neto": ingreso,
                "costo_total": costo,
                "ganancia_bruta": ganancia,
                "margen_pct": margen,
                "tasa_devolucion_pct": tasa_dev_u,
            })

            for mapa, clave in ((cats_map, f["categoria"]), (provs_map, f["proveedor"])):
                g = mapa.setdefault(clave, {
                    "nombre": clave, "skus": 0, "unidades_brutas": 0, "unidades_devueltas": 0,
                    "unidades_netas": 0, "ingreso_neto": 0.0, "costo_total": 0.0, "ganancia_bruta": 0.0,
                })
                g["skus"] += 1
                g["unidades_brutas"] += brutas
                g["unidades_devueltas"] += dev
                g["unidades_netas"] += netas
                g["ingreso_neto"] += ingreso
                g["costo_total"] += costo
                g["ganancia_bruta"] += ganancia

        ingreso_total = round(sum(p["ingreso_neto"] for p in productos_calc), 2)
        ganancia_total = round(sum(p["ganancia_bruta"] for p in productos_calc), 2)
        margen_promedio = round(ganancia_total / ingreso_total * 100, 1) if ingreso_total > 0 else 0.0

        def _finalizar_grupo(mapa: dict[str, dict[str, Any]], campo_clave: str) -> list[dict[str, Any]]:
            salida = []
            for g in mapa.values():
                ing = round(g["ingreso_neto"], 2)
                gan = round(g["ganancia_bruta"], 2)
                salida.append({
                    campo_clave: g["nombre"],
                    "skus_vendidos": g["skus"],
                    "unidades_netas": g["unidades_netas"],
                    "ingreso_neto": ing,
                    "costo_total": round(g["costo_total"], 2),
                    "ganancia_bruta": gan,
                    "margen_pct": round(gan / ing * 100, 1) if ing > 0 else 0.0,
                    "part_ingresos_pct": round(ing / ingreso_total * 100, 1) if ingreso_total > 0 else 0.0,
                    "part_ganancia_pct": round(gan / ganancia_total * 100, 1) if ganancia_total > 0 else 0.0,
                    "tasa_devolucion_pct": (
                        round(g["unidades_devueltas"] / g["unidades_brutas"] * 100, 2)
                        if g["unidades_brutas"] > 0 else 0.0
                    ),
                })
            return sorted(salida, key=lambda x: x["ganancia_bruta"], reverse=True)

        por_categoria = _finalizar_grupo(cats_map, "categoria")
        por_proveedor = _finalizar_grupo(provs_map, "proveedor")

        # Matriz ABC (Pareto por contribución marginal) y cuadrante volumen/margen
        productos_calc.sort(key=lambda p: (p["ganancia_bruta"], p["ingreso_neto"]), reverse=True)
        base_abc = ganancia_total if ganancia_total > 0 else ingreso_total
        mediana_unidades = median([p["unidades_netas"] for p in productos_calc]) if productos_calc else 0

        matriz_abc: list[dict[str, Any]] = []
        acumulado_val = 0.0
        for idx, p in enumerate(productos_calc):
            val_contrib = p["ganancia_bruta"] if ganancia_total > 0 else p["ingreso_neto"]
            part = round(val_contrib / base_abc * 100, 1) if base_abc > 0 else 0.0
            acum_prev = (acumulado_val / base_abc * 100) if base_abc > 0 else 100.0
            acumulado_val += max(0.0, val_contrib)
            acum_pct = min(100.0, round(acumulado_val / base_abc * 100, 1)) if base_abc > 0 else 0.0

            if idx == 0 or acum_prev < 80.0:
                clase = "A"
            elif acum_prev < 95.0:
                clase = "B"
            else:
                clase = "C"

            alto_vol = p["unidades_netas"] >= mediana_unidades and p["unidades_netas"] > 0
            alto_margen = p["margen_pct"] >= margen_promedio
            if alto_vol and alto_margen:
                cuadrante = "Estrella"
            elif alto_vol and not alto_margen:
                cuadrante = "Alto tráfico"
            elif not alto_vol and alto_margen:
                cuadrante = "Nicho rentable"
            else:
                cuadrante = "Revisión"

            matriz_abc.append({
                **p,
                "part_ganancia_pct": part,
                "acumulado_pct": acum_pct,
                "clase_abc": clase,
                "cuadrante": cuadrante,
            })

        clase_a = [p for p in matriz_abc if p["clase_abc"] == "A"]
        pct_a = round(sum(p["part_ganancia_pct"] for p in clase_a), 1)
        cat_lider = por_categoria[0]["categoria"] if por_categoria else "—"
        prov_lider = por_proveedor[0]["proveedor"] if por_proveedor else "—"

        hallazgos: list[str] = []
        if matriz_abc:
            hallazgos.append(
                f"Principio de Pareto (ABC): {len(clase_a)} de {len(matriz_abc)} productos (Clase A) "
                f"generan el {pct_a}% de la ganancia bruta total ({formatear_moneda(ganancia_total)})."
            )
            cat_top = por_categoria[0]
            cat_margen = max(por_categoria, key=lambda c: c["margen_pct"])
            hallazgos.append(
                f"Categoría líder en contribución: {cat_top['categoria']} ({cat_top['part_ganancia_pct']}% de ganancia, "
                f"{formatear_moneda(cat_top['ganancia_bruta'])}). Mayor margen: {cat_margen['categoria']} ({cat_margen['margen_pct']}%)."
            )
            estrellas = [p["codigo"] for p in matriz_abc if p["cuadrante"] == "Estrella"][:4]
            revision = [p["codigo"] for p in matriz_abc if p["cuadrante"] == "Revisión"][:4]
            if estrellas:
                hallazgos.append(f"Productos Estrella (alto volumen y margen): {', '.join(estrellas)}.")
            if revision:
                hallazgos.append(f"SKUs en cuadrante Revisión (bajo volumen y margen): {', '.join(revision)}.")
        else:
            hallazgos.append("No hay ventas netas en el período para calcular rentabilidad y matriz ABC.")

        d_ini, d_fin = self._rango_efectivo_ventas(desde, hasta, local_id)
        return {
            "clave": "gerencial_rentabilidad",
            "titulo": "Rentabilidad, Mix por Categoría y Matriz ABC (Pareto)",
            "subtitulo": "Contribución marginal por categoría, proveedor y segmentación ABC de SKUs",
            "filtros": {
                "desde": str(d_ini) if d_ini else None,
                "hasta": str(d_fin) if d_fin else None,
                "ubicacion": self._nombre_ubicacion_filtro(local_id),
            },
            "kpis": {
                "ingreso_neto_total": ingreso_total,
                "ganancia_total": ganancia_total,
                "margen_promedio_pct": margen_promedio,
                "skus_activos_vendidos": len(matriz_abc),
                "skus_clase_a": len(clase_a),
                "pct_ganancia_clase_a": pct_a,
                "categoria_lider": cat_lider,
                "proveedor_lider": prov_lider,
            },
            "por_categoria": por_categoria,
            "por_proveedor": por_proveedor,
            "matriz_abc": matriz_abc,
            "hallazgos": hallazgos,
        }

    # -----------------------------------------------------------------------
    # REPORTE GERENCIAL 4: Eficiencia Logística, Nivel de Servicio y Calidad
    # -----------------------------------------------------------------------
    def gerencial_eficiencia_logistica(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        local_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Mide el desempeño de la cadena logística CD → Sucursales: integridad de precintos,
        tasa de rechazos, nivel de servicio de reposición (Fill Rate), tiempos de tránsito
        (promedio, mínimo, máximo y P90) e impacto económico total de mermas.
        """
        _validar_periodo(desde, hasta)

        locales = [
            u for u in self.ubicacion_dao.listar(solo_activos=True)
            if not u.es_centro_distribucion and (local_id is None or u.id == local_id)
        ]
        mapa_loc: dict[int, dict[str, Any]] = {
            u.id: {
                "local_id": u.id,
                "codigo": u.codigo,
                "local": u.nombre,
                "bultos_despachados": 0,
                "bultos_verificados": 0,
                "bultos_rechazados": 0,
                "bultos_en_curso": 0,
                "ordenes_reposicion": 0,
                "ordenes_con_faltante": 0,
                "unidades_solicitadas": 0,
                "unidades_despachadas": 0,
                "tiempos_horas": [],
                "merma_logistica_monto": 0.0,
                "merma_devoluciones_monto": 0.0,
            }
            for u in locales
        }

        # 1. Bultos por destino (excluyendo anulados)
        cond_b = ["b.estado <> 'ANULADO'"]
        params_b: list[Any] = []
        if local_id:
            cond_b.append("b.destino_id = ?")
            params_b.append(local_id)
        cf_b, pf_b = _condiciones_periodo("COALESCE(r.fecha_despacho, b.fecha_creacion)", desde, hasta)
        cond_b += cf_b
        params_b += pf_b

        sql_bultos = f"""
        SELECT b.id, b.destino_id, b.estado,
               substr(COALESCE(r.fecha_despacho, b.fecha_creacion), 1, 7) AS mes
        FROM bultos b
        LEFT JOIN remitos r ON r.id = b.remito_id
        WHERE {' AND '.join(cond_b)}
        """
        meses_log: dict[str, dict[str, Any]] = {}
        for f in self.conexion.fetch_all(sql_bultos, params_b):
            lid = int(f["destino_id"])
            est = f["estado"]
            if lid in mapa_loc:
                if est in ("EN_TRANSITO", "RECIBIDO", "VERIFICADO", "RECHAZADO"):
                    mapa_loc[lid]["bultos_despachados"] += 1
                if est == "VERIFICADO":
                    mapa_loc[lid]["bultos_verificados"] += 1
                elif est == "RECHAZADO":
                    mapa_loc[lid]["bultos_rechazados"] += 1
                elif est in ("PREPARADO", "PRECINTADO", "EN_TRANSITO", "RECIBIDO"):
                    mapa_loc[lid]["bultos_en_curso"] += 1

            if est in ("VERIFICADO", "RECHAZADO") and f["mes"]:
                ml = meses_log.setdefault(f["mes"], {
                    "periodo": f["mes"], "bultos_evaluados": 0, "bultos_rechazados": 0,
                    "tiempos": [], "merma_logistica_monto": 0.0,
                })
                ml["bultos_evaluados"] += 1
                if est == "RECHAZADO":
                    ml["bultos_rechazados"] += 1

        # 2. Fill Rate en órdenes de reposición (excluyendo canceladas)
        cond_o = ["o.estado <> 'CANCELADA'"]
        params_o: list[Any] = []
        if local_id:
            cond_o.append("o.destino_id = ?")
            params_o.append(local_id)
        cf_o, pf_o = _condiciones_periodo("o.fecha_solicitud", desde, hasta)
        cond_o += cf_o
        params_o += pf_o
        sql_ord = f"""
        SELECT o.id, o.destino_id, o.estado,
               SUM(d.cantidad_solicitada) AS sol,
               SUM(d.cantidad_despachada) AS desp
        FROM ordenes_reposicion o
        JOIN detalles_orden_reposicion d ON d.orden_reposicion_id = o.id
        WHERE {' AND '.join(cond_o)}
        GROUP BY o.id
        """
        for f in self.conexion.fetch_all(sql_ord, params_o):
            lid = int(f["destino_id"])
            if lid not in mapa_loc:
                continue
            sol = int(f["sol"] or 0)
            desp = int(f["desp"] or 0)
            mapa_loc[lid]["ordenes_reposicion"] += 1
            mapa_loc[lid]["unidades_solicitadas"] += sol
            mapa_loc[lid]["unidades_despachadas"] += desp
            if f["estado"] == "COMPLETADA" and desp < sol:
                mapa_loc[lid]["ordenes_con_faltante"] += 1

        # 3. Tiempos de tránsito CD -> local (remitos recibidos)
        cond_r = ["r.fecha_despacho IS NOT NULL", "r.fecha_recepcion IS NOT NULL"]
        params_r: list[Any] = []
        if local_id:
            cond_r.append("r.destino_id = ?")
            params_r.append(local_id)
        cf_r, pf_r = _condiciones_periodo("r.fecha_recepcion", desde, hasta)
        cond_r += cf_r
        params_r += pf_r
        sql_rem = f"""
        SELECT r.destino_id, r.fecha_despacho, r.fecha_recepcion,
               substr(r.fecha_recepcion, 1, 7) AS mes
        FROM remitos r
        WHERE {' AND '.join(cond_r)}
        """
        todos_tiempos: list[float] = []
        for f in self.conexion.fetch_all(sql_rem, params_r):
            f_desp = texto_a_fecha(f["fecha_despacho"])
            f_rec = texto_a_fecha(f["fecha_recepcion"])
            if not (f_desp and f_rec):
                continue
            horas = max(0.0, (f_rec - f_desp).total_seconds()) / 3600.0
            todos_tiempos.append(horas)
            lid = int(f["destino_id"])
            if lid in mapa_loc:
                mapa_loc[lid]["tiempos_horas"].append(horas)
            if f["mes"]:
                ml = meses_log.setdefault(f["mes"], {
                    "periodo": f["mes"], "bultos_evaluados": 0, "bultos_rechazados": 0,
                    "tiempos": [], "merma_logistica_monto": 0.0,
                })
                ml["tiempos"].append(horas)

        # 4. Impacto económico de mermas (rechazo logístico + devoluciones dañadas)
        cond_m = [f"m.tipo IN ('{TipoMovimiento.RECHAZO_LOGISTICO.value}', '{TipoMovimiento.DEVOLUCION_MERMA.value}')"]
        params_m: list[Any] = []
        if local_id:
            cond_m.append("m.ubicacion_id = ?")
            params_m.append(local_id)
        cf_m, pf_m = _condiciones_periodo("m.fecha", desde, hasta)
        cond_m += cf_m
        params_m += pf_m
        sql_merma = f"""
        SELECT m.ubicacion_id, m.tipo, substr(m.fecha, 1, 7) AS mes,
               SUM(ABS(m.delta_rechazado) * m.costo_unitario) AS monto
        FROM movimientos_stock m
        WHERE {' AND '.join(cond_m)}
        GROUP BY m.ubicacion_id, m.tipo, mes
        """
        for f in self.conexion.fetch_all(sql_merma, params_m):
            lid = int(f["ubicacion_id"])
            monto = float(f["monto"] or 0.0)
            if lid in mapa_loc:
                if f["tipo"] == TipoMovimiento.RECHAZO_LOGISTICO.value:
                    mapa_loc[lid]["merma_logistica_monto"] += monto
                else:
                    mapa_loc[lid]["merma_devoluciones_monto"] += monto
            if f["tipo"] == TipoMovimiento.RECHAZO_LOGISTICO.value and f["mes"]:
                ml = meses_log.setdefault(f["mes"], {
                    "periodo": f["mes"], "bultos_evaluados": 0, "bultos_rechazados": 0,
                    "tiempos": [], "merma_logistica_monto": 0.0,
                })
                ml["merma_logistica_monto"] += monto

        # Ingresos netos del período para relativizar merma / ventas
        res_ventas = self.ventas_e_ingresos(desde=desde, hasta=hasta, local_id=local_id)
        ingreso_neto_ref = res_ventas["ingreso_neto"]

        por_sucursal: list[dict[str, Any]] = []
        for d in mapa_loc.values():
            evals = d["bultos_verificados"] + d["bultos_rechazados"]
            tasa_int = round(d["bultos_verificados"] / evals * 100, 1) if evals > 0 else 100.0
            tasa_rec = round(d["bultos_rechazados"] / evals * 100, 1) if evals > 0 else 0.0
            fill_rate = (
                round(d["unidades_despachadas"] / d["unidades_solicitadas"] * 100, 1)
                if d["unidades_solicitadas"] > 0 else 100.0
            )
            ts = d["tiempos_horas"]
            lt_prom = round(sum(ts) / len(ts), 1) if ts else 0.0
            lt_min = round(min(ts), 1) if ts else 0.0
            lt_max = round(max(ts), 1) if ts else 0.0
            lt_p90 = round(self._percentil(ts, 0.90), 1) if ts else 0.0
            merma_log = round(d["merma_logistica_monto"], 2)
            merma_dev = round(d["merma_devoluciones_monto"], 2)
            merma_tot = round(merma_log + merma_dev, 2)

            if tasa_rec >= 15.0 or lt_prom >= 18.0:
                nivel = "Crítico"
            elif tasa_rec >= 7.0 or fill_rate < 95.0 or lt_prom >= 12.0:
                nivel = "Monitorear"
            else:
                nivel = "Óptimo"

            por_sucursal.append({
                "local_id": d["local_id"],
                "codigo": d["codigo"],
                "local": d["local"],
                "bultos_despachados": d["bultos_despachados"],
                "bultos_verificados": d["bultos_verificados"],
                "bultos_rechazados": d["bultos_rechazados"],
                "bultos_en_curso": d["bultos_en_curso"],
                "tasa_integridad_pct": tasa_int,
                "tasa_rechazo_pct": tasa_rec,
                "ordenes_reposicion": d["ordenes_reposicion"],
                "ordenes_con_faltante": d["ordenes_con_faltante"],
                "unidades_solicitadas": d["unidades_solicitadas"],
                "unidades_despachadas": d["unidades_despachadas"],
                "fill_rate_pct": fill_rate,
                "lead_time_promedio_h": lt_prom,
                "lead_time_min_h": lt_min,
                "lead_time_max_h": lt_max,
                "lead_time_p90_h": lt_p90,
                "merma_logistica_monto": merma_log,
                "merma_devoluciones_monto": merma_dev,
                "merma_total_monto": merma_tot,
                "nivel_alerta": nivel,
            })

        por_sucursal.sort(key=lambda s: (s["tasa_rechazo_pct"], s["lead_time_promedio_h"]), reverse=True)

        evolucion_mensual = [
            {
                "periodo": k,
                "bultos_evaluados": v["bultos_evaluados"],
                "bultos_rechazados": v["bultos_rechazados"],
                "tasa_rechazo_pct": (
                    round(v["bultos_rechazados"] / v["bultos_evaluados"] * 100, 1)
                    if v["bultos_evaluados"] > 0 else 0.0
                ),
                "lead_time_promedio_h": (
                    round(sum(v["tiempos"]) / len(v["tiempos"]), 1) if v["tiempos"] else 0.0
                ),
                "merma_logistica_monto": round(v["merma_logistica_monto"], 2),
            }
            for k, v in sorted(meses_log.items())
        ]

        tot_verif = sum(s["bultos_verificados"] for s in por_sucursal)
        tot_rech = sum(s["bultos_rechazados"] for s in por_sucursal)
        tot_eval = tot_verif + tot_rech
        tot_sol = sum(s["unidades_solicitadas"] for s in por_sucursal)
        tot_desp = sum(s["unidades_despachadas"] for s in por_sucursal)
        merma_total = round(sum(s["merma_total_monto"] for s in por_sucursal), 2)
        tasa_int_global = round(tot_verif / tot_eval * 100, 1) if tot_eval > 0 else 100.0
        tasa_rec_global = round(tot_rech / tot_eval * 100, 1) if tot_eval > 0 else 0.0
        fill_rate_global = round(tot_desp / tot_sol * 100, 1) if tot_sol > 0 else 100.0
        lt_global = round(sum(todos_tiempos) / len(todos_tiempos), 1) if todos_tiempos else 0.0
        lt_p90_global = round(self._percentil(todos_tiempos, 0.90), 1) if todos_tiempos else 0.0
        merma_sobre_ventas = (
            round(merma_total / ingreso_neto_ref * 100, 2) if ingreso_neto_ref > 0 else 0.0
        )

        hallazgos: list[str] = []
        if tot_eval > 0:
            peor_ruta = max(por_sucursal, key=lambda s: s["tasa_rechazo_pct"])
            mejor_ruta = min(
                [s for s in por_sucursal if s["bultos_despachados"] > 0] or por_sucursal,
                key=lambda s: (s["tasa_rechazo_pct"], s["lead_time_promedio_h"]),
            )
            hallazgos.append(
                f"Calidad de entregas: {tasa_int_global}% de bultos verificados intactos "
                f"({tot_rech} rechazados de {tot_eval} evaluados; pérdida total {formatear_moneda(merma_total)})."
            )
            if peor_ruta["bultos_rechazados"] > 0:
                hallazgos.append(
                    f"Ruta crítica: {peor_ruta['local']} concentra {peor_ruta['tasa_rechazo_pct']}% de rechazos "
                    f"y un tiempo promedio de {peor_ruta['lead_time_promedio_h']} h (P90: {peor_ruta['lead_time_p90_h']} h)."
                )
            hallazgos.append(
                f"Mejor desempeño logístico: {mejor_ruta['local']} ({mejor_ruta['tasa_integridad_pct']}% integridad, "
                f"{mejor_ruta['lead_time_promedio_h']} h promedio). Fill Rate global: {fill_rate_global}%."
            )
        else:
            hallazgos.append("Sin bultos verificados o rechazados en el período seleccionado.")

        d_ini, d_fin = self._rango_efectivo_ventas(desde, hasta, local_id)
        return {
            "clave": "gerencial_logistica",
            "titulo": "Eficiencia Logística, Nivel de Servicio y Calidad",
            "subtitulo": "Integridad de precintos, Fill Rate de reposición, tiempos de tránsito y mermas",
            "filtros": {
                "desde": str(d_ini) if d_ini else None,
                "hasta": str(d_fin) if d_fin else None,
                "ubicacion": self._nombre_ubicacion_filtro(local_id),
            },
            "kpis": {
                "bultos_evaluados": tot_eval,
                "bultos_rechazados": tot_rech,
                "tasa_integridad_global_pct": tasa_int_global,
                "tasa_rechazo_global_pct": tasa_rec_global,
                "fill_rate_global_pct": fill_rate_global,
                "lead_time_promedio_h": lt_global,
                "lead_time_p90_h": lt_p90_global,
                "merma_total_economica": merma_total,
                "merma_sobre_ventas_pct": merma_sobre_ventas,
            },
            "por_sucursal": por_sucursal,
            "evolucion_mensual": evolucion_mensual,
            "hallazgos": hallazgos,
        }

    # -----------------------------------------------------------------------
    # REPORTE GERENCIAL 5: Salud de Inventario, Rotación y Riesgo de Quiebre
    # -----------------------------------------------------------------------
    def gerencial_salud_inventario(
        self,
        desde: Fecha = None,
        hasta: Fecha = None,
        ubicacion_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Evalúa la salud del inventario actual frente a la velocidad real de demanda del período:
        días de cobertura (DOH), rotación anualizada, capital inmovilizado por balde,
        riesgo de quiebre, sobrestock e inversión estimada para reposición.
        """
        _validar_periodo(desde, hasta)
        d_ini, d_fin = self._rango_efectivo_ventas(desde, hasta)
        dias_periodo = max(1, (d_fin - d_ini).days + 1) if (d_ini and d_fin) else 30

        # Demanda neta en el período por (local_id, producto_id) y total de red por producto_id (para el CD)
        cond_v = [f"v.estado IN {ESTADOS_VENTA_EFECTIVA}"]
        params_v: list[Any] = []
        cf_v, pf_v = _condiciones_periodo("v.fecha", desde, hasta)
        cond_v += cf_v
        params_v += pf_v

        sql_dem = f"""
        SELECT v.local_id, dv.producto_id,
               SUM(dv.cantidad - dv.cantidad_devuelta) AS unidades_netas
        FROM detalles_venta dv
        JOIN ventas v ON v.id = dv.venta_id
        WHERE {' AND '.join(cond_v)}
        GROUP BY v.local_id, dv.producto_id
        """
        demanda_local: dict[tuple[int, int], int] = {}
        demanda_red: dict[int, int] = {}
        for f in self.conexion.fetch_all(sql_dem, params_v):
            u_netas = max(0, int(f["unidades_netas"] or 0))
            demanda_local[(int(f["local_id"]), int(f["producto_id"]))] = u_netas
            demanda_red[int(f["producto_id"])] = demanda_red.get(int(f["producto_id"]), 0) + u_netas

        # Existencias actuales (CROSS JOIN ubicaciones activas x productos activos)
        sql_ex = """
        SELECT u.id AS ubicacion_id, u.nombre AS ubicacion_nombre, u.tipo AS ubicacion_tipo,
               p.id AS producto_id, p.codigo, p.nombre AS producto_nombre,
               c.nombre AS categoria, p.precio_costo, p.precio_venta, p.stock_minimo,
               COALESCE(e.disponible, 0) AS disponible,
               COALESCE(e.reservado, 0) AS reservado,
               COALESCE(e.en_transito, 0) AS en_transito,
               COALESCE(e.rechazado, 0) AS rechazado,
               e.id IS NOT NULL AS tiene_existencia
        FROM ubicaciones u
        CROSS JOIN productos p
        JOIN categorias c ON c.id = p.categoria_id
        LEFT JOIN existencias e ON e.ubicacion_id = u.id AND e.producto_id = p.id
        WHERE u.activo = 1 AND p.activo = 1
        """
        params_ex: list[Any] = []
        if ubicacion_id:
            sql_ex += " AND u.id = ?"
            params_ex.append(ubicacion_id)

        ubicaciones_map = {u.id: u for u in self.ubicacion_dao.listar(solo_activos=True)}
        detalle: list[dict[str, Any]] = []
        resumen_ubic: dict[int, dict[str, Any]] = {}

        for f in self.conexion.fetch_all(sql_ex, params_ex):
            uid = int(f["ubicacion_id"])
            pid = int(f["producto_id"])
            ubic_obj = ubicaciones_map.get(uid)
            es_cd = f["ubicacion_tipo"] == "CD"
            minimo_base = int(f["stock_minimo"])
            minimo = ubic_obj.stock_minimo_para(minimo_base) if ubic_obj else minimo_base

            disp = int(f["disponible"])
            res_u = int(f["reservado"])
            trans = int(f["en_transito"])
            rech = int(f["rechazado"])
            costo = float(f["precio_costo"])
            venta = float(f["precio_venta"])

            es_critico = esta_en_stock_minimo(disp, minimo)
            if not f["tiene_existencia"] and not es_critico:
                continue

            unids_periodo = demanda_red.get(pid, 0) if es_cd else demanda_local.get((uid, pid), 0)
            consumo_diario = round(unids_periodo / dias_periodo, 2)
            doh: float | None = round(disp / consumo_diario, 1) if consumo_diario > 0 else None
            rotacion = round((consumo_diario * 365.0) / disp, 2) if (disp > 0 and consumo_diario > 0) else 0.0

            umbral_sobrestock = 120.0 if es_cd else 90.0
            if es_critico or (doh is not None and doh < 7.0):
                estado_salud = "Quiebre / Crítico"
            elif doh is not None and doh < 15.0:
                estado_salud = "Atención"
            elif unids_periodo == 0 and disp > 0:
                estado_salud = "Sin movimiento"
            elif doh is not None and doh > umbral_sobrestock:
                estado_salud = "Sobrestock / Lento"
            else:
                estado_salud = "Óptimo"

            objetivo = minimo * FACTOR_REPOSICION
            faltante_obj = max(0, objetivo - (disp + trans))
            inversion_rep = round(faltante_obj * costo, 2) if estado_salud in ("Quiebre / Crítico", "Atención") else 0.0

            cap_disp_costo = round(disp * costo, 2)
            cap_disp_venta = round(disp * venta, 2)
            cap_res_costo = round(res_u * costo, 2)
            cap_trans_costo = round(trans * costo, 2)
            cap_merma_costo = round(rech * costo, 2)

            detalle.append({
                "ubicacion_id": uid,
                "ubicacion": f["ubicacion_nombre"],
                "tipo_ubicacion": f["ubicacion_tipo"],
                "codigo": f["codigo"],
                "nombre": f["producto_nombre"],
                "categoria": f["categoria"],
                "disponible": disp,
                "reservado": res_u,
                "en_transito": trans,
                "rechazado": rech,
                "stock_minimo": minimo,
                "unidades_vendidas_periodo": unids_periodo,
                "consumo_diario": consumo_diario,
                "dias_cobertura": doh,
                "rotacion_anualizada": rotacion,
                "capital_disponible_costo": cap_disp_costo,
                "capital_disponible_venta": cap_disp_venta,
                "capital_merma_costo": cap_merma_costo,
                "estado_salud": estado_salud,
                "inversion_reposicion_estimada": inversion_rep,
            })

            ru = resumen_ubic.setdefault(uid, {
                "ubicacion": f["ubicacion_nombre"],
                "tipo": f["ubicacion_tipo"],
                "skus_monitoreados": 0,
                "skus_criticos": 0,
                "skus_sobrestock": 0,
                "unidades_disponibles": 0,
                "capital_disponible_costo": 0.0,
                "capital_reservado_costo": 0.0,
                "capital_transito_costo": 0.0,
                "capital_merma_costo": 0.0,
                "inversion_reposicion_estimada": 0.0,
            })
            ru["skus_monitoreados"] += 1
            if estado_salud == "Quiebre / Crítico":
                ru["skus_criticos"] += 1
            elif estado_salud in ("Sobrestock / Lento", "Sin movimiento"):
                ru["skus_sobrestock"] += 1
            ru["unidades_disponibles"] += disp
            ru["capital_disponible_costo"] += cap_disp_costo
            ru["capital_reservado_costo"] += cap_res_costo
            ru["capital_transito_costo"] += cap_trans_costo
            ru["capital_merma_costo"] += cap_merma_costo
            ru["inversion_reposicion_estimada"] += inversion_rep

        prioridad = {
            "Quiebre / Crítico": 0,
            "Atención": 1,
            "Sobrestock / Lento": 2,
            "Sin movimiento": 3,
            "Óptimo": 4,
        }
        detalle.sort(key=lambda r: (
            prioridad.get(r["estado_salud"], 5),
            r["dias_cobertura"] if r["dias_cobertura"] is not None else 9999.0,
            -r["capital_disponible_costo"],
        ))

        por_ubicacion = []
        for ru in resumen_ubic.values():
            por_ubicacion.append({
                **ru,
                "capital_disponible_costo": round(ru["capital_disponible_costo"], 2),
                "capital_reservado_costo": round(ru["capital_reservado_costo"], 2),
                "capital_transito_costo": round(ru["capital_transito_costo"], 2),
                "capital_merma_costo": round(ru["capital_merma_costo"], 2),
                "inversion_reposicion_estimada": round(ru["inversion_reposicion_estimada"], 2),
            })
        por_ubicacion.sort(key=lambda r: (r["tipo"] != "LOCAL", -r["skus_criticos"], r["ubicacion"]))

        cap_disp_total = round(sum(r["capital_disponible_costo"] for r in por_ubicacion), 2)
        cap_res_total = round(sum(r["capital_reservado_costo"] for r in por_ubicacion), 2)
        cap_trans_total = round(sum(r["capital_transito_costo"] for r in por_ubicacion), 2)
        cap_merma_total = round(sum(r["capital_merma_costo"] for r in por_ubicacion), 2)
        cap_total_costo = round(cap_disp_total + cap_res_total + cap_trans_total + cap_merma_total, 2)
        cap_venta_total = round(sum(r["capital_disponible_venta"] for r in detalle), 2)
        skus_criticos = sum(1 for r in detalle if r["estado_salud"] == "Quiebre / Crítico")
        skus_sobrestock = sum(
            1 for r in detalle if r["estado_salud"] in ("Sobrestock / Lento", "Sin movimiento")
        )
        inv_rep_total = round(sum(r["inversion_reposicion_estimada"] for r in detalle), 2)
        dohs = [r["dias_cobertura"] for r in detalle if r["dias_cobertura"] is not None]
        rots = [r["rotacion_anualizada"] for r in detalle if r["rotacion_anualizada"] > 0]
        doh_prom = round(sum(dohs) / len(dohs), 1) if dohs else 0.0
        rot_prom = round(sum(rots) / len(rots), 2) if rots else 0.0

        hallazgos: list[str] = []
        if detalle:
            hallazgos.append(
                f"Capital total inmovilizado al costo: {formatear_moneda(cap_total_costo)} "
                f"(Disponible: {formatear_moneda(cap_disp_total)} · En tránsito: {formatear_moneda(cap_trans_total)} · "
                f"Mermas: {formatear_moneda(cap_merma_total)})."
            )
            hallazgos.append(
                f"Riesgo operativo: {skus_criticos} combinaciones SKU/ubicación en Quiebre/Crítico "
                f"(reposición sugerida: {formatear_moneda(inv_rep_total)}) y {skus_sobrestock} en Sobrestock o Sin movimiento."
            )
            hallazgos.append(
                f"Velocidad de inventario (base {dias_periodo} días): cobertura promedio de {doh_prom} días "
                f"y rotación anualizada promedio de {rot_prom}x."
            )
        else:
            hallazgos.append("No se encontraron existencias activas para evaluar la salud del inventario.")

        return {
            "clave": "gerencial_inventario",
            "titulo": "Salud de Inventario, Rotación y Riesgo de Quiebre",
            "subtitulo": f"Cobertura (DOH), rotación anualizada y capital por balde (demanda de {dias_periodo} días)",
            "filtros": {
                "desde": str(d_ini) if d_ini else None,
                "hasta": str(d_fin) if d_fin else None,
                "ubicacion": self._nombre_ubicacion_filtro(ubicacion_id),
                "dias_periodo": dias_periodo,
            },
            "kpis": {
                "capital_total_costo": cap_total_costo,
                "capital_disponible_costo": cap_disp_total,
                "capital_disponible_venta": cap_venta_total,
                "capital_en_merma": cap_merma_total,
                "skus_criticos": skus_criticos,
                "skus_sobrestock": skus_sobrestock,
                "doh_promedio": doh_prom,
                "rotacion_promedio": rot_prom,
                "inversion_reposicion_total": inv_rep_total,
            },
            "por_ubicacion": por_ubicacion,
            "detalle": detalle,
            "hallazgos": hallazgos,
        }
