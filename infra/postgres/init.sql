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

-- Administración (blindaje/administracion.py)
CREATE TABLE IF NOT EXISTS config_versiones (
  id SERIAL PRIMARY KEY,
  version TEXT,
  origen TEXT,
  reglas TEXT,
  umbrales TEXT,
  version_modelo TEXT,
  base_id INTEGER,
  creado_por TEXT,
  aprobado_por TEXT,
  solicitud_id INTEGER,
  motivo TEXT,
  creado_en DOUBLE PRECISION,
  vence_en DOUBLE PRECISION,
  activa INTEGER DEFAULT 0,
  terminada_en DOUBLE PRECISION,
  terminada_por TEXT,
  revisada_por TEXT,
  revisada_en DOUBLE PRECISION,
  nota_revision TEXT
);
CREATE TABLE IF NOT EXISTS solicitudes (
  id SERIAL PRIMARY KEY,
  tipo TEXT,
  objeto TEXT,
  propuesta TEXT,
  simulacion TEXT,
  base_id INTEGER,
  justificacion TEXT,
  propuesto_por TEXT,
  estado TEXT,
  resuelto_por TEXT,
  resuelto_en DOUBLE PRECISION,
  comentario TEXT,
  creado_en DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS lista_restrictiva (
  id SERIAL PRIMARY KEY,
  destino TEXT,
  origen TEXT,
  id_transaccion TEXT,
  agregado_por TEXT,
  motivo TEXT,
  creado_en DOUBLE PRECISION,
  vence_en DOUBLE PRECISION,
  quitado_en DOUBLE PRECISION,
  quitado_por TEXT,
  motivo_retiro TEXT
);
CREATE TABLE IF NOT EXISTS devoluciones (
  id SERIAL PRIMARY KEY,
  id_transaccion TEXT,
  admin TEXT,
  comentario TEXT,
  creado_en DOUBLE PRECISION,
  resuelto_por TEXT,
  resuelto_en DOUBLE PRECISION,
  resultado TEXT,
  nota TEXT
);
CREATE TABLE IF NOT EXISTS solicitudes_habeas (
  id SERIAL PRIMARY KEY,
  id_cliente TEXT,
  tipo TEXT,
  recibida_en TEXT,
  respuesta TEXT,
  registrada_por TEXT,
  creado_en DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS auditoria_admin (
  id SERIAL PRIMARY KEY,
  quien TEXT,
  rol TEXT,
  accion TEXT,
  objeto TEXT,
  detalle TEXT,
  creado_en DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS asignaciones (
  id_transaccion TEXT PRIMARY KEY,
  analista TEXT,
  asignado_por TEXT,
  creado_en DOUBLE PRECISION
);
