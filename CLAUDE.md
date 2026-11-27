# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Qué es

BLINDAJE PSA: motor antifraude en tiempo real para Yuma Pay (organización ficticia de una hackatón). Califica cada
operación **antes de autorizarla** y responde `aprobar` / `desafiar` / `retener` / `rechazar` con puntaje, razones en
español y mensaje al cliente. **Nunca bloquea cuentas**: eso lo decide un analista en la interfaz web (`web/`). Código, nombres,
mensajes y documentación en español; la marca propia es "BLINDAJE PSA" (paquete `blindaje`, variables `BLINDAJE_*`).

Documentos de referencia: `PLAN.md` (plan, comandos, resultados, guion de demo), `deudas.md` (backlog por fase),
`SOLUCION_DEUDAS_FASE1.md` (cómo se cerró la Fase 1 y qué hace hoy el sistema), `supabase/README.md` (ingreso y roles).

## Reglas del proyecto

- `Caso_de_estudio_Yuma_Pay/` es el paquete del reto, bajo NDA y fuera de git. **No leer ni usar `00_Organizadores/`**
  (muestra cómo se simuló el fraude). No modificar su contenido (por ejemplo, el sandbox `04_Sandbox_API/mock_api.py`
  escucha solo en 127.0.0.1 a propósito; en Docker el puente comparte su red).
- Nunca versionar `data/`, `models/`, `policies/data.json` (umbrales reales) ni `.env`. En documentos y demos usar
  `config/*.example.json`.
- Evaluación honesta: entrenamiento may–jul, calibración/umbrales en agosto, **solo se decide sep–oct**
  (`config.TRAIN_END`, `config.VALID_END`). No mezclar ventanas. La simulación de la administración usa solo agosto.

## Comandos (Windows, PowerShell; `.venv` con Python 3.13)

```powershell
pip install -r requirements-dev.txt            # núcleo + ruff + pytest-cov (requirements-infra.txt: Valkey/Postgres/Kafka)
python -m ruff check .                         # lint (ruff.toml); debe quedar en 0
python -m pytest                               # todo
python -m pytest tests/test_cola.py::test_filtros          # una prueba
python -m pytest -m integracion                # necesita `docker compose up -d valkey opa`
python -m pytest -m "not integracion" --cov=blindaje --cov=console

python -m blindaje.train                       # ~20 s → models/ (modelo, umbrales, report.json); determinista por plataforma
docker compose --profile app run --rm preparar python -m blindaje.preparar --forzar   # modelo OFICIAL (Docker = referencia, D2-12)
python -m blindaje.warm_state                  # estado hasta 2026-09-01 → data/state_snapshot.pkl (y Valkey si BLINDAJE_STATE=valkey)
python -m blindaje.preparar [--forzar]         # solo lo que falte: policies/data.json de ejemplo, train, warm_state (servicio preparar en Docker)
$env:BLINDAJE_MODO_PRUEBAS="1"; uvicorn blindaje.api:app --host 127.0.0.1 --port 8000   # BLINDAJE_API_KEY en .env (si no, 503)
$env:BLINDAJE_DEMO="1"                         # + simulador del cliente en /app/cliente (/v1/demo/*; si no, 404)
python Caso_de_estudio_Yuma_Pay\04_Sandbox_API\mock_api.py   # sandbox :8080
python -m blindaje.bridge --mostrar [--limite 500]           # evaluación oficial sep–oct (~20 min)
cd web; npm ci; npm run build                  # web de analistas → http://127.0.0.1:8000/app (npm run dev: :5173 con proxy a /v1)
npm test                                       # (en web/) pruebas de la web con vitest
python probar_casos.py [--api URL] [--infra]   # 16 casos de punta a punta + contrato HTTP + servicios Docker
python -m loadtest.carga_abierta --tps 150 --segundos 60     # evidencia de carga (Locust mide su propia cola)

docker compose up -d                           # infraestructura opcional
docker compose --profile app up -d --build     # API con la web en contenedores; preparar entrena y calcula el estado si faltan (perfiles: app, evaluacion, carga)
MSYS_NO_PATHCONV=1 docker compose run --rm opa test /policies -v   # reglas Rego (Git Bash)
sh supabase/pruebas/correr.sh                  # migración de Supabase + 9 pruebas en un Postgres desechable
```

