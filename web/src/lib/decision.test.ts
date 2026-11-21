import { describe, expect, it } from "vitest";
import { entraALista, estadoDecision } from "./decision";

const base = { analista: "ana.gomez", etiqueta: null, bloquear: false, confirmo: false } as const;

describe("panel de decisión del analista", () => {
  it("sin analista no se puede guardar", () => {
    const e = estadoDecision({ ...base, analista: "  ", etiqueta: "legitima" });
    expect(e.puede).toBe(false);
    expect(e.motivo).toMatch(/usuario/);
  });

  it("hay que elegir legítima o fraude", () => {
    expect(estadoDecision(base).puede).toBe(false);
  });

  it("liberar una legítima", () => {
    expect(estadoDecision({ ...base, etiqueta: "legitima" })).toEqual({ puede: true, motivo: null, boton: "Liberar la operación" });
  });

  it("el bloqueo exige la confirmación del analista", () => {
    const sin = estadoDecision({ ...base, etiqueta: "fraude_confirmado", bloquear: true });
    expect(sin.puede).toBe(false);
    expect(sin.boton).toBe("Confirmar fraude y bloquear cuenta");
    expect(estadoDecision({ ...base, etiqueta: "fraude_confirmado", bloquear: true, confirmo: true }).puede).toBe(true);
  });

  it("nunca se bloquea una cuenta legítima", () => {
    expect(estadoDecision({ ...base, etiqueta: "legitima", bloquear: true, confirmo: true }).puede).toBe(false);
  });

  it("solo cuentas y comercios entran a la lista restrictiva", () => {
    expect(entraALista("EXT99413")).toBe(true);
    expect(entraALista("C04186")).toBe(true);
    expect(entraALista("COM0670")).toBe(true);
    expect(entraALista("CAJ032")).toBe(false);
    expect(entraALista("CORPRUEBA")).toBe(false);
    expect(entraALista("SRV23")).toBe(false);
  });
});
