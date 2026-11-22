import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Titulo } from "../../components/Admin";
import { TablaAuditoria } from "../../components/Auditoria";
import { ErrorBloque, Esqueleto, Panel } from "../../components/Comunes";
import { TarjetaSolicitud } from "../../components/Solicitudes";
import { ErrorApi } from "../../lib/api";
import { apiAdmin, type Campana } from "../../lib/apiAdmin";
import { contar, marcaDeTiempo } from "../../lib/formato";
import { usePreferencias } from "../../lib/preferencias";
import { BandaCampana } from "./Reglas";

/** Un modo campaña que terminó y espera la revisión de otro administrador. */
function RevisarCampana({ c }: { c: Campana }) {
  const { admin } = usePreferencias();
  const cliente = useQueryClient();
  const [nota, setNota] = useState("");
  const m = useMutation({ mutationFn: () => apiAdmin.revisarCampana(c.id, nota), onSuccess: () => cliente.invalidateQueries({ queryKey: ["admin"] }) });
  const propia = c.creado_por === admin;
  return (
    <article className="solicitud">
      <header>
        <h3>
          Modo campaña <span className="id">{c.version}</span>
        </h3>
        <span className="small muted">
          De {c.creado_por}, {marcaDeTiempo(c.creado_en)}. Terminó {c.terminada_por === "sistema" ? "solo al vencer" : `por ${c.terminada_por}`} el {marcaDeTiempo(c.terminada_en)}.
        </span>
      </header>
      <p className="justificacion">{c.motivo}</p>
      <div className="decidir">
        <div className="campo">
          <label htmlFor={`nota-campana-${c.id}`}>Nota de la revisión</label>
          <input id={`nota-campana-${c.id}`} name={`nota-campana-${c.id}`} className="control" maxLength={1000} value={nota} onChange={(e) => setNota(e.target.value)} placeholder="¿Estuvo bien activarlo? ¿Qué se aprendió?" />
        </div>
        <button type="button" className="btn" disabled={propia || nota.trim().length < 5 || m.isPending} onClick={() => m.mutate()}>
          Marcar como revisada
        </button>
      </div>
      {propia && <p className="small muted">La revisa un administrador distinto al que la activó.</p>}
      {m.error != null && <p role="alert" className="error-linea">{m.error instanceof ErrorApi ? m.error.message : String(m.error)}</p>}
    </article>
  );
}

export function ResumenAdmin() {
  const q = useQuery({ queryKey: ["admin", "resumen"], queryFn: apiAdmin.resumen, refetchInterval: 15_000 });
  const r = q.data;
  const pendientes = r ? r.solicitudes_pendientes.length + r.campanas_sin_revisar.length : 0;
  return (
    <>
      <Titulo
        titulo="Administración"
        sub={r ? (pendientes ? `${contar(pendientes, "decisión espera", "decisiones esperan")} a un administrador.` : "Nada espera tu decisión.") : "Lo que espera tu decisión, cómo está el motor y lo último que cambió."}
      />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {r?.campana && <BandaCampana c={r.campana} />}
      <div className="fila-caso">
        <div className="rejilla">
          <Panel titulo="Esperan aprobación" der={<Link to="/admin/reglas">Reglas y umbrales</Link>}>
            {r ? (
              r.solicitudes_pendientes.length ? (
                <div className="grid gap-8">
                  {r.solicitudes_pendientes.map((s) => (
                    <TarjetaSolicitud key={s.id} s={s} />
                  ))}
                </div>
              ) : (
                <p className="vacio">No hay solicitudes pendientes.</p>
              )
            ) : (
              <Esqueleto alto={120} />
            )}
          </Panel>
          {r && r.campanas_sin_revisar.length > 0 && (
            <Panel titulo="Campañas por revisar">
              <div className="grid gap-8">
                {r.campanas_sin_revisar.map((c) => (
                  <RevisarCampana key={c.id} c={c} />
                ))}
              </div>
            </Panel>
          )}
          <Panel titulo="Últimos cambios" der={<Link to="/admin/cumplimiento?pestana=auditoria">Toda la auditoría</Link>}>
            {r ? <TablaAuditoria registros={r.auditoria_reciente} vacio="Todavía no hay acciones de administración." /> : <Esqueleto alto={160} />}
          </Panel>
        </div>
        <aside className="grid gap-8">
          <Panel titulo="El motor ahora">
            {r ? (
              <dl className="dl-filas">
                <div>
                  <dt>Modelo</dt>
                  <dd className="id">{r.motor.version_modelo}</dd>
                </div>
                <div>
                  <dt>Reglas y umbrales</dt>
                  <dd className="id">{r.motor.version_reglas}</dd>
                </div>
                <div>
                  <dt>Estado vivo</dt>
                  <dd>{r.motor.estado_vivo}</dd>
                </div>
              </dl>
            ) : (
              <Esqueleto alto={96} />
            )}
          </Panel>
        </aside>
      </div>
    </>
  );
}
