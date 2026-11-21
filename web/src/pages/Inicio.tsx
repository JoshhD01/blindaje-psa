import { useQuery } from "@tanstack/react-query";
import { ArrowRight, RefreshCw } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Ayuda, ErrorBloque, Esqueleto, Panel, PillDecision } from "../components/Comunes";
import { Grafica } from "../components/Grafica";
import { api, type Resumen } from "../lib/api";
import { contar, decimal, diaCorto, fechaHora, miles, pesos, pesosCortos, porcentaje, probabilidad } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

const fmtEntero = (v: number) => miles(v);
const fmtMs = (v: number) => `${miles(v)} ms`;

function Hallazgo({ r }: { r: Resumen }) {
  const { pendientes, monto_en_riesgo_cop, por_origen } = r.cola;
  if (!pendientes) return <>No hay casos esperando revisión.</>;
  const soloReglas = por_origen["reglas"] ?? 0;
  return (
    <>
      {contar(pendientes, "caso")} esperan revisión, con {pesosCortos(monto_en_riesgo_cop)} en riesgo.
      {soloReglas > 0 && ` ${contar(soloReglas, "lo detuvo", "los detuvo")} una regla que el modelo habría dejado pasar.`}
    </>
  );
}

function Embudo({ r }: { r: Resumen }) {
  const d = r.motor.decisiones;
  const total = r.motor.total || 1;
  const detenidas = d.retener + d.rechazar;
  const revisadas = r.revisiones.fraude_confirmado + r.revisiones.legitima;
  const pasos = [
    { nombre: "Operaciones calificadas", valor: r.motor.total, ayuda: "Todas las operaciones que pasaron por el motor antes de autorizarse." },
    { nombre: "Aprobadas sin fricción", valor: d.aprobar },
    { nombre: "Desafiadas al cliente", valor: d.desafiar, ayuda: "El cliente confirma con biometría; no llegan a los analistas." },
    { nombre: "Detenidas para analistas", valor: detenidas, dato: true },
    { nombre: "Revisadas por analistas", valor: revisadas },
  ];
  const ev = r.evaluacion;
  const veces = ev && detenidas ? ev.motor_actual.alertas / detenidas : null;
  return (
    <Panel
      className="estirar"
      titulo={
        <span className="flex items-center gap-2">
          Embudo de decisiones
          <Ayuda titulo="Embudo de decisiones">Cómo el motor reparte cada operación antes de autorizarla. Solo las detenidas llegan a la cola de analistas.</Ayuda>
        </span>
      }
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
      {ev && veces && (
        <p className="al-pie" style={{ paddingTop: 16, marginTop: "auto", borderTop: "1px solid var(--rule)" }}>
          En la misma ventana el motor actual habría generado <span className="num font-medium">{miles(ev.motor_actual.alertas)}</span> alertas:{" "}
          <span className="num">{decimal(veces, 1)}</span> veces más trabajo para el equipo.
        </p>
      )}
    </Panel>
  );
}

