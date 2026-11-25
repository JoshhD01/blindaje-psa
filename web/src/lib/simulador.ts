// Lógica pura del simulador del cliente (sin React): reloj de la demo, armado de la operación, movimientos y saldo.
import type { Decision } from "./api";
import type { Antecedente, Perfil, TipoDestino, TipoOperacionApp, Transaccion } from "./apiDemo";

/** Señales que la app de un PSA conoce de la sesión y que el cliente no escribe. Las controla el panel de la demo. */
export interface Condiciones {
  sim: boolean;
  dispositivo: boolean;
  clave: boolean;
  ip: boolean;
}

export const SIN_CONDICIONES: Condiciones = { sim: false, dispositivo: false, clave: false, ip: false };

export const OPERACIONES_APP: { tipo: TipoOperacionApp; nombre: string; corto: string }[] = [
  { tipo: "transferencia_inmediata", nombre: "Transferir", corto: "Transferir" },
  { tipo: "pago_qr", nombre: "Pagar con QR", corto: "Pagar QR" },
  { tipo: "pago_servicios", nombre: "Pagar servicios", corto: "Servicios" },
  { tipo: "recarga_celular", nombre: "Recargar celular", corto: "Recargas" },
  { tipo: "compra_tarjeta_virtual", nombre: "Comprar con tarjeta virtual", corto: "Tarjeta virtual" },
];

export function nombreOperacion(tipo: string): string {
  return OPERACIONES_APP.find((o) => o.tipo === tipo)?.nombre ?? tipo;
}

const NOMBRE_DESTINO: Record<TipoDestino, string> = {
  cuenta_yuma: "Cuenta Yuma Pay",
  otra_entidad: "Cuenta de otra entidad",
  comercio: "Comercio",
  servicio: "Servicio",
  operador: "Operador celular",
};

export function nombreDestino(tipo: TipoDestino): string {
  return NOMBRE_DESTINO[tipo];
}

// ───────────── reloj ─────────────

