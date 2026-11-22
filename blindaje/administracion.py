"""Datos de la interfaz del administrador (blindaje/api_admin.py) sobre la misma base de la bitácora.

Tablas en audit.TABLAS_ADMIN. Igual que bitacora.py, funciona con SQLite y con PostgreSQL: las consultas usan '?'
y se traducen al marcador del motor. Toda acción del administrador deja una fila en auditoria_admin.
"""
from __future__ import annotations

import json
import time

import pandas as pd

from blindaje.audit import SqliteSink
from blindaje.bitacora import Bitacora


def _json(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def _limpia(fila: dict) -> dict:
    """NaN de pandas → None (para responder JSON)."""
    return {k: (None if isinstance(v, float) and v != v else v) for k, v in fila.items()}


class Administracion(Bitacora):
    def __init__(self, sink):
        super().__init__(sink)
        self.sqlite = isinstance(sink, SqliteSink)

    # ───────────── acceso ─────────────

    def _filas(self, sql: str, params=()) -> list[dict]:
        return [_limpia(r) for r in self._consulta(sql, params).to_dict("records")]

    def _insertar(self, sql: str, params=()) -> int:
        """INSERT que devuelve el id nuevo (lastrowid en SQLite, RETURNING en PostgreSQL)."""
        con = self.sink.connect()
        try:
            cur = con.cursor()
            if self.sqlite:
                cur.execute(sql, params)
                nuevo = cur.lastrowid
            else:
                cur.execute(sql.replace("?", self.ph) + " RETURNING id", params)
                nuevo = cur.fetchone()[0]
            con.commit()
            return int(nuevo)
        finally:
            con.close()

    def _cambiar(self, sql: str, params=()) -> int:
        """UPDATE/DELETE que devuelve cuántas filas cambió (para actualizaciones condicionales entre procesos)."""
        con = self.sink.connect()
        try:
            cur = con.cursor()
            cur.execute(sql.replace("?", self.ph), params)
            n = cur.rowcount
            con.commit()
            return int(n)
        finally:
            con.close()

    # ───────────── auditoría del administrador ─────────────

    def auditar(self, quien: str, accion: str, objeto: str = "", detalle: dict | None = None,
                rol: str = "administrador") -> None:
        self._insertar("INSERT INTO auditoria_admin (quien, rol, accion, objeto, detalle, creado_en) "
                       "VALUES (?, ?, ?, ?, ?, ?)", (quien, rol, accion, objeto, _json(detalle or {}), time.time()))

    def auditoria(self, quien: str = "", accion: str = "", objeto: str = "", limite: int = 300) -> list[dict]:
        sql, params = "SELECT * FROM auditoria_admin WHERE 1=1", []
        for col, val in (("quien", quien), ("accion", accion), ("objeto", objeto)):
            if val:
                sql += f" AND {col} = ?"
                params.append(val)
        filas = self._filas(sql + " ORDER BY creado_en DESC, id DESC", tuple(params))[:limite]
        for f in filas:
            f["detalle"] = json.loads(f.get("detalle") or "{}")
        return filas

    def acciones_auditadas(self) -> list[str]:
        return sorted(self._consulta("SELECT DISTINCT accion FROM auditoria_admin")["accion"].dropna().tolist())

    # ───────────── consultas compartidas ─────────────

    def tabla(self, nombre: str, where: str = "1=1", params=(), orden: str = "creado_en DESC") -> pd.DataFrame:
        return self._consulta(f"SELECT * FROM {nombre} WHERE {where} ORDER BY {orden}", params)
