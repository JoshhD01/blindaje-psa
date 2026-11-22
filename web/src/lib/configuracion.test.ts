import { describe, expect, it } from "vitest";
import type { Cambio, Config } from "./apiAdmin";
import { iguales, leerNumero, restante, textoNumero, todoEndurece, tonoMetrica, valorLegible } from "./configuracion";

const base: Config = { reglas: { salidas: ["pago_qr", "retiro_cajero"], sim_monto_min: 300000, reglas_inactivas: [] }, umbrales: { retener: 0.0176, desafiar: 0.0032 } };

const cambio = (endurece: boolean): Cambio => ({ campo: "retener", grupo: "umbrales", nombre: "Retener", regla: null, unidad: "probabilidad", antes: 0.5, despues: 0.4, endurece });

describe("configuración del motor", () => {
  it("compara sin importar el orden de las listas", () => {
    const otra: Config = { reglas: { reglas_inactivas: [], sim_monto_min: 300000, salidas: ["retiro_cajero", "pago_qr"] }, umbrales: { desafiar: 0.0032, retener: 0.0176 } };
    expect(iguales(base, otra)).toBe(true);
    expect(iguales(base, { ...otra, umbrales: { retener: 0.017, desafiar: 0.0032 } })).toBe(false);
  });

  it("muestra cada valor en su unidad", () => {
    expect(valorLegible(300000, "cop")).toBe("$ 300.000");
    expect(valorLegible(2880, "min")).toBe("2.880 min");
    expect(valorLegible(0.017588, "probabilidad")).toBe("0,0176");
    expect(valorLegible(false, "activa")).toBe("Apagada");
    expect(valorLegible(["pago_qr"], "lista", { pago_qr: "Pago QR" })).toBe("Pago QR");
    expect(valorLegible(null, "conteo")).toBe("sin umbral (no aplica)");
  });

  it("una campaña exige cambios y que todos endurezcan", () => {
    expect(todoEndurece([])).toBe(false);
    expect(todoEndurece([cambio(true), cambio(true)])).toBe(true);
    expect(todoEndurece([cambio(true), cambio(false)])).toBe(false);
  });

  it("cuenta el tiempo restante de una campaña", () => {
    expect(restante(1000 + 3 * 3600 + 12 * 60, 1000)).toBe("3 h 12 min");
    expect(restante(1000 + 600, 1000)).toBe("10 min");
    expect(restante(1000 + 3599.9 * 1, 1000)).toBe("1 h");
    expect(restante(900, 1000)).toBe("vencida");
  });

  it("tono de una métrica según hacia dónde es mejor", () => {
    expect(tonoMetrica(46, 40, true)).toBe("bueno");
    expect(tonoMetrica(99, 97, false)).toBe("malo");
    expect(tonoMetrica(5, 5, true)).toBe("neutro");
  });

  it("lee números con coma o punto y rechaza lo demás", () => {
    expect(leerNumero("0,015")).toBe(0.015);
    expect(leerNumero("0.015")).toBe(0.015);
    expect(leerNumero("300000")).toBe(300000);
    expect(leerNumero("")).toBeNull();
    expect(leerNumero("1.000.000")).toBeUndefined();
    expect(leerNumero("-3")).toBeUndefined();
    expect(textoNumero(0.017588002607226372)).toBe("0,017588");
    expect(textoNumero(null)).toBe("");
  });
});
