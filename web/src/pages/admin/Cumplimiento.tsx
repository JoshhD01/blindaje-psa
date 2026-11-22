import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Titulo } from "../../components/Admin";
import { nombreAccion } from "../../components/Auditoria";
import { ErrorBloque, Esqueleto, Panel, PillDecision, PillEtiqueta } from "../../components/Comunes";
import { ErrorApi } from "../../lib/api";
import { apiAdmin, apiCumplimiento } from "../../lib/apiAdmin";
import { contar, fechaHora, marcaDeTiempo, miles, pesos, SIN_DATO } from "../../lib/formato";

type Pestana = "busqueda" | "habeas" | "auditoria";

function mensaje(e: unknown): string | null {
  return e instanceof ErrorApi ? e.message : e ? String(e) : null;
}

function Busqueda({ texto, buscar }: { texto: string; buscar: (t: string) => void }) {
  const [valor, setValor] = useState(texto);
  const q = useQuery({ queryKey: ["admin", "buscar", texto], queryFn: () => apiCumplimiento.buscar(texto), enabled: texto.length >= 2 });
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    buscar(valor.trim());
  };
  return (
    <div className="rejilla">
      <form className="flex flex-wrap items-end gap-3" onSubmit={enviar} role="search">
        <div className="campo" style={{ flex: "0 1 360px" }}>
          <label htmlFor="buscar-bitacora">Operación, cliente o destino</label>
          <input id="buscar-bitacora" name="buscar-bitacora" className="control" autoComplete="off" maxLength={60} value={valor} onChange={(e) => setValor(e.target.value)} placeholder="T00081518, C01020, EXT99413…" />
        </div>
        <button type="submit" className="btn primario" disabled={valor.trim().length < 2}>
          Buscar en la bitácora
        </button>
      </form>
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {texto.length < 2 ? (
        <p className="vacio">Busca en toda la bitácora, no solo en la cola: también las operaciones aprobadas o desafiadas. Cada expediente que abras queda en la auditoría.</p>
      ) : q.data ? (
        q.data.total ? (
          <Panel titulo={`${contar(q.data.total, "decisión", "decisiones")} para ${q.data.texto}`}>
            <div className="desliza">
              <table className="tabla fijar-primera" style={{ minWidth: 820 }}>
                <thead>
                  <tr>
                    <th>Operación</th>
                    <th>Cliente y destino</th>
                    <th>Motivo principal</th>
                    <th className="der">Monto</th>
                    <th className="der">Decisión</th>
                    <th className="der">Revisión</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.decisiones.map((d) => (
                    <tr key={d.id_transaccion} style={{ cursor: "default" }}>
                      <td>
                        <div className="dos-lineas">
                          <Link to={`/admin/expediente/${d.id_transaccion}`} className="id font-medium">
                            {d.id_transaccion}
                          </Link>
                          <span className="linea2">
                            {d.operacion}, {fechaHora(d.fecha_hora)}
                          </span>
                        </div>
                      </td>
                      <td>
                        <span className="id">{d.id_cliente}</span> <span className="muted" aria-label="hacia">→</span> <span className="id">{d.id_destino}</span>
                      </td>
                      <td className="recorta" style={{ maxWidth: 260 }} title={d.razones[0]}>
                        {d.razones[0] ?? SIN_DATO}
                      </td>
                      <td className="der num monto">{pesos(d.monto_cop)}</td>
                      <td className="der">
                        <PillDecision d={d.decision} />
                      </td>
                      <td className="der">{d.etiqueta ? <PillEtiqueta e={d.etiqueta} bloqueo={d.bloqueo_cuenta} /> : <span className="muted">sin revisión</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        ) : (
          <p className="vacio">Nada en la bitácora coincide con {q.data.texto}.</p>
        )
      ) : (
        <Esqueleto alto={200} />
      )}
    </div>
  );
}

function HabeasData() {
  const cliente = useQueryClient();
  const hoy = new Date().toISOString().slice(0, 10);
  const [idCliente, setIdCliente] = useState("");
  const [tipo, setTipo] = useState<"consulta" | "supresion">("consulta");
  const [recibida, setRecibida] = useState(hoy);
  const [respuesta, setRespuesta] = useState("");
  const [hecho, setHecho] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["admin", "habeas"], queryFn: apiCumplimiento.solicitudesHabeas });
  const m = useMutation({
    mutationFn: () => apiCumplimiento.registrarHabeas(idCliente.trim(), tipo, recibida, respuesta),
    onSuccess: (r) => { setHecho(`Solicitud ${r.id} registrada.`); setRespuesta(""); cliente.invalidateQueries({ queryKey: ["admin", "habeas"] }); },
  });
  const valido = idCliente.trim().length >= 2 && /^\d{4}-\d{2}-\d{2}$/.test(recibida);
  return (
    <div className="fila-caso ancha">
      <Panel titulo="Solicitudes registradas">
        {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
        {q.data ? (
          q.data.solicitudes.length ? (
            <div className="desliza">
              <table className="tabla" style={{ minWidth: 640 }}>
                <thead>
                  <tr>
                    <th>Cliente</th>
                    <th>Tipo</th>
                    <th>Recibida</th>
                    <th>Respuesta</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.solicitudes.map((s) => (
                    <tr key={s.id} style={{ cursor: "default" }}>
                      <td>
                        <Link to={`/admin/habeas/${s.id_cliente}`} className="id font-medium">
                          {s.id_cliente}
                        </Link>
                      </td>
                      <td>{s.tipo === "consulta" ? "Consulta" : "Supresión"}</td>
                      <td className="nowrap">
                        <div className="dos-lineas">
                          <span>{fechaHora(s.recibida_en)}</span>
                          <span className="linea2">registró {s.registrada_por}</span>
                        </div>
                      </td>
                      <td className="recorta muted" style={{ maxWidth: 320 }} title={s.respuesta}>
                        {s.respuesta}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="vacio">No hay solicitudes de hábeas data registradas.</p>
          )
        ) : (
          <Esqueleto alto={160} />
        )}
      </Panel>
      <aside className="grid gap-8 lado-fijo">
        <Panel tarjeta titulo="Atender una solicitud">
          <div className="grid gap-4">
            <p className="small muted">Ley 1581 de 2012: el titular puede saber qué datos se tienen y pedir su supresión. La bitácora es evidencia que la ley obliga a conservar: la supresión se responde sin borrar.</p>
            <div className="campo">
              <label htmlFor="habeas-cliente">Cliente</label>
              <input id="habeas-cliente" name="habeas-cliente" className="control id" autoComplete="off" maxLength={40} value={idCliente} onChange={(e) => setIdCliente(e.target.value)} placeholder="C01020" />
            </div>
            {idCliente.trim().length >= 2 && (
              <Link className="btn" to={`/admin/habeas/${idCliente.trim().toUpperCase()}`}>
                Ver el reporte de sus datos
              </Link>
            )}
            <fieldset className="conjunto">
              <legend className="small font-medium">Qué pide</legend>
              <div className="segmentado" role="radiogroup" aria-label="Tipo de solicitud">
                <button type="button" role="radio" aria-checked={tipo === "consulta"} onClick={() => setTipo("consulta")}>
                  Consulta
                </button>
                <button type="button" role="radio" aria-checked={tipo === "supresion"} onClick={() => setTipo("supresion")}>
                  Supresión
                </button>
              </div>
            </fieldset>
            <div className="campo">
              <label htmlFor="habeas-fecha">Recibida el</label>
              <input id="habeas-fecha" name="habeas-fecha" type="date" className="control" value={recibida} onChange={(e) => setRecibida(e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="habeas-respuesta">Respuesta (opcional)</label>
              <textarea id="habeas-respuesta" name="habeas-respuesta" className="control" maxLength={2000} value={respuesta} onChange={(e) => setRespuesta(e.target.value)} placeholder={tipo === "supresion" ? "Si la dejas vacía: no procede por obligación legal de conservación" : "Si la dejas vacía: se entregó el reporte"} />
            </div>
            {hecho && <p className="hecho" role="status">{hecho}</p>}
            <button type="button" className="btn primario" disabled={!valido || m.isPending} onClick={() => m.mutate()}>
              {m.isPending ? "Registrando…" : "Registrar la solicitud"}
            </button>
            {m.error != null && <p className="error-linea" role="alert">{mensaje(m.error)}</p>}
          </div>
        </Panel>
      </aside>
    </div>
  );
}

function Auditoria() {
  const [quien, setQuien] = useState("");
  const [accion, setAccion] = useState("");
  const q = useQuery({ queryKey: ["admin", "auditoria", quien, accion], queryFn: () => apiAdmin.auditoria({ quien: quien || undefined, accion: accion || undefined, limite: 500 }) });
  const registros = q.data?.registros ?? [];
  return (
    <div className="rejilla">
      <div className="flex flex-wrap items-end gap-3">
        <div className="campo" style={{ flex: "0 1 220px" }}>
          <label htmlFor="aud-quien">Quién</label>
          <input id="aud-quien" name="aud-quien" className="control" autoComplete="off" value={quien} onChange={(e) => setQuien(e.target.value.trim())} placeholder="Todos" />
        </div>
        <div className="campo" style={{ flex: "0 1 320px" }}>
          <label htmlFor="aud-accion">Acción</label>
          <select id="aud-accion" name="aud-accion" className="control" value={accion} onChange={(e) => setAccion(e.target.value)}>
            <option value="">Todas</option>
            {(q.data?.acciones ?? []).map((a) => (
              <option key={a} value={a}>
                {nombreAccion(a)}
              </option>
            ))}
          </select>
        </div>
        <span className="ml-auto small muted num">{q.data ? `${miles(registros.length)} registros` : ""}</span>
      </div>
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {q.data ? (
        registros.length ? (
          <div className="desliza">
            <table className="tabla" style={{ minWidth: 820 }}>
              <thead>
                <tr>
                  <th>Cuándo</th>
                  <th>Quién</th>
                  <th>Qué hizo</th>
                  <th>Sobre</th>
                  <th>Detalle</th>
                </tr>
              </thead>
              <tbody>
                {registros.map((r) => {
                  const detalle = Object.entries(r.detalle)
                    .filter(([, v]) => v != null && v !== "")
                    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : String(v)}`)
                    .join(" · ");
                  return (
                    <tr key={r.id} style={{ cursor: "default" }}>
                      <td className="nowrap num">{marcaDeTiempo(r.creado_en)}</td>
                      <td>
                        <div className="dos-lineas">
                          <span>{r.quien}</span>
                          <span className="linea2">{r.rol}</span>
                        </div>
                      </td>
                      <td>{nombreAccion(r.accion)}</td>
                      <td className="id">{r.objeto || SIN_DATO}</td>
                      <td className="recorta muted" style={{ maxWidth: 320 }} title={detalle}>
                        {detalle || SIN_DATO}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="vacio">Ningún registro coincide.</p>
        )
      ) : (
        <Esqueleto alto={200} />
      )}
    </div>
  );
}

export function Cumplimiento() {
  const [params, setParams] = useSearchParams();
  const pestana = (params.get("pestana") as Pestana) || "busqueda";
  const texto = params.get("texto") ?? "";
  const ir = (p: Pestana, extra: Record<string, string> = {}) => setParams({ pestana: p, ...extra }, { replace: true });
  return (
    <>
      <Titulo titulo="Cumplimiento" sub="Expedientes para auditores, la Superintendencia o la Fiscalía; solicitudes de hábeas data y la auditoría de cada acción de administración." />
      <div className="pestanas" role="tablist" aria-label="Cumplimiento">
        {([
          ["busqueda", "Búsqueda y expedientes"],
          ["habeas", "Hábeas data"],
          ["auditoria", "Auditoría"],
        ] as const).map(([k, t]) => (
          <button key={k} type="button" role="tab" aria-selected={pestana === k} onClick={() => ir(k)}>
            {t}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {pestana === "busqueda" && <Busqueda texto={texto} buscar={(t) => ir("busqueda", t ? { texto: t } : {})} />}
        {pestana === "habeas" && <HabeasData />}
        {pestana === "auditoria" && <Auditoria />}
      </div>
    </>
  );
}
