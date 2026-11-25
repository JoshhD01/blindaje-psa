"""Endpoints de la interfaz del administrador (web/, sección /app/admin).

El administrador supervisa y gobierna el motor: no revisa casos (separación de funciones; la revisión con la
cabecera X-Admin responde 403). Los cambios que relajan el control (umbrales, reglas, retiros de la lista
restrictiva) piden la aprobación de un segundo administrador.

Identidad: cabecera X-Admin (DEUDA CRÍTICA D2-01: reemplazar por el JWT de Supabase con rol administrador;
mientras tanto la API solo escucha en 127.0.0.1).
"""
from __future__ import annotations

import json
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from blindaje import config, simulacion
from blindaje.administracion import Administracion
from blindaje.api_analistas import _cola, _evaluacion, _resumen_caso
from blindaje.api_analistas import caso as caso_analista
from blindaje.cola import MODALIDADES, OPERACIONES, precision_reglas
from blindaje.configuracion import (
    CAMPANA_MAX_H,
    CONJUNTOS,
    PARAMETROS,
    UMBRALES,
    ConfigInvalida,
    Configurador,
    cambios,
    validar,
    version_en_opa,
)
from blindaje.lista import DestinoNoListable, ListaRestrictiva
from blindaje.rules import RULE_ACCION, RULE_TEXT
from blindaje.variables import nombre

router = APIRouter(prefix="/v1/admin", tags=["administración"])


# ───────────── dependencias ─────────────

def administracion(request: Request) -> Administracion:
    audit = getattr(request.app.state.engine, "audit", None)
    if audit is None:
        raise HTTPException(503, "La API corre sin bitácora")
    return Administracion(audit.sink)


def administrador(x_admin: str | None = Header(default=None, max_length=80)) -> str:
    nombre = (x_admin or "").strip()
    if not nombre:
        raise HTTPException(401, "Falta la identidad del administrador (cabecera X-Admin)")
    return nombre


def configurador(request: Request) -> Configurador:
    c = getattr(request.app.state, "configurador", None)
    if c is None:
        raise HTTPException(503, "La API corre sin bitácora: la configuración no se puede administrar")
    return c


AdmDep = Annotated[Administracion, Depends(administracion)]
AdminDep = Annotated[str, Depends(administrador)]
ConfDep = Annotated[Configurador, Depends(configurador)]


class Configuracion(BaseModel):
    reglas: dict
    umbrales: dict


class Propuesta(BaseModel):
    tipo: Literal["config"] = "config"
    propuesta: Configuracion
    justificacion: str = Field(min_length=10, max_length=1000)


class Resolucion(BaseModel):
    comentario: str | None = Field(default=None, max_length=1000)


class Campana(BaseModel):
    propuesta: Configuracion
    horas: float = Field(gt=0, le=CAMPANA_MAX_H)
    motivo: str = Field(min_length=10, max_length=1000)


class RevisionCampana(BaseModel):
    nota: str = Field(min_length=5, max_length=1000)


def _validar(c: Configuracion) -> dict:
    try:
        return validar(c.model_dump())
    except ConfigInvalida as e:
        raise HTTPException(422, str(e)) from None


def _simular(c: dict, clave: str | None = None) -> dict | None:
    try:
        return simulacion.simular(c, clave)
    except simulacion.SimulacionNoDisponible:
        return None


# ───────────── resumen ─────────────

@router.get("/resumen")
def resumen(request: Request, adm: AdmDep, conf: ConfDep, _quien: AdminDep):
    engine = request.app.state.engine
    return {
        "motor": {"version_modelo": engine.scorer.version, "version_reglas": engine.rules.version,
                  "estado_vivo": engine.store.backend},
        "solicitudes_pendientes": [_con_cambios(s, conf) for s in adm.solicitudes(estado="pendiente")],
        "campana": _campana(conf.campana_activa()),
        "campanas_sin_revisar": [_campana(c) for c in conf.campanas_sin_revisar() if c.get("terminada_en")],
        "auditoria_reciente": adm.auditoria(limite=8),
    }


