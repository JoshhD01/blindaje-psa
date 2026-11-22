// Cliente de /v1/admin. La identidad viaja en X-Admin hasta que se conecte Supabase (deuda crítica D2-01).
import { consulta, pedir } from "./api";

export interface RegistroAuditoria {
  id: number;
  quien: string;
  rol: string;
  accion: string;
  objeto: string;
  detalle: Record<string, unknown>;
  creado_en: number;
}

export interface ResumenAdmin {
  motor: { version_modelo: string; version_reglas: string; estado_vivo: string };
  auditoria_reciente: RegistroAuditoria[];
}

const post = (cuerpo: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(cuerpo) });

export const apiAdmin = {
  resumen: () => pedir<ResumenAdmin>("/v1/admin/resumen"),
  auditoria: (f: { quien?: string; accion?: string; objeto?: string; limite?: number } = {}) =>
    pedir<{ acciones: string[]; registros: RegistroAuditoria[] }>(`/v1/admin/auditoria${consulta(f)}`),
  post,
};
