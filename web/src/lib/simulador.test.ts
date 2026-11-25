import { describe, expect, it } from "vitest";
import type { Perfil } from "./apiDemo";
import {
  SIN_CONDICIONES,
  adelantoHasta,
  antecedentesDe,
  armarTransaccion,
  cuentaValida,
  describirAntecedente,
  esDestinoNuevo,
  estadoInicial,
  formatoFecha,
  idSimulador,
  saldoActual,
  tipoDestinoDe,
  type Movimiento,
} from "./simulador";

const PERFIL: Perfil = {
  id_cliente: "C00010",
  saldo_cop: 500_000,
  antiguedad_cuenta_dias: 900,
  dispositivo: "D1234567",
  contactos: [{ id_destino: "EXT11111", tipo_destino: "otra_entidad" }],
  conocidos: ["EXT11111", "SRV35"],
  n_operaciones: 20,
};

function mov(p: Partial<Movimiento>): Movimiento {
  return { id: "SIM-1", fecha_hora: "", id_cliente: "C00010", tipo: "transferencia_inmediata", destino: "EXT22222", monto: 100_000, decision: "aprobar", estado: "enviado", ...p };
}

describe("reloj de la demo", () => {
  it("formatea en hora local con el esquema de los datos", () => {
    expect(formatoFecha(new Date(2026, 10, 24, 9, 5, 7))).toBe("2026-11-24 09:05:07");
  });
  it("la madrugada siempre queda hacia adelante", () => {
    const tarde = new Date(2026, 10, 24, 15, 30, 0);
    const a = adelantoHasta(tarde, 3, 10);
    expect(a).toBeGreaterThan(0);
    expect(formatoFecha(new Date(tarde.getTime() + a))).toBe("2026-11-25 03:10:00");
    const temprano = new Date(2026, 10, 24, 1, 0, 0);
    expect(formatoFecha(new Date(temprano.getTime() + adelantoHasta(temprano, 3)))).toBe("2026-11-24 03:00:00");
    const justo = new Date(2026, 10, 24, 3, 0, 0);
    expect(adelantoHasta(justo, 3)).toBe(24 * 3600 * 1000);
  });
});

describe("la operación que llega al escudo", () => {
  it("deduce el tipo de destino y valida la cuenta escrita", () => {
    expect(tipoDestinoDe("transferencia_inmediata", "C01234")).toBe("cuenta_yuma");
    expect(tipoDestinoDe("transferencia_inmediata", "EXT01234")).toBe("otra_entidad");
    expect(tipoDestinoDe("pago_qr", "COM0001")).toBe("comercio");
    expect(tipoDestinoDe("recarga_celular", "OPE01")).toBe("operador");
    expect(cuentaValida(" ext12345 ")).toBe(true);
    expect(cuentaValida("CAJ032")).toBe(false);
    expect(cuentaValida("C123")).toBe(false);
  });
  it("destino nuevo: ni en el historial ni enviado en la sesión", () => {
    expect(esDestinoNuevo(PERFIL, "ext11111", [])).toBe(false);
    expect(esDestinoNuevo(PERFIL, "EXT99999", [])).toBe(true);
    expect(esDestinoNuevo(PERFIL, "EXT99999", ["EXT99999"])).toBe(false);
  });
  it("arma el contrato de /v1/score con las condiciones del panel", () => {
    const base = { perfil: PERFIL, saldo: 500_000, dispositivoNuevo: "DNUEVO01", enviados: [], ahora: new Date(2026, 10, 24, 10, 0, 0), id: "SIM-1-AAAA" };
    const normal = armarTransaccion({ tipo: "transferencia_inmediata", destino: "ext11111", monto: 50_000 }, { ...base, condiciones: SIN_CONDICIONES });
    expect(normal).toMatchObject({ id_destino: "EXT11111", tipo_destino: "otra_entidad", destino_nuevo: 0, id_dispositivo: "D1234567", dispositivo_nuevo: 0, canal: "app", departamento_ip: "", fecha_hora: "2026-11-24 10:00:00" });
    const raro = armarTransaccion({ tipo: "transferencia_inmediata", destino: "C05555", monto: 50_000 }, { ...base, condiciones: { sim: true, dispositivo: true, clave: true, ip: true } });
    expect(raro).toMatchObject({ tipo_destino: "cuenta_yuma", destino_nuevo: 1, id_dispositivo: "DNUEVO01", dispositivo_nuevo: 1, cambio_sim_48h: 1, cambio_clave_24h: 1, ip_departamento_distinto: 1 });
  });
  it("cada condición siembra el evento que la explica", () => {
    expect(antecedentesDe(SIN_CONDICIONES, "DN", "DH")).toEqual([]);
    const a = antecedentesDe({ sim: true, dispositivo: true, clave: true, ip: true }, "DN", "DH");
    expect(a.map((x) => x.datos.tipo_evento)).toEqual(["cambio_sim_detectado", "cambio_clave", "registro_dispositivo"]);
    expect(a[2].datos.id_dispositivo).toBe("DN");
    expect(describirAntecedente({ tipo: "evento", hace_s: 720, datos: { tipo_evento: "inicio_sesion", resultado: "fallido" } })).toBe("Ingreso fallido, hace 12 min");
    expect(describirAntecedente({ tipo: "evento", hace_s: 5400, datos: { tipo_evento: "cambio_clave" } })).toBe("Cambio de clave, hace 1,5 h");
  });
  it("ids SIM- únicos y reconocibles", () => {
    expect(idSimulador(1_764_000_000_500, () => 0)).toBe("SIM-1764000000-0000");
    expect(idSimulador(1_764_000_000_500)).toMatch(/^SIM-1764000000-[0-9A-Z]{4}$/);
  });
});

describe("saldo y movimientos", () => {
  it("solo descuenta lo enviado; lo retenido sigue en la cuenta", () => {
    const ms = [mov({ monto: 100_000 }), mov({ monto: 50_000, estado: "en_revision" }), mov({ monto: 70_000, estado: "no_realizado" }), mov({ id_cliente: "C99999", monto: 1 })];
    expect(saldoActual(PERFIL, ms)).toBe(400_000);
    expect(saldoActual(PERFIL, [mov({ monto: 900_000 })])).toBe(0);
  });
  it("estado inicial según la decisión", () => {
    expect(estadoInicial("aprobar")).toBe("enviado");
    expect(estadoInicial("desafiar")).toBe("por_confirmar");
    expect(estadoInicial("retener")).toBe("en_revision");
    expect(estadoInicial("rechazar")).toBe("no_realizado");
  });
});
