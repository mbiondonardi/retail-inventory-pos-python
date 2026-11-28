"""
utilidades.py
=============
Funciones chiquitas de uso general (fechas y formato de moneda) que usan varias capas.
Las juntamos acá para no repetir el mismo código en muchos archivos (principio DRY:
"Don't Repeat Yourself").
"""

from contextlib import contextmanager
from datetime import datetime
from typing import Iterator

from app.config import FORMATO_FECHA_HORA

_RELOJ_SIMULADO: datetime | None = None


def ahora() -> datetime:
    """Devuelve la fecha y hora actual SIN microsegundos (o la del reloj simulado si está activo)."""
    if _RELOJ_SIMULADO is not None:
        return _RELOJ_SIMULADO.replace(microsecond=0)
    return datetime.now().replace(microsecond=0)


@contextmanager
def reloj_simulado(instante: datetime) -> Iterator[None]:
    """Fija temporalmente el reloj del sistema (usado para sembrar datos históricos coherentes)."""
    global _RELOJ_SIMULADO
    anterior = _RELOJ_SIMULADO
    _RELOJ_SIMULADO = instante.replace(microsecond=0)
    try:
        yield
    finally:
        _RELOJ_SIMULADO = anterior


def fecha_a_texto(fecha: datetime | None) -> str | None:
    """Convierte un datetime de Python al texto que guardamos en SQLite."""
    if fecha is None:
        return None
    return fecha.strftime(FORMATO_FECHA_HORA)


def texto_a_fecha(texto: str | datetime | None) -> datetime | None:
    """Hace el camino inverso: del texto guardado en SQLite a un datetime de Python."""
    if texto is None or texto == "":
        return None
    if isinstance(texto, datetime):
        # Si ya es datetime no hay nada que convertir.
        return texto
    return datetime.strptime(texto, FORMATO_FECHA_HORA)


def formatear_moneda(valor: float | None) -> str:
    """
    Formatea un número como moneda argentina: 1234.5 -> '$ 1.234,50'.
    Truco: Python formatea con coma para miles y punto para decimales (estilo inglés),
    entonces intercambiamos los caracteres usando un comodín 'X'.
    """
    if valor is None:
        valor = 0.0
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"$ {texto}"
