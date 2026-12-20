const BASE = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

export type Lectura = {
  id: number;
  created_at: string;
  temp: number | null;
  presion: number | null;
  humedad: number | null;
  id_sensor: number;
};

export type Historial = {
  items: Lectura[];
  total: number | null;
  pagina: number;
  limite: number;
};

export type Promedio = {
  dia: string;
  temp_promedio: number | null;
  humedad_promedio: number | null;
};

type Rango = {
  sensorId: number;
  fechaInicio?: string;
  fechaFin?: string;
};

function construirQuery(params: Record<string, string | number | undefined>) {
  const q = new URLSearchParams();
  for (const [clave, valor] of Object.entries(params)) {
    if (valor !== undefined && valor !== "") q.set(clave, String(valor));
  }
  return q.toString();
}

async function leerJSON<T>(ruta: string): Promise<T> {
  const respuesta = await fetch(`${BASE}${ruta}`);
  if (!respuesta.ok) {
    throw new Error(`HTTP ${respuesta.status}`);
  }
  return (await respuesta.json()) as T;
}

export function getUltima(sensorId: number) {
  return leerJSON<Lectura | null>(
    `/api/lecturas/ultima?${construirQuery({ sensor_id: sensorId })}`,
  );
}

export function getHistorial(
  rango: Rango & { pagina?: number; limite?: number },
) {
  return leerJSON<Historial>(
    `/api/lecturas?${construirQuery({
      sensor_id: rango.sensorId,
      fecha_inicio: rango.fechaInicio,
      fecha_fin: rango.fechaFin,
      pagina: rango.pagina ?? 1,
      limite: rango.limite ?? 10,
    })}`,
  );
}

export function getPromedios(rango: Rango) {
  return leerJSON<Promedio[]>(
    `/api/lecturas/promedios?${construirQuery({
      sensor_id: rango.sensorId,
      fecha_inicio: rango.fechaInicio,
      fecha_fin: rango.fechaFin,
    })}`,
  );
}
