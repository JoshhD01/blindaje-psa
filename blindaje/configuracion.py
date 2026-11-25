"""Versiones de la configuración del motor: parámetros de las reglas duras y umbrales del modelo.

Una configuración es {"reglas": blindaje_cfg (sin version), "umbrales": {"retener", "desafiar"}}. La fuente de verdad
es la tabla config_versiones (una sola activa); policies/data.json y models/thresholds.json son su copia en disco
para que el motor arranque igual aunque la base no responda. Los umbrales se aplican a la probabilidad CRUDA.

- Un cambio normal lo propone un administrador y lo aprueba otro (solicitudes, blindaje/api_admin.py).
- El modo campaña lo activa un solo administrador, solo si endurece, por 24 h como máximo, y vuelve solo.
- Un reentrenamiento (otra version_modelo) registra la configuración de los archivos como nueva base: los umbrales
  dependen del modelo.

Confidencial: los valores solo salen por /v1/admin/config; el expediente y la bitácora guardan la versión.
"""
from __future__ import annotations

import copy
import json
import os
import threading
import time
from pathlib import Path

import httpx

from blindaje import config
from blindaje.administracion import _limpia
from blindaje.features import TIPOS_DESTINO, TIPOS_OPERACION
from blindaje.rules import RULE_TEXT

CAMPANA_MAX_H = 24
# Cuánto puede multiplicar una campaña las alertas a los analistas o los desafíos, medido en agosto
CAMPANA_MAX_X = float(os.getenv("BLINDAJE_CAMPANA_MAX_X", "2"))
SISTEMA = "sistema"

# Parámetros numéricos de las reglas: qué regla afectan y en qué sentido el cambio endurece el control.
PARAMETROS = {
    "sim_monto_min": {"nombre": "Monto mínimo", "regla": "SIM_RECIENTE", "unidad": "cop", "endurece": "bajar"},
    "sim_ventana_min": {"nombre": "Minutos desde el cambio de SIM", "regla": "SIM_RECIENTE", "unidad": "min",
                        "endurece": "subir"},
    "dispositivo_destino_monto_min": {"nombre": "Monto mínimo", "regla": "DISPOSITIVO_Y_DESTINO_NUEVOS",
                                      "unidad": "cop", "endurece": "bajar"},
    "clave_destino_monto_min": {"nombre": "Monto mínimo", "regla": "CLAVE_Y_DESTINO_NUEVO", "unidad": "cop",
                                "endurece": "bajar"},
    "fallidos_1h_min": {"nombre": "Intentos fallidos en la última hora", "regla": "INTENTOS_FALLIDOS",
                        "unidad": "conteo", "endurece": "bajar"},
    "red_victimas_min": {"nombre": "Remitentes nuevos del destino en 24 h", "regla": "RED_MULA", "unidad": "conteo",
                         "endurece": "bajar", "opcional": True},
}
CONJUNTOS = {
    "salidas": {"nombre": "Operaciones que sacan dinero (aplican las reglas)", "opciones": list(TIPOS_OPERACION)},
    "lista_rechazar_tipos_destino": {"nombre": "Destinos reportados que se rechazan (los demás se desafían)",
                                     "opciones": list(TIPOS_DESTINO), "regla": "LISTA_RESTRICTIVA"},
}
UMBRALES = {
    "retener": {"nombre": "Retener desde (probabilidad cruda)", "endurece": "bajar"},
    "desafiar": {"nombre": "Desafiar desde (probabilidad cruda)", "endurece": "bajar"},
}


class ConfigInvalida(ValueError):
    pass


# ───────────── configuración: forma, validación y diferencias ─────────────

def desde_motor(cfg_reglas: dict, umbrales: dict) -> dict:
    reglas = {k: copy.deepcopy(v) for k, v in cfg_reglas.items() if k not in ("version", "_nota")}
    reglas.setdefault("reglas_inactivas", [])
    return {"reglas": reglas, "umbrales": {k: float(umbrales[k]) for k in UMBRALES}}


