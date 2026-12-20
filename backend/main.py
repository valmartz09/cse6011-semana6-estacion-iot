import base64
import hashlib
import hmac
import json
import os
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, parse_qs
from typing import Literal
from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, SecretStr, create_model

from modelo import DatosSensor

load_dotenv()
url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
key = os.getenv("SUPABASE_KEY", "").strip()
service_key = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
JWT_SECRET = os.getenv("JWT_SECRET", "").strip()
parts = urlsplit(url)
if (parts.scheme != "https" or not parts.hostname or parts.path or parts.query
        or parts.fragment or parts.username or not key.startswith("sb_publishable_")
        or "REEMPLAZAR" in key):
    raise RuntimeError("Revise SUPABASE_URL y SUPABASE_KEY en .env. Use la clave publicable.")
if not service_key.startswith("sb_secret_") or "REEMPLAZAR" in service_key:
    raise RuntimeError("Revise SUPABASE_SERVICE_KEY en .env. Use la clave secret de Supabase (sb_secret_...).")
if not JWT_SECRET:
    raise RuntimeError("Falta JWT_SECRET en .env.")

app = FastAPI(title="BIU | Estación Meteorológica", version="1.0.0", description="API para consultar y registrar datos de la estación meteorológica de la Universidad de Ibagué.",)
http = httpx.Client(timeout=10, trust_env=False)

CREAR, LEER, ACTUALIZAR = "lecturas:crear", "lecturas:leer", "lecturas:actualizar"


@app.get("/")
def estado():
    return {"estado": "API iniciada", "docs": "/docs"}


