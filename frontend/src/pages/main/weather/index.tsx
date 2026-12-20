import { useCallback, useEffect, useState } from "react";
import { PageMeta } from "@/components/shared/page-meta";
import Chart from "react-apexcharts";
import type { ApexOptions } from "apexcharts";
import {
  getHistorial,
  getPromedios,
  getUltima,
  type Historial,
  type Lectura,
  type Promedio,
} from "./api";

const INTERVALO_MS = 15000;
const LIMITE_TABLA = 10;
const ZONA = "America/Bogota";

function formatearFecha(iso: string) {
  return new Date(iso).toLocaleString("es-CO", {
    timeZone: ZONA,
    dateStyle: "short",
    timeStyle: "medium",
  });
}

function formatearValor(valor: number | null, decimales: number, unidad: string) {
  return valor === null ? "Sin dato" : `${valor.toFixed(decimales)} ${unidad}`;
}

function Tarjeta({
  titulo,
  valor,
  detalle,
}: {
  titulo: string;
  valor: string;
  detalle?: string;
}) {
  return (
    <div className="rounded-2xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-white/[0.03]">
      <p className="text-sm text-gray-500 dark:text-gray-400">{titulo}</p>
      <p className="mt-2 text-2xl font-semibold text-gray-800 dark:text-white/90">
        {valor}
      </p>
      {detalle && (
        <p className="mt-1 text-xs text-gray-500 dark:text-gray-400">{detalle}</p>
      )}
    </div>
  );
}

function Grafico({
  titulo,
  tipo,
  nombres,
  datos,
  categorias,
  ejeX,
  ejeY,
  colores,
}: {
  titulo: string;
  tipo: "line" | "bar";
  nombres: string[];
  datos: (number | null)[][];
  categorias: string[];
  ejeX: string;
  ejeY: string;
  colores: string[];
}) {
  const opciones: ApexOptions = {
    chart: { type: tipo, toolbar: { show: false } },
    colors: colores,
    title: { text: titulo, align: "left" },
    xaxis: { categories: categorias, title: { text: ejeX } },
    yaxis: { title: { text: ejeY } },
    stroke: { curve: "smooth", width: 2 },
    dataLabels: { enabled: false },
    legend: { position: "top" },
    noData: { text: "No hay datos para mostrar" },
  };
  const series = nombres.map((nombre, i) => ({ name: nombre, data: datos[i] }));
  return <Chart options={opciones} series={series} type={tipo} height={280} />;
}

