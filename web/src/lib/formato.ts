// Formatos es-CO: puntos de miles, coma decimal, pesos sin decimales, porcentajes con signo de % separado.
const LOCAL = "es-CO";
const MENOS = "−";
/** Lo que se muestra cuando falta un dato (nunca una raya). */
export const SIN_DATO = "sin dato";

const entero = new Intl.NumberFormat(LOCAL, { maximumFractionDigits: 0 });

export function miles(v: number | null | undefined): string {
  return v == null || Number.isNaN(v) ? SIN_DATO : entero.format(v);
}

export function pesos(v: number | null | undefined): string {
  return v == null || Number.isNaN(v) ? SIN_DATO : `$ ${entero.format(Math.round(v))}`;
}

/** Pesos abreviados para cifras grandes: 1.234.567 → "$ 1,2 M". */
export function pesosCortos(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return SIN_DATO;
  const a = Math.abs(v);
  if (a >= 1e9) return `$ ${decimal(v / 1e9, 1)} mil M`;
  if (a >= 1e6) return `$ ${decimal(v / 1e6, 1)} M`;
  return pesos(v);
}

export function decimal(v: number | null | undefined, digitos = 1): string {
  if (v == null || Number.isNaN(v)) return SIN_DATO;
  return new Intl.NumberFormat(LOCAL, { minimumFractionDigits: digitos, maximumFractionDigits: digitos }).format(v);
}

/** Un porcentaje que ya viene en 0–100. */
export function porcentaje(v: number | null | undefined, digitos = 1): string {
  return v == null || Number.isNaN(v) ? SIN_DATO : `${decimal(v, digitos)} %`;
}

/** Una probabilidad en 0–1 como porcentaje. */
export function probabilidad(p: number | null | undefined, digitos = 1): string {
  return p == null || Number.isNaN(p) ? SIN_DATO : porcentaje(p * 100, digitos);
}

export function conSigno(v: number, f: (n: number) => string = miles): string {
  return (v > 0 ? "+" : v < 0 ? MENOS : "") + f(Math.abs(v));
}

const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

/** "2026-09-03 20:08:11" → "3 sep 2026, 20:08". */
export function fechaHora(s: string | null | undefined): string {
  if (!s) return SIN_DATO;
  const [f, h = ""] = s.split(" ");
  const [a, m, d] = f.split("-").map(Number);
  return `${d} ${MESES[m - 1]} ${a}${h ? `, ${h.slice(0, 5)}` : ""}`;
}

/** "2026-09-03" → "3 sep". */
export function diaCorto(s: string): string {
  const [, m, d] = s.slice(0, 10).split("-").map(Number);
  return `${d} ${MESES[m - 1]}`;
}

/** Segundos epoch → "21 nov 2026, 10:42". */
export function marcaDeTiempo(seg: number | null | undefined): string {
  if (!seg) return SIN_DATO;
  const d = new Date(seg * 1000);
  return `${d.getDate()} ${MESES[d.getMonth()]} ${d.getFullYear()}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** Plural simple: (1, "caso") → "1 caso"; (3, "caso") → "3 casos". */
export function contar(n: number, singular: string, plural = `${singular}s`): string {
  return `${miles(n)} ${n === 1 ? singular : plural}`;
}
