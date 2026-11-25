"""Endpoints de la interfaz de analistas (web/): resumen, cola, detalle, revisión, historial y guía.

    GET  /v1/analista/resumen            métricas del motor por periodo (hoy, semana, mes, todo), cola y revisiones
    GET  /v1/analista/casos              cola priorizada con filtros y conteos
    GET  /v1/analista/casos/{id}         detalle de una decisión: razones, reglas, variables y SHAP
    POST /v1/analista/casos/{id}/revision  legítima o fraude confirmado (con bloqueo opcional)
    POST /v1/analista/casos/{id}/bloqueo   bloqueo devuelto por la administración: revertir o mantener
    GET  /v1/analista/revisados          historial de revisiones
    GET  /v1/analista/glosario           guía: decisiones, orígenes, reglas y variables

Identidad del analista: por ahora la cabecera X-Analista (DEUDA CRÍTICA D2-01: reemplazar por el JWT de Supabase
con rol analista; mientras tanto la API solo escucha en 127.0.0.1).
"""
from __future__ import annotations

import json
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from blindaje import config, metricas
from blindaje.administracion import Administracion
from blindaje.bitacora import (
    Bitacora,
    CasoNoEncontrado,
    CasoNoRevisable,
    CasoYaRevisado,
    MismoAnalista,
    SinDevolucion,
    razones_frecuentes,
)
from blindaje.cola import (
    DECISIONES,
    MODALIDADES,
    OPERACIONES,
    ORIGENES,
    es_simulador,
    filtrar,
    precision_reglas,
    preparar,
    riesgo,
)
from blindaje.cola import origen as origen_de
from blindaje.datos import LISTABLE_RE
from blindaje.rules import RULE_ACCION, RULE_TEXT
from blindaje.variables import GRUPOS, etiqueta, grupo, nombre, valor

router = APIRouter(prefix="/v1/analista", tags=["analistas"])

DESCRIPCION_DECISION = {
    "aprobar": "La operación sigue sin fricción para el cliente.",
    "desafiar": "Se le pide al cliente confirmar con la biometría de la app. No llega a la cola de analistas.",
    "retener": "La operación se detiene hasta que un analista la revise. El dinero sigue en la cuenta del cliente.",
    "rechazar": "El destino fue reportado por fraude confirmado: la operación no se hace. El analista confirma.",
}
DESCRIPCION_ORIGEN = {
    "modelo": "El modelo por sí solo detenía la operación y no se activó ninguna regla.",
    "reglas": "El modelo la habría dejado pasar (o solo desafiar); una regla dura la detuvo.",
    "modelo y reglas": "El modelo ya la detenía y además se activaron reglas que lo confirman.",
    "reglas (registro sin nivel)": "Registro anterior a que se guardara el nivel del modelo; se activaron reglas.",
}


# ───────────── dependencias ─────────────

def bitacora(request: Request) -> Bitacora:
    audit = getattr(request.app.state.engine, "audit", None)
    if audit is None:
        raise HTTPException(503, "La API corre sin bitácora")
    return Bitacora(audit.sink)


def analista(x_analista: str | None = Header(default=None, max_length=80)) -> str:
    nombre_ = (x_analista or "").strip()
    if not nombre_:
        raise HTTPException(401, "Falta la identidad del analista (cabecera X-Analista)")
    return nombre_


BitacoraDep = Annotated[Bitacora, Depends(bitacora)]
AnalistaDep = Annotated[str, Depends(analista)]


def _evaluacion() -> dict | None:
    rep_p, sb_p = config.MODELS_DIR / "report.json", config.MODELS_DIR / "sandbox_metrics.json"
    if not rep_p.exists():
        return None
    rep = json.loads(rep_p.read_text(encoding="utf-8"))
    base, esc = rep["linea_base_motor_actual_prueba"], rep["blindaje_prueba"]
    sb = json.loads(sb_p.read_text(encoding="utf-8")) if sb_p.exists() else None
    oficial = sb if sb and sb.get("corrida", "completa") == "completa" else None
    fuente = oficial or esc["sandbox"]
    return {
        "ventana": rep["ventanas"]["prueba"],
        "medido_por": "sandbox oficial" if oficial else "reporte de entrenamiento",
        "motor_actual": {"falsos_positivos_pct": base["falsos_positivos_pct"],
                         "fraude_detectado_pct": base["fraude_detectado_pct"],
                         "monto_protegido_pct": base["monto_fraude_protegido_pct"],
                         "alertas": base["marcadas"], "operaciones": base["operaciones"]},
        "blindaje": {"falsos_positivos_pct": fuente["falsos_positivos_pct"],
                     "fraude_detectado_pct": fuente["fraude_detectado_pct"],
                     "monto_protegido_pct": fuente["monto_fraude_protegido_pct"],
                     "alertas": esc["solo_retener"]["alertas_a_analista"], "operaciones": esc["operaciones"],
                     "fraudes": esc["fraudes"],
                     "latencia_p99_ms": oficial.get("latencia_ms_p99") if oficial else None},
        "por_modalidad": [{"modalidad": MODALIDADES.get(m, m), "motor_actual_pct": base["por_modalidad_pct"].get(m),
                           "blindaje_pct": v} for m, v in esc["por_modalidad_detectado_pct"].items()],
        "friccion": esc["friccion"],
        "modelo": rep["version_modelo"],
    }


