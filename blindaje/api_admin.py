"""Endpoints de la interfaz del administrador (web/, sección /app/admin).

El administrador supervisa y gobierna el motor: no revisa casos (separación de funciones; la revisión con la
cabecera X-Admin responde 403). Los cambios que relajan el control (umbrales, reglas, retiros de la lista
restrictiva) piden la aprobación de un segundo administrador.

Identidad: cabecera X-Admin (DEUDA CRÍTICA D2-01: reemplazar por el JWT de Supabase con rol administrador;
mientras tanto la API solo escucha en 127.0.0.1).
"""
from __future__ import annotations

import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from blindaje import config, simulacion
from blindaje.administracion import Administracion
from blindaje.api_analistas import _cola, _resumen_caso
from blindaje.cola import OPERACIONES, precision_reglas
from blindaje.configuracion import (
    CAMPANA_MAX_H,
    CONJUNTOS,
    PARAMETROS,
    UMBRALES,
    ConfigInvalida,
    Configurador,
    cambios,
    validar,
)
from blindaje.lista import DestinoNoListable, ListaRestrictiva
from blindaje.rules import RULE_ACCION, RULE_TEXT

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
    return {"vigentes": vigentes, "retirados": lst.retirados(), "total": len(vigentes)}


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
