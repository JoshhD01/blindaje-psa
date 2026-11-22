import { useQuery } from "@tanstack/react-query";
import { Titulo } from "../../components/Admin";
import { Ayuda, ErrorBloque, Esqueleto, Panel } from "../../components/Comunes";
import { apiMotor, type VistaModelo } from "../../lib/apiAdmin";
import { decimal, miles, porcentaje, SIN_DATO } from "../../lib/formato";

const PUERTA: Record<string, string> = {
  falsos_positivos_lt_60: "Falsos positivos por debajo del 60 %",
  detecta_mas_que_motor_actual: "Detecta más fraude que el motor actual",
  detecta_mas_que_62_6_de_la_muestra: "Detecta más del 62,6 % del fraude de la muestra",
  protege_mas_monto: "Protege más monto que el motor actual",
  desafios_dentro_del_presupuesto: "Desafíos dentro del presupuesto",
};

function Comparacion({ m }: { m: VistaModelo }) {
  const ev = m.evaluacion;
  const filas: [string, number | undefined, number | undefined, boolean][] = [
    ["Falsos positivos", ev?.motor_actual.falsos_positivos_pct ?? m.prueba.motor_actual.falsos_positivos_pct, ev?.blindaje.falsos_positivos_pct ?? m.prueba.blindaje.falsos_positivos_pct, true],
    ["Fraude detectado", ev?.motor_actual.fraude_detectado_pct ?? m.prueba.motor_actual.fraude_detectado_pct, ev?.blindaje.fraude_detectado_pct ?? m.prueba.blindaje.fraude_detectado_pct, false],
    ["Monto de fraude protegido", ev?.motor_actual.monto_protegido_pct ?? m.prueba.motor_actual.monto_fraude_protegido_pct, ev?.blindaje.monto_protegido_pct ?? m.prueba.blindaje.monto_fraude_protegido_pct, false],
  ];
  return (
    <div className="desliza">
    <table className="tabla" style={{ minWidth: 420 }}>
      <thead>
        <tr>
          <th>Septiembre y octubre</th>
          <th className="der">Motor actual</th>
          <th className="der">BLINDAJE PSA</th>
        </tr>
      </thead>
      <tbody>
        {filas.map(([n, a, b]) => (
          <tr key={n} style={{ cursor: "default" }}>
            <td>{n}</td>
            <td className="der num muted">{porcentaje(a)}</td>
            <td className="der num font-medium">{porcentaje(b)}</td>
          </tr>
        ))}
        <tr style={{ cursor: "default" }}>
          <td>Alertas a analistas</td>
          <td className="der num muted">{miles(ev?.motor_actual.alertas ?? m.prueba.motor_actual.marcadas)}</td>
          <td className="der num font-medium">{miles(ev?.blindaje.alertas ?? m.prueba.solo_retener.alertas_a_analista)}</td>
        </tr>
      </tbody>
    </table>
    </div>
  );
}

