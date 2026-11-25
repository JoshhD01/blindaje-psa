"""Prueba de punta a punta de BLINDAJE PSA: un caso por decisión, regla, modalidad de fraude y adaptador.

    python probar_casos.py                          # API núcleo (127.0.0.1:8000)
    python probar_casos.py --api http://127.0.0.1:8001 --infra   # stack completo + Docker
    python probar_casos.py --solo mula              # filtra casos por nombre o grupo
    python probar_casos.py --detalle                # imprime todas las razones y el mensaje al cliente

Requiere la API corriendo. Con --infra revisa además OPA, Valkey, PostgreSQL, Kafka, Prometheus y Grafana
(docker compose up -d). Cada caso usa clientes del paquete sintético del reto y destinos ficticios
(prefijo PRUEBA) para no tocar destinos reales.

Las pruebas modifican el estado vivo (eventos, lista restrictiva, ráfagas). Con estado en memoria el
script llama a /v1/estado/recargar antes y después. Con Valkey, repetir después:
    $env:BLINDAJE_STATE="valkey"; python -m blindaje.warm_state

Las decisiones quedan en la bitácora con id PRUEBA-*. Para no llenar la cola de analistas, levantar la
API con BLINDAJE_SQLITE=data/pruebas.db.
"""
from __future__ import annotations

import argparse
import socket
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from blindaje import config
from blindaje.decision import ORDEN

FECHA = "2026-09-02"            # el estado precargado llega hasta el 1 de septiembre
RUN = time.strftime("%H%M%S")    # ids únicos por corrida (la bitácora usa id_transaccion como llave)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ───────────────────────────── utilidades ─────────────────────────────

_n = 0


def txn(cliente: str, hora: str, tipo: str, monto: int, saldo: int, destino: str, tipo_destino: str,
        dispositivo: str, *, canal: str = "app", destino_nuevo: int = 0, dispositivo_nuevo: int = 0,
        clave: int = 0, sim: int = 0, ip_distinto: int = 0, antiguedad: int = 1000, dia: str = FECHA) -> dict:
    global _n
    _n += 1
    return {
        "id_transaccion": f"PRUEBA-{RUN}-{_n:03d}", "fecha_hora": f"{dia} {hora}", "id_cliente": cliente,
        "tipo_operacion": tipo, "canal": canal, "monto_cop": monto, "saldo_antes_cop": saldo,
        "id_destino": destino, "tipo_destino": tipo_destino, "destino_nuevo": destino_nuevo,
        "id_dispositivo": dispositivo, "dispositivo_nuevo": dispositivo_nuevo, "cambio_clave_24h": clave,
        "cambio_sim_48h": sim, "departamento_ip": "", "ip_departamento_distinto": ip_distinto,
        "antiguedad_cuenta_dias": antiguedad,
    }


def evento(cliente: str, hora: str, tipo: str, dispositivo: str = "", resultado: str = "exitoso") -> dict:
    return {"fecha_hora": f"{FECHA} {hora}", "id_cliente": cliente, "tipo_evento": tipo,
            "id_dispositivo": dispositivo, "resultado": resultado}


@dataclass
class Caso:
    grupo: str
    nombre: str
    que_prueba: str
    operacion: dict
    esperado: set[str]                                  # decisiones aceptadas
    reglas: set[str] = field(default_factory=set)       # reglas que deben activarse
    eventos: list[dict] = field(default_factory=list)   # se envían antes (POST /v1/eventos)
    lista: list[str] = field(default_factory=list)      # destinos a reportar antes (POST /v1/lista)
    previas: list[dict] = field(default_factory=list)   # operaciones que preparan el escenario


AL_MENOS_DESAFIAR = {"desafiar", "retener", "rechazar"}
AL_MENOS_RETENER = {"retener", "rechazar"}


# ───────────────────────────── casos ─────────────────────────────

