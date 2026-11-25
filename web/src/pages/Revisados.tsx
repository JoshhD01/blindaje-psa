import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBloque, PillEtiqueta } from "../components/Comunes";
import { api } from "../lib/api";
import { fechaHora, marcaDeTiempo, miles, pesos, SIN_DATO } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

export function Revisados() {
  const { incluirPruebas } = usePreferencias();
  const navegar = useNavigate();
  const q = useQuery({ queryKey: ["revisados", incluirPruebas], queryFn: () => api.revisados(incluirPruebas) });
  const filas = q.data?.revisados ?? [];
  return (
    <>
      <div className="titulo">
        <div>
          <h1>Revisados</h1>
          <p className="sub">Cada decisión de un analista, la más reciente primero. Estas etiquetas alimentan el próximo reentrenamiento.</p>
        </div>
        <span className="acciones small muted num">{q.data ? `${miles(q.data.total)} revisiones` : ""}</span>
      </div>
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      <div style={{ overflowX: "auto" }}>
        <table className="tabla fijar-primera" style={{ minWidth: 860 }}>
          <thead>
            <tr>
              <th>Operación</th>
              <th>Resultado</th>
              <th>Analista</th>
              <th>Nota</th>
              <th className="der">Monto</th>
            </tr>
          </thead>
          <tbody>
            {filas.map((r) => (
              <tr key={r.id_transaccion} onClick={() => navegar(`/casos/${r.id_transaccion}`)}>
                <td>
                  <div className="dos-lineas">
                    <Link to={`/casos/${r.id_transaccion}`} className="id" onClick={(e) => e.stopPropagation()}>
                      {r.id_transaccion}
                    </Link>
                    <span className="linea2">
                      {r.simulador ? "Simulador, " : ""}
                      {r.operacion}, {fechaHora(r.fecha_hora)}
                    </span>
                  </div>
                </td>
                <td>
                  <PillEtiqueta e={r.etiqueta} bloqueo={r.bloqueo_cuenta} />
                </td>
                <td>
                  <div className="dos-lineas">
                    <span>{r.analista}</span>
                    <span className="linea2">{marcaDeTiempo(r.creado_en)}</span>
                  </div>
                </td>
                <td className="recorta muted" style={{ maxWidth: 280 }}>
                  {r.nota ?? SIN_DATO}
                </td>
                <td className="der num monto">{pesos(r.monto_cop)}</td>
              </tr>
            ))}
            {q.data && filas.length === 0 && (
              <tr style={{ cursor: "default" }}>
                <td colSpan={5}>
                  <p className="vacio">Todavía no hay revisiones. Empieza por los casos por revisar.</p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </>
  );
}
