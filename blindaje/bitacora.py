"""Consultas sobre la bitácora de decisiones para la interfaz de analistas (blindaje/api_analistas.py).

Funciona igual con SQLite y con PostgreSQL: las consultas usan '?' y se traducen al marcador del motor.
Las operaciones de prueba (PRUEBA-*, DEMO-*) se excluyen salvo que se pidan.
"""
from __future__ import annotations

import json
import time
from collections import defaultdict

import pandas as pd

from blindaje.audit import SqliteSink
from blindaje.cola import filtro_sql_pruebas

DETENIDAS = ("retener", "rechazar")
CACHE_S = 15.0     # las métricas del inicio toleran unos segundos de desfase; cambiar de periodo no relee la base
ETIQUETAS = ("legitima", "fraude_confirmado")


class CasoNoEncontrado(LookupError):
    pass


class CasoYaRevisado(RuntimeError):
    pass


class CasoNoRevisable(ValueError):
    pass


class SinDevolucion(LookupError):
    pass


class MismoAnalista(PermissionError):
    pass


class Bitacora:
    def __init__(self, sink):
        self.sink = sink
        self.ph = "?" if isinstance(sink, SqliteSink) else "%s"

    # ───────────── acceso ─────────────

    def _consulta(self, sql: str, params=()) -> pd.DataFrame:
        con = self.sink.connect()
        try:
            cur = con.cursor()
            cur.execute(sql.replace("?", self.ph), params)
            cols = [c[0] for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
        finally:
            con.close()

    def _ejecutar(self, sql: str, params=()) -> None:
        con = self.sink.connect()
        try:
            con.cursor().execute(sql.replace("?", self.ph), params)
            con.commit()
        finally:
            con.close()

    # ───────────── cola ─────────────

    def pendientes(self, incluir_pruebas: bool = False) -> pd.DataFrame:
        """Operaciones retenidas o rechazadas que ningún analista ha revisado."""
        filtro, params = filtro_sql_pruebas("d.id_transaccion", incluir_pruebas)
        return self._consulta(
            "SELECT d.id_transaccion, d.fecha_hora, d.id_cliente, d.id_destino, d.tipo_operacion, d.monto_cop, "
            "d.decision, d.nivel_modelo, d.puntaje, d.razones, d.reglas FROM decisiones d "
            "LEFT JOIN etiquetas e ON e.id_transaccion = d.id_transaccion "
            "WHERE d.decision IN ('retener', 'rechazar') AND e.id IS NULL" + filtro, params)

    def conteo_etiquetas(self, incluir_pruebas: bool = False) -> dict[str, int]:
        filtro, params = filtro_sql_pruebas("id_transaccion", incluir_pruebas)
        df = self._consulta("SELECT etiqueta, bloqueo_cuenta FROM etiquetas WHERE 1=1" + filtro, params)
        return {"fraude_confirmado": int((df["etiqueta"] == "fraude_confirmado").sum()),
                "legitima": int((df["etiqueta"] == "legitima").sum()),
                "bloqueos": int(df["bloqueo_cuenta"].fillna(0).astype(int).sum())}

    # ───────────── detalle y revisión ─────────────

    def decision(self, id_transaccion: str) -> dict | None:
        df = self._consulta("SELECT * FROM decisiones WHERE id_transaccion = ?", (id_transaccion,))
        if df.empty:
            return None
        fila = df.iloc[0].to_dict()
        for campo in ("razones", "reglas"):
            fila[campo] = json.loads(fila.get(campo) or "[]")
        for campo in ("variables", "contribuciones"):
            fila[campo] = json.loads(fila.get(campo) or "{}")
        nivel = fila.get("nivel_modelo")
        fila["nivel_modelo"] = nivel if isinstance(nivel, str) else None
        fila["reglas_ok"] = bool(fila.get("reglas_ok"))
        return fila

    def etiquetas_de(self, id_transaccion: str) -> list[dict]:
        df = self._consulta("SELECT etiqueta, analista, bloqueo_cuenta, nota, creado_en FROM etiquetas "
                            "WHERE id_transaccion = ? ORDER BY creado_en", (id_transaccion,))
        return [{**r, "bloqueo_cuenta": bool(r["bloqueo_cuenta"])} for r in df.to_dict("records")]

    def etiquetar(self, id_transaccion: str, etiqueta: str, analista: str, bloqueo: bool, nota: str | None) -> dict:
        """Guarda la revisión del analista. Solo una revisión por caso; el bloqueo exige fraude confirmado."""
        if etiqueta not in ETIQUETAS:
            raise ValueError(f"etiqueta inválida: {etiqueta}")
        if bloqueo and etiqueta != "fraude_confirmado":
            raise ValueError("solo se bloquea una cuenta con fraude confirmado")
        caso = self.decision(id_transaccion)
        if caso is None:
            raise CasoNoEncontrado(id_transaccion)
        if caso["decision"] not in DETENIDAS:
            raise CasoNoRevisable(f"{id_transaccion} fue {caso['decision']}: solo se revisan retenidas o rechazadas")
        if self.etiquetas_de(id_transaccion):
            raise CasoYaRevisado(id_transaccion)
        self._ejecutar("INSERT INTO etiquetas (id_transaccion, etiqueta, analista, bloqueo_cuenta, nota, creado_en) "
                       "VALUES (?, ?, ?, ?, ?, ?)",
                       (id_transaccion, etiqueta, analista, int(bloqueo), (nota or "").strip() or None, time.time()))
        return caso

    def revisados(self, incluir_pruebas: bool = False, limite: int = 200) -> list[dict]:
        filtro, params = filtro_sql_pruebas("e.id_transaccion", incluir_pruebas)
        df = self._consulta(
            "SELECT e.id_transaccion, e.etiqueta, e.analista, e.bloqueo_cuenta, e.nota, e.creado_en, "
            "d.fecha_hora, d.id_cliente, d.id_destino, d.tipo_operacion, d.monto_cop, d.decision "
            "FROM etiquetas e JOIN decisiones d ON d.id_transaccion = e.id_transaccion WHERE 1=1" + filtro
            + " ORDER BY e.creado_en DESC", params)
        df = df.head(limite)
        return [{**r, "bloqueo_cuenta": bool(r["bloqueo_cuenta"])} for r in df.to_dict("records")]

    # ───────────── asignaciones y bloqueos devueltos (los crea la administración) ─────────────

    def asignaciones(self) -> dict[str, str]:
        df = self._consulta("SELECT id_transaccion, analista FROM asignaciones")
        return dict(zip(df["id_transaccion"], df["analista"], strict=True))

    def devoluciones(self, abiertas: bool = True, id_transaccion: str | None = None) -> list[dict]:
        """Bloqueos que la administración devolvió a revisión, con quién bloqueó y los datos del caso."""
        sql = ("SELECT dv.id, dv.id_transaccion, dv.admin, dv.comentario, dv.creado_en, dv.resuelto_por, "
               "dv.resuelto_en, dv.resultado, dv.nota, e.analista AS analista_bloqueo, e.nota AS nota_bloqueo, "
               "d.id_cliente, d.id_destino, d.monto_cop, d.fecha_hora, d.tipo_operacion FROM devoluciones dv "
               "JOIN etiquetas e ON e.id_transaccion = dv.id_transaccion "
               "JOIN decisiones d ON d.id_transaccion = dv.id_transaccion WHERE 1=1")
        params: list = []
        if abiertas:
            sql += " AND dv.resuelto_en IS NULL"
        if id_transaccion:
            sql += " AND dv.id_transaccion = ?"
            params.append(id_transaccion)
        df = self._consulta(sql + " ORDER BY dv.creado_en DESC", tuple(params))
        return [{k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}
                for r in df.to_dict("records")]

    def resolver_bloqueo(self, id_transaccion: str, analista: str, accion: str, nota: str | None) -> dict:
        """Un analista distinto al que bloqueó revierte o mantiene un bloqueo devuelto por la administración."""
        abiertas = self.devoluciones(True, id_transaccion)
        if not abiertas:
            raise SinDevolucion(id_transaccion)
        dv = abiertas[0]
        if dv["analista_bloqueo"] == analista:
            raise MismoAnalista("Lo revisa un analista distinto al que bloqueó la cuenta")
        con = self.sink.connect()
        try:
            cur = con.cursor()
            cur.execute(("UPDATE devoluciones SET resuelto_por = ?, resuelto_en = ?, resultado = ?, nota = ? "
                         "WHERE id = ? AND resuelto_en IS NULL").replace("?", self.ph),
                        (analista, time.time(), accion, (nota or "").strip() or None, dv["id"]))
            if cur.rowcount != 1:
                raise SinDevolucion(id_transaccion)
            if accion == "revertido":
                cur.execute("UPDATE etiquetas SET bloqueo_cuenta = 0 WHERE id_transaccion = ?".replace("?", self.ph),
                            (id_transaccion,))
            con.commit()
        finally:
            con.close()
        return dv

    # ───────────── datos para las métricas por periodo (blindaje/metricas.py) ─────────────

    _cache: dict = {}

    def decisiones(self, incluir_pruebas: bool = False, fresco: bool = False) -> pd.DataFrame:
        """Todas las decisiones (para las métricas por periodo), en caché CACHE_S segundos por bitácora."""
        clave = (str(getattr(self.sink, "path", None) or getattr(self.sink, "url", "")), incluir_pruebas)
        guardado = Bitacora._cache.get(clave)
        if guardado and not fresco and time.monotonic() - guardado[0] < CACHE_S:
            return guardado[1]
        filtro, params = filtro_sql_pruebas("id_transaccion", incluir_pruebas)
        df = self._consulta("SELECT fecha_hora, decision, latencia_ms, reglas_ok, tipo_operacion, monto_cop, razones, "
                            "reglas FROM decisiones WHERE 1=1" + filtro, params)
        Bitacora._cache[clave] = (time.monotonic(), df)
        return df

    def revisiones_con_fecha(self, incluir_pruebas: bool = False) -> pd.DataFrame:
        """Revisiones con la fecha de la operación revisada."""
        filtro, params = filtro_sql_pruebas("e.id_transaccion", incluir_pruebas)
        return self._consulta("SELECT e.etiqueta, e.bloqueo_cuenta, d.fecha_hora FROM etiquetas e "
                              "JOIN decisiones d ON d.id_transaccion = e.id_transaccion WHERE 1=1" + filtro, params)


def razones_frecuentes(cola: pd.DataFrame, n: int = 6) -> list[dict]:
    """Las razones que más se repiten en la cola (cada caso cuenta una vez por razón)."""
    cuenta: dict[str, int] = defaultdict(int)
    for razones in cola.get("razones_l", []):
        for r in set(razones):
            cuenta[r] += 1
    return [{"razon": r, "casos": c} for r, c in sorted(cuenta.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]
