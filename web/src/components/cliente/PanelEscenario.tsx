// Panel de la demo, fuera del celular: quién es el cliente, qué señales trae la sesión y qué vio el escudo.
import { RotateCcw, Shuffle } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import type { Decision } from "../../lib/api";
import type { Escenario, Modalidad, Perfil, Respuesta, Sembrado, Transaccion } from "../../lib/apiDemo";
import { fechaHora, miles, pesos, probabilidad } from "../../lib/formato";
import { describirAntecedente, formatoFecha, nombreEvento, type Condiciones } from "../../lib/simulador";
import { Ayuda, Panel, PillDecision, nombreDecision } from "../Comunes";

export const MODALIDADES: { id: Modalidad; nombre: string }[] = [
  { id: "sim_swap", nombre: "SIM swap" },
  { id: "clave_destino_nuevo", nombre: "Clave cambiada y destino nuevo" },
  { id: "dispositivo_destino_nuevos", nombre: "Dispositivo y destino nuevos" },
  { id: "intentos_fallidos", nombre: "Intentos de ingreso fallidos" },
  { id: "red_mula", nombre: "Red de cuentas mula" },
  { id: "destino_reportado", nombre: "Destino reportado" },
  { id: "monto_atipico", nombre: "Monto atípico de madrugada" },
  { id: "sorprendeme", nombre: "Sorpréndeme" },
];

export interface Ultimo {
  txn: Transaccion;
  respuesta: Respuesta;
  sembrados: Sembrado[];
  esperado: Decision[] | null;
  escenario: string | null;
}

const CONDICIONES: { id: keyof Condiciones; nombre: string; ayuda: string }[] = [
  { id: "sim", nombre: "Cambio de SIM en las últimas 48 h", ayuda: "Siembra un cambio de SIM detectado 3 h antes del envío." },
  { id: "dispositivo", nombre: "Dispositivo nuevo", ayuda: "La operación sale de un celular que el cliente registró hace 15 min." },
  { id: "clave", nombre: "Cambio de clave en las últimas 24 h", ayuda: "Siembra un cambio de clave 2 h antes del envío." },
  { id: "ip", nombre: "Conexión desde otro departamento", ayuda: "La IP no coincide con el departamento del cliente (el departamento en sí no se usa)." },
];

function textoEsperado(e: Decision[]): string {
  if (e.length === 1) return nombreDecision(e[0]).toLowerCase();
  return `${nombreDecision(e[0]).toLowerCase()} o más estricto`;
}

interface Props {
  perfil: Perfil | undefined;
  saldo: number;
  cargandoPerfil: boolean;
  errorPerfil: string | null;
  usarCliente: (id: string) => void;
  clienteAlAzar: () => void;
  modo: "convencional" | "sospechoso";
  setModo: (m: "convencional" | "sospechoso") => void;
  condiciones: Condiciones;
  setCondicion: (k: keyof Condiciones, v: boolean) => void;
  reloj: Date;
  madrugada: boolean;
  setMadrugada: (v: boolean) => void;
  escenario: Escenario | null;
  generando: boolean;
  errorEscenario: string | null;
  generar: (m: Modalidad) => void;
  descartarEscenario: () => void;
  ultimo: Ultimo | null;
  reiniciar: () => void;
  reiniciando: boolean;
  avisoReinicio: string | null;
}

export function PanelEscenario(p: Props) {
  return (
    <div className="sim-panel">
      <Cliente {...p} />
      <CondicionesDemo {...p} />
      <LoQueVio ultimo={p.ultimo} />
      <Panel titulo="Reiniciar la demo">
        <div className="grid gap-3">
          <p className="small">Vuelve el estado vivo al de la carga inicial (1 sep) y borra los movimientos del celular. La bitácora y la cola del analista se conservan.</p>
          <Reinicio {...p} />
        </div>
      </Panel>
    </div>
  );
}

function Cliente(p: Props) {
  const [texto, setTexto] = useState("");
  const enviar = (e: FormEvent) => {
    e.preventDefault();
    if (texto.trim()) p.usarCliente(texto.trim().toUpperCase());
  };
  return (
    <Panel titulo="Cliente" der={<span className="id">{p.perfil?.id_cliente ?? ""}</span>}>
      <div className="grid gap-4">
        {p.perfil ? (
          <dl className="franja cuatro">
            <div>
              <dt className="etiqueta">Saldo</dt>
              <dd className="cifra num m-0">{pesos(p.saldo)}</dd>
            </div>
            <div>
              <dt className="etiqueta">Antigüedad</dt>
              <dd className="cifra num m-0">{miles(p.perfil.antiguedad_cuenta_dias)} días</dd>
            </div>
            <div>
              <dt className="etiqueta">Historial</dt>
              <dd className="cifra num m-0">{miles(p.perfil.n_operaciones)} op.</dd>
            </div>
            <div>
              <dt className="etiqueta">Celular habitual</dt>
              <dd className="cifra id m-0">{p.perfil.dispositivo}</dd>
            </div>
          </dl>
        ) : (
          <p className="vacio">{p.cargandoPerfil ? "Cargando el cliente…" : "Sin cliente."}</p>
        )}
        {p.errorPerfil && <p className="error-linea small">{p.errorPerfil}</p>}
        <form className="flex flex-wrap items-end gap-3" onSubmit={enviar}>
          <div className="campo" style={{ width: 200 }}>
            <label htmlFor="sim-cliente">Otro cliente</label>
            <input id="sim-cliente" name="cliente" className="control id" placeholder="C01020" maxLength={6} value={texto} onChange={(e) => setTexto(e.target.value)} />
          </div>
          <button type="submit" className="btn" disabled={!texto.trim()}>
            Usar
          </button>
          <button type="button" className="btn" onClick={p.clienteAlAzar}>
            <Shuffle /> Al azar
          </button>
        </form>
        <p className="small muted">Clientes sintéticos del reto con su historia hasta el 1 de septiembre. Sin departamento, edad ni tipo de cliente.</p>
      </div>
    </Panel>
  );
}

