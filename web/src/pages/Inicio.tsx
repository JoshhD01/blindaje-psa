import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Ayuda, ErrorBloque, Esqueleto, Panel, PillDecision } from "../components/Comunes";
import { Grafica } from "../components/Grafica";
import { api, type PeriodoId, type Resumen } from "../lib/api";
import { contar, decimal, diaCorto, miles, pesos, pesosCortos, porcentaje, probabilidad } from "../lib/formato";
import { BASE_CORTA, cambio, enFrase, esPeriodo, PERIODOS, rangoTexto, type Sentido } from "../lib/periodo";
import { usePreferencias } from "../lib/preferencias";

const fmtEntero = (v: number) => miles(v);
const fmtMs = (v: number) => `${decimal(v, 1)} ms`;
const MADRUGADA = [0, 1, 2, 3, 4];

/** El cambio frente al periodo anterior, coloreado solo si es bueno o malo. */
function Cambio({ actual, anterior, sentido, r, formato }: { actual: number | null; anterior: number | null | undefined; sentido: Sentido; r: Resumen; formato?: (n: number) => string }) {
  const base = r.periodo ? BASE_CORTA[r.periodo.id] : null;
  const c = base ? cambio(actual, anterior, sentido, base, formato) : null;
  if (!c) return null;
  const color = c.tono === "malo" ? "var(--negative)" : c.tono === "bueno" ? "var(--positive)" : "var(--muted)";
  return (
    <span className="num small" style={{ color }}>
      {c.texto}
    </span>
  );
}

function Hallazgo({ r }: { r: Resumen }) {
  const p = r.periodo;
  if (!p) return <>La bitácora todavía no tiene decisiones.</>;
  const m = r.motor;
  const ant = r.motor_anterior;
  const frase = enFrase(p);
  const comparacion =
    ant && p.anterior
      ? m.detenidas === ant.detenidas
        ? `, las mismas que ${p.anterior.nombre}`
        : `, ${miles(Math.abs(m.detenidas - ant.detenidas))} ${m.detenidas > ant.detenidas ? "más" : "menos"} que ${p.anterior.nombre}`
      : "";
  return (
    <>
      {frase[0].toUpperCase() + frase.slice(1)} el motor detuvo {contar(m.detenidas, "operación", "operaciones")} por {pesosCortos(m.monto_detenido_cop)}
      {comparacion}. La cola tiene {contar(r.cola.pendientes, "caso")} esperando revisión.
    </>
  );
}

function Selector({ periodo, cambiar }: { periodo: PeriodoId; cambiar: (p: PeriodoId) => void }) {
  return (
    <div className="segmentado" role="radiogroup" aria-label="Periodo de las métricas">
      {PERIODOS.map((p) => (
        <button key={p.id} role="radio" aria-checked={periodo === p.id} onClick={() => cambiar(p.id)}>
          {p.corto}
        </button>
      ))}
    </div>
  );
}

