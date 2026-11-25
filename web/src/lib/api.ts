// Cliente de /v1/analista (el de /v1/admin está en apiAdmin.ts). La identidad viaja en X-Analista o X-Admin hasta que se conecte Supabase (deuda crítica D2-01).

export type Decision = "aprobar" | "desafiar" | "retener" | "rechazar";
export type Etiqueta = "legitima" | "fraude_confirmado";

export interface CasoResumen {
  id_transaccion: string;
  fecha_hora: string;
  id_cliente: string;
  id_destino: string;
  tipo_operacion: string;
  operacion: string;
  monto_cop: number;
  decision: Decision;
  nivel_modelo: Decision | null;
  puntaje: number;
  riesgo: number;
  prioridad: number;
  origen: string;
  razones: string[];
  reglas: string[];
  asignado_a?: string | null;
  /** La hizo el simulador del cliente (/app/cliente, id SIM-*) */
  simulador?: boolean;
}

export type PeriodoId = "hoy" | "semana" | "mes" | "todo";

export interface Periodo {
  id: PeriodoId;
  nombre: string;
  desde: string;
  hasta: string;
  referencia: string;
  granularidad: "hora" | "dia";
  anterior: { desde: string; hasta: string; nombre: string } | null;
}

export interface Tramo {
  clave: string;
  aprobar: number;
  desafiar: number;
  retener: number;
  rechazar: number;
  total: number;
  latencia_p99_ms: number | null;
}

export interface Motor {
  decisiones: Record<Decision, number>;
  total: number;
  detenidas: number;
  monto_detenido_cop: number;
  latencia_p50_ms: number | null;
  latencia_p99_ms: number | null;
  sin_motor_de_reglas: number;
  desde: string | null;
  hasta: string | null;
}

export interface Comportamiento {
  por_tipo: { tipo: string; operacion: string; detenidas: number; monto_cop: number; anterior: number | null }[];
  por_hora: number[];
  razones: { razon: string; casos: number; anterior: number | null }[];
}

export interface ConteoRevisiones {
  fraude_confirmado: number;
  legitima: number;
  bloqueos: number;
}

export interface Evaluacion {
  ventana: string;
  medido_por: string;
  motor_actual: { falsos_positivos_pct: number; fraude_detectado_pct: number; monto_protegido_pct: number; alertas: number; operaciones: number };
  blindaje: { falsos_positivos_pct: number; fraude_detectado_pct: number; monto_protegido_pct: number; alertas: number; operaciones: number; fraudes: number; latencia_p99_ms: number | null };
  por_modalidad: { modalidad: string; motor_actual_pct: number | null; blindaje_pct: number }[];
  friccion: { operaciones_sin_friccion_pct: number; legitimas_desafiadas_pct?: number; legitimas_retenidas_pct?: number };
  modelo: string;
}

export interface Resumen {
  cola: {
    pendientes: number;
    retener: number;
    rechazar: number;
    monto_cop: number;
    monto_en_riesgo_cop: number;
    por_origen: Record<string, number>;
    razones_frecuentes: { razon: string; casos: number }[];
    primeros: CasoResumen[];
  };
  revisiones: ConteoRevisiones;
  revisiones_periodo: { actual: ConteoRevisiones; anterior: ConteoRevisiones | null } | null;
  periodo: Periodo | null;
  motor: Motor;
  motor_anterior: Motor | null;
  serie: Tramo[];
  comportamiento: Comportamiento | null;
  evaluacion: Evaluacion | null;
}

export interface Cola {
  total: number;
  conteos: { todos: number; retener: number; rechazar: number };
  origenes: string[];
  tipos: string[];
  casos: CasoResumen[];
  asignados_a_mi: number;
  bloqueos_devueltos: BloqueoDevuelto[];
}

/** Un bloqueo de cuenta que la administración devolvió a revisión (lo resuelve otro analista). */
export interface BloqueoDevuelto {
  id: number;
  id_transaccion: string;
  admin: string;
  comentario: string;
  creado_en: number;
  resuelto_por: string | null;
  resuelto_en: number | null;
  resultado: "revertido" | "mantenido" | null;
  nota: string | null;
  analista_bloqueo: string;
  id_cliente: string;
  monto_cop: number;
}

export interface Revision {
  etiqueta: Etiqueta;
  analista: string;
  bloqueo_cuenta: boolean;
  nota: string | null;
  creado_en: number;
}

export interface CasoDetalle {
  id_transaccion: string;
  fecha_hora: string;
  id_cliente: string;
  id_destino: string;
  tipo_operacion: string;
  operacion: string;
  monto_cop: number;
  decision: Decision;
  nivel_modelo: Decision | null;
  puntaje: number;
  riesgo: number;
  origen: string | null;
  razones: string[];
  reglas: { id: string; texto: string; accion: string | null; precision_validacion: number | null }[];
  contribuciones: { variable: string; etiqueta: string; contribucion: number }[];
  variables: { variable: string; nombre: string; grupo: string; valor: string; crudo: number; contribucion: number }[];
  revisiones: Revision[];
  revisable: boolean;
  version_modelo: string;
  version_reglas: string;
  reglas_ok: boolean;
  latencia_ms: number;
  asignado_a: string | null;
  devoluciones: BloqueoDevuelto[];
  simulador?: boolean;
}

