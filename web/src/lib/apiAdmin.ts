// Cliente de /v1/admin. La identidad viaja en X-Admin hasta que se conecte Supabase (deuda crítica D2-01).
import { consulta, pedir, type CasoDetalle, type CasoResumen, type Decision, type Etiqueta, type Evaluacion } from "./api";

export interface RegistroAuditoria {
  id: number;
  quien: string;
  rol: string;
  accion: string;
  objeto: string;
  detalle: Record<string, unknown>;
  creado_en: number;
}

// ───────────── configuración: reglas y umbrales ─────────────

export type ValorRegla = number | string[] | null | undefined;
export interface Config {
  reglas: Record<string, ValorRegla> & { reglas_inactivas?: string[] };
  umbrales: { retener: number; desafiar: number };
}

export interface Version {
  id: number;
  version: string;
  origen: "base" | "admin" | "campana";
  version_modelo: string;
  base_id: number | null;
  creado_por: string;
  aprobado_por: string | null;
  solicitud_id: number | null;
  motivo: string | null;
  creado_en: number;
  vence_en: number | null;
  activa: boolean;
  terminada_en: number | null;
  terminada_por: string | null;
  revisada_por: string | null;
  revisada_en: number | null;
  nota_revision: string | null;
}

export interface Campana {
  id: number;
  version: string;
  creado_por: string;
  creado_en: number;
  vence_en: number;
  motivo: string;
  terminada_en: number | null;
  terminada_por: string | null;
  revisada_por: string | null;
  revisada_en: number | null;
  nota_revision: string | null;
  base_id: number;
}

export interface Cambio {
  campo: string;
  grupo: "reglas" | "umbrales";
  nombre: string;
  regla: string | null;
  unidad: "cop" | "min" | "conteo" | "lista" | "activa" | "probabilidad";
  antes: number | boolean | string[] | null;
  despues: number | boolean | string[] | null;
  endurece: boolean;
}

export interface Metricas {
  operaciones: number;
  fraudes: number;
  decisiones: Record<string, number>;
  falsos_positivos_pct: number;
  fraude_detectado_pct: number;
  monto_protegido_pct: number;
  alertas_a_analista: number;
  alertas_por_dia: number;
  legitimas_desafiadas_pct: number;
  sin_friccion_pct: number;
  por_regla: Record<string, { disparos: number; fraudes: number }>;
  dias: number;
}

export interface MetaParametro {
  nombre: string;
  regla: string;
  unidad: "cop" | "min" | "conteo";
  endurece: "bajar" | "subir";
  opcional?: boolean;
}

export interface ReglaAdmin {
  id: string;
  texto: string;
  accion: string | null;
  precision_validacion: number | null;
  activa: boolean;
  parametros: string[];
}

export interface VistaConfig {
  activa: Version & { config: Config };
  campana: Campana | null;
  historial: Version[];
  reglas: ReglaAdmin[];
  parametros: Record<string, MetaParametro>;
  conjuntos: Record<string, { nombre: string; opciones: string[]; regla?: string }>;
  umbrales: Record<"retener" | "desafiar", { nombre: string }>;
  campana_max_horas: number;
  simulacion_disponible: boolean;
  simulacion_actual: Metricas | null;
}

export interface Simulacion {
  actual: Metricas | null;
  propuesta: Metricas | null;
  cambios: Cambio[];
  nota: string | null;
  ventana: string;
}

export interface Solicitud {
  id: number;
  tipo: "config" | "quitar_lista";
  objeto: string;
  propuesta: Config & { destino?: string };
  simulacion: Metricas | null;
  base_id: number | null;
  justificacion: string;
  propuesto_por: string;
  estado: "pendiente" | "aprobada" | "rechazada";
  resuelto_por: string | null;
  resuelto_en: number | null;
  comentario: string | null;
  creado_en: number;
  cambios?: Cambio[];
  vigente?: boolean;
}

export interface ResumenAdmin {
  motor: { version_modelo: string; version_reglas: string; estado_vivo: string };
  solicitudes_pendientes: Solicitud[];
  campana: Campana | null;
  campanas_sin_revisar: Campana[];
  auditoria_reciente: RegistroAuditoria[];
}

const post = (cuerpo: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(cuerpo) });

