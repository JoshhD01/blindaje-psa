"""Endpoints de la interfaz del administrador (web/, sección /app/admin).

El administrador supervisa y gobierna el motor: no revisa casos (separación de funciones; la revisión con la
cabecera X-Admin responde 403). Los cambios que relajan el control (umbrales, reglas, retiros de la lista
restrictiva) piden la aprobación de un segundo administrador.

Identidad: cabecera X-Admin (DEUDA CRÍTICA D2-01: reemplazar por el JWT de Supabase con rol administrador;
mientras tanto la API solo escucha en 127.0.0.1).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from blindaje.administracion import Administracion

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


AdmDep = Annotated[Administracion, Depends(administracion)]
AdminDep = Annotated[str, Depends(administrador)]


# ───────────── resumen ─────────────

@router.get("/resumen")
def resumen(request: Request, adm: AdmDep, _quien: AdminDep):
    engine = request.app.state.engine
    return {
        "motor": {"version_modelo": engine.scorer.version, "version_reglas": engine.rules.version,
                  "estado_vivo": engine.store.backend},
        "auditoria_reciente": adm.auditoria(limite=8),
    }


# ───────────── auditoría ─────────────

@router.get("/auditoria")
def auditoria(adm: AdmDep, _quien: AdminDep, quien: str = "", accion: str = "", objeto: str = "",
              limite: Annotated[int, Query(ge=1, le=1000)] = 300):
    return {"acciones": adm.acciones_auditadas(), "registros": adm.auditoria(quien, accion, objeto, limite)}