/** "AAAA-MM-DD HH:MM:SS" en la hora local (la misma convención que los datos del caso). */
export function formatoFecha(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

/** Cuánto adelantar el reloj de la demo para caer en la próxima `hora` (siempre hacia adelante: el estado no admite
 *  operaciones del pasado). `minuto` fija los minutos de llegada. */
export function adelantoHasta(ahora: Date, hora: number, minuto = 0): number {
  const destino = new Date(ahora);
  destino.setHours(hora, minuto, 0, 0);
  if (destino.getTime() <= ahora.getTime()) destino.setDate(destino.getDate() + 1);
  return destino.getTime() - ahora.getTime();
}

export function esMadrugada(d: Date): boolean {
  return d.getHours() <= 4;
}

// ───────────── la operación ─────────────

export function tipoDestinoDe(tipo: TipoOperacionApp, destino: string): TipoDestino {
  if (tipo === "transferencia_inmediata") return /^C\d/.test(destino) ? "cuenta_yuma" : "otra_entidad";
  if (tipo === "pago_servicios") return "servicio";
  if (tipo === "recarga_celular") return "operador";
  return "comercio";
}

/** Cuenta destino escrita a mano: Yuma Pay (C + 5 dígitos) u otra entidad (EXT + 5 dígitos). */
export function cuentaValida(destino: string): boolean {
  return /^(C\d{5}|EXT\d{5})$/.test(destino.trim().toUpperCase());
}

/** Destino nuevo = el cliente nunca le había enviado (ni en su historial ni en esta sesión). */
export function esDestinoNuevo(perfil: Perfil, destino: string, enviadosEnSesion: Iterable<string>): boolean {
  const d = destino.trim().toUpperCase();
  if (perfil.conocidos.includes(d)) return false;
  for (const e of enviadosEnSesion) if (e === d) return false;
  return true;
}

export function dispositivoAlAzar(azar: () => number = Math.random): string {
  let s = "D";
  for (let i = 0; i < 7; i++) s += "0123456789ABCDEF"[Math.floor(azar() * 16)];
  return s;
}

export interface Formulario {
  tipo: TipoOperacionApp;
  destino: string;
  monto: number;
}

export interface Contexto {
  perfil: Perfil;
  saldo: number;
  condiciones: Condiciones;
  dispositivoNuevo: string;
  enviados: Iterable<string>;
  ahora: Date;
  id: string;
}

export function armarTransaccion(f: Formulario, c: Contexto): Transaccion {
  const destino = f.destino.trim().toUpperCase();
  return {
    id_transaccion: c.id,
    fecha_hora: formatoFecha(c.ahora),
    id_cliente: c.perfil.id_cliente,
    tipo_operacion: f.tipo,
    canal: "app",
    monto_cop: Math.round(f.monto),
    saldo_antes_cop: Math.round(c.saldo),
    id_destino: destino,
    tipo_destino: tipoDestinoDe(f.tipo, destino),
    destino_nuevo: esDestinoNuevo(c.perfil, destino, c.enviados) ? 1 : 0,
    id_dispositivo: c.condiciones.dispositivo ? c.dispositivoNuevo : c.perfil.dispositivo,
    dispositivo_nuevo: c.condiciones.dispositivo ? 1 : 0,
    cambio_clave_24h: c.condiciones.clave ? 1 : 0,
    cambio_sim_48h: c.condiciones.sim ? 1 : 0,
    departamento_ip: "",
    ip_departamento_distinto: c.condiciones.ip ? 1 : 0,
    antiguedad_cuenta_dias: c.perfil.antiguedad_cuenta_dias,
  };
}

/** Los eventos de sesión que explican cada condición prendida (sin ellos el estado contradiría a la operación). */
export function antecedentesDe(c: Condiciones, dispositivoNuevo: string, dispositivoHabitual: string): Antecedente[] {
  const out: Antecedente[] = [];
  if (c.sim) out.push({ tipo: "evento", hace_s: 3 * 3600, datos: { tipo_evento: "cambio_sim_detectado" } });
  if (c.clave) out.push({ tipo: "evento", hace_s: 2 * 3600, datos: { tipo_evento: "cambio_clave", id_dispositivo: c.dispositivo ? dispositivoNuevo : dispositivoHabitual } });
  if (c.dispositivo) out.push({ tipo: "evento", hace_s: 15 * 60, datos: { tipo_evento: "registro_dispositivo", id_dispositivo: dispositivoNuevo } });
  return out;
}

/** Texto corto de un antecedente para el panel ("Ingreso fallido, hace 12 min"). */
export function describirAntecedente(a: Antecedente): string {
  const hace = a.hace_s < 3600 ? `hace ${Math.max(1, Math.round(a.hace_s / 60))} min` : `hace ${Math.round((a.hace_s / 3600) * 10) / 10} h`.replace(".", ",");
  if (a.tipo === "operacion") return `${a.datos.id_cliente} le envía por primera vez, ${hace}`;
  return `${nombreEvento(String(a.datos.tipo_evento), String(a.datos.resultado ?? "exitoso"))}, ${hace}`;
}

export function nombreEvento(tipo: string, resultado = "exitoso"): string {
  if (tipo === "inicio_sesion") return resultado === "fallido" ? "Ingreso fallido" : "Ingreso exitoso";
  if (tipo === "cambio_sim_detectado") return "Cambio de SIM detectado";
  if (tipo === "cambio_clave") return "Cambio de clave";
  return "Registro de dispositivo nuevo";
}

// ───────────── movimientos y saldo ─────────────

export type EstadoMovimiento = "enviado" | "por_confirmar" | "en_revision" | "no_realizado";

export interface Movimiento {
  id: string;
  fecha_hora: string;
  id_cliente: string;
  tipo: TipoOperacionApp;
  destino: string;
  monto: number;
  decision: Decision;
  estado: EstadoMovimiento;
}

export function estadoInicial(d: Decision): EstadoMovimiento {
  if (d === "aprobar") return "enviado";
  if (d === "desafiar") return "por_confirmar";
  if (d === "retener") return "en_revision";
  return "no_realizado";
}

export const NOMBRE_ESTADO: Record<EstadoMovimiento, string> = {
  enviado: "Enviado",
  por_confirmar: "Por confirmar",
  en_revision: "En revisión",
  no_realizado: "No realizado",
};

/** El dinero solo sale con lo enviado: lo retenido sigue en la cuenta ("tu dinero sigue en tu cuenta"). */
export function saldoActual(perfil: Perfil, movimientos: Movimiento[]): number {
  const salio = movimientos.filter((m) => m.id_cliente === perfil.id_cliente && m.estado === "enviado").reduce((s, m) => s + m.monto, 0);
  return Math.max(0, perfil.saldo_cop - salio);
}

export function destinosEnviados(movimientos: Movimiento[], cliente: string): string[] {
  return movimientos.filter((m) => m.id_cliente === cliente && m.estado === "enviado").map((m) => m.destino);
}

/** Id único y reconocible en la bitácora: SIM-<segundos>-<4 caracteres al azar>. */
export function idSimulador(ms: number, azar: () => number = Math.random): string {
  const sufijo = Math.floor(azar() * 36 ** 4).toString(36).toUpperCase().padStart(4, "0");
  return `SIM-${Math.floor(ms / 1000)}-${sufijo}`;
}

const CLAVE = "blindaje.simulador.movimientos";

export function leerMovimientos(): Movimiento[] {
  try {
    const v = JSON.parse(localStorage.getItem(CLAVE) ?? "[]");
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}

export function guardarMovimientos(m: Movimiento[]): void {
  try {
    localStorage.setItem(CLAVE, JSON.stringify(m.slice(0, 60)));
  } catch {
    /* sin almacenamiento: los movimientos duran lo que la pestaña */
  }
}