export default function WeatherDashboardPage() {
  const [sensorId, setSensorId] = useState(1);
  const [fechaInicio, setFechaInicio] = useState("");
  const [fechaFin, setFechaFin] = useState("");
  const [pagina, setPagina] = useState(1);
  const [automatico, setAutomatico] = useState(true);
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [cargadoAlguna, setCargadoAlguna] = useState(false);
  const [ultima, setUltima] = useState<Lectura | null>(null);
  const [tabla, setTabla] = useState<Historial | null>(null);
  const [serie, setSerie] = useState<Lectura[]>([]);
  const [promedios, setPromedios] = useState<Promedio[]>([]);

  const cargar = useCallback(async () => {
    setCargando(true);
    try {
      const rango = { sensorId, fechaInicio, fechaFin };
      const [u, t, s, p] = await Promise.all([
        getUltima(sensorId),
        getHistorial({ ...rango, pagina, limite: LIMITE_TABLA }),
        getHistorial({ ...rango, pagina: 1, limite: 200 }),
        getPromedios(rango),
      ]);
      setUltima(u);
      setTabla(t);
      setSerie([...s.items].reverse());
      setPromedios(p);
      setError(null);
    } catch (e) {
      if (e instanceof Error && e.message === "HTTP 422") {
        setError("El rango de fechas no es válido. La fecha inicial no puede ser posterior a la final.");
      } else {
        setError("No fue posible conectar con la API. Verifique que el backend esté activo.");
      }
    } finally {
      setCargando(false);
      setCargadoAlguna(true);
    }
  }, [sensorId, fechaInicio, fechaFin, pagina]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  useEffect(() => {
    if (!automatico) return;
    const id = setInterval(cargar, INTERVALO_MS);
    return () => clearInterval(id);
  }, [automatico, cargar]);

  const categoriasSerie = serie.map((l) => formatearFecha(l.created_at));
  const totalPaginas = tabla?.total
    ? Math.max(1, Math.ceil(tabla.total / LIMITE_TABLA))
    : 1;

  return (
    <div className="space-y-6">
      <PageMeta
        title="Estación meteorológica | Dashboard IoT"
        description="Panel de lectura de la estación meteorológica IoT"
      />
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-gray-800 dark:text-white/90">
            Estación meteorológica
          </h1>
          <p className="text-sm text-gray-500 dark:text-gray-400">
            Actualización automática cada 15 segundos.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm text-gray-600 dark:text-gray-300">
            Dispositivo (sensor_id)
            <input
              type="number"
              min={1}
              value={sensorId}
              onChange={(e) => {
                setSensorId(Number(e.target.value) || 1);
                setPagina(1);
              }}
              className="mt-1 block w-32 rounded-lg border border-gray-300 px-3 py-2 dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-300">
            <input
              type="checkbox"
              checked={automatico}
              onChange={(e) => setAutomatico(e.target.checked)}
            />
            Automático
          </label>
          <button
            type="button"
            onClick={() => cargar()}
            disabled={cargando}
            className="rounded-lg bg-brand-500 px-4 py-2 text-sm font-medium text-white hover:bg-brand-600 disabled:opacity-60"
          >
            {cargando ? "Actualizando..." : "Actualizar"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}

      {cargadoAlguna && !ultima && !error && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300">
          Este dispositivo no tiene lecturas registradas.
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Tarjeta
          titulo="Temperatura actual"
          valor={formatearValor(ultima?.temp ?? null, 1, "°C")}
        />
        <Tarjeta
          titulo="Humedad relativa"
          valor={formatearValor(ultima?.humedad ?? null, 1, "%")}
        />
        <Tarjeta
          titulo="Presión"
          valor={formatearValor(ultima?.presion ?? null, 1, "hPa")}
        />
        <Tarjeta
          titulo="Última lectura"
          valor={ultima ? formatearFecha(ultima.created_at) : "Sin datos"}
          detalle={ultima ? `Dispositivo ${ultima.id_sensor} · lectura ${ultima.id}` : undefined}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <div className="rounded-2xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-white/[0.03]">
          <Grafico
            titulo="Evolución de la temperatura"
            tipo="line"
            nombres={["Temperatura (°C)"]}
            datos={[serie.map((l) => l.temp)]}
            categorias={categoriasSerie}
            ejeX="Fecha y hora (Bogotá)"
            ejeY="°C"
            colores={["#E4572E"]}
          />
        </div>
        <div className="rounded-2xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-white/[0.03]">
          <Grafico
            titulo="Evolución de la humedad"
            tipo="line"
            nombres={["Humedad (%)"]}
            datos={[serie.map((l) => l.humedad)]}
            categorias={categoriasSerie}
            ejeX="Fecha y hora (Bogotá)"
            ejeY="%"
            colores={["#465FFF"]}
          />
        </div>
        <div className="rounded-2xl border border-gray-200 bg-white p-5 xl:col-span-2 dark:border-gray-800 dark:bg-white/[0.03]">
          <Grafico
            titulo="Promedios diarios"
            tipo="bar"
            nombres={["Temperatura promedio (°C)", "Humedad promedio (%)"]}
            datos={[
              promedios.map((p) => p.temp_promedio),
              promedios.map((p) => p.humedad_promedio),
            ]}
            categorias={promedios.map((p) => p.dia)}
            ejeX="Día"
            ejeY="Valor promedio"
            colores={["#E4572E", "#465FFF"]}
          />
        </div>
      </div>

      <div className="rounded-2xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-white/[0.03]">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm text-gray-600 dark:text-gray-300">
            Fecha inicial
            <input
              type="date"
              value={fechaInicio}
              onChange={(e) => {
                setFechaInicio(e.target.value);
                setPagina(1);
              }}
              className="mt-1 block rounded-lg border border-gray-300 px-3 py-2 dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <label className="text-sm text-gray-600 dark:text-gray-300">
            Fecha final
            <input
              type="date"
              value={fechaFin}
              onChange={(e) => {
                setFechaFin(e.target.value);
                setPagina(1);
              }}
              className="mt-1 block rounded-lg border border-gray-300 px-3 py-2 dark:border-gray-700 dark:bg-gray-900"
            />
          </label>
          <button
            type="button"
            onClick={() => {
              setFechaInicio("");
              setFechaFin("");
              setPagina(1);
            }}
            className="rounded-lg border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-white/[0.05]"
          >
            Limpiar filtros
          </button>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-gray-200 text-gray-500 dark:border-gray-800 dark:text-gray-400">
              <tr>
                <th className="py-2 pr-4">ID de lectura</th>
                <th className="py-2 pr-4">Dispositivo</th>
                <th className="py-2 pr-4">Fecha y hora</th>
                <th className="py-2 pr-4">Temperatura</th>
                <th className="py-2 pr-4">Humedad</th>
              </tr>
            </thead>
            <tbody className="text-gray-700 dark:text-gray-200">
              {tabla?.items.map((l) => (
                <tr key={l.id} className="border-b border-gray-100 dark:border-gray-800">
                  <td className="py-2 pr-4">{l.id}</td>
                  <td className="py-2 pr-4">{l.id_sensor}</td>
                  <td className="py-2 pr-4">{formatearFecha(l.created_at)}</td>
                  <td className="py-2 pr-4">{formatearValor(l.temp, 1, "°C")}</td>
                  <td className="py-2 pr-4">{formatearValor(l.humedad, 1, "%")}</td>
                </tr>
              ))}
              {cargadoAlguna && tabla && tabla.items.length === 0 && (
                <tr>
                  <td colSpan={5} className="py-4 text-center text-gray-500">
                    No hay mediciones en el rango seleccionado.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="mt-4 flex items-center justify-between text-sm text-gray-600 dark:text-gray-300">
          <button
            type="button"
            disabled={pagina <= 1}
            onClick={() => setPagina((p) => p - 1)}
            className="rounded-lg border border-gray-300 px-3 py-1 disabled:opacity-40 dark:border-gray-700"
          >
            Anterior
          </button>
          <span>
            Página {pagina} de {totalPaginas}
          </span>
          <button
            type="button"
            disabled={pagina >= totalPaginas}
            onClick={() => setPagina((p) => p + 1)}
            className="rounded-lg border border-gray-300 px-3 py-1 disabled:opacity-40 dark:border-gray-700"
          >
            Siguiente
          </button>
        </div>
      </div>
    </div>
  );
}