function Equidad({ m }: { m: VistaModelo }) {
  const general = m.equidad.tasa_general_legitimos_retenidos_pct;
  return (
    <div className="grid gap-8">
      <p className="small muted" style={{ maxWidth: "72ch" }}>
        Legítimos retenidos por grupo frente a la tasa general ({porcentaje(general, 2)}). {m.equidad.criterio ? `Se marca un grupo si ${m.equidad.criterio}.` : ""} El modelo no usa departamento, edad ni nivel de ingresos: esta auditoría revisa que tampoco los afecte de forma indirecta.
      </p>
      {m.equidad.dimensiones.map((d) => (
        <div key={d.dimension}>
          <h3 className="font-medium mb-2">
            {d.dimension}
            {d.marcados.length > 0 && <span className="small muted">, vigilar: {d.marcados.join(", ")}</span>}
          </h3>
          <div className="desliza">
            <table className="tabla" style={{ minWidth: 560 }}>
              <thead>
                <tr>
                  <th>Grupo</th>
                  <th className="der">Legítimas</th>
                  <th className="der">Retenidas</th>
                  <th className="der">Frente a la general</th>
                  <th className="der">p</th>
                </tr>
              </thead>
              <tbody>
                {d.grupos.map((g) => {
                  const marcado = d.marcados.includes(g.grupo);
                  return (
                    <tr key={g.grupo} style={{ cursor: "default" }}>
                      <td>
                        {g.grupo} {marcado && <span className="pill retener">Vigilar</span>}
                      </td>
                      <td className="der num">{miles(g.legitimas)}</td>
                      <td className="der num">{porcentaje(g.legitimos_retenidos_pct, 2)}</td>
                      <td className="der num">{g.ratio_vs_general != null ? `${decimal(g.ratio_vs_general, 2)}×` : SIN_DATO}</td>
                      <td className="der num muted">{g.p_valor != null ? decimal(g.p_valor, 3) : SIN_DATO}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  );
}

export function Modelo() {
  const q = useQuery({ queryKey: ["admin", "modelo"], queryFn: apiMotor.modelo });
  const m = q.data;
  const maxGanancia = Math.max(1, ...(m?.importancia.map((i) => i.ganancia) ?? [1]));
  return (
    <>
      <Titulo
        titulo="Modelo y equidad"
        sub={
          m ? (
            <>
              Versión <span className="id">{m.version_modelo}</span>: entrenada con {m.ventanas.entrenamiento}, umbrales elegidos en {m.ventanas.validacion} y medida en {m.ventanas.prueba}, una ventana que el modelo nunca vio.
            </>
          ) : (
            "Cómo decide el modelo activo, contra qué se midió y si trata igual a todos los grupos."
          )
        }
      />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {!m && !q.isError && <Esqueleto alto={320} />}
      {m && (
        <div className="rejilla">
          <div className="fila-mitades">
            <Panel titulo="Puerta de calidad" der={<span className={`pill ${m.puerta_de_calidad.aprobada ? "legitima" : "retener"}`}>{m.puerta_de_calidad.aprobada ? "Aprobada" : "No aprobada"}</span>}>
              <dl className="dl-filas">
                {Object.entries(m.puerta_de_calidad)
                  .filter(([k]) => k !== "aprobada")
                  .map(([k, ok]) => (
                    <div key={k}>
                      <dt style={{ whiteSpace: "normal" }}>{PUERTA[k] ?? k}</dt>
                      <dd>{ok ? "Cumple" : <span className="cambio malo">No cumple</span>}</dd>
                    </div>
                  ))}
              </dl>
            </Panel>
            <Panel titulo="Frente al motor actual" der={m.evaluacion?.medido_por ?? "reporte de entrenamiento"}>
              <Comparacion m={m} />
            </Panel>
          </div>
          <div className="fila-mitades">
            <Panel titulo="Fraude detectado por modalidad">
              <div className="desliza">
              <table className="tabla" style={{ minWidth: 420 }}>
                <thead>
                  <tr>
                    <th>Modalidad</th>
                    <th className="der">Motor actual</th>
                    <th className="der">BLINDAJE PSA</th>
                  </tr>
                </thead>
                <tbody>
                  {m.por_modalidad.map((p) => (
                    <tr key={p.modalidad} style={{ cursor: "default" }}>
                      <td>{p.modalidad}</td>
                      <td className="der num muted">{porcentaje(p.motor_actual_pct)}</td>
                      <td className="der num font-medium">{porcentaje(p.blindaje_pct)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </Panel>
            <Panel titulo="Precisión de las reglas en validación">
              <div className="desliza">
              <table className="tabla" style={{ minWidth: 420 }}>
                <thead>
                  <tr>
                    <th>Regla</th>
                    <th className="der">Disparos</th>
                    <th className="der">Precisión</th>
                  </tr>
                </thead>
                <tbody>
                  {m.precision_reglas.map((r) => (
                    <tr key={r.id} style={{ cursor: "default" }}>
                      <td>
                        <div className="dos-lineas">
                          <span className="id">{r.id}</span>
                          <span className="linea2">{r.nombre}</span>
                        </div>
                      </td>
                      <td className="der num">{miles(r.disparos)}</td>
                      <td className="der num">{porcentaje(r.precision_suavizada * 100, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </Panel>
          </div>
          <Panel titulo="Equidad" der={<Ayuda titulo="Por qué se vigila un grupo">Un grupo marcado no prueba discriminación: pide revisar con más datos y con los mentores antes de concluir. Hoy se explica por cuentas más nuevas y montos más altos, no por variables de región.</Ayuda>}>
            <Equidad m={m} />
          </Panel>
          <div className="fila-mitades">
            <Panel titulo="Variables que más pesan" der={m.arboles ? `${miles(m.arboles)} árboles` : undefined}>
              <ul className="grid gap-3" style={{ listStyle: "none", margin: 0, padding: 0 }}>
                {m.importancia.map((i) => (
                  <li key={i.variable} className="grid gap-1">
                    <span className="flex justify-between gap-3 small">
                      <span>{i.nombre}</span>
                      <span className="num muted">{decimal(i.ganancia, 0)}</span>
                    </span>
                    <span className="barra dato">
                      <span style={{ width: `${(100 * i.ganancia) / maxGanancia}%` }} />
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel titulo="Variables prohibidas">
              <p className="small muted mb-3">No discriminación: el modelo no las recibe, ni siquiera en bruto.</p>
              <ul className="grid gap-2" style={{ margin: 0, paddingLeft: 18 }}>
                {m.excluidas.map((v) => (
                  <li key={v} className="id">
                    {v}
                  </li>
                ))}
              </ul>
              <p className="small muted mt-4">
                Huella del modelo: <span className="id">{m.huella ?? SIN_DATO}</span>. Promover o volver a un modelo anterior llega con el versionado de la Fase 2.
              </p>
            </Panel>
          </div>
        </div>
      )}
    </>
  );
}
