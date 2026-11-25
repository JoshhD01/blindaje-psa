"""Endpoints del simulador del cliente (web/, ruta /app/cliente): la app de Yuma Pay dentro de un celular.

Solo existen con BLINDAJE_DEMO=1; sin la bandera responden 404, como una ruta inexistente. La operación del
cliente NO pasa por aquí: la web la manda a POST /v1/score como cualquier canal. Aquí solo vive lo que la demo
necesita alrededor: clientes y su perfil (sin departamento, edad ni tipo), escenarios sospechosos, la siembra de
antecedentes directo en el estado (sin calificarlos ni escribirlos en la bitácora) y el reinicio del estado.
"""
from __future__ import annotations

import random
import threading
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from blindaje import config, simulador
from blindaje.datos import epoch_of
from blindaje.features import TIPOS_DESTINO, TIPOS_OPERACION

FECHA_RE = r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"
MAX_ANTECEDENTES = 40


def activo() -> None:
    if not config.DEMO:
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(prefix="/v1/demo", tags=["simulador del cliente"], dependencies=[Depends(activo)],
                   include_in_schema=config.DEMO)


class Escenario(BaseModel):
    modalidad: Literal[tuple([*simulador.MODALIDADES, "sorprendeme"])]
    id_cliente: str | None = Field(default=None, max_length=20)


class EventoPrevio(BaseModel):
    tipo_evento: Literal["inicio_sesion", "registro_dispositivo", "cambio_clave", "cambio_sim_detectado"]
    id_dispositivo: str = Field(default="", max_length=40)
    resultado: Literal["exitoso", "fallido"] = "exitoso"


class OperacionPrevia(BaseModel):
    id_cliente: str = Field(max_length=20)
    tipo_operacion: Literal[tuple(TIPOS_OPERACION)]
    canal: Literal["app", "corresponsal", "cajero"] = "app"
    monto_cop: int = Field(ge=0)
    saldo_antes_cop: int
    id_destino: str = Field(max_length=40)
    tipo_destino: Literal[tuple(TIPOS_DESTINO)]
    destino_nuevo: Literal[0, 1]
    id_dispositivo: str = Field(max_length=40)
    dispositivo_nuevo: Literal[0, 1] = 0
    cambio_clave_24h: Literal[0, 1] = 0
    cambio_sim_48h: Literal[0, 1] = 0
    departamento_ip: str = ""
    ip_departamento_distinto: Literal[0, 1] = 0
    antiguedad_cuenta_dias: int = 1000


class EventoAntes(BaseModel):
    tipo: Literal["evento"]
    hace_s: int = Field(ge=0, le=47 * 3600)
    datos: EventoPrevio


class OperacionAntes(BaseModel):
    tipo: Literal["operacion"]
    hace_s: int = Field(ge=0, le=47 * 3600)
    datos: OperacionPrevia


# Se valida todo el lote antes de tocar el estado: o se siembra completo o nada (422)
Antecedente = Annotated[EventoAntes | OperacionAntes, Field(discriminator="tipo")]


class Siembra(BaseModel):
    id_cliente: str = Field(max_length=20)
    ahora: str = Field(pattern=FECHA_RE, description="Reloj de la demo en el envío (hora local del navegador)")
    antecedentes: list[Antecedente] = Field(max_length=MAX_ANTECEDENTES)


def precargar() -> None:
    """Lee los perfiles en segundo plano al arrancar (~2 s): la primera pantalla del simulador no espera."""
    def cargar():
        try:
            simulador.datos()
        except Exception as e:  # sin datos del caso: el simulador avisa al pedir un perfil
            print(f"[demo] no se pudieron cargar los perfiles: {e}")
    threading.Thread(target=cargar, name="demo-perfiles", daemon=True).start()


def con_datos() -> None:
    try:
        simulador.datos()
    except FileNotFoundError as e:
        raise HTTPException(503, "Faltan los datos del caso (BLINDAJE_DATA_DIR): el simulador usa clientes reales") from e


ConDatos = Depends(con_datos)


def _motor(request: Request):
    return request.app.state.engine


@router.get("/salud")
def salud(request: Request):
    e = _motor(request)
    return {"activo": True, "estado": e.store.backend, "modelo": e.scorer.version, "reglas": e.rules.version}


@router.get("/clientes", dependencies=[ConDatos])
def clientes(texto: Annotated[str, Query(max_length=20)] = "", limite: Annotated[int, Query(ge=1, le=50)] = 20):
    return {"clientes": simulador.clientes(texto, limite)}


@router.get("/clientes/azar", dependencies=[ConDatos])
def cliente_azar():
    try:
        cid = simulador.cliente_al_azar(random.Random())
    except simulador.SinCliente as e:
        raise HTTPException(409, str(e)) from e
    return simulador.perfil(cid)


@router.get("/clientes/{id_cliente}", dependencies=[ConDatos])
def perfil(id_cliente: str):
    p = simulador.perfil(id_cliente)
    if p is None:
        raise HTTPException(404, f"{id_cliente} no tiene historial antes del 1 de septiembre")
    return p


@router.get("/catalogo", dependencies=[ConDatos])
def catalogo():
    return simulador.catalogo()


@router.post("/escenario", dependencies=[ConDatos])
def escenario(e: Escenario, request: Request):
    motor = _motor(request)
    try:
        return simulador.escenario(e.modalidad, dict(motor.rules.cfg), motor.store.miembros_lista(),
                                   cliente=e.id_cliente)
    except simulador.SinCliente as err:
        raise HTTPException(409, str(err)) from err


@router.post("/sembrar")
def sembrar(s: Siembra, request: Request):
    """Aplica los antecedentes al estado vivo sin calificarlos: no van a la bitácora ni a la cola."""
    motor = _motor(request)
    ahora = datetime.fromisoformat(s.ahora)
    cliente = s.id_cliente.strip().upper()
    hechos = []
    # En orden de tiempo, del más antiguo al más reciente (así los recorta el estado)
    for a in sorted(s.antecedentes, key=lambda a: -a.hace_s):
        fecha = (ahora - timedelta(seconds=a.hace_s)).strftime("%Y-%m-%d %H:%M:%S")
        if a.tipo == "evento":
            ev = {**a.datos.model_dump(), "id_cliente": cliente, "fecha_hora": fecha}
            motor.store.update_event(ev, epoch_of(fecha))
            hechos.append({"tipo": "evento", "fecha_hora": fecha, "detalle": ev["tipo_evento"],
                           "resultado": ev["resultado"]})
        else:
            op = {**a.datos.model_dump(), "fecha_hora": fecha}
            motor.store.update_txn(op, epoch_of(fecha))
            hechos.append({"tipo": "operacion", "fecha_hora": fecha, "detalle": op["id_cliente"],
                           "destino": op["id_destino"], "monto_cop": op["monto_cop"]})
    return {"sembrados": len(hechos), "antecedentes": hechos}


@router.post("/reiniciar")
def reiniciar(request: Request):
    ok = _motor(request).reload_snapshot()
    return {"recargado": ok, "nota": None if ok else "no existe el snapshot: corre python -m blindaje.warm_state"}
