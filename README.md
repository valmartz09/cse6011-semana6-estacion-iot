# Estación meteorológica IoT: dashboard React (CSE6011, Semana 6)

Dashboard web que muestra las mediciones de una estación meteorológica construida con un ESP32 y un sensor BME280. El ESP32 envía temperatura, presión y humedad a una API FastAPI, que guarda los datos en Supabase (PostgreSQL). El dashboard en React consulta la API y muestra tarjetas con el valor actual, gráficos de evolución, promedios diarios y una tabla histórica con filtros y paginación.

## Estructura del repositorio

```
backend/    API FastAPI (main.py), modelo, permisos.sql, requirements.txt
frontend/   Dashboard React + TypeScript (plantilla TailAdmin, licencia MIT)
esp32/      Sketch de Arduino para el ESP32 y plantilla de secrets.example.h
```

## Arquitectura

1. El ESP32 con el BME280 mide cada 15 segundos.
2. El ESP32 pide un token en `POST /api/auth/token` con su `sensor_id` y su clave.
3. El ESP32 envía la medición a `POST /api/datos_sensor` con el token en el encabezado `Authorization`.
4. FastAPI valida el token y guarda la fila en la tabla `datos_sensor` de Supabase.
5. El dashboard consulta `/api/lecturas/...` sin token y muestra los datos.

Las escrituras van protegidas con JWT por dispositivo. Las consultas del dashboard son públicas de solo lectura.

## Rutas de la API

| Método y ruta | Autenticación | Descripción |
|---|---|---|
| `POST /api/auth/token` | `sensor_id` y clave | Devuelve un JWT válido por 3600 segundos |
| `POST /api/datos_sensor` | JWT | Crea una medición |
| `PATCH /api/datos_sensor/{id}` | JWT | Modifica una medición |
| `DELETE /api/datos_sensor/{id}` | JWT | Elimina una medición |
| `GET /api/lecturas/ultima` | Ninguna | Última medición de un `sensor_id` |
| `GET /api/lecturas` | Ninguna | Mediciones con `sensor_id`, `fecha_inicio`, `fecha_fin`, `pagina` y `limite` |
| `GET /api/lecturas/promedios` | Ninguna | Promedios diarios de temperatura y humedad |

Reglas de las consultas públicas:

- `fecha_inicio` y `fecha_fin` usan el formato AAAA-MM-DD e incluyen ambos días.
- Si `fecha_inicio` es posterior a `fecha_fin`, la API responde 422.
- `limite` va de 1 a 200 y su valor por defecto es 25.
- Las respuestas públicas solo incluyen `id`, `created_at`, `temp`, `presion`, `humedad` e `id_sensor`. No devuelven claves, hashes ni permisos.
- Los orígenes permitidos para CORS se leen de la variable `SEM6_ORIGINS`. Por defecto son `http://localhost:5173` y `http://localhost:3000`.

## Requisitos

- Python 3.11 o superior
- Node.js y npm (se probó con Node v26.15.1)
- Un proyecto de Supabase con la tabla `datos_sensor` y la tabla `sensores` (ver `backend/permisos.sql`)
- Arduino IDE 2.x con soporte para ESP32, si vas a cargar el sketch

## Instalación y ejecución

### 1. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # En Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Luego completa tus propios valores
uvicorn main:app --reload --port 8000
```

La documentación interactiva queda en `http://127.0.0.1:8000/docs`.

### 2. Frontend

En otra terminal:

```bash
cd frontend
npm install
cp .env.example .env               # VITE_API_URL=http://127.0.0.1:8000
npm run dev
```

Abre `http://localhost:5173`. El selector de dispositivo usa `sensor_id`, que por defecto es 1.

### 3. ESP32

1. Copia `esp32/secrets.example.h` a `esp32/secrets.h`.
2. Completa en `secrets.h` tu red Wi-Fi, la base de la API (por ejemplo `http://IP_DEL_MAC:8000`, sin `/api` al final) y la clave del sensor.
3. Abre el sketch en el Arduino IDE y cárgalo en el ESP32.

El archivo `secrets.h` no se incluye en el repositorio, porque contiene credenciales.

## Configuración y seguridad

- Ningún archivo `.env` ni `secrets.h` se sube al repositorio. Solo se incluyen los archivos de ejemplo con valores de reemplazo.
- La clave de servicio de Supabase solo se usa en el backend, nunca en el frontend.
- Las claves de los sensores se guardan como hash bcrypt en la tabla `sensores`.

## Pruebas realizadas

- Consultas públicas sin token: `/api/lecturas/ultima`, `/api/lecturas` y `/api/lecturas/promedios` responden 200.
- Escrituras sin token: `POST /api/datos_sensor` sin JWT responde 401.
- Filtros por fecha, periodo sin mediciones y API apagada: el panel muestra el mensaje correspondiente y se recupera al reiniciar uvicorn.

## Plantilla y licencia

El frontend usa la plantilla [TailAdmin React (versión gratuita)](https://github.com/TailAdmin/free-react-tailwind-admin-dashboard), publicada bajo licencia MIT. El aviso de copyright original se conserva en `frontend/LICENSE.md`.

## Autoría

- Valentina Martínez Caicedo, CSE6011 Semana 6
