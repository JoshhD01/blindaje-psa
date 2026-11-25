import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Ayuda, ErrorBloque, Esqueleto, Panel, PillDecision, PillEtiqueta, nombreDecision } from "../components/Comunes";
import { Contribuciones } from "../components/Contribuciones";
import { api, ErrorApi, type CasoDetalle, type Etiqueta } from "../lib/api";
import { entraALista, estadoDecision } from "../lib/decision";
import { conSigno, contar, decimal, fechaHora, marcaDeTiempo, miles, pesos, porcentaje, probabilidad, SIN_DATO } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

const AYUDA_ORIGEN: Record<string, string> = {
  modelo: "El modelo por sí solo detenía la operación y no se activó ninguna regla.",
  reglas: "El modelo la habría dejado pasar o solo desafiar; una regla dura la detuvo.",
  "modelo y reglas": "El modelo ya la detenía y además se activaron reglas que lo confirman.",
};

function Resumen({ c }: { c: CasoDetalle }) {
  const celdas: { nombre: string; valor: ReactNode; ayuda: string }[] = [
    { nombre: "Decisión final", valor: <PillDecision d={c.decision} />, ayuda: "Lo que el motor respondió antes de autorizar: gana lo más estricto entre el modelo y las reglas." },
    { nombre: "Lo que decía el modelo", valor: <span className="cifra">{nombreDecision(c.nivel_modelo)}</span>, ayuda: "La decisión del modelo antes de aplicar las reglas duras." },
    { nombre: "Probabilidad de fraude", valor: <span className="cifra num">{probabilidad(c.puntaje)}</span>, ayuda: "Probabilidad calibrada con agosto. Una operación retenida puede tener una probabilidad baja: el umbral de retener se fija para detectar el máximo de fraude con al menos 55 % de precisión." },
    { nombre: "Quién la detuvo", valor: <span className="cifra">{c.origen ?? SIN_DATO}</span>, ayuda: c.origen ? AYUDA_ORIGEN[c.origen] ?? "" : "Solo aplica a operaciones retenidas o rechazadas." },
  ];
  return (
    <div className="franja cuatro">
      {celdas.map((x) => (
        <div key={x.nombre}>
          <div className="etiqueta flex items-center gap-1.5">
            {x.nombre}
            <Ayuda titulo={x.nombre}>{x.ayuda}</Ayuda>
          </div>
          <div className="mt-2" style={{ minHeight: 34, display: "flex", alignItems: "center" }}>
            {x.valor}
          </div>
        </div>
      ))}
    </div>
  );
}

