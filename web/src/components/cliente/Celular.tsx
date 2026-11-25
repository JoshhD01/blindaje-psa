// La app de Yuma Pay dentro de un celular. Solo muestra lo que vería un cliente: saldo, operaciones, movimientos y
// el mensaje_cliente del escudo tal cual. Nunca razones, reglas ni puntaje (eso vive en el panel de la demo).
import { ArrowLeftRight, BatteryFull, Check, ChevronLeft, Clock, CreditCard, FingerprintPattern, QrCode, Receipt, ShieldCheck, Signal, Smartphone, Wifi, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import type { Catalogo, Perfil, Respuesta, TipoOperacionApp } from "../../lib/apiDemo";
import { miles, pesos } from "../../lib/formato";
import {
  NOMBRE_ESTADO,
  OPERACIONES_APP,
  cuentaValida,
  nombreDestino,
  nombreOperacion,
  tipoDestinoDe,
  type EstadoMovimiento,
  type Formulario,
  type Movimiento,
} from "../../lib/simulador";

export type Pantalla = "inicio" | "operar" | "confirmar" | "huella" | "resultado" | "movimientos";
export type Huella = "confirmada" | "no_fui_yo" | null;

const ICONO: Record<TipoOperacionApp, ReactNode> = {
  transferencia_inmediata: <ArrowLeftRight aria-hidden />,
  pago_qr: <QrCode aria-hidden />,
  pago_servicios: <Receipt aria-hidden />,
  recarga_celular: <Smartphone aria-hidden />,
  compra_tarjeta_virtual: <CreditCard aria-hidden />,
};

const PILL_ESTADO: Record<EstadoMovimiento, string> = { enviado: "legitima", por_confirmar: "desafiar", en_revision: "retener", no_realizado: "rechazar" };

interface Props {
  perfil: Perfil | undefined;
  saldo: number;
  catalogo: Catalogo | undefined;
  hora: string;
  movimientos: Movimiento[];
  pantalla: Pantalla;
  irA: (p: Pantalla) => void;
  form: Formulario | null;
  setForm: (f: Formulario | null) => void;
  respuesta: Respuesta | null;
  huella: Huella;
  enviando: boolean;
  error: string | null;
  onEnviar: () => void;
  onHuella: (ok: boolean) => void;
}

export function Celular(p: Props) {
  return (
    <section className="telefono" aria-label="Celular con la app de Yuma Pay">
      <div className="barra-estado" aria-hidden>
        <span className="num">{p.hora}</span>
        <span className="isla" />
        <span className="iconos">
          <Signal />
          <Wifi />
          <BatteryFull />
        </span>
      </div>
      <div className="app">
        <Contenido {...p} />
      </div>
      <span className="indicador-inicio" aria-hidden />
    </section>
  );
}

function Cabeza({ titulo, volver }: { titulo: string; volver?: () => void }) {
  return (
    <header className="app-cabeza">
      {volver ? (
        <button type="button" className="btn icono sin-borde" onClick={volver} aria-label="Volver">
          <ChevronLeft />
        </button>
      ) : (
        <span className="app-marca">Yuma Pay</span>
      )}
      <span className="app-titulo">{volver ? titulo : ""}</span>
      <span className="app-sello" title="Cada operación la califica BLINDAJE PSA antes de autorizarla">
        <ShieldCheck aria-hidden /> Protegida
      </span>
    </header>
  );
}

function Contenido(p: Props) {
  if (!p.perfil) {
    return (
      <>
        <Cabeza titulo="" />
        <div className="app-cuerpo">
          <p className="vacio">Elige un cliente en el panel de la demo para abrir su app.</p>
        </div>
      </>
    );
  }
  switch (p.pantalla) {
    case "operar":
      return <Operar {...p} perfil={p.perfil} />;
    case "confirmar":
      return <Confirmar {...p} />;
    case "huella":
      return (
        <>
          <Confirmar {...p} />
          <HojaHuella respuesta={p.respuesta} onHuella={p.onHuella} />
        </>
      );
    case "resultado":
      return <Resultado {...p} />;
    case "movimientos":
      return (
        <>
          <Cabeza titulo="Movimientos" volver={() => p.irA("inicio")} />
          <div className="app-cuerpo">
            <ListaMovimientos movimientos={p.movimientos} />
          </div>
        </>
      );
    default:
      return <Inicio {...p} perfil={p.perfil} />;
  }
}

function Inicio(p: Props & { perfil: Perfil }) {
  const abrir = (tipo: TipoOperacionApp) => {
    p.setForm({ tipo, destino: "", monto: 0 });
    p.irA("operar");
  };
  return (
    <>
      <Cabeza titulo="" />
      <div className="app-cuerpo">
        <div className="app-saldo">
          <span className="etiqueta">Saldo disponible</span>
          <strong className="num">{pesos(p.saldo)}</strong>
          <span className="id">Cuenta {p.perfil.id_cliente}</span>
        </div>
        <nav className="app-accesos" aria-label="Operaciones">
          {OPERACIONES_APP.map((o) => (
            <button key={o.tipo} type="button" onClick={() => abrir(o.tipo)}>
              {ICONO[o.tipo]}
              <span>{o.corto}</span>
            </button>
          ))}
          <button type="button" onClick={() => p.irA("movimientos")}>
            <Clock aria-hidden />
            <span>Movimientos</span>
          </button>
        </nav>
        <section className="app-seccion">
          <h2>Últimos movimientos</h2>
          <ListaMovimientos movimientos={p.movimientos.slice(0, 3)} />
        </section>
      </div>
    </>
  );
}

interface Opcion {
  id: string;
  texto: string;
  detalle: string;
}

function opciones(tipo: TipoOperacionApp, perfil: Perfil, cat: Catalogo | undefined): Opcion[] {
  const de = (ids: string[], detalle: string) => ids.map((id) => ({ id, texto: id, detalle }));
  const contactos = (tipos: string[]) => perfil.contactos.filter((c) => tipos.includes(c.tipo_destino)).map((c) => c.id_destino);
  const unicos = (a: string[], b: string[], n: number) => [...new Set([...a, ...b])].slice(0, n);
  if (tipo === "transferencia_inmediata")
    return perfil.contactos.filter((c) => c.tipo_destino === "cuenta_yuma" || c.tipo_destino === "otra_entidad").map((c) => ({ id: c.id_destino, texto: c.id_destino, detalle: nombreDestino(c.tipo_destino) }));
  if (tipo === "pago_servicios") return de(unicos(contactos(["servicio"]), cat?.servicios ?? [], 6), "Servicio");
  if (tipo === "recarga_celular") return de(cat?.operadores ?? [], "Operador celular");
  return de(unicos(contactos(["comercio"]), cat?.comercios ?? [], 5), tipo === "pago_qr" ? "Comercio" : "Tienda en línea");
}

function comercioNuevo(): string {
  return `COM${String(Math.floor(Math.random() * 10_000)).padStart(4, "0")}`;
}

function Operar(p: Props & { perfil: Perfil }) {
  const f = p.form ?? { tipo: "transferencia_inmediata" as TipoOperacionApp, destino: "", monto: 0 };
  const lista = opciones(f.tipo, p.perfil, p.catalogo);
  const enLista = lista.some((o) => o.id === f.destino);
  const [otra, setOtra] = useState(!enLista && f.destino !== "" ? f.destino : "");
  const [montoTxt, setMontoTxt] = useState(f.monto ? miles(f.monto) : "");
  const [intento, setIntento] = useState(false);
  const monto = Number(montoTxt.replace(/\D/g, "")) || 0;
  const destino = enLista ? f.destino : f.tipo === "transferencia_inmediata" ? otra.trim().toUpperCase() : f.destino;
  const nuevoQr = f.tipo === "pago_qr" || f.tipo === "compra_tarjeta_virtual";
  const errDestino = !destino ? "Elige a quién" : f.tipo === "transferencia_inmediata" && !enLista && !cuentaValida(destino) ? "Escribe una cuenta Yuma (C12345) o de otra entidad (EXT12345)" : null;
  const errMonto = monto <= 0 ? "Escribe el monto" : monto > p.saldo ? "Saldo insuficiente" : null;

  const continuar = (e: FormEvent) => {
    e.preventDefault();
    setIntento(true);
    if (errDestino || errMonto) return;
    p.setForm({ tipo: f.tipo, destino, monto });
    p.irA("confirmar");
  };
  const elegir = (id: string) => p.setForm({ ...f, destino: id, monto });

  return (
    <>
      <Cabeza titulo={nombreOperacion(f.tipo)} volver={() => p.irA("inicio")} />
      <form className="app-cuerpo" onSubmit={continuar} noValidate>
        <fieldset className="app-elegir">
          <legend>{f.tipo === "transferencia_inmediata" ? "Para" : f.tipo === "recarga_celular" ? "Operador" : f.tipo === "pago_servicios" ? "Servicio" : "Comercio"}</legend>
          {lista.map((o) => (
            <label key={o.id} className="app-opcion">
              <input type="radio" name="destino" checked={f.destino === o.id} onChange={() => elegir(o.id)} />
              <span className="dos-lineas">
                <span className="id">{o.texto}</span>
                <span className="linea2">{o.detalle}</span>
              </span>
            </label>
          ))}
          {nuevoQr && (
            <button type="button" className="btn" onClick={() => elegir(comercioNuevo())}>
              <QrCode /> {f.tipo === "pago_qr" ? "Escanear un QR nuevo" : "Comprar en otra tienda"}
            </button>
          )}
          {f.tipo === "pago_qr" && f.destino && !enLista && <p className="small">QR escaneado: <span className="id">{f.destino}</span></p>}
          {f.tipo === "transferencia_inmediata" && (
            <div className="campo">
              <label htmlFor="cuenta-nueva">{lista.length ? "U otra cuenta" : "Número de cuenta"}</label>
              <input
                id="cuenta-nueva"
                name="cuenta"
                className="control id"
                autoComplete="off"
                placeholder="C12345 o EXT12345"
                value={otra}
                maxLength={8}
                onChange={(e) => {
                  setOtra(e.target.value);
                  if (enLista) p.setForm({ ...f, destino: "", monto });
                }}
              />
            </div>
          )}
          {intento && errDestino && <p className="error-linea small">{errDestino}</p>}
        </fieldset>
        <div className="campo">
          <label htmlFor="monto">Monto</label>
          <input id="monto" name="monto" className="control app-monto num" inputMode="numeric" autoComplete="off" placeholder="$ 0" value={montoTxt ? `$ ${montoTxt}` : ""} onChange={(e) => {
            const n = Number(e.target.value.replace(/\D/g, "")) || 0;
            setMontoTxt(n ? miles(n) : "");
          }} />
          <span className="small muted">Disponible {pesos(p.saldo)}</span>
          {intento && errMonto && <p className="error-linea small">{errMonto}</p>}
        </div>
        <div className="app-pie">
          <button type="submit" className="btn primario ancho">
            Continuar
          </button>
        </div>
      </form>
    </>
  );
}

function Confirmar(p: Props) {
  const f = p.form;
  if (!f) return null;
  return (
    <>
      <Cabeza titulo="Revisa y confirma" volver={p.enviando ? undefined : () => p.irA("operar")} />
      <div className="app-cuerpo">
        <div className="app-total">
          <span className="etiqueta">{nombreOperacion(f.tipo)}</span>
          <strong className="num">{pesos(f.monto)}</strong>
        </div>
        <dl className="dl-filas">
          <div>
            <dt>Para</dt>
            <dd>
              <span className="id">{f.destino}</span>
              <br />
              <span className="small muted">{nombreDestino(tipoDestinoDe(f.tipo, f.destino))}</span>
            </dd>
          </div>
          <div>
            <dt>Desde</dt>
            <dd className="id">{p.perfil?.id_cliente}</dd>
          </div>
          <div>
            <dt>Saldo después</dt>
            <dd className="num">{pesos(Math.max(0, p.saldo - f.monto))}</dd>
          </div>
        </dl>
        {p.error && <p className="error-linea small">No se pudo enviar: {p.error}</p>}
      </div>
      <div className="app-pie">
        <button type="button" className="btn primario ancho" onClick={p.onEnviar} disabled={p.enviando || f.monto > p.saldo}>
          {p.enviando ? "Verificando…" : "Enviar"}
        </button>
        {f.monto > p.saldo && <p className="error-linea small">Saldo insuficiente</p>}
      </div>
    </>
  );
}

function HojaHuella({ respuesta, onHuella }: { respuesta: Respuesta | null; onHuella: (ok: boolean) => void }) {
  return (
    <div className="app-fondo">
      <div className="app-hoja" role="dialog" aria-modal="true" aria-labelledby="huella-titulo">
        <h2 id="huella-titulo">Confirma que eres tú</h2>
        <p className="small">{respuesta?.mensaje_cliente}</p>
        <button type="button" className="app-huella" onClick={() => onHuella(true)} aria-label="Usar huella">
          <FingerprintPattern aria-hidden />
        </button>
        <button type="button" className="btn primario ancho" onClick={() => onHuella(true)}>
          Usar huella
        </button>
        <button type="button" className="btn texto ancho" onClick={() => onHuella(false)}>
          No fui yo
        </button>
      </div>
    </div>
  );
}

function Resultado(p: Props) {
  const r = p.respuesta;
  if (!r || !p.form) return null;
  const enviado = r.decision === "aprobar" || (r.decision === "desafiar" && p.huella === "confirmada");
  const titulo = enviado
    ? "Listo, enviado"
    : r.decision === "retener"
      ? "Detuvimos tu operación"
      : p.huella === "no_fui_yo"
        ? "Cancelamos la operación"
        : "No pudimos enviar";
  const icono = enviado ? <Check aria-hidden /> : r.decision === "retener" ? <Clock aria-hidden /> : <X aria-hidden />;
  return (
    <>
      <Cabeza titulo="" />
      <div className="app-cuerpo app-resultado" role="status">
        <span className={`app-icono ${enviado ? "ok" : r.decision === "retener" ? "espera" : "no"}`}>{icono}</span>
        <h2>{titulo}</h2>
        <p className="num app-monto-res">
          {pesos(p.form.monto)} <span className="muted">a</span> <span className="id">{p.form.destino}</span>
        </p>
        {p.huella === "no_fui_yo" ? (
          <p>Tu dinero sigue en tu cuenta. Si no fuiste tú, cambia tu clave ahora. Yuma Pay nunca te pedirá claves ni códigos por llamada o mensaje.</p>
        ) : enviado && r.decision === "desafiar" ? (
          <p>Confirmaste con tu huella. Tu operación fue aprobada.</p>
        ) : (
          <p>{r.mensaje_cliente}</p>
        )}
      </div>
      <div className="app-pie">
        <button type="button" className="btn primario ancho" onClick={() => p.irA("inicio")}>
          Volver al inicio
        </button>
        <button type="button" className="btn texto ancho" onClick={() => p.irA("movimientos")}>
          Ver movimientos
        </button>
      </div>
    </>
  );
}

function ListaMovimientos({ movimientos }: { movimientos: Movimiento[] }) {
  if (!movimientos.length) return <p className="vacio small">Todavía no hay movimientos en esta sesión.</p>;
  return (
    <ul className="app-movimientos">
      {movimientos.map((m) => (
        <li key={m.id}>
          <span className="dos-lineas">
            <span>{nombreOperacion(m.tipo)}</span>
            <span className="linea2">
              <span className="id">{m.destino}</span>, {m.fecha_hora.slice(11, 16)}
            </span>
          </span>
          <span className="app-mov-der">
            <strong className="num">{pesos(m.monto)}</strong>
            <span className={`pill ${PILL_ESTADO[m.estado]}`}>{NOMBRE_ESTADO[m.estado]}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}
