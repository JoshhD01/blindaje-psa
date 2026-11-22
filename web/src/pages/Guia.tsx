import { useQuery } from "@tanstack/react-query";
import { ErrorBloque, Panel, PillDecision } from "../components/Comunes";
import { api } from "../lib/api";
import { probabilidad, SIN_DATO } from "../lib/formato";

const PASOS = [
  "Abre el caso más urgente: los casos por revisar están ordenados por monto en riesgo.",
  "Lee «Por qué se detuvo»: la decisión final, lo que decía el modelo, las reglas activadas y lo que más pesó.",
  "Verifica con el cliente por los canales oficiales. Nunca pidas claves ni códigos.",
  "Marca la operación como legítima o fraude confirmado y deja una nota de lo que verificaste.",
  "Bloquea la cuenta solo con evidencia: el sistema nunca bloquea cuentas por sí solo.",
];

export function Guia() {
  const q = useQuery({ queryKey: ["glosario"], queryFn: api.glosario, staleTime: Infinity });
  const g = q.data;
  return (
    <>
      <div className="titulo">
        <div>
          <h1>Guía del analista</h1>
          <p className="sub">Qué significa cada cosa que ves en un caso y cómo trabajar los casos por revisar. Los umbrales de las reglas son confidenciales y no se muestran.</p>
        </div>
      </div>
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      <div className="fila-mitades" style={{ rowGap: "var(--space-2xl)" }}>
        <Panel titulo="Cómo revisar un caso">
          <ol className="lista grid gap-2">
            {PASOS.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ol>
        </Panel>
        <Panel titulo="Las cuatro decisiones">
          <ul className="grid gap-3" style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {g?.decisiones.map((d) => (
              <li key={d.id} className="grid gap-1">
                <PillDecision d={d.id} />
                <span>{d.descripcion}</span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel titulo="Quién detuvo la operación">
          <dl className="grid gap-3" style={{ margin: 0 }}>
            {g?.origenes.map((o) => (
              <div key={o.id}>
                <dt className="font-medium">{o.id[0].toUpperCase() + o.id.slice(1)}</dt>
                <dd className="m-0 muted">{o.descripcion}</dd>
              </div>
            ))}
          </dl>
        </Panel>
        <Panel titulo="Probabilidad y prioridad">
          <div className="grid gap-3">
            <p>La probabilidad de fraude está calibrada con agosto. Una operación retenida puede mostrar una probabilidad baja: el umbral de retener busca detectar el máximo de fraude con al menos 55 % de precisión.</p>
            <p>Los casos por revisar se ordenan por monto en riesgo (probabilidad × monto). Si una regla dura detuvo la operación, se usa al menos la precisión que esa regla tuvo en validación.</p>
          </div>
        </Panel>
        <Panel titulo="Reglas duras" className="col-span-full">
          <div className="desliza">
          <table className="tabla" style={{ minWidth: 520 }}>
            <thead>
              <tr>
                <th>Regla</th>
                <th>Qué decide</th>
                <th className="der">Precisión en validación</th>
              </tr>
            </thead>
            <tbody>
              {g?.reglas.map((r) => (
                <tr key={r.id} style={{ cursor: "default" }}>
                  <td>
                    <div className="dos-lineas">
                      <span>{r.texto[0].toUpperCase() + r.texto.slice(1)}</span>
                      <span className="linea2 id">{r.id}</span>
                    </div>
                  </td>
                  <td className="muted">{r.accion ?? SIN_DATO}</td>
                  <td className="der num">{r.precision_validacion == null ? SIN_DATO : probabilidad(r.precision_validacion)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </Panel>
        <Panel titulo="Variables que mira el modelo" className="col-span-full">
          <div className="grid gap-6" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
            {g?.grupos.map((gr) => (
              <section key={gr.grupo}>
                <h3 className="mb-2">{gr.grupo}</h3>
                <ul className="grid gap-1 muted" style={{ listStyle: "none", margin: 0, padding: 0 }}>
                  {gr.variables.map((v) => (
                    <li key={v.variable}>{v.nombre}</li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </Panel>
      </div>
    </>
  );
}