def casos() -> list[Caso]:
    c: list[Caso] = []

    # 1. Operaciones legítimas: hábito conocido del cliente (mismo destino, dispositivo y monto típico)
    c.append(Caso("legitima", "pago_servicios_habitual", "pago recurrente al mismo servicio desde su celular",
                  txn("C02050", "12:10:00", "pago_servicios", 430000, 1600000, "SRV23", "servicio", "D5C81F4D",
                      antiguedad=1838), {"aprobar"}))
    c.append(Caso("legitima", "recarga_habitual", "recarga de celular típica",
                  txn("C01190", "09:05:00", "recarga_celular", 45000, 120000, "OPE04", "operador", "D3506037",
                      antiguedad=390), {"aprobar"}))
    c.append(Caso("legitima", "transferencia_habitual", "transferencia a una cuenta Yuma frecuente",
                  txn("C01776", "18:30:00", "transferencia_inmediata", 120000, 950000, "C03922", "cuenta_yuma",
                      "DBC27455", antiguedad=958), {"aprobar"}))
    c.append(Caso("legitima", "qr_habitual", "pago QR en un comercio donde compra seguido",
                  txn("C01421", "13:15:00", "pago_qr", 23000, 130000, "COM0670", "comercio", "D612B8E1",
                      antiguedad=2494), {"aprobar"}))

    # 2. Reglas duras (blindaje/rules.py ≡ policies/blindaje.rego)
    c.append(Caso("regla", "lista_restrictiva_otra_entidad",
                  "destino de otra entidad reportado por fraude confirmado → rechazar",
                  txn("C03557", "10:00:00", "transferencia_inmediata", 32000, 220000, "EXT-PRUEBA-LISTA",
                      "otra_entidad", "DF6267FC", antiguedad=1204),
                  {"rechazar"}, {"LISTA_RESTRICTIVA"}, lista=["EXT-PRUEBA-LISTA"]))
    c.append(Caso("regla", "lista_restrictiva_cuenta_yuma",
                  "cuenta Yuma reportada → desafiar (también recibe pagos legítimos)",
                  txn("C03244", "10:20:00", "transferencia_inmediata", 50000, 500000, "C9PRUEBA-LISTA",
                      "cuenta_yuma", "DPRUEBA-YU", antiguedad=900),
                  AL_MENOS_DESAFIAR, {"LISTA_RESTRICTIVA"}, lista=["C9PRUEBA-LISTA"]))
    c.append(Caso("regla", "dispositivo_y_destino_nuevos",
                  "dispositivo nuevo enviando ≥ 200.000 a un destino nuevo → al menos desafiar",
                  txn("C03385", "11:00:00", "transferencia_inmediata", 250000, 900000, "EXT-PRUEBA-DD",
                      "otra_entidad", "DPRUEBA-DD", destino_nuevo=1, dispositivo_nuevo=1, antiguedad=1652),
                  AL_MENOS_DESAFIAR, {"DISPOSITIVO_Y_DESTINO_NUEVOS"}))
    c.append(Caso("regla", "clave_y_destino_nuevo",
                  "cambio de clave en 24 h y envío ≥ 200.000 a un destino nuevo → al menos desafiar",
                  txn("C00434", "15:40:00", "transferencia_inmediata", 300000, 1600000, "EXT-PRUEBA-CL",
                      "otra_entidad", "DB937E19", destino_nuevo=1, clave=1, antiguedad=1508),
                  AL_MENOS_DESAFIAR, {"CLAVE_Y_DESTINO_NUEVO"},
                  eventos=[evento("C00434", "15:20:00", "cambio_clave", "DB937E19")]))
    c.append(Caso("regla", "intentos_fallidos",
                  "3 o más ingresos fallidos en la última hora y luego una salida → al menos desafiar",
                  txn("C01184", "16:30:00", "transferencia_inmediata", 60000, 300000, "EXT-PRUEBA-FA",
                      "otra_entidad", "D63CA8EF", destino_nuevo=1, antiguedad=639),
                  AL_MENOS_DESAFIAR, {"INTENTOS_FALLIDOS"},
                  eventos=[evento("C01184", f"16:{m}:00", "inicio_sesion", "D63CA8EF", "fallido")
                           for m in ("05", "09", "14", "20")]))
    c.append(Caso("regla", "sim_swap",
                  "cambio de SIM + dispositivo nuevo + salida ≥ 300.000 → retener",
                  txn("C00686", "08:30:00", "transferencia_inmediata", 450000, 530000, "EXT-PRUEBA-SIM",
                      "otra_entidad", "DPRUEBA-SIM", destino_nuevo=1, dispositivo_nuevo=1, sim=1,
                      antiguedad=1840),
                  AL_MENOS_RETENER, {"SIM_RECIENTE"},
                  eventos=[evento("C00686", "07:50:00", "cambio_sim_detectado"),
                           evento("C00686", "08:10:00", "registro_dispositivo", "DPRUEBA-SIM")]))

    # 3. Modalidades de fraude del caso (las decide el modelo, con o sin reglas)
    c.append(Caso("modalidad", "toma_de_cuenta",
                  "madrugada: dispositivo nuevo → cambio de clave → casi todo el saldo a un destino nuevo",
                  txn("C01709", "02:41:00", "transferencia_inmediata", 1450000, 1500000, "EXT-PRUEBA-ATO",
                      "otra_entidad", "DPRUEBA-ATO", destino_nuevo=1, dispositivo_nuevo=1, clave=1,
                      ip_distinto=1, antiguedad=2342),
                  AL_MENOS_RETENER,
                  eventos=[evento("C01709", "02:20:00", "inicio_sesion", "DPRUEBA-ATO", "fallido"),
                           evento("C01709", "02:25:00", "registro_dispositivo", "DPRUEBA-ATO"),
                           evento("C01709", "02:31:00", "cambio_clave", "DPRUEBA-ATO")]))
    c.append(Caso("modalidad", "ingenieria_social",
                  "el propio cliente, desde su celular, envía casi todo el saldo a un destino nuevo",
                  txn("C02872", "20:15:00", "transferencia_inmediata", 1300000, 1360000, "EXT-PRUEBA-IS",
                      "otra_entidad", "DC167934", destino_nuevo=1, antiguedad=219),
                  AL_MENOS_DESAFIAR))
    c.append(Caso("modalidad", "qr_fraudulento",
                  "pago QR alto a un comercio nuevo, muy por encima de lo que el cliente gasta",
                  txn("C05360", "21:40:00", "pago_qr", 650000, 700000, "COM-PRUEBA-QR", "comercio",
                      "D35F67D1", destino_nuevo=1, antiguedad=2075),
                  AL_MENOS_DESAFIAR))
    remitentes = [("C01190", "D3506037"), ("C01776", "DBC27455"), ("C03557", "DF6267FC"),
                  ("C01421", "D612B8E1"), ("C02050", "D5C81F4D"), ("C03385", "DF4E90C4")]
    c.append(Caso("modalidad", "mula_recibe_de_muchos",
                  "destino nuevo de otra entidad que ya recibió de 6 remitentes en 1 h; el 7.º envía 93 % del saldo",
                  txn("C01184", "17:55:00", "transferencia_inmediata", 280000, 300000, "EXT-PRUEBA-MULA",
                      "otra_entidad", "D63CA8EF", destino_nuevo=1, antiguedad=639),
                  AL_MENOS_DESAFIAR,
                  previas=[txn(cli, f"17:{10 + 5 * i:02d}:00", "transferencia_inmediata", 250000 + 10000 * i,
                               2000000, "EXT-PRUEBA-MULA", "otra_entidad", dev, destino_nuevo=1)
                           for i, (cli, dev) in enumerate(remitentes)]))
    c.append(Caso("modalidad", "mula_saca_lo_recibido",
                  "cuenta Yuma recibe de 6 remitentes y en minutos retira 95 % del saldo por corresponsal",
                  txn("C02872", "19:30:00", "retiro_corresponsal", 1900000, 2000000, "CORPRUEBA",
                      "corresponsal", "DC167934", canal="corresponsal", destino_nuevo=1, antiguedad=219),
                  AL_MENOS_DESAFIAR,
                  previas=[txn(cli, f"19:{2 + 4 * i:02d}:00", "transferencia_inmediata", 300000, 2000000,
                               "C02872", "cuenta_yuma", dev, destino_nuevo=1)
                           for i, (cli, dev) in enumerate(remitentes)]))
    c.append(Caso("modalidad", "mula_solo_red",
                  "8.º remitente envía un monto chico (4 % del saldo) al destino que ya recibió de 7 en 1 h: "
                  "sin señales de monto ni de dispositivo, la detiene la regla de red (D1-06)",
                  txn("C00935", "18:05:00", "transferencia_inmediata", 90000, 2500000, "EXT-PRUEBA-MULA",
                      "otra_entidad", "DA8C38CD", destino_nuevo=1, antiguedad=1373),
                  AL_MENOS_DESAFIAR, {"RED_MULA"}))

    return c


