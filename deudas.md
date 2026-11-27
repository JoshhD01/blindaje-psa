# Deudas técnicas: lo que falta del stack completo del PLAN

El MVP sigue la opción "núcleo + Docker opcional": el núcleo en Python corre sin Docker (estado en memoria, reglas en Python y bitácora en SQLite). Valkey, OPA, PostgreSQL, Prometheus, Grafana y Kafka están como adaptadores en `docker-compose.yml` y se activan con variables de entorno (`BLINDAJE_STATE`, `BLINDAJE_RULES`, `BLINDAJE_AUDIT`).

Esta lista recoge lo que el PLAN y el VSM nombran y que **no** quedó construido, más lo que encontraron las pruebas de punta a punta. Para cada punto: qué es, la evidencia, quién lo cierra y cómo se sabe que quedó cerrado.

**Cómo leer las tablas**

- **ID:** `D1-NN` es estable. Se usa en commits y PRs (por ejemplo `fix(bridge): D1-02 ...`). No se renumera; una deuda cerrada se marca, no se borra.
- **Prioridad:** **P1** = antes de la entrega o demo al jurado · **P2** = antes del piloto en sombra (Fase 2) · **P3** = conveniente, no bloquea.
- **Esf. (esfuerzo):** **S** ≤ ½ día · **M** = 1–2 días · **L** > 2 días.
- **Rol:** los de `PLAN.md §6`: Backend, Datos, ML, Seguridad (+ Cumplimiento), DevOps, Producto/UX.
- **VSM:** paso del mapa de flujo de valor (`PLAN.md §0`): 1 capturar · 2 enriquecer · 3 calificar · 4 explicar · 5 decidir · 6 revisar · 7 aprender · 8 vigilar · 9 proteger y cumplir.
- **Estado:** Abierta · En curso · Cerrada (con fecha y commit).

## Deudas críticas abiertas

| ID | Deuda y evidencia | Rol | Esf. | Criterio de cierre | VSM | Estado |
|---|---|---|---|---|---|---|
| D2-01 | **El ingreso por código de Supabase falla y no está conectado a las interfaces.** Reportado el 2026-11-21: el código de verificación no funciona en el proyecto real (falta el mensaje exacto de *Logs → Auth*). Mientras tanto la interfaz de analistas (`web/`) y sus endpoints (`/v1/analista/*`) identifican al analista con la cabecera `X-Analista`, sin autenticación: solo es aceptable porque la API escucha en 127.0.0.1. Causas a revisar en orden: (1) el hook de access token falla y bloquea `verify` ("Error running hook"); (2) la plantilla sigue enviando el enlace y no `{{ .Token }}`; (3) el largo del código configurado no coincide con el que se teclea; (4) el CAPTCHA está activo y la prueba no envía `captchaToken`; (5) el código venció (*Email OTP Expiration*). | Seguridad + Backend | M | Ingreso de punta a punta con código en el proyecto real; la web pide el código y solo abre con rol `analista` (`mi_rol()`); la API verifica el JWT de Supabase en `/v1/analista/*` y `/v1/admin/*` (rol `administrador`) y deja de aceptar `X-Analista` y `X-Admin`; prueba automatizada del flujo. | 5, 6, 9 | Abierta |
| D2-12 | **El entrenamiento no da el mismo modelo en Linux que en Windows.** Mismo código, datos, umbrales y versiones (xgboost 3.4.1, scikit-learn 1.9.1, numpy 2.5.4, pandas 2.3.3), 14 CPU en los dos. El modelo que entrena el servicio `preparar` en Docker da 46,8 % de FP, 918 alertas y 3,01 % de legítimas desafiadas, frente a 46,3 %, 911 y 2,95 % en Windows. La puerta de calidad no aprueba en Linux (presupuesto de desafíos de 3 %). Cada plataforma por separado sí es determinista. Hoy se esquiva copiando `models/` del líder (`GUIA_EQUIPO.md`). | ML | M | Una plataforma de referencia: entrenar en el contenedor y que esas sean las cifras oficiales, o encontrar la fuente (umbrales de agosto, `nthread`, orden de suma en `hist`) y fijarla; `report.json` igual en Windows y en Docker. | 3 | Cerrada: Docker es la plataforma de referencia (modelo oficial; Windows lo carga) y el presupuesto de desafíos se cuenta sobre las legítimas de agosto con las reglas, igual que la puerta. Aprueba en Docker (2,79 %) y en Windows (2,76 %). El sandbox oficial con la API de Windows y el modelo de Docker da exactamente las decisiones de `report.json` (39.504 / 1.153 / 770 / 148). |
| D2-13 | **El clon limpio no se volvió a probar después de D2-12.** La prueba de punta a punta (clon de GitHub → `docker compose --profile app up -d --build` → `probar_casos.py` «TODO OK») se hizo en `22a2cfe`. Después cambiaron `train.pick_thresholds`, la plataforma en `metadata.json` y `/v1/salud`; la imagen se reconstruyó y entrenó en `C:\YUMA`, pero no se repitió el ciclo completo. | DevOps | S | Clon limpio de `main` con el paquete del caso, `policies/data.json` real y `.env`: `preparar` entrena (puerta aprobada, 46,8 % FP), la API arranca y `probar_casos.py --api` da «TODO OK» contra el contenedor. | 1, 8 | Cerrada (2026-11-26): clon de `main` (`1332204`) desde GitHub; `preparar` entrenó en 17 s con la puerta aprobada (46,8 % FP, 918 alertas, 2,79 % desafiadas) y `report.json` y `thresholds.json` salieron iguales a los oficiales (salvo la versión): Docker es reproducible bit a bit. `probar_casos.py --api` contra el contenedor: «TODO OK». |
| D2-14 | **El sandbox oficial no se midió con la API dentro del contenedor.** La evidencia (`sandbox_metrics.json`) es de la API de Windows cargando el modelo de Docker. La API del contenedor solo se probó con `probar_casos.py`. | DevOps + ML | S | `docker compose --profile app --profile evaluacion up` (o `run puente ... --salida models/sandbox_metrics_docker.json`): mismas decisiones que `report.json` (39.504 / 1.153 / 770 / 148) y latencia anotada. | 1, 8 | Cerrada (2026-11-26): API, sandbox y puente en contenedores sobre el clon limpio → `models/sandbox_metrics_docker.json`: 39.504 / 1.153 / 770 / 148, iguales a `report.json` y a la corrida de Windows. Latencia p50 5,1 ms · p99 11,9 ms (la API sola: p50 0,74 · p99 2,02), ~150 op/s; en Windows eran p99 33 ms y ~35 op/s. |
| D2-15 | **Las pruebas de integración no se corrieron en esta ronda.** `pytest -m integracion` (Valkey: escrituras atómicas y la reserva de D2-10 entre procesos; OPA: `test_python_y_opa_deciden_igual` y el respaldo de D2-08) necesita `docker compose up -d valkey opa`. D2-08 y D2-10 se cerraron sin ellas. | Backend | S | `python -m pytest -m integracion` en verde con Valkey y OPA arriba, más `opa test /policies -v`. | 2, 3 | Cerrada (2026-11-26): `pytest -m integracion` 8 passed con Valkey y OPA; `opa test /policies -v` 10/10. |

