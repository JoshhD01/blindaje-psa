import { describe, expect, it } from "vitest";
import { cambio, esPeriodo, rangoTexto } from "./periodo";

describe("rango de fechas", () => {
  it("un día, una semana dentro del mes y un rango que cruza meses", () => {
    expect(rangoTexto("2026-10-31", "2026-11-01")).toBe("31 oct 2026");
    expect(rangoTexto("2026-10-25", "2026-11-01")).toBe("25 al 31 oct 2026");
    expect(rangoTexto("2026-10-02", "2026-11-01")).toBe("2 al 31 oct 2026");
    expect(rangoTexto("2026-09-01", "2026-11-01")).toBe("1 sep al 31 oct 2026");
  });
});

describe("cambio frente al periodo anterior", () => {
  it("más detenidas es malo; menos es bueno", () => {
    expect(cambio(20, 9, "bajo-es-mejor", "ayer")).toEqual({ texto: "+11 frente a ayer", tono: "malo" });
    expect(cambio(91, 113, "bajo-es-mejor", "los 7 días anteriores")).toEqual({ texto: "−22 frente a los 7 días anteriores", tono: "bueno" });
  });

  it("sin cambio es neutro y sin periodo anterior no hay cambio", () => {
    expect(cambio(5, 5, "bajo-es-mejor", "ayer")).toEqual({ texto: "igual que ayer", tono: "neutro" });
    expect(cambio(5, null, "bajo-es-mejor", "ayer")).toBeNull();
  });

  it("desde cero dice de dónde viene en vez de un porcentaje infinito", () => {
    expect(cambio(4, 0, "bajo-es-mejor", "ayer")).toEqual({ texto: "+4 (ayer: 0)", tono: "malo" });
  });

  it("un volumen neutro no se colorea", () => {
    expect(cambio(1000, 900, "neutro", "ayer")?.tono).toBe("neutro");
  });

  it("solo acepta los cuatro periodos", () => {
    expect(esPeriodo("semana")).toBe(true);
    expect(esPeriodo("anio")).toBe(false);
    expect(esPeriodo(null)).toBe(false);
  });
});