def _cola(bit: Bitacora, incluir_pruebas: bool):
    return preparar(bit.pendientes(incluir_pruebas), precision_reglas(config.MODELS_DIR))


def _resumen_caso(r: dict) -> dict:
    return {"id_transaccion": r["id_transaccion"], "fecha_hora": r["fecha_hora"], "id_cliente": r["id_cliente"],
            "id_destino": r["id_destino"], "tipo_operacion": r["tipo_operacion"], "operacion": r["operacion"],
            "monto_cop": int(r["monto_cop"]), "decision": r["decision"],
            "nivel_modelo": r["nivel_modelo"] if isinstance(r["nivel_modelo"], str) else None,
            "puntaje": round(float(r["puntaje"]), 4), "riesgo": round(float(r["riesgo"]), 4),
            "prioridad": round(float(r["prioridad"])), "origen": r["origen"], "razones": r["razones_l"],
            "reglas": r["reglas_l"], "asignado_a": r.get("asignado_a") if isinstance(r.get("asignado_a"), str) else None,
            "simulador": es_simulador(r["id_transaccion"])}


# ───────────── endpoints ─────────────

@router.get("/resumen")
def resumen(bit: BitacoraDep, incluir_pruebas: bool = False,
            periodo: Literal["hoy", "semana", "mes", "todo"] = "todo", fresco: bool = False):
    cola = _cola(bit, incluir_pruebas)
    todas = bit.decisiones(incluir_pruebas, fresco=fresco)
    revisiones = bit.revisiones_con_fecha(incluir_pruebas)
    v = metricas.ventana(todas["fecha_hora"], periodo)
    if v is None:
        actual = anterior = None
        motor, motor_ant, serie, comp, rev_periodo = metricas.totales(todas), None, [], None, None
    else:
        actual = metricas.recortar(todas, v["desde"], v["hasta"])
        anterior = metricas.recortar(todas, v["anterior"]["desde"], v["anterior"]["hasta"]) if v["anterior"] else None
        motor = metricas.totales(actual)
        motor_ant = metricas.totales(anterior) if anterior is not None else None
        serie = metricas.serie(actual, v)
        comp = metricas.comportamiento(actual, anterior)
        rev_periodo = {"actual": metricas.revisiones_en(revisiones, v["desde"], v["hasta"]),
                       "anterior": metricas.revisiones_en(revisiones, v["anterior"]["desde"], v["anterior"]["hasta"])
                       if v["anterior"] else None}
    for t in (comp or {}).get("por_tipo", []):
        t["operacion"] = OPERACIONES.get(t["tipo"], t["tipo"])
    return {
        "periodo": v,
        "cola": {"pendientes": int(len(cola)),
                 "retener": int((cola["decision"] == "retener").sum()) if len(cola) else 0,
                 "rechazar": int((cola["decision"] == "rechazar").sum()) if len(cola) else 0,
                 "monto_cop": int(cola["monto_cop"].sum()) if len(cola) else 0,
                 "monto_en_riesgo_cop": int(round(cola["prioridad"].sum())) if len(cola) else 0,
                 "por_origen": {o: int((cola["origen"] == o).sum()) for o in ORIGENES
                                if len(cola) and (cola["origen"] == o).any()},
                 "razones_frecuentes": razones_frecuentes(cola),
                 "primeros": [_resumen_caso(r) for r in cola.head(5).to_dict("records")]},
        "revisiones": bit.conteo_etiquetas(incluir_pruebas),
        "revisiones_periodo": rev_periodo,
        "motor": motor,
        "motor_anterior": motor_ant,
        "serie": serie,
        "comportamiento": comp,
        "evaluacion": _evaluacion(),
    }


