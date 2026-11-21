-- Bitácora de decisiones y etiquetas de analistas (mismo esquema que SQLite en blindaje/audit.py)
CREATE TABLE IF NOT EXISTS decisiones (
  id_transaccion TEXT PRIMARY KEY,
  fecha_hora TEXT,
  id_cliente TEXT,
  id_destino TEXT,
  tipo_operacion TEXT,
  monto_cop BIGINT,
  decision TEXT,
  nivel_modelo TEXT,
  puntaje DOUBLE PRECISION,
  razones TEXT,
  reglas TEXT,
  version_modelo TEXT,
  version_reglas TEXT,
  reglas_ok INTEGER,
  latencia_ms DOUBLE PRECISION,
  variables TEXT,
  contribuciones TEXT,
  creado_en DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS ix_decisiones_decision ON decisiones(decision);

CREATE TABLE IF NOT EXISTS etiquetas (
  id SERIAL PRIMARY KEY,
  id_transaccion TEXT,
  etiqueta TEXT,
  analista TEXT,
  bloqueo_cuenta INTEGER DEFAULT 0,
  nota TEXT,
  creado_en DOUBLE PRECISION
);