function PorQue({ c }: { c: CasoDetalle }) {
  return (
    <div className="grid gap-6">
      <Resumen c={c} />
      <section>
        <h2 className="mb-3" style={{ fontSize: "var(--text-section)" }}>
          Razones que se le muestran al equipo
        </h2>
        <ul className="lista grid gap-2">
          {c.razones.map((r) => (
            <li key={r}>{r}</li>
          ))}
        </ul>
      </section>
      <section>
        <h2 className="mb-3 flex items-center gap-2" style={{ fontSize: "var(--text-section)" }}>
          Reglas duras activadas
          <Ayuda titulo="Reglas duras">Controles fijos que aplican siempre, aunque el modelo diga otra cosa. La precisión es la proporción de fraude real entre las operaciones que la regla detuvo en agosto.</Ayuda>
        </h2>
        {c.reglas.length ? (
          <div className="desliza">
          <table className="tabla">
            <thead>
              <tr>
                <th>Regla</th>
                <th>Qué decide</th>
                <th className="der">Precisión</th>
              </tr>
            </thead>
            <tbody>
              {c.reglas.map((r) => (
                <tr key={r.id} style={{ cursor: "default" }}>
                  <td>
                    <div className="dos-lineas">
                      <span>{r.texto[0].toUpperCase() + r.texto.slice(1)}</span>
                      <span className="linea2 id">
                        {r.id}
                      </span>
                    </div>
                  </td>
                  <td className="muted">{r.accion ?? SIN_DATO}</td>
                  <td className="der num">{r.precision_validacion == null ? SIN_DATO : probabilidad(r.precision_validacion)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        ) : (
          <p className="vacio">Ninguna: la decisión es solo del modelo.</p>
        )}
      </section>
      <section>
        <h2 className="mb-1 flex items-center gap-2" style={{ fontSize: "var(--text-section)" }}>
          Qué pesó en el modelo
          <Ayuda titulo="Contribuciones (SHAP)">
            Cuánto movió cada variable, con su valor en esta operación, la decisión del modelo. Se lee con el valor: «destino nuevo = no» en verde significa que el
            destino ya era conocido y eso baja el riesgo. Escala logit: lo que importa es el tamaño relativo.
          </Ayuda>
        </h2>
        <p className="mb-4 small muted">Las 12 variables que más movieron la decisión, cada una con su valor en esta operación.</p>
        <Contribuciones filas={c.contribuciones} />
      </section>
      <p className="small muted">
        Modelo {c.version_modelo}, reglas {c.version_reglas}. Decidida en {decimal(c.latencia_ms, 1)} ms.
        {!c.reglas_ok && " El motor de reglas no respondió: decidió solo el modelo."}
      </p>
    </div>
  );
}

function Variables({ c }: { c: CasoDetalle }) {
  const grupos = new Map<string, CasoDetalle["variables"]>();
  for (const v of c.variables) grupos.set(v.grupo, [...(grupos.get(v.grupo) ?? []), v]);
  return (
    <div className="grid gap-6">
      <p className="muted">
        Todo lo que el modelo vio de esta operación, calculado solo con información anterior a ella. La contribución es lo que esa variable sumó (+) o restó (−) al
        riesgo.
      </p>
      {[...grupos.entries()].map(([g, vs]) => (
        <section key={g}>
          <h2 className="mb-2" style={{ fontSize: "var(--text-section)" }}>
            {g}
          </h2>
          <table className="tabla">
            <thead>
              <tr>
                <th>Variable</th>
                <th className="der">Valor</th>
                <th className="der">Contribución</th>
              </tr>
            </thead>
            <tbody>
              {vs.map((v) => (
                <tr key={v.variable} style={{ cursor: "default" }}>
                  <td>{v.nombre}</td>
                  <td className="der num">{v.valor}</td>
                  <td className="der num" style={{ color: Math.abs(v.contribucion) >= 0.5 ? (v.contribucion > 0 ? "var(--color-amber-ink)" : "var(--color-ink)") : "var(--color-muted)", fontWeight: Math.abs(v.contribucion) >= 0.5 ? 700 : 400 }}>
                    {v.contribucion ? conSigno(v.contribucion, (n) => decimal(n, 2)) : "0"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}

function Historial({ c }: { c: CasoDetalle }) {
  if (!c.revisiones.length)
    return <p className="vacio">{c.revisable ? "Ningún analista ha revisado esta operación todavía." : `No requiere revisión: el motor decidió ${nombreDecision(c.decision).toLowerCase()}.`}</p>;
  return (
    <ul className="grid gap-4" style={{ listStyle: "none", margin: 0, padding: 0 }}>
      {c.revisiones.map((r) => (
        <li key={r.creado_en} className="grid gap-1">
          <div className="flex items-center gap-3">
            <PillEtiqueta e={r.etiqueta} bloqueo={r.bloqueo_cuenta} />
            <span className="muted small">
              {r.analista}, {marcaDeTiempo(r.creado_en)}
            </span>
          </div>
          {r.nota && <p>{r.nota}</p>}
        </li>
      ))}
    </ul>
  );
}

/** Un bloqueo que la administración devolvió: lo revierte o lo mantiene un analista distinto al que bloqueó. */
function BloqueoDevuelto({ c }: { c: CasoDetalle }) {
  const { analista } = usePreferencias();
  const cliente = useQueryClient();
  const [nota, setNota] = useState("");
  const abierta = c.devoluciones.find((d) => !d.resuelto_en);
  const m = useMutation({
    mutationFn: (accion: "revertir" | "mantener") => api.resolverBloqueo(c.id_transaccion, accion, nota),
    onSuccess: () => cliente.invalidateQueries(),
  });
  if (!abierta) return null;
  const mismo = abierta.analista_bloqueo === analista;
  const error = m.error instanceof ErrorApi ? m.error.message : m.error ? String(m.error) : null;
  return (
    <Panel tarjeta titulo="Bloqueo devuelto a revisión">
      <div className="grid gap-3">
        <p>
          {abierta.admin} devolvió el bloqueo de la cuenta <span className="id">{c.id_cliente}</span> que hizo {abierta.analista_bloqueo}: {abierta.comentario}
        </p>
        <div className="campo">
          <label htmlFor="nota-bloqueo">Qué verificaste</label>
          <textarea id="nota-bloqueo" name="nota-bloqueo" className="control" maxLength={500} value={nota} onChange={(e) => setNota(e.target.value)} placeholder="Con quién hablaste y qué evidencia viste" />
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn primario" disabled={mismo || nota.trim().length < 5 || m.isPending} onClick={() => m.mutate("revertir")}>
            Desbloquear la cuenta
          </button>
          <button type="button" className="btn" disabled={mismo || nota.trim().length < 5 || m.isPending} onClick={() => m.mutate("mantener")}>
            Mantener el bloqueo
          </button>
        </div>
        {mismo && <p className="small muted">Tú bloqueaste esta cuenta: la revisión la hace otro analista.</p>}
        {error && (
          <p role="alert" className="error-linea">
            {error}
          </p>
        )}
      </div>
    </Panel>
  );
}

function Decidir({ c }: { c: CasoDetalle }) {
  const { analista } = usePreferencias();
  const cliente = useQueryClient();
  const navegar = useNavigate();
  const [etiqueta, setEtiqueta] = useState<Etiqueta | null>(null);
  const [bloquear, setBloquear] = useState(false);
  const [confirmo, setConfirmo] = useState(false);
  const [nota, setNota] = useState("");
  const m = useMutation({
    mutationFn: () => api.revisar(c.id_transaccion, { etiqueta: etiqueta!, bloquear_cuenta: bloquear, confirmacion: confirmo, nota }),
    onSuccess: () => cliente.invalidateQueries(),
  });
  const siguiente = useQuery({
    queryKey: ["siguiente", c.id_transaccion],
    queryFn: () => api.casos({ limite: 2 }),
    enabled: m.isSuccess,
  });

  if (!c.revisable)
    return (
      <Panel tarjeta titulo="Decisión del analista">
        <p className="muted">Esta operación fue {nombreDecision(c.decision).toLowerCase()} por el motor: no llega a los casos por revisar.</p>
      </Panel>
    );

  if (c.revisiones.length || m.isSuccess) {
    const proximo = siguiente.data?.casos.find((k) => k.id_transaccion !== c.id_transaccion);
    return (
      <Panel tarjeta titulo="Decisión del analista">
        <div className="grid gap-3">
          <p className="flex items-center gap-2">
            <CheckCircle2 size={18} style={{ color: "var(--color-accent)" }} aria-hidden />
            {m.isSuccess ? "Revisión guardada." : "Este caso ya fue revisado."}
          </p>
          {m.data?.destino_en_lista && (
            <p className="small">
              El destino <span className="id">{m.data.destino_en_lista}</span> entró a la lista restrictiva: las próximas operaciones hacia él se rechazan o se desafían.
            </p>
          )}
          {m.data?.bloqueo_cuenta && (
            <p className="small">
              La cuenta <span className="id">{m.data.id_cliente}</span> quedó marcada para bloqueo.
            </p>
          )}
          {!m.isSuccess && <Historial c={c} />}
          <div className="flex flex-wrap gap-2 pt-1">
            {proximo && (
              <button type="button" className="btn primario" onClick={() => navegar(`/casos/${proximo.id_transaccion}`)}>
                Siguiente caso
              </button>
            )}
            <Link className="btn" to="/casos">
              Volver a los casos
            </Link>
          </div>
        </div>
      </Panel>
    );
  }

  const listable = entraALista(c.id_destino);
  const { puede, motivo, boton: texto } = estadoDecision({ analista, etiqueta, bloquear, confirmo });
  const error = m.error instanceof ErrorApi ? m.error.message : m.error ? String(m.error) : null;

  return (
    <Panel tarjeta titulo="Decisión del analista">
      <fieldset className="grid gap-3" style={{ border: 0, margin: 0, padding: 0 }}>
        <legend className="mb-2 muted">¿Qué encontraste al revisar?</legend>
        <label className="check">
          <input type="radio" name="etiqueta" checked={etiqueta === "legitima"} onChange={() => { setEtiqueta("legitima"); setBloquear(false); setConfirmo(false); }} />
          <span>
            <span className="font-medium">Legítima</span>
            <span className="block small muted">El cliente la reconoce. La operación se libera.</span>
          </span>
        </label>
        <label className="check">
          <input type="radio" name="etiqueta" checked={etiqueta === "fraude_confirmado"} onChange={() => setEtiqueta("fraude_confirmado")} />
          <span>
            <span className="font-medium">Fraude confirmado</span>
            <span className="block small muted">
              {listable ? (
                <>
                  El destino <span className="id">{c.id_destino}</span> entra a la lista restrictiva.
                </>
              ) : (
                "Este destino es un cajero o un corresponsal: no entra a la lista restrictiva."
              )}
            </span>
          </span>
        </label>
        {etiqueta === "fraude_confirmado" && (
          <div className="grid gap-3" style={{ paddingLeft: 26 }}>
            <label className="check">
              <input type="checkbox" checked={bloquear} onChange={(e) => { setBloquear(e.target.checked); setConfirmo(false); }} />
              <span>
                Bloquear también la cuenta <span className="id">{c.id_cliente}</span>
              </span>
            </label>
            {bloquear && (
              <label className="check">
                <input type="checkbox" checked={confirmo} onChange={(e) => setConfirmo(e.target.checked)} />
                <span className="small">Confirmo que contacté al cliente o tengo evidencia suficiente. El bloqueo definitivo solo lo decide un analista.</span>
              </label>
            )}
          </div>
        )}
        <div className="campo mt-1">
          <label htmlFor="nota">Nota para el equipo (opcional)</label>
          <textarea id="nota" name="nota" className="control" maxLength={500} value={nota} onChange={(e) => setNota(e.target.value)} placeholder="Qué verificaste y con quién" />
        </div>
        {error && (
          <p role="alert" style={{ color: "var(--color-error)", fontWeight: 500 }}>
            {error}
          </p>
        )}
        <button type="button" className="btn primario" disabled={!puede || m.isPending} onClick={() => m.mutate()} aria-describedby={motivo ? "motivo" : undefined}>
          {m.isPending ? "Guardando…" : texto}
        </button>
        {motivo && (
          <p id="motivo" className="small muted">
            {motivo}
          </p>
        )}
      </fieldset>
    </Panel>
  );
}

export function Caso() {
  const { id = "" } = useParams();
  const [pestana, setPestana] = useState<"porque" | "variables" | "historial">("porque");
  const q = useQuery({ queryKey: ["caso", id], queryFn: () => api.caso(id) });
  const c = q.data;

  return (
    <>
      <div className="miga">
        <Link to="/casos" className="flex items-center gap-1.5">
          <ArrowLeft size={14} aria-hidden /> Casos por revisar
        </Link>
        <span aria-hidden>/</span>
        <span className="id">{id.toUpperCase()}</span>
      </div>
      <div className="titulo">
        <div>
          <h1 className="flex flex-wrap items-center gap-3">
            <span>
              Operación {id.toUpperCase()}
            </span>
            {c && <PillDecision d={c.decision} />}
            {c?.simulador && (
              <span className="pill neutral" title="La hizo el simulador del cliente (/app/cliente), no un cliente real">
                Simulador
              </span>
            )}
          </h1>
          <p className="sub">
            {c ? (
              <>
                {c.operacion} de <span className="num">{pesos(c.monto_cop)}</span> del cliente <span className="id">{c.id_cliente}</span> a{" "}
                <span className="id">{c.id_destino}</span>, {fechaHora(c.fecha_hora)}
              </>
            ) : q.isError ? (
              ""
            ) : (
              <Esqueleto ancho={420} alto={18} />
            )}
          </p>
        </div>
      </div>

      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {c && (
        <div className="fila-caso">
          <div className="min-w-0">
            <div className="pestanas" role="tablist" aria-label="Detalle del caso">
              {([
                ["porque", "Por qué se detuvo"],
                ["variables", `Todas las variables (${miles(c.variables.length)})`],
                ["historial", `Historial${c.revisiones.length ? ` (${c.revisiones.length})` : ""}`],
              ] as const).map(([k, t]) => (
                <button key={k} type="button" role="tab" aria-selected={pestana === k} onClick={() => setPestana(k)}>
                  {t}
                </button>
              ))}
            </div>
            <div role="tabpanel">
              {pestana === "porque" && <PorQue c={c} />}
              {pestana === "variables" && <Variables c={c} />}
              {pestana === "historial" && <Historial c={c} />}
            </div>
          </div>
          <aside className="grid gap-8" style={{ position: "sticky", top: 96 }}>
            <BloqueoDevuelto c={c} />
            <Decidir c={c} />
            <Panel titulo="Datos de la operación">
              <dl className="dl-filas">
                {[
                  ["Monto", pesos(c.monto_cop)],
                  ["Tipo", c.operacion],
                  ["Cliente", c.id_cliente],
                  ["Destino", c.id_destino],
                  ["Fecha", fechaHora(c.fecha_hora)],
                  ["Riesgo para ordenar", porcentaje(c.riesgo * 100)],
                  ["Reglas activadas", contar(c.reglas.length, "regla")],
                  ...(c.asignado_a ? [["Asignado a", c.asignado_a]] : []),
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd className={k === "Cliente" || k === "Destino" ? "id" : "num"}>{v}</dd>
                  </div>
                ))}
              </dl>
            </Panel>
          </aside>
        </div>
      )}
    </>
  );
}