# ───────────── configuración: reglas y umbrales ─────────────

def _campana(v: dict | None) -> dict | None:
    if v is None:
        return None
    return {k: v.get(k) for k in ("id", "version", "creado_por", "creado_en", "vence_en", "motivo", "terminada_en",
                                  "terminada_por", "revisada_por", "revisada_en", "nota_revision", "base_id")}


def _con_cambios(s: dict, conf: Configurador) -> dict:
    """Solicitud de configuración con sus diferencias frente a la versión sobre la que se propuso."""
    if s["tipo"] == "config":
        base = conf.version(s["base_id"]) if s.get("base_id") else None
        s["cambios"] = cambios(base["config"], s["propuesta"]) if base else []
        activa = conf.activa()
        s["vigente"] = bool(activa and activa["id"] == s.get("base_id"))
    return s


@router.get("/config")
def ver_config(conf: ConfDep, _quien: AdminDep):
    activa = conf.activa()
    precision = precision_reglas(config.MODELS_DIR)
    inactivas = set(activa["config"]["reglas"].get("reglas_inactivas", [])) if activa else set()
    return {
        "activa": activa,
        "campana": _campana(conf.campana_activa()),
        "historial": [{k: v for k, v in f.items() if k != "config"} for f in conf.versiones()],
        "reglas": [{"id": r, "texto": t, "accion": RULE_ACCION.get(r), "precision_validacion": precision.get(r),
                    "activa": r not in inactivas,
                    "parametros": [k for k, m in {**PARAMETROS, **CONJUNTOS}.items() if m.get("regla") == r]}
                   for r, t in RULE_TEXT.items()],
        "parametros": PARAMETROS,
        "conjuntos": CONJUNTOS,
        "umbrales": UMBRALES,
        "campana_max_horas": CAMPANA_MAX_H,
        "simulacion_disponible": simulacion.disponible(),
        "simulacion_actual": _simular(activa["config"], activa["version"]) if activa else None,
    }


@router.post("/config/simular")
def simular(c: Configuracion, conf: ConfDep, _quien: AdminDep):
    """Diferencias con la versión activa y, si existe models/simulacion_agosto.pkl, sus métricas en agosto."""
    nueva = _validar(c)
    activa = conf.activa()
    disponible = simulacion.disponible()
    return {"actual": _simular(activa["config"], activa["version"]) if disponible else None,
            "propuesta": _simular(nueva) if disponible else None,
            "cambios": cambios(activa["config"], nueva),
            "nota": None if disponible else "Sin simulación: falta models/simulacion_agosto.pkl (python -m blindaje.train)",
            "ventana": "agosto de 2026 (calibración); septiembre–octubre no se usa para decidir"}


# ───────────── solicitudes con doble aprobación ─────────────

@router.get("/solicitudes")
def ver_solicitudes(adm: AdmDep, conf: ConfDep, _quien: AdminDep, estado: str = "", tipo: str = "",
                    limite: Annotated[int, Query(ge=1, le=500)] = 100):
    return {"solicitudes": [_con_cambios(s, conf) for s in adm.solicitudes(estado, tipo, limite=limite)]}


@router.post("/solicitudes")
def proponer(p: Propuesta, adm: AdmDep, conf: ConfDep, quien: AdminDep):
    nueva = _validar(p.propuesta)
    activa = conf.activa()
    if not cambios(activa["config"], nueva):
        raise HTTPException(422, "La propuesta es igual a la configuración activa")
    sim = _simular(nueva)
    id_ = adm.proponer("config", activa["version"], nueva, p.justificacion.strip(), quien, activa["id"], sim)
    adm.auditar(quien, "proponer_config", f"solicitud-{id_}", {"base": activa["version"]})
    return _con_cambios(adm.solicitud(id_), conf)