export interface Revisado {
  id_transaccion: string;
  etiqueta: Etiqueta;
  analista: string;
  bloqueo_cuenta: boolean;
  nota: string | null;
  creado_en: number;
  fecha_hora: string;
  id_cliente: string;
  id_destino: string;
  operacion: string;
  monto_cop: number;
  decision: Decision;
  simulador?: boolean;
}

export interface Glosario {
  decisiones: { id: Decision; nombre: string; descripcion: string }[];
  origenes: { id: string; descripcion: string }[];
  reglas: { id: string; texto: string; accion: string | null; precision_validacion: number | null }[];
  grupos: { grupo: string; variables: { variable: string; nombre: string }[] }[];
  operaciones: { id: string; nombre: string }[];
}

export interface FiltrosCola {
  decision?: string[];
  tipo?: string[];
  monto_min?: number;
  texto?: string;
  origen?: string;
  incluir_pruebas?: boolean;
  limite?: number;
  desde?: number;
  asignados?: boolean;
}

const CLAVE_ANALISTA = "blindaje.analista";

export function analistaActual(): string {
  try {
    return localStorage.getItem(CLAVE_ANALISTA) || "";
  } catch {
    return "";
  }
}

export function guardarAnalista(nombre: string): void {
  try {
    localStorage.setItem(CLAVE_ANALISTA, nombre.trim());
  } catch {
    /* sin almacenamiento: la identidad dura lo que la pestaña */
  }
}

const CLAVE_ADMIN = "blindaje.admin";

export function adminActual(): string {
  try {
    return localStorage.getItem(CLAVE_ADMIN) || "";
  } catch {
    return "";
  }
}

export function guardarAdmin(nombre: string): void {
  try {
    localStorage.setItem(CLAVE_ADMIN, nombre.trim());
  } catch {
    /* sin almacenamiento: la identidad dura lo que la pestaña */
  }
}

export class ErrorApi extends Error {
  constructor(public status: number, mensaje: string) {
    super(mensaje);
  }
}

/** Identidad de quien llama: el analista en /v1/analista, el administrador en /v1/admin (hasta D2-01). */
function identidad(ruta: string): Record<string, string> {
  return ruta.startsWith("/v1/admin") ? { "X-Admin": adminActual() } : { "X-Analista": analistaActual() };
}

export async function pedir<T>(ruta: string, init?: RequestInit): Promise<T> {
  const r = await fetch(ruta, {
    ...init,
    headers: { "Content-Type": "application/json", ...identidad(ruta), ...(init?.headers ?? {}) },
  });
  if (!r.ok) {
    let detalle = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      if (typeof j.detail === "string") detalle = j.detail;
    } catch {
      /* respuesta sin JSON */
    }
    throw new ErrorApi(r.status, detalle);
  }
  return r.json() as Promise<T>;
}

export function consulta(f: object): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(f)) {
    if (v == null || v === "" || (Array.isArray(v) && v.length === 0)) continue;
    if (Array.isArray(v)) v.forEach((x) => p.append(k, String(x)));
    else p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

export const api = {
  resumen: (incluirPruebas: boolean, periodo: PeriodoId = "todo", fresco = false) =>
    pedir<Resumen>(`/v1/analista/resumen?periodo=${periodo}${incluirPruebas ? "&incluir_pruebas=true" : ""}${fresco ? "&fresco=true" : ""}`),
  casos: (f: FiltrosCola) => pedir<Cola>(`/v1/analista/casos${consulta(f)}`),
  caso: (id: string) => pedir<CasoDetalle>(`/v1/analista/casos/${encodeURIComponent(id)}`),
  revisar: (id: string, cuerpo: { etiqueta: Etiqueta; bloquear_cuenta: boolean; confirmacion: boolean; nota: string }) =>
    pedir<{ id_transaccion: string; destino_en_lista: string | null; bloqueo_cuenta: boolean; id_cliente: string }>(
      `/v1/analista/casos/${encodeURIComponent(id)}/revision`,
      { method: "POST", body: JSON.stringify(cuerpo) },
    ),
  revisados: (incluirPruebas: boolean) =>
    pedir<{ total: number; revisados: Revisado[] }>(`/v1/analista/revisados${consulta({ incluir_pruebas: incluirPruebas })}`),
  glosario: () => pedir<Glosario>("/v1/analista/glosario"),
  resolverBloqueo: (id: string, accion: "revertir" | "mantener", nota: string) =>
    pedir<{ resultado: string }>(`/v1/analista/casos/${encodeURIComponent(id)}/bloqueo`, { method: "POST", body: JSON.stringify({ accion, nota }) }),
};