def validar(c: dict) -> dict:
    """Devuelve una copia normalizada o lanza ConfigInvalida con un mensaje para la persona."""
    if not isinstance(c, dict) or not isinstance(c.get("reglas"), dict) or not isinstance(c.get("umbrales"), dict):
        raise ConfigInvalida("La configuración debe traer «reglas» y «umbrales»")
    reglas = {k: copy.deepcopy(v) for k, v in c["reglas"].items() if k not in ("version", "_nota")}
    for clave, meta in PARAMETROS.items():
        v = reglas.get(clave)
        if v is None:
            if meta.get("opcional"):
                reglas[clave] = None
                continue
            raise ConfigInvalida(f"Falta el parámetro {clave}")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise ConfigInvalida(f"{meta['nombre']} ({clave}) debe ser un número mayor o igual a 0")
        reglas[clave] = int(v) if float(v).is_integer() else float(v)
        if meta["unidad"] == "conteo" and reglas[clave] < 1:
            raise ConfigInvalida(f"{meta['nombre']} ({clave}) debe ser al menos 1")
    for clave, meta in CONJUNTOS.items():
        v = reglas.get(clave)
        if not isinstance(v, list) or any(x not in meta["opciones"] for x in v):
            raise ConfigInvalida(f"{meta['nombre']}: valores fuera de {', '.join(meta['opciones'])}")
        reglas[clave] = sorted(set(v), key=meta["opciones"].index)
    if not reglas["salidas"]:
        raise ConfigInvalida("Debe haber al menos una operación de salida: sin ella ninguna regla aplica")
    inactivas = reglas.get("reglas_inactivas") or []
    if not isinstance(inactivas, list) or any(r not in RULE_TEXT for r in inactivas):
        raise ConfigInvalida(f"reglas_inactivas solo admite {', '.join(RULE_TEXT)}")
    reglas["reglas_inactivas"] = sorted(set(inactivas), key=list(RULE_TEXT).index)
    if reglas.get("red_victimas_min") is None:
        reglas.pop("red_victimas_min", None)        # sin umbral la regla RED_MULA no aplica (igual que en Rego)
    try:
        umbrales = {k: float(c["umbrales"][k]) for k in UMBRALES}
    except (KeyError, TypeError, ValueError):
        raise ConfigInvalida("Los umbrales retener y desafiar deben ser números") from None
    if not 0 < umbrales["desafiar"] <= umbrales["retener"] < 1:
        raise ConfigInvalida("Los umbrales deben cumplir 0 < desafiar ≤ retener < 1")
    return {"reglas": reglas, "umbrales": umbrales}


def _valor(c: dict, grupo: str, clave: str):
    return c[grupo].get(clave)


def cambios(actual: dict, nueva: dict) -> list[dict]:
    """Cada diferencia con su nombre legible y si endurece el control (True) o lo relaja (False)."""
    out = []
    for clave, meta in PARAMETROS.items():
        a, n = _valor(actual, "reglas", clave), _valor(nueva, "reglas", clave)
        if a == n:
            continue
        sube = n is None or (a is not None and n > a)       # None = sin umbral (la regla no aplica)
        # Encender la regla (None → número) endurece; apagarla (número → None) relaja
        endurece = a is None if (a is None or n is None) else (not sube if meta["endurece"] == "bajar" else sube)
        out.append({"campo": clave, "grupo": "reglas", "nombre": meta["nombre"], "regla": meta["regla"],
                    "unidad": meta["unidad"], "antes": a, "despues": n, "endurece": endurece})
    for clave, meta in CONJUNTOS.items():
        a, n = set(actual["reglas"].get(clave, [])), set(nueva["reglas"].get(clave, []))
        if a == n:
            continue
        out.append({"campo": clave, "grupo": "reglas", "nombre": meta["nombre"], "regla": meta.get("regla"),
                    "unidad": "lista", "antes": sorted(a), "despues": sorted(n), "endurece": n >= a})
    a = set(actual["reglas"].get("reglas_inactivas", []))
    n = set(nueva["reglas"].get("reglas_inactivas", []))
    for regla in sorted(a ^ n):
        out.append({"campo": "reglas_inactivas", "grupo": "reglas", "nombre": "Regla activa", "regla": regla,
                    "unidad": "activa", "antes": regla not in a, "despues": regla not in n, "endurece": regla in a})
    for clave, meta in UMBRALES.items():
        a, n = actual["umbrales"][clave], nueva["umbrales"][clave]
        if a != n:
            out.append({"campo": clave, "grupo": "umbrales", "nombre": meta["nombre"], "regla": None,
                        "unidad": "probabilidad", "antes": a, "despues": n, "endurece": n < a})
    return out


