import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Titulo } from "../../components/Admin";
import { ErrorBloque, Esqueleto, Panel } from "../../components/Comunes";
import { ErrorApi } from "../../lib/api";
import { apiLista, type EntradaLista } from "../../lib/apiAdmin";
import { contar, marcaDeTiempo, miles, SIN_DATO } from "../../lib/formato";

const ORIGENES: [EntradaLista["origen"] | "todos", string][] = [
  ["todos", "Todos"],
  ["caso", "Fraude confirmado"],
  ["manual", "Administración"],
  ["api", "API"],
  ["historial", "Estado inicial"],
];
const NOMBRE_ORIGEN: Record<string, string> = { caso: "Fraude confirmado", manual: "Administración", api: "API", historial: "Estado inicial" };
// Solo cuentas Yuma (C…), otras entidades (EXT…) y comercios (COM…): igual que datos.LISTABLE_RE
const LISTABLE = /^(?:C\d|EXT|COM)/i;

function mensaje(e: unknown): string | null {
  return e instanceof ErrorApi ? e.message : e ? String(e) : null;
}

/** La tarjeta de la pantalla: agregar un destino (un administrador) o proponer su retiro (lo aprueba otro). */
function Acciones({ retirar, setRetirar }: { retirar: string; setRetirar: (d: string) => void }) {
  const cliente = useQueryClient();
  const [modo, setModo] = useState<"agregar" | "quitar">(retirar ? "quitar" : "agregar");
  const [destino, setDestino] = useState("");
  const [motivo, setMotivo] = useState("");
  const [vence, setVence] = useState<number | null>(null);
  const [hecho, setHecho] = useState<string | null>(null);
  const refrescar = () => cliente.invalidateQueries({ queryKey: ["admin"] });
  const agregar = useMutation({
    mutationFn: () => apiLista.agregar(destino, motivo, vence),
    onSuccess: (r) => { setHecho(`${r.destino} entró a la lista restrictiva.`); setDestino(""); setMotivo(""); refrescar(); },
  });
  const quitar = useMutation({
    mutationFn: () => apiLista.proponerQuitar(retirar, motivo),
    onSuccess: (s) => { setHecho(`Solicitud ${s.id} creada: otro administrador aprueba el retiro de ${s.objeto}.`); setMotivo(""); setRetirar(""); refrescar(); },
  });
  const modoActual = retirar ? "quitar" : modo;
  const error = mensaje(agregar.error) ?? mensaje(quitar.error);
  const destinoValido = LISTABLE.test(destino.trim());

  return (
    <Panel tarjeta titulo={modoActual === "agregar" ? "Agregar un destino" : "Proponer un retiro"}>
      <div className="grid gap-4">
        <div className="segmentado" role="radiogroup" aria-label="Acción sobre la lista">
          <button type="button" role="radio" aria-checked={modoActual === "agregar"} onClick={() => { setModo("agregar"); setRetirar(""); setHecho(null); }}>
            Agregar
          </button>
          <button type="button" role="radio" aria-checked={modoActual === "quitar"} onClick={() => { setModo("quitar"); setHecho(null); }}>
            Proponer retiro
          </button>
        </div>
        {hecho && <p className="hecho" role="status">{hecho}</p>}
        {modoActual === "agregar" ? (
          <>
            <div className="campo">
              <label htmlFor="destino">Destino</label>
              <input id="destino" name="destino" className="control id" autoComplete="off" maxLength={40} value={destino} onChange={(e) => setDestino(e.target.value)} placeholder="EXT12345, COM0042 o C01020" />
              {destino && !destinoValido && <span className="small error-linea">Solo cuentas Yuma (C…), otras entidades (EXT…) o comercios (COM…). Un cajero o un corresponsal bloquearía a todos sus clientes.</span>}
            </div>
            <div className="campo">
              <label htmlFor="motivo-lista">Motivo</label>
              <textarea id="motivo-lista" name="motivo-lista" className="control" maxLength={1000} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Reporte de otra entidad, requerimiento de la Fiscalía…" />
            </div>
            <div className="campo">
              <label htmlFor="vence">Vence</label>
              <select id="vence" name="vence" className="control" value={vence ?? ""} onChange={(e) => setVence(e.target.value ? Number(e.target.value) : null)}>
                <option value="">No vence</option>
                <option value="7">En 7 días</option>
                <option value="30">En 30 días</option>
                <option value="90">En 90 días</option>
              </select>
            </div>
            <button type="button" className="btn primario" disabled={!destinoValido || motivo.trim().length < 10 || agregar.isPending} onClick={() => agregar.mutate()}>
              {agregar.isPending ? "Agregando…" : "Agregar a la lista"}
            </button>
            <p className="small muted">Entra de inmediato: desde la próxima operación el motor rechaza o desafía los envíos a ese destino.</p>
          </>
        ) : retirar ? (
          <>
            <p>
              Quitar <span className="id font-medium">{retirar}</span> de la lista.
            </p>
            <div className="campo">
              <label htmlFor="justificacion-retiro">Por qué</label>
              <textarea id="justificacion-retiro" name="justificacion-retiro" className="control" maxLength={1000} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Evidencia de que el destino es legítimo" />
            </div>
            <button type="button" className="btn primario" disabled={motivo.trim().length < 10 || quitar.isPending} onClick={() => quitar.mutate()}>
              {quitar.isPending ? "Enviando…" : "Proponer el retiro"}
            </button>
            <p className="small muted">Quitar un destino relaja el control: el retiro lo aprueba otro administrador.</p>
          </>
        ) : (
          <p className="small muted">Elige un destino en la tabla con «Proponer retiro».</p>
        )}
        {error && (
          <p role="alert" className="error-linea">
            {error}
          </p>
        )}
      </div>
    </Panel>
  );
}

