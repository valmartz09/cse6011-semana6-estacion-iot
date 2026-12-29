"""Servidor FastMCP de la estación meteorológica IoT (BIU, Ibagué).

Lee solo los endpoints públicos de la API en AWS Elastic Beanstalk.
No usa claves ni tokens, así que es seguro publicarlo en GitHub y en Prefect Horizon.

Umbrales de tolerancia humana (definidos por la autora del proyecto):
- Temperatura fuera de rango: menor a 10 °C o mayor a 35 °C.
- Humedad fuera de rango: menor a 20 % o mayor a 85 %.
"""

import os
from datetime import date
from typing import Optional

import httpx
from fastmcp import FastMCP

BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://estacion-api-env.eba-wdns82bm.us-east-2.elasticbeanstalk.com",
).rstrip("/")

UMBRALES = {"temp_min": 10.0, "temp_max": 35.0, "hum_min": 20.0, "hum_max": 85.0}
UNIDAD_TEMP = "°C"
UNIDAD_HUM = "%"
UNIDAD_PRES = "hPa"
PAGINA_MAX = 200     # límite máximo que acepta la API por página
MAX_PAGINAS = 50     # tope de seguridad: 10 000 registros por consulta
ZONA_NOTA = "Datos medidos por el sensor BME280. No son predicciones meteorológicas."

mcp = FastMCP("Estación IoT BIU")


def _get(ruta: str, params: dict) -> object:
    limpios = {k: v for k, v in params.items() if v is not None}
    with httpx.Client(timeout=20) as cliente:
        respuesta = cliente.get(BASE_URL + ruta, params=limpios)
    respuesta.raise_for_status()
    return respuesta.json()


def _periodo(fecha_inicio: Optional[date], fecha_fin: Optional[date]) -> dict:
    return {
        "fecha_inicio": fecha_inicio.isoformat() if fecha_inicio else None,
        "fecha_fin": fecha_fin.isoformat() if fecha_fin else None,
    }


def _todas_las_lecturas(sensor_id: int, fecha_inicio, fecha_fin) -> tuple[list, int, bool]:
    """Recorre todas las páginas del historial del periodo pedido."""
    registros, pagina, truncado = [], 1, False
    while True:
        datos = _get("/api/lecturas", {
            "sensor_id": sensor_id,
            "fecha_inicio": fecha_inicio.isoformat() if fecha_inicio else None,
            "fecha_fin": fecha_fin.isoformat() if fecha_fin else None,
            "pagina": pagina,
            "limite": PAGINA_MAX,
        })
        registros.extend(datos["items"])
        total = datos["total"] or 0
        if len(registros) >= total or not datos["items"]:
            break
        if pagina >= MAX_PAGINAS:
            truncado = True
            break
        pagina += 1
    return registros, total, truncado


def _estadistica(valores: list[float]) -> Optional[dict]:
    if not valores:
        return None
    return {
        "promedio": round(sum(valores) / len(valores), 2),
        "minimo": min(valores),
        "maximo": max(valores),
        "n_valores": len(valores),
    }


@mcp.tool()
def ultima_lectura(sensor_id: int = 1) -> dict:
    """Última lectura registrada por el dispositivo, con temperatura, humedad y presión y sus unidades."""
    fila = _get("/api/lecturas/ultima", {"sensor_id": sensor_id})
    if not fila:
        return {"dispositivo": sensor_id, "registros": 0,
                "mensaje": "No hay lecturas registradas para este dispositivo.", "nota": ZONA_NOTA}
    return {
        "dispositivo": sensor_id,
        "registros": 1,
        "fecha_hora": fila["created_at"],
        "temperatura": {"valor": fila["temp"], "unidad": UNIDAD_TEMP},
        "humedad": {"valor": fila["humedad"], "unidad": UNIDAD_HUM},
        "presion": {"valor": fila["presion"], "unidad": UNIDAD_PRES},
        "nota": ZONA_NOTA,
    }