def _aprobar_config(s: dict, request: Request, quien: str) -> dict:
    conf: Configurador = request.app.state.configurador
    activa = conf.activa()
    if activa["id"] != s["base_id"]:
        raise HTTPException(409, "La configuración cambió desde que se propuso: recházala y vuelve a proponer "
                                 "sobre la versión activa")
    id_ = conf.registrar("admin", s["propuesta"], s["propuesto_por"], base_id=s["base_id"], aprobado_por=quien,
                         solicitud_id=s["id"], motivo=s["justificacion"])
    v = conf.activar(id_, quien)
    return {"version": v["version"], "aviso_disco": conf.aviso_disco}


def _aprobar_quitar_lista(s: dict, request: Request, quien: str) -> dict:
    destino = s["propuesta"]["destino"]
    request.app.state.lista.quitar(destino, quien, s["justificacion"])
    Administracion(request.app.state.engine.audit.sink).auditar(quien, "quitar_lista", destino,
                                                                 {"solicitud": s["id"], "propuso": s["propuesto_por"]})
    return {"destino": destino}


# Qué hace aprobar cada tipo de solicitud
APLICAR = {"config": _aprobar_config, "quitar_lista": _aprobar_quitar_lista}


@router.post("/solicitudes/{id_}/aprobar")
def aprobar(id_: int, r: Resolucion, request: Request, adm: AdmDep, quien: AdminDep):
    s = adm.solicitud(id_)
    if s is None:
        raise HTTPException(404, f"No existe la solicitud {id_}")
    if s["estado"] != "pendiente":
        raise HTTPException(409, f"La solicitud ya está {s['estado']}")
    if s["propuesto_por"] == quien:
        raise HTTPException(409, "Doble aprobación: la aprueba un administrador distinto al que la propuso")
    # Se cierra la solicitud antes de aplicar: si dos administradores aprueban a la vez, solo uno aplica
    if not adm.resolver(id_, "aprobada", quien, r.comentario):
        raise HTTPException(409, "Otro administrador resolvió la solicitud al mismo tiempo")
    try:
        resultado = APLICAR[s["tipo"]](s, request, quien)
    except HTTPException:
        adm.reabrir(id_)
        raise
    adm.auditar(quien, "aprobar_solicitud", f"solicitud-{id_}", {"tipo": s["tipo"], **resultado})
    return {"id": id_, "estado": "aprobada", **resultado}


@router.post("/solicitudes/{id_}/rechazar")
def rechazar(id_: int, r: Resolucion, adm: AdmDep, quien: AdminDep):
    s = adm.solicitud(id_)
    if s is None:
        raise HTTPException(404, f"No existe la solicitud {id_}")
    if not adm.resolver(id_, "rechazada", quien, r.comentario):
        raise HTTPException(409, f"La solicitud ya está {s['estado']}")
    adm.auditar(quien, "rechazar_solicitud", f"solicitud-{id_}", {"tipo": s["tipo"], "comentario": r.comentario})
    return {"id": id_, "estado": "rechazada"}


# ───────────── modo campaña ─────────────

@router.post("/campana")
def iniciar_campana(c: Campana, conf: ConfDep, quien: AdminDep):
    try:
        v = conf.iniciar_campana(_validar(c.propuesta), c.horas, c.motivo.strip(), quien)
    except ConfigInvalida as e:
        raise HTTPException(422, str(e)) from None
    return {"campana": _campana(conf.version(v["id"])), "aviso_disco": conf.aviso_disco}


@router.delete("/campana")
def terminar_campana(conf: ConfDep, quien: AdminDep):
    camp = conf.terminar_campana(quien)
    if camp is None:
        raise HTTPException(409, "No hay un modo campaña activo")
    return {"terminada": camp["version"], "activa": conf.activa()["version"]}


@router.post("/campana/{id_}/revisada")
def revisar_campana(id_: int, r: RevisionCampana, conf: ConfDep, quien: AdminDep):
    try:
        conf.revisar_campana(id_, quien, r.nota.strip())
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    except PermissionError as e:
        raise HTTPException(409, str(e)) from None
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from None
    return {"id": id_, "revisada_por": quien}


# ───────────── auditoría ─────────────