function CondicionesDemo(p: Props) {
  const [modalidad, setModalidad] = useState<Modalidad>("sim_swap");
  return (
    <Panel titulo="Condiciones de la demo" der={<span className="num">Reloj {fechaHora(formatoFecha(p.reloj))}</span>}>
      <div className="grid gap-5">
        <div className="segmentado" role="radiogroup" aria-label="Tipo de operación de la demo">
          <button type="button" role="radio" aria-checked={p.modo === "convencional"} onClick={() => p.setModo("convencional")}>
            Convencional
          </button>
          <button type="button" role="radio" aria-checked={p.modo === "sospechoso"} onClick={() => p.setModo("sospechoso")}>
            Sospechosa
          </button>
        </div>

        {p.modo === "sospechoso" && (
          <div className="grid gap-3">
            <p className="small">Genera una operación al azar dentro de un patrón que el escudo debe frenar: elige otro cliente, llena el celular y prepara los antecedentes que el patrón necesita.</p>
            <div className="flex flex-wrap items-end gap-3">
              <div className="campo" style={{ width: 300 }}>
                <label htmlFor="sim-modalidad">Patrón</label>
                <select id="sim-modalidad" name="modalidad" className="control" value={modalidad} onChange={(e) => setModalidad(e.target.value as Modalidad)}>
                  {MODALIDADES.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.nombre}
                    </option>
                  ))}
                </select>
              </div>
              <button type="button" className="btn primario" onClick={() => p.generar(modalidad)} disabled={p.generando}>
                {p.generando ? "Generando…" : "Generar operación"}
              </button>
            </div>
            {p.errorEscenario && <p className="error-linea small">{p.errorEscenario}</p>}
            {p.escenario && (
              <div className="sim-escenario">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <strong>{p.escenario.descripcion}</strong>
                  <button type="button" className="btn texto small" onClick={p.descartarEscenario}>
                    Descartar
                  </button>
                </div>
                <p className="small">
                  {p.escenario.esperado ? (
                    <>
                      Se espera: <strong>{textoEsperado(p.escenario.esperado)}</strong>
                      {p.escenario.regla_objetivo ? (
                        <>
                          {" "}
                          por la regla <span className="id">{p.escenario.regla_objetivo}</span>
                        </>
                      ) : (
                        " por el modelo"
                      )}
                      .
                    </>
                  ) : (
                    p.escenario.nota
                  )}
                </p>
                {p.escenario.antecedentes.length > 0 ? (
                  <>
                    <span className="etiqueta">Se siembra al enviar, sin pasar por la bitácora</span>
                    <ul className="lista small">
                      {p.escenario.antecedentes.slice(0, 6).map((a, i) => (
                        <li key={i}>{describirAntecedente(a)}</li>
                      ))}
                      {p.escenario.antecedentes.length > 6 && <li>y {p.escenario.antecedentes.length - 6} más</li>}
                    </ul>
                  </>
                ) : (
                  <span className="small muted">Sin antecedentes: la operación sola trae las señales.</span>
                )}
                <p className="small">El celular quedó listo para confirmar. Toca Enviar.</p>
              </div>
            )}
          </div>
        )}

        <fieldset className="conjunto">
          <legend className="etiqueta">Lo que la app sabe de la sesión</legend>
          <div className="grid gap-2">
            {CONDICIONES.map((c) => (
              <label key={c.id} className="check">
                <input type="checkbox" name={c.id} checked={p.condiciones[c.id]} onChange={(e) => p.setCondicion(c.id, e.target.checked)} />
                <span>
                  {c.nombre} <span className="small muted">· {c.ayuda}</span>
                </span>
              </label>
            ))}
            <label className="check">
              <input type="checkbox" name="madrugada" checked={p.madrugada} onChange={(e) => p.setMadrugada(e.target.checked)} />
              <span>
                De madrugada <span className="small muted">· adelanta el reloj de la demo a las 3 a. m. (nunca hacia atrás: el estado no admite operaciones del pasado)</span>
              </span>
            </label>
          </div>
        </fieldset>
      </div>
    </Panel>
  );
}