function Franja({ r }: { r: Resumen }) {
  const m = r.motor;
  const a = r.motor_anterior;
  const rev = r.revisiones_periodo;
  const celdas: { nombre: string; valor: string; cambio: ReactNode; ayuda?: string }[] = [
    { nombre: "Operaciones calificadas", valor: miles(m.total), cambio: <Cambio r={r} actual={m.total} anterior={a?.total} sentido="neutro" /> },
    {
      nombre: "Detenidas para analistas", valor: miles(m.detenidas),
      cambio: <Cambio r={r} actual={m.detenidas} anterior={a?.detenidas} sentido="bajo-es-mejor" />,
      ayuda: "Operaciones retenidas o rechazadas en el periodo. Más detenidas suele significar más intentos de fraude.",
    },
    {
      nombre: "Monto detenido", valor: pesosCortos(m.monto_detenido_cop),
      cambio: <Cambio r={r} actual={m.monto_detenido_cop} anterior={a?.monto_detenido_cop} sentido="bajo-es-mejor" formato={pesosCortos} />,
    },
    {
      nombre: "Desafiadas al cliente", valor: miles(m.decisiones.desafiar),
      cambio: <Cambio r={r} actual={m.decisiones.desafiar} anterior={a?.decisiones.desafiar} sentido="bajo-es-mejor" />,
      ayuda: "Operaciones en las que se le pidió al cliente confirmar con biometría. Son fricción para clientes legítimos.",
    },
    {
      nombre: "Fraudes confirmados", valor: miles(rev?.actual.fraude_confirmado ?? 0),
      cambio: <Cambio r={r} actual={rev?.actual.fraude_confirmado ?? null} anterior={rev?.anterior?.fraude_confirmado} sentido="neutro" />,
      ayuda: "Operaciones del periodo que un analista marcó como fraude. Depende de cuántos casos se hayan revisado.",
    },
    {
      nombre: "Latencia p99", valor: m.latencia_p99_ms == null ? "—" : fmtMs(m.latencia_p99_ms),
      cambio: <Cambio r={r} actual={m.latencia_p99_ms} anterior={a?.latencia_p99_ms} sentido="bajo-es-mejor" formato={fmtMs} />,
      ayuda: "El 99 % de las decisiones del periodo tardó menos que esto dentro de la API. La meta del reto es 300 ms.",
    },
  ];
  return (
    <div className="franja seis">
      {celdas.map((c) => (
        <div key={c.nombre}>
          <div className="etiqueta flex items-center gap-1.5">
            {c.nombre}
            {c.ayuda && <Ayuda titulo={c.nombre}>{c.ayuda}</Ayuda>}
          </div>
          <div className="cifra num mt-1">{c.valor}</div>
          <div style={{ minHeight: 16 }}>{c.cambio}</div>
        </div>
      ))}
    </div>
  );
}

function Embudo({ r }: { r: Resumen }) {
  const d = r.motor.decisiones;
  const total = r.motor.total || 1;
  const rev = r.revisiones_periodo?.actual;
  const pasos = [
    { nombre: "Operaciones calificadas", valor: r.motor.total },
    { nombre: "Aprobadas sin fricción", valor: d.aprobar },
    { nombre: "Desafiadas al cliente", valor: d.desafiar },
    { nombre: "Detenidas para analistas", valor: r.motor.detenidas, dato: true },
    { nombre: "Revisadas por analistas", valor: rev ? rev.fraude_confirmado + rev.legitima : 0 },
  ];
  const ev = r.evaluacion;
  const veces = ev && r.periodo?.id === "todo" && r.motor.detenidas ? ev.motor_actual.alertas / r.motor.detenidas : null;
  return (
    <Panel
      className="estirar"
      titulo={
        <span className="flex items-center gap-2">
          Embudo de decisiones
          <Ayuda titulo="Embudo de decisiones">Cómo el motor repartió las operaciones del periodo antes de autorizarlas. Solo las detenidas llegan a la cola de analistas.</Ayuda>
        </span>
      }
      der={r.periodo ? <span>{r.periodo.nombre.toLowerCase()}</span> : null}
    >
      <ol className="grid gap-4" style={{ listStyle: "none", padding: 0, margin: "0 0 20px" }}>
        {pasos.map((p) => (
          <li key={p.nombre} className="grid gap-1.5">
            <div className="flex items-baseline gap-2">
              <span className={p.dato ? "font-medium" : ""}>{p.nombre}</span>
              <span className="num ml-auto">{miles(p.valor)}</span>
              <span className="num muted small" style={{ width: 52, textAlign: "right" }}>
                {porcentaje((100 * p.valor) / total)}
              </span>
            </div>
            <div className={`barra ${p.dato ? "dato" : ""}`}>
              <span style={{ width: `${Math.max(p.valor ? 0.6 : 0, (100 * p.valor) / total)}%` }} />
            </div>
          </li>
        ))}
      </ol>
      <p className="al-pie" style={{ paddingTop: 16, marginTop: "auto", borderTop: "1px solid var(--rule)" }}>
        {veces && ev ? (
          <>
            En la misma ventana el motor actual habría generado <span className="num font-medium">{miles(ev.motor_actual.alertas)}</span> alertas:{" "}
            <span className="num">{decimal(veces, 1)}</span> veces más trabajo para el equipo.
          </>
        ) : (
          <>
            {porcentaje((100 * d.aprobar) / total)} de las operaciones pasaron sin ninguna fricción para el cliente.
          </>
        )}
      </p>
    </Panel>
  );
}

