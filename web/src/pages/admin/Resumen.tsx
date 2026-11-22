import { useQuery } from "@tanstack/react-query";
import { ErrorBloque, Esqueleto, Panel } from "../../components/Comunes";
import { Titulo } from "../../components/Admin";
import { TablaAuditoria } from "../../components/Auditoria";
import { apiAdmin } from "../../lib/apiAdmin";

export function ResumenAdmin() {
  const q = useQuery({ queryKey: ["admin", "resumen"], queryFn: apiAdmin.resumen, refetchInterval: 15_000 });
  const r = q.data;
  return (
    <>
      <Titulo titulo="Administración" sub="Lo que espera tu decisión, cómo está el motor y lo último que cambió." />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      <div className="rejilla">
        <Panel titulo="El motor ahora">
          {r ? (
            <dl className="dl-filas">
              <div>
                <dt>Modelo</dt>
                <dd className="id">{r.motor.version_modelo}</dd>
              </div>
              <div>
                <dt>Reglas</dt>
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
        <Panel titulo="Últimos cambios">
          {r ? <TablaAuditoria registros={r.auditoria_reciente} vacio="Todavía no hay acciones de administración." /> : <Esqueleto alto={160} />}
        </Panel>
      </div>
    </>
  );
}
