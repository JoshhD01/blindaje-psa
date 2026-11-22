import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Ayuda, ErrorBloque, Esqueleto, Panel, PillDecision } from "../components/Comunes";
import { Barras, Linea } from "../components/Graficas";
import { api, type PeriodoId, type Resumen } from "../lib/api";
import { contar, decimal, diaCorto, miles, pesos, pesosCortos, porcentaje, probabilidad, SIN_DATO } from "../lib/formato";
import { BASE_CORTA, cambio, enFrase, esPeriodo, PERIODOS, rangoTexto, type Sentido } from "../lib/periodo";
import { usePreferencias } from "../lib/preferencias";

const fmtEntero = (v: number) => miles(v);
const fmtMs = (v: number) => `${decimal(v, 1)} ms`;
const MADRUGADA = [0, 1, 2, 3, 4];

/** El cambio frente al periodo anterior: ámbar si empeora, tinta si mejora, gris si solo es volumen. */
function Cambio({ r, actual, anterior, sentido, formato }: { r: Resumen; actual: number | null; anterior: number | null | undefined; sentido: Sentido; formato?: (n: number) => string }) {
  const base = r.periodo ? BASE_CORTA[r.periodo.id] : null;
  const c = base ? cambio(actual, anterior, sentido, base, formato) : null;
  if (!c) return null;
  return <span className={`cambio ${c.tono} num`}>{c.texto}</span>;
}

/** Cambio sin el nombre del periodo, para columnas que ya lo dicen en la cabeza. */
function CambioCorto({ actual, anterior }: { actual: number; anterior: number | null }) {
  if (anterior == null) return <span className="muted">{SIN_DATO}</span>;
  const d = actual - anterior;
  const tono = d > 0 ? "malo" : d < 0 ? "bueno" : "neutro";
  return <span className={`cambio ${tono} num`}>{d === 0 ? "igual" : `${d > 0 ? "+" : "−"}${miles(Math.abs(d))}`}</span>;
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
      {comparacion}.
    </>
  );
}

function Selector({ periodo, cambiar }: { periodo: PeriodoId; cambiar: (p: PeriodoId) => void }) {
  return (
    <div className="segmentado" role="radiogroup" aria-label="Periodo de las métricas">
      {PERIODOS.map((p) => (
        <button key={p.id} type="button" role="radio" aria-checked={periodo === p.id} onClick={() => cambiar(p.id)}>
          {p.corto}
        </button>
      ))}
    </div>
  );
}

