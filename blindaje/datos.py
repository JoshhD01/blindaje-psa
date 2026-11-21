"""Lectura de los datos del caso Yuma Pay (03_Datos) y armado del flujo temporal de eventos.

Cuando lleguen datos nuevos con el mismo esquema basta con apuntar BLINDAJE_DATA_DIR a su carpeta.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from blindaje import config

TXN_INT_COLS = ["monto_cop", "saldo_antes_cop", "destino_nuevo", "dispositivo_nuevo", "cambio_clave_24h",
                "cambio_sim_48h", "ip_departamento_distinto", "antiguedad_cuenta_dias"]
# Destinos que son cuentas o comercios (pueden recibir dinero robado). Cajeros, corresponsales,
# servicios y operadores no son cuentas y no entran a la lista restrictiva.
LISTABLE_RE = r"^(?:C\d|EXT|COM)"
# Columnas del CSV que NO viajan en la operación: la etiqueta (solo se conoce después) y el tiempo derivado
NO_API = ("ts", "es_fraude", "modalidad_fraude")


def operaciones_api(tx: pd.DataFrame) -> list[dict]:
    """Operaciones tal como llegan a /v1/score (esquema Transaccion del sandbox, sin la etiqueta)."""
    return tx[[c for c in tx.columns if c not in NO_API]].to_dict("records")


def to_epoch(s: pd.Series) -> pd.Series:
    return (pd.to_datetime(s) - pd.Timestamp("1970-01-01")).dt.total_seconds().astype("int64")


def load_transacciones(data_dir: Path | None = None) -> pd.DataFrame:
    d = data_dir or config.DATA_DIR
    tx = pd.read_csv(d / "transacciones.csv", encoding="utf-8-sig", dtype={"modalidad_fraude": "string"})
    tx["modalidad_fraude"] = tx["modalidad_fraude"].fillna("")
    tx["ts"] = to_epoch(tx["fecha_hora"])
    return tx.sort_values(["ts", "id_transaccion"], kind="stable").reset_index(drop=True)


def load_eventos(data_dir: Path | None = None) -> pd.DataFrame:
    d = data_dir or config.DATA_DIR
    ev = pd.read_csv(d / "eventos_app.csv", encoding="utf-8-sig")
    ev["ts"] = to_epoch(ev["fecha_hora"])
    return ev.sort_values(["ts", "id_evento"], kind="stable").reset_index(drop=True)


def load_clientes(data_dir: Path | None = None) -> pd.DataFrame:
    d = data_dir or config.DATA_DIR
    cl = pd.read_csv(d / "clientes.csv", encoding="utf-8-sig")
    cl["ts_vinculacion"] = to_epoch(cl["fecha_vinculacion"])
    return cl


def load_alertas(data_dir: Path | None = None) -> pd.DataFrame:
    d = data_dir or config.DATA_DIR
    return pd.read_csv(d / "alertas.csv", encoding="utf-8-sig")


def account_opening(clientes: pd.DataFrame) -> dict[str, int]:
    """Fecha de apertura de cada cuenta Yuma (dato conocido desde la vinculación, no es del futuro)."""
    return dict(zip(clientes["id_cliente"], clientes["ts_vinculacion"].astype(int), strict=True))


def lista_restrictiva(alertas: pd.DataFrame, tx: pd.DataFrame) -> pd.DataFrame:
    """Destinos de operaciones con fraude confirmado por un analista, activos desde el momento de la revisión.

    Devuelve columnas: ts (activación), destino. Solo usa información disponible en ese momento:
    la confirmación ocurre en fecha_hora_alerta + minutos_hasta_revision.
    """
    conf = alertas[alertas["decision_analista"] == "fraude_confirmado"].copy()
    conf = conf.merge(tx[["id_transaccion", "id_destino"]], on="id_transaccion", how="left")
    conf = conf[conf["id_destino"].astype(str).str.match(LISTABLE_RE)]
    conf["ts"] = to_epoch(conf["fecha_hora_alerta"]) + 60 * conf["minutos_hasta_revision"].fillna(0).astype(int)
    out = conf.groupby("id_destino", as_index=False)["ts"].min().rename(columns={"id_destino": "destino"})
    return out.sort_values("ts").reset_index(drop=True)


@dataclass
class CaseData:
    tx: pd.DataFrame
    ev: pd.DataFrame
    clientes: pd.DataFrame
    alertas: pd.DataFrame
    lista: pd.DataFrame
    apertura: dict[str, int]


def load_all(data_dir: Path | None = None) -> CaseData:
    tx = load_transacciones(data_dir)
    ev = load_eventos(data_dir)
    cl = load_clientes(data_dir)
    al = load_alertas(data_dir)
    return CaseData(tx=tx, ev=ev, clientes=cl, alertas=al, lista=lista_restrictiva(al, tx), apertura=account_opening(cl))


def stream(data: CaseData, hasta_ts: int | None = None):
    """Recorre en orden de tiempo: ('lista', dict) | ('evento', dict) | ('txn', dict).

    Con el mismo segundo: primero la lista, luego los eventos de sesión y al final la transacción
    (un evento con la misma hora ya ocurrió cuando se pide autorizar, igual que `hasta` en el sandbox).
    """
    li = data.lista.assign(_k=0, _id=data.lista["destino"])
    ev = data.ev.assign(_k=1, _id=data.ev["id_evento"])
    tx = data.tx.assign(_k=2, _id=data.tx["id_transaccion"])
    parts = [("lista", li), ("evento", ev), ("txn", tx)]
    keys = pd.concat([p[["ts", "_k", "_id"]].assign(_src=i, _row=range(len(p))) for i, (_, p) in enumerate(parts)])
    keys = keys.sort_values(["ts", "_k", "_id"], kind="stable")
    if hasta_ts is not None:
        keys = keys[keys["ts"] < hasta_ts]
    records = [p.drop(columns=["_k", "_id"]).to_dict("records") for _, p in parts]
    names = [n for n, _ in parts]
    for src, row in zip(keys["_src"].to_numpy(), keys["_row"].to_numpy(), strict=True):
        yield names[src], records[src][row]


def split_masks(tx: pd.DataFrame):
    t1 = int(to_epoch(pd.Series([config.TRAIN_END])).iloc[0])
    t2 = int(to_epoch(pd.Series([config.VALID_END])).iloc[0])
    return tx["ts"] < t1, (tx["ts"] >= t1) & (tx["ts"] < t2), tx["ts"] >= t2


def epoch_of(fecha_hora: str) -> int:
    """'AAAA-MM-DD HH:MM:SS' → segundos (misma convención que to_epoch: hora local tratada como UTC)."""
    return calendar.timegm(datetime.fromisoformat(fecha_hora).timetuple())