/** Destinos con registro que el motor dejó de consultar: pasa al recargar el snapshot en modo pruebas (D2-04). */
function SinAplicar({ destinos }: { destinos: string[] }) {
  const cliente = useQueryClient();
  const reaplicar = useMutation({
    mutationFn: apiLista.reaplicar,
    onSuccess: () => cliente.invalidateQueries({ queryKey: ["admin"] }),
  });
  if (!destinos.length) return null;
  return (
    <section className="banda-campana" aria-label="Registro sin aplicar">
      <div>
        <strong>
          {contar(destinos.length, "destino")} del registro no {destinos.length === 1 ? "bloquea" : "bloquean"} envíos
        </strong>
        <p className="small">
          El estado del motor se recargó desde el snapshot (modo pruebas) y quedó sin lo que se agregó después: {destinos.slice(0, 4).join(", ")}
          {destinos.length > 4 ? ` y ${miles(destinos.length - 4)} más` : ""}. El registro los conserva; al aplicarlo vuelven a bloquear desde la próxima operación.
        </p>
        {reaplicar.error != null && <p className="error-linea">{mensaje(reaplicar.error)}</p>}
      </div>
      <button type="button" className="btn" disabled={reaplicar.isPending} onClick={() => reaplicar.mutate()}>
        {reaplicar.isPending ? "Aplicando…" : "Volver a aplicar el registro"}
      </button>
    </section>
  );
}