## Interfaz del administrador (2026-11-22, rama `admin`)

Construida en `/app/admin` (`blindaje/api_admin.py`, `blindaje/administracion.py`, `blindaje/configuracion.py`,
`blindaje/simulacion.py`, `blindaje/lista.py`, `web/src/pages/admin/`). Lo que quedó pendiente:

| ID | Deuda y evidencia | Rol | Esf. | Criterio de cierre | VSM | Estado |
|---|---|---|---|---|---|---|
| D2-02 | **Cuentas y roles es una maqueta.** La pantalla muestra datos de ejemplo con los controles deshabilitados; las funciones existen en Supabase (`asignar_rol`, suspender, dominios bloqueados, `auditoria_cuentas`) pero la web no las llama. Depende de D2-01. | Seguridad + Producto/UX | M | La pantalla lista las cuentas reales, cambia roles y suspende con el JWT del administrador; las protecciones (último administrador, no auto-suspenderse) se ven como errores legibles. | 9 | Abierta |
| D2-03 | **La doble aprobación se apoya en un nombre libre.** Con `X-Admin` sin verificar, una misma persona puede proponer como «ana» y aprobar como «luis». Aceptable solo en 127.0.0.1. Depende de D2-01. | Seguridad | S | Proponente y aprobador salen del JWT; prueba que rechaza aprobar con la misma identidad. | 9 | Abierta |
| D2-04 | **Recargar el snapshot (modo pruebas) borra lo que la administración agregó a la lista restrictiva en el estado vivo.** El registro (`lista_restrictiva`) lo conserva, pero el motor deja de consultarlo hasta que se vuelva a agregar. Es a propósito para que el puente mida sep–oct sin contaminar. | Backend | S | Documentado en la guía de la demo, o un botón «volver a aplicar el registro» en Lista. | 8 | Cerrada · `ace784a` (2026-11-25). `POST /v1/admin/lista/reaplicar` y la banda «Volver a aplicar el registro» en Lista, que aparece solo si hay destinos del registro fuera del estado vivo (`ListaRestrictiva.sin_aplicar`). La recarga sigue sin reaplicar por su cuenta, para no contaminar sep–oct. Prueba: `test_recargar_el_estado_y_reaplicar_el_registro`. |
| D2-05 | **La simulación usa solo agosto y sale de `train.py`.** `models/simulacion_agosto.pkl` existe solo tras reentrenar; sin él la pantalla muestra los cambios pero no las métricas. | ML | S | `python -m blindaje.train` en la guía de arranque; el CI genera el archivo o la prueba lo crea sintético (ya lo hace). | 7 | Cerrada · `498a8a3` (2026-11-25). Guía de arranque en `PLAN.md` (Paso C, Paso H, §7 y §9). |
| D2-06 | **El render de sloplint (Hallmark) no corre en este equipo** (falta `puppeteer-core`). La auditoría del 2026-11-22 se hizo con el lint estático y capturas a mano; el waiver 39b de `app.css` viene rechazado desde antes de esta rama. | Producto/UX | S | `HALLMARK_PUPPETEER` configurado y `sloplint --render --scope app` sin FAIL; waiver 39b reescrito con palabras de la página. | 8 | Cerrada · `79b6bb3` (2026-11-25). `puppeteer-core` en `%USERPROFILE%\.hallmark-tools` (fuera del repo) con `HALLMARK_PUPPETEER`; Chrome se detecta solo. Waiver 39b reescrito, velo del celular a token (`--color-velo`), WARN 25 descartado y la nota del radio ya no es un waiver mal formado. `sloplint --render --scope app` sobre 7 pantallas: 0 FAIL, 0 WARN, 0 REJECTED. |