export const apiAdmin = {
  resumen: () => pedir<ResumenAdmin>("/v1/admin/resumen"),
  auditoria: (f: { quien?: string; accion?: string; objeto?: string; limite?: number } = {}) =>
    pedir<{ acciones: string[]; registros: RegistroAuditoria[] }>(`/v1/admin/auditoria${consulta(f)}`),

  config: () => pedir<VistaConfig>("/v1/admin/config"),
  simular: (c: Config) => pedir<Simulacion>("/v1/admin/config/simular", post(c)),
  solicitudes: (f: { estado?: string; tipo?: string } = {}) => pedir<{ solicitudes: Solicitud[] }>(`/v1/admin/solicitudes${consulta(f)}`),
  proponer: (propuesta: Config, justificacion: string) => pedir<Solicitud>("/v1/admin/solicitudes", post({ tipo: "config", propuesta, justificacion })),
  aprobar: (id: number, comentario: string) => pedir<{ id: number; version?: string; aviso_disco?: string | null }>(`/v1/admin/solicitudes/${id}/aprobar`, post({ comentario })),
  rechazar: (id: number, comentario: string) => pedir<{ id: number }>(`/v1/admin/solicitudes/${id}/rechazar`, post({ comentario })),
  iniciarCampana: (propuesta: Config, horas: number, motivo: string) => pedir<{ campana: Campana }>("/v1/admin/campana", post({ propuesta, horas, motivo })),
  terminarCampana: () => pedir<{ terminada: string; activa: string }>("/v1/admin/campana", { method: "DELETE" }),
  revisarCampana: (id: number, nota: string) => pedir<{ id: number }>(`/v1/admin/campana/${id}/revisada`, post({ nota })),
};

// ───────────── lista restrictiva ─────────────

export interface EntradaLista {
  destino: string;
  origen: "caso" | "api" | "manual" | "historial";
  agregado_por: string | null;
  creado_en: number | null;
  id_transaccion: string | null;
  motivo: string | null;
  reportes: number;
  vence_en: number | null;
  en_estado: boolean;
  retiro_pendiente: number | null;
}

export interface Retirado {
  id: number;
  destino: string;
  origen: string;
  agregado_por: string | null;
  creado_en: number;
  quitado_en: number;
  quitado_por: string;
  motivo_retiro: string | null;
}

export const apiLista = {
  ver: () =>
    pedir<{ vigentes: EntradaLista[]; retirados: Retirado[]; total: number; en_estado: number; sin_aplicar: string[] }>("/v1/admin/lista"),
  /** Tras recargar el snapshot (modo pruebas), vuelve a poner en el motor lo que el registro tiene vigente (D2-04). */
  reaplicar: () => pedir<{ reaplicados: string[] }>("/v1/admin/lista/reaplicar", { method: "POST" }),
  agregar: (destino: string, motivo: string, vence_dias: number | null) =>
    pedir<{ id: number; destino: string }>("/v1/admin/lista", { method: "POST", body: JSON.stringify({ destino, motivo, vence_dias }) }),
  proponerQuitar: (destino: string, justificacion: string) =>
    pedir<Solicitud>("/v1/admin/lista/quitar", { method: "POST", body: JSON.stringify({ destino, justificacion }) }),
};

// ───────────── equipo y bloqueos ─────────────

export interface MetricaAnalista {
  analista: string;
  revisados: number;
  fraude_confirmado: number;
  legitima: number;
  bloqueos: number;
  mediana_min: number | null;
  ultima: number | null;
  asignados_pendientes: number;
}

export interface Equipo {
  analistas: MetricaAnalista[];
  pendientes: { total: number; sin_asignar: number; por_antiguedad: { tramo: string; casos: number }[]; por_hora: number[]; sin_tiempo: number };
  cola: CasoResumen[];
}

export interface Devolucion {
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
  nota_bloqueo: string | null;
  id_cliente: string;
  id_destino: string;
  monto_cop: number;
  fecha_hora: string;
  tipo_operacion: string;
}

export interface Bloqueo {
  id_transaccion: string;
  analista: string;
  nota: string | null;
  creado_en: number;
  id_cliente: string;
  id_destino: string;
  monto_cop: number;
  fecha_hora: string;
  operacion: string;
  devolucion: Devolucion | null;
}

export const apiEquipo = {
  ver: (incluirPruebas: boolean) => pedir<Equipo>(`/v1/admin/equipo${consulta({ incluir_pruebas: incluirPruebas || undefined })}`),
  asignar: (ids: string[], analista: string) =>
    pedir<{ asignados: string[]; omitidos: string[] }>("/v1/admin/asignaciones", { method: "POST", body: JSON.stringify({ ids, analista }) }),
  desasignar: (id: string) => pedir<{ desasignado: string }>(`/v1/admin/asignaciones/${encodeURIComponent(id)}`, { method: "DELETE" }),
  bloqueos: (incluirPruebas: boolean) => pedir<{ vigentes: Bloqueo[]; devoluciones: Devolucion[] }>(`/v1/admin/bloqueos${consulta({ incluir_pruebas: incluirPruebas || undefined })}`),
  devolver: (id: string, comentario: string) =>
    pedir<{ id_transaccion: string }>(`/v1/admin/bloqueos/${encodeURIComponent(id)}/devolver`, { method: "POST", body: JSON.stringify({ comentario }) }),
};

// ───────────── modelo y operación ─────────────