export function Lista() {
  const q = useQuery({ queryKey: ["admin", "lista"], queryFn: apiLista.ver });
  const [origen, setOrigen] = useState<EntradaLista["origen"] | "todos">("todos");
  const [texto, setTexto] = useState("");
  const [retirar, setRetirar] = useState("");
  const filas = useMemo(() => {
    const t = texto.trim().toUpperCase();
    return (q.data?.vigentes ?? []).filter((f) => (origen === "todos" || f.origen === origen) && (!t || f.destino.includes(t)));
  }, [q.data, origen, texto]);

  return (
    <>
      <Titulo
        titulo="Lista restrictiva"
        sub={
          q.data
            ? `${contar(q.data.en_estado, "destino")} ${q.data.en_estado === 1 ? "bloquea" : "bloquean"} envíos ahora. Entran con un fraude confirmado, por la API o aquí con un motivo; salen al vencer o con la aprobación de otro administrador.`
            : "Destinos reportados: entran con un fraude confirmado, por la API o aquí con un motivo."
        }
      />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {q.data && <SinAplicar destinos={q.data.sin_aplicar} />}
      <div className="fila-caso ancha">
        <div className="rejilla">
          <Panel titulo="En la lista" der={q.data ? `${miles(filas.length)} de ${miles(q.data.total)}` : undefined}>
            <div className="flex flex-wrap items-end gap-4 mb-4">
              <div className="campo" style={{ flex: "0 1 240px" }}>
                <label htmlFor="buscar-destino">Buscar destino</label>
                <input id="buscar-destino" name="buscar-destino" className="control" autoComplete="off" value={texto} onChange={(e) => setTexto(e.target.value)} />
              </div>
              <div className="segmentado" role="radiogroup" aria-label="Cómo entró">
                {ORIGENES.map(([k, t]) => (
                  <button key={k} type="button" role="radio" aria-checked={origen === k} onClick={() => setOrigen(k)}>
                    {t}
                  </button>
                ))}
              </div>
            </div>
            {q.data ? (
              filas.length ? (
                <div className="desliza">
                  <table className="tabla fijar-primera" style={{ minWidth: 720 }}>
                    <thead>
                      <tr>
                        <th>Destino</th>
                        <th>Cómo entró</th>
                        <th>Motivo</th>
                        <th>Vence</th>
                        <th className="der">Retiro</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filas.map((f) => (
                        <tr key={f.destino} style={{ cursor: "default" }}>
                          <td>
                            <div className="dos-lineas">
                              <span className="id font-medium">{f.destino}</span>
                              {f.reportes > 1 && <span className="linea2">{miles(f.reportes)} reportes</span>}
                              {!f.en_estado && <span className="linea2">Sin aplicar en el motor</span>}
                            </div>
                          </td>
                          <td>
                            <div className="dos-lineas">
                              <span>
                                {f.id_transaccion ? (
                                  <Link to={`/admin/expediente/${f.id_transaccion}`} className="id">
                                    {f.id_transaccion}
                                  </Link>
                                ) : (
                                  NOMBRE_ORIGEN[f.origen]
                                )}
                              </span>
                              <span className="linea2">{f.agregado_por ? `${f.agregado_por}, ${marcaDeTiempo(f.creado_en)}` : "sin registro"}</span>
                            </div>
                          </td>
                          <td className="recorta muted" style={{ maxWidth: 240 }} title={f.motivo ?? ""}>
                            {f.motivo ?? SIN_DATO}
                          </td>
                          <td className="nowrap">{f.vence_en ? marcaDeTiempo(f.vence_en) : "No vence"}</td>
                          <td className="der">
                            {f.retiro_pendiente ? (
                              <span className="pill retener">Retiro pendiente</span>
                            ) : (
                              <button type="button" className="btn texto small" onClick={() => setRetirar(f.destino)}>
                                Proponer retiro
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="vacio">Ningún destino coincide con el filtro.</p>
              )
            ) : (
              <Esqueleto alto={240} />
            )}
          </Panel>
          <Panel titulo="Retirados">
            {q.data?.retirados.length ? (
              <div className="desliza">
                <table className="tabla" style={{ minWidth: 640 }}>
                  <thead>
                    <tr>
                      <th>Destino</th>
                      <th>Quién lo quitó</th>
                      <th>Por qué</th>
                    </tr>
                  </thead>
                  <tbody>
                    {q.data.retirados.map((r) => (
                      <tr key={r.id} style={{ cursor: "default" }}>
                        <td className="id">{r.destino}</td>
                        <td>
                          <div className="dos-lineas">
                            <span>{r.quitado_por}</span>
                            <span className="linea2">{marcaDeTiempo(r.quitado_en)}</span>
                          </div>
                        </td>
                        <td className="recorta muted" style={{ maxWidth: 320 }}>
                          {r.motivo_retiro ?? SIN_DATO}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="vacio">Ningún destino ha salido de la lista.</p>
            )}
          </Panel>
        </div>
        <aside className="grid gap-8 lado-fijo">
          <Acciones retirar={retirar} setRetirar={setRetirar} />
        </aside>
      </div>
    </>
  );
}