## Deudas del MVP (Fase 1)

**Las 15 quedaron cerradas el 2026-11-21** en la rama `deudas-fase1`. Cómo se resolvió cada una, la evidencia y lo
que hace hoy el sistema: [`SOLUCION_DEUDAS_FASE1.md`](SOLUCION_DEUDAS_FASE1.md). Los criterios de cierre de
D1-03, D1-11 y D1-15 se ajustaron a lo que mostraron los datos (ver ese documento).

### P1: antes de la demo

| ID | Deuda y evidencia | Rol | Esf. | Criterio de cierre | VSM | Estado |
|---|---|---|---|---|---|---|
| D1-01 | **Repo sin ningún commit.** `master` está vacío y la rama principal esperada es `main`. Falta confirmar que los datos del caso (NDA), `data/`, `models/` y `policies/data.json` quedan fuera. | DevOps | S | Primer commit en `main`. `git ls-files` no muestra `Caso_de_estudio_Yuma_Pay/`, `data/`, `models/` ni `policies/data.json`. | 9 | Cerrada · `dedb4f8` |
| D1-02 | **`bridge.py --limite` pisa la evidencia oficial.** Cualquier corrida escribe `models/sandbox_metrics.json` (`blindaje/bridge.py`, `main`). El 2026-11-21 una demo de 500 operaciones reemplazó el resultado de sep–oct (41.575 operaciones); se recuperó desde `models/sandbox_run.log`. | Backend | S | Con `--limite` el resultado va a otro archivo (o se exige `--salida`). Una demo corta deja intacto `models/sandbox_metrics.json`. | 8 | Cerrada · `c8a2f58` |
| D1-03 | **SHAP contraintuitivo: "destino nuevo" baja el riesgo.** En T00091795 la variable `destino_nuevo` aporta −2,1 (escala logit). Un jurado puede preguntarlo. | ML | S | Explicación documentada (interacción con otras variables o sesgo de la muestra) o corrección en `blindaje/train.py`, revisada antes de la presentación. | 3, 4 | Cerrada · `78cb385` |

### P2: antes del piloto en sombra