@router.get("/auditoria")
def auditoria(adm: AdmDep, _quien: AdminDep, quien: str = "", accion: str = "", objeto: str = "",
              limite: Annotated[int, Query(ge=1, le=1000)] = 300):
    return {"acciones": adm.acciones_auditadas(), "registros": adm.auditoria(quien, accion, objeto, limite)}



# ───────────── lista restrictiva ─────────────

def lista_dep(request: Request) -> ListaRestrictiva:
    lst = getattr(request.app.state, "lista", None)
    if lst is None:
        raise HTTPException(503, "La API corre sin bitácora: la lista no tiene registro")
    return lst


ListaDep = Annotated[ListaRestrictiva, Depends(lista_dep)]


class AgregarLista(BaseModel):
    destino: str = Field(min_length=3, max_length=40)
    motivo: str = Field(min_length=10, max_length=1000)
    vence_dias: int | None = Field(default=None, ge=1, le=365)


class QuitarLista(BaseModel):
    destino: str = Field(min_length=3, max_length=40)
    justificacion: str = Field(min_length=10, max_length=1000)


@router.get("/lista")
def ver_lista(lst: ListaDep, adm: AdmDep, _quien: AdminDep):
    pendientes = {s["objeto"]: s["id"] for s in adm.solicitudes(estado="pendiente", tipo="quitar_lista")}
    vigentes = lst.vigentes()
    for f in vigentes:
        f["retiro_pendiente"] = pendientes.get(f["destino"])
    return {"vigentes": vigentes, "retirados": lst.retirados(), "total": len(vigentes),
            "en_estado": sum(f["en_estado"] for f in vigentes), "sin_aplicar": lst.sin_aplicar()}


@router.post("/lista/reaplicar")
def reaplicar_lista(lst: ListaDep, adm: AdmDep, quien: AdminDep):
    """Tras recargar el snapshot (modo pruebas), vuelve a aplicar al motor lo que el registro tiene vigente."""
    destinos = lst.reaplicar()
    if destinos:
        adm.auditar(quien, "reaplicar_lista", f"{len(destinos)} destinos", {"destinos": destinos})
    return {"reaplicados": destinos}


@router.post("/lista")
def agregar_lista(a: AgregarLista, lst: ListaDep, adm: AdmDep, quien: AdminDep):
    vence = time.time() + a.vence_dias * 86_400 if a.vence_dias else None
    try:
        id_ = lst.agregar(a.destino, "manual", quien, a.motivo.strip(), vence_en=vence)
    except DestinoNoListable as e:
        raise HTTPException(422, str(e)) from None
    adm.auditar(quien, "agregar_lista", a.destino.strip().upper(), {"motivo": a.motivo, "vence_dias": a.vence_dias})
    return {"id": id_, "destino": a.destino.strip().upper(), "vence_en": vence}


@router.post("/lista/quitar")
def proponer_quitar(q: QuitarLista, lst: ListaDep, adm: AdmDep, quien: AdminDep):
    destino = q.destino.strip().upper()
    if not lst.en_lista(destino):
        raise HTTPException(404, f"{destino} no está en la lista restrictiva")
    if any(s["objeto"] == destino for s in adm.solicitudes(estado="pendiente", tipo="quitar_lista")):
        raise HTTPException(409, f"Ya hay una solicitud pendiente para quitar {destino}")
    id_ = adm.proponer("quitar_lista", destino, {"destino": destino}, q.justificacion.strip(), quien)
    adm.auditar(quien, "proponer_quitar_lista", destino, {"solicitud": id_})
    return adm.solicitud(id_)


# ───────────── equipo de analistas ─────────────

TRAMOS = [("menos de 1 h", 0, 1), ("1 a 6 h", 1, 6), ("6 a 24 h", 6, 24), ("más de 24 h", 24, None)]


class Asignacion(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)
    analista: str = Field(min_length=2, max_length=80)


class Devolucion(BaseModel):
    comentario: str = Field(min_length=10, max_length=1000)


