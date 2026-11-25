"""Simulador del cliente: perfiles de clientes reales y escenarios de demo para la app de Yuma Pay (`/app/cliente`).

Solo existe con BLINDAJE_DEMO=1 (blindaje/api_demo.py). Todo sale de los datos ANTERIORES al 1 de septiembre
(`config.VALID_END`), igual que el estado precargado por warm_state: nunca se toca la ventana de prueba sep–oct.

Un perfil no lleva departamento, edad, tipo de cliente ni etiquetas de fraude (no discriminación y sin trampa).

Un escenario sospechoso es una operación al azar que cae dentro de un patrón que el escudo debe frenar, más los
antecedentes que ese patrón necesita (eventos de sesión, operaciones de otros clientes). Los antecedentes llevan
`hace_s` (segundos antes del envío): la web los fecha con su reloj al enviar y los siembra con /v1/demo/sembrar.
Los montos se eligen con los umbrales vivos de las reglas, pero ningún texto los muestra.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

import pandas as pd

from blindaje import config
from blindaje.datos import load_clientes, load_transacciones, to_epoch

SALDO_MIN_AZAR = 300_000                    # "cliente al azar": que pueda mover dinero en la demo
N_CONTACTOS = 6

# Operaciones de la app (canal app). Retiros en cajero o corresponsal no ocurren en el celular.
OPERACIONES_APP = {
    "transferencia_inmediata": ("cuenta_yuma", "otra_entidad"),
    "pago_qr": ("comercio",),
    "pago_servicios": ("servicio",),
    "recarga_celular": ("operador",),
    "compra_tarjeta_virtual": ("comercio",),
}
PREFIJO_DESTINO = {"cuenta_yuma": "C", "otra_entidad": "EXT", "comercio": "COM", "servicio": "SRV",
                   "operador": "OPE"}

MODALIDADES = {
    "sim_swap": "SIM swap: cambio de SIM reciente y salida de dinero desde un dispositivo nuevo",
    "clave_destino_nuevo": "Toma de cuenta: cambio de clave reciente y envío a un destino nuevo",
    "dispositivo_destino_nuevos": "Toma de cuenta: dispositivo recién registrado enviando a un destino nuevo",
    "intentos_fallidos": "Toma de cuenta: varios ingresos fallidos en la última hora antes de enviar",
    "red_mula": "Cuenta mula: el destino ya recibió hoy de varios clientes que le envían por primera vez",
    "destino_reportado": "Destino reportado: la cuenta o el comercio está en la lista restrictiva",
    "monto_atipico": "Monto atípico: casi todo el saldo, de madrugada, a un destino nuevo y desde otra región",
}
# Regla dura que cada modalidad busca activar (None: la decide el modelo)
REGLA_OBJETIVO = {
    "sim_swap": "SIM_RECIENTE", "clave_destino_nuevo": "CLAVE_Y_DESTINO_NUEVO",
    "dispositivo_destino_nuevos": "DISPOSITIVO_Y_DESTINO_NUEVOS", "intentos_fallidos": "INTENTOS_FALLIDOS",
    "red_mula": "RED_MULA", "destino_reportado": "LISTA_RESTRICTIVA", "monto_atipico": None,
}
AL_MENOS_DESAFIAR = ["desafiar", "retener", "rechazar"]
AL_MENOS_RETENER = ["retener", "rechazar"]


class SinCliente(LookupError):
    """No hay un cliente que sirva para el escenario pedido."""


@dataclass
class Datos:
    perfiles: dict[str, dict]
    vinculacion: dict[str, str]
    servicios: list[str]
    operadores: list[str]
    comercios: list[str]


@lru_cache(maxsize=1)
def datos() -> Datos:
    """Carga perezosa (una vez por proceso, ~1 s) del resumen de cada cliente hasta el 1 de septiembre."""
    cl = load_clientes()
    tx = load_transacciones()
    corte = int(to_epoch(pd.Series([config.VALID_END])).iloc[0])
    tx = tx[tx["ts"] < corte]
    mulas = set(cl.loc[cl["cuenta_mula_confirmada"] == 1, "id_cliente"])
    tx = tx[~tx["id_cliente"].isin(mulas)]
    vinc = dict(zip(cl["id_cliente"], cl["fecha_vinculacion"].astype(str), strict=True))

    # Vectorizado: un recorrido por grupo con pandas tarda ~10 s con 5.700 clientes
    ult = tx.groupby("id_cliente", sort=True).tail(1).set_index("id_cliente")
    n_ops = tx.groupby("id_cliente").size()
    frec = (tx.groupby(["id_cliente", "id_destino", "tipo_destino"]).size().rename("n").reset_index()
            .sort_values(["id_cliente", "n", "id_destino"], ascending=[True, False, True], kind="stable"))
    conocidos: dict[str, list[str]] = {}
    contactos: dict[str, list[dict]] = {}
    for c, dest, tipo in frec[["id_cliente", "id_destino", "tipo_destino"]].itertuples(index=False):
        conocidos.setdefault(c, []).append(str(dest))
        lst = contactos.setdefault(c, [])
        if tipo in ("cuenta_yuma", "otra_entidad", "comercio", "servicio") and len(lst) < N_CONTACTOS:
            lst.append({"id_destino": str(dest), "tipo_destino": str(tipo)})
    perfiles: dict[str, dict] = {}
    for c, saldo, monto, dev in ult[["saldo_antes_cop", "monto_cop", "id_dispositivo"]].itertuples():
        perfiles[str(c)] = {"saldo_cop": max(0, int(saldo) - int(monto)), "dispositivo": str(dev),
                            "contactos": contactos.get(c, []), "conocidos": sorted(conocidos.get(c, [])),
                            "n_operaciones": int(n_ops[c])}

    def frecuentes(tipo: str, n: int) -> list[str]:
        return tx.loc[tx["tipo_destino"] == tipo, "id_destino"].value_counts().head(n).index.astype(str).tolist()

    return Datos(perfiles=perfiles, vinculacion=vinc, servicios=frecuentes("servicio", 12),
                 operadores=sorted(frecuentes("operador", 8)), comercios=frecuentes("comercio", 40))


def _antiguedad(cliente: str, hoy: date | None = None) -> int:
    v = datos().vinculacion.get(cliente)
    if not v:
        return 0
    return max(0, ((hoy or date.today()) - date.fromisoformat(v[:10])).days)


def perfil(cliente: str) -> dict | None:
    d = datos()
    p = d.perfiles.get(cliente.strip().upper())
    if p is None:
        return None
    cid = cliente.strip().upper()
    return {
        "id_cliente": cid, "saldo_cop": p["saldo_cop"], "antiguedad_cuenta_dias": _antiguedad(cid),
        "dispositivo": p["dispositivo"], "contactos": p["contactos"], "conocidos": p["conocidos"],
        "n_operaciones": p["n_operaciones"],
    }


def clientes(texto: str = "", limite: int = 20) -> list[dict]:
    t = texto.strip().upper()
    out = []
    for cid, p in datos().perfiles.items():
        if t and t not in cid:
            continue
        out.append({"id_cliente": cid, "saldo_cop": p["saldo_cop"], "n_operaciones": p["n_operaciones"]})
        if len(out) >= limite:
            break
    return out


def catalogo() -> dict:
    """Destinos que la app ofrece fuera de los contactos del cliente (servicios, operadores, comercios)."""
    d = datos()
    return {"servicios": d.servicios, "operadores": d.operadores, "comercios": d.comercios[:12],
            "operaciones": {k: list(v) for k, v in OPERACIONES_APP.items()}}


def cliente_al_azar(rng: random.Random, saldo_min: int = SALDO_MIN_AZAR, excluir: set[str] | None = None) -> str:
    cand = [c for c, p in datos().perfiles.items() if p["saldo_cop"] >= saldo_min and c not in (excluir or set())]
    if not cand:
        raise SinCliente(f"ningún cliente tiene saldo suficiente para el escenario ({saldo_min:,} COP)")
    return rng.choice(cand)


# ───────────────────────────── escenarios ─────────────────────────────

def _dispositivo_nuevo(rng: random.Random) -> str:
    return "D" + "".join(rng.choice("0123456789ABCDEF") for _ in range(7))


def _destino_nuevo(rng: random.Random, tipo: str) -> str:
    if tipo == "otra_entidad":
        return f"EXT{rng.randint(0, 99_999):05d}"
    if tipo == "comercio":
        return f"COM{rng.randint(0, 9_999):04d}"
    raise ValueError(tipo)


def _monto(rng: random.Random, saldo: int, minimo: int, tope_saldo: float = 0.9) -> int:
    """Monto redondo a mil, al menos `minimo` (con margen) y sin pasar la fracción `tope_saldo` del saldo."""
    alto = int(saldo * tope_saldo)
    bajo = min(alto, int(minimo * 1.15))
    m = rng.randint(bajo, max(bajo, min(alto, max(bajo, minimo * 4))))
    return max(1_000, m // 1_000 * 1_000)


def _evento(tipo: str, hace_s: int, dispositivo: str = "", resultado: str = "exitoso") -> dict:
    return {"tipo": "evento", "hace_s": hace_s,
            "datos": {"tipo_evento": tipo, "id_dispositivo": dispositivo, "resultado": resultado}}


def escenario(modalidad: str, cfg: dict, lista: set[str], rng: random.Random | None = None,
              cliente: str | None = None) -> dict:
    """Operación sospechosa al azar dentro de `modalidad` (o una al azar con "sorprendeme").

    `cfg` son los umbrales vivos de las reglas (engine.rules.cfg) y `lista` los destinos reportados.
    """
    rng = rng or random.Random()
    if modalidad == "sorprendeme":
        modalidad = rng.choice(sorted(MODALIDADES))
    if modalidad not in MODALIDADES:
        raise ValueError(f"modalidad desconocida: {modalidad}")

    salidas_min = {
        "sim_swap": cfg.get("sim_monto_min", 0), "clave_destino_nuevo": cfg.get("clave_destino_monto_min", 0),
        "dispositivo_destino_nuevos": cfg.get("dispositivo_destino_monto_min", 0),
    }
    minimo = int(salidas_min.get(modalidad, 50_000))
    saldo_min = max(SALDO_MIN_AZAR, int(minimo * 1.6))
    d = datos()
    if cliente and cliente in d.perfiles and d.perfiles[cliente]["saldo_cop"] >= saldo_min:
        cid = cliente
    else:
        cid = cliente_al_azar(rng, saldo_min)
    p = d.perfiles[cid]
    saldo = p["saldo_cop"]

    b = {"tipo_operacion": "transferencia_inmediata", "tipo_destino": "otra_entidad",
         "id_destino": _destino_nuevo(rng, "otra_entidad"), "destino_nuevo": 1,
         "monto_cop": _monto(rng, saldo, minimo), "id_dispositivo": p["dispositivo"], "dispositivo_nuevo": 0,
         "cambio_clave_24h": 0, "cambio_sim_48h": 0, "ip_departamento_distinto": 0, "madrugada": False}
    antecedentes: list[dict] = []
    esperado = AL_MENOS_DESAFIAR

    if modalidad == "sim_swap":
        dev = _dispositivo_nuevo(rng)
        b.update(id_dispositivo=dev, dispositivo_nuevo=1, cambio_sim_48h=1)
        antecedentes += [_evento("cambio_sim_detectado", rng.randint(60, 180) * 60),
                         _evento("registro_dispositivo", rng.randint(10, 50) * 60, dev)]
        esperado = AL_MENOS_RETENER
    elif modalidad == "clave_destino_nuevo":
        b.update(cambio_clave_24h=1)
        antecedentes.append(_evento("cambio_clave", rng.randint(60, 300) * 60, p["dispositivo"]))
    elif modalidad == "dispositivo_destino_nuevos":
        dev = _dispositivo_nuevo(rng)
        b.update(id_dispositivo=dev, dispositivo_nuevo=1)
        antecedentes.append(_evento("registro_dispositivo", rng.randint(5, 40) * 60, dev))
    elif modalidad == "intentos_fallidos":
        n = int(cfg.get("fallidos_1h_min", 3)) + rng.randint(1, 3)
        marcas = sorted(rng.sample(range(2 * 60, 50 * 60), n), reverse=True)
        antecedentes += [_evento("inicio_sesion", s, p["dispositivo"], "fallido") for s in marcas]
        antecedentes.append(_evento("inicio_sesion", 60, p["dispositivo"]))
        b.update(monto_cop=_monto(rng, saldo, 150_000, 0.6))
    elif modalidad == "red_mula":
        # El destino es otra cuenta Yuma real: varios clientes le enviaron hoy por primera vez
        mula = cliente_al_azar(rng, 0, excluir={cid})
        n = int(cfg.get("red_victimas_min") or 3) + rng.randint(0, 2)
        victimas = set()
        while len(victimas) < n:
            victimas.add(cliente_al_azar(rng, 0, excluir={cid, mula, *victimas}))
        for v in sorted(victimas):
            pv = d.perfiles[v]
            antecedentes.append({"tipo": "operacion", "hace_s": rng.randint(20, 20 * 60) * 60, "datos": {
                "id_cliente": v, "tipo_operacion": "transferencia_inmediata", "canal": "app",
                "monto_cop": rng.randint(80, 600) * 1_000, "saldo_antes_cop": max(pv["saldo_cop"], 700_000),
                "id_destino": mula, "tipo_destino": "cuenta_yuma", "destino_nuevo": 1,
                "id_dispositivo": pv["dispositivo"], "dispositivo_nuevo": 0, "cambio_clave_24h": 0,
                "cambio_sim_48h": 0, "departamento_ip": "", "ip_departamento_distinto": 0,
                "antiguedad_cuenta_dias": _antiguedad(v)}})
        b.update(id_destino=mula, tipo_destino="cuenta_yuma", monto_cop=_monto(rng, saldo, 100_000, 0.5))
    elif modalidad == "destino_reportado":
        rechazables = sorted(x for x in lista if x.startswith(("EXT", "COM")))
        if not rechazables:
            raise SinCliente("la lista restrictiva no tiene cuentas de otra entidad ni comercios")
        dest = rng.choice(rechazables)
        if dest.startswith("COM"):
            b.update(tipo_operacion="pago_qr", tipo_destino="comercio")
        b.update(id_destino=dest, monto_cop=_monto(rng, saldo, 80_000, 0.5))
        esperado = ["rechazar"]
    elif modalidad == "monto_atipico":
        b.update(monto_cop=max(1_000, int(saldo * rng.uniform(0.9, 0.98)) // 1_000 * 1_000),
                 ip_departamento_distinto=1, madrugada=True)

    regla = REGLA_OBJETIVO[modalidad]
    nota = None
    if regla and regla in set(cfg.get("reglas_inactivas") or ()):
        nota = "La administración apagó la regla de esta modalidad: decide solo el modelo."
        esperado = None
    elif regla == "RED_MULA" and cfg.get("red_victimas_min") is None:
        nota = "La regla de red de mulas no tiene umbral configurado: decide solo el modelo."
        esperado = None
    perfil_ = perfil(cid)
    return {"modalidad": modalidad, "descripcion": MODALIDADES[modalidad], "regla_objetivo": regla,
            "esperado": esperado, "nota": nota, "perfil": perfil_, "borrador": b, "antecedentes": antecedentes}
