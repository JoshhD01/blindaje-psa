"""API de decisión de BLINDAJE PSA (FastAPI).

    uvicorn blindaje.api:app --port 8000

POST /v1/score     transacción (esquema Transaccion del sandbox) → decisión con puntaje y razones
POST /v1/eventos   eventos de sesión y dispositivo (uno o lista) → actualizan el estado vivo
POST /v1/lista     agrega un destino a la lista restrictiva (fraude confirmado por analista)
POST /v1/estado/recargar  vuelve al snapshot de warm_state (solo con BLINDAJE_MODO_PRUEBAS=1; si no, 404)
GET  /v1/salud     estado del servicio y adaptadores
/v1/demo/*         simulador del cliente (solo con BLINDAJE_DEMO=1; si no, 404) · blindaje/api_demo.py
GET  /metrics      métricas de Prometheus
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from blindaje import config
from blindaje.administracion import Administracion
from blindaje.api_admin import router as router_admin
from blindaje.api_analistas import router as router_analistas
from blindaje.api_demo import precargar as precargar_demo
from blindaje.api_demo import router as router_demo
from blindaje.audit import AuditLog
from blindaje.configuracion import Configurador
from blindaje.engine import BlindajeEngine
from blindaje.features import TIPOS_DESTINO, TIPOS_OPERACION
from blindaje.lista import ListaRestrictiva, listable
from blindaje.rules import RESPALDO

LAT = Histogram("blindaje_decision_seconds", "Latencia de la decisión",
                buckets=(.001, .0025, .005, .01, .025, .05, .1, .2, .3, .5, 1))
DEC = Counter("blindaje_decisiones_total", "Decisiones por tipo", ["decision"])
RULE_FAIL = Counter("blindaje_reglas_fallidas_total", "Decisiones tomadas sin reglas duras (ni OPA ni el respaldo)")
RULE_BACKUP = Counter("blindaje_reglas_respaldo_total", "Decisiones con las reglas en Python porque OPA no respondió")
EVENTS = Counter("blindaje_eventos_total", "Eventos de sesión aplicados al estado")


class Transaccion(BaseModel):
    id_transaccion: str
    fecha_hora: str = Field(pattern=r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
    id_cliente: str
    tipo_operacion: Literal[tuple(TIPOS_OPERACION)]
    canal: Literal["app", "corresponsal", "cajero"]
    monto_cop: int = Field(ge=0)
    saldo_antes_cop: int
    id_destino: str
    tipo_destino: Literal[tuple(TIPOS_DESTINO)]
    destino_nuevo: Literal[0, 1]
    id_dispositivo: str
    dispositivo_nuevo: Literal[0, 1]
    cambio_clave_24h: Literal[0, 1]
    cambio_sim_48h: Literal[0, 1]
    departamento_ip: str = ""            # se recibe pero NO se usa (no discriminación)
    ip_departamento_distinto: Literal[0, 1]
    antiguedad_cuenta_dias: int


class Evento(BaseModel):
    id_evento: str = ""
    fecha_hora: str = Field(pattern=r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
    id_cliente: str
    tipo_evento: Literal["inicio_sesion", "registro_dispositivo", "cambio_clave", "cambio_sim_detectado"]
    id_dispositivo: str = ""
    sistema_operativo: str = ""
    departamento_ip: str = ""
    resultado: Literal["exitoso", "fallido"] = "exitoso"


class Decision(BaseModel):
    id_transaccion: str
    decision: Literal["aprobar", "desafiar", "retener", "rechazar"]
    puntaje: float
    nivel_modelo: str
    razones: list[str]
    reglas_activadas: list[str]
    mensaje_cliente: str
    version_modelo: str
    version_reglas: str
    reglas_ok: bool
    latencia_ms: float


class Lista(BaseModel):
    destino: str


engine: BlindajeEngine | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global engine
    audit = AuditLog()
    engine = BlindajeEngine(audit=audit)
    _app.state.engine = engine
    # Administración: la versión activa de reglas y umbrales vive en la base (blindaje/configuracion.py)
    conf = Configurador(Administracion(audit.sink), engine)
    try:
        conf.sincronizar()
    except Exception as e:  # la API decide igual con la configuración de los archivos
        print(f"[admin] no se pudo sincronizar la configuración al arrancar: {e}")
    lista_ = ListaRestrictiva(conf.adm, engine)
    conf.tareas.append(lista_.vencer)
    conf.iniciar(config.ADMIN_SYNC_S)
    _app.state.configurador = conf
    _app.state.lista = lista_
    if config.DEMO:
        precargar_demo()
    print(f"BLINDAJE PSA listo · modelo {engine.scorer.version} · estado {engine.store.backend} · "
          f"reglas {engine.rules.version}")
    yield
    conf.detener()
    audit.close()


app = FastAPI(title="BLINDAJE PSA · API de decisión", version="1.0.0", lifespan=lifespan,
              description="Califica cada operación ANTES de autorizarla. Nunca bloquea cuentas: "
                          "el bloqueo definitivo lo decide un analista.")


@app.post("/v1/score", response_model=Decision)
async def score(t: Transaccion):
    # Trabajo de CPU de ~5 ms: se ejecuta en el event loop, en serie. Con hilos, el GIL y el cambio de
    # contexto multiplicaban la latencia bajo carga. Para escalar se agregan procesos (ver deudas.md).
    with LAT.time():
        out = engine.score(t.model_dump())
    DEC.labels(out["decision"]).inc()
    if not out["reglas_ok"]:
        RULE_FAIL.inc()
    elif out["version_reglas"].startswith(RESPALDO):
        RULE_BACKUP.inc()
    return out


@app.post("/v1/eventos")
async def eventos(evs: Evento | list[Evento]):
    lst = evs if isinstance(evs, list) else [evs]
    for e in lst:
        engine.event(e.model_dump())
    EVENTS.inc(len(lst))
    return {"aplicados": len(lst)}


@app.post("/v1/lista")
async def lista(item: Lista):
    # Solo cuentas y comercios (datos.LISTABLE_RE), con o sin bitácora: un cajero o un corresponsal en la lista
    # bloquearía a todos sus clientes. Antes un destino no listable entraba directo al estado y sin registro.
    destino = item.destino.strip().upper()
    if not listable(destino):
        raise HTTPException(422, f"{destino} no es una cuenta ni un comercio: no entra a la lista restrictiva")
    registro = getattr(app.state, "lista", None)
    if registro is not None:
        registro.agregar(destino, "api", "api")            # queda en el registro de la administración
    else:
        engine.lista(destino)
    return {"agregado": destino}


@app.post("/v1/estado/recargar", include_in_schema=config.MODO_PRUEBAS)
def recargar():
    """Solo para pruebas con el sandbox: vuelve al estado cargado por warm_state."""
    if not config.MODO_PRUEBAS:
        # Igual que una ruta inexistente: fuera del modo pruebas el endpoint no existe.
        raise HTTPException(status_code=404, detail="Not Found")
    ok = engine.reload_snapshot()
    return {"recargado": ok, "nota": None if ok else "no existe el snapshot: corre python -m blindaje.warm_state"}


@app.get("/v1/salud")
def salud():
    return {"estado": "ok", "version_modelo": engine.scorer.version, "estado_vivo": engine.store.backend,
            "reglas": engine.rules.version, "bitacora_descartadas": engine.audit.dropped if engine.audit else 0}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ───────────── Interfaz de analistas, del administrador y simulador del cliente (web/) ─────────────
app.include_router(router_analistas)
app.include_router(router_admin)
app.include_router(router_demo)

WEB = config.ROOT / "web" / "dist"


@app.get("/app/{ruta:path}", include_in_schema=False)
def interfaz_web(ruta: str = ""):
    """Sirve la web compilada (npm run build en web/). Toda ruta desconocida devuelve index.html (rutas del cliente)."""
    if not WEB.exists():
        raise HTTPException(404, "La interfaz no está compilada: cd web && npm install && npm run build")
    archivo = (WEB / ruta).resolve()
    if ruta and archivo.is_file() and WEB.resolve() in archivo.parents:
        return FileResponse(archivo)
    return FileResponse(WEB / "index.html")