Trampas del entorno:
- Usar `127.0.0.1`, nunca `localhost` (Windows intenta IPv6 primero: ~2 s por conexión).
- En Git Bash, rutas que empiezan con `/` (p. ej. `/policies`, `/app/...`) necesitan `MSYS_NO_PATHCONV=1`.
- `PYTHONIOENCODING=utf-8` para ver acentos en la terminal.
- Heredocs de bash con comillas anidadas fallan en esta herramienta: para parches o scripts largos, escribir un
  archivo `.py` y ejecutarlo.
- Pruebas sin los datos del caso o sin `models/` se saltan con motivo (así corre el CI); no es un fallo.

## Arquitectura

**Flujo de una operación** (`POST /v1/score` → `blindaje/engine.py::BlindajeEngine.score`):
estado vivo (`state.py`) → variables (`features.compute`) → Isolation Forest + XGBoost (`model.Scorer.score_fast`) →
nivel del modelo por umbrales → reglas duras (`rules.py`) → gana la más estricta (`decision.combine`) → razones SHAP
(`reasons.py`) → actualizar estado → bitácora en segundo plano (`audit.py`).

Invariantes que cruzan archivos:
- **`features.py` es la única fuente de verdad de las variables.** El mismo código corre al entrenar
  (`replay.build_features`, recorrido temporal con `datos.stream`) y en línea (`engine.py`). Las variables se calculan
  con el estado ANTERIOR y luego se actualiza el estado. `tests/test_features.py` verifica que no hay información del
  futuro y la paridad entrenamiento ↔ línea. Agregar o cambiar una variable obliga a reentrenar (`Scorer` valida que
  `metadata.json["features"] == MODEL_FEATURES`). Variables prohibidas por no discriminación: departamento, edad,
  departamento de la IP en bruto, saldo en bruto, tipo de cliente.
- **Degradación (D2-11):** si `engine.score` no puede calificar (estado, modelo o reglas lanzan), responde con
  `blindaje/degradacion.py` (solo campos de la operación; `degradada=true`, `nivel_modelo="sin_modelo"`,
  `version_reglas="degradacion-1"`), sin escribir el estado y liberando la reserva de idempotencia. `FechaFutura` y
  `OperacionRepetida` siguen siendo 422/409. `/v1/eventos` con el estado caído es 503 (reintentar). Contrato del
  orquestador en `PLAN.md` (Paso E); alertas en `infra/prometheus-alertas.yml`.
- **Reglas duras en dos lenguajes:** `blindaje/rules.py::evaluate_rules` ≡ `policies/blindaje.rego` (mismo contrato
  `{"txn", "f"}` → `{"acciones"}`). Una regla nueva va en ambos, en `USED_FEATURES`, en `RULE_TEXT`, en
  `config/opa-data.example.json` (+ `policies/data.json` local), en `tests/test_rules_decision.py` y en
  `policies/blindaje_test.rego`. La prueba de integración `test_python_y_opa_deciden_igual` compara ambas. Con
  `BLINDAJE_RULES=opa`, si OPA no responde en 50 ms las mismas reglas corren en Python con `rules.cfg` (versión
  `python-respaldo:…` en la decisión, métrica `blindaje_reglas_respaldo_total`); `reglas_ok=false` solo si tampoco el
  respaldo evaluó.
- **Plataforma de referencia del modelo (D2-12):** Windows y Linux no entrenan el mismo modelo bit a bit (punto
  flotante). El oficial (cifras del pitch y `sandbox_metrics.json`) se entrena en la imagen Docker; Windows carga
  esos `models/` y decide igual. `metadata.json["plataforma"]` y `/v1/salud.modelo_entrenado_en` lo dicen.
  `train.pick_thresholds` cuenta el presupuesto de desafíos sobre las **legítimas** de agosto, con los desafíos de las
  reglas (`rule_rank`), igual que la puerta: así el ruido de plataforma no decide la puerta.