@mcp.tool()
def historial(sensor_id: int = 1, fecha_inicio: Optional[date] = None,
              fecha_fin: Optional[date] = None, pagina: int = 1, limite: int = 25) -> dict:
    """Historial de lecturas de un dispositivo en un rango de fechas, paginado (máximo 200 por página)."""
    datos = _get("/api/lecturas", {
        "sensor_id": sensor_id,
        "fecha_inicio": fecha_inicio.isoformat() if fecha_inicio else None,
        "fecha_fin": fecha_fin.isoformat() if fecha_fin else None,
        "pagina": pagina,
        "limite": min(limite, PAGINA_MAX),
    })
    total = datos["total"] or 0
    return {
        "dispositivo": sensor_id,
        "periodo": _periodo(fecha_inicio, fecha_fin),
        "unidades": {"temperatura": UNIDAD_TEMP, "humedad": UNIDAD_HUM, "presion": UNIDAD_PRES},
        "registros_totales": total,
        "registros_en_pagina": len(datos["items"]),
        "pagina": pagina,
        "vacio": total == 0,
        "mensaje": "No hay lecturas en el periodo solicitado." if total == 0 else None,
        "items": datos["items"],
        "nota": ZONA_NOTA,
    }


@mcp.tool()
def estadisticas(sensor_id: int = 1, fecha_inicio: Optional[date] = None,
                 fecha_fin: Optional[date] = None) -> dict:
    """Promedio, mínimo y máximo de temperatura y humedad en un periodo, calculados sobre todos los registros."""
    registros, total, truncado = _todas_las_lecturas(sensor_id, fecha_inicio, fecha_fin)
    temps = [r["temp"] for r in registros if r["temp"] is not None]
    hums = [r["humedad"] for r in registros if r["humedad"] is not None]
    return {
        "dispositivo": sensor_id,
        "periodo": _periodo(fecha_inicio, fecha_fin),
        "registros": total,
        "vacio": total == 0,
        "mensaje": "No hay lecturas en el periodo solicitado." if total == 0 else None,
        "temperatura": {"unidad": UNIDAD_TEMP, **(_estadistica(temps) or {})},
        "humedad": {"unidad": UNIDAD_HUM, **(_estadistica(hums) or {})},
        "resultado_truncado": truncado,
        "nota": ZONA_NOTA,
    }


@mcp.tool()
def lecturas_fuera_de_umbral(sensor_id: int = 1, fecha_inicio: Optional[date] = None,
                             fecha_fin: Optional[date] = None) -> dict:
    """Lecturas fuera de los umbrales de tolerancia humana: temperatura <10 o >35 °C, humedad <20 o >85 %."""
    registros, total, truncado = _todas_las_lecturas(sensor_id, fecha_inicio, fecha_fin)
    alertas = []
    for r in registros:
        motivos = []
        if r["temp"] is not None and (r["temp"] < UMBRALES["temp_min"] or r["temp"] > UMBRALES["temp_max"]):
            motivos.append(f"temperatura {r['temp']} {UNIDAD_TEMP} fuera de [{UMBRALES['temp_min']}, {UMBRALES['temp_max']}]")
        if r["humedad"] is not None and (r["humedad"] < UMBRALES["hum_min"] or r["humedad"] > UMBRALES["hum_max"]):
            motivos.append(f"humedad {r['humedad']} {UNIDAD_HUM} fuera de [{UMBRALES['hum_min']}, {UMBRALES['hum_max']}]")
        if motivos:
            alertas.append({"fecha_hora": r["created_at"], "temperatura": r["temp"],
                            "humedad": r["humedad"], "motivos": motivos})
    return {
        "dispositivo": sensor_id,
        "periodo": _periodo(fecha_inicio, fecha_fin),
        "umbrales": {"temperatura_min": UMBRALES["temp_min"], "temperatura_max": UMBRALES["temp_max"],
                     "humedad_min": UMBRALES["hum_min"], "humedad_max": UMBRALES["hum_max"]},
        "registros_revisados": total,
        "registros_fuera_de_umbral": len(alertas),
        "vacio": total == 0,
        "mensaje": "No hay lecturas en el periodo solicitado." if total == 0 else None,
        "alertas": alertas,
        "resultado_truncado": truncado,
        "nota": ZONA_NOTA,
    }


