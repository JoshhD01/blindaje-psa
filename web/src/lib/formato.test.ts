import { describe, expect, it } from "vitest";
import { conSigno, contar, diaCorto, fechaHora, miles, pesos, pesosCortos, porcentaje, probabilidad } from "./formato";

describe("formatos es-CO", () => {
  it("separa miles con punto y no deja decimales en pesos", () => {
    expect(miles(41575)).toBe("41.575");
    expect(pesos(2416000)).toBe("$ 2.416.000");
    expect(pesos(1899200.4)).toBe("$ 1.899.200");
  });

  it("abrevia montos grandes sin perder la coma decimal", () => {
    expect(pesosCortos(1_234_567)).toBe("$ 1,2 M");
    expect(pesosCortos(2_500_000_000)).toBe("$ 2,5 mil M");
    expect(pesosCortos(950_000)).toBe("$ 950.000");
  });

  it("porcentajes y probabilidades con coma", () => {
    expect(porcentaje(46.3)).toBe("46,3 %");
    expect(probabilidad(0.786)).toBe("78,6 %");
    expect(probabilidad(0.0286, 1)).toBe("2,9 %");
  });

  it("un valor que falta es una raya, un cero es un cero", () => {
    expect(miles(null)).toBe("sin dato");
    expect(porcentaje(undefined)).toBe("sin dato");
    expect(miles(0)).toBe("0");
  });

  it("signo con menos tipográfico", () => {
    expect(conSigno(5)).toBe("+5");
    expect(conSigno(-1200)).toBe("−1.200");
    expect(conSigno(0)).toBe("0");
  });

  it("fechas legibles", () => {
    expect(fechaHora("2026-09-03 20:08:11")).toBe("3 sep 2026, 20:08");
    expect(diaCorto("2026-10-31")).toBe("31 oct");
    expect(fechaHora(null)).toBe("sin dato");
  });

  it("plurales", () => {
    expect(contar(1, "caso")).toBe("1 caso");
    expect(contar(911, "caso")).toBe("911 casos");
    expect(contar(2, "regla")).toBe("2 reglas");
  });
});