@router.get("/equipo")
def equipo(adm: AdmDep, _quien: AdminDep, incluir_pruebas: bool = False,
           limite: Annotated[int, Query(ge=1, le=500)] = 50):
    analistas = adm.revisiones_por_analista(incluir_pruebas)
    pend = adm.pendientes_con_tiempo(incluir_pruebas)
    ahora = time.time()
    horas = ((ahora - pend["creado_en"]) / 3600)[pend["creado_en"] > 0] if len(pend) else pend.get("creado_en", [])
    por_tramo = [{"tramo": t, "casos": int(((horas >= a) & ((horas < b) if b else True)).sum()) if len(pend) else 0}
                 for t, a, b in TRAMOS]
    por_hora = [0] * 24
    for f in pend.get("fecha_hora", []):
        por_hora[int(str(f)[11:13])] += 1
    asignados = pend["asignado_a"].dropna().value_counts().to_dict() if len(pend) else {}
    nombres = {a["analista"] for a in analistas} | set(asignados)
    for a in analistas:
        a["asignados_pendientes"] = int(asignados.get(a["analista"], 0))
    analistas += [{"analista": n, "revisados": 0, "fraude_confirmado": 0, "legitima": 0, "bloqueos": 0,
                   "mediana_min": None, "ultima": None, "asignados_pendientes": int(asignados[n])}
                  for n in sorted(nombres - {a["analista"] for a in analistas})]
    cola = _cola(adm, incluir_pruebas)
    if len(cola):
        cola["asignado_a"] = cola["id_transaccion"].map(adm.asignaciones())
    return {
        "analistas": analistas,
        "pendientes": {"total": int(len(pend)), "sin_asignar": int(pend["asignado_a"].isna().sum()) if len(pend) else 0,
                       "por_antiguedad": por_tramo, "por_hora": por_hora,
                       "sin_tiempo": int((pend["creado_en"] <= 0).sum()) if len(pend) else 0},
        "cola": [_resumen_caso(r) for r in cola.head(limite).to_dict("records")] if len(cola) else [],
    }


@router.post("/asignaciones")
def asignar(a: Asignacion, adm: AdmDep, quien: AdminDep):
    pendientes = set(adm.pendientes_con_tiempo(True)["id_transaccion"])
    ids = [i.strip().upper() for i in a.ids]
    validos = [i for i in ids if i in pendientes]
    if not validos:
        raise HTTPException(422, "Ninguno de los casos está pendiente de revisión")
    adm.asignar(validos, a.analista.strip(), quien)
    adm.auditar(quien, "asignar", a.analista.strip(), {"casos": validos})
    return {"asignados": validos, "omitidos": [i for i in ids if i not in pendientes], "analista": a.analista.strip()}


@router.delete("/asignaciones/{id_transaccion}")
def desasignar(id_transaccion: str, adm: AdmDep, quien: AdminDep):
    id_ = id_transaccion.strip().upper()
    if not adm.desasignar(id_):
        raise HTTPException(404, f"{id_} no está asignado")
    adm.auditar(quien, "desasignar", id_)
    return {"desasignado": id_}


# ───────────── bloqueos de cuenta ─────────────

@router.get("/bloqueos")
def bloqueos(adm: AdmDep, _quien: AdminDep, incluir_pruebas: bool = False):
    abiertas = {d["id_transaccion"]: d for d in adm.devoluciones(True)}
    vigentes = adm.bloqueos(incluir_pruebas)
    for b in vigentes:
        b["devolucion"] = abiertas.get(b["id_transaccion"])
        b["operacion"] = OPERACIONES.get(b["tipo_operacion"], b["tipo_operacion"])
    return {"vigentes": vigentes, "devoluciones": adm.devoluciones(False)}


