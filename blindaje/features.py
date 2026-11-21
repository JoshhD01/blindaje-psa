"""Única fuente de verdad de las variables de BLINDAJE PSA.

El mismo código se usa al entrenar (recorriendo el histórico en orden de tiempo con un estado en
memoria) y en línea (con el estado en memoria o en Valkey). Toda variable usa solo información
anterior a la operación: el estado se actualiza con la operación DESPUÉS de calcular sus variables.

No discriminación: no se usan departamento, rango de edad, departamento de la IP en bruto, saldo en
bruto (equivale a ingresos) ni tipo de cliente.
"""
from __future__ import annotations

import math
from bisect import insort

# Operaciones donde el dinero sale de la cuenta hacia un tercero o en efectivo
SALIDAS = {"transferencia_inmediata", "retiro_corresponsal", "retiro_cajero", "pago_qr"}
TIPOS_OPERACION = ["transferencia_inmediata", "pago_qr", "retiro_corresponsal", "retiro_cajero",
                   "pago_servicios", "recarga_celular", "compra_tarjeta_virtual"]
TIPOS_DESTINO = ["cuenta_yuma", "otra_entidad", "comercio", "corresponsal", "cajero", "servicio", "operador"]

H1, H24, D7 = 3_600, 86_400, 7 * 86_400
CAP_MIN = 30 * 24 * 60          # "nunca" = 30 días en minutos
MAX_AMT_HIST = 60
MAX_DEVICES = 30

FEATURES = (
    [f"op_{t}" for t in TIPOS_OPERACION]
    + [f"dest_tipo_{t}" for t in TIPOS_DESTINO]
    + [
        "log_monto", "hora", "madrugada",
        "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h", "cambio_sim_48h",
        "ip_departamento_distinto", "log_antiguedad_cuenta",
        # comportamiento del cliente
        "ratio_monto_saldo", "monto_vs_mediana", "monto_vs_p95", "log_n_historial",
        "n_ops_10m", "n_salidas_1h", "n_salidas_24h", "log_acumulado_salidas_24h",
        "destinos_nuevos_24h", "destinos_distintos_1h",
        # secuencia de toma de cuenta
        "fallidos_1h", "fallidos_24h", "min_desde_registro_disp", "min_desde_cambio_clave",
        "min_desde_cambio_sim", "dispositivos_7d", "dispositivo_conocido", "secuencia_toma_cuenta",
        # red de cuentas
        "dest_remitentes_24h", "dest_remitentes_7d", "dest_victimas_nuevas_24h",
        "dest_es_cuenta_yuma", "dest_log_antiguedad",
        "origen_log_entradas_24h", "origen_remitentes_24h", "ratio_salida_entradas",
        "dest_en_lista",
    ]
)
FEATURE_INDEX = {f: i for i, f in enumerate(FEATURES)}


def new_client() -> dict:
    return {"ops": [], "amt": [], "n": 0, "dev": {}, "fail": [], "reg": None, "pwd": None, "sim": None, "inb": []}


def new_dest() -> dict:
    return {"snd": []}


def _prune(lst: list, now: int, window: int) -> None:
    cut = now - window
    i = 0
    while i < len(lst) and lst[i][0] < cut:
        i += 1
    if i:
        del lst[:i]


def _minutes_since(now: int, last) -> float:
    if last is None:
        return float(CAP_MIN)
    return float(min(CAP_MIN, max(0, now - last) / 60))


def _quantile(sorted_vals: list, q: float) -> float:
    if not sorted_vals:
        return 0.0
    return float(sorted_vals[min(len(sorted_vals) - 1, int(q * len(sorted_vals)))])