def es_mas_estricta(actual: dict, nueva: dict) -> bool:
    cs = cambios(actual, nueva)
    return bool(cs) and all(c["endurece"] for c in cs)


def tope_campana(actual: dict, nueva: dict) -> None:
    """Endurecer sin tope también hace daño: con «retener» en 0, una campaña de un solo administrador detendría a
    todos los clientes durante 24 h. Se mide en agosto y se rechaza si multiplica las alertas a los analistas o los
    desafíos por más de CAMPANA_MAX_X. Sin simulación no hay campaña (falla cerrada); queda el camino normal: una
    propuesta que aprueba otro administrador."""
    from blindaje import simulacion  # aquí: simulacion carga pandas y el archivo de agosto

    try:
        antes = simulacion.simular(actual["config"], actual.get("version"))
        despues = simulacion.simular(nueva)
    except simulacion.SimulacionNoDisponible:
        raise ConfigInvalida("Sin la simulación de agosto (models/simulacion_agosto.pkl, la escribe "
                             "python -m blindaje.train) no se puede medir la campaña: propón el cambio para que lo "
                             "apruebe otro administrador") from None
    for nombre, medir in (("las alertas a los analistas", lambda m: m["alertas_a_analista"]),
                          ("los desafíos a clientes", lambda m: m["decisiones"]["desafiar"])):
        a, d = medir(antes), medir(despues)
        if d > CAMPANA_MAX_X * max(a, 1):
            miles = lambda n: f"{n:,}".replace(",", ".")  # noqa: E731
            raise ConfigInvalida(
                f"La campaña multiplica {nombre} por {d / max(a, 1):.1f} en agosto ({miles(a)} → {miles(d)}); "
                f"el tope es {CAMPANA_MAX_X:g} veces. Si de verdad hace falta, propón el cambio para que lo apruebe "
                "otro administrador")


# ───────────── aplicar: motor, OPA y archivos ─────────────

def _opa_base() -> str:
    return config.OPA_URL.split("/v1/")[0]


def cfg_motor(version: str, c: dict) -> dict:
    return {**copy.deepcopy(c["reglas"]), "version": version}


def aplicar_en_motor(engine, version: str, c: dict) -> None:
    """Cambia la configuración del proceso en caliente. Con OPA, también la de OPA (compartida)."""
    cfg = cfg_motor(version, c)
    rules = engine.rules
    if getattr(rules, "backend", "python") == "opa":
        publicar_en_opa(cfg)
    rules.cfg = cfg
    rules.version = f"{getattr(rules, 'backend', 'python')}:{version}"
    engine.scorer.thresholds.update(c["umbrales"])


def publicar_en_opa(cfg: dict) -> None:
    r = httpx.put(f"{_opa_base()}/v1/data/blindaje_cfg", json=cfg, timeout=2)
    r.raise_for_status()


def version_en_opa() -> str | None:
    try:
        r = httpx.get(f"{_opa_base()}/v1/data/blindaje_cfg/version", timeout=1)
        r.raise_for_status()
        return r.json().get("result")
    except (httpx.HTTPError, ValueError):
        return None


def _escribir(ruta: Path, datos: dict) -> None:
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


def escribir_archivos(version: str, c: dict) -> str | None:
    """Copia en disco de la versión activa. Devuelve un aviso si no se pudo (p. ej. montaje de solo lectura)."""
    try:
        _escribir(config.POLICIES_DIR / "data.json", {"blindaje_cfg": cfg_motor(version, c)})
        ruta_umbrales = config.MODELS_DIR / "thresholds.json"
        previos = json.loads(ruta_umbrales.read_text(encoding="utf-8")) if ruta_umbrales.exists() else {}
        _escribir(ruta_umbrales, {**previos, **c["umbrales"]})
        return None
    except OSError as e:
        return f"La versión quedó activa en la base, pero no se pudo copiar a disco: {e}"