# ───────────────────────────── contrato y validación ─────────────────────────────

def pruebas_contrato(api: httpx.Client) -> list[tuple[str, bool, str]]:
    r: list[tuple[str, bool, str]] = []
    s = api.get("/v1/salud").json()
    r.append(("GET /v1/salud", s.get("estado") == "ok",
              f"modelo {s.get('version_modelo')} · estado {s.get('estado_vivo')} · reglas {s.get('reglas')}"))
    malo = txn("C01190", "09:00:00", "recarga_celular", 1000, 1000, "OPE04", "operador", "D3506037")
    for nombre, cambio in [("tipo_operacion inválido → 422", {"tipo_operacion": "bloquear_cuenta"}),
                           ("fecha mal formada → 422", {"fecha_hora": "02/09/2026"}),
                           ("monto negativo → 422", {"monto_cop": -5}),
                           ("campo obligatorio ausente → 422", {"id_cliente": None})]:
        cuerpo = {k: v for k, v in {**malo, **cambio}.items() if v is not None}
        code = api.post("/v1/score", json=cuerpo).status_code
        r.append((nombre, code == 422, f"HTTP {code}"))
    e = api.post("/v1/eventos", json=evento("C01190", "09:01:00", "inicio_sesion", "D3506037")).json()
    r.append(("POST /v1/eventos (uno)", e.get("aplicados") == 1, str(e)))

    # D2-10: credencial de servicio, idempotencia y fechas futuras
    bueno = txn("C01190", "09:02:00", "recarga_celular", 1000, 50_000, "OPE04", "operador", "D3506037")
    for nombre, cab in [("sin credencial → 401", {config.CABECERA_API_KEY: ""}),
                        ("credencial equivocada → 401", {config.CABECERA_API_KEY: "no-es-la-clave"})]:
        code = api.post("/v1/score", json=bueno, headers=cab).status_code
        r.append((nombre, code == 401, f"HTTP {code}"))
    primera, otra = api.post("/v1/score", json=bueno).json(), api.post("/v1/score", json=bueno).json()
    r.append(("misma operación dos veces → la decisión guardada",
              primera.get("repetida") is False and otra.get("repetida") is True and otra["decision"] == primera["decision"],
              f"repetida={otra.get('repetida')}"))
    code = api.post("/v1/score", json={**bueno, "monto_cop": 2000}).status_code
    r.append(("mismo id con otro contenido → 409", code == 409, f"HTTP {code}"))
    futura = {**bueno, "id_transaccion": bueno["id_transaccion"] + "-F", "fecha_hora": "2099-01-01 10:00:00"}
    code = api.post("/v1/score", json=futura).status_code
    r.append(("fecha futura → 422 (no borra el historial)", code == 422, f"HTTP {code}"))
    m = api.get("/metrics").text
    r.append(("GET /metrics", "blindaje_decision_seconds" in m and "blindaje_decisiones_total" in m,
              "expone latencia y decisiones"))
    return r