| ID | Deuda y evidencia | Rol | Esf. | Criterio de cierre | VSM | Estado |
|---|---|---|---|---|---|---|
| D1-04 | **La bitácora no guarda `nivel_modelo`.** `engine.py` lo devuelve en la respuesta, pero no está en `COLUMNS` de `blindaje/audit.py` ni en `infra/postgres/init.sql`. Por eso la consola solo distingue "solo modelo" o "con reglas", y no sabe si el modelo solo habría detenido la operación. | Backend + Datos | S | Columna en SQLite y Postgres, escrita por la API. La consola muestra "solo modelo / solo reglas / ambos". | 4 | Cerrada · `a88f8f1` |
| D1-05 | **Escala del puntaje para el analista.** El `puntaje` está calibrado (isotónica), pero los umbrales se aplican a la probabilidad cruda (`models/thresholds.json`, fuera de git). Hay operaciones retenidas que aparecen con 3 % de probabilidad, y el piso de 50 % para ordenar los casos con reglas (`PISO_RIESGO_REGLAS` en `console/app.py`) es arbitrario. | ML + Producto/UX | M | La consola muestra la banda respecto del umbral, y la prioridad de la cola sale de un criterio documentado y validado con sep–oct. | 3, 6 | Cerrada · `78cb385` |
| D1-06 | **Brecha en la red de mulas.** En `probar_casos.py`, el caso `mula_solo_red` termina en `aprobar`: un octavo remitente envía un monto chico (4 % del saldo) a un destino nuevo que ya recibió de 7 en una hora. La red sola no alcanza; los otros dos casos de mula se marcan por el monto. | ML + Seguridad | M | Regla de red en `blindaje/rules.py` y `policies/blindaje.rego` (con prueba en `blindaje_test.rego`). `mula_solo_red` pasa y los falsos positivos de sep–oct (`models/report.json`) no suben. | 2, 3 | Cerrada · `78cb385` |
| D1-07 | **Actualización no atómica del estado en Valkey** (antes #2). `ValkeyStore.update_txn` (`blindaje/state.py`) hace leer-modificar-escribir con `pipeline(transaction=False)`. Dos operaciones simultáneas del mismo cliente pueden perder una actualización. En la demo cada cliente opera en serie. | Backend | S | Script Lua o `WATCH/MULTI`. Una prueba con actualizaciones concurrentes del mismo cliente no pierde ninguna. | 2 | Cerrada · `ef9b5ae` |
| D1-08 | **`POST /v1/estado/recargar` expuesto** (sale de la antigua #9). Reinicia el estado vivo y no pide nada (`blindaje/api.py`). | Seguridad | S | El endpoint solo existe con una bandera de pruebas (p. ej. `BLINDAJE_MODO_PRUEBAS=1`). Sin ella responde 404. | 9 | Cerrada · `294288e` |
| D1-09 | **No hay CI.** No existe `.github/`. `pyflakes` se instaló a mano en el `.venv` y no está en ningún requirements. Las pruebas de punta a punta (`probar_casos.py`) solo se corren a mano. | DevOps | M | Workflow con pytest, pyflakes, `opa test /policies` y `probar_casos.py` contra la API levantada. `requirements-dev.txt` con las herramientas. | 8 | Cerrada · `0d6916e` |
| D1-10 | **La consola no tiene pruebas automáticas.** Los cambios del 2026-11-21 se validaron con un `AppTest` puntual y a mano en el navegador; ahí apareció un `TypeError` que pytest no habría detectado. | Producto/UX | S | `tests/test_console.py` con `streamlit.testing.v1.AppTest`: carga sin excepciones, filtros, etiquetado con bloqueo y auditoría, sobre una bitácora SQLite de prueba. | 6 | Cerrada · `d428444` |
| D1-11 | **No hay `Dockerfile` ni perfil `app`** (antes #4). La API, la consola y el puente corren en el equipo, no en contenedores. | DevOps | M | `docker compose --profile app up` levanta la API, la consola y el puente con los mismos adaptadores. | 8 | Cerrada · `cdd34f5` |

### P3: conveniente

| ID | Deuda y evidencia | Rol | Esf. | Criterio de cierre | VSM | Estado |
|---|---|---|---|---|---|---|
| D1-12 | **La recarga de estado no funciona con Valkey.** `/v1/estado/recargar` responde "solo disponible con estado en memoria". Las pruebas contra la API con Valkey (:8001) dejan rastro en el estado y hay que repetir `warm_state`. | Backend | S | La recarga vuelve al snapshot también con `BLINDAJE_STATE=valkey`. | 2 | Cerrada · `ef9b5ae` |
| D1-13 | **Prometheus solo lee la API :8000** (`infra/prometheus.yml`). La API del stack completo (:8001: Valkey + OPA + Postgres) no aparece en Grafana. | DevOps | S | Las dos APIs aparecen en el tablero "BLINDAJE PSA · Operación", separadas por instancia. | 8 | Cerrada · `cdd34f5` |
| D1-14 | **Redis Insight no precarga la conexión.** Ignora las variables `RI_REDIS_*` (probado en 2.60.0 y 2.68.0). La conexión se registró por su API y quedó en el volumen `redisinsight-data`; con `docker compose down -v` se pierde. | DevOps | S | Conexión precargada al arrancar (archivo o script de arranque), o se acepta el paso manual ya documentado en `PLAN.md §4`. | 8 | Cerrada · `cdd34f5` |
| D1-15 | **Locust en Windows** (antes #4b). Locust (gevent) se satura y se cuelga en esta máquina antes que la API; la evidencia de carga se toma con `loadtest/carga_abierta.py`. Es una limitación de la herramienta, no de la solución. | DevOps | S | Locust corrido en Linux o Docker con la evidencia guardada, o se acepta como limitación conocida. | 8 | Cerrada · `0773da2` |

## Seguridad: revisión del 2026-11-25

Revisión de las superficies de la API frente a lo que promete la solución (decidir antes de autorizar, supervisión
humana, decisiones auditables). La identidad de las personas es D2-01 y D2-03; aquí, lo demás.

| ID | Deuda y evidencia | Rol | Esf. | Criterio de cierre | VSM | Estado |
|---|---|---|---|---|---|---|
| D2-07 | **`POST /v1/lista` metía cualquier destino al estado, sin registro.** Si el destino no cumplía `LISTABLE_RE`, caía en el `else` y entraba directo al estado vivo: un cajero o un corresponsal bloqueado para todos sus clientes, y la pantalla Lista lo mostraba como «venía en el estado inicial». | Backend + Seguridad | S | 422 para destinos no listables con y sin bitácora; prueba. | 2, 9 | Cerrada · `a852667` (2026-11-25). `api.py::lista` y `tests/test_api.py::test_lista_y_salud`; el caso `lista_restrictiva_cuenta_yuma` de `probar_casos.py` usaba `CPRUEBA-LISTA` (no listable) y pasa a `C9PRUEBA-LISTA`. |
| D2-08 | **Saturar OPA apagaba las reglas duras.** Con `BLINDAJE_RULES=opa`, si OPA no respondía en 50 ms `RuleEngine.evaluate` devolvía `[]`: SIM reciente, lista restrictiva y red de mulas desaparecían y decidía solo el modelo. | Backend + Seguridad | S | Respaldo con las mismas reglas en Python y la misma configuración; la decisión lo registra. | 3 | Cerrada · `0e9220b` (2026-11-25). Versión `python-respaldo:…` en la decisión y la bitácora, métrica `blindaje_reglas_respaldo_total`; pruebas en `tests/test_rules_decision.py`. Falta correr `-m integracion` con OPA arriba. |
| D2-09 | **El modo campaña podía negar el servicio.** Lo activa un solo administrador y solo exigía endurecer: con «retener» bajado hasta «desafiar», todo el tráfico riesgoso iba a los analistas durante 24 h. | Seguridad + ML | S | Tope medido en agosto para alertas y desafíos; sin simulación no hay campaña. | 7, 9 | Cerrada · `a4dce60` (2026-11-25). `configuracion.tope_campana`, `BLINDAJE_CAMPANA_MAX_X` (2); pruebas `test_campana_*`. |
| D2-10 | **El estado vivo se escribe sin credenciales y sin idempotencia.** `/v1/score`, `/v1/eventos` y `/v1/lista` aceptan a cualquiera que llegue a la API. Un evento con el dispositivo del atacante 11 minutos antes lo vuelve «conocido» (`features.py`: visto hace más de 600 s) y apaga la señal de dispositivo nuevo; operaciones falsas o repetidas vuelven frecuente un destino. Solo es aceptable porque la API escucha en 127.0.0.1. | Backend + Seguridad | M | Credencial de servicio del orquestador (API key o HMAC) en los tres endpoints; `id_transaccion` y `id_evento` se aplican una sola vez; revisar fechas fuera de orden o futuras. | 2, 9 | Cerrada · `385dca6` (2026-11-25). `X-API-Key` con `BLINDAJE_API_KEY` y falla cerrada (503); idempotencia en el estado (`reservar`/`recordar`/`liberar`, memoria y Valkey con SET NX); fecha futura → 422 (una sola fecha +8 días borraba los remitentes de 7 días de una mula: `test_una_fecha_futura_borraria_el_historial_de_una_mula`). El simulador califica por `/v1/demo/calificar` (solo `SIM-*`, solo con la demo). Pruebas: `tests/test_idempotencia.py`, `tests/test_api.py` y el contrato de `probar_casos.py`. |
| D2-11 | **Sin contrato de falla de `/v1/score`.** Si el motor o Valkey fallan, responde 500 y el orquestador no tiene instrucción: si autoriza, pasa todo. La bitácora descarta filas cuando su cola se llena (`audit.py`) y solo se cuenta en `/v1/salud`. | Backend + DevOps | S | Respuesta de degradación documentada (p. ej. retener sobre un monto) y alerta por `bitacora_descartadas` > 0. | 3, 8 | Cerrada (2026-11-26). `/v1/score` responde 200 con `degradada=true` y la política de `blindaje/degradacion.py` (solo campos de la operación; agosto: 85,6 % detectado, 41,6 % FP, 11 % de legítimas desafiadas). Contrato del orquestador en `PLAN.md`, Paso E. `/v1/eventos` 503 para reintentar. La bitácora cuenta también los lotes que no pudo escribir. Métricas `blindaje_degradadas_total`, `blindaje_bitacora_descartadas`, `blindaje_eventos_fallidos_total`; 6 alertas en `infra/prometheus-alertas.yml` (sin Alertmanager: no hay destino real). Probado en vivo apagando Valkey: respuesta degradada en ~110 ms. Pruebas: `tests/test_degradacion.py`. |

## Pasan a fases siguientes (antes listadas como Fase 1)

Estaban en la lista de Fase 1, pero su propia descripción las ubicaba más adelante. Se conservan aquí para no perder el rastro.

| Antes | Deuda | Fase nueva | Motivo |
|---|---|---|---|
| #1 | **Kafka como camino obligatorio de eventos.** Hoy existe (`blindaje/stream.py`, `bridge.py --kafka`), pero la demo usa por defecto `POST /v1/eventos`. Las transacciones actualizan el estado dentro de la API, no por un tópico `transactions`. | 3 | Con Kafka la demo depende de 3 contenedores más y de Valkey. El camino HTTP es igual de correcto para el sandbox. Va con Flink (Fase 3). |
| #3 | **Varios workers de la API.** El estado en memoria es por proceso: para varios workers hace falta `BLINDAJE_STATE=valkey`. Además, en Windows uvicorn no reparte bien las conexiones entre workers (en la prueba uno atendió 3 veces más que otro), y con Valkey en Docker Desktop cada viaje cuesta ~1,5 ms. | 3 | Un solo proceso ya rinde ~550 operaciones/s (150 TPS con p99 de 39 ms). Escalar con varios procesos queda para Linux/Kubernetes. Depende de D1-07. |
| #5 | **Reentrenamiento con las etiquetas de la consola.** Las etiquetas ya se guardan en la tabla `etiquetas`, pero `blindaje.train` todavía no las usa. | 2 | Necesita la política de qué etiqueta prevalece (analista frente a la verdad del caso) y versionado de modelos (Airflow + MLflow). |
| #6 | **Umbrales recalibrados a la prevalencia real.** La muestra trae 1,41 % de fraude y además está enriquecida en operaciones legítimas riesgosas. `report.json` proyecta ~1.090 alertas al día escalando frente al motor actual, pero solo un piloto en sombra lo confirma. | 2 | Requiere tráfico real anonimizado. |
| #7 | **Vigilancia de Cauca.** La auditoría de equidad marca Cauca: 17 legítimas retenidas frente a ~9 esperadas (p < 0,01), por cuentas más nuevas y montos más altos, no por variables de región. | 2 | Hay que revisarlo con mentores y con más datos antes de concluir. |
| #8 | **Cifrado en tránsito y en reposo.** Hoy todo corre en 127.0.0.1 sin TLS, y SQLite y Postgres no están cifrados. | 2 | Fuera del alcance de una demo local. Ver OpenBao y mTLS más abajo. |
| #9 | **Autenticación de la API y de la consola.** `/v1/score` y `/v1/lista` no piden credenciales, y la consola usa un nombre de analista libre. | 3 | Corre solo en local. En producción va detrás del API Gateway y Keycloak. La parte de `/v1/estado/recargar` pasó a D1-08. |

## Prioridad después del MVP (2026-11-25)

Orden de trabajo una vez cerrado el MVP. Sale de dos cosas: dónde está frágil la app (la revisión de seguridad de
arriba) y qué pesa en los criterios del caso (efectividad 30 %, viabilidad 20 %, explicabilidad 15 %, experiencia del
cliente 15 %, seguridad y cumplimiento 10 %). La efectividad ya está cerca del techo en sep–oct (99,8 % detectado,
46,3 % de falsos positivos): lo que falta es que esa cifra se sostenga y cubrir los criterios donde hoy no hay nada.

| # | Qué implementar | Qué parte frágil refuerza | Criterio | Deudas | Alcance mínimo |
|---|---|---|---|---|---|
| 1 | **Credencial de servicio e idempotencia** en `/v1/score`, `/v1/eventos` y `/v1/lista` | El estado vivo con el que decide el motor: hoy lo escribe cualquiera que llegue a la API. Un evento sembrado 11 minutos antes vuelve «conocido» el celular del atacante y apaga la señal de dispositivo nuevo. Es lo que un defraudador sí puede tocar | Efectividad, seguridad | D2-10 | API key o HMAC del orquestador; `id_transaccion` e `id_evento` se aplican una sola vez; fechas futuras o fuera de orden revisadas. No depende de Supabase |
| 2 | **Supabase JWT** para analistas y administradores | La identidad de las personas: auditoría, doble aprobación, bloqueos devueltos y hábeas data registran hoy un nombre libre | Explicabilidad, seguridad | D2-01, D2-03, luego D2-02 | Código por correo en el proyecto real; la API verifica el JWT y deja de aceptar `X-Analista` y `X-Admin` |
| 3 | **Contrato de falla de `/v1/score` + Alertmanager** | Los caminos que fallan abiertos: un 500 sin instrucción para el orquestador y la bitácora que descarta filas sin avisar | Viabilidad técnica | D2-11 | Respuesta de degradación documentada; alertas por p99 > 300 ms, `bitacora_descartadas` > 0, `blindaje_reglas_respaldo_total` > 0 y `reglas_ok=false` |
| 4 | **Passkeys FIDO2** para ejecutar el `desafiar` (WebAuthn directo, sin Keycloak) | La cifra de detección: cuenta los 1.217 desafíos de sep–oct como detectados, pero la huella del simulador es solo pantalla (`onHuella` no avisa a la API). El OTP por SMS no sirve contra la duplicación de SIM, que existe para robar ese código | Experiencia del cliente, efectividad | — | Registro y verificación en el simulador; el resultado vuelve a la decisión (superado → aprobar, fallido o «No fui yo» → retener) y a la bitácora. Contra la ingeniería social no sirve la passkey: ahí va un aviso con pausa |
| 5 | **Gitleaks + TLS** | Datos y secretos: sin cifrado en tránsito ni en reposo, credenciales de ejemplo en el compose | Seguridad y cumplimiento (el caso nombra el cifrado) | #8 | Gitleaks en pre-commit y CI; Caddy con TLS frente a la API; `ssl=on` en Postgres; `pgcrypto` en columnas sensibles. Linkerd, cert-manager y OpenBao siguen en Fase 2 |
| 6 | **Red de cuentas con NetworkX** en el caso del analista | Lo que el caso dice que las reglas no ven: «las redes de cuentas que reciben el dinero». No sube la detección (mulas y QR ya en 100 %); da explicabilidad y SARLAFT | Explicabilidad, presentación | — | Subgrafo del destino con solo operaciones anteriores al caso y un SVG propio. Apache AGE queda para producción |
| 7 | **Evidently** | Deriva sin vigilar: Grafana solo mira latencia y decisiones | Viabilidad técnica | — | Reporte de deriva agosto frente a sep–oct en la pantalla Modelo de la administración |
| 8 | **MLflow** (sin Airflow) | Versionado de modelos: hoy solo fecha y hash en `metadata.json` | Viabilidad técnica | #5 | `train.py` registra parámetros, métricas y artefactos. Reentrenar con las etiquetas de analistas no entra: mezclaría ventanas |

**No se priorizan:**
- Kafka obligatorio, Flink, Feast, Kubernetes + KEDA y Chaos Mesh: la latencia y los 150 TPS ya se cumplen (p99 de
  33 ms) y son contenedores frágiles en una demo en vivo. Van en el diagrama como hoja de ruta.
- Apache AGE y OpenSearch: NetworkX y Postgres cubren lo mismo a esta escala.
- Presidio, clasificador de reclamos, biometría de comportamiento y RootBeer: el caso no trae esos datos, y la regla
  es usar solo los datos entregados.
- Fairlearn: `fairness.py` ya audita, y corregir lo de Cauca exigiría la región, que está prohibida. A lo sumo, cruzar
  las cifras con `MetricFrame`.
- CAMARA SIM Swap API y QR firmados: serían una maqueta; `cambio_sim_48h` y el patrón del comercio ya los detectan.

## Tecnologías del VSM no implementadas (fases 2 a 5)

El orden de implementación está en «Prioridad después del MVP»; la columna Fase es la del VSM original.

| Tecnología | Para qué en el VSM | Estado en el MVP | Fase |
|---|---|---|---|
| Bytewax → Apache Flink | Variables por ventanas en streaming | Las ventanas se calculan en `features.py` con listas por cliente en memoria o Valkey | 3 |
| Feast | Almacén de variables en línea y fuera de línea | `features.py` es la única fuente de verdad, con prueba de paridad entre entrenamiento y línea | 2–3 |
| NetworkX → Apache AGE | Red de cuentas, mulas y SARLAFT | Contadores precalculados (remitentes distintos del destino, víctimas nuevas, entradas y salidas del origen) y lista restrictiva dinámica. Sin grafo ni componentes conexas | 4 |
| OpenSearch | Bitácora de auditoría consultable | SQLite o Postgres con variables, contribuciones SHAP y versiones por decisión | 2 |
| Keycloak + passkeys FIDO2 | Ejecutar el `desafiar` (autenticación reforzada) | La API devuelve `desafiar` y el mensaje al cliente; el simulador (`/app/cliente`) pide una huella simulada, pero su resultado no llega a la API | 3 |
| Apache Airflow + MLflow | Reentrenamiento semanal y registro de modelos | `python -m blindaje.train` manual; versión por fecha y hash en `metadata.json` | 2 |
| Fairlearn | Auditoría de equidad | `blindaje/fairness.py` propio (tasas por departamento y edad, prueba binomial) | 2 |
| Evidently | Deriva de datos y del modelo | No existe; Grafana solo muestra latencia, TPS y decisiones | 3 |
| OpenBao | Gestión de secretos | Credenciales de ejemplo en `docker-compose.yml` y `.env` (solo local) | 2 |
| Linkerd + cert-manager | mTLS entre servicios | Sin TLS | 2 |
| Presidio | Anonimizar textos (reclamos) | No aplica todavía: no hay textos en los datos | 4 |
| Gitleaks | Evitar subir secretos a Git | Solo `.gitignore`; falta el hook de pre-commit | 2 |
| Kubernetes + KEDA | Escalar con la demanda (picos de quincena) | Docker Compose local | 3 |
| Alertmanager | Alertas operativas | Prometheus sin reglas de alerta | 3 |
| Appsmith | Consola de casos de producción | `web/` (React + Vite) para analistas, administración y simulador del cliente | 3 |
| CAMARA SIM Swap API | Consultar al operador si hubo cambio de SIM | Se usa `cambio_sim_48h` y el evento `cambio_sim_detectado` de los datos | 5 |
| Lista compartida de mulas | Intercambio entre entidades | Lista restrictiva interna a partir de confirmaciones de analistas | 5 |
| Biometría de comportamiento | Ritmo de tecleo y forma de usar el celular | No hay estas señales en los datos | 5 |
| RootBeer, llamada activa (SDK OWASP MASVS) | Detectar root o llamada en curso durante la operación | No hay estas columnas en los datos del caso | 1 · 3 |
| QR firmados (PyJWT) | Evitar QR falsos | Se detecta el patrón del comercio que recibe de muchas víctimas nuevas | 4 |
| Clasificador de reclamos | Responder en menos de 3 días | No hay datos de reclamos | 4 |
| Chaos Mesh | Pruebas de resiliencia | Solo la degradación de OPA (si no responde en 50 ms, decide el modelo con `reglas_ok=false`) | 5 |

## Registro de cambios

- **2026-11-26:** D2-11 cerrada: decisión de degradación en `/v1/score` (nunca un 500 sin instrucción), contrato de falla para el orquestador y alertas en Prometheus.
- **2026-11-26:** se cierran D2-13 (clon limpio con Docker, reproducible bit a bit), D2-14 (sandbox oficial con todo en contenedores: mismas decisiones, p99 11,9 ms) y D2-15 (integración 8/8 y Rego 10/10).
- **2026-11-26:** D2-12 cerrada; se abren D2-13 (clon limpio después de D2-12), D2-14 (sandbox con la API en el contenedor) y D2-15 (pruebas de integración) para hacer al volver de Parrot. `.hallmark/` va al `.gitignore`.
- **2026-11-26:** servicio `preparar` en Docker (un clon nuevo corre solo con Docker); se abre D2-12, y se cierra: modelo oficial en Docker y presupuesto de desafíos coherente con la puerta (46,8 % FP, 918 alertas, p99 33 ms) al comparar el modelo entrenado en Linux con el de Windows.
- **2026-11-26:** se quitan los umbrales reales de `deudas.md` (D1-05) y de `web/src/lib/configuracion.test.ts`; la prueba usa valores sintéticos.
- **2026-11-25 (D2-10):** credencial de servicio, idempotencia y límite de fecha futura en la entrada del estado.

- **2026-11-25 (prioridad):** orden de tecnologías después del MVP según la revisión de seguridad y los
  criterios del caso. La tabla de tecnologías deja de citar Streamlit.

- **2026-11-25:** cerradas D2-04 (reaplicar el registro de la lista), D2-05 (guía de arranque) y D2-06 (render de
  Hallmark). Revisión de seguridad: cerradas D2-07 a D2-09; abiertas D2-10 (estado sin credenciales) y D2-11
  (contrato de falla).

- **2026-11-22:** interfaz del administrador (rama `admin`): reglas y umbrales con simulación en agosto y doble
  aprobación, modo campaña, lista restrictiva con registro, equipo y bloqueos devueltos, modelo, operación y
  cumplimiento (expediente, hábeas data, auditoría). Cuentas y roles queda en maqueta (D2-02). Nuevas D2-02 a D2-06.

- **2026-11-21 (cierre):** las 15 deudas de Fase 1 cerradas, cada una con prueba o medición. D1-03 resultó un
  problema de presentación (el modelo estaba bien); D1-15 mostró que la latencia de Locust es del propio cliente.
- **2026-11-21:** reorganización por prioridad con IDs `D1-NN`, rol, esfuerzo y criterio de cierre. Se sumaron 11 deudas nuevas encontradas en las pruebas de punta a punta (`probar_casos.py`), la infraestructura Docker y la revisión de la consola (D1-01 a D1-06, D1-09, D1-10 y D1-12 a D1-14). La antigua #9 se dividió (la parte de `/v1/estado/recargar` pasó a D1-08). Siete puntos pasaron a fases siguientes.
