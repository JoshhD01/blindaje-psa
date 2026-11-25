import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Ayuda, ErrorBloque, Esqueleto, PillDecision, nombreDecision } from "../components/Comunes";
import { api, type FiltrosCola } from "../lib/api";
import { fechaHora, miles, pesos, probabilidad, SIN_DATO } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

const PAGINA = 50;
const NOMBRE_TIPO: Record<string, string> = {
  transferencia_inmediata: "Transferencia inmediata", pago_qr: "Pago QR", retiro_corresponsal: "Retiro en corresponsal",
  retiro_cajero: "Retiro en cajero", pago_servicios: "Pago de servicios", recarga_celular: "Recarga de celular",
  compra_tarjeta_virtual: "Compra con tarjeta virtual",
};

export function Casos() {
  const { incluirPruebas, analista } = usePreferencias();
  const [params, setParams] = useSearchParams();
  const navegar = useNavigate();
  const [mostrar, setMostrar] = useState(PAGINA);

  const decision = params.get("decision") ?? "";
  const tipo = params.get("tipo") ?? "";
  const origen = params.get("origen") ?? "todos";
  const texto = params.get("texto") ?? "";
  const montoMin = Number(params.get("monto_min") ?? 0) || 0;
  const asignados = params.get("asignados") === "1";

  const cambiar = (clave: string, valor: string) => {
    const p = new URLSearchParams(params);
    if (!valor || valor === "todos" || valor === "0" || valor === "no") p.delete(clave);
    else p.set(clave, valor);
    setParams(p, { replace: true });
    setMostrar(PAGINA);
  };

  const filtros: FiltrosCola = {
    decision: decision ? [decision] : [], tipo: tipo ? [tipo] : [], origen, texto, monto_min: montoMin,
    incluir_pruebas: incluirPruebas, limite: mostrar, asignados: asignados || undefined,
  };
  // La cola depende de quién pregunta (asignados a mí): el analista va en la clave
  const q = useQuery({ queryKey: ["casos", filtros, analista], queryFn: () => api.casos(filtros), placeholderData: keepPreviousData });
  const d = q.data;
  const hayFiltros = Boolean(tipo || texto || montoMin || origen !== "todos" || asignados);
  const devueltos = d?.bloqueos_devueltos ?? [];

  const tarjetas = [
    { valor: "", nombre: "Todos los pendientes", n: d?.conteos.todos },
    { valor: "retener", nombre: "Retenidas", n: d?.conteos.retener },
    { valor: "rechazar", nombre: "Rechazadas", n: d?.conteos.rechazar },
  ];

  return (
    <>
      <div className="titulo">
        <div>
          <h1>Casos por revisar</h1>
          <p className="sub">
            Operaciones retenidas o rechazadas que esperan a un analista, de la más urgente a la menos urgente.{" "}
            <Ayuda titulo="Riesgo y orden de los casos">
              El riesgo es la probabilidad de fraude del modelo o, si una regla dura detuvo la operación y su precisión en validación es mayor, esa precisión.
              Los casos se ordenan por riesgo × monto: primero lo que más dinero puede costar.
            </Ayuda>
          </p>
        </div>
      </div>

      {devueltos.length > 0 && (
        <section className="banda-campana" aria-label="Bloqueos devueltos a revisión">
          <div>
            <strong>La administración devolvió {devueltos.length === 1 ? "un bloqueo de cuenta" : `${miles(devueltos.length)} bloqueos de cuenta`} a revisión</strong>
            <p className="small">
              Lo revisa un analista distinto al que bloqueó:{" "}
              {devueltos.map((v, i) => (
                <span key={v.id}>
                  {i > 0 && ", "}
                  <Link to={`/casos/${v.id_transaccion}`} className="id">
                    {v.id_transaccion}
                  </Link>{" "}
                  (bloqueó {v.analista_bloqueo})
                </span>
              ))}
              .
            </p>
          </div>
        </section>
      )}

      <div className="conteos mb-5" role="group" aria-label="Filtrar por decisión">
        {tarjetas.map((t) => (
          <button key={t.nombre} type="button" className="conteo" aria-pressed={decision === t.valor} onClick={() => cambiar("decision", t.valor)}>
            <span className="etiqueta">{t.nombre}</span>
            <span className="valor num">{t.n == null ? SIN_DATO : miles(t.n)}</span>
          </button>
        ))}
      </div>

      <div className="mb-5 flex flex-wrap items-end gap-4">
        <div className="campo" style={{ width: 280 }}>
          <label htmlFor="f-texto">Operación, cliente o destino</label>
          <input id="f-texto" name="texto" className="control" defaultValue={texto} placeholder="T00081518, C01020, EXT99413…" onKeyDown={(e) => e.key === "Enter" && cambiar("texto", (e.target as HTMLInputElement).value.trim())} onBlur={(e) => e.target.value.trim() !== texto && cambiar("texto", e.target.value.trim())} />
        </div>
        <div className="campo" style={{ width: 250 }}>
          <label htmlFor="f-tipo">Tipo de operación</label>
          <select id="f-tipo" name="tipo" className="control" value={tipo} onChange={(e) => cambiar("tipo", e.target.value)}>
            <option value="">Todos</option>
            {(d?.tipos ?? []).map((t) => (
              <option key={t} value={t}>
                {NOMBRE_TIPO[t] ?? t}
              </option>
            ))}
          </select>
        </div>
        <div className="campo" style={{ width: 230 }}>
          <label htmlFor="f-origen" className="flex items-center gap-1.5">
            Quién la detuvo
          </label>
          <select id="f-origen" name="origen" className="control" value={origen} onChange={(e) => cambiar("origen", e.target.value)}>
            <option value="todos">Modelo o reglas</option>
            {(d?.origenes ?? []).map((o) => (
              <option key={o} value={o}>
                {o[0].toUpperCase() + o.slice(1)}
              </option>
            ))}
          </select>
        </div>
        <div className="campo" style={{ width: 210 }}>
          <label htmlFor="f-monto">Monto mínimo (COP)</label>
          <select id="f-monto" name="monto_min" className="control" value={String(montoMin)} onChange={(e) => cambiar("monto_min", e.target.value)}>
            {[0, 100_000, 500_000, 1_000_000, 2_000_000].map((m) => (
              <option key={m} value={m}>
                {m ? pesos(m) : "Cualquiera"}
              </option>
            ))}
          </select>
        </div>
        <label className="check" style={{ alignSelf: "center" }}>
          <input type="checkbox" name="asignados" checked={asignados} disabled={!analista} onChange={(e) => cambiar("asignados", e.target.checked ? "1" : "no")} />
          <span>Solo asignados a mí{d ? ` (${miles(d.asignados_a_mi)})` : ""}</span>
        </label>
        {hayFiltros && (
          <button type="button" className="btn texto" onClick={() => { setParams(decision ? { decision } : {}, { replace: true }); setMostrar(PAGINA); }}>
            Quitar filtros
          </button>
        )}
        <span className="ml-auto small muted num">{d ? `${miles(Math.min(d.total, d.casos.length))} de ${miles(d.total)} casos` : ""}</span>
      </div>

      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      <div style={{ overflowX: "auto" }}>
        <table className="tabla fija fijar-primera" style={{ minWidth: 1040 }} aria-busy={q.isFetching}>
          <colgroup>
            <col style={{ width: 196 }} />
            <col style={{ width: 196 }} />
            <col />
            <col style={{ width: 136 }} />
            <col style={{ width: 104 }} />
            <col style={{ width: 96 }} />
            <col style={{ width: 108 }} />
          </colgroup>
          <thead>
            <tr>
              <th>Operación</th>
              <th>Cliente y destino</th>
              <th>Motivo principal</th>
              <th className="der">Monto</th>
              <th className="der">Riesgo</th>
              <th>Modelo</th>
              <th className="der">Decisión</th>
            </tr>
          </thead>
          <tbody>
            {q.isPending &&
              [0, 1, 2, 3, 4, 5].map((i) => (
                <tr key={i}>
                  {[110, 150, 260, 90, 70, 70, 80].map((w, j) => (
                    <td key={j}>
                      <Esqueleto ancho={w} alto={14} />
                    </td>
                  ))}
                </tr>
              ))}
            {d?.casos.map((k) => (
              <tr key={k.id_transaccion} onClick={() => navegar(`/casos/${k.id_transaccion}`)}>
                <td>
                  <div className="dos-lineas">
                    <Link to={`/casos/${k.id_transaccion}`} className="id" onClick={(e) => e.stopPropagation()}>
                      {k.id_transaccion}
                    </Link>
                    <span className="linea2">
                      {k.simulador ? "Simulador, " : ""}
                      {fechaHora(k.fecha_hora)}
                      {k.asignado_a ? `, asignado a ${k.asignado_a}` : ""}
                    </span>
                  </div>
                </td>
                <td>
                  <span className="id">{k.id_cliente}</span> <span className="muted" aria-label="hacia">→</span> <span className="id">{k.id_destino}</span>
                </td>
                <td>
                  <div className="dos-lineas">
                    <span className="clamp" title={k.razones[0]}>{k.razones[0] ?? SIN_DATO}</span>
                    <span className="linea2">{k.operacion}, {k.reglas.length ? `${k.origen} (${k.reglas.length === 1 ? "1 regla" : `${k.reglas.length} reglas`})` : k.origen}</span>
                  </div>
                </td>
                <td className="der num nowrap monto">{pesos(k.monto_cop)}</td>
                <td className="der num">{probabilidad(k.riesgo)}</td>
                <td className="muted">{nombreDecision(k.nivel_modelo)}</td>
                <td className="der">
                  <PillDecision d={k.decision} />
                </td>
              </tr>
            ))}
            {d && d.casos.length === 0 && (
              <tr style={{ cursor: "default" }}>
                <td colSpan={7}>
                  <p className="vacio">{hayFiltros || decision ? "Ningún caso cumple estos filtros." : "No hay casos pendientes: todo está revisado."}</p>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {d && d.casos.length < d.total && (
        <div className="mt-4 flex justify-center">
          <button type="button" className="btn" onClick={() => setMostrar((m) => m + PAGINA)} disabled={q.isFetching}>
            Mostrar {miles(Math.min(PAGINA, d.total - d.casos.length))} más
          </button>
        </div>
      )}
    </>
  );
}
