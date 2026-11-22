import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { ErrorBloque, Esqueleto, PillDecision, PillEtiqueta } from "../../components/Comunes";
import { apiCumplimiento } from "../../lib/apiAdmin";
import { fechaHora, marcaDeTiempo, miles, pesos } from "../../lib/formato";
import { BarraDocumento, Seccion } from "./Expediente";

/** Reporte para el titular (Ley 1581): qué operaciones suyas calificó el motor y qué pasó con ellas. */
export function Habeas() {
  const { cliente = "" } = useParams();
  const q = useQuery({ queryKey: ["admin", "habeas", cliente], queryFn: () => apiCumplimiento.habeas(cliente) });
  const h = q.data;
  return (
    <article className="documento">
      <BarraDocumento volver="/admin/cumplimiento?pestana=habeas" texto="Hábeas data" />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {!h && !q.isError && <Esqueleto alto={400} />}
      {h && (
        <>
          <header className="doc-cabeza">
            <p className="small muted">BLINDAJE PSA · Reporte de datos personales (Ley 1581 de 2012)</p>
            <h1>
              Cliente <span className="id">{h.id_cliente}</span>
            </h1>
            <p className="small muted">
              Generado por {h.generado_por} el {marcaDeTiempo(h.generado_en)}. La consulta quedó en la auditoría.
            </p>
          </header>
          <Seccion titulo="Para qué se usan">
            <p style={{ maxWidth: "72ch" }}>{h.finalidad}</p>
          </Seccion>
          <Seccion titulo="Resumen">
            <dl className="dl-filas doc-datos">
              {(
                [
                  ["Operaciones calificadas", miles(h.resumen.operaciones)],
                  ["Detenidas para revisión", miles(h.resumen.detenidas)],
                  ["Con confirmación en la app (desafío)", miles(h.resumen.desafiadas)],
                  ["Revisadas por un analista", miles(h.resumen.revisadas)],
                  ["Bloqueos de cuenta", miles(h.resumen.bloqueos)],
                  ["Veces como destino de otras operaciones", miles(h.resumen.como_destino)],
                  ["En la lista restrictiva", h.resumen.en_lista_restrictiva == null ? "sin dato" : h.resumen.en_lista_restrictiva ? "Sí" : "No"],
                ] as [string, string][]
              ).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd className="num">{v}</dd>
                </div>
              ))}
            </dl>
          </Seccion>
          <Seccion titulo="Operaciones">
            {h.operaciones.length ? (
              <div className="desliza">
              <table className="tabla" style={{ minWidth: 560 }}>
                <thead>
                  <tr>
                    <th>Operación</th>
                    <th>Destino</th>
                    <th className="der">Monto</th>
                    <th className="der">Decisión</th>
                    <th className="der">Revisión</th>
                  </tr>
                </thead>
                <tbody>
                  {h.operaciones.map((o) => (
                    <tr key={o.id_transaccion} style={{ cursor: "default" }}>
                      <td>
                        <div className="dos-lineas">
                          <span className="id">{o.id_transaccion}</span>
                          <span className="linea2">
                            {o.operacion}, {fechaHora(o.fecha_hora)}
                          </span>
                        </div>
                      </td>
                      <td className="id">{o.id_destino}</td>
                      <td className="der num">{pesos(o.monto_cop)}</td>
                      <td className="der">
                        <PillDecision d={o.decision} />
                      </td>
                      <td className="der">{o.etiqueta ? <PillEtiqueta e={o.etiqueta} bloqueo={o.bloqueo_cuenta} /> : <span className="muted">no aplica</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            ) : (
              <p className="muted">La bitácora no tiene operaciones de este cliente.</p>
            )}
          </Seccion>
          {h.solicitudes.length > 0 && (
            <Seccion titulo="Solicitudes anteriores">
              <ul className="grid gap-2" style={{ margin: 0, paddingLeft: 18 }}>
                {h.solicitudes.map((s) => (
                  <li key={s.id}>
                    {s.tipo === "consulta" ? "Consulta" : "Supresión"} recibida el {fechaHora(s.recibida_en)}: {s.respuesta}
                  </li>
                ))}
              </ul>
            </Seccion>
          )}
        </>
      )}
    </article>
  );
}
