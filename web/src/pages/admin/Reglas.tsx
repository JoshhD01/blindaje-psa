import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Titulo } from "../../components/Admin";
import { Ayuda, ErrorBloque, Esqueleto, Panel } from "../../components/Comunes";
import { TablaCambios, TablaSimulacion, TarjetaSolicitud } from "../../components/Solicitudes";
import { ErrorApi } from "../../lib/api";
import { apiAdmin, type Cambio, type Campana, type Config, type Simulacion, type Version, type VistaConfig } from "../../lib/apiAdmin";
import { copiar, iguales, leerNumero, NOMBRE_DESTINO, NOMBRE_OPERACION, NOMBRE_REGLA, restante, textoNumero, todoEndurece, valorLegible } from "../../lib/configuracion";
import { contar, marcaDeTiempo, miles, porcentaje, SIN_DATO } from "../../lib/formato";

const HORAS = [1, 2, 4, 8, 12, 24];
const ORIGEN: Record<Version["origen"], string> = { base: "Entrenamiento", admin: "Cambio aprobado", campana: "Modo campaña" };

function mensaje(e: unknown): string | null {
  return e instanceof ErrorApi ? e.message : e ? String(e) : null;
}

/** Banda del modo campaña activo: hasta cuándo, quién y por qué; se puede terminar antes. */
export function BandaCampana({ c }: { c: Campana }) {
  const cliente = useQueryClient();
  const [, setTic] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setTic((n) => n + 1), 30_000);
    return () => clearInterval(t);
  }, []);
  const terminar = useMutation({ mutationFn: apiAdmin.terminarCampana, onSuccess: () => cliente.invalidateQueries({ queryKey: ["admin"] }) });
  return (
    <section className="banda-campana" aria-label="Modo campaña activo">
      <div>
        <strong>Modo campaña activo, quedan {restante(c.vence_en)}</strong>
        <p className="small">
          {c.creado_por} lo activó el {marcaDeTiempo(c.creado_en)}: {c.motivo}. Vuelve solo a la versión anterior el {marcaDeTiempo(c.vence_en)}.
        </p>
        {terminar.error != null && <p className="error-linea">{mensaje(terminar.error)}</p>}
      </div>
      <button type="button" className="btn" disabled={terminar.isPending} onClick={() => terminar.mutate()}>
        {terminar.isPending ? "Terminando…" : "Terminar ahora"}
      </button>
    </section>
  );
}

function CampoNumero({ id, nombre, valor, antes, unidad, opcional, cambiar }: { id: string; nombre: string; valor: number | null; antes: number | null; unidad: Cambio["unidad"]; opcional?: boolean; cambiar: (v: number | null) => void }) {
  // Texto propio: acepta coma o punto decimal (es-CO) y no reescribe lo que la persona está tecleando
  const [texto, setTexto] = useState(() => textoNumero(valor));
  const [valido, setValido] = useState(true);
  useEffect(() => {
    const leido = leerNumero(texto);
    if (leido !== valor && !(leido === undefined && !valido)) setTexto(textoNumero(valor));
    // Solo cuando el valor cambia desde afuera (descartar, versión nueva); el texto en curso no se pisa
  }, [valor]);
  const cambiado = valor !== antes;
  return (
    <div className={`campo ${cambiado ? "cambiado" : ""}`}>
      <label htmlFor={id}>{nombre}</label>
      <input
        id={id}
        name={id}
        inputMode="decimal"
        autoComplete="off"
        className="control num"
        aria-invalid={!valido}
        value={texto}
        placeholder={opcional ? "sin umbral" : undefined}
        onChange={(e) => {
          setTexto(e.target.value);
          const n = leerNumero(e.target.value);
          const ok = n !== undefined && (n !== null || !!opcional);
          setValido(ok);
          if (ok) cambiar(n);
        }}
      />
      {!valido && <span className="small error-linea">Escribe un número{opcional ? " o déjalo vacío" : ""}.</span>}
      {valido && cambiado && <span className="small muted">Antes: {valorLegible(antes, unidad)}</span>}
    </div>
  );
}

