import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Titulo } from "../../components/Admin";
import { ErrorBloque, Esqueleto, Panel, PillDecision } from "../../components/Comunes";
import { Barras } from "../../components/Graficas";
import { ErrorApi } from "../../lib/api";
import { apiEquipo, type Bloqueo, type Equipo as DatosEquipo } from "../../lib/apiAdmin";
import { contar, decimal, diaCorto, marcaDeTiempo, miles, pesos, porcentaje, probabilidad, SIN_DATO } from "../../lib/formato";
import { usePreferencias } from "../../lib/preferencias";

function mensaje(e: unknown): string | null {
  return e instanceof ErrorApi ? e.message : e ? String(e) : null;
}

function minutos(m: number | null): string {
  if (m == null) return SIN_DATO;
  return m < 90 ? `${decimal(m, 0)} min` : `${decimal(m / 60, 1)} h`;
}

function Analistas({ e }: { e: DatosEquipo }) {
  if (e.analistas.length === 0) return <p className="vacio">Todavía no hay revisiones ni asignaciones.</p>;
  return (
    <div className="desliza">
      <table className="tabla fijar-primera" style={{ minWidth: 760 }}>
        <thead>
          <tr>
            <th>Analista</th>
            <th className="der">Revisados</th>
            <th className="der">Fraude confirmado</th>
            <th className="der">Bloqueos</th>
            <th className="der">Espera mediana</th>
            <th className="der">Asignados sin revisar</th>
            <th className="der">Última revisión</th>
          </tr>
        </thead>
        <tbody>
          {e.analistas.map((a) => (
            <tr key={a.analista} style={{ cursor: "default" }}>
              <td className="font-medium">{a.analista}</td>
              <td className="der num">{miles(a.revisados)}</td>
              <td className="der num">{a.revisados ? porcentaje((100 * a.fraude_confirmado) / a.revisados, 0) : SIN_DATO}</td>
              <td className="der num">{miles(a.bloqueos)}</td>
              <td className="der num">{minutos(a.mediana_min)}</td>
              <td className="der num">{miles(a.asignados_pendientes)}</td>
              <td className="der nowrap">{a.ultima ? marcaDeTiempo(a.ultima) : SIN_DATO}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Asignación blanda: el caso aparece en «Asignados a mí» del analista, pero cualquiera puede revisarlo. */
function Asignar({ e }: { e: DatosEquipo }) {
  const cliente = useQueryClient();
  const [sel, setSel] = useState<string[]>([]);
  const [analista, setAnalista] = useState("");
  const [hecho, setHecho] = useState<string | null>(null);
  const refrescar = () => cliente.invalidateQueries({ queryKey: ["admin"] });
  const asignar = useMutation({
    mutationFn: () => apiEquipo.asignar(sel, analista),
    onSuccess: (r) => { setHecho(`${contar(r.asignados.length, "caso")} asignados a ${analista}.`); setSel([]); refrescar(); },
  });
  const quitar = useMutation({ mutationFn: apiEquipo.desasignar, onSuccess: refrescar });
  const todos = e.cola.map((c) => c.id_transaccion);
  const alternar = (id: string, on: boolean) => setSel((s) => (on ? [...s, id] : s.filter((x) => x !== id)));
  const error = mensaje(asignar.error) ?? mensaje(quitar.error);

  return (
    <Panel titulo="Asignar casos" der={`Los ${miles(e.cola.length)} más urgentes`}>
      <div className="flex flex-wrap items-end gap-3 mb-4">
        <div className="campo" style={{ flex: "0 1 260px" }}>
          <label htmlFor="asignar-a">Asignar a</label>
          <input id="asignar-a" name="asignar-a" className="control" list="analistas-conocidos" autoComplete="off" maxLength={80} value={analista} onChange={(ev) => setAnalista(ev.target.value)} placeholder="nombre.apellido" />
          <datalist id="analistas-conocidos">
            {e.analistas.map((a) => (
              <option key={a.analista} value={a.analista} />
            ))}
          </datalist>
        </div>
        <button type="button" className="btn primario" disabled={!sel.length || analista.trim().length < 2 || asignar.isPending} onClick={() => asignar.mutate()}>
          {asignar.isPending ? "Asignando…" : `Asignar ${sel.length ? contar(sel.length, "caso") : ""}`}
        </button>
        {hecho && <span className="small" role="status">{hecho}</span>}
        {error && <span className="small error-linea" role="alert">{error}</span>}
      </div>
      {e.cola.length ? (
        <div className="desliza">
          <table className="tabla fijar-primera" style={{ minWidth: 760 }}>
            <thead>
              <tr>
                <th>
                  <label className="check">
                    <input type="checkbox" aria-label="Elegir todos" checked={sel.length === todos.length && todos.length > 0} onChange={(ev) => setSel(ev.target.checked ? todos : [])} />
                    <span>Operación</span>
                  </label>
                </th>
                <th>Motivo principal</th>
                <th className="der">Monto</th>
                <th className="der">Riesgo</th>
                <th className="der">Decisión</th>
                <th className="der">Asignado a</th>
              </tr>
            </thead>
            <tbody>
              {e.cola.map((c) => (
                <tr key={c.id_transaccion} style={{ cursor: "default" }}>
                  <td>
                    <label className="check">
                      <input type="checkbox" checked={sel.includes(c.id_transaccion)} onChange={(ev) => alternar(c.id_transaccion, ev.target.checked)} />
                      <span className="dos-lineas">
                        <Link to={`/admin/expediente/${c.id_transaccion}`} className="id font-medium">
                          {c.id_transaccion}
                        </Link>
                        <span className="linea2">{diaCorto(c.fecha_hora)}</span>
                      </span>
                    </label>
                  </td>
                  <td className="recorta" style={{ maxWidth: 260 }} title={c.razones[0]}>
                    {c.razones[0] ?? SIN_DATO}
                  </td>
                  <td className="der monto num">{pesos(c.monto_cop)}</td>
                  <td className="der num">{probabilidad(c.riesgo)}</td>
                  <td className="der">
                    <PillDecision d={c.decision} />
                  </td>
                  <td className="der nowrap">
                    {c.asignado_a ? (
                      <span className="flex items-center justify-end gap-2">
                        {c.asignado_a}
                        <button type="button" className="btn texto small" onClick={() => quitar.mutate(c.id_transaccion)} aria-label={`Quitar la asignación de ${c.id_transaccion}`}>
                          Quitar
                        </button>
                      </span>
                    ) : (
                      <span className="muted">sin asignar</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="vacio">No hay casos pendientes.</p>
      )}
    </Panel>
  );
}

function FilaBloqueo({ b }: { b: Bloqueo }) {
  const cliente = useQueryClient();
  const [abierto, setAbierto] = useState(false);
  const [comentario, setComentario] = useState("");
  const m = useMutation({ mutationFn: () => apiEquipo.devolver(b.id_transaccion, comentario), onSuccess: () => cliente.invalidateQueries({ queryKey: ["admin"] }) });
  return (
    <>
      <tr style={{ cursor: "default" }}>
        <td>
          <div className="dos-lineas">
            <Link to={`/admin/expediente/${b.id_transaccion}`} className="id font-medium">
              {b.id_transaccion}
            </Link>
            <span className="linea2">
              Cuenta <span className="id">{b.id_cliente}</span>, {b.operacion}
            </span>
          </div>
        </td>
        <td>
          <div className="dos-lineas">
            <span>{b.analista}</span>
            <span className="linea2">{marcaDeTiempo(b.creado_en)}</span>
          </div>
        </td>
        <td className="recorta muted" style={{ maxWidth: 240 }} title={b.nota ?? ""}>
          {b.nota ?? SIN_DATO}
        </td>
        <td className="der monto num">{pesos(b.monto_cop)}</td>
        <td className="der">
          {b.devolucion ? (
            <span className="pill retener">Devuelto a revisión</span>
          ) : (
            <button type="button" className="btn texto small" aria-expanded={abierto} onClick={() => setAbierto((v) => !v)}>
              Devolver a revisión
            </button>
          )}
        </td>
      </tr>
      {abierto && !b.devolucion && (
        <tr style={{ cursor: "default" }}>
          <td colSpan={5}>
            <div className="flex flex-wrap items-end gap-3 py-2">
              <div className="campo" style={{ flex: "1 1 320px" }}>
                <label htmlFor={`devolver-${b.id_transaccion}`}>Qué debe revisar otro analista</label>
                <input id={`devolver-${b.id_transaccion}`} name={`devolver-${b.id_transaccion}`} className="control" maxLength={1000} value={comentario} onChange={(e) => setComentario(e.target.value)} placeholder="El cliente llamó, la evidencia no es suficiente…" />
              </div>
              <button type="button" className="btn" disabled={comentario.trim().length < 10 || m.isPending} onClick={() => m.mutate()}>
                Devolver
              </button>
              {m.error != null && <span className="small error-linea">{mensaje(m.error)}</span>}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

function Bloqueos() {
  const { incluirPruebas } = usePreferencias();
  const q = useQuery({ queryKey: ["admin", "bloqueos", incluirPruebas], queryFn: () => apiEquipo.bloqueos(incluirPruebas) });
  const cerradas = (q.data?.devoluciones ?? []).filter((d) => d.resuelto_en);
  return (
    <>
      <Panel titulo="Cuentas bloqueadas" der="El administrador no bloquea ni desbloquea: devuelve el caso a un analista distinto">
        {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
        {q.data ? (
          q.data.vigentes.length ? (
            <div className="desliza">
              <table className="tabla fijar-primera" style={{ minWidth: 760 }}>
                <thead>
                  <tr>
                    <th>Operación</th>
                    <th>Bloqueó</th>
                    <th>Nota del analista</th>
                    <th className="der">Monto</th>
                    <th className="der">Revisión</th>
                  </tr>
                </thead>
                <tbody>
                  {q.data.vigentes.map((b) => (
                    <FilaBloqueo key={b.id_transaccion} b={b} />
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="vacio">No hay cuentas bloqueadas.</p>
          )
        ) : (
          <Esqueleto alto={120} />
        )}
      </Panel>
      {cerradas.length > 0 && (
        <Panel titulo="Bloqueos que volvieron a revisión">
          <div className="desliza">
            <table className="tabla" style={{ minWidth: 640 }}>
              <thead>
                <tr>
                  <th>Operación</th>
                  <th>Devolvió</th>
                  <th>Resolvió</th>
                  <th className="der">Resultado</th>
                </tr>
              </thead>
              <tbody>
                {cerradas.map((d) => (
                  <tr key={d.id} style={{ cursor: "default" }}>
                    <td className="id">{d.id_transaccion}</td>
                    <td>
                      <div className="dos-lineas">
                        <span>{d.admin}</span>
                        <span className="linea2" title={d.comentario}>{d.comentario}</span>
                      </div>
                    </td>
                    <td>
                      <div className="dos-lineas">
                        <span>{d.resuelto_por}</span>
                        <span className="linea2" title={d.nota ?? ""}>{d.nota ?? SIN_DATO}</span>
                      </div>
                    </td>
                    <td className="der">
                      <span className={`pill ${d.resultado === "revertido" ? "legitima" : "rechazar"}`}>{d.resultado === "revertido" ? "Desbloqueada" : "Sigue bloqueada"}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  );
}

export function Equipo() {
  const { incluirPruebas } = usePreferencias();
  const q = useQuery({ queryKey: ["admin", "equipo", incluirPruebas], queryFn: () => apiEquipo.ver(incluirPruebas), refetchInterval: 30_000 });
  const e = q.data;
  const viejos = e?.pendientes.por_antiguedad.at(-1)?.casos ?? 0;
  return (
    <>
      <Titulo
        titulo="Equipo de analistas"
        sub={e ? `${contar(e.pendientes.total, "caso pendiente", "casos pendientes")}, ${miles(e.pendientes.sin_asignar)} sin asignar.` : "Carga del equipo, asignación de casos y revisión de los bloqueos de cuenta."}
      />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      <div className="rejilla">
        {e ? (
          <div className="franja cuatro">
            <div>
              <div className="etiqueta">Pendientes</div>
              <div className="cifra num">{miles(e.pendientes.total)}</div>
            </div>
            <div>
              <div className="etiqueta">Sin asignar</div>
              <div className="cifra num">{miles(e.pendientes.sin_asignar)}</div>
            </div>
            <div>
              <div className="etiqueta">Esperan más de 24 h</div>
              <div className="cifra num">{miles(viejos)}</div>
            </div>
            <div>
              <div className="etiqueta">Analistas con actividad</div>
              <div className="cifra num">{miles(e.analistas.length)}</div>
            </div>
          </div>
        ) : (
          <Esqueleto alto={88} />
        )}
        <Panel titulo="Analistas">{e ? <Analistas e={e} /> : <Esqueleto alto={160} />}</Panel>
        {e && (
          <div className="fila-mitades">
            <Panel titulo="Pendientes por antigüedad">
              <Barras etiquetas={e.pendientes.por_antiguedad.map((t) => t.tramo)} valores={e.pendientes.por_antiguedad.map((t) => t.casos)} formato={(v) => miles(v)} unidad="casos" alto={180} descripcion="Casos pendientes según cuánto llevan esperando" />
              {e.pendientes.sin_tiempo > 0 && <p className="small muted mt-3">{contar(e.pendientes.sin_tiempo, "caso")} sin hora de registro no entran en la gráfica.</p>}
            </Panel>
            <Panel titulo="Pendientes por hora de la operación">
              <Barras etiquetas={e.pendientes.por_hora.map((_, h) => `${String(h).padStart(2, "0")}:00`)} valores={e.pendientes.por_hora} formato={(v) => miles(v)} unidad="casos" cada={6} alto={180} color="var(--color-chart-muted)" resaltar={[0, 1, 2, 3, 4, 19, 20, 21, 22, 23]} descripcion="Casos pendientes según la hora de la operación; noche y madrugada en ámbar" />
              <p className="small muted mt-3">En ámbar, de 19 a 04 h: menos analistas en turno.</p>
            </Panel>
          </div>
        )}
        {e && <Asignar e={e} />}
        <Bloqueos />
      </div>
    </>
  );
}