/** La firma: la cola como un tablero de salidas, en la única placa de tinta de la pantalla. */
function Tablero({ r }: { r: Resumen }) {
  const navegar = useNavigate();
  const c = r.cola;
  const o = c.por_origen;
  const primero = c.primeros[0];
  return (
    <section className="tablero" aria-labelledby="t-cola">
      <div className="resumen">
        <h2 id="t-cola">Casos por revisar</h2>
        <div>
          <div className="figura num">{miles(c.pendientes)}</div>
          <p className="apoyo mt-2">operaciones detenidas que esperan a un analista</p>
        </div>
        <dl className="num">
          <dt>Retenidas</dt>
          <dd>{miles(c.retener)}</dd>
          <dt>Rechazadas</dt>
          <dd>{miles(c.rechazar)}</dd>
          <dt className="flex items-center gap-2">
            Monto en riesgo
            <Ayuda titulo="Monto en riesgo">Suma de riesgo por monto de cada caso pendiente. El riesgo es la probabilidad del modelo o, si una regla detuvo la operación, la precisión de esa regla cuando es mayor.</Ayuda>
          </dt>
          <dd>{pesosCortos(c.monto_en_riesgo_cop)}</dd>
          <dt>Detuvo solo el modelo</dt>
          <dd>{miles(o["modelo"] ?? 0)}</dd>
          <dt>Modelo y reglas</dt>
          <dd>{miles(o["modelo y reglas"] ?? 0)}</dd>
          <dt>Solo las reglas</dt>
          <dd>{miles(o["reglas"] ?? 0)}</dd>
        </dl>
        <div className="acciones">
          <button type="button" className="btn primario" disabled={!primero} onClick={() => primero && navegar(`/casos/${primero.id_transaccion}`)}>
            Revisar el más urgente
          </button>
          <Link className="btn" to="/casos">
            Ver todos los casos
          </Link>
        </div>
      </div>
      <div className="desliza">
        <table className="tabla fija fijar-primera" style={{ minWidth: 560 }}>
          <colgroup>
            <col style={{ width: 132 }} />
            <col className="ocultar-movil" />
            <col style={{ width: 140 }} />
            <col style={{ width: 100 }} />
            <col style={{ width: 104 }} />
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
                    <Link to={`/casos/${k.id_transaccion}`} className="id font-medium" onClick={(e) => e.stopPropagation()}>
                      {k.id_transaccion}
                    </Link>
                    <span className="linea2">{diaCorto(k.fecha_hora)}</span>
                  </div>
                </td>
                <td className="ocultar-movil">
                  <div className="dos-lineas">
                    <span className="clamp" title={k.razones[0]}>{k.razones[0] ?? SIN_DATO}</span>
                    <span className="linea2">{k.operacion}</span>
                  </div>
                </td>
                <td className="der monto">{pesos(k.monto_cop)}</td>
                <td className="der">{probabilidad(k.riesgo)}</td>
                <td className="der">
                  <PillDecision d={k.decision} />
                </td>
              </tr>
            ))}
            {c.primeros.length === 0 && (
              <tr>
                <td colSpan={5}>
                  <p className="vacio">No hay casos pendientes: todo está revisado.</p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Una cifra principal (las detenidas) y sus compañeras en filas, con el cambio frente al periodo anterior. */
function Cifras({ r }: { r: Resumen }) {
  const m = r.motor;
  const a = r.motor_anterior;
  const rev = r.revisiones_periodo;
  const filas: [string, string, ReactNode][] = [
    ["Monto detenido", pesosCortos(m.monto_detenido_cop), <Cambio r={r} actual={m.monto_detenido_cop} anterior={a?.monto_detenido_cop} sentido="bajo-es-mejor" formato={pesosCortos} />],
    ["Desafiadas al cliente", miles(m.decisiones.desafiar), <Cambio r={r} actual={m.decisiones.desafiar} anterior={a?.decisiones.desafiar} sentido="bajo-es-mejor" />],
    ["Operaciones calificadas", miles(m.total), <Cambio r={r} actual={m.total} anterior={a?.total} sentido="neutro" />],
    ["Fraudes confirmados", miles(rev?.actual.fraude_confirmado ?? 0), <Cambio r={r} actual={rev?.actual.fraude_confirmado ?? null} anterior={rev?.anterior?.fraude_confirmado} sentido="neutro" />],
    ["Latencia p99", m.latencia_p99_ms == null ? SIN_DATO : fmtMs(m.latencia_p99_ms), <Cambio r={r} actual={m.latencia_p99_ms} anterior={a?.latencia_p99_ms} sentido="bajo-es-mejor" formato={fmtMs} />],
  ];
  return (
    <Panel titulo="Cifras del periodo" der={r.periodo && BASE_CORTA[r.periodo.id] ? <span>cambio vs {BASE_CORTA[r.periodo.id]}</span> : null}>
      <dl className="dl-filas num" style={{ marginTop: "calc(-1 * var(--space-xs))" }}>
        {filas.map(([k, v, c]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>
              <span className="block font-medium">{v}</span>
              {c}
            </dd>
          </div>
        ))}
      </dl>
      <div className="mt-6">
        <div className="etiqueta flex items-center gap-2">
          Detenidas para analistas
          <Ayuda titulo="Detenidas">Operaciones retenidas o rechazadas en el periodo. Son las que llegan a los casos por revisar. Más detenidas suele significar más intentos de fraude.</Ayuda>
        </div>
        <div className="mt-2 flex flex-wrap items-baseline gap-3">
          <span className="cifra-lider num">{miles(m.detenidas)}</span>
          <Cambio r={r} actual={m.detenidas} anterior={a?.detenidas} sentido="bajo-es-mejor" />
        </div>
      </div>
    </Panel>
  );
}

function Razones({ r }: { r: Resumen }) {
  const razones = r.comportamiento?.razones ?? [];
  const max = Math.max(1, ...razones.map((x) => x.casos));
  const base = r.periodo ? BASE_CORTA[r.periodo.id] : null;
  return (
    <Panel titulo="Por qué se detuvieron" der={base ? <span>cambio vs {base}</span> : null}>
      {razones.length ? (
        <ul className="grid gap-4" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {razones.map((x, i) => (
            <li key={x.razon} className="grid gap-2">
              <div className="flex gap-3">
                <span className="flex-1">{x.razon[0].toUpperCase() + x.razon.slice(1)}</span>
                <span className="num font-medium">{miles(x.casos)}</span>
                {base && (
                  <span style={{ width: 56, textAlign: "right" }}>
                    <CambioCorto actual={x.casos} anterior={x.anterior} />
                  </span>
                )}
              </div>
              <div className={`barra ${i === 0 ? "dato" : ""}`}>
                <span style={{ width: `${(100 * x.casos) / max}%` }} />
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="vacio">El motor no detuvo operaciones en este periodo.</p>
      )}
    </Panel>
  );
}

function PorTipo({ r }: { r: Resumen }) {
  const filas = r.comportamiento?.por_tipo ?? [];
  const base = r.periodo ? BASE_CORTA[r.periodo.id] : null;
  return (
    <Panel titulo="Por tipo de operación" der={base ? <span>cambio vs {base}</span> : null}>
      {filas.length ? (
        <div className="desliza">
          <table className="tabla">
            <thead>
              <tr>
                <th>Tipo</th>
                <th className="der">Detenidas</th>
                <th className="der">Monto</th>
                {base && <th className="der">Cambio</th>}
              </tr>
            </thead>
            <tbody>
              {filas.map((f) => (
                <tr key={f.tipo} style={{ cursor: "default" }}>
                  <td>{f.operacion}</td>
                  <td className="der num font-medium">{miles(f.detenidas)}</td>
                  <td className="der num nowrap">{pesosCortos(f.monto_cop)}</td>
                  {base && (
                    <td className="der">
                      <CambioCorto actual={f.detenidas} anterior={f.anterior} />
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="vacio">El motor no detuvo operaciones en este periodo.</p>
      )}
    </Panel>
  );
}

function PorHora({ r }: { r: Resumen }) {
  const horas = r.comportamiento?.por_hora ?? [];
  const total = horas.reduce((a, b) => a + b, 0);
  const madrugada = MADRUGADA.reduce((a, h) => a + (horas[h] ?? 0), 0);
  return (
    <Panel titulo="A qué hora se detienen" der={total ? <span>{porcentaje((100 * madrugada) / total)} de madrugada</span> : null}>
      {total ? (
        <>
          <Barras
            etiquetas={horas.map((_, h) => `${String(h).padStart(2, "0")} h`)}
            valores={horas}
            resaltar={MADRUGADA}
            color="var(--color-chart-muted)"
            formato={fmtEntero}
            cada={6}
            alto={180}
            descripcion="Operaciones detenidas por hora del día; la madrugada, de 00 a 04 h, en ámbar"
          />
          <p className="small muted mt-3">En ámbar, de 00 a 04 h.</p>
        </>
      ) : (
        <p className="vacio">El motor no detuvo operaciones en este periodo.</p>
      )}
    </Panel>
  );
}

/** Cómo repartió el motor las operaciones del periodo: una barra apilada en lugar de un embudo de tarjetas. */
function Reparto({ r }: { r: Resumen }) {
  const d = r.motor.decisiones;
  const total = r.motor.total || 1;
  const rev = r.revisiones_periodo?.actual;
  const partes = [
    { id: "aprobar", nombre: "Aprobadas sin fricción", n: d.aprobar, color: "var(--color-chart-muted)" },
    { id: "desafiar", nombre: "Desafiadas al cliente", n: d.desafiar, color: "var(--color-ink-2)" },
    { id: "retener", nombre: "Retenidas", n: d.retener, color: "var(--color-accent-2)" },
    { id: "rechazar", nombre: "Rechazadas", n: d.rechazar, color: "var(--color-ink)" },
  ];
  return (
    <Panel titulo="Cómo decidió el motor" der={<span className="num">{contar(r.motor.total, "operación", "operaciones")}</span>}>
      <div className="apilada" role="img" aria-label={partes.map((p) => `${p.nombre}: ${miles(p.n)}`).join(", ")}>
        {partes.map((p) => (p.n ? <span key={p.id} style={{ flex: p.n, background: p.color }} /> : null))}
      </div>
      <dl className="dl-filas num mt-4" style={{ gridTemplateColumns: "auto minmax(0, 1fr) auto auto" }}>
        {partes.map((p) => (
          <div key={p.id}>
            <dt style={{ paddingRight: 0 }}>
              <span aria-hidden style={{ display: "inline-block", width: 12, height: 12, background: p.color, verticalAlign: "-1px" }} />
            </dt>
            <dd style={{ textAlign: "left", paddingLeft: 12 }}>{p.nombre}</dd>
            <dd className="font-medium">{miles(p.n)}</dd>
            <dd className="muted" style={{ paddingLeft: 16, width: 88 }}>
              {porcentaje((100 * p.n) / total)}
            </dd>
          </div>
        ))}
      </dl>
      {rev && <p className="small muted mt-3">{contar(rev.fraude_confirmado + rev.legitima, "operación revisada", "operaciones revisadas")} por analistas en el periodo.</p>}
    </Panel>
  );
}

function Latencia({ r }: { r: Resumen }) {
  const porHora = r.periodo?.granularidad === "hora";
  const s = r.serie.filter((x) => x.latencia_p99_ms != null);
  return (
    <Panel
      titulo={
        <span className="flex items-center gap-2">
          Latencia p99 {porHora ? "por hora" : "por día"}
          <Ayuda titulo="Latencia p99">El 99 % de las decisiones de ese tramo tardó menos que este valor dentro de la API. La meta del reto es 300 ms.</Ayuda>
        </span>
      }
      der={<span className="num">p50 {r.motor.latencia_p50_ms != null ? fmtMs(r.motor.latencia_p50_ms) : SIN_DATO}</span>}
    >
      {s.length > 1 ? (
        <Linea
          etiquetas={s.map((x) => (porHora ? `${x.clave.slice(0, 2)} h` : diaCorto(x.clave)))}
          valores={s.map((x) => x.latencia_p99_ms)}
          referencia={{ valor: 300, nombre: "meta 300 ms" }}
          formato={(v) => `${miles(v)} ms`}
          alto={180}
          descripcion="Latencia p99 frente a la meta de 300 ms"
        />
      ) : (
        <p className="vacio">Pocos datos de latencia en este periodo.</p>
      )}
    </Panel>
  );
}

function Evaluacion({ r }: { r: Resumen }) {
  const ev = r.evaluacion;
  if (!ev) return null;
  const celdas = [
    { nombre: "Falsos positivos", nuevo: porcentaje(ev.blindaje.falsos_positivos_pct), viejo: porcentaje(ev.motor_actual.falsos_positivos_pct) },
    { nombre: "Fraude detectado", nuevo: porcentaje(ev.blindaje.fraude_detectado_pct), viejo: porcentaje(ev.motor_actual.fraude_detectado_pct) },
    { nombre: "Monto de fraude protegido", nuevo: porcentaje(ev.blindaje.monto_protegido_pct, 2), viejo: porcentaje(ev.motor_actual.monto_protegido_pct) },
    { nombre: "Alertas para analistas", nuevo: miles(ev.blindaje.alertas), viejo: miles(ev.motor_actual.alertas) },
  ];
  return (
    <Panel titulo="Evaluación oficial frente al motor actual" der={<span>{ev.ventana}, medida por {ev.medido_por}. No cambia con el periodo.</span>}>
      <div className="fila-mitades">
        <div className="franja dos">
          {celdas.map((c) => (
            <div key={c.nombre}>
              <div className="etiqueta">{c.nombre}</div>
              <div className="cifra num mt-1">{c.nuevo}</div>
              <div className="antes num">Motor actual: {c.viejo}</div>
            </div>
          ))}
        </div>
        <div className="desliza">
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
                  <td className="der num font-medium">{porcentaje(m.blindaje_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </Panel>
  );
}

function Carga() {
  return (
    <div className="rejilla" aria-busy="true">
      <div className="tablero">
        <div className="grid gap-4">
          <Esqueleto ancho={160} alto={20} />
          <Esqueleto ancho={140} alto={64} />
        </div>
        <div className="grid gap-3">
          {[0, 1, 2, 3, 4].map((i) => (
            <Esqueleto key={i} alto={40} />
          ))}
        </div>
      </div>
      <div className="fila-principal">
        <Esqueleto alto={240} />
        <Esqueleto alto={240} />
      </div>
    </div>
  );
}

export function Inicio() {
  const { incluirPruebas } = usePreferencias();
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

  const cambiar = (nuevo: PeriodoId) => setParams(nuevo === "semana" ? {} : { periodo: nuevo }, { replace: true });

  return (
    <>
      <div className="titulo">
        <div>
          <h1>Resumen de la operación</h1>
          <p className="sub">{r ? <Hallazgo r={r} /> : "Cargando la bitácora…"}</p>
        </div>
        <div className="acciones">
          <button type="button" className="btn icono" aria-label="Actualizar con los datos más recientes" onClick={() => refrescar.mutate()} disabled={q.isFetching || refrescar.isPending}>
            <RefreshCw />
          </button>
        </div>
      </div>

      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {q.isPending && <Carga />}
      {r && (
        <div className="rejilla" style={{ opacity: q.isPlaceholderData ? 0.6 : 1, transition: "opacity var(--dur-short) var(--ease-out)" }}>
          <Tablero r={r} />

          <section className="grid gap-6" aria-labelledby="t-periodo">
            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              <h2 id="t-periodo" style={{ fontSize: "var(--text-xl)" }}>
                En el periodo
              </h2>
              <Selector periodo={periodo} cambiar={cambiar} />
              {p && (
                <span className="small muted">
                  {rangoTexto(p.desde, p.hasta)}
                  {p.anterior && <>, frente a {p.anterior.nombre} ({rangoTexto(p.anterior.desde, p.anterior.hasta)})</>}
                  {p.id === "hoy" && (
                    <>
                      {" "}
                      <Ayuda titulo="Por qué este día">«Hoy» es el último día con operaciones en la bitácora. Con los datos del caso (sep a oct 2026) es el 31 de octubre; en producción es el día en curso.</Ayuda>
                    </>
                  )}
                </span>
              )}
            </div>
            <div className="fila-principal grafica-primero">
              <Panel titulo={porHora ? "Detenidas por hora" : "Detenidas por día"} der={<span>retenidas y rechazadas; en cobalto, el tramo más reciente</span>}>
                {serie.length ? (
                  <Barras
                    etiquetas={serie.map((s) => (porHora ? `${s.clave.slice(0, 2)} h` : diaCorto(s.clave)))}
                    valores={serie.map((s) => s.retener + s.rechazar)}
                    color="var(--color-ink-2)"
                    resaltar={[serie.length - 1]}
                    colorResaltado="var(--color-accent)"
                    formato={fmtEntero}
                    alto={260}
                    descripcion={porHora ? "Operaciones detenidas por hora" : "Operaciones detenidas por día"}
                  />
                ) : (
                  <p className="vacio">Todavía no hay decisiones en la bitácora.</p>
                )}
              </Panel>
              <Cifras r={r} />
            </div>
          </section>

          <div className={porHora ? "fila-mitades" : "fila-tercios"}>
            {!porHora && <PorHora r={r} />}
            <Razones r={r} />
            <PorTipo r={r} />
          </div>
          <div className="fila-mitades">
            <Latencia r={r} />
            <Reparto r={r} />
          </div>
          <Evaluacion r={r} />
          {r.motor.sin_motor_de_reglas > 0 && (
            <p className="aviso-dev">{contar(r.motor.sin_motor_de_reglas, "decisión", "decisiones")} del periodo se tomaron sin respuesta del motor de reglas: decidió solo el modelo.</p>
          )}
        </div>
      )}
    </>
  );
}