@router.post("/bloqueos/{id_transaccion}/devolver")
def devolver_bloqueo(id_transaccion: str, d: Devolucion, adm: AdmDep, quien: AdminDep):
    id_ = id_transaccion.strip().upper()
    if id_ not in {b["id_transaccion"] for b in adm.bloqueos(True)}:
        raise HTTPException(404, f"{id_} no tiene un bloqueo de cuenta vigente")
    if adm.devoluciones(True, id_):
        raise HTTPException(409, f"El bloqueo de {id_} ya está devuelto a revisión")
    adm.devolver(id_, quien, d.comentario.strip())
    adm.auditar(quien, "devolver_bloqueo", id_, {"comentario": d.comentario})
    return {"id_transaccion": id_, "devuelto_por": quien}


# ───────────── modelo y equidad ─────────────

def _json(ruta):
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None


@router.get("/modelo")
def modelo(_quien: AdminDep):
    rep = _json(config.MODELS_DIR / "report.json")
    if rep is None:
        raise HTTPException(409, "No hay un modelo entrenado: corre python -m blindaje.train")
    meta = _json(config.MODELS_DIR / "metadata.json") or {}
    base, esc, val = rep["linea_base_motor_actual_prueba"], rep["blindaje_prueba"], rep["blindaje_validacion"]
    equidad = rep.get("equidad_prueba", {})
    return {
        "version_modelo": rep["version_modelo"],
        "ventanas": rep["ventanas"],
        "puerta_de_calidad": rep["puerta_de_calidad"],
        "evaluacion": _evaluacion(),
        "prueba": {"motor_actual": base, "blindaje": esc["sandbox"], "solo_retener": esc["solo_retener"],
                   "friccion": esc["friccion"], "pr_auc": esc.get("pr_auc"), "decisiones": esc["decisiones"],
                   "prevalencia_real": esc.get("prevalencia_real")},
        "validacion": {"blindaje": val["sandbox"], "solo_retener": val["solo_retener"], "pr_auc": val.get("pr_auc")},
        "por_modalidad": [{"modalidad": MODALIDADES.get(m, m), "motor_actual_pct": base["por_modalidad_pct"].get(m),
                           "blindaje_pct": v} for m, v in esc["por_modalidad_detectado_pct"].items()],
        "equidad": {
            "criterio": equidad.get("criterio"),
            "tasa_general_legitimos_retenidos_pct": equidad.get("tasa_general_legitimos_retenidos_pct"),
            "dimensiones": [{"dimension": {"departamento": "Departamento", "rango_edad": "Rango de edad"}.get(k, k),
                             "grupos": v["grupos"], "marcados": v["marcados"]}
                            for k, v in equidad.items() if isinstance(v, dict) and "grupos" in v],
        },
        "importancia": [{"variable": k, "nombre": nombre(k), "ganancia": v}
                        for k, v in rep.get("importancia_variables", {}).items()],
        "precision_reglas": [{"id": r, "nombre": RULE_TEXT.get(r, r), **v}
                             for r, v in rep.get("precision_reglas_validacion", {}).items()],
        "excluidas": meta.get("excluidas_no_discriminacion", []),
        "arboles": meta.get("n_rounds"),
        "huella": meta.get("model_sha256"),
    }


# ───────────── operación del motor ─────────────