function Cola({ r }: { r: Resumen }) {
  const navegar = useNavigate();
  const c = r.cola;
  const origen = c.por_origen;
  return (
    <Panel
      titulo="Cola de revisión"
      der={
        <Link to="/casos" className="flex items-center gap-1 hover:underline" style={{ color: "var(--text)" }}>
          Ver la cola completa <ArrowRight size={14} />
        </Link>
      }
      cuerpo={false}
    >
      <div className="cola-cifras px-5 pt-4 pb-2">
        <div>
          <div className="cifra-lider num">{miles(c.pendientes)}</div>
          <div className="etiqueta">casos pendientes en toda la cola</div>
        </div>
        <div>
          <div className="cifra num nowrap">{pesosCortos(c.monto_en_riesgo_cop)}</div>
          <div className="etiqueta flex items-center gap-1.5">
            monto en riesgo
            <Ayuda titulo="Monto en riesgo">Suma de riesgo × monto de cada caso pendiente. El riesgo es la probabilidad del modelo o, si una regla detuvo la operación, la precisión de esa regla si es mayor.</Ayuda>
          </div>
        </div>
        <div className="resto etiqueta">
          {miles(c.retener)} retenidas · {miles(c.rechazar)} rechazadas
          <br />
          {Object.entries(origen)
            .map(([o, n]) => `${miles(n)} ${o}`)
            .join(" · ")}
        </div>
      </div>
      <div style={{ overflowX: "auto", padding: "8px 20px 12px" }}>
        <table className="tabla fija" style={{ minWidth: 480 }}>
          <colgroup>
            <col style={{ width: 190 }} />
            <col className="ocultar-movil" />
            <col style={{ width: 112 }} />
            <col style={{ width: 96 }} />
            <col style={{ width: 96 }} />
          </colgroup>
          <thead>
            <tr>
              <th>Lo más urgente</th>
              <th className="ocultar-movil">Motivo principal</th>
              <th className="der">Monto</th>
              <th className="der">Riesgo</th>
              <th className="der">Decisión</th>
            </tr>
          </thead>
          <tbody>
            {c.primeros.map((k) => (
              <tr key={k.id_transaccion} onClick={() => navegar(`/casos/${k.id_transaccion}`)}>
                <td>
                  <div className="dos-lineas">
                    <Link to={`/casos/${k.id_transaccion}`} className="id" onClick={(e) => e.stopPropagation()}>
                      {k.id_transaccion}
                    </Link>
                    <span className="linea2 nowrap">
                      {k.operacion} · {diaCorto(k.fecha_hora)}
                    </span>
                  </div>
                </td>
                <td className="ocultar-movil" title={k.razones[0]}>
                  {k.razones[0] ?? "—"}
                </td>
                <td className="der num nowrap">{pesos(k.monto_cop)}</td>
                <td className="der num nowrap">{probabilidad(k.riesgo)}</td>
                <td className="der">
                  <PillDecision d={k.decision} />
                </td>
              </tr>
            ))}
            {c.primeros.length === 0 && (
              <tr>
                <td colSpan={5} className="muted">
                  No hay casos pendientes.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function PorTipo({ r }: { r: Resumen }) {
  const filas = r.comportamiento?.por_tipo ?? [];
  const nombreAnt = r.periodo?.anterior?.nombre;
  return (
    <Panel titulo="Detenidas por tipo de operación" der={<span>{r.periodo?.nombre.toLowerCase()}</span>}>
      {filas.length ? (
        <table className="tabla">
          <thead>
            <tr>
              <th>Tipo</th>
              <th className="der">Detenidas</th>
              <th className="der">Monto</th>
              {nombreAnt && <th className="der">Frente a {nombreAnt}</th>}
            </tr>
          </thead>
          <tbody>
            {filas.map((f) => (
              <tr key={f.tipo} style={{ cursor: "default" }}>
                <td>{f.operacion}</td>
                <td className="der num">{miles(f.detenidas)}</td>
                <td className="der num nowrap">{pesosCortos(f.monto_cop)}</td>
                {nombreAnt && (
                  <td className="der">
                    <CambioCorto actual={f.detenidas} anterior={f.anterior} />
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="vacio">El motor no detuvo operaciones en este periodo.</p>
      )}
    </Panel>
  );
}

/** Cambio sin el nombre del periodo (va en el encabezado de la columna). */
function CambioCorto({ actual, anterior }: { actual: number; anterior: number | null }) {
  if (anterior == null) return <span className="muted">—</span>;
  const d = actual - anterior;
  const color = d > 0 ? "var(--negative)" : d < 0 ? "var(--positive)" : "var(--muted)";
  return (
    <span className="num" style={{ color }}>
      {d === 0 ? "igual" : `${d > 0 ? "+" : "−"}${miles(Math.abs(d))}`}
    </span>
  );
}

function Razones({ r }: { r: Resumen }) {
  const razones = r.comportamiento?.razones ?? [];
  const max = Math.max(1, ...razones.map((x) => x.casos));
  const nombreAnt = r.periodo?.anterior?.nombre;
  return (
    <Panel titulo="Por qué se detuvieron" der={nombreAnt ? <span>cambio frente a {nombreAnt}</span> : <span>{r.periodo?.nombre.toLowerCase()}</span>}>
      <ul className="grid gap-3.5" style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {razones.map((x, i) => (
          <li key={x.razon} className="grid gap-1.5">
            <div className="flex gap-3">
              <span className="flex-1">{x.razon}</span>
              <span className="num">{miles(x.casos)}</span>
              {nombreAnt && (
                <span style={{ width: 56, textAlign: "right" }}>
                  <CambioCorto actual={x.casos} anterior={x.anterior} />
                </span>
              )}
            </div>
            <div className={`barra ${i === 0 ? "dato" : ""}`} style={{ height: 3 }}>
              <span style={{ width: `${(100 * x.casos) / max}%` }} />
            </div>
          </li>
        ))}
        {razones.length === 0 && <li className="vacio">El motor no detuvo operaciones en este periodo.</li>}
      </ul>
    </Panel>
  );
}

function PorHora({ r }: { r: Resumen }) {
  const horas = r.comportamiento?.por_hora ?? [];
  const total = horas.reduce((a, b) => a + b, 0);
  const madrugada = MADRUGADA.reduce((a, h) => a + (horas[h] ?? 0), 0);
  return (
    <Panel
      titulo="A qué hora se detienen"
      der={total ? <span>{porcentaje((100 * madrugada) / total)} de madrugada (00 a 04 h)</span> : null}
    >
      {total ? (
        <Grafica
          tipo="bars"
          clave={JSON.stringify(horas)}
          etiqueta="Operaciones detenidas por hora del día, con la madrugada resaltada"
          datos={{ labels: horas.map((_, h) => `${String(h).padStart(2, "0")}:00`), values: horas, highlight: MADRUGADA, format: fmtEntero, height: 190 }}
        />
      ) : (
        <p className="vacio">El motor no detuvo operaciones en este periodo.</p>
      )}
    </Panel>
  );
}

function Desempeno({ r }: { r: Resumen }) {
  const ev = r.evaluacion;
  if (!ev) return null;
  const celdas = [
    { nombre: "Falsos positivos", nuevo: porcentaje(ev.blindaje.falsos_positivos_pct), viejo: porcentaje(ev.motor_actual.falsos_positivos_pct), ayuda: "Operaciones legítimas detenidas, sobre todo lo que se detiene. La meta del reto es bajar de 60 %." },
    { nombre: "Fraude detectado", nuevo: porcentaje(ev.blindaje.fraude_detectado_pct), viejo: porcentaje(ev.motor_actual.fraude_detectado_pct) },
    { nombre: "Monto de fraude protegido", nuevo: porcentaje(ev.blindaje.monto_protegido_pct, 2), viejo: porcentaje(ev.motor_actual.monto_protegido_pct) },
    { nombre: "Alertas para analistas", nuevo: miles(ev.blindaje.alertas), viejo: miles(ev.motor_actual.alertas) },
  ];
  return (
    <Panel titulo="Evaluación oficial frente al motor actual" der={<span>{ev.ventana} · {ev.medido_por} · no depende del periodo elegido</span>}>
      <div className="fila-mitades">
        <div className="franja dos">
          {celdas.map((c) => (
            <div key={c.nombre}>
              <div className="etiqueta flex items-center gap-1.5">
                {c.nombre}
                {c.ayuda && <Ayuda titulo={c.nombre}>{c.ayuda}</Ayuda>}
              </div>
              <div className="cifra num mt-1">{c.nuevo}</div>
              <div className="antes num">Motor actual: {c.viejo}</div>
            </div>
          ))}
        </div>
        <table className="tabla">
          <thead>
            <tr>
              <th>Detección por modalidad</th>
              <th className="der">Motor actual</th>
              <th className="der">BLINDAJE PSA</th>
            </tr>
          </thead>
          <tbody>
            {ev.por_modalidad.map((m) => (
              <tr key={m.modalidad} style={{ cursor: "default" }}>
                <td>{m.modalidad}</td>
                <td className="der num muted">{porcentaje(m.motor_actual_pct)}</td>
                <td className="der num">{porcentaje(m.blindaje_pct)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function Carga() {
  return (
    <div className="fila-principal" aria-busy="true">
      {[0, 1, 2, 3].map((i) => (
        <section key={i} className="panel" style={{ padding: 20 }}>
          <Esqueleto ancho={160} alto={18} />
          <div className="mt-6 grid gap-3">
            <Esqueleto alto={36} ancho={120} />
            <Esqueleto alto={14} />
            <Esqueleto alto={14} />
          </div>
        </section>
      ))}
    </div>
  );
}

export function Inicio() {
  const { incluirPruebas } = usePreferencias();
  const navegar = useNavigate();
  const [params, setParams] = useSearchParams();
  const elegido = params.get("periodo");
  const periodo: PeriodoId = esPeriodo(elegido) ? elegido : "semana";
  const q = useQuery({
    queryKey: ["resumen", incluirPruebas, periodo],
    queryFn: () => api.resumen(incluirPruebas, periodo),
    staleTime: 15_000,
    placeholderData: (anterior) => anterior,
  });
  const cliente = useQueryClient();
  const refrescar = useMutation({
    mutationFn: () => api.resumen(incluirPruebas, periodo, true),
    onSuccess: (datos) => {
      cliente.setQueryData(["resumen", incluirPruebas, periodo], datos);
      cliente.invalidateQueries({ queryKey: ["pendientes"] });
    },
  });
  const r = q.data;
  const p = r?.periodo;
  const serie = r?.serie ?? [];
  const porHora = p?.granularidad === "hora";
  const etiquetas = serie.map((s) => (porHora ? s.clave : diaCorto(s.clave)));
  const conLatencia = serie.filter((s) => s.latencia_p99_ms != null);

  const cambiar = (nuevo: PeriodoId) => setParams(nuevo === "semana" ? {} : { periodo: nuevo }, { replace: true });

  return (
    <>
      <div className="titulo">
        <div>
          <h1>Resumen de la operación</h1>
          <p className="sub">{r ? <Hallazgo r={r} /> : "Cargando la bitácora…"}</p>
        </div>
        <div className="acciones">
          <button className="btn icono" aria-label="Actualizar con los datos más recientes" onClick={() => refrescar.mutate()} disabled={q.isFetching || refrescar.isPending}>
            <RefreshCw />
          </button>
          <button className="btn primario" disabled={!r?.cola.primeros.length} onClick={() => r && navegar(`/casos/${r.cola.primeros[0].id_transaccion}`)}>
            Revisar el más urgente
          </button>
        </div>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Selector periodo={periodo} cambiar={cambiar} />
        {p && (
          <span className="small muted">
            {rangoTexto(p.desde, p.hasta)}
            {p.anterior && <> · comparado con {p.anterior.nombre} ({rangoTexto(p.anterior.desde, p.anterior.hasta)})</>}
            {p.id === "hoy" && (
              <>
                {" "}
                <Ayuda titulo="¿Por qué este día?">«Hoy» es el último día con operaciones en la bitácora. Con los datos del caso (sep–oct 2026) es el 31 de octubre; en producción es el día en curso.</Ayuda>
              </>
            )}
          </span>
        )}
      </div>

      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {q.isPending && <Carga />}
      {r && (
        <div className="rejilla" style={{ opacity: q.isPlaceholderData ? 0.6 : 1, transition: "opacity .15s" }}>
          <Franja r={r} />
          <div className="fila-principal igualar">
            <Cola r={r} />
            <Embudo r={r} />
          </div>
          <div className="fila-principal">
            <Panel titulo={porHora ? "Operaciones detenidas por hora" : "Operaciones detenidas por día"} der={<span>retenidas y rechazadas</span>}>
              {serie.length ? (
                <Grafica
                  tipo="bars"
                  clave={JSON.stringify(serie.map((s) => [s.clave, s.retener, s.rechazar]))}
                  etiqueta={porHora ? "Operaciones detenidas por hora" : "Operaciones detenidas por día"}
                  datos={{ labels: etiquetas, values: serie.map((s) => s.retener + s.rechazar), format: fmtEntero, height: 210 }}
                />
              ) : (
                <p className="vacio">Todavía no hay decisiones en la bitácora.</p>
              )}
            </Panel>
            <Panel
              titulo={
                <span className="flex items-center gap-2">
                  Latencia p99 {porHora ? "por hora" : "por día"}
                  <Ayuda titulo="Latencia p99">El 99 % de las decisiones de ese tramo tardó menos que este valor dentro de la API. La meta del reto es 300 ms.</Ayuda>
                </span>
              }
              der={<span className="num">p50 {r.motor.latencia_p50_ms != null ? fmtMs(r.motor.latencia_p50_ms) : "—"}</span>}
            >
              {conLatencia.length > 1 ? (
                <Grafica
                  tipo="line"
                  clave={JSON.stringify(conLatencia.map((s) => s.latencia_p99_ms))}
                  etiqueta="Latencia p99 frente a la meta de 300 ms"
                  datos={{
                    labels: conLatencia.map((s) => (porHora ? s.clave : diaCorto(s.clave))),
                    series: [{ name: "p99", values: conLatencia.map((s) => s.latencia_p99_ms) }],
                    format: fmtMs,
                    height: 210,
                    reference: { value: 300, label: "meta 300 ms" },
                    endLabel: true,
                  }}
                />
              ) : (
                <p className="vacio">Pocos datos de latencia en este periodo.</p>
              )}
            </Panel>
          </div>
          <div className="fila-mitades">
            <PorTipo r={r} />
            <Razones r={r} />
          </div>
          {!porHora && <PorHora r={r} />}
          <Desempeno r={r} />
          {r.motor.sin_motor_de_reglas > 0 && (
            <p className="aviso-dev">{contar(r.motor.sin_motor_de_reglas, "decisión", "decisiones")} del periodo se tomaron sin respuesta del motor de reglas (decidió solo el modelo).</p>
          )}
        </div>
      )}
    </>
  );
}