function Editor({ v, borrador, setBorrador }: { v: VistaConfig; borrador: Config; setBorrador: (c: Config) => void }) {
  const activa = v.activa.config;
  const sim = v.simulacion_actual;
  const inactivas = borrador.reglas.reglas_inactivas ?? [];
  const setRegla = (k: string, valor: unknown) => setBorrador({ ...borrador, reglas: { ...borrador.reglas, [k]: valor as never } });
  const alternar = (id: string, activa_: boolean) =>
    setRegla("reglas_inactivas", activa_ ? inactivas.filter((r) => r !== id) : [...inactivas, id]);
  const marcar = (k: string, opcion: string, on: boolean) => {
    const actual = (borrador.reglas[k] as string[]) ?? [];
    setRegla(k, on ? [...actual, opcion] : actual.filter((x) => x !== opcion));
  };

  return (
    <div className="rejilla">
      <Panel
        titulo="Umbrales del modelo"
        der={<Ayuda titulo="Probabilidad cruda">Los umbrales se aplican a la probabilidad del modelo antes de calibrar. Bajarlos detiene o desafía más operaciones; el puntaje que ve el analista es el calibrado.</Ayuda>}
      >
        <div className="parametros">
          {(["retener", "desafiar"] as const).map((k) => (
            <CampoNumero
              key={k}
              id={`umbral-${k}`}
              nombre={v.umbrales[k].nombre}
              valor={borrador.umbrales[k]}
              antes={activa.umbrales[k]}
              unidad="probabilidad"
              cambiar={(n) => setBorrador({ ...borrador, umbrales: { ...borrador.umbrales, [k]: n ?? 0 } })}
            />
          ))}
        </div>
      </Panel>

      <Panel titulo="Reglas duras" der={sim ? `Disparos en agosto, ${miles(sim.operaciones)} operaciones` : undefined}>
        <ul className="reglas-admin">
          {v.reglas.map((r) => {
            const on = !inactivas.includes(r.id);
            const antes = !(activa.reglas.reglas_inactivas ?? []).includes(r.id);
            const disparos = sim?.por_regla[r.id];
            return (
              <li key={r.id} className={on ? "" : "apagada"}>
                <div className="cabeza">
                  <label className="check">
                    <input type="checkbox" checked={on} onChange={(e) => alternar(r.id, e.target.checked)} />
                    <span>
                      <span className="font-medium">{NOMBRE_REGLA[r.id] ?? r.id}</span> <span className="id small muted">{r.id}</span>
                      <span className="block small muted">{r.texto}. Decide: {r.accion ?? SIN_DATO}.</span>
                    </span>
                  </label>
                  <div className="cifras small num">
                    <span>{r.precision_validacion != null ? `${porcentaje(r.precision_validacion * 100, 0)} de precisión en validación` : "sin dato de precisión"}</span>
                    <span className="muted">{disparos ? `${contar(disparos.disparos, "disparo")}, ${miles(disparos.fraudes)} fraudes` : ""}</span>
                    {on !== antes && <span className={`cambio ${on ? "bueno" : "malo"}`}>{on ? "se enciende" : "se apaga"}</span>}
                  </div>
                </div>
                {r.parametros.some((p) => v.parametros[p]) && (
                  <div className="parametros">
                    {r.parametros
                      .filter((p) => v.parametros[p])
                      .map((p) => {
                        const meta = v.parametros[p];
                        return (
                          <CampoNumero
                            key={p}
                            id={`param-${p}`}
                            nombre={`${meta.nombre}${meta.unidad === "cop" ? " (COP)" : meta.unidad === "min" ? " (min)" : ""}`}
                            valor={(borrador.reglas[p] as number | null | undefined) ?? null}
                            antes={(activa.reglas[p] as number | null | undefined) ?? null}
                            unidad={meta.unidad}
                            opcional={meta.opcional}
                            cambiar={(n) => setRegla(p, n)}
                          />
                        );
                      })}
                  </div>
                )}
                {r.parametros
                  .filter((p) => v.conjuntos[p])
                  .map((p) => (
                    <Conjunto key={p} k={p} v={v} borrador={borrador} marcar={marcar} nombres={NOMBRE_DESTINO} />
                  ))}
              </li>
            );
          })}
        </ul>
      </Panel>

      <Panel titulo="Dónde aplican las reglas">
        <Conjunto k="salidas" v={v} borrador={borrador} marcar={marcar} nombres={NOMBRE_OPERACION} />
      </Panel>
    </div>
  );
}

