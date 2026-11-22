import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { nombreAccion } from "../../components/Auditoria";
import { ErrorBloque, Esqueleto, PillDecision, PillEtiqueta } from "../../components/Comunes";
import { Contribuciones } from "../../components/Contribuciones";
import { apiCumplimiento } from "../../lib/apiAdmin";
import { contar, fechaHora, marcaDeTiempo, miles, pesos, porcentaje, SIN_DATO } from "../../lib/formato";

/** Sección del documento imprimible: título y contenido, sin cajas. */
export function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="doc-seccion">
      <h2>{titulo}</h2>
      {children}
    </section>
  );
}

export function BarraDocumento({ volver, texto }: { volver: string; texto: string }) {
  return (
    <div className="miga no-imprimir flex flex-wrap items-center justify-between gap-3">
      <Link to={volver} className="flex items-center gap-1.5">
        <ArrowLeft size={14} aria-hidden /> {texto}
      </Link>
      <button type="button" className="btn" onClick={() => window.print()}>
        <Printer aria-hidden /> Imprimir o guardar en PDF
      </button>
    </div>
  );
}

export function Expediente() {
  const { id = "" } = useParams();
  const q = useQuery({ queryKey: ["admin", "expediente", id], queryFn: () => apiCumplimiento.expediente(id) });
  const e = q.data;
  return (
    <article className="documento">
      <BarraDocumento volver="/admin/cumplimiento" texto="Cumplimiento" />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {!e && !q.isError && <Esqueleto alto={400} />}
      {e && (
        <>
          <header className="doc-cabeza">
            <p className="small muted">BLINDAJE PSA · Expediente de una decisión automática</p>
            <h1 className="flex flex-wrap items-center gap-3">
              Operación <span className="id">{e.id_transaccion}</span> <PillDecision d={e.decision} />
            </h1>
            <p className="small muted">
              Generado por {e.generado_por} el {marcaDeTiempo(e.generado_en)}. La consulta quedó en la auditoría. No incluye los umbrales del motor (confidenciales): solo sus versiones.
            </p>
          </header>

          <Seccion titulo="La operación">
            <dl className="dl-filas doc-datos">
              {(
                [
                  ["Fecha y hora", fechaHora(e.fecha_hora)],
                  ["Tipo", e.operacion],
                  ["Monto", pesos(e.monto_cop)],
                  ["Cliente", <span className="id">{e.id_cliente}</span>],
                  ["Destino", <span className="id">{e.id_destino}</span>],
                  ["Destino en la lista restrictiva hoy", e.destino_en_lista == null ? SIN_DATO : e.destino_en_lista ? "Sí" : "No"],
                ] as [string, ReactNode][]
              ).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
          </Seccion>

          <Seccion titulo="La decisión del motor">
            <dl className="dl-filas doc-datos">
              {(
                [
                  ["Decisión final", <PillDecision d={e.decision} />],
                  ["Lo que decidía el modelo solo", e.nivel_modelo ?? SIN_DATO],
                  ["Quién la detuvo", e.origen ?? SIN_DATO],
                  ["Puntaje calibrado", porcentaje(e.puntaje * 100)],
                  ["Versión del modelo", <span className="id">{e.version_modelo}</span>],
                  ["Versión de reglas y umbrales", <span className="id">{e.version_reglas}</span>],
                  ["Motor de reglas respondió", e.reglas_ok ? "Sí" : "No: decidió el modelo"],
                  ["Latencia", `${miles(e.latencia_ms)} ms`],
                ] as [string, ReactNode][]
              ).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v}</dd>
                </div>
              ))}
            </dl>
            <h3 className="font-medium mt-6 mb-2">Razones</h3>
            <ul className="grid gap-1" style={{ margin: 0, paddingLeft: 18 }}>
              {e.razones.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
            <h3 className="font-medium mt-6 mb-2">Reglas duras activadas</h3>
            {e.reglas.length ? (
              <ul className="grid gap-1" style={{ margin: 0, paddingLeft: 18 }}>
                {e.reglas.map((r) => (
                  <li key={r.id}>
                    <span className="id">{r.id}</span>: {r.texto}. Decide {r.accion ?? SIN_DATO}.
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Ninguna.</p>
            )}
          </Seccion>

          <Seccion titulo="Qué pesó en el modelo (SHAP)">
            <Contribuciones filas={e.contribuciones} />
          </Seccion>

          <Seccion titulo="Revisión humana">
            {e.revisiones.length ? (
              <ul className="grid gap-2" style={{ margin: 0, paddingLeft: 18 }}>
                {e.revisiones.map((r) => (
                  <li key={r.creado_en}>
                    <span className="flex flex-wrap items-center gap-2">
                      <PillEtiqueta e={r.etiqueta} bloqueo={r.bloqueo_cuenta} /> por {r.analista}, {marcaDeTiempo(r.creado_en)}
                    </span>
                    {r.nota && <span className="block muted">{r.nota}</span>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">{e.revisable ? "Pendiente: ningún analista la ha revisado." : "No requiere revisión (el motor no la detuvo)."}</p>
            )}
            {e.asignado_a && <p className="mt-2">Asignada a {e.asignado_a}.</p>}
            {e.devoluciones.map((d) => (
              <p key={d.id} className="mt-2">
                {d.admin} devolvió el bloqueo a revisión el {marcaDeTiempo(d.creado_en)}: {d.comentario}.{" "}
                {d.resuelto_por ? `${d.resuelto_por} lo ${d.resultado === "revertido" ? "revirtió" : "mantuvo"}: ${d.nota ?? ""}` : "Sin resolver."}
              </p>
            ))}
          </Seccion>

          {e.lista.length > 0 && (
            <Seccion titulo="El destino en la lista restrictiva">
              <ul className="grid gap-1" style={{ margin: 0, paddingLeft: 18 }}>
                {e.lista.map((l) => (
                  <li key={l.id}>
                    Entró por {l.origen}
                    {l.agregado_por ? ` (${l.agregado_por})` : ""} el {marcaDeTiempo(l.creado_en)}
                    {l.quitado_en ? `; salió el ${marcaDeTiempo(l.quitado_en)} (${l.quitado_por})` : ""}.
                  </li>
                ))}
              </ul>
            </Seccion>
          )}

          <Seccion titulo="Acciones de administración sobre el caso">
            {e.auditoria.length ? (
              <ul className="grid gap-1" style={{ margin: 0, paddingLeft: 18 }}>
                {e.auditoria.map((a) => (
                  <li key={a.id}>
                    {marcaDeTiempo(a.creado_en)}: {a.quien} ({a.rol}). {nombreAccion(a.accion)}.
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Ninguna.</p>
            )}
          </Seccion>
          <p className="small muted doc-pie">{contar(e.variables.length, "variable")} registradas con la decisión. Expediente de BLINDAJE PSA; la decisión automática nunca bloquea cuentas: el bloqueo lo decide un analista.</p>
        </>
      )}
    </article>
  );
}