export interface IndicadoresPrueba {
  falsos_positivos_pct: number;
  fraude_detectado_pct: number;
  monto_fraude_protegido_pct: number;
  marcadas?: number;
  operaciones?: number;
}

export interface GrupoEquidad {
  grupo: string;
  legitimas?: number;
  legitimos_retenidos_pct: number;
  legitimos_desafiados_pct?: number;
  ratio_vs_general?: number;
  p_valor?: number;
}

export interface VistaModelo {
  version_modelo: string;
  ventanas: Record<string, string>;
  puerta_de_calidad: Record<string, boolean>;
  evaluacion: Evaluacion | null;
  prueba: { motor_actual: IndicadoresPrueba; blindaje: IndicadoresPrueba; solo_retener: { alertas_a_analista: number }; friccion: Record<string, number>; pr_auc: number | null; decisiones: Record<string, number> };
  validacion: { blindaje: IndicadoresPrueba; solo_retener: { alertas_a_analista: number }; pr_auc: number | null };
  por_modalidad: { modalidad: string; motor_actual_pct: number | null; blindaje_pct: number }[];
  equidad: { criterio: string | null; tasa_general_legitimos_retenidos_pct: number | null; dimensiones: { dimension: string; grupos: GrupoEquidad[]; marcados: string[] }[] };
  importancia: { variable: string; nombre: string; ganancia: number }[];
  precision_reglas: { id: string; nombre: string; disparos: number; fraudes: number; precision_suavizada: number }[];
  excluidas: string[];
  arboles: number | null;
  huella: string | null;
}

export interface VistaOperacion {
  adaptadores: { estado_vivo: string; reglas: string; bitacora: string; workers_validos: boolean };
  versiones: { modelo: string; reglas: string; activa_en_base: string | null; opa: string | null };
  bitacora_descartadas: number;
  aviso_disco: string | null;
  ventana: string;
  decisiones: number;
  por_decision: Record<string, number>;
  latencia_ms: { p50: number; p95: number; p99: number; max: number } | null;
  pico_por_segundo: number;
  sin_reglas_pct: number;
  serie: { hora: number; decisiones: number; latencia_p99_ms: number }[];
  metas: { latencia_ms: number; tps: number };
  grafana: string;
  sincronizacion_s: number;
}

export const apiMotor = {
  modelo: () => pedir<VistaModelo>("/v1/admin/modelo"),
  operacion: () => pedir<VistaOperacion>("/v1/admin/operacion"),
};

// ───────────── cumplimiento ─────────────

export interface DecisionBitacora {
  id_transaccion: string;
  fecha_hora: string;
  id_cliente: string;
  id_destino: string;
  operacion: string;
  monto_cop: number;
  decision: Decision;
  razones: string[];
  reglas: string[];
  version_modelo: string;
  version_reglas: string;
  etiqueta: Etiqueta | null;
  analista: string | null;
  bloqueo_cuenta: boolean;
}

export interface Expediente extends CasoDetalle {
  destino_en_lista: boolean | null;
  lista: { id: number; destino: string; origen: string; agregado_por: string | null; motivo: string | null; creado_en: number; quitado_en: number | null; quitado_por: string | null }[];
  auditoria: RegistroAuditoria[];
  generado_por: string;
  generado_en: number;
}

export interface SolicitudHabeas {
  id: number;
  id_cliente: string;
  tipo: "consulta" | "supresion";
  recibida_en: string;
  respuesta: string;
  registrada_por: string;
  creado_en: number;
}

export interface ReporteHabeas {
  id_cliente: string;
  operaciones: DecisionBitacora[];
  resumen: { operaciones: number; detenidas: number; desafiadas: number; revisadas: number; bloqueos: number; como_destino: number; en_lista_restrictiva: boolean | null };
  solicitudes: SolicitudHabeas[];
  finalidad: string;
  generado_por: string;
  generado_en: number;
}

export const apiCumplimiento = {
  buscar: (texto: string) => pedir<{ texto: string; total: number; decisiones: DecisionBitacora[] }>(`/v1/admin/buscar${consulta({ texto })}`),
  expediente: (id: string) => pedir<Expediente>(`/v1/admin/expediente/${encodeURIComponent(id)}`),
  habeas: (cliente: string) => pedir<ReporteHabeas>(`/v1/admin/habeas/${encodeURIComponent(cliente)}`),
  solicitudesHabeas: () => pedir<{ solicitudes: SolicitudHabeas[] }>("/v1/admin/habeas"),
  registrarHabeas: (id_cliente: string, tipo: "consulta" | "supresion", recibida_en: string, respuesta: string) =>
    pedir<{ id: number; respuesta: string }>("/v1/admin/habeas", { method: "POST", body: JSON.stringify({ id_cliente, tipo, recibida_en, respuesta: respuesta || null }) }),
};