class Credenciales(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: SecretStr = Field(min_length=1, max_length=4096)


class Sesion(BaseModel):
    access_token: str = Field(min_length=1)
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


@app.post("/api/login", tags=["Autenticación"], response_model=Sesion,
          summary="Iniciar sesión con el correo y contraseña de Supabase",
          openapi_extra={"requestBody": {"required": True, "content": {
              "application/json": {"schema": Credenciales.model_json_schema(),
                                   "example": {"email": "usuario@example.com", "password": "tu contraseña"}}
          }}})
async def login(request: Request, response: Response):
    """Recibe JSON. Authorize también puede enviar el correo como username en un formulario."""
    tipo = request.headers.get("content-type", "").split(";")[0].lower().strip()
    try:
        if tipo == "application/json":
            datos = await request.json()
        elif tipo == "application/x-www-form-urlencoded":
            form = parse_qs((await request.body()).decode(), max_num_fields=16)
            datos = {"email": form["username"][0], "password": form["password"][0]}
        else:
            raise HTTPException(415, "Use JSON o formulario de autorización")
        cred = Credenciales.model_validate(datos)
    except (ValueError, KeyError):
        raise HTTPException(422, "Revise el correo y la contraseña enviados") from None

    try:
        r = await run_in_threadpool(
            http.post, url + "/auth/v1/token?grant_type=password",
            headers={"apikey": key},
            json={"email": cred.email.strip(), "password": cred.password.get_secret_value()}
        )
        if r.status_code == 429:
            raise HTTPException(429, "Espere antes de volver a intentarlo")
        if r.status_code in (400, 401, 403, 422):
            raise HTTPException(401, "No se pudo iniciar sesión. Revise sus credenciales y la confirmación del correo.")
        if not r.is_success:
            raise HTTPException(502, "Supabase Auth no disponible")
        sesion = Sesion.model_validate(r.json())
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Respuesta de Supabase Auth no disponible") from None
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return sesion


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _b64_leer(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def _firma(texto: str) -> str:
    return _b64(hmac.new(JWT_SECRET.encode(), texto.encode(), hashlib.sha256).digest())


def firmar_jwt(payload: dict) -> str:
    encabezado = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    cuerpo = _b64(json.dumps(payload).encode())
    return f"{encabezado}.{cuerpo}.{_firma(f'{encabezado}.{cuerpo}')}"


def verificar_jwt(jwt: str) -> dict:
    try:
        encabezado, cuerpo, firma = jwt.split(".")
        if json.loads(_b64_leer(encabezado)).get("alg") != "HS256":
            raise ValueError
        if not hmac.compare_digest(_firma(f"{encabezado}.{cuerpo}"), firma):
            raise ValueError
        payload = json.loads(_b64_leer(cuerpo))
        if int(payload["exp"]) < time.time() or not str(payload["sub"]).isdigit():
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(401, "Token inválido o vencido") from None
    return payload


esquema_bearer = HTTPBearer(auto_error=False,
                            description="Pegue el access_token que devuelve POST /api/auth/token.")


def exigir(permiso: str):
    def dependencia(cred: HTTPAuthorizationCredentials | None = Depends(esquema_bearer)) -> int:
        if not cred or cred.scheme.lower() != "bearer":
            raise HTTPException(401, "Se requiere el token del dispositivo")
        payload = verificar_jwt(cred.credentials)
        permisos = payload.get("permisos") or []
        if not isinstance(permisos, list) or permiso not in permisos:
            raise HTTPException(403, "El dispositivo no tiene el permiso requerido")
        return int(payload["sub"])
    return dependencia


def condicion_fechas(desde, hasta):
    partes = []
    if desde:
        partes.append(f"created_at.gte.{desde.isoformat()}")
    if hasta:
        partes.append(f"created_at.lt.{(hasta + timedelta(days=1)).isoformat()}")
    return f"({','.join(partes)})" if partes else None


def crud_router(modelo):
    tabla = modelo.__tablename__
    router = APIRouter(prefix="/api/" + tabla, tags=[tabla])
    salida = create_model("Registro", __base__=modelo, id=(int, ...),
                          created_at=(datetime, ...),
                          updated_at=(datetime | None, None))
    variables = {k: v.rebuild_annotation() for k, v in modelo.model_fields.items()
                 if k != "id_sensor"}
    Cambio = create_model("Cambio", __config__=modelo.model_config,
                           **{k: (v, ...) for k, v in variables.items()})
    Parcial = create_model("Parcial", __config__=modelo.model_config,
                            **{k: (v, None) for k, v in variables.items()})

    def pedir(metodo="GET", params=None, body=None):
        headers = {"apikey": service_key, "Prefer": "return=representation"}
        query = {"select": ",".join(salida.model_fields), **(params or {})}
        try:
            r = http.request(metodo, url + "/rest/v1/" + tabla, params=query,
                             json=body, headers=headers)
            if r.is_success:
                return r.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "No fue posible consultar Supabase")
        if r.status_code in (400, 401, 403, 409, 429):
            raise HTTPException(r.status_code, "Revise datos y permisos de Supabase")
        raise HTTPException(502, "Revise la Data API y la tabla en Supabase")

    def uno(filas):
        if not filas:
            raise HTTPException(404, "Registro inexistente o sin autorización")
        return filas[0]

    @router.get("", response_model=list[salida])
    def listar(desde: date | None = None, hasta: date | None = None,
               limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0),
               sensor: int = Depends(exigir(LEER))):
        params = {"order": "created_at.desc,id.desc", "limit": limit, "offset": offset,
                  "id_sensor": f"eq.{sensor}"}
        if rango := condicion_fechas(desde, hasta):
            params["and"] = rango
        return pedir(params=params)

    @router.get("/ultima", response_model=salida)
    def ultima(sensor: int = Depends(exigir(LEER))):
        params = {"order": "created_at.desc,id.desc", "limit": 1,
                  "id_sensor": f"eq.{sensor}"}
        return uno(pedir(params=params))

    @router.get("/promedios")
    def promedios(desde: date | None = None, hasta: date | None = None,
                  sensor: int = Depends(exigir(LEER))):
        params = {"order": "created_at.asc", "limit": 10000,
                  "id_sensor": f"eq.{sensor}"}
        if rango := condicion_fechas(desde, hasta):
            params["and"] = rango
        dias = {}
        for fila in pedir(params=params):
            dia = (datetime.fromisoformat(fila["created_at"])
                   .astimezone(ZoneInfo("America/Bogota")).date().isoformat())
            acumulado = dias.setdefault(dia, {"temp": [], "humedad": []})
            if fila["temp"] is not None:
                acumulado["temp"].append(fila["temp"])
            if fila["humedad"] is not None:
                acumulado["humedad"].append(fila["humedad"])
        return [{
            "dia": dia,
            "temp_promedio": round(sum(v["temp"]) / len(v["temp"]), 2) if v["temp"] else None,
            "humedad_promedio": round(sum(v["humedad"]) / len(v["humedad"]), 2) if v["humedad"] else None,
        } for dia, v in sorted(dias.items())]

    @router.get("/{id}", response_model=salida)
    def consultar(id: int, sensor: int = Depends(exigir(LEER))):
        return uno(pedir(params={"id": f"eq.{id}", "id_sensor": f"eq.{sensor}"}))

    @router.post("", response_model=salida, status_code=201)
    def crear(body: modelo, sensor: int = Depends(exigir(CREAR))):
        datos = body.model_dump()
        datos["id_sensor"] = sensor
        return uno(pedir("POST", body=datos))

    @router.put("/{id}", response_model=salida)
    def reemplazar(id: int, body: Cambio, sensor: int = Depends(exigir(ACTUALIZAR))):
        return uno(pedir("PATCH", {"id": f"eq.{id}", "id_sensor": f"eq.{sensor}"}, body.model_dump()))

    @router.patch("/{id}", response_model=salida)
    def modificar(id: int, body: Parcial, sensor: int = Depends(exigir(ACTUALIZAR))):
        if not body.model_fields_set:
            raise HTTPException(422, "Indique al menos un campo")
        return uno(pedir("PATCH", {"id": f"eq.{id}", "id_sensor": f"eq.{sensor}"}, body.model_dump(exclude_unset=True)))

    @router.delete("/{id}", status_code=204)
    def eliminar(id: int, sensor: int = Depends(exigir(ACTUALIZAR))):
        uno(pedir("DELETE", {"id": f"eq.{id}", "id_sensor": f"eq.{sensor}"}))

    return router