def compute(txn: dict, ts: int, cst: dict | None, dst: dict | None, en_lista: bool, apertura: dict) -> list[float]:
    """Vector de variables de una operación con el estado ANTERIOR a ella."""
    cst = cst or new_client()
    dst = dst or new_dest()
    tipo = txn["tipo_operacion"]
    monto = float(txn["monto_cop"])
    saldo = float(txn["saldo_antes_cop"])
    dest = str(txn["id_destino"])
    hora = int(str(txn["fecha_hora"])[11:13])
    salida = tipo in SALIDAS

    v = [1.0 if tipo == t else 0.0 for t in TIPOS_OPERACION]
    v += [1.0 if txn["tipo_destino"] == t else 0.0 for t in TIPOS_DESTINO]
    v += [math.log1p(monto), float(hora), 1.0 if hora <= 4 else 0.0,
          float(txn["destino_nuevo"]), float(txn["dispositivo_nuevo"]), float(txn["cambio_clave_24h"]),
          float(txn["cambio_sim_48h"]), float(txn["ip_departamento_distinto"]),
          math.log1p(max(0.0, float(txn["antiguedad_cuenta_dias"])))]

    # --- comportamiento del cliente
    amt = cst["amt"]
    if len(amt) >= 3:
        med = _quantile(amt, 0.5)
        p95 = _quantile(amt, 0.95)
        vs_med = monto / max(med, 1.0)
        vs_p95 = monto / max(p95, 1.0)
    else:
        vs_med = vs_p95 = -1.0     # sin historial suficiente
    n_10m = n_sal_1h = n_sal_24h = dn_24h = 0
    acum = 0.0
    dests_1h = set()
    for o_ts, o_monto, o_sal, o_dest, o_dn in cst["ops"]:
        age = ts - o_ts
        if age > H24 or age < 0:
            continue
        if age <= 600:
            n_10m += 1
        if o_sal:
            n_sal_24h += 1
            acum += o_monto
            if age <= H1:
                n_sal_1h += 1
                dests_1h.add(o_dest)
        dn_24h += o_dn
    v += [min(monto / max(saldo, 1.0), 5.0), min(vs_med, 100.0), min(vs_p95, 100.0), math.log1p(cst["n"]),
          float(n_10m), float(n_sal_1h), float(n_sal_24h), math.log1p(acum + (monto if salida else 0.0)),
          float(dn_24h), float(len(dests_1h | ({dest} if salida else set())))]

    # --- secuencia de toma de cuenta
    f1 = f24 = 0
    for (f_ts,) in cst["fail"]:
        age = ts - f_ts
        if 0 <= age <= H24:
            f24 += 1
            if age <= H1:
                f1 += 1
    m_reg = _minutes_since(ts, cst["reg"])
    m_pwd = _minutes_since(ts, cst["pwd"])
    m_sim = _minutes_since(ts, cst["sim"])
    devs_7d = sum(1 for d_ts in cst["dev"].values() if ts - d_ts <= D7)
    conocido = 1.0 if txn["id_dispositivo"] in cst["dev"] and cst["dev"][txn["id_dispositivo"]] < ts - 600 else 0.0
    disp_nuevo = txn["dispositivo_nuevo"] == 1 or m_reg <= 1440
    cambio = txn["cambio_clave_24h"] == 1 or txn["cambio_sim_48h"] == 1 or m_pwd <= 2880 or m_sim <= 2880
    v += [float(f1), float(f24), m_reg, m_pwd, m_sim, float(devs_7d), conocido,
          1.0 if (salida and disp_nuevo and cambio) else 0.0]

    # --- red de cuentas
    snd24, snd7, vict24 = set(), set(), set()
    for s_ts, s_sender, s_dn in dst["snd"]:
        age = ts - s_ts
        if age < 0 or age > D7:
            continue
        snd7.add(s_sender)
        if age <= H24:
            snd24.add(s_sender)
            if s_dn:
                vict24.add(s_sender)
    es_yuma = dest_is_account(dest, apertura)
    dest_age = math.log1p(max(0, ts - apertura[dest]) / 86_400) if es_yuma else -1.0
    inb_sum = 0.0
    inb_snd = set()
    for i_ts, i_monto, i_sender in cst["inb"]:
        if 0 <= ts - i_ts <= H24:
            inb_sum += i_monto
            inb_snd.add(i_sender)
    v += [float(len(snd24)), float(len(snd7)), float(len(vict24)), 1.0 if es_yuma else 0.0, dest_age,
          math.log1p(inb_sum), float(len(inb_snd)), min(monto / inb_sum, 5.0) if (salida and inb_sum > 0) else 0.0,
          1.0 if en_lista else 0.0]
    return v


def _recordar_dispositivo(cst: dict, dev: str | None, ts: int) -> None:
    """Guarda cuándo se vio por primera vez un dispositivo (conserva los MAX_DEVICES más recientes)."""
    if dev and dev not in cst["dev"]:
        cst["dev"][dev] = ts
        if len(cst["dev"]) > MAX_DEVICES:
            del cst["dev"][min(cst["dev"], key=cst["dev"].get)]


def apply_txn(txn: dict, ts: int, cst: dict, dst: dict, dest_cst: dict | None) -> None:
    """Actualiza el estado con la operación (después de calificarla)."""
    tipo = txn["tipo_operacion"]
    monto = float(txn["monto_cop"])
    dest = str(txn["id_destino"])
    salida = tipo in SALIDAS
    dn = int(txn["destino_nuevo"])
    _prune(cst["ops"], ts, H24)
    cst["ops"].append([ts, monto, salida, dest, dn])
    insort(cst["amt"], monto)
    if len(cst["amt"]) > MAX_AMT_HIST:
        # descarta un extremo de forma alterna para conservar la forma de la distribución
        cst["amt"].pop(0 if cst["n"] % 2 else -1)
    cst["n"] += 1
    _recordar_dispositivo(cst, txn.get("id_dispositivo"), ts)
    _prune(cst["fail"], ts, H24)
    if salida or tipo in ("pago_servicios", "recarga_celular", "compra_tarjeta_virtual"):
        _prune(dst["snd"], ts, D7)
        dst["snd"].append([ts, txn["id_cliente"], dn])
    if dest_cst is not None and tipo == "transferencia_inmediata":
        _prune(dest_cst["inb"], ts, H24)
        dest_cst["inb"].append([ts, monto, txn["id_cliente"]])


def apply_event(ev: dict, ts: int, cst: dict) -> None:
    """Actualiza el estado con un evento de sesión o dispositivo de eventos_app."""
    tipo = ev["tipo_evento"]
    if ev.get("resultado") == "fallido":
        _prune(cst["fail"], ts, H24)
        cst["fail"].append([ts])
        return
    if tipo == "registro_dispositivo":
        cst["reg"] = ts
    elif tipo == "cambio_clave":
        cst["pwd"] = ts
    elif tipo == "cambio_sim_detectado":
        cst["sim"] = ts
    _recordar_dispositivo(cst, ev.get("id_dispositivo"), ts)


def dest_is_account(dest: str, apertura: dict) -> bool:
    return dest in apertura