@router.get("/operacion")
def operacion(request: Request, adm: AdmDep, conf: ConfDep, _quien: AdminDep):
    engine = request.app.state.engine
    df = adm._consulta("SELECT creado_en, decision, latencia_ms, reglas_ok FROM decisiones WHERE creado_en > ?",
                       (time.time() - 86_400,))
    ventana = "últimas 24 horas"
    if df.empty:     # sin tráfico reciente (p. ej. una corrida del sandbox de otro día): el último día con decisiones
        ultimo = adm._consulta("SELECT MAX(creado_en) AS m FROM decisiones")["m"].iloc[0]
        if ultimo is not None and ultimo == ultimo:
            df = adm._consulta("SELECT creado_en, decision, latencia_ms, reglas_ok FROM decisiones WHERE creado_en > ?",
                               (float(ultimo) - 86_400,))
            ventana = "las 24 horas anteriores a la última decisión registrada"
    lat = df["latencia_ms"] if len(df) else None
    por_segundo = df["creado_en"].astype(int).value_counts() if len(df) else None
    horas = (df["creado_en"] // 3600).astype(int) if len(df) else None
    serie = []
    if horas is not None:
        for h, g in df.groupby(horas):
            serie.append({"hora": int(h) * 3600, "decisiones": int(len(g)),
                          "latencia_p99_ms": round(float(g["latencia_ms"].quantile(0.99)), 1)})
    reglas_backend = getattr(engine.rules, "backend", "python")
    return {
        "adaptadores": {"estado_vivo": engine.store.backend, "reglas": reglas_backend,
                        "bitacora": config.AUDIT_BACKEND, "workers_validos": engine.store.backend == "valkey"},
        "versiones": {"modelo": engine.scorer.version, "reglas": engine.rules.version,
                      "activa_en_base": (conf.activa() or {}).get("version"),
                      "opa": version_en_opa() if reglas_backend == "opa" else None},
        "bitacora_descartadas": getattr(engine.audit, "dropped", 0),
        "aviso_disco": conf.aviso_disco,
        "ventana": ventana,
        "decisiones": int(len(df)),
        "por_decision": df["decision"].value_counts().to_dict() if len(df) else {},
        "latencia_ms": {"p50": round(float(lat.quantile(0.5)), 2), "p95": round(float(lat.quantile(0.95)), 2),
                        "p99": round(float(lat.quantile(0.99)), 2), "max": round(float(lat.max()), 2)}
        if lat is not None else None,
        "pico_por_segundo": int(por_segundo.max()) if por_segundo is not None else 0,
        "sin_reglas_pct": round(100 * float((df["reglas_ok"] == 0).mean()), 3) if len(df) else 0.0,
        "serie": serie,
        "metas": {"latencia_ms": 300, "tps": 150},
        "grafana": config.GRAFANA_URL,
        "sincronizacion_s": config.ADMIN_SYNC_S,
    }


# ───────────── cumplimiento: búsqueda, expediente, hábeas data ─────────────

NO_PROCEDE = ("No procede la supresión: la bitácora de decisiones se conserva por obligación legal (SARLAFT e "
              "instrucciones de la Superintendencia Financiera sobre riesgo operacional). Se informa al titular qué "
              "datos se tienen y para qué.")


class Habeas(BaseModel):
    id_cliente: str = Field(min_length=2, max_length=40)
    tipo: Literal["consulta", "supresion"]
    recibida_en: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    respuesta: str | None = Field(default=None, max_length=2000)


def _decisiones_de(adm: Administracion, where: str, params: tuple, limite: int = 500) -> list[dict]:
    filas = adm._filas(
        "SELECT d.id_transaccion, d.fecha_hora, d.id_cliente, d.id_destino, d.tipo_operacion, d.monto_cop, "
        "d.decision, d.razones, d.reglas, d.version_modelo, d.version_reglas, e.etiqueta, e.analista, "
        "e.bloqueo_cuenta FROM decisiones d LEFT JOIN etiquetas e ON e.id_transaccion = d.id_transaccion "
        f"WHERE {where} ORDER BY d.fecha_hora DESC", params)[:limite]
    for f in filas:
        f["razones"] = json.loads(f.get("razones") or "[]")
        f["reglas"] = json.loads(f.get("reglas") or "[]")
        f["operacion"] = OPERACIONES.get(f["tipo_operacion"], f["tipo_operacion"])
        f["bloqueo_cuenta"] = bool(f.get("bloqueo_cuenta"))
    return filas


@router.get("/buscar")
def buscar(adm: AdmDep, _quien: AdminDep, texto: Annotated[str, Query(min_length=2, max_length=60)],
           limite: Annotated[int, Query(ge=1, le=500)] = 200):
    """Toda la bitácora (no solo la cola): operación, cliente o destino."""
    t = texto.strip().upper()
    filas = _decisiones_de(adm, "UPPER(d.id_transaccion) LIKE ? OR UPPER(d.id_cliente) = ? OR UPPER(d.id_destino) = ?",
                           (f"%{t}%", t, t), limite)
    return {"texto": t, "total": len(filas), "decisiones": filas}


@router.get("/expediente/{id_transaccion}")
def expediente(id_transaccion: str, request: Request, adm: AdmDep, quien: AdminDep):
    """Todo lo que justifica una decisión, para un auditor, la Superintendencia o la Fiscalía. Sin umbrales."""
    id_ = id_transaccion.strip().upper()
    detalle = caso_analista(id_, adm)          # mismo detalle que ve el analista (razones, reglas, SHAP)
    lista = getattr(request.app.state, "lista", None)
    en_lista = lista.en_lista(str(detalle["id_destino"])) if lista else None
    adm.auditar(quien, "ver_expediente", id_)
    return {
        **detalle,
        "destino_en_lista": en_lista,
        "lista": adm._filas("SELECT * FROM lista_restrictiva WHERE destino = ? ORDER BY creado_en",
                            (str(detalle["id_destino"]),)),
        "auditoria": [a for a in adm.auditoria(objeto=id_, limite=100) if a["accion"] != "ver_expediente"],
        "generado_por": quien,
        "generado_en": time.time(),
    }


@router.get("/habeas")
def ver_habeas(adm: AdmDep, _quien: AdminDep):
    return {"solicitudes": adm._filas("SELECT * FROM solicitudes_habeas ORDER BY creado_en DESC")}


@router.get("/habeas/{id_cliente}")
def consultar_habeas(id_cliente: str, request: Request, adm: AdmDep, quien: AdminDep):
    """Qué sabe BLINDAJE PSA de un cliente (Ley 1581): sus operaciones calificadas, revisiones y listas."""
    c = id_cliente.strip().upper()
    ops = _decisiones_de(adm, "UPPER(d.id_cliente) = ?", (c,), 5000)
    como_destino = adm._consulta("SELECT COUNT(*) AS n FROM decisiones WHERE UPPER(id_destino) = ?", (c,))["n"].iloc[0]
    lista = getattr(request.app.state, "lista", None)
    adm.auditar(quien, "consultar_habeas", c, {"operaciones": len(ops)})
    return {
        "id_cliente": c,
        "operaciones": ops,
        "resumen": {"operaciones": len(ops), "detenidas": sum(o["decision"] in ("retener", "rechazar") for o in ops),
                    "desafiadas": sum(o["decision"] == "desafiar" for o in ops),
                    "revisadas": sum(o["etiqueta"] is not None for o in ops),
                    "bloqueos": sum(o["bloqueo_cuenta"] for o in ops),
                    "como_destino": int(como_destino),
                    "en_lista_restrictiva": lista.en_lista(c) if lista else None},
        "solicitudes": adm._filas("SELECT * FROM solicitudes_habeas WHERE id_cliente = ? ORDER BY creado_en DESC", (c,)),
        "finalidad": "Prevenir el fraude antes de autorizar cada operación (Ley 1581 de 2012 y Ley 1266 de 2008). "
                     "No se usan departamento, edad, saldo en bruto ni tipo de cliente para decidir.",
        "generado_por": quien,
        "generado_en": time.time(),
    }


@router.post("/habeas")
def registrar_habeas(h: Habeas, adm: AdmDep, quien: AdminDep):
    c = h.id_cliente.strip().upper()
    respuesta = (h.respuesta or "").strip() or (NO_PROCEDE if h.tipo == "supresion" else
                                                 "Se entregó el reporte de los datos que tiene BLINDAJE PSA.")
    id_ = adm._insertar("INSERT INTO solicitudes_habeas (id_cliente, tipo, recibida_en, respuesta, registrada_por, "
                        "creado_en) VALUES (?, ?, ?, ?, ?, ?)", (c, h.tipo, h.recibida_en, respuesta, quien, time.time()))
    adm.auditar(quien, "registrar_habeas", c, {"tipo": h.tipo, "solicitud": id_})
    return {"id": id_, "id_cliente": c, "tipo": h.tipo, "respuesta": respuesta}