app.include_router(crud_router(DatosSensor))


VIGENCIA_TOKEN = 3600


class SolicitudToken(BaseModel):
    sensor_id: int = Field(ge=1, le=32767)
    clave: SecretStr = Field(min_length=1, max_length=256)


@app.post("/api/auth/token", tags=["Autenticación de dispositivos"],
          summary="Obtener JWT con el sensor_id y la clave del dispositivo")
def token_dispositivo(solicitud: SolicitudToken):
    try:
        r = http.post(url + "/rest/v1/rpc/verificar_sensor",
                      headers={"apikey": key, "Content-Type": "application/json"},
                      json={"p_id": solicitud.sensor_id,
                            "p_clave": solicitud.clave.get_secret_value()})
    except httpx.HTTPError:
        raise HTTPException(502, "No fue posible consultar Supabase") from None
    if not r.is_success:
        raise HTTPException(502, "Revise la función verificar_sensor en Supabase")
    filas = r.json()
    if not filas:
        raise HTTPException(401, "Sensor inexistente, inactivo o clave incorrecta")
    ahora = int(time.time())
    jwt = firmar_jwt({"sub": str(solicitud.sensor_id), "permisos": filas[0]["permisos"],
                      "iat": ahora, "exp": ahora + VIGENCIA_TOKEN})
    return {"access_token": jwt, "token_type": "bearer", "expires_in": VIGENCIA_TOKEN}


# ---------------------------------------------------------------------------
# Lecturas públicas de solo lectura para el dashboard React (sin JWT)
# ---------------------------------------------------------------------------
from fastapi.middleware.cors import CORSMiddleware

