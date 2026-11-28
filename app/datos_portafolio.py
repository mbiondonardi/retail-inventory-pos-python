"""
datos_portafolio.py
===================
Seed histórico enriquecido (9 meses / 3 trimestres completos: Ene–Sep 2026) para
análisis gerencial y demostración de portafolio.

Genera de forma determinista y pasando por TODOS los servicios de negocio reales
(respetando validaciones, transacciones, máquinas de estado, stock en 4 baldes y caja):
    - 1 Centro de Distribución Central + 5 Sucursales con perfiles comerciales distintos.
    - 6 Categorías, 6 Proveedores (CUITs válidos por Módulo 11) y 24 Productos.
    - Compras periódicas al CD con actualización progresiva de costos.
    - Reposiciones de las 5 sucursales (incluyendo cierres parciales con faltante).
    - Despachos logísticos con remitos, precintos únicos, tiempos de tránsito realistas
      en horas por ruta y rechazos por rotura de precinto.
    - ~500 ventas distribuidas a lo largo de 9 meses con estacionalidad y tendencia,
      usando los 4 medios de pago (Efectivo, Débito, Crédito en cuotas y Transferencia QR).
    - Devoluciones con Notas de Crédito (aptas para venta y dañadas/merma).
    - Estado final operativo realista: alertas de stock crítico, casos de sobrestock,
      bultos en tránsito y mercadería reservada en CD.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import random
from typing import Any

from app.contexto import ContextoAplicacion
from app.dominio.comprobantes import EmisorComprobantes
from app.dominio.devoluciones import CondicionProductoDevuelto
from app.dominio.excepciones import ErrorNegocio
from app.utilidades import reloj_simulado


# ---------------------------------------------------------------------------
# Catálogo y perfiles de sucursales
# ---------------------------------------------------------------------------

SUCURSALES_CONFIG = [
    {
        "codigo": "LOC01",
        "nombre": "Sucursal Centro",
        "direccion": "San Martín 150, Córdoba",
        "peso_demanda": 1.38,
        "crecimiento_q": (0.94, 1.02, 1.10),
        "transito_horas": (3.5, 7.0),
        "prob_rechazo": 0.04,
        "prob_devolucion": 0.035,
        "afinidad_cat": {
            "Golosinas": 1.25, "Bebidas": 1.20, "Almacén": 1.10,
            "Limpieza": 0.90, "Desayuno y Lácteos": 1.05, "Perfumería": 1.00,
        },
    },
    {
        "codigo": "LOC02",
        "nombre": "Sucursal Nueva Córdoba",
        "direccion": "Av. Vélez Sársfield 750, Córdoba",
        "peso_demanda": 1.18,
        "crecimiento_q": (0.86, 1.04, 1.24),
        "transito_horas": (4.5, 9.5),
        "prob_rechazo": 0.11,
        "prob_devolucion": 0.055,
        "afinidad_cat": {
            "Golosinas": 1.35, "Bebidas": 1.45, "Almacén": 0.85,
            "Limpieza": 0.80, "Desayuno y Lácteos": 1.00, "Perfumería": 1.15,
        },
    },
    {
        "codigo": "LOC03",
        "nombre": "Sucursal Cerro de las Rosas",
        "direccion": "Av. Rafael Núñez 3800, Córdoba",
        "peso_demanda": 0.98,
        "crecimiento_q": (0.92, 1.03, 1.16),
        "transito_horas": (8.0, 14.5),
        "prob_rechazo": 0.06,
        "prob_devolucion": 0.030,
        "afinidad_cat": {
            "Golosinas": 0.95, "Bebidas": 1.10, "Almacén": 0.90,
            "Limpieza": 1.05, "Desayuno y Lácteos": 1.25, "Perfumería": 1.50,
        },
    },
    {
        "codigo": "LOC04",
        "nombre": "Sucursal General Paz",
        "direccion": "24 de Septiembre 1250, Córdoba",
        "peso_demanda": 0.85,
        "crecimiento_q": (0.95, 1.00, 1.06),
        "transito_horas": (5.5, 11.0),
        "prob_rechazo": 0.06,
        "prob_devolucion": 0.045,
        "afinidad_cat": {
            "Golosinas": 0.90, "Bebidas": 0.95, "Almacén": 1.35,
            "Limpieza": 1.30, "Desayuno y Lácteos": 1.15, "Perfumería": 0.80,
        },
    },
    {
        "codigo": "LOC05",
        "nombre": "Sucursal Villa Allende",
        "direccion": "Av. Goycoechea 620, Villa Allende",
        "peso_demanda": 0.68,
        "crecimiento_q": (0.98, 0.95, 0.92),
        "transito_horas": (16.0, 30.0),
        "prob_rechazo": 0.24,
        "prob_devolucion": 0.085,
        "afinidad_cat": {
            "Golosinas": 0.85, "Bebidas": 1.05, "Almacén": 1.10,
            "Limpieza": 1.10, "Desayuno y Lácteos": 0.95, "Perfumería": 0.90,
        },
    },
]

CATEGORIAS_CONFIG = [
    ("Golosinas", "Chocolates, alfajores y confitería"),
    ("Bebidas", "Cervezas, gaseosas y aguas minerales"),
    ("Almacén", "Comestibles secos y básicos de canasta"),
    ("Limpieza", "Detergentes, jabones y desinfectantes"),
    ("Desayuno y Lácteos", "Leches larga vida, café y untables"),
    ("Perfumería", "Higiene personal y cuidado capilar"),
]

# CUITs verificados con algoritmo Módulo 11 de AFIP
PROVEEDORES_CONFIG = [
    ("30-50001091-2", "Arcor S.A.I.C.", "0351-4200000", "pedidos@arcor.com"),
    ("30-50001234-6", "Cervecería y Maltería Quilmes", "011-43440000", "ventas@quilmes.com.ar"),
    ("30-50005678-5", "Molinos Río de la Plata S.A.", "011-43401000", "pedidos@molinos.com.ar"),
    ("30-50109269-6", "Unilever de Argentina S.A.", "011-45551200", "mayorista@unilever.com.ar"),
    ("30-54724164-5", "Mastellone Hnos. S.A.", "0237-4859000", "comercial@laserenisima.com.ar"),
    ("30-61503516-1", "Procter & Gamble Argentina", "011-47082000", "distribucion@pg.com.ar"),
]

# (codigo, nombre, categoria, proveedor_idx, costo, venta, stock_minimo, peso_demanda)
PRODUCTOS_CONFIG = [
    # Golosinas (Arcor - idx 0)
    ("ALF-BON", "Alfajor Bon o Bon Blanco 40g", "Golosinas", 0, 450.0, 980.0, 25, 4.8),
    ("CHO-COF", "Chocolate Cofler Leche 100g", "Golosinas", 0, 920.0, 1950.0, 20, 3.0),
    ("CAR-BUT", "Caramelos Butter Toffees 140g", "Golosinas", 0, 680.0, 1480.0, 15, 1.5),
    ("TUR-ARC", "Turrón de Maní Arcor x10", "Golosinas", 0, 1100.0, 2250.0, 10, 0.55),
    # Bebidas (Quilmes - idx 1)
    ("CER-QUI", "Cerveza Quilmes Clásica 1L", "Bebidas", 1, 1250.0, 2550.0, 30, 5.2),
    ("GAS-PAS", "Gaseosa Paso de los Toros 1.5L", "Bebidas", 1, 950.0, 1980.0, 25, 3.8),
    ("AGU-ECO", "Agua Mineral Eco de los Andes 2L", "Bebidas", 1, 520.0, 1050.0, 25, 2.2),
    ("CER-PAT", "Cerveza Patagonia Amber 730ml", "Bebidas", 1, 1950.0, 3950.0, 10, 0.90),
    # Almacén (Molinos - idx 2)
    ("FID-MAT", "Fideos Spaghetti Matarazzo 500g", "Almacén", 2, 700.0, 1180.0, 30, 3.4),
    ("ACE-COC", "Aceite Cocinero Girasol 900ml", "Almacén", 2, 1350.0, 2150.0, 22, 3.6),
    ("ARR-GAL", "Arroz Gallo Oro 1kg", "Almacén", 2, 1200.0, 1920.0, 20, 1.9),
    ("YER-NOB", "Yerba Mate Nobleza Gaucha 500g", "Almacén", 2, 1400.0, 2450.0, 22, 3.5),
    # Limpieza (Unilever - idx 3)
    ("JAB-ALA", "Jabón Líquido Ala Matic 3L", "Limpieza", 3, 3200.0, 5600.0, 14, 2.7),
    ("DET-CIF", "Detergente Cif Bio-Active 500ml", "Limpieza", 3, 950.0, 1750.0, 18, 2.0),
    ("LIM-VIV", "Suavizante Vivere Lavanda 900ml", "Limpieza", 3, 1150.0, 2100.0, 14, 1.3),
    ("DES-LYF", "Desinfectante Lysoform Aerosol 360ml", "Limpieza", 3, 1800.0, 3250.0, 10, 0.45),
    # Desayuno y Lácteos (Mastellone - idx 4)
    ("LEC-SER", "Leche Larga Vida La Serenísima 1L", "Desayuno y Lácteos", 4, 880.0, 1360.0, 30, 3.9),
    ("DUL-SER", "Dulce de Leche La Serenísima 400g", "Desayuno y Lácteos", 4, 1350.0, 2550.0, 16, 2.1),
    ("MAN-SER", "Manteca La Serenísima 200g", "Desayuno y Lácteos", 4, 1450.0, 2600.0, 14, 1.4),
    ("CAF-DOL", "Café Instantáneo Dolca 170g", "Desayuno y Lácteos", 4, 2900.0, 5200.0, 12, 2.3),
    # Perfumería (P&G - idx 5)
    ("SHA-PAN", "Shampoo Pantene Restauración 400ml", "Perfumería", 5, 2600.0, 5400.0, 12, 2.8),
    ("DES-OLD", "Desodorante Old Spice Fresh 150ml", "Perfumería", 5, 1500.0, 3200.0, 14, 1.8),
    ("PAS-ORA", "Pasta Dental Oral-B 123 90g", "Perfumería", 5, 980.0, 2150.0, 16, 1.5),
    ("AFE-GIL", "Repuesto Gillette Mach3 x4", "Perfumería", 5, 4800.0, 9800.0, 8, 0.40),
]

CLIENTES_EJEMPLO = [
    ("Juan Pérez", "33444555"),
    ("María Gómez", "28111222"),
    ("Carlos Rodríguez", "25666777"),
    ("Lucía Fernández", "36890123"),
    ("Martín López", "31987654"),
    ("Sofía Martínez", "38451209"),
    ("Diego Sánchez", "29345612"),
    ("Valentina Romero", "40112233"),
    ("Nicolás Torres", "34778899"),
    ("Camila Álvarez", "37223344"),
    ("Facundo Díaz", "32556677"),
    ("Julieta Morales", "39667788"),
    ("Consumidor Final", ""),
]

MOTIVOS_RECHAZO = [
    "Precinto cortado y faja de seguridad manipulada durante el traslado.",
    "Precinto roto en descarga; caja con signos de apertura lateral.",
    "Número de precinto ilegible y sello térmico desprendido en viaje.",
    "Precinto violentado al arribo a sucursal; mercadería derivada a merma.",
]

MOTIVOS_DEVOLUCION_APTO = [
    "Cliente cambió de presentación dentro del plazo legal.",
    "Compra duplicada por error; producto cerrado y en perfecto estado.",
    "Cambio de sabor/variante con empaque original intacto.",
]

MOTIVOS_DEVOLUCION_DANADO = [
    "Envase abollado/pinchado detectado al abrir en domicilio.",
    "Producto con sello de fábrica defectuoso; derivado a merma.",
    "Empaque dañado no apto para reventa.",
]

# Estacionalidad mensual (Ene..Sep 2026): tendencia creciente con picos Mar/Jul/Sep
ESTACIONALIDAD_MENSUAL = {
    1: 0.85,
    2: 0.82,
    3: 1.02,
    4: 0.96,
    5: 1.05,
    6: 1.12,
    7: 1.22,
    8: 1.16,
    9: 1.28,
}

DIAS_POR_MES = {
    1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30,
}


def cargar_datos_portafolio(
    contexto: ContextoAplicacion,
    anio: int = 2026,
    semilla: int = 20260930,
    guardar_comprobantes_recientes: bool = True,
) -> dict[str, Any]:
    """
    Siembra un escenario operativo completo de 9 meses (Ene–Sep del `anio` indicado,
    3 trimestres completos) si la base de datos está vacía.

    Es idempotente: si ya existen ubicaciones, devuelve las entidades maestras sin modificar nada.
    """
    if contexto.servicio_maestros.listar_ubicaciones():
        return {
            "cd": contexto.servicio_maestros.obtener_centro_distribucion(),
            "locales": contexto.servicio_maestros.listar_locales(),
            "categorias": contexto.servicio_maestros.listar_categorias(),
            "proveedores": contexto.servicio_maestros.listar_proveedores(),
            "productos": contexto.servicio_maestros.listar_productos(),
        }

    rng = random.Random(semilla)

    # 1. MAESTROS (inicio de año)
    with reloj_simulado(datetime(anio, 1, 2, 8, 0, 0)):
        cd = contexto.servicio_maestros.registrar_ubicacion(
            codigo="CD01",
            nombre="Centro de Distribución Central",
            tipo="CD",
            direccion="Av. Circunvalación Sur 5500, Córdoba",
        )
        locales = []
        perfil_por_local: dict[int, dict[str, Any]] = {}
        for cfg in SUCURSALES_CONFIG:
            loc = contexto.servicio_maestros.registrar_ubicacion(
                codigo=cfg["codigo"],
                nombre=cfg["nombre"],
                tipo="LOCAL",
                direccion=cfg["direccion"],
            )
            locales.append(loc)
            perfil_por_local[loc.id] = cfg  # type: ignore[index]

        categorias: dict[str, Any] = {}
        for nombre_cat, desc_cat in CATEGORIAS_CONFIG:
            categorias[nombre_cat] = contexto.servicio_maestros.registrar_categoria(nombre_cat, desc_cat)

        proveedores = [
            contexto.servicio_maestros.registrar_proveedor(cuit, razon, tel, email)
            for cuit, razon, tel, email in PROVEEDORES_CONFIG
        ]

        productos = []
        meta_producto: dict[int, dict[str, Any]] = {}
        productos_por_proveedor: dict[int, list[Any]] = {p.id: [] for p in proveedores}  # type: ignore[misc]
        for cod, nom, cat_nom, prv_idx, costo, venta, minimo, peso in PRODUCTOS_CONFIG:
            prv = proveedores[prv_idx]
            cat = categorias[cat_nom]
            prod = contexto.servicio_maestros.registrar_producto(
                codigo=cod,
                nombre=nom,
                categoria_id=cat.id,  # type: ignore[arg-type]
                proveedor_id=prv.id,  # type: ignore[arg-type]
                precio_costo=costo,
                precio_venta=venta,
                stock_minimo=minimo,
            )
            productos.append(prod)
            productos_por_proveedor[prv.id].append(prod)  # type: ignore[index]
            meta_producto[prod.id] = {  # type: ignore[index]
                "categoria": cat_nom,
                "peso": peso,
                "costo_base": costo,
                "venta_base": venta,
            }

    contadores = {
        "bulto": 0,
        "precinto": 0,
        "remito": 0,
        "ticket": 0,
        "nc": 0,
        "compras": 0,
        "reposiciones": 0,
        "bultos_rechazados": 0,
        "devoluciones": 0,
    }

    def _abastecer_cd(fecha_oc: datetime, factor_costo: float, multiplicador_cant: float = 1.0) -> None:
        """Emite y recibe órdenes de compra al CD por cada proveedor con faltante o reposición mensual."""
        for prv in proveedores:
            items_oc = []
            for prod in productos_por_proveedor[prv.id]:  # type: ignore[index]
                ex_cd = contexto.servicio_inventario.consultar_existencia(cd.id, prod.id)  # type: ignore[arg-type]
                peso = meta_producto[prod.id]["peso"]  # type: ignore[index]
                objetivo_cd = int((prod.stock_minimo * 6 + peso * 65) * multiplicador_cant)
                if ex_cd.disponible < int(objetivo_cd * 0.65):
                    pedir = max(40, objetivo_cd - ex_cd.disponible)
                    costo_act = round(meta_producto[prod.id]["costo_base"] * factor_costo, 2)  # type: ignore[index]
                    items_oc.append({
                        "producto_id": prod.id,
                        "cantidad": pedir,
                        "precio_costo": costo_act,
                    })
            if not items_oc:
                continue
            with reloj_simulado(fecha_oc):
                oc = contexto.servicio_compras.crear_orden_compra(
                    proveedor_id=prv.id,  # type: ignore[arg-type]
                    items=items_oc,
                    observaciones=f"Abastecimiento CD {fecha_oc.strftime('%Y-%m')} - {prv.razon_social}",
                )
            with reloj_simulado(fecha_oc + timedelta(hours=rng.randint(14, 36))):
                contexto.servicio_compras.recibir_orden_compra(oc.id)  # type: ignore[arg-type]
            contadores["compras"] += 1

    def _despachar_reposicion(
        local: Any,
        fecha_sol: datetime,
        items_solicitados: list[dict[str, int]],
        forzar_rechazo: bool | None = None,
        cerrar_parcial: bool = False,
        dejar_en_transito: bool = False,
    ) -> None:
        """Ejecuta el circuito completo Reposición -> Bultos -> Precinto -> Remito -> Recepción."""
        if not items_solicitados:
            return
        perfil = perfil_por_local[local.id]
        with reloj_simulado(fecha_sol):
            orden = contexto.servicio_reposicion.crear_orden_reposicion(
                destino_local_id=local.id,
                items=items_solicitados,
                observaciones=f"Reposición {fecha_sol.strftime('%Y-%m')} {local.nombre}",
            )
            contadores["reposiciones"] += 1

        # Determinar cantidades efectivamente armables según disponibilidad en CD
        items_a_armar: list[dict[str, int]] = []
        hubo_recorte = False
        for idx, it in enumerate(items_solicitados):
            disp_cd = contexto.servicio_inventario.consultar_existencia(cd.id, it["producto_id"]).disponible  # type: ignore[arg-type]
            cant = min(it["cantidad"], disp_cd)
            if cerrar_parcial and idx < max(2, len(items_solicitados) // 2) and cant >= 6:
                cant = max(2, int(cant * 0.65))
                hubo_recorte = True
            elif cant < it["cantidad"]:
                hubo_recorte = True
            if cant > 0:
                items_a_armar.append({"producto_id": it["producto_id"], "cantidad": cant})

        if not items_a_armar:
            with reloj_simulado(fecha_sol + timedelta(hours=2)):
                contexto.servicio_reposicion.cancelar_orden(orden.id, "Sin stock disponible en CD")  # type: ignore[arg-type]
            return

        # Dividir en 2 bultos cuando el envío tiene varios productos (más realista en logística)
        grupos = [items_a_armar]
        if len(items_a_armar) >= 6 and not dejar_en_transito:
            mitad = len(items_a_armar) // 2
            grupos = [items_a_armar[:mitad], items_a_armar[mitad:]]

        bulto_ids = []
        fecha_armado = fecha_sol + timedelta(hours=rng.randint(2, 5))
        with reloj_simulado(fecha_armado):
            for grupo in grupos:
                contadores["bulto"] += 1
                contadores["precinto"] += 1
                bulto = contexto.servicio_logistica.empaquetar_bulto(
                    codigo=f"BUL-{contadores['bulto']:05d}",
                    origen_id=cd.id,  # type: ignore[arg-type]
                    destino_id=local.id,
                    items=grupo,
                    orden_reposicion_id=orden.id,
                )
                contexto.servicio_logistica.precintar_bulto(
                    bulto.id,  # type: ignore[arg-type]
                    f"PREC-{contadores['precinto']:05d}",
                )
                bulto_ids.append(bulto.id)

        fecha_despacho = fecha_armado + timedelta(hours=rng.randint(1, 3))
        with reloj_simulado(fecha_despacho):
            contadores["remito"] += 1
            remito = contexto.servicio_logistica.emitir_remito_despacho(
                numero=f"RMT-{contadores['remito']:05d}",
                origen_id=cd.id,  # type: ignore[arg-type]
                destino_id=local.id,
                bulto_ids=bulto_ids,
                observaciones=f"Despacho programado a {local.nombre}",
            )
            contexto.servicio_logistica.despachar_remito(remito.id)  # type: ignore[arg-type]

        if dejar_en_transito:
            return

        h_min, h_max = perfil["transito_horas"]
        horas_viaje = round(rng.uniform(h_min, h_max), 2)
        fecha_llegada = fecha_despacho + timedelta(hours=horas_viaje)

        for idx_b, b_id in enumerate(bulto_ids):
            if forzar_rechazo is not None and idx_b == len(bulto_ids) - 1:
                rechazado = forzar_rechazo
            else:
                rechazado = (idx_b == len(bulto_ids) - 1) and (rng.random() < perfil["prob_rechazo"])

            with reloj_simulado(fecha_llegada):
                contexto.servicio_logistica.registrar_recepcion_bulto(b_id)
            with reloj_simulado(fecha_llegada + timedelta(minutes=rng.randint(15, 45))):
                if rechazado:
                    contadores["bultos_rechazados"] += 1
                    contexto.servicio_logistica.verificar_recepcion_bulto(
                        bulto_id=b_id,
                        precinto_intacto=False,
                        motivo=rng.choice(MOTIVOS_RECHAZO),
                    )
                else:
                    contexto.servicio_logistica.verificar_recepcion_bulto(
                        bulto_id=b_id,
                        precinto_intacto=True,
                        motivo=f"Precinto intacto y mercadería conforme en {local.nombre}.",
                    )

        if hubo_recorte:
            with reloj_simulado(fecha_llegada + timedelta(hours=2)):
                try:
                    contexto.servicio_logistica.cerrar_orden_con_faltante(
                        orden.id,  # type: ignore[arg-type]
                        "Cierre administrativo por faltante parcial en CD al momento del despacho.",
                    )
                except ErrorNegocio:
                    pass

    # Suprimimos escritura en disco de los ~550 archivos .txt históricos antiguos
    # (en el último mes opcionalmente emitimos una muestra limpia en disco) y agrupamos
    # toda la carga en una transacción externa para máxima velocidad y atomicidad.
    with contexto.conexion.transaccion(), EmisorComprobantes.sin_guardar_archivos():
        # Compra inicial fuerte de apertura (2 de enero)
        _abastecer_cd(datetime(anio, 1, 2, 10, 0, 0), factor_costo=1.0, multiplicador_cant=1.35)

        # Stock inicial en las 5 sucursales (3 de enero) para arrancar con inventario completo
        for idx_loc, loc in enumerate(locales):
            perfil = perfil_por_local[loc.id]
            items_init = []
            for prod in productos:
                cat = meta_producto[prod.id]["categoria"]
                peso = meta_producto[prod.id]["peso"]
                af = perfil["afinidad_cat"][cat]
                cant = max(14, int((prod.stock_minimo * 1.6 + peso * 10) * perfil["peso_demanda"] * af * 0.55))
                items_init.append({"producto_id": prod.id, "cantidad": cant})
            _despachar_reposicion(
                loc,
                datetime(anio, 1, 3, 8 + idx_loc, 0, 0),
                items_init,
                forzar_rechazo=False,
            )

        # Bucle mensual: 9 meses completos (Enero .. Septiembre 2026)
        ventas_por_mes_local: list[tuple[Any, datetime, Any]] = []
        medios_base = ["EFECTIVO", "TARJETA_DEBITO", "TRANSFERENCIA_QR", "TARJETA_CREDITO"]

        for mes in range(1, 10):
            trimestre_idx = (mes - 1) // 3  # 0=Q1, 1=Q2, 2=Q3
            factor_est = ESTACIONALIDAD_MENSUAL[mes]
            dias_mes = DIAS_POR_MES[mes]

            # Actualización gradual de precios de costo/venta entre trimestres (realismo comercial)
            factor_precio = 1.0 + trimestre_idx * 0.05
            if mes in (4, 7):
                with reloj_simulado(datetime(anio, mes, 1, 8, 30, 0)):
                    for prod in productos:
                        nuevo_costo = round(meta_producto[prod.id]["costo_base"] * factor_precio, 2)
                        nueva_venta = round(meta_producto[prod.id]["venta_base"] * factor_precio, 2)
                        contexto.servicio_maestros.actualizar_producto(
                            prod.id, nuevo_costo, nueva_venta, prod.stock_minimo
                        )

            # Abastecimiento mensual del CD (día 2 y refuerzo día 16)
            _abastecer_cd(datetime(anio, mes, 2, 9, 0, 0), factor_costo=factor_precio, multiplicador_cant=1.15)
            _abastecer_cd(datetime(anio, mes, 16, 9, 0, 0), factor_costo=factor_precio, multiplicador_cant=1.05)

            # Reposiciones quincenales de locales (días 4 y 18), excepto mes 1 día 4 (ya se hizo el 3)
            dias_rep = [18] if mes == 1 else [4, 18]
            for dia_rep in dias_rep:
                for idx_loc, loc in enumerate(locales):
                    perfil = perfil_por_local[loc.id]
                    items_rep = []
                    for prod in productos:
                        ex = contexto.servicio_inventario.consultar_existencia(loc.id, prod.id)
                        cat = meta_producto[prod.id]["categoria"]
                        peso = meta_producto[prod.id]["peso"]
                        af = perfil["afinidad_cat"][cat]
                        objetivo = int((prod.stock_minimo * 1.9 + peso * 10) * perfil["peso_demanda"] * af * 0.55)
                        # En septiembre (último mes), dejar intencionalmente 2-3 productos sin reponer
                        # en LOC02 y LOC05 para generar alertas reales de quiebre/stock crítico,
                        # y sobrestockear 2 SKUs lentos en LOC01/LOC04.
                        if mes == 9 and dia_rep == 18:
                            if loc.codigo in ("LOC02", "LOC05") and prod.codigo in ("CER-QUI", "ALF-BON", "LEC-SER"):
                                continue
                            if loc.codigo in ("LOC01", "LOC04") and prod.codigo in ("AFE-GIL", "DES-LYF", "TUR-ARC"):
                                objetivo = max(objetivo, 55)
                        if ex.disponible < int(objetivo * 0.72):
                            pedir = max(8, objetivo - ex.disponible)
                            items_rep.append({"producto_id": prod.id, "cantidad": pedir})

                    # Garantizar cierres parciales con faltante a lo largo del año (Fill Rate realista)
                    es_parcial = (
                        (loc.codigo == "LOC05" and dia_rep == 4 and mes in (3, 5, 7, 9))
                        or (loc.codigo == "LOC02" and dia_rep == 4 and mes in (4, 8))
                        or (loc.codigo == "LOC04" and dia_rep == 4 and mes in (6, 9))
                        or (loc.codigo == "LOC03" and dia_rep == 4 and mes == 7)
                    )
                    # Garantizar rechazos representativos en LOC05 y LOC02 + variedad por mes
                    forzar_rec: bool | None = None
                    if loc.codigo == "LOC05" and dia_rep == 4 and mes in (2, 4, 6, 8):
                        forzar_rec = True
                    elif loc.codigo == "LOC02" and dia_rep == 4 and mes in (3, 7):
                        forzar_rec = True
                    elif loc.codigo == "LOC04" and dia_rep == 4 and mes == 5:
                        forzar_rec = True

                    _despachar_reposicion(
                        loc,
                        datetime(anio, mes, dia_rep, 8 + idx_loc, 15, 0),
                        items_rep,
                        forzar_rechazo=forzar_rec,
                        cerrar_parcial=es_parcial,
                    )

            # Ventas del mes en las 5 sucursales
            # Evolución del mix de pagos: QR y crédito crecen del Q1 al Q3
            pesos_medios = [
                max(0.18, 0.34 - trimestre_idx * 0.05),   # EFECTIVO
                0.28,                                      # TARJETA_DEBITO
                0.20 + trimestre_idx * 0.04,               # TRANSFERENCIA_QR
                0.18 + trimestre_idx * 0.01,               # TARJETA_CREDITO
            ]

            for loc in locales:
                perfil = perfil_por_local[loc.id]
                mult_q = perfil["crecimiento_q"][trimestre_idx]
                cant_ventas_mes = max(6, int(round(10.5 * perfil["peso_demanda"] * factor_est * mult_q)))

                # Construir pesos por producto según afinidad del local
                pesos_prod = [
                    meta_producto[p.id]["peso"] * perfil["afinidad_cat"][meta_producto[p.id]["categoria"]]
                    for p in productos
                ]

                dias_ordenados = sorted(rng.randint(1, dias_mes) for _ in range(cant_ventas_mes))
                for dia in dias_ordenados:
                    hora = rng.randint(9, 20)
                    minuto = rng.randint(0, 59)
                    fecha_venta = datetime(anio, mes, dia, hora, minuto, rng.randint(0, 59))

                    # Elegir 1 a 4 productos con stock disponible en este local
                    n_items = rng.choices([1, 2, 3, 4], weights=[0.28, 0.38, 0.24, 0.10], k=1)[0]
                    elegidos = rng.choices(productos, weights=pesos_prod, k=n_items + 2)
                    items_venta: list[dict[str, int]] = []
                    vistos: set[int] = set()
                    for prod in elegidos:
                        if prod.id in vistos or len(items_venta) >= n_items:
                            continue
                        disp = contexto.servicio_inventario.consultar_existencia(loc.id, prod.id).disponible
                        if disp <= 0:
                            continue
                        vistos.add(prod.id)
                        max_cant = min(disp, 6 if meta_producto[prod.id]["peso"] >= 3.0 else 3)
                        if loc.codigo == "LOC03":
                            max_cant = min(disp, max_cant + 1)
                        cant = rng.randint(1, max(1, max_cant))
                        items_venta.append({"producto_id": prod.id, "cantidad": cant})

                    if not items_venta:
                        continue

                    # Calcular subtotal estimado para efectivo
                    subtotal_est = sum(
                        contexto.producto_dao.obtener_por_id(it["producto_id"]).precio_venta * it["cantidad"]  # type: ignore[union-attr]
                        for it in items_venta
                    )
                    medio = rng.choices(medios_base, weights=pesos_medios, k=1)[0]
                    datos_pago = _armar_datos_pago(medio, subtotal_est, rng, contadores["ticket"] + 1)
                    cliente_nom, cliente_dni = rng.choice(CLIENTES_EJEMPLO)

                    contadores["ticket"] += 1
                    comprobante = f"TIK-{contadores['ticket']:05d}"

                    with reloj_simulado(fecha_venta):
                        venta, _ = contexto.servicio_ventas.registrar_venta(
                            numero_comprobante=comprobante,
                            local_id=loc.id,
                            items=items_venta,
                            tipo_medio_pago=medio,
                            datos_pago=datos_pago,
                            cliente_nombre=cliente_nom,
                            cliente_dni=cliente_dni,
                        )
                    ventas_por_mes_local.append((venta, fecha_venta, loc))

                    # Devolución eventual dentro de 2 a 12 días (manteniendo dentro del mes o hasta fin de Sep)
                    if rng.random() < perfil["prob_devolucion"]:
                        fecha_dev = fecha_venta + timedelta(days=rng.randint(2, 12), hours=rng.randint(1, 5))
                        limite_fin = datetime(anio, 9, 30, 18, 0, 0)
                        if fecha_dev <= limite_fin:
                            det = rng.choice(venta.detalles)
                            cant_dev = rng.randint(1, max(1, min(det.cantidad, 2)))
                            es_danado = rng.random() < 0.32
                            condicion = (
                                CondicionProductoDevuelto.DANADO_DEFECTUOSO.value
                                if es_danado
                                else CondicionProductoDevuelto.APTO_PARA_VENTA.value
                            )
                            motivo_it = rng.choice(
                                MOTIVOS_DEVOLUCION_DANADO if es_danado else MOTIVOS_DEVOLUCION_APTO
                            )
                            contadores["nc"] += 1
                            with reloj_simulado(fecha_dev):
                                try:
                                    contexto.servicio_devoluciones.registrar_devolucion(
                                        numero_nota_credito=f"NC-{contadores['nc']:05d}",
                                        numero_comprobante_venta=venta.numero_comprobante,
                                        items_a_devolver=[
                                            {
                                                "producto_id": det.producto_id,
                                                "cantidad": cant_dev,
                                                "condicion": condicion,
                                                "motivo": motivo_it,
                                            }
                                        ],
                                        motivo_general="Devolución registrada en mostrador dentro del plazo legal",
                                    )
                                    contadores["devoluciones"] += 1
                                except ErrorNegocio:
                                    pass

        # ------------------------------------------------------------------
        # Estado operativo vivo al cierre de Septiembre 2026:
        #   - 2 bultos EN TRÁNSITO (para que el balde en_transito tenga valor real)
        #   - 1 bulto PRECINTADO / RESERVADO en CD (para que el balde reservado tenga valor real)
        # ------------------------------------------------------------------
        _despachar_reposicion(
            locales[1],  # Nueva Córdoba
            datetime(anio, 9, 29, 10, 0, 0),
            [
                {"producto_id": productos[0].id, "cantidad": 25},
                {"producto_id": productos[4].id, "cantidad": 20},
            ],
            dejar_en_transito=True,
        )
        _despachar_reposicion(
            locales[4],  # Villa Allende
            datetime(anio, 9, 30, 8, 30, 0),
            [
                {"producto_id": productos[8].id, "cantidad": 20},
                {"producto_id": productos[16].id, "cantidad": 24},
            ],
            dejar_en_transito=True,
        )

        # 1 bulto precintado en el CD listo para despachar (stock RESERVADO)
        with reloj_simulado(datetime(anio, 9, 30, 15, 0, 0)):
            orden_pend = contexto.servicio_reposicion.crear_orden_reposicion(
                destino_local_id=locales[2].id,
                items=[
                    {"producto_id": productos[20].id, "cantidad": 15},
                    {"producto_id": productos[19].id, "cantidad": 12},
                ],
                observaciones="Reposición preparada de fin de mes para Sucursal Cerro",
            )
            contadores["reposiciones"] += 1
            contadores["bulto"] += 1
            contadores["precinto"] += 1
            b_res = contexto.servicio_logistica.empaquetar_bulto(
                codigo=f"BUL-{contadores['bulto']:05d}",
                origen_id=cd.id,  # type: ignore[arg-type]
                destino_id=locales[2].id,
                items=[
                    {"producto_id": productos[20].id, "cantidad": 15},
                    {"producto_id": productos[19].id, "cantidad": 12},
                ],
                orden_reposicion_id=orden_pend.id,
            )
            contexto.servicio_logistica.precintar_bulto(
                b_res.id,  # type: ignore[arg-type]
                f"PREC-{contadores['precinto']:05d}",
            )

    # Emitir una muestra limpia de comprobantes recientes en disco (últimos 3 tickets) si se solicitó
    if guardar_comprobantes_recientes and ventas_por_mes_local:
        nombres_prod = {p.id: p.nombre for p in productos}
        for venta, _, loc in ventas_por_mes_local[-3:]:
            EmisorComprobantes.emitir_ticket_venta(venta, loc.nombre, nombres_prod, guardar_archivo=True)

    return {
        "cd": cd,
        "locales": locales,
        "categorias": list(categorias.values()),
        "proveedores": proveedores,
        "productos": productos,
        "periodo": {"desde": f"{anio}-01-01", "hasta": f"{anio}-09-30", "meses": 9, "trimestres": 3},
        "metricas_carga": {
            "ventas": contadores["ticket"],
            "devoluciones": contadores["devoluciones"],
            "ordenes_compra": contadores["compras"],
            "ordenes_reposicion": contadores["reposiciones"],
            "bultos": contadores["bulto"],
            "bultos_rechazados": contadores["bultos_rechazados"],
            "remitos": contadores["remito"],
        },
    }


def _armar_datos_pago(
    medio: str,
    subtotal: float,
    rng: random.Random,
    nro: int,
) -> dict[str, Any]:
    if medio == "EFECTIVO":
        # Redondeo hacia arriba en billetes de 1000
        entregado = float(((int(subtotal) // 1000) + 1) * 1000)
        return {"monto_recibido": max(subtotal, entregado)}
    if medio == "TARJETA_DEBITO":
        return {
            "ultimos_4_digitos": f"{rng.randint(1000, 9999)}",
            "terminal": f"POS-{rng.randint(1, 4):02d}",
            "nro_cupon": f"D{nro:05d}",
        }
    if medio == "TARJETA_CREDITO":
        cuotas = rng.choices([1, 3, 6], weights=[0.42, 0.40, 0.18], k=1)[0]
        return {
            "cuotas": cuotas,
            "ultimos_4_digitos": f"{rng.randint(1000, 9999)}",
            "nro_cupon": f"C{nro:05d}",
        }
    return {
        "comprobante_transferencia": f"QR-{nro:06d}-{rng.randint(10, 99)}",
        "billetera": rng.choice(["Mercado Pago", "MODO", "Cuenta DNI", "Naranja X"]),
    }