function Cola({ r }: { r: Resumen }) {
  const navegar = useNavigate();
  const c = r.cola;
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
          <div className="etiqueta">casos pendientes</div>
        </div>
        <div>
          <div className="cifra num nowrap">{pesosCortos(c.monto_en_riesgo_cop)}</div>
          <div className="etiqueta flex items-center gap-1.5">
            monto en riesgo
            <Ayuda titulo="Monto en riesgo">
              Suma de probabilidad de fraude × monto de cada caso pendiente. Si una regla detuvo la operación, se usa al menos la precisión de esa regla.
            </Ayuda>
          </div>
        </div>
        <div className="resto etiqueta">
          {miles(c.retener)} retenidas · {miles(c.rechazar)} rechazadas
          <br />
          Revisados: {miles(r.revisiones.fraude_confirmado)} fraudes · {miles(r.revisiones.legitima)} legítimas · {miles(r.revisiones.bloqueos)} cuentas bloqueadas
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

function Desempeno({ r }: { r: Resumen }) {
  const ev = r.evaluacion;
  if (!ev) return <Panel titulo="Desempeño frente al motor actual"><p className="vacio">Falta el reporte del modelo (python -m blindaje.train).</p></Panel>;
  const celdas = [
    { nombre: "Falsos positivos", nuevo: porcentaje(ev.blindaje.falsos_positivos_pct), viejo: porcentaje(ev.motor_actual.falsos_positivos_pct), ayuda: "Operaciones legítimas detenidas, sobre todo lo que se detiene. La meta del reto es bajar de 60 %." },
    { nombre: "Fraude detectado", nuevo: porcentaje(ev.blindaje.fraude_detectado_pct), viejo: porcentaje(ev.motor_actual.fraude_detectado_pct) },
    { nombre: "Monto de fraude protegido", nuevo: porcentaje(ev.blindaje.monto_protegido_pct, 2), viejo: porcentaje(ev.motor_actual.monto_protegido_pct) },
    { nombre: "Alertas para analistas", nuevo: miles(ev.blindaje.alertas), viejo: miles(ev.motor_actual.alertas) },
  ];
  return (
    <Panel titulo="Desempeño frente al motor actual" der={<span>{ev.ventana} · {ev.medido_por}</span>}>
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
      <table className="tabla mt-4">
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
    </Panel>
  );
}

function PorQue({ r }: { r: Resumen }) {
  const razones = r.cola.razones_frecuentes;
  const max = Math.max(1, ...razones.map((x) => x.casos));
  const origen = r.cola.por_origen;
  return (
    <Panel titulo="Por qué se detienen los casos pendientes">
      <ul className="grid gap-3.5" style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {razones.map((x, i) => (
          <li key={x.razon} className="grid gap-1.5">
            <div className="flex gap-3">
              <span className="flex-1">{x.razon}</span>
              <span className="num">{miles(x.casos)}</span>
            </div>
            <div className={`barra ${i === 0 ? "dato" : ""}`} style={{ height: 3 }}>
              <span style={{ width: `${(100 * x.casos) / max}%` }} />
            </div>
          </li>
        ))}
        {razones.length === 0 && <li className="vacio">No hay casos pendientes.</li>}
      </ul>
      {Object.keys(origen).length > 0 && (
        <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-2" style={{ paddingTop: 16, borderTop: "1px solid var(--rule)" }}>
          <span className="etiqueta flex items-center gap-1.5">
            Quién los detuvo
            <Ayuda titulo="Origen de la detención">«Modelo»: el modelo solo la detenía. «Reglas»: una regla dura la detuvo y el modelo no. «Modelo y reglas»: los dos.</Ayuda>
          </span>
          {Object.entries(origen).map(([o, n]) => (
            <span key={o}>
              <span className="num font-medium">{miles(n)}</span> <span className="muted">{o}</span>
            </span>
          ))}
        </div>
      )}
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
  const q = useQuery({ queryKey: ["resumen", incluirPruebas], queryFn: () => api.resumen(incluirPruebas), staleTime: 15_000 });
  const r = q.data;
  const dias = r?.por_dia ?? [];

  return (
    <>
      <div className="titulo">
        <div>
          <h1>Resumen de la operación</h1>
          <p className="sub">{r ? <Hallazgo r={r} /> : "Cargando la bitácora…"}</p>
        </div>
        <div className="acciones">
          <span className="small muted text-right">
            Bitácora del {r?.motor.desde ? fechaHora(r.motor.desde).split(",")[0] : "—"} al {r?.motor.hasta ? fechaHora(r.motor.hasta) : "—"}
          </span>
          <button className="btn icono" aria-label="Actualizar" onClick={() => q.refetch()} disabled={q.isFetching}>
            <RefreshCw />
          </button>
          <button className="btn primario" disabled={!r?.cola.primeros.length} onClick={() => r && navegar(`/casos/${r.cola.primeros[0].id_transaccion}`)}>
            Revisar el más urgente
          </button>
        </div>
      </div>

      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {q.isPending && <Carga />}
      {r && (
        <div className="rejilla">
          <div className="fila-principal igualar">
            <Cola r={r} />
            <Embudo r={r} />
          </div>
          <div className="fila-principal">
            <Panel titulo="Operaciones detenidas por día" der={<span>retenidas y rechazadas · {dias.length ? `${diaCorto(dias[0].dia)} a ${diaCorto(dias[dias.length - 1].dia)}` : "—"}</span>}>
              {dias.length ? (
                <Grafica
                  tipo="bars"
                  clave={JSON.stringify(dias.map((d) => [d.dia, d.retener, d.rechazar]))}
                  etiqueta="Operaciones detenidas por día"
                  datos={{ labels: dias.map((d) => diaCorto(d.dia)), values: dias.map((d) => d.retener + d.rechazar), format: fmtEntero, height: 210 }}
                />
              ) : (
                <p className="vacio">Todavía no hay decisiones en la bitácora.</p>
              )}
            </Panel>
            <Panel
              titulo={
                <span className="flex items-center gap-2">
                  Latencia p99 por día
                  <Ayuda titulo="Latencia p99">El 99 % de las decisiones de ese día tardó menos que este valor dentro de la API. La meta del reto es 300 ms.</Ayuda>
                </span>
              }
              der={<span className="num">p50 del periodo {r.motor.latencia_p50_ms != null ? `${decimal(r.motor.latencia_p50_ms)} ms` : "—"}</span>}
            >
              {dias.length ? (
                <Grafica
                  tipo="line"
                  clave={JSON.stringify(dias.map((d) => d.latencia_p99_ms))}
                  etiqueta="Latencia p99 por día frente a la meta de 300 ms"
                  datos={{
                    labels: dias.map((d) => diaCorto(d.dia)),
                    series: [{ name: "p99", values: dias.map((d) => d.latencia_p99_ms) }],
                    format: fmtMs,
                    height: 210,
                    reference: { value: 300, label: "meta 300 ms" },
                    endLabel: true,
                  }}
                />
              ) : (
                <p className="vacio">Sin datos de latencia.</p>
              )}
            </Panel>
          </div>
          <div className="fila-mitades">
            <Desempeno r={r} />
            <PorQue r={r} />
          </div>
          {r.motor.sin_motor_de_reglas > 0 && (
            <p className="aviso-dev">{contar(r.motor.sin_motor_de_reglas, "decisión", "decisiones")} se tomaron sin respuesta del motor de reglas (decidió solo el modelo).</p>
          )}
        </div>
      )}
    </>
  );
}
