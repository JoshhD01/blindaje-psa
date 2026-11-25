// Cliente del simulador del cliente (/app/cliente). /v1/demo/* solo existe con BLINDAJE_DEMO=1 (si no, 404).
// La operación del cliente va a POST /v1/demo/calificar, que llama a la misma calificación que /v1/score (el
// navegador no puede guardar la credencial de servicio): el simulador no tiene atajos para decidir.
import { pedir, type Decision } from "./api";

export type TipoOperacionApp = "transferencia_inmediata" | "pago_qr" | "pago_servicios" | "recarga_celular" | "compra_tarjeta_virtual";
export type TipoDestino = "cuenta_yuma" | "otra_entidad" | "comercio" | "servicio" | "operador";
export type Modalidad =
  | "sim_swap"
  | "clave_destino_nuevo"
  | "dispositivo_destino_nuevos"
  | "intentos_fallidos"
  | "red_mula"
  | "destino_reportado"
  | "monto_atipico"
  | "sorprendeme";

export interface Contacto {
  id_destino: string;
  tipo_destino: TipoDestino;
}

export interface Perfil {
  id_cliente: string;
  saldo_cop: number;
  antiguedad_cuenta_dias: number;
  dispositivo: string;
  contactos: Contacto[];
  conocidos: string[];
  n_operaciones: number;
}

export interface Catalogo {
  servicios: string[];
  operadores: string[];
  comercios: string[];
  operaciones: Record<TipoOperacionApp, TipoDestino[]>;
}

export interface Antecedente {
  tipo: "evento" | "operacion";
  hace_s: number;
  datos: Record<string, string | number>;
}

export interface BorradorEscenario {
  tipo_operacion: TipoOperacionApp;
  tipo_destino: TipoDestino;
  id_destino: string;
  destino_nuevo: 0 | 1;
  monto_cop: number;
  id_dispositivo: string;
  dispositivo_nuevo: 0 | 1;
  cambio_clave_24h: 0 | 1;
  cambio_sim_48h: 0 | 1;
  ip_departamento_distinto: 0 | 1;
  madrugada: boolean;
}

export interface Escenario {
  modalidad: Exclude<Modalidad, "sorprendeme">;
  descripcion: string;
  regla_objetivo: string | null;
  esperado: Decision[] | null;
  nota: string | null;
  perfil: Perfil;
  borrador: BorradorEscenario;
  antecedentes: Antecedente[];
}

export interface Sembrado {
  tipo: "evento" | "operacion";
  fecha_hora: string;
  detalle: string;
  resultado?: string;
  destino?: string;
  monto_cop?: number;
}

/** Operación tal como la recibe POST /v1/score (esquema Transaccion). */
export interface Transaccion {
  id_transaccion: string;
  fecha_hora: string;
  id_cliente: string;
  tipo_operacion: TipoOperacionApp;
  canal: "app";
  monto_cop: number;
  saldo_antes_cop: number;
  id_destino: string;
  tipo_destino: TipoDestino;
  destino_nuevo: 0 | 1;
  id_dispositivo: string;
  dispositivo_nuevo: 0 | 1;
  cambio_clave_24h: 0 | 1;
  cambio_sim_48h: 0 | 1;
  departamento_ip: "";
  ip_departamento_distinto: 0 | 1;
  antiguedad_cuenta_dias: number;
}

/** Respuesta de POST /v1/score. Al cliente solo se le muestra mensaje_cliente. */
export interface Respuesta {
  id_transaccion: string;
  decision: Decision;
  puntaje: number;
  nivel_modelo: string;
  razones: string[];
  reglas_activadas: string[];
  mensaje_cliente: string;
  version_modelo: string;
  version_reglas: string;
  reglas_ok: boolean;
  latencia_ms: number;
}

const json = (cuerpo: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(cuerpo) });

export const demo = {
  salud: () => pedir<{ activo: boolean; estado: string; modelo: string; reglas: string }>("/v1/demo/salud"),
  clientes: (texto: string) =>
    pedir<{ clientes: { id_cliente: string; saldo_cop: number; n_operaciones: number }[] }>(`/v1/demo/clientes?texto=${encodeURIComponent(texto)}&limite=8`),
  perfil: (id: string) => pedir<Perfil>(`/v1/demo/clientes/${encodeURIComponent(id)}`),
  azar: () => pedir<Perfil>("/v1/demo/clientes/azar"),
  catalogo: () => pedir<Catalogo>("/v1/demo/catalogo"),
  escenario: (modalidad: Modalidad) => pedir<Escenario>("/v1/demo/escenario", json({ modalidad })),
  sembrar: (id_cliente: string, ahora: string, antecedentes: Antecedente[]) =>
    pedir<{ sembrados: number; antecedentes: Sembrado[] }>("/v1/demo/sembrar", json({ id_cliente, ahora, antecedentes })),
  reiniciar: () => pedir<{ recargado: boolean; nota: string | null }>("/v1/demo/reiniciar", json({})),
  calificar: (t: Transaccion) => pedir<Respuesta>("/v1/demo/calificar", json(t)),
};
