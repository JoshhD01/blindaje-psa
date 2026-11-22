import type { Periodo, PeriodoId } from "./api";
import { conSigno, miles } from "./formato";

export const PERIODOS: { id: PeriodoId; corto: string }[] = [
  { id: "hoy", corto: "Hoy" },
  { id: "semana", corto: "Semana" },
  { id: "mes", corto: "Mes" },
  { id: "todo", corto: "Todo el registro" },
];

export function esPeriodo(v: string | null): v is PeriodoId {
  return v === "hoy" || v === "semana" || v === "mes" || v === "todo";
}

const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

function partes(iso: string): [number, number, number] {
  const [a, m, d] = iso.slice(0, 10).split("-").map(Number);
  return [a, m, d];
}

/** Rango legible de un periodo [desde, hasta): "31 oct 2026" · "25 al 31 oct 2026" · "2 oct al 31 oct 2026". */
export function rangoTexto(desde: string, hasta: string): string {
  const fin = new Date(`${hasta.slice(0, 10)}T00:00:00`);
  fin.setDate(fin.getDate() - 1);
  const [a1, m1, d1] = partes(desde);
  const [a2, m2, d2] = [fin.getFullYear(), fin.getMonth() + 1, fin.getDate()];
  if (a1 === a2 && m1 === m2 && d1 === d2) return `${d1} ${MESES[m1 - 1]} ${a1}`;
  if (a1 === a2 && m1 === m2) return `${d1} al ${d2} ${MESES[m2 - 1]} ${a2}`;
  if (a1 === a2) return `${d1} ${MESES[m1 - 1]} al ${d2} ${MESES[m2 - 1]} ${a2}`;
  return `${d1} ${MESES[m1 - 1]} ${a1} al ${d2} ${MESES[m2 - 1]} ${a2}`;
}

export type Sentido = "bajo-es-mejor" | "alto-es-mejor" | "neutro";
export type Tono = "bueno" | "malo" | "neutro";

/** Base de comparación en pocas palabras, para que el cambio quepa en una línea. */
export const BASE_CORTA: Record<PeriodoId, string | null> = { hoy: "ayer", semana: "7 días previos", mes: "30 días previos", todo: null };

/** Cambio frente al periodo anterior, con el color que dice si es bueno o malo (no si sube o baja). */
export function cambio(
  actual: number | null | undefined,
  anterior: number | null | undefined,
  sentido: Sentido,
  base: string,
  formato: (n: number) => string = miles,
): { texto: string; tono: Tono } | null {
  if (actual == null || anterior == null) return null;
  const d = actual - anterior;
  if (d === 0) return { texto: `igual que ${base}`, tono: "neutro" };
  if (anterior === 0) return { texto: `${conSigno(d, formato)} (${base}: 0)`, tono: sentido === "neutro" ? "neutro" : tonoDe(d, sentido) };
  return { texto: `${conSigno(d, formato)} vs ${base}`, tono: tonoDe(d, sentido) };
}

function tonoDe(d: number, sentido: Sentido): Tono {
  if (sentido === "neutro") return "neutro";
  const mejora = sentido === "bajo-es-mejor" ? d < 0 : d > 0;
  return mejora ? "bueno" : "malo";
}

/** Cómo se nombra el periodo en una frase: "hoy", "los últimos 7 días"… */
export function enFrase(p: Periodo): string {
  return { hoy: "hoy", semana: "en los últimos 7 días", mes: "en los últimos 30 días", todo: "en todo el registro" }[p.id];
}