function Conjunto({ k, v, borrador, marcar, nombres }: { k: string; v: VistaConfig; borrador: Config; marcar: (k: string, o: string, on: boolean) => void; nombres: Record<string, string> }) {
  const meta = v.conjuntos[k];
  const sel = (borrador.reglas[k] as string[]) ?? [];
  const antes = (v.activa.config.reglas[k] as string[]) ?? [];
  return (
    <fieldset className="conjunto">
      <legend className="small font-medium">{meta.nombre}</legend>
      <div className="opciones">
        {meta.opciones.map((o) => (
          <label key={o} className="check">
            <input type="checkbox" checked={sel.includes(o)} onChange={(e) => marcar(k, o, e.target.checked)} />
            <span>
              {nombres[o] ?? o}
              {sel.includes(o) !== antes.includes(o) && <span className="small muted"> (cambia)</span>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** La tarjeta de la pantalla: simular en agosto y proponer (doble aprobación) o activar como campaña. */
function Proponer({ v, borrador, descartar }: { v: VistaConfig; borrador: Config; descartar: () => void }) {
  const cliente = useQueryClient();
  const [simulado, setSimulado] = useState<{ para: Config; r: Simulacion } | null>(null);
  const [justificacion, setJustificacion] = useState("");
  const [horas, setHoras] = useState(4);
  const [motivo, setMotivo] = useState("");
  const [hecho, setHecho] = useState<string | null>(null);
  const hayCambios = !iguales(borrador, v.activa.config);
  const vigente = simulado && iguales(simulado.para, borrador) ? simulado.r : null;
  const refrescar = () => cliente.invalidateQueries({ queryKey: ["admin"] });

  const simular = useMutation({ mutationFn: () => apiAdmin.simular(borrador), onSuccess: (r) => { setSimulado({ para: copiar(borrador), r }); setHecho(null); } });
  const proponer = useMutation({
    mutationFn: () => apiAdmin.proponer(borrador, justificacion),
    onSuccess: (s) => { setHecho(`Solicitud ${s.id} creada. Otro administrador la aprueba en la pestaña Solicitudes.`); setJustificacion(""); refrescar(); },
  });
  const campana = useMutation({
    mutationFn: () => apiAdmin.iniciarCampana(borrador, horas, motivo),
    onSuccess: () => { setHecho("Modo campaña activo. Vuelve solo a la versión anterior al vencer."); setMotivo(""); refrescar(); descartar(); },
  });
  const error = mensaje(simular.error) ?? mensaje(proponer.error) ?? mensaje(campana.error);
  const endurece = vigente ? todoEndurece(vigente.cambios) : false;

  return (
    <Panel tarjeta titulo="Simular y proponer">
      <div className="grid gap-4">
        {!hayCambios && !hecho && <p className="small muted">Cambia un umbral, un parámetro o enciende y apaga reglas a la izquierda. Nada se aplica hasta que otro administrador lo apruebe.</p>}
        {hecho && <p className="hecho" role="status">{hecho}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn primario" disabled={!hayCambios || simular.isPending} onClick={() => simular.mutate()}>
            {simular.isPending ? "Simulando…" : vigente ? "Volver a simular" : "Simular en agosto"}
          </button>
          <button type="button" className="btn" disabled={!hayCambios} onClick={() => { descartar(); setSimulado(null); }}>
            Descartar cambios
          </button>
        </div>
        {hayCambios && simulado && !vigente && <p className="small muted">Cambiaste algo después de simular: vuelve a simular antes de proponer.</p>}
        {vigente && (
          <>
            <TablaSimulacion actual={vigente.actual} propuesta={vigente.propuesta} />
            <p className="small muted">Ventana: {vigente.ventana}.</p>
            <TablaCambios compacta cambios={vigente.cambios} />
            <div className="campo">
              <label htmlFor="justificacion">Por qué lo propones</label>
              <textarea id="justificacion" name="justificacion" className="control" maxLength={1000} value={justificacion} onChange={(e) => setJustificacion(e.target.value)} placeholder="Incidente, hallazgo o métrica que lo justifica" />
            </div>
            <button type="button" className="btn primario" disabled={justificacion.trim().length < 10 || proponer.isPending} onClick={() => proponer.mutate()}>
              {proponer.isPending ? "Enviando…" : "Proponer para aprobación"}
            </button>
            <fieldset className="campana-form">
              <legend className="font-medium">O activarlo como modo campaña</legend>
              {v.campana ? (
                <p className="small muted">Ya hay un modo campaña activo.</p>
              ) : endurece ? (
                <>
                  <p className="small muted">Todos los cambios endurecen: puedes activarlo tú solo por unas horas. Vuelve solo a la versión anterior y otro administrador lo revisa después.</p>
                  <div className="campo">
                    <label htmlFor="horas">Durante</label>
                    <select id="horas" name="horas" className="control" value={horas} onChange={(e) => setHoras(Number(e.target.value))}>
                      {HORAS.filter((h) => h <= v.campana_max_horas).map((h) => (
                        <option key={h} value={h}>
                          {h === 1 ? "1 hora" : `${h} horas`}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="campo">
                    <label htmlFor="motivo">Motivo</label>
                    <input id="motivo" name="motivo" className="control" maxLength={1000} value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Oleada de phishing, quincena, Black Friday" />
                  </div>
                  <button type="button" className="btn" disabled={motivo.trim().length < 10 || campana.isPending} onClick={() => campana.mutate()}>
                    {campana.isPending ? "Activando…" : "Activar modo campaña"}
                  </button>
                </>
              ) : (
                <p className="small muted">Solo se puede si todos los cambios endurecen el control. Este relaja al menos uno.</p>
              )}
            </fieldset>
          </>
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

function Historial({ v }: { v: VistaConfig }) {
  return (
    <div className="desliza">
      <table className="tabla" style={{ minWidth: 760 }}>
        <thead>
          <tr>
            <th>Versión</th>
            <th>Origen</th>
            <th>Propuso</th>
            <th>Aprobó</th>
            <th>Motivo</th>
            <th className="der">Estado</th>
          </tr>
        </thead>
        <tbody>
          {v.historial.map((h) => (
            <tr key={h.id} style={{ cursor: "default" }}>
              <td>
                <div className="dos-lineas">
                  <span className="id font-medium">{h.version}</span>
                  <span className="linea2">{marcaDeTiempo(h.creado_en)}</span>
                </div>
              </td>
              <td>{ORIGEN[h.origen]}</td>
              <td>{h.creado_por}</td>
              <td>{h.aprobado_por ?? (h.origen === "campana" ? "no requiere" : SIN_DATO)}</td>
              <td className="recorta muted" style={{ maxWidth: 280 }} title={h.motivo ?? ""}>
                {h.motivo ?? SIN_DATO}
              </td>
              <td className="der">
                {h.activa ? <span className="pill rechazar">Activa</span> : h.terminada_en ? <span className="pill neutral">Terminó</span> : <span className="pill neutral">Anterior</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Solicitudes() {
  const q = useQuery({ queryKey: ["admin", "solicitudes"], queryFn: () => apiAdmin.solicitudes() });
  const pendientes = (q.data?.solicitudes ?? []).filter((s) => s.estado === "pendiente");
  const cerradas = (q.data?.solicitudes ?? []).filter((s) => s.estado !== "pendiente");
  return (
    <div className="rejilla">
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      <Panel titulo="Esperan aprobación" der={q.data ? contar(pendientes.length, "solicitud", "solicitudes") : undefined}>
        {q.data ? pendientes.length ? <div className="grid gap-8">{pendientes.map((s) => <TarjetaSolicitud key={s.id} s={s} />)}</div> : <p className="vacio">No hay solicitudes pendientes.</p> : <Esqueleto alto={120} />}
      </Panel>
      <Panel titulo="Resueltas">
        {cerradas.length ? (
          <div className="desliza">
            <table className="tabla" style={{ minWidth: 720 }}>
              <thead>
                <tr>
                  <th>Solicitud</th>
                  <th>Propuso</th>
                  <th>Resolvió</th>
                  <th>Comentario</th>
                  <th className="der">Resultado</th>
                </tr>
              </thead>
              <tbody>
                {cerradas.map((s) => (
                  <tr key={s.id} style={{ cursor: "default" }}>
                    <td>
                      <div className="dos-lineas">
                        <span>{s.tipo === "config" ? `Configuración sobre ${s.objeto}` : `Quitar ${s.objeto} de la lista`}</span>
                        <span className="linea2">Solicitud {s.id}, {marcaDeTiempo(s.creado_en)}</span>
                      </div>
                    </td>
                    <td>{s.propuesto_por}</td>
                    <td>{s.resuelto_por ?? SIN_DATO}</td>
                    <td className="recorta muted" style={{ maxWidth: 240 }}>
                      {s.comentario ?? SIN_DATO}
                    </td>
                    <td className="der">
                      <span className={`pill ${s.estado === "aprobada" ? "rechazar" : "neutral"}`}>{s.estado === "aprobada" ? "Aprobada" : "Rechazada"}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="vacio">Todavía no hay solicitudes resueltas.</p>
        )}
      </Panel>
    </div>
  );
}

export function Reglas() {
  const q = useQuery({ queryKey: ["admin", "config"], queryFn: apiAdmin.config });
  const qs = useQuery({ queryKey: ["admin", "solicitudes"], queryFn: () => apiAdmin.solicitudes() });
  const v = q.data;
  const [pestana, setPestana] = useState<"config" | "solicitudes" | "historial">("config");
  const [borrador, setBorrador] = useState<Config | null>(null);
  const version = v?.activa.version;
  // Una versión nueva activa (aprobación, campaña, vencimiento) reinicia el borrador
  useEffect(() => {
    if (v) setBorrador(copiar(v.activa.config));
  }, [version]);
  const pendientes = useMemo(() => (qs.data?.solicitudes ?? []).filter((s) => s.estado === "pendiente").length, [qs.data]);

  return (
    <>
      <Titulo
        titulo="Reglas y umbrales"
        sub={
          v ? (
            <>
              Activa la versión <span className="id">{v.activa.version}</span> desde el {marcaDeTiempo(v.activa.creado_en)}
              {v.activa.aprobado_por ? `, propuesta por ${v.activa.creado_por} y aprobada por ${v.activa.aprobado_por}` : ""}. Cada cambio se simula en agosto y lo aprueba un segundo administrador.
            </>
          ) : (
            "Cada cambio se simula en agosto y lo aprueba un segundo administrador."
          )
        }
      />
      {q.isError && <ErrorBloque error={q.error} reintentar={() => q.refetch()} />}
      {v?.campana && <BandaCampana c={v.campana} />}
      <div className="pestanas" role="tablist" aria-label="Reglas y umbrales">
        {([
          ["config", "Configuración"],
          ["solicitudes", `Solicitudes${pendientes ? ` (${pendientes})` : ""}`],
          ["historial", "Historial de versiones"],
        ] as const).map(([k, t]) => (
          <button key={k} type="button" role="tab" aria-selected={pestana === k} onClick={() => setPestana(k)}>
            {t}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        {pestana === "config" &&
          (v && borrador ? (
            <div className="fila-caso ancha">
              <Editor v={v} borrador={borrador} setBorrador={setBorrador} />
              <aside className="grid gap-8">
                <Proponer v={v} borrador={borrador} descartar={() => setBorrador(copiar(v.activa.config))} />
              </aside>
            </div>
          ) : (
            !q.isError && <Esqueleto alto={320} />
          ))}
        {pestana === "solicitudes" && <Solicitudes />}
        {pestana === "historial" && v && <Historial v={v} />}
      </div>
    </>
  );
}
