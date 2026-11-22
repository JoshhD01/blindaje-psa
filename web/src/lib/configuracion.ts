// Ayudas puras para la pantalla de reglas y umbrales del administrador (probadas en configuracion.test.ts).
import type { Cambio, Config } from "./apiAdmin";
import { decimal, miles, pesos, SIN_DATO } from "./formato";

export const NOMBRE_OPERACION: Record<string, string> = {
  transferencia_inmediata: "Transferencia inmediata", pago_qr: "Pago QR", retiro_corresponsal: "Retiro en corresponsal",
  retiro_cajero: "Retiro en cajero", pago_servicios: "Pago de servicios", recarga_celular: "Recarga de celular",
  compra_tarjeta_virtual: "Compra con tarjeta virtual",
};

export const NOMBRE_DESTINO: Record<string, string> = {
  cuenta_yuma: "Cuenta Yuma", otra_entidad: "Otra entidad", comercio: "Comercio", corresponsal: "Corresponsal",
  cajero: "Cajero", servicio: "Servicio", operador: "Operador",
};

export const NOMBRE_REGLA: Record<string, string> = {
  LISTA_RESTRICTIVA: "Lista restrictiva", SIM_RECIENTE: "SIM reciente", DISPOSITIVO_Y_DESTINO_NUEVOS: "Dispositivo y destino nuevos",
  CLAVE_Y_DESTINO_NUEVO: "Clave y destino nuevo", INTENTOS_FALLIDOS: "Intentos fallidos", RED_MULA: "Red de mulas",
};

export function copiar(c: Config): Config {
  return JSON.parse(JSON.stringify(c)) as Config;
}

/** Igualdad de configuraciones sin importar el orden de las listas. */
export function iguales(a: Config, b: Config): boolean {
  const norm = (c: Config) =>
    JSON.stringify({
      reglas: Object.fromEntries(
        Object.entries(c.reglas)
          .filter(([, v]) => v !== undefined)
          .map(([k, v]) => [k, Array.isArray(v) ? [...v].sort() : v])
          .sort(([x], [y]) => String(x).localeCompare(String(y))),
      ),
      umbrales: { retener: c.umbrales.retener, desafiar: c.umbrales.desafiar },
    });
  return norm(a) === norm(b);
}

/** Valor de un parámetro en su unidad, para leer en una tabla. */
export function valorLegible(v: Cambio["antes"], unidad: Cambio["unidad"], nombres: Record<string, string> = {}): string {
  if (v == null) return "sin umbral (no aplica)";
  if (unidad === "activa") return v ? "Activa" : "Apagada";
  if (Array.isArray(v)) return v.length ? v.map((x) => nombres[x] ?? x).join(", ") : "ninguno";
  if (typeof v !== "number") return SIN_DATO;
  if (unidad === "cop") return pesos(v);
  if (unidad === "min") return `${miles(v)} min`;
  if (unidad === "probabilidad") return decimal(v, 4);
  return miles(v);
}

/** Una campaña solo puede endurecer: hay cambios y todos endurecen. */
export function todoEndurece(cambios: Cambio[]): boolean {
  return cambios.length > 0 && cambios.every((c) => c.endurece);
}

/** Tiempo que le queda a una campaña: "3 h 12 min", "12 min", "vencida". */
export function restante(venceEn: number, ahora: number = Date.now() / 1000): string {
  const s = Math.round(venceEn - ahora);
  if (s <= 0) return "vencida";
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  if (h === 0) return `${Math.max(1, m)} min`;
  if (m === 0) return `${h} h`;
  return m === 60 ? `${h + 1} h` : `${h} h ${m} min`;
}

/** Diferencia de una métrica de la simulación con el sentido en que es mejor (para el tono del cambio). */
export function tonoMetrica(antes: number, despues: number, mejorSiBaja: boolean): "bueno" | "malo" | "neutro" {
  if (Math.abs(despues - antes) < 1e-9) return "neutro";
  return (despues < antes) === mejorSiBaja ? "bueno" : "malo";
}

/** Texto de un campo numérico: coma decimal y hasta 6 cifras significativas (vacío si no hay valor). */
export function textoNumero(v: number | null | undefined): string {
  if (v == null) return "";
  return String(Number(v.toPrecision(6))).replace(".", ",");
}

/** Lee un número escrito con coma o punto. null = vacío; undefined = no es un número válido (≥ 0). */
export function leerNumero(texto: string): number | null | undefined {
  const t = texto.trim().replace(/\s/g, "");
  if (t === "") return null;
  if (!/^\d+([.,]\d*)?$/.test(t)) return undefined;
  return Number(t.replace(",", "."));
}
