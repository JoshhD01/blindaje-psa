import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ErrorApi } from "../lib/api";
import type { Cambio, Metricas, Solicitud } from "../lib/apiAdmin";
import { apiAdmin } from "../lib/apiAdmin";
import { NOMBRE_DESTINO, NOMBRE_OPERACION, NOMBRE_REGLA, tonoMetrica, valorLegible } from "../lib/configuracion";
import { decimal, marcaDeTiempo, miles, porcentaje } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

const NOMBRES = { ...NOMBRE_OPERACION, ...NOMBRE_DESTINO };

/** Cada cambio con su valor anterior y nuevo; lo que relaja el control va marcado en ámbar. */
export function TablaCambios({ cambios, compacta = false }: { cambios: Cambio[]; compacta?: boolean }) {
  if (cambios.length === 0) return <p className="vacio">Sin cambios frente a la versión activa.</p>;
  const efecto = (c: Cambio) => <span className={`cambio ${c.endurece ? "bueno" : "malo"}`}>{c.endurece ? "endurece" : "relaja"}</span>;
  if (compacta) {
    // Columna lateral: antes → después en la segunda línea, sin desplazamiento horizontal
    return (
      <table className="tabla">
        <thead>
          <tr>
            <th>Qué cambia</th>
            <th className="der">Efecto</th>
          </tr>
        </thead>
        <tbody>
          {cambios.map((c) => (
            <tr key={`${c.campo}-${c.regla}`} style={{ cursor: "default" }}>
              <td>
                <div className="dos-lineas">
                  <span>
                    {c.nombre}
                    {c.regla && <span className="muted">, {NOMBRE_REGLA[c.regla] ?? c.regla}</span>}
                  </span>
                  <span className="linea2 num" style={{ whiteSpace: "normal" }}>
                    {valorLegible(c.antes, c.unidad, NOMBRES)} → <strong className="font-medium">{valorLegible(c.despues, c.unidad, NOMBRES)}</strong>
                  </span>
                </div>
              </td>
              <td className="der">{efecto(c)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  return (
    <div className="desliza">
      <table className="tabla" style={{ minWidth: 520 }}>
        <thead>
          <tr>
            <th>Qué cambia</th>
            <th>Antes</th>
            <th>Después</th>
            <th className="der">Efecto</th>
          </tr>
        </thead>
        <tbody>
          {cambios.map((c) => (
            <tr key={`${c.campo}-${c.regla}`} style={{ cursor: "default" }}>
              <td>
                <div className="dos-lineas">
                  <span>{c.nombre}</span>
                  {c.regla && <span className="linea2">{NOMBRE_REGLA[c.regla] ?? c.regla}</span>}
                </div>
              </td>
              <td className="muted num">{valorLegible(c.antes, c.unidad, NOMBRES)}</td>
              <td className="num font-medium">{valorLegible(c.despues, c.unidad, NOMBRES)}</td>
              <td className="der">{efecto(c)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const FILAS_SIM: [keyof Metricas, string, boolean, (v: number) => string][] = [
  ["falsos_positivos_pct", "Falsos positivos", true, (v) => porcentaje(v)],
  ["fraude_detectado_pct", "Fraude detectado", false, (v) => porcentaje(v)],
  ["monto_protegido_pct", "Monto de fraude protegido", false, (v) => porcentaje(v)],
  ["alertas_por_dia", "Alertas al analista por día", true, (v) => decimal(v, 1)],
  ["legitimas_desafiadas_pct", "Legítimas desafiadas", true, (v) => porcentaje(v, 2)],
  ["sin_friccion_pct", "Operaciones sin fricción", false, (v) => porcentaje(v, 2)],
];

/** Agosto con la versión activa frente a agosto con la propuesta. */
export function TablaSimulacion({ actual, propuesta }: { actual: Metricas | null; propuesta: Metricas | null }) {
  if (!propuesta) return <p className="vacio">Sin simulación: falta el archivo de agosto (python -m blindaje.train).</p>;
  return (
    <table className="tabla" aria-describedby="nota-simulacion">
      <caption id="nota-simulacion" className="small muted" style={{ captionSide: "bottom", textAlign: "left", paddingTop: 8 }}>
        Agosto: {miles(propuesta.operaciones)} operaciones, {miles(propuesta.fraudes)} fraudes.
      </caption>
      <thead>
        <tr>
          <th>En agosto</th>
          {actual && <th className="der">Hoy</th>}
          <th className="der">Con el cambio</th>
        </tr>
      </thead>
      <tbody>
        {FILAS_SIM.map(([k, nombre, mejorSiBaja, fmt]) => {
          const a = actual ? (actual[k] as number) : null;
          const p = propuesta[k] as number;
          const tono = a == null ? "neutro" : tonoMetrica(a, p, mejorSiBaja);
          return (
            <tr key={k} style={{ cursor: "default" }}>
              <td>{nombre}</td>
              {actual && <td className="der num muted nowrap">{fmt(a as number)}</td>}
              <td className="der num nowrap">
                <span className={`cambio ${tono}`}>{fmt(p)}</span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function mensaje(e: unknown): string | null {
  return e instanceof ErrorApi ? e.message : e ? String(e) : null;
}

/** Una solicitud pendiente: quién la propuso, por qué, qué cambia y la decisión de otro administrador. */
export function TarjetaSolicitud({ s }: { s: Solicitud }) {
  const { admin } = usePreferencias();
  const cliente = useQueryClient();
  const [comentario, setComentario] = useState("");
  const propia = s.propuesto_por === admin;
  const refrescar = () => cliente.invalidateQueries({ queryKey: ["admin"] });
  const aprobar = useMutation({ mutationFn: () => apiAdmin.aprobar(s.id, comentario), onSuccess: refrescar });
  const rechazar = useMutation({ mutationFn: () => apiAdmin.rechazar(s.id, comentario), onSuccess: refrescar });
  const error = mensaje(aprobar.error) ?? mensaje(rechazar.error);
  const titulo = s.tipo === "config" ? `Cambio de configuración sobre ${s.objeto}` : `Quitar ${s.objeto} de la lista restrictiva`;
  const ocupado = aprobar.isPending || rechazar.isPending;

  return (
    <article className="solicitud">
      <header>
        <h3>{titulo}</h3>
        <span className="small muted">
          Solicitud {s.id}, de <strong className="font-medium">{s.propuesto_por}</strong>, {marcaDeTiempo(s.creado_en)}
        </span>
      </header>
      <p className="justificacion">{s.justificacion}</p>
      {s.tipo === "config" && s.cambios && <TablaCambios cambios={s.cambios} />}
      {s.tipo === "config" && s.simulacion && (
        <p className="small muted mt-2">
          En agosto: {porcentaje(s.simulacion.falsos_positivos_pct)} de falsos positivos, {porcentaje(s.simulacion.fraude_detectado_pct)} de fraude detectado y {decimal(s.simulacion.alertas_por_dia, 1)} alertas por día.
        </p>
      )}
      {s.tipo === "config" && s.vigente === false && (
        <p className="aviso-linea">La configuración cambió desde que se propuso: no se puede aprobar. Recházala y propón de nuevo sobre la versión activa.</p>
      )}
      <div className="decidir">
        <div className="campo">
          <label htmlFor={`comentario-${s.id}`}>Comentario (opcional)</label>
          <input id={`comentario-${s.id}`} name={`comentario-${s.id}`} className="control" maxLength={1000} value={comentario} onChange={(e) => setComentario(e.target.value)} />
        </div>
        <button type="button" className="btn primario" disabled={propia || ocupado || s.vigente === false} onClick={() => aprobar.mutate()}>
          {aprobar.isPending ? "Aprobando…" : "Aprobar"}
        </button>
        <button type="button" className="btn" disabled={ocupado} onClick={() => rechazar.mutate()}>
          {propia ? "Retirar" : "Rechazar"}
        </button>
      </div>
      {propia && <p className="small muted">La aprueba otro administrador: la doble aprobación no deja aprobar lo propio.</p>}
      {error && (
        <p role="alert" className="error-linea">
          {error}
        </p>
      )}
    </article>
  );
}