@router.get("/casos")
def casos(bit: BitacoraDep,
          decision: Annotated[list[Literal["retener", "rechazar"]], Query()] = [],  # noqa: B006 — FastAPI copia el valor
          tipo: Annotated[list[str], Query()] = [],  # noqa: B006
          monto_min: Annotated[int, Query(ge=0)] = 0,
          texto: Annotated[str, Query(max_length=60)] = "",
          origen: str = "todos",
          incluir_pruebas: bool = False,
          limite: Annotated[int, Query(ge=1, le=500)] = 50,
          desde: Annotated[int, Query(ge=0)] = 0,
          asignados: bool = False,
          x_analista: str | None = Header(default=None, max_length=80)):
    yo = (x_analista or "").strip()
    cola = _cola(bit, incluir_pruebas)
    asig = bit.asignaciones()
    cola["asignado_a"] = cola["id_transaccion"].map(asig) if len(cola) else None
    mios = int((cola["asignado_a"] == yo).sum()) if len(cola) and yo else 0
    devueltos = bit.devoluciones()
    if asignados:
        cola = cola[cola["asignado_a"] == yo].reset_index(drop=True) if len(cola) else cola
    if cola.empty:
        return {"total": 0, "conteos": {"todos": 0, "retener": 0, "rechazar": 0}, "origenes": [], "tipos": [],
                "casos": [], "asignados_a_mi": mios, "bloqueos_devueltos": devueltos}
    # Los conteos de las tarjetas siguen todos los filtros salvo el de decisión (son ese filtro)
    sin_decision = filtrar(cola, None, [OPERACIONES.get(t, t) for t in tipo], monto_min, texto, origen)
    vista = filtrar(cola, [DECISIONES[d] for d in decision] or None, [OPERACIONES.get(t, t) for t in tipo],
                    monto_min, texto, origen)
    return {
        "total": int(len(vista)),
        "conteos": {"todos": int(len(sin_decision)),
                    "retener": int((sin_decision["decision"] == "retener").sum()),
                    "rechazar": int((sin_decision["decision"] == "rechazar").sum())},
        "origenes": sorted(cola["origen"].unique().tolist()),
        "tipos": sorted(cola["tipo_operacion"].unique().tolist()),
        "casos": [_resumen_caso(r) for r in vista.iloc[desde:desde + limite].to_dict("records")],
        "asignados_a_mi": mios,
        "bloqueos_devueltos": devueltos,
    }


@router.get("/casos/{id_transaccion}")
def caso(id_transaccion: str, bit: BitacoraDep):
    d = bit.decision(id_transaccion.strip().upper())
    if d is None:
        raise HTTPException(404, f"{id_transaccion} no está en la bitácora")
    precision = precision_reglas(config.MODELS_DIR)
    variables, contrib = d["variables"], d["contribuciones"]
    orden = sorted((k for k, v in contrib.items() if v), key=lambda k: -abs(contrib[k]))
    return {
        **{k: d[k] for k in ("id_transaccion", "fecha_hora", "id_cliente", "id_destino", "tipo_operacion",
                             "decision", "nivel_modelo", "razones", "version_modelo", "version_reglas",
                             "reglas_ok")},
        "operacion": OPERACIONES.get(d["tipo_operacion"], d["tipo_operacion"]),
        "monto_cop": int(d["monto_cop"]), "puntaje": round(float(d["puntaje"]), 4),
        "latencia_ms": round(float(d["latencia_ms"]), 2),
        "origen": origen_de(d["decision"], d["nivel_modelo"], d["reglas"]) if d["decision"] in ("retener", "rechazar")
        else None,
        "riesgo": round(riesgo(d["puntaje"], d["reglas"], precision), 4),
        "reglas": [{"id": r, "texto": RULE_TEXT.get(r, r), "accion": RULE_ACCION.get(r),
                    "precision_validacion": precision.get(r)} for r in d["reglas"]],
        "contribuciones": [{"variable": k, "etiqueta": etiqueta(k, variables[k]) if k in variables else nombre(k),
                            "contribucion": round(float(contrib[k]), 4)} for k in orden[:12]],
        "variables": [{"variable": k, "nombre": nombre(k), "grupo": grupo(k), "valor": valor(k, v),
                       "crudo": v, "contribucion": round(float(contrib.get(k, 0.0)), 4)}
                      for k, v in variables.items()],
        "revisiones": bit.etiquetas_de(d["id_transaccion"]),
        "revisable": d["decision"] in ("retener", "rechazar"),
        "simulador": es_simulador(d["id_transaccion"]),
        "asignado_a": bit.asignaciones().get(d["id_transaccion"]),
        "devoluciones": bit.devoluciones(False, d["id_transaccion"]),
    }


class Revision(BaseModel):
    etiqueta: Literal["legitima", "fraude_confirmado"]
    bloquear_cuenta: bool = False
    confirmacion: bool = Field(default=False, description="El analista contactó al cliente o tiene evidencia")
    nota: str | None = Field(default=None, max_length=500)