# ───────────── versiones en la base ─────────────

def _fila_version(f: dict) -> dict:
    f = _limpia(dict(f))
    f["config"] = {"reglas": json.loads(f.pop("reglas") or "{}"), "umbrales": json.loads(f.pop("umbrales") or "{}")}
    f["activa"] = bool(f.get("activa"))
    return f


class Configurador:
    """Versiones, activación y sincronización entre procesos. Una instancia por proceso de la API."""

    PREFIJOS = {"base": "base", "admin": "admin", "campana": "campana"}

    def __init__(self, adm, engine):
        self.adm = adm
        self.engine = engine
        self._lock = threading.Lock()
        self._hilo: threading.Thread | None = None
        self._parar = threading.Event()
        self.aviso_disco: str | None = None
        self.tareas: list = []      # otras tareas periódicas (p. ej. vencer entradas de la lista restrictiva)

    # ── lectura ──

    def versiones(self, limite: int = 50) -> list[dict]:
        df = self.adm.tabla("config_versiones", orden="id DESC")
        return [_fila_version(f) for f in df.head(limite).to_dict("records")]

    def version(self, id_: int) -> dict | None:
        df = self.adm.tabla("config_versiones", "id = ?", (id_,), orden="id")
        return _fila_version(df.iloc[0].to_dict()) if len(df) else None

    def activa(self) -> dict | None:
        df = self.adm.tabla("config_versiones", "activa = 1", orden="id DESC")
        return _fila_version(df.iloc[0].to_dict()) if len(df) else None

    def campana_activa(self) -> dict | None:
        a = self.activa()
        return a if a and a["origen"] == "campana" and a.get("terminada_en") is None else None

    def campanas_sin_revisar(self) -> list[dict]:
        df = self.adm.tabla("config_versiones", "origen = 'campana' AND revisada_en IS NULL", orden="id DESC")
        return [_fila_version(f) for f in df.to_dict("records")]

    def config_motor(self) -> dict:
        return desde_motor(self.engine.rules.cfg, self.engine.scorer.thresholds)

    # ── escritura ──

    def registrar(self, origen: str, c: dict, quien: str, **extra) -> int:
        c = validar(c)
        campos = {"origen": origen, "reglas": json.dumps(c["reglas"], ensure_ascii=False),
                  "umbrales": json.dumps(c["umbrales"]), "version_modelo": self.engine.scorer.version,
                  "creado_por": quien, "creado_en": time.time(), "activa": 0, **extra}
        cols = ", ".join(campos)
        id_ = self.adm._insertar(f"INSERT INTO config_versiones ({cols}) VALUES ({', '.join('?' * len(campos))})",
                                 tuple(campos.values()))
        self.adm._cambiar("UPDATE config_versiones SET version = ? WHERE id = ?", (f"{self.PREFIJOS[origen]}-{id_}", id_))
        return id_

    def activar(self, id_: int, quien: str, accion: str = "activar_version", escribir: bool = True) -> dict:
        """Deja una sola versión activa, la aplica en este proceso (y en OPA) y la copia a disco.
        La base del entrenamiento no se copia: salió de los archivos (escribir=False)."""
        v = self.version(id_)
        if v is None:
            raise LookupError(f"No existe la versión {id_}")
        with self._lock:
            aplicar_en_motor(self.engine, v["version"], v["config"])     # si OPA falla, no se activa
            con = self.adm.sink.connect()
            try:
                cur = con.cursor()
                cur.execute("UPDATE config_versiones SET activa = 0 WHERE activa = 1")
                cur.execute("UPDATE config_versiones SET activa = 1 WHERE id = " + self.adm.ph, (id_,))
                con.commit()
            finally:
                con.close()
            self.aviso_disco = escribir_archivos(v["version"], v["config"]) if escribir else None
        self.adm.auditar(quien, accion, v["version"], {"origen": v["origen"], "aviso_disco": self.aviso_disco})
        return v

    # ── campañas ──

    def iniciar_campana(self, c: dict, horas: float, motivo: str, quien: str) -> dict:
        if self.campana_activa():
            raise ConfigInvalida("Ya hay un modo campaña activo: termínalo antes de iniciar otro")
        if not 0 < horas <= CAMPANA_MAX_H:
            raise ConfigInvalida(f"El modo campaña dura entre unos minutos y {CAMPANA_MAX_H} h")
        actual = self.activa()
        c = validar(c)
        if not es_mas_estricta(actual["config"], c):
            raise ConfigInvalida("El modo campaña solo puede endurecer el control: cada cambio debe ser más estricto")
        tope_campana(actual, c)
        id_ = self.registrar("campana", c, quien, base_id=actual["id"], motivo=motivo,
                             vence_en=time.time() + horas * 3600)
        return self.activar(id_, quien, "iniciar_campana")

    def terminar_campana(self, quien: str, accion: str = "terminar_campana") -> dict | None:
        """Vuelve a la versión anterior. Actualización condicional: si varios procesos lo intentan, gana uno."""
        camp = self.campana_activa()
        if camp is None:
            return None
        n = self.adm._cambiar("UPDATE config_versiones SET terminada_en = ?, terminada_por = ? "
                              "WHERE id = ? AND terminada_en IS NULL", (time.time(), quien, camp["id"]))
        if n != 1:
            return None
        self.activar(int(camp["base_id"]), SISTEMA if accion == "vencer_campana" else quien, "activar_version")
        self.adm.auditar(quien, accion, camp["version"], {"vuelve_a": int(camp["base_id"])})
        return camp

    def revisar_campana(self, id_: int, quien: str, nota: str) -> None:
        v = self.version(id_)
        if v is None or v["origen"] != "campana":
            raise LookupError(f"No existe el modo campaña {id_}")
        if v["creado_por"] == quien:
            raise PermissionError("La revisión posterior la hace un administrador distinto al que activó la campaña")
        n = self.adm._cambiar("UPDATE config_versiones SET revisada_por = ?, revisada_en = ?, nota_revision = ? "
                              "WHERE id = ? AND revisada_en IS NULL", (quien, time.time(), nota, id_))
        if n != 1:
            raise RuntimeError("Ese modo campaña ya fue revisado")
        self.adm.auditar(quien, "revisar_campana", v["version"], {"nota": nota})

    # ── sincronización entre procesos ──

    def sincronizar(self) -> None:
        """Arranque y cada ADMIN_SYNC_S segundos: base del entrenamiento, campañas vencidas, versión cargada."""
        act = self.activa()
        if act is None or act.get("version_modelo") != self.engine.scorer.version:
            origen = self.engine.rules.cfg.get("version", "sin versión")
            id_ = self.registrar("base", self.config_motor(), SISTEMA,
                                 motivo=f"Archivos de configuración ({origen}) al arrancar con este modelo")
            act = self.activar(id_, SISTEMA, "registrar_entrenamiento", escribir=False)
        camp = self.campana_activa()
        if camp and camp.get("vence_en") and camp["vence_en"] <= time.time():
            self.terminar_campana(SISTEMA, "vencer_campana")
            act = self.activa()
        if act and self.engine.rules.cfg.get("version") != act["version"]:
            with self._lock:
                aplicar_en_motor(self.engine, act["version"], act["config"])
        elif act and getattr(self.engine.rules, "backend", "python") == "opa" and version_en_opa() != act["version"]:
            publicar_en_opa(cfg_motor(act["version"], act["config"]))   # OPA reinició con el archivo

    def _ciclo(self, cada: float) -> None:
        while not self._parar.wait(cada):
            for tarea in [self.sincronizar, *self.tareas]:
                try:
                    tarea()
                except Exception as e:  # el mantenimiento nunca debe tumbar la API
                    print(f"[admin] {tarea.__name__}: {e}")

    def iniciar(self, cada: float) -> None:
        if cada > 0 and self._hilo is None:
            self._hilo = threading.Thread(target=self._ciclo, args=(cada,), name="admin-sync", daemon=True)
            self._hilo.start()

    def detener(self) -> None:
        self._parar.set()