- **Dos escalas de puntaje:** los umbrales (`models/thresholds.json`) se aplican a la probabilidad **cruda**; el
  `puntaje` que se muestra es **calibrado** (isotónica). Una retenida puede mostrar 3 %. La cola de analistas ordena por
  `max(puntaje, precisión de las reglas activadas) × monto` (`blindaje/cola.py`; precisiones en
  `report.json["precision_reglas_validacion"]`).
- **Estado vivo:** `MemoryStore` (por defecto, snapshot pickle) o `ValkeyStore` (`BLINDAJE_STATE=valkey`, escrituras
  atómicas con WATCH/MULTI y reintentos con jitter). Ambos implementan `read`, `update_txn`, `update_event`,
  `add_lista`, `reload`, y `reservar`/`recordar`/`liberar` (idempotencia). La memoria es por proceso: varios workers
  exigen Valkey.
- **Entrada del estado (D2-10):** `/v1/score`, `/v1/eventos`, `/v1/lista` y `/v1/estado/recargar` piden `X-API-Key`
  (`BLINDAJE_API_KEY`; sin ella 503, falla cerrada; los clientes propios usan `config.cabeceras_servicio()`).
  `engine.score` aplica cada `id_transaccion` una vez (huella del contenido: repetida → decisión guardada con
  `repetida=true`, sin estado ni bitácora; otro contenido → 409) y cada `id_evento` no vacío una vez. Una fecha más
  adelante que el reloj del servidor (`BLINDAJE_MAX_ADELANTO_S`: 5 min, 7 días con la demo) es 422: al recortar
  ventanas borraría historial. Recargar el snapshot olvida lo visto. Las pruebas de carga usan ids únicos por corrida.
- **Bitácora:** `AuditLog` encola y escribe en lotes en un hilo (SQLite por defecto, Postgres con
  `BLINDAJE_AUDIT=postgres`); las contribuciones SHAP de las aprobadas se calculan ahí en lote. Columnas nuevas van en
  `audit.COLUMNS`, `SQLITE_SCHEMA`, `infra/postgres/init.sql` y `MIGRACIONES` (migración idempotente al arrancar).
- **Interfaz de analistas**: `web/` (React + Vite + Tailwind, tema Wayfind de Hallmark: Chivo Mono, tokens en
  `web/src/tokens.css`, sello y registro de excepciones al inicio de `app.css`; `npm run build` deja `web/dist`, que
  FastAPI sirve en `/app` con fallback a `index.html`). Sus datos salen de `/v1/analista/*` (`blindaje/api_analistas.py`):
  consultas en `blindaje/bitacora.py`, lógica de la cola (origen, prioridad, filtros) en `blindaje/cola.py`, nombres y valores
  legibles de variables en `blindaje/variables.py`. La identidad viaja en la cabecera `X-Analista` hasta cerrar D2-01.
  Pruebas: `tests/test_api_analistas.py` (bitácora sintética) y `web/src/**/*.test.ts` (vitest). Las gráficas son SVG
  propios (`components/Graficas.tsx`: `Barras`, `Linea`) y la SHAP es `Contribuciones.tsx`. Revisión de diseño:
  `/hallmark audit web/src` (sloplint con `--scope app --render` y un `--url` por pantalla con la API arriba; el render
  necesita `HALLMARK_PUPPETEER=%USERPROFILE%\.hallmark-tools`, donde está `puppeteer-core`, fuera del repo).