ORIGENES_REACT = [o.strip() for o in os.getenv(
    "SEM6_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=ORIGENES_REACT,
                   allow_methods=["GET"], allow_headers=["Content-Type"])

CAMPOS_PUBLICOS = "id,created_at,temp,presion,humedad,id_sensor"
lecturas_publicas = APIRouter(prefix="/api/lecturas", tags=["Lecturas públicas"])


def _leer_publico(params: dict, contar: bool = False):
    headers = {"apikey": service_key}
    if contar:
        headers["Prefer"] = "count=exact"
    try:
        r = http.get(url + "/rest/v1/datos_sensor",
                     params={"select": CAMPOS_PUBLICOS, **params}, headers=headers)
    except httpx.HTTPError:
        raise HTTPException(502, "No fue posible consultar Supabase") from None
    if not r.is_success:
        raise HTTPException(502, "Revise la Data API y la tabla datos_sensor en Supabase")
    total = None
    if contar:
        fin = r.headers.get("content-range", "").rsplit("/", 1)[-1]
        total = int(fin) if fin.isdigit() else None
    return r.json(), total


@lecturas_publicas.get("/ultima", summary="Última lectura del dispositivo (sin JWT)")
def publica_ultima(sensor_id: int = Query(ge=1, le=32767)):
    filas, _ = _leer_publico({"id_sensor": f"eq.{sensor_id}",
                              "order": "created_at.desc,id.desc", "limit": 1})
    return filas[0] if filas else None


@lecturas_publicas.get("", summary="Historial con fechas y paginación (sin JWT)")
def publica_lista(sensor_id: int = Query(ge=1, le=32767),
                  fecha_inicio: date | None = None, fecha_fin: date | None = None,
                  pagina: int = Query(1, ge=1), limite: int = Query(25, ge=1, le=200)):
    if fecha_inicio and fecha_fin and fecha_inicio > fecha_fin:
        raise HTTPException(422, "La fecha inicial no puede ser posterior a la final")
    params = {"id_sensor": f"eq.{sensor_id}", "order": "created_at.desc,id.desc",
              "limit": limite, "offset": (pagina - 1) * limite}
    if rango := condicion_fechas(fecha_inicio, fecha_fin):
        params["and"] = rango
    filas, total = _leer_publico(params, contar=True)
    return {"items": filas, "total": total, "pagina": pagina, "limite": limite}


@lecturas_publicas.get("/promedios", summary="Promedios diarios (sin JWT)")
def publica_promedios(sensor_id: int = Query(ge=1, le=32767),
                      fecha_inicio: date | None = None, fecha_fin: date | None = None):
    if fecha_inicio and fecha_fin and fecha_inicio > fecha_fin:
        raise HTTPException(422, "La fecha inicial no puede ser posterior a la final")
    params = {"id_sensor": f"eq.{sensor_id}", "order": "created_at.asc", "limit": 10000}
    if rango := condicion_fechas(fecha_inicio, fecha_fin):
        params["and"] = rango
    filas, _ = _leer_publico(params)
    dias = {}
    for fila in filas:
        dia = (datetime.fromisoformat(fila["created_at"])
               .astimezone(ZoneInfo("America/Bogota")).date().isoformat())
        acumulado = dias.setdefault(dia, {"temp": [], "humedad": []})
        if fila["temp"] is not None:
            acumulado["temp"].append(fila["temp"])
        if fila["humedad"] is not None:
            acumulado["humedad"].append(fila["humedad"])
    return [{
        "dia": dia,
        "temp_promedio": round(sum(v["temp"]) / len(v["temp"]), 2) if v["temp"] else None,
        "humedad_promedio": round(sum(v["humedad"]) / len(v["humedad"]), 2) if v["humedad"] else None,
    } for dia, v in sorted(dias.items())]


app.include_router(lecturas_publicas)
