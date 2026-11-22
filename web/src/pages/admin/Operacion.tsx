import { useQuery } from "@tanstack/react-query";
import { Titulo } from "../../components/Admin";
import { ErrorBloque, Esqueleto, Panel } from "../../components/Comunes";
import { Linea } from "../../components/Graficas";
import { apiMotor } from "../../lib/apiAdmin";
import { decimal, marcaDeTiempo, miles, porcentaje, SIN_DATO } from "../../lib/formato";

const NOMBRE: Record<string, string> = { memory: "En memoria (un proceso)", valkey: "Valkey (compartido)", python: "Python", opa: "OPA", sqlite: "SQLite", postgres: "PostgreSQL" };

export function Operacion() {
  const q = useQuery({ queryKey: ["admin", "operacion"], queryFn: apiMotor.operacion, refetchInterval: 15_000 });
  const o = q.data;
  const desfase = o && o.versiones.activa_en_base && !o.versiones.reglas.endsWith(`:${o.versiones.activa_en_base}`);
  const horas = o?.serie.map((s) => marcaDeTiempo(s.hora).split(", ")[1] ?? "") ?? [];
  return (
    <>
      <Titulo
        titulo="Operación del motor"
        sub={o ? `Medido en ${o.ventana}, sobre la bitácora de decisiones.` : "Latencia, volumen y salud de los adaptadores."}
        der={
          o && (
            <a className="btn" href={o.grafana} target="_blank" rel="noreferrer">
              Abrir Grafana
            </a>
          )
        }
      />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {!o && !q.isError && <Esqueleto alto={320} />}
      {o && (
        <div className="rejilla">
          {desfase && (
            <p className="aviso-linea">
              Este proceso decide con {o.versiones.reglas} y la versión activa es {o.versiones.activa_en_base}: se sincroniza en {decimal(o.sincronizacion_s, 0)} s.
            </p>
          )}
          {o.aviso_disco && <p className="aviso-linea">{o.aviso_disco}</p>}
          <div className="franja cuatro">
            <div>
              <div className="etiqueta">Decisiones</div>
              <div className="cifra num">{miles(o.decisiones)}</div>
            </div>
            <div>
              <div className="etiqueta">Latencia p99 (meta {miles(o.metas.latencia_ms)} ms)</div>
              <div className="cifra num">{o.latencia_ms ? `${decimal(o.latencia_ms.p99, 1)} ms` : SIN_DATO}</div>
              {o.latencia_ms && <div className="antes num">p50 {decimal(o.latencia_ms.p50, 1)} ms, máxima {decimal(o.latencia_ms.max, 1)} ms</div>}
            </div>
            <div>
              <div className="etiqueta">Pico por segundo (meta {miles(o.metas.tps)})</div>
              <div className="cifra num">{miles(o.pico_por_segundo)}</div>
            </div>
            <div>
              <div className="etiqueta">Sin motor de reglas</div>
              <div className="cifra num">{porcentaje(o.sin_reglas_pct, 2)}</div>
              <div className="antes">OPA no respondió en 50 ms: decidió el modelo</div>
            </div>
          </div>
          <div className="fila-mitades">
            <Panel titulo="Decisiones por hora">
              {o.serie.length > 1 ? (
                <Linea etiquetas={horas} valores={o.serie.map((s) => s.decisiones)} formato={(v) => miles(v)} unidad="decisiones" cada={Math.max(1, Math.ceil(o.serie.length / 6))} alto={180} descripcion="Decisiones del motor por hora" />
              ) : (
                <p className="vacio">Hace falta más de una hora con decisiones para la gráfica.</p>
              )}
            </Panel>
            <Panel titulo="Latencia p99 por hora">
              {o.serie.length > 1 ? (
                <Linea etiquetas={horas} valores={o.serie.map((s) => s.latencia_p99_ms)} formato={(v) => `${decimal(v, 1)} ms`} unidad="ms" cada={Math.max(1, Math.ceil(o.serie.length / 6))} alto={180} referencia={{ valor: o.metas.latencia_ms, nombre: "meta" }} descripcion="Latencia p99 por hora frente a la meta de 300 ms" />
              ) : (
                <p className="vacio">Hace falta más de una hora con decisiones para la gráfica.</p>
              )}
            </Panel>
          </div>
          <div className="fila-mitades">
            <Panel titulo="Adaptadores">
              <dl className="dl-filas">
                <div>
                  <dt>Estado vivo</dt>
                  <dd>{NOMBRE[o.adaptadores.estado_vivo] ?? o.adaptadores.estado_vivo}</dd>
                </div>
                <div>
                  <dt>Reglas</dt>
                  <dd>{NOMBRE[o.adaptadores.reglas] ?? o.adaptadores.reglas}</dd>
                </div>
                <div>
                  <dt>Bitácora</dt>
                  <dd>{NOMBRE[o.adaptadores.bitacora] ?? o.adaptadores.bitacora}</dd>
                </div>
                <div>
                  <dt>Filas de bitácora descartadas</dt>
                  <dd className="num">{miles(o.bitacora_descartadas)}</dd>
                </div>
              </dl>
              {!o.adaptadores.workers_validos && <p className="small muted mt-3">Con estado en memoria la API corre en un solo proceso; varios procesos exigen Valkey.</p>}
            </Panel>
            <Panel titulo="Versiones">
              <dl className="dl-filas">
                <div>
                  <dt>Modelo</dt>
                  <dd className="id">{o.versiones.modelo}</dd>
                </div>
                <div>
                  <dt>Reglas en este proceso</dt>
                  <dd className="id">{o.versiones.reglas}</dd>
                </div>
                <div>
                  <dt>Activa en la base</dt>
                  <dd className="id">{o.versiones.activa_en_base ?? SIN_DATO}</dd>
                </div>
                {o.adaptadores.reglas === "opa" && (
                  <div>
                    <dt>En OPA</dt>
                    <dd className="id">{o.versiones.opa ?? "no responde"}</dd>
                  </div>
                )}
              </dl>
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}