- **Interfaz del administrador** (`/app/admin`, `blindaje/api_admin.py` → `/v1/admin/*`, identidad en `X-Admin` hasta
  D2-01): supervisa y gobierna, **no revisa casos** (la revisión con `X-Admin` da 403). Datos en `blindaje/administracion.py`
  (subclase de `Bitacora`; tablas en `audit.TABLAS_ADMIN`, creadas al arrancar en SQLite y Postgres; toda acción va a
  `auditoria_admin`). Reglas y umbrales viven como **versiones** en `config_versiones` (`blindaje/configuracion.py`):
  una sola activa, aplicada en caliente al motor (y a OPA con `PUT /v1/data/blindaje_cfg`) y copiada a
  `policies/data.json` + `models/thresholds.json`; un hilo por proceso sincroniza cada `BLINDAJE_ADMIN_SYNC_S` y vence
  campañas y entradas de la lista. Un modelo nuevo registra su base desde los archivos. Cambios: propuesta → simulación
  en agosto (`blindaje/simulacion.py`, `models/simulacion_agosto.pkl` que escribe `train.py`; nunca sep–oct) →
  aprobación de otro administrador (`solicitudes`, 409 si la base cambió). Modo campaña: un administrador, solo
  endurece (`configuracion.es_mas_estricta`), ≤ 24 h, vuelve solo, y no puede multiplicar las alertas ni los desafíos
  de agosto por más de `BLINDAJE_CAMPANA_MAX_X` (2; `configuracion.tope_campana`, falla cerrada sin simulación). Una regla se apaga con `reglas_inactivas` (Python y
  Rego). Lista restrictiva con registro en `blindaje/lista.py`; quitar pide doble aprobación. Bloqueos: el
  administrador los devuelve y los resuelve un analista distinto (`POST /v1/analista/casos/{id}/bloqueo`). Los umbrales
  solo salen por `/v1/admin/config`: el expediente y el hábeas data muestran versiones.
- **Simulador del cliente** (`/app/cliente`, fuera de `Marco`; `blindaje/api_demo.py` → `/v1/demo/*` solo con
  `BLINDAJE_DEMO=1`): la app de Yuma Pay en un celular (`web/src/components/cliente/`, lógica pura en
  `web/src/lib/simulador.ts`). La operación va a `POST /v1/demo/calificar` (misma calificación que `/v1/score`, sin credencial porque corre
  en el navegador; solo ids `SIM-*`), que **sí** entra a la cola (marca
  `simulador` en `api_analistas`; `DEMO-*`/`PRUEBA-*` siguen ocultos). Perfiles y escenarios en `blindaje/simulador.py`
  (datos < `VALID_END`, sin variables prohibidas, umbrales vivos de `engine.rules.cfg` sin mostrarlos). Los antecedentes
  (`hace_s` relativo al envío) se siembran con `store.update_event/update_txn` sin bitácora. El reloj de la demo solo
  avanza (el estado no admite operaciones del pasado). Pruebas: `tests/test_api_demo.py`, `web/src/lib/simulador.test.ts`.
- **Origen de una detención** (`cola.origen`): «reglas» solo si el modelo la dejaba pasar (aprobar/desafiar); si el modelo
  ya la retenía y una regla la subió a rechazar, es «modelo y reglas».
- **Lista restrictiva desde la interfaz y desde `POST /v1/lista`** (422 si no cumple, con o sin bitácora): solo entran destinos que cumplen `datos.LISTABLE_RE` (cuentas y comercios);
  un cajero o corresponsal bloquearía a todos los clientes de ese punto.
- **Configuración:** todo por variables de entorno en `blindaje/config.py` (carga `.env` sin pisar lo ya definido).
  `POST /v1/estado/recargar` solo existe con `BLINDAJE_MODO_PRUEBAS=1`; el puente lo necesita para no contaminar las
  métricas.
- **Evidencia:** `bridge.py` escribe `models/sandbox_metrics.json` solo en corridas completas; con `--limite` va a
  `sandbox_metrics_demo.json`. `train.py` escribe `models/report.json` (línea base, sep–oct, equidad, puerta de calidad).
- **Supabase** (`supabase/`): ingreso sin contraseña con código por correo y roles `usuario` / `analista` /
  `administrador`. Los permisos se comprueban contra la tabla `roles_usuario` (`public.tiene_rol`, `public.mi_rol`), no
  contra el JWT; el JWT lleva `user_role` solo para elegir interfaz. Una sesión abierta con contraseña (claim `amr`) no
  recibe permisos. Aún no está conectado a la web ni a la API (deuda crítica D2-01 en `deudas.md`).

## Git

Rama principal `main`; trabajo en ramas (`deudas-fase1`, `auth-supabase`). Commits atómicos estilo Conventional
Commits en español, referenciando el ID de deuda (`D1-NN`) cuando aplica. Remoto `origin`: github.com/JoshhD01/blindaje-psa (privado; el historial anterior a `5121917` tiene umbrales reales en `deudas.md`, limpiarlo antes de hacerlo público).