# ───────────────────────────── infraestructura (Docker) ─────────────────────────────

def _tcp(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def pruebas_infra() -> list[tuple[str, bool, str]]:
    r: list[tuple[str, bool, str]] = []
    h = httpx.Client(timeout=3)

    def chk(nombre: str, fn: Callable[[], tuple[bool, str]]):
        try:
            ok, det = fn()
        except Exception as ex:  # noqa: BLE001 — el reporte muestra cualquier falla
            ok, det = False, f"{type(ex).__name__}: {ex}"[:120]
        r.append((nombre, ok, det))

    def opa():
        url = "http://127.0.0.1:8181/v1/data/blindaje/decision"
        base = {"tipo_operacion": "transferencia_inmediata", "monto_cop": 500000, "destino_nuevo": 1,
                "dispositivo_nuevo": 0, "cambio_clave_24h": 0, "cambio_sim_48h": 0}
        f0 = {"dest_en_lista": 0, "min_desde_cambio_sim": 99999, "fallidos_1h": 0}
        esperados = [({**base, "tipo_destino": "otra_entidad"}, {**f0, "dest_en_lista": 1}, "rechazar"),
                     ({**base, "tipo_destino": "cuenta_yuma"}, {**f0, "dest_en_lista": 1}, "desafiar"),
                     ({**base, "tipo_destino": "otra_entidad", "dispositivo_nuevo": 1, "cambio_sim_48h": 1}, f0,
                      "retener"),
                     ({**base, "tipo_operacion": "pago_servicios", "tipo_destino": "servicio"}, f0, None)]
        malos = []
        for t, f, esp in esperados:
            acc = h.post(url, json={"input": {"txn": t, "f": f}}).json().get("result", {}).get("acciones", [])
            peor = max((a["accion"] for a in acc), key=ORDEN.get, default=None)
            if peor != esp:
                malos.append(f"{t['tipo_destino']}: {peor} ≠ {esp}")
        return not malos, "rechazar · desafiar · retener · sin reglas" if not malos else "; ".join(malos)

    def valkey():
        import valkey as vk
        cli = vk.Valkey.from_url("redis://127.0.0.1:6379/0", socket_timeout=1)
        return cli.ping() and cli.dbsize() > 0, f"PING ok · {cli.dbsize():,} llaves de estado"

    def postgres():
        import psycopg
        with psycopg.connect("postgresql://blindaje:blindaje@127.0.0.1:15432/blindaje", connect_timeout=2) as con:
            n = con.execute("SELECT count(*) FROM decisiones").fetchone()[0]
            p = con.execute("SELECT count(*) FROM decisiones WHERE id_transaccion LIKE %s",
                            (f"PRUEBA-{RUN}-%",)).fetchone()[0]
        return True, f"{n:,} decisiones en bitácora · {p} de esta corrida (solo si la API usa postgres)"

    def kafka():
        from confluent_kafka.admin import AdminClient
        md = AdminClient({"bootstrap.servers": "127.0.0.1:29092"}).list_topics(timeout=3)
        return True, f"broker {list(md.brokers.values())[0]} · {len(md.topics)} tópicos"

    def prometheus():
        # Una etiqueta `instancia` por API (D1-13). Basta con que la API local esté arriba; las demás son
        # opcionales (stack completo en :8001 y perfil app de docker compose).
        t = h.get("http://127.0.0.1:9090/api/v1/targets").json()["data"]["activeTargets"]
        salud = {x["labels"].get("instancia", x["scrapeUrl"]): x["health"] for x in t}
        q = h.get("http://127.0.0.1:9090/api/v1/query",
                  params={"query": "sum by (instancia) (blindaje_decisiones_total)"}).json()["data"]["result"]
        vistas = {r["metric"].get("instancia", "?"): int(float(r["value"][1])) for r in q}
        return salud.get("local") == "up", " · ".join(f"{k}: {v} ({vistas.get(k, 0)} decisiones)"
                                                       for k, v in sorted(salud.items()))

    def grafana():
        ok = h.get("http://127.0.0.1:3000/api/health").json().get("database") == "ok"
        d = h.get("http://127.0.0.1:3000/api/dashboards/uid/blindaje-operacion", auth=("admin", "admin"))
        return ok and d.status_code == 200, (f"tablero «{d.json()['dashboard']['title']}»" if d.status_code == 200
                                            else f"tablero HTTP {d.status_code}")

    chk("OPA reglas (policies/blindaje.rego)", opa)
    chk("Valkey estado vivo", valkey)
    chk("PostgreSQL bitácora", postgres)
    chk("Kafka broker", kafka if _tcp(29092) else lambda: (False, "puerto 29092 cerrado"))
    chk("Prometheus scrapea la API", prometheus)
    chk("Grafana tablero", grafana)

    def adminer():
        t = h.get("http://127.0.0.1:8088/").text
        return "Adminer" in t, "http://127.0.0.1:8088 · servidor postgres · blindaje/blindaje"

    def redisinsight():
        dbs = h.get("http://127.0.0.1:5540/api/databases").json()
        conectada = any(d.get("host") == "valkey" for d in dbs)
        return True, ("http://127.0.0.1:5540 · conexión a valkey guardada" if conectada
                      else "http://127.0.0.1:5540 · sin conexión: Add Redis database → valkey:6379")

    def kafka_ui():
        cl = h.get("http://127.0.0.1:8089/api/clusters").json()
        on = [c for c in cl if c.get("status") == "online"]
        return bool(on), (f"http://127.0.0.1:8089 · clúster {on[0]['name']} online · {on[0]['topicCount']} tópicos"
                          if on else f"clústeres: {cl}")

    chk("Adminer (UI de PostgreSQL)", adminer)
    chk("Redis Insight (UI de Valkey)", redisinsight)
    chk("Kafka UI", kafka_ui)
    return r


# ───────────────────────────── ejecución ─────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--infra", action="store_true", help="revisa también los servicios de docker compose")
    ap.add_argument("--solo", default="", help="filtra casos cuyo grupo o nombre contenga este texto")
    ap.add_argument("--detalle", action="store_true", help="muestra todas las razones y el mensaje al cliente")
    ap.add_argument("--sin-recargar", action="store_true", help="no reinicia el estado antes ni después")
    a = ap.parse_args()

    api = httpx.Client(base_url=a.api, timeout=5, headers=config.cabeceras_servicio())
    try:
        api.get("/v1/salud").raise_for_status()
    except httpx.HTTPError as ex:
        print(f"La API no responde en {a.api}: {ex}\nLevantarla: uvicorn blindaje.api:app --host 127.0.0.1 --port 8000")
        return 2

    if not a.sin_recargar:
        r = api.post("/v1/estado/recargar")
        if r.status_code == 404:
            print("AVISO: la API no está en modo pruebas (BLINDAJE_MODO_PRUEBAS=1): los casos quedarán en el "
                  "estado vivo. Usa --sin-recargar para no ver este aviso.")
            a.sin_recargar = True
        else:
            rec = r.json()
            print(f"Estado reiniciado: {rec['recargado']}" + (f" ({rec['nota']})" if rec.get("nota") else ""))

    fallas = 0
    latencias: list[float] = []

    print(f"\n━━ Casos de decisión · {a.api} ━━")
    for caso in [c for c in casos() if a.solo in c.grupo or a.solo in c.nombre]:
        for d in caso.lista:
            api.post("/v1/lista", json={"destino": d}).raise_for_status()
        if caso.eventos:
            api.post("/v1/eventos", json=caso.eventos).raise_for_status()
        for p in caso.previas:
            api.post("/v1/score", json=p).raise_for_status()
        res = api.post("/v1/score", json=caso.operacion)
        if res.status_code != 200:
            fallas += 1
            print(f"  ✘ {caso.grupo:<9} {caso.nombre:<32} HTTP {res.status_code}: {res.text[:120]}")
            continue
        out = res.json()
        latencias.append(out["latencia_ms"])
        faltan = caso.reglas - set(out["reglas_activadas"])
        problemas = []
        if out["decision"] not in caso.esperado:
            problemas.append(f"esperaba {'/'.join(sorted(caso.esperado, key=ORDEN.get))}")
        if faltan:
            problemas.append(f"faltó regla {', '.join(sorted(faltan))}")
        if out["latencia_ms"] >= 300:
            problemas.append("latencia ≥ 300 ms")
        if not out["reglas_ok"]:
            problemas.append("reglas_ok=false (motor de reglas no respondió)")
        if not 1 <= len(out["razones"]) <= 3:
            problemas.append("razones fuera de 1..3")
        fallas += bool(problemas)
        marca = "✘" if problemas else "✔"
        reglas = ",".join(out["reglas_activadas"]) or "—"
        print(f"  {marca} {caso.grupo:<9} {caso.nombre:<32} {out['decision'].upper():<9} "
              f"p={out['puntaje']:.3f}  {out['latencia_ms']:6.1f} ms  reglas: {reglas}")
        print(f"      {caso.que_prueba}")
        if problemas:
            print(f"      ⚠ {'; '.join(problemas)}")
        razones = out["razones"] if a.detalle else out["razones"][:1]
        for rz in razones:
            print(f"      · {rz}")
        if a.detalle:
            print(f"      cliente: {out['mensaje_cliente']}")

    bloques = [("Contrato y validación de la API", pruebas_contrato(api))]
    if a.infra:
        bloques.append(("Infraestructura (docker compose)", pruebas_infra()))
    for titulo, filas in bloques:
        print(f"\n━━ {titulo} ━━")
        for nombre, ok, det in filas:
            fallas += not ok
            print(f"  {'✔' if ok else '✘'} {nombre:<38} {det}")

    if not a.sin_recargar:
        api.post("/v1/estado/recargar")

    if latencias:
        latencias.sort()
        print(f"\nLatencia de los casos: p50 {latencias[len(latencias) // 2]:.1f} ms · máx {latencias[-1]:.1f} ms")
    print("TODO OK" if not fallas else f"{fallas} FALLA(S)")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.exit(main())