function LoQueVio({ ultimo }: { ultimo: Ultimo | null }) {
  if (!ultimo) {
    return (
      <Panel titulo="Lo que vio el escudo">
        <p className="vacio">Envía una operación desde el celular: aquí aparece la decisión con sus razones. El cliente solo ve el mensaje.</p>
      </Panel>
    );
  }
  const { respuesta: r, txn, esperado } = ultimo;
  const coincide = esperado ? esperado.includes(r.decision) : null;
  return (
    <Panel titulo="Lo que vio el escudo" der={<span className="id">{r.id_transaccion}</span>}>
      <div className="grid gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <PillDecision d={r.decision} />
          {coincide != null && (
            <span className={coincide ? "small" : "aviso-linea"}>
              {coincide ? `Coincide con lo esperado (${textoEsperado(esperado!)})` : `Se esperaba ${textoEsperado(esperado!)}`}
            </span>
          )}
          {!r.reglas_ok && <span className="aviso-linea">Las reglas no respondieron a tiempo: decidió el modelo</span>}
        </div>
        <dl className="franja cuatro">
          <div>
            <dt className="etiqueta">
              Puntaje{" "}
              <Ayuda titulo="Puntaje calibrado">Probabilidad de fraude calibrada. Los umbrales se aplican a la probabilidad cruda: una operación retenida puede mostrar un puntaje bajo.</Ayuda>
            </dt>
            <dd className="cifra num m-0">{probabilidad(r.puntaje)}</dd>
          </div>
          <div>
            <dt className="etiqueta">Nivel del modelo</dt>
            <dd className="cifra m-0">{nombreDecision(r.nivel_modelo as Decision)}</dd>
          </div>
          <div>
            <dt className="etiqueta">Reglas</dt>
            <dd className="cifra num m-0">{miles(r.reglas_activadas.length)}</dd>
          </div>
          <div>
            <dt className="etiqueta">Latencia</dt>
            <dd className="cifra num m-0">{String(r.latencia_ms).replace(".", ",")} ms</dd>
          </div>
        </dl>
        {r.reglas_activadas.length > 0 && (
          <p className="small">
            Reglas activadas:{" "}
            {r.reglas_activadas.map((x, i) => (
              <span key={x}>
                {i > 0 && ", "}
                <span className="id">{x}</span>
              </span>
            ))}
          </p>
        )}
        <div className="grid gap-2">
          <span className="etiqueta">Razones</span>
          <ul className="lista">
            {r.razones.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
        </div>
        <div className="grid gap-2">
          <span className="etiqueta">Mensaje al cliente</span>
          <p className="small">{r.mensaje_cliente}</p>
        </div>
        {ultimo.sembrados.length > 0 && (
          <div className="grid gap-2">
            <span className="etiqueta">Antecedentes sembrados antes del envío</span>
            <ul className="lista small">
              {ultimo.sembrados.slice(0, 8).map((s, i) => (
                <li key={i}>
                  {s.tipo === "evento" ? nombreEvento(s.detalle, s.resultado) : `${s.detalle} envió ${pesos(s.monto_cop)} a ${s.destino}`}, {s.fecha_hora.slice(11, 16)}
                </li>
              ))}
              {ultimo.sembrados.length > 8 && <li>y {ultimo.sembrados.length - 8} más</li>}
            </ul>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-4">
          <Link to={`/casos/${r.id_transaccion}`} className="enlace-fuerte">
            {r.decision === "retener" || r.decision === "rechazar" ? "Ver en la cola del analista" : "Ver el expediente en la bitácora"}
          </Link>
          <span className="small muted">La bitácora escribe en lote: puede tardar un segundo.</span>
        </div>
        <details className="sim-json">
          <summary>Solicitud y respuesta (JSON)</summary>
          <pre>{JSON.stringify({ solicitud: txn, respuesta: r }, null, 2)}</pre>
        </details>
        <p className="small muted">
          Modelo {r.version_modelo} · reglas {r.version_reglas}
          {ultimo.escenario ? ` · patrón: ${ultimo.escenario}` : ""}
        </p>
      </div>
    </Panel>
  );
}

function Reinicio(p: Props) {
  const [seguro, setSeguro] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-3">
      {seguro ? (
        <>
          <button type="button" className="btn" onClick={() => { setSeguro(false); p.reiniciar(); }} disabled={p.reiniciando}>
            <RotateCcw /> Sí, reiniciar
          </button>
          <button type="button" className="btn texto" onClick={() => setSeguro(false)}>
            Cancelar
          </button>
        </>
      ) : (
        <button type="button" className="btn" onClick={() => setSeguro(true)} disabled={p.reiniciando}>
          <RotateCcw /> {p.reiniciando ? "Reiniciando…" : "Reiniciar demo"}
        </button>
      )}
      {p.avisoReinicio && <span className="small" role="status">{p.avisoReinicio}</span>}
    </div>
  );
}