@router.post("/casos/{id_transaccion}/revision")
def revisar(id_transaccion: str, rev: Revision, request: Request, quien: AnalistaDep, bit: BitacoraDep,
            x_admin: str | None = Header(default=None, max_length=80)):
    if (x_admin or "").strip():
        # Separación de funciones: el administrador supervisa y gobierna el motor, no revisa casos.
        raise HTTPException(403, "El administrador no revisa casos: la revisión la hace un analista")
    if rev.bloquear_cuenta and not (rev.etiqueta == "fraude_confirmado" and rev.confirmacion):
        raise HTTPException(422, "Bloquear la cuenta exige fraude confirmado y la confirmación del analista")
    try:
        caso_ = bit.etiquetar(id_transaccion.strip().upper(), rev.etiqueta, quien, rev.bloquear_cuenta, rev.nota)
    except CasoNoEncontrado:
        raise HTTPException(404, f"{id_transaccion} no está en la bitácora") from None
    except CasoNoRevisable as e:
        raise HTTPException(409, str(e)) from None
    except CasoYaRevisado:
        raise HTTPException(409, f"{id_transaccion} ya fue revisado") from None
    # Solo las cuentas y los comercios entran a la lista restrictiva: nunca un cajero o un corresponsal
    # (bloquearía los retiros de todos los clientes en ese punto).
    destino = str(caso_["id_destino"])
    a_lista = rev.etiqueta == "fraude_confirmado" and re.match(LISTABLE_RE, destino) is not None
    if a_lista:
        registro = getattr(request.app.state, "lista", None)
        if registro is not None:
            registro.agregar(destino, "caso", quien, rev.nota, caso_["id_transaccion"])
        else:
            request.app.state.engine.lista(destino)
    return {"id_transaccion": caso_["id_transaccion"], "etiqueta": rev.etiqueta, "analista": quien,
            "bloqueo_cuenta": rev.bloquear_cuenta, "id_cliente": caso_["id_cliente"],
            "destino_en_lista": destino if a_lista else None}


class DecisionBloqueo(BaseModel):
    accion: Literal["revertir", "mantener"]
    nota: str = Field(min_length=5, max_length=500)


@router.post("/casos/{id_transaccion}/bloqueo")
def resolver_bloqueo(id_transaccion: str, d: DecisionBloqueo, quien: AnalistaDep, bit: BitacoraDep,
                     x_admin: str | None = Header(default=None, max_length=80)):
    """Bloqueo devuelto por la administración: un analista distinto al que bloqueó lo revierte o lo mantiene."""
    if (x_admin or "").strip():
        raise HTTPException(403, "El administrador no revisa casos: la revisión la hace un analista")
    id_ = id_transaccion.strip().upper()
    resultado = "revertido" if d.accion == "revertir" else "mantenido"
    try:
        dv = bit.resolver_bloqueo(id_, quien, resultado, d.nota)
    except SinDevolucion:
        raise HTTPException(409, f"{id_} no tiene un bloqueo devuelto a revisión") from None
    except MismoAnalista as e:
        raise HTTPException(409, str(e)) from None
    Administracion(bit.sink).auditar(quien, "revertir_bloqueo" if d.accion == "revertir" else "mantener_bloqueo",
                                     id_, {"nota": d.nota, "devuelto_por": dv["admin"]}, rol="analista")
    return {"id_transaccion": id_, "resultado": resultado, "analista": quien}


@router.get("/revisados")
def revisados(bit: BitacoraDep, incluir_pruebas: bool = False,
              limite: Annotated[int, Query(ge=1, le=1000)] = 200):
    filas = bit.revisados(incluir_pruebas, limite)
    for f in filas:
        f["operacion"] = OPERACIONES.get(f["tipo_operacion"], f["tipo_operacion"])
        f["simulador"] = es_simulador(f["id_transaccion"])
    return {"total": len(filas), "revisados": filas}


@router.get("/glosario")
def glosario():
    precision = precision_reglas(config.MODELS_DIR)
    return {
        "decisiones": [{"id": k, "nombre": v, "descripcion": DESCRIPCION_DECISION[k]} for k, v in DECISIONES.items()],
        "origenes": [{"id": o, "descripcion": DESCRIPCION_ORIGEN[o]} for o in ORIGENES],
        "reglas": [{"id": r, "texto": t, "accion": RULE_ACCION.get(r), "precision_validacion": precision.get(r)}
                   for r, t in RULE_TEXT.items()],
        "grupos": [{"grupo": g, "variables": [{"variable": v, "nombre": nombre(v)} for v in vs]}
                   for g, vs in GRUPOS.items()],
        "operaciones": [{"id": k, "nombre": v} for k, v in OPERACIONES.items()],
    }