@mcp.tool()
def serie_temporal(sensor_id: int = 1, fecha_inicio: Optional[date] = None,
                   fecha_fin: Optional[date] = None) -> dict:
    """Serie de tiempo ordenada de temperatura y humedad para graficar, con fecha y hora de cada lectura."""
    registros, total, truncado = _todas_las_lecturas(sensor_id, fecha_inicio, fecha_fin)
    puntos = [{"fecha_hora": r["created_at"], "temperatura": r["temp"], "humedad": r["humedad"]}
              for r in sorted(registros, key=lambda r: r["created_at"])]
    return {
        "dispositivo": sensor_id,
        "periodo": _periodo(fecha_inicio, fecha_fin),
        "unidades": {"temperatura": UNIDAD_TEMP, "humedad": UNIDAD_HUM},
        "registros": total,
        "vacio": total == 0,
        "mensaje": "No hay lecturas en el periodo solicitado." if total == 0 else None,
        "puntos": puntos,
        "resultado_truncado": truncado,
        "nota": ZONA_NOTA,
    }


@mcp.tool()
def promedios_diarios(sensor_id: int = 1, fecha_inicio: Optional[date] = None,
                      fecha_fin: Optional[date] = None) -> dict:
    """Promedio diario de temperatura y humedad (día según zona horaria de Bogotá)."""
    datos = _get("/api/lecturas/promedios", {
        "sensor_id": sensor_id,
        "fecha_inicio": fecha_inicio.isoformat() if fecha_inicio else None,
        "fecha_fin": fecha_fin.isoformat() if fecha_fin else None,
    })
    return {
        "dispositivo": sensor_id,
        "periodo": _periodo(fecha_inicio, fecha_fin),
        "unidades": {"temperatura": UNIDAD_TEMP, "humedad": UNIDAD_HUM},
        "dias": len(datos),
        "vacio": len(datos) == 0,
        "mensaje": "No hay lecturas en el periodo solicitado." if not datos else None,
        "promedios": datos,
        "nota": ZONA_NOTA,
    }


@mcp.tool()
def datos_reporte(sensor_id: int = 1, fecha_inicio: Optional[date] = None,
                  fecha_fin: Optional[date] = None) -> dict:
    """Resumen completo para el informe: última lectura, estadísticas, alertas y serie para gráficas."""
    registros, total, truncado = _todas_las_lecturas(sensor_id, fecha_inicio, fecha_fin)
    temps = [r["temp"] for r in registros if r["temp"] is not None]
    hums = [r["humedad"] for r in registros if r["humedad"] is not None]
    fuera = sum(
        1 for r in registros
        if (r["temp"] is not None and (r["temp"] < UMBRALES["temp_min"] or r["temp"] > UMBRALES["temp_max"]))
        or (r["humedad"] is not None and (r["humedad"] < UMBRALES["hum_min"] or r["humedad"] > UMBRALES["hum_max"]))
    )
    ultima = _get("/api/lecturas/ultima", {"sensor_id": sensor_id})
    return {
        "dispositivo": sensor_id,
        "periodo": _periodo(fecha_inicio, fecha_fin),
        "unidades": {"temperatura": UNIDAD_TEMP, "humedad": UNIDAD_HUM, "presion": UNIDAD_PRES},
        "registros": total,
        "vacio": total == 0,
        "mensaje": "No hay lecturas en el periodo solicitado." if total == 0 else None,
        "ultima_lectura": ultima,
        "temperatura": {"unidad": UNIDAD_TEMP, **(_estadistica(temps) or {})},
        "humedad": {"unidad": UNIDAD_HUM, **(_estadistica(hums) or {})},
        "umbrales": UMBRALES,
        "registros_fuera_de_umbral": fuera,
        "resultado_truncado": truncado,
        "nota": ZONA_NOTA,
    }


if __name__ == "__main__":
    mcp.run()
