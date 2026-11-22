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
        rol = "sistema" if quien == "sistema" else rol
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

    # ───────────── solicitudes con doble aprobación ─────────────

    def proponer(self, tipo: str, objeto: str, propuesta: dict, justificacion: str, quien: str,
                 base_id: int | None = None, simulacion: dict | None = None) -> int:
        return self._insertar(
            "INSERT INTO solicitudes (tipo, objeto, propuesta, simulacion, base_id, justificacion, propuesto_por, "
            "estado, creado_en) VALUES (?, ?, ?, ?, ?, ?, ?, 'pendiente', ?)",
            (tipo, objeto, _json(propuesta), _json(simulacion) if simulacion else None, base_id, justificacion,
             quien, time.time()))

    def solicitud(self, id_: int) -> dict | None:
        filas = self.solicitudes(id_=id_)
        return filas[0] if filas else None

    def solicitudes(self, estado: str = "", tipo: str = "", id_: int | None = None, limite: int = 100) -> list[dict]:
        sql, params = "SELECT * FROM solicitudes WHERE 1=1", []
        for col, val in (("estado", estado), ("tipo", tipo), ("id", id_)):
            if val:
                sql += f" AND {col} = ?"
                params.append(val)
        filas = self._filas(sql + " ORDER BY creado_en DESC, id DESC", tuple(params))[:limite]
        for f in filas:
            f["propuesta"] = json.loads(f.get("propuesta") or "{}")
            f["simulacion"] = json.loads(f["simulacion"]) if f.get("simulacion") else None
            f["base_id"] = int(f["base_id"]) if f.get("base_id") is not None else None
        return filas

    def resolver(self, id_: int, estado: str, quien: str, comentario: str | None) -> bool:
        """Cierra una solicitud pendiente. Condicional: dos aprobaciones simultáneas no la cierran dos veces."""
        return self._cambiar("UPDATE solicitudes SET estado = ?, resuelto_por = ?, resuelto_en = ?, comentario = ? "
                             "WHERE id = ? AND estado = 'pendiente'",
                             (estado, quien, time.time(), (comentario or "").strip() or None, id_)) == 1

    def reabrir(self, id_: int) -> None:
        """Deshace el cierre si aplicar la solicitud falló (p. ej. la configuración cambió mientras tanto)."""
        self._cambiar("UPDATE solicitudes SET estado = 'pendiente', resuelto_por = NULL, resuelto_en = NULL, "
                      "comentario = NULL WHERE id = ? AND estado = 'aprobada'", (id_,))
