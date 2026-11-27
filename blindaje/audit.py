"""Bitácora de decisiones y etiquetas del analista.

Escribe en segundo plano (cola + hilo) para no sumar latencia a la decisión.
SQLite por defecto (data/blindaje.db); PostgreSQL con BLINDAJE_AUDIT=postgres (infra/postgres/init.sql).
Cada fila guarda variables, contribuciones, versión del modelo y de las reglas: con eso se puede
reconstruir y justificar la decisión ante el cliente o un auditor.
"""
from __future__ import annotations

import json
import queue
import sqlite3
import threading
import time
from pathlib import Path

from blindaje import config

COLUMNS = ["id_transaccion", "fecha_hora", "id_cliente", "id_destino", "tipo_operacion", "monto_cop", "decision",
           "nivel_modelo", "puntaje", "razones", "reglas", "version_modelo", "version_reglas", "reglas_ok",
           "latencia_ms", "variables", "contribuciones", "creado_en"]

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisiones (
  id_transaccion TEXT PRIMARY KEY, fecha_hora TEXT, id_cliente TEXT, id_destino TEXT, tipo_operacion TEXT,
  monto_cop INTEGER, decision TEXT, nivel_modelo TEXT, puntaje REAL, razones TEXT, reglas TEXT, version_modelo TEXT,
  version_reglas TEXT, reglas_ok INTEGER, latencia_ms REAL, variables TEXT, contribuciones TEXT, creado_en REAL
);
CREATE INDEX IF NOT EXISTS ix_decisiones_decision ON decisiones(decision);
CREATE TABLE IF NOT EXISTS etiquetas (
  id INTEGER PRIMARY KEY AUTOINCREMENT, id_transaccion TEXT, etiqueta TEXT, analista TEXT,
  bloqueo_cuenta INTEGER DEFAULT 0, nota TEXT, creado_en REAL
);
"""

# Administración (blindaje/administracion.py): versiones de configuración, solicitudes con doble aprobación,
# registro de la lista restrictiva, bloqueos devueltos, hábeas data, auditoría del administrador y asignaciones.
# Se crean al arrancar en SQLite y en PostgreSQL (CREATE TABLE IF NOT EXISTS); {pk}/{real} según el motor.
TABLAS_ADMIN = {
    "config_versiones": "id {pk}, version TEXT, origen TEXT, reglas TEXT, umbrales TEXT, version_modelo TEXT, "
                        "base_id INTEGER, creado_por TEXT, aprobado_por TEXT, solicitud_id INTEGER, motivo TEXT, "
                        "creado_en {real}, vence_en {real}, activa INTEGER DEFAULT 0, terminada_en {real}, "
                        "terminada_por TEXT, revisada_por TEXT, revisada_en {real}, nota_revision TEXT",
    "solicitudes": "id {pk}, tipo TEXT, objeto TEXT, propuesta TEXT, simulacion TEXT, base_id INTEGER, "
                   "justificacion TEXT, propuesto_por TEXT, estado TEXT, resuelto_por TEXT, resuelto_en {real}, "
                   "comentario TEXT, creado_en {real}",
    "lista_restrictiva": "id {pk}, destino TEXT, origen TEXT, id_transaccion TEXT, agregado_por TEXT, motivo TEXT, "
                         "creado_en {real}, vence_en {real}, quitado_en {real}, quitado_por TEXT, motivo_retiro TEXT",
    "devoluciones": "id {pk}, id_transaccion TEXT, admin TEXT, comentario TEXT, creado_en {real}, resuelto_por TEXT, "
                    "resuelto_en {real}, resultado TEXT, nota TEXT",
    "solicitudes_habeas": "id {pk}, id_cliente TEXT, tipo TEXT, recibida_en TEXT, respuesta TEXT, "
                          "registrada_por TEXT, creado_en {real}",
    "auditoria_admin": "id {pk}, quien TEXT, rol TEXT, accion TEXT, objeto TEXT, detalle TEXT, creado_en {real}",
    "asignaciones": "id_transaccion TEXT PRIMARY KEY, analista TEXT, asignado_por TEXT, creado_en {real}",
}


def esquema_admin(pk: str, real: str) -> list[str]:
    return [f"CREATE TABLE IF NOT EXISTS {t} ({cols.format(pk=pk, real=real)})" for t, cols in TABLAS_ADMIN.items()]


# Columnas agregadas después de la primera versión del esquema: se crean en bitácoras existentes al arrancar.
# nivel_modelo (D1-04): lo que el modelo decidió solo, antes de las reglas duras.
MIGRACIONES = [("nivel_modelo", "TEXT")]


class SqliteSink:
    def __init__(self, path: Path | None = None):
        self.path = Path(path or config.SQLITE_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = self.connect()
        try:
            con.executescript(SQLITE_SCHEMA)
            for sentencia in esquema_admin("INTEGER PRIMARY KEY AUTOINCREMENT", "REAL"):
                con.execute(sentencia)
            existentes = {fila[1] for fila in con.execute("PRAGMA table_info(decisiones)")}
            for col, tipo in MIGRACIONES:
                if col not in existentes:
                    con.execute(f"ALTER TABLE decisiones ADD COLUMN {col} {tipo}")
            con.commit()
        finally:
            con.close()

    def connect(self):
        con = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        con.execute("PRAGMA journal_mode=WAL")
        return con

    def write(self, con, rows: list[dict]) -> None:
        ph = ",".join("?" * len(COLUMNS))
        con.executemany(f"INSERT OR REPLACE INTO decisiones ({','.join(COLUMNS)}) VALUES ({ph})",
                        [[r[c] for c in COLUMNS] for r in rows])
        con.commit()


class PostgresSink:
    def __init__(self, url: str | None = None):
        import psycopg  # dependencia opcional

        self.psycopg = psycopg
        self.url = url or config.DATABASE_URL
        try:
            with self.connect() as con:
                for sentencia in esquema_admin("SERIAL PRIMARY KEY", "DOUBLE PRECISION"):
                    con.execute(sentencia)
                for col, tipo in MIGRACIONES:
                    con.execute(f"ALTER TABLE decisiones ADD COLUMN IF NOT EXISTS {col} {tipo}")
        except psycopg.Error as e:  # la bitácora nunca debe impedir que la API arranque
            print(f"[audit] no se pudo migrar PostgreSQL ({e}); se reintentará al escribir")

    def connect(self):
        return self.psycopg.connect(self.url, autocommit=True, connect_timeout=3)

    def write(self, con, rows: list[dict]) -> None:
        ph = ",".join(["%s"] * len(COLUMNS))
        upd = ",".join(f"{c}=EXCLUDED.{c}" for c in COLUMNS[1:])
        with con.cursor() as cur:
            cur.executemany(f"INSERT INTO decisiones ({','.join(COLUMNS)}) VALUES ({ph}) "
                            f"ON CONFLICT (id_transaccion) DO UPDATE SET {upd}",
                            [[r[c] for c in COLUMNS] for r in rows])


def _por_variable(valores) -> str:
    """JSON {variable: valor} en el orden del modelo (para reconstruir la decisión en una auditoría)."""
    from blindaje.model import MODEL_FEATURES

    return json.dumps({f: round(float(v), 4) for f, v in zip(MODEL_FEATURES, valores, strict=True)})


def make_sink(backend: str | None = None):
    return PostgresSink() if (backend or config.AUDIT_BACKEND) == "postgres" else SqliteSink()


class AuditLog:
    """Escritor en segundo plano con lotes de hasta 500 filas."""

    def __init__(self, sink=None, contrib_fn=None, capacidad: int = 100_000):
        self.sink = sink or make_sink()
        self.contrib_fn = contrib_fn     # Scorer.contribs: SHAP en lote para filas que llegan sin contribuciones
        self.q: queue.Queue = queue.Queue(maxsize=capacidad)
        self.dropped = 0                 # filas perdidas (cola llena o error al escribir): métrica y alerta
        self._stop = threading.Event()
        self.t = threading.Thread(target=self._run, name="audit-writer", daemon=True)
        self.t.start()

    def record(self, row: dict) -> None:
        """Encola la fila tal cual (barato). La serialización y las contribuciones faltantes se hacen
        en el hilo de escritura. Campos: los de COLUMNS (sin variables/contribuciones) + xa + contrib."""
        row["creado_en"] = time.time()
        try:
            self.q.put_nowait(row)
        except queue.Full:
            self.dropped += 1

    def _prepare(self, batch: list[dict]) -> list[dict]:
        import numpy as np

        missing = [r for r in batch if r.get("contrib") is None and r.get("xa") is not None]
        if missing and self.contrib_fn is not None:
            C = self.contrib_fn(np.vstack([r["xa"] for r in missing]))
            for r, c in zip(missing, C, strict=True):
                r["contrib"] = c
        out = []
        for r in batch:
            r = dict(r)
            xa, c = r.pop("xa", None), r.pop("contrib", None)
            r["variables"] = _por_variable(xa) if xa is not None else r.get("variables", "{}")
            r["contribuciones"] = _por_variable(c) if c is not None else r.get("contribuciones", "{}")
            r["razones"] = json.dumps(r["razones"], ensure_ascii=False)
            r["reglas"] = json.dumps(r["reglas"], ensure_ascii=False)
            r["reglas_ok"] = int(bool(r["reglas_ok"]))
            out.append(r)
        return out

    def _run(self):
        con = None
        while not (self._stop.is_set() and self.q.empty()):
            try:
                first = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            batch = [first]
            while len(batch) < 500:
                try:
                    batch.append(self.q.get_nowait())
                except queue.Empty:
                    break
            try:
                con = con or self.sink.connect()
                self.sink.write(con, self._prepare(batch))
            except Exception as e:  # la bitácora nunca debe tumbar la API
                print(f"[audit] error escribiendo {len(batch)} filas: {e}")
                self.dropped += len(batch)      # perdidas igual que con la cola llena: dispara la alerta (D2-11)
                con = None
            finally:
                for _ in batch:
                    self.q.task_done()

    def flush(self, timeout: float = 10.0) -> None:
        end = time.time() + timeout
        while self.q.unfinished_tasks and time.time() < end:
            time.sleep(0.05)

    def close(self):
        self.flush()
        self._stop.set()
        self.t.join(timeout=2)
