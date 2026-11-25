"""Configuración central de BLINDAJE PSA: rutas, ventanas de tiempo y adaptadores."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASE_DIR = ROOT / "Caso_de_estudio_Yuma_Pay"
DATA_DIR = Path(os.getenv("BLINDAJE_DATA_DIR", CASE_DIR / "03_Datos"))
MODELS_DIR = Path(os.getenv("BLINDAJE_MODELS_DIR", ROOT / "models"))
POLICIES_DIR = Path(os.getenv("BLINDAJE_POLICIES_DIR", ROOT / "policies"))
CONFIG_DIR = ROOT / "config"


def _load_dotenv() -> None:
    """Carga .env si existe (sin dependencias externas). No pisa variables ya definidas."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

# Split temporal (sin información del futuro)
TRAIN_END = "2026-08-01 00:00:00"   # entrenamiento: mayo a julio
VALID_END = "2026-09-01 00:00:00"   # validación: agosto. Prueba: septiembre y octubre

# Adaptadores
STATE_BACKEND = os.getenv("BLINDAJE_STATE", "memory")      # memory | valkey
RULES_BACKEND = os.getenv("BLINDAJE_RULES", "python")      # python | opa
AUDIT_BACKEND = os.getenv("BLINDAJE_AUDIT", "sqlite")      # sqlite | postgres
VALKEY_URL = os.getenv("VALKEY_URL", "redis://127.0.0.1:6379/0")
OPA_URL = os.getenv("OPA_URL", "http://127.0.0.1:8181/v1/data/blindaje/decision")
OPA_TIMEOUT_S = float(os.getenv("OPA_TIMEOUT_S", "0.05"))
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://blindaje:blindaje@127.0.0.1:15432/blindaje")
SQLITE_PATH = Path(os.getenv("BLINDAJE_SQLITE", ROOT / "data" / "blindaje.db"))
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "127.0.0.1:29092")
SANDBOX_URL = os.getenv("SANDBOX_URL", "http://127.0.0.1:8080")
API_URL = os.getenv("BLINDAJE_API_URL", "http://127.0.0.1:8000")
# Modo pruebas: habilita POST /v1/estado/recargar (repetir corridas contra el sandbox). Apagado por defecto:
# en un piloto o en producción reiniciar el estado vivo desde la red no debe ser posible.
MODO_PRUEBAS = os.getenv("BLINDAJE_MODO_PRUEBAS", "0") == "1"
# Simulador del cliente (/app/cliente y /v1/demo/*): perfiles de clientes y siembra de antecedentes en el estado.
# Apagado por defecto: solo para demostraciones; sin la bandera las rutas responden 404.
DEMO = os.getenv("BLINDAJE_DEMO", "0") == "1"
# Administración: cada cuántos segundos cada proceso sincroniza la configuración activa, vence campañas y
# entradas de la lista restrictiva (0 apaga el hilo; las pruebas llaman a la sincronización a mano).
ADMIN_SYNC_S = float(os.getenv("BLINDAJE_ADMIN_SYNC_S", "5"))
GRAFANA_URL = os.getenv("BLINDAJE_GRAFANA_URL", "http://127.0.0.1:3000")

# Prevalencia real del caso (≈ 1 de cada 10.000) y volumen diario, para proyecciones honestas
REAL_PREVALENCE = 1 / 10_000
REAL_DAILY_TXNS = 1_800_000
