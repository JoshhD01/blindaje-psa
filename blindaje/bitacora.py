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
ETIQUETAS = ("legitima", "fraude_confirmado")


class CasoNoEncontrado(LookupError):
    pass


class CasoYaRevisado(RuntimeError):
    pass


class CasoNoRevisable(ValueError):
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

    # ───────────── métricas del motor ─────────────

    def motor(self, incluir_pruebas: bool = False) -> tuple[dict, list[dict]]:
        """Totales del motor y su serie por día de operación, con una sola lectura de la bitácora."""
        filtro, params = filtro_sql_pruebas("id_transaccion", incluir_pruebas)
        df = self._consulta("SELECT fecha_hora, decision, latencia_ms, reglas_ok FROM decisiones WHERE 1=1" + filtro,
                            params)
        tipos = ("aprobar", "desafiar", "retener", "rechazar")
        if df.empty:
            vacio = {"decisiones": dict.fromkeys(tipos, 0), "total": 0, "latencia_p50_ms": None,
                     "latencia_p99_ms": None, "sin_motor_de_reglas": 0, "desde": None, "hasta": None}
            return vacio, []
        conteo = df["decision"].value_counts()
        totales = {
            "decisiones": {d: int(conteo.get(d, 0)) for d in tipos},
            "total": int(len(df)),
            "latencia_p50_ms": round(float(df["latencia_ms"].quantile(0.5)), 1),
            "latencia_p99_ms": round(float(df["latencia_ms"].quantile(0.99)), 1),
            "sin_motor_de_reglas": int((df["reglas_ok"] == 0).sum()),
            "desde": df["fecha_hora"].min(),
            "hasta": df["fecha_hora"].max(),
        }
        df["dia"] = df["fecha_hora"].str.slice(0, 10)
        por_dec = df.pivot_table(index="dia", columns="decision", values="latencia_ms", aggfunc="size", fill_value=0)
        p99 = df.groupby("dia")["latencia_ms"].quantile(0.99)
        dias = [{"dia": dia, **{d: int(por_dec.at[dia, d]) if d in por_dec.columns else 0 for d in tipos},
                 "total": int(por_dec.loc[dia].sum()), "latencia_p99_ms": round(float(p99[dia]), 1)}
                for dia in sorted(por_dec.index)]
        return totales, dias


def razones_frecuentes(cola: pd.DataFrame, n: int = 6) -> list[dict]:
    """Las razones que más se repiten en la cola (cada caso cuenta una vez por razón)."""
    cuenta: dict[str, int] = defaultdict(int)
    for razones in cola.get("razones_l", []):
        for r in set(razones):
            cuenta[r] += 1
    return [{"razon": r, "casos": c} for r, c in sorted(cuenta.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]
