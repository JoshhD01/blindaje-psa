# BLINDAJE PSA · Cómo se cerraron las deudas de la Fase 1 y qué hace hoy el sistema

Fecha: 2026-11-21 · Rama: `deudas-fase1` (sale de `main`) · Backlog original: [`deudas.md`](deudas.md)

## 1. Resumen

| | Antes | Después |
|---|---|---|
| Deudas de Fase 1 abiertas | 15 | **0** (15 cerradas, cada una con prueba o medición) |
| Commits | ninguno | ⟨pendiente⟩ commits atómicos, uno por deuda o grupo de deudas relacionadas |
| Pruebas automáticas (pytest) | 22 | ⟨pendiente⟩ (⟨pendiente⟩ corren sin datos ni modelo, como en el CI) |
| Pruebas de reglas en OPA | 6 | 9 |
| Linter | ninguno | `ruff` con 10 familias de reglas, 0 hallazgos |
| CI | ninguno | GitHub Actions: lint, pytest con cobertura y `opa test` |
| Cobertura de `blindaje/` + `console/` | sin medir | ⟨pendiente⟩ |

Hallazgos que cambiaron el diagnóstico:

- **D1-03 no era un defecto del modelo.** Con `destino_nuevo = 1` la contribución SHAP nunca es negativa en
  sep–oct (0 de ⟨pendiente⟩ operaciones). El −2,1 que se veía en T00091795 era `destino_nuevo = 0`: el destino ya
  era conocido y eso baja el riesgo. El defecto estaba en la consola, que mostraba el nombre de la variable
  sin su valor.
- **D1-07 era real y grave.** Con 8 hilos escribiendo el mismo cliente en Valkey, la versión anterior guardó
  63 de 320 actualizaciones (perdió el 80 %). La nueva guarda las 320.
- **D1-06 se cerró con una regla y no con más modelo.** El patrón "muchas víctimas nuevas hacia un mismo
  destino" casi no existe en los datos (0 veces en agosto, 2 en sep–oct), así que el modelo no puede aprenderlo.
  Una regla con umbral 3 lo cubre sin desafiar a ninguna operación legítima adicional.

## 2. Cómo se priorizó

El backlog ya estaba en P1 (antes de la demo), P2 (antes del piloto) y P3 (conveniente). Dentro de eso se
ordenó por **lo que protege el trabajo y la evidencia primero** y **lo que habilita la calidad después**:

1. **D1-01** primer commit: hasta ese momento todo existía solo en un disco.
2. **D1-02** la evidencia oficial del sandbox podía sobrescribirse con una demo.
3. **D1-09** CI y base de pruebas: desde aquí cada cambio pasa por lint y pruebas.
4. **D1-08** seguridad: un endpoint que reinicia el estado vivo sin control.
5. **D1-04 → D1-07 → D1-12** bitácora y estado (lo que otras deudas necesitan).
6. **D1-06 + D1-03 + D1-05** juntas: las tres tocan modelo y reglas y comparten un reentrenamiento y una
   evaluación completa en el sandbox.
7. **D1-10** pruebas de la consola, con la consola ya estable.
8. **D1-11 → D1-15 → D1-13 → D1-14** infraestructura.

## 3. Deuda por deuda

Formato: **problema** · **solución** · **evidencia** · archivos · commit.

### P1

**D1-01 · Repo sin commits.**
Problema: `master` vacío; todo el trabajo existía solo en un disco. Solución: rama `main`, primer commit
(revisando antes con `git add --dry-run` que no entren los datos del caso, `data/`, `models/`,
`policies/data.json` ni `.env`), `.gitattributes` con finales de línea LF y rama de trabajo `deudas-fase1`.
Evidencia: `git ls-files` no contiene datos confidenciales. Commits `dedb4f8`, `943d321`.

**D1-02 · `bridge --limite` pisaba la evidencia oficial.**
Solución: `ruta_metricas()` decide el archivo: una corrida completa escribe `models/sandbox_metrics.json`; una
parcial, `models/sandbox_metrics_demo.json`; `--salida` elige otro. Las métricas registran
`"corrida": "completa" | "parcial (N operaciones)"` y la consola avisa si muestra una parcial.
Evidencia: `tests/test_bridge.py` (6 pruebas). Archivos: `blindaje/bridge.py`. Commit `c8a2f58`.

**D1-03 · SHAP "destino nuevo baja el riesgo".**
Diagnóstico con datos: con `destino_nuevo = 1` la contribución nunca es negativa en sep–oct; la tasa de fraude
es ⟨pendiente⟩ veces mayor con destino nuevo (⟨pendiente⟩ frente a ⟨pendiente⟩). El caso del jurado era `destino_nuevo = 0`.
Solución: `blindaje/variables.py` da nombre y **valor** legibles a las 51 variables; la gráfica SHAP muestra
«destino nuevo para el cliente = no», «antigüedad de la cuenta = 12 días», «monto / saldo = 89 %», con una
nota que explica cómo leerla. Evidencia: prueba de regresión
`test_destino_nuevo_nunca_resta_riesgo_cuando_es_1` (falla si un reentrenamiento cambia esto) y
`tests/test_cola.py` para las etiquetas. Commits `78cb385`, `d428444`.

### P2

**D1-04 · La bitácora no guardaba `nivel_modelo`.**
Solución: columna nueva en SQLite y PostgreSQL con migración idempotente al arrancar (`ALTER TABLE … ADD
COLUMN`), que conserva las filas existentes; Postgres con `connect_timeout` para no colgar el arranque. El motor
la registra y la consola distingue **modelo / reglas / modelo y reglas**. Evidencia: `tests/test_audit.py`
(migración de un esquema viejo, idempotencia, escritor en segundo plano, tolerancia a errores, descarte con la
cola llena); la bitácora real (41.765 filas) y la de Postgres (10.983) se migraron sin pérdida. Commit `a88f8f1`.

**D1-05 · Escala del puntaje y prioridad de la cola.**
El puntaje calibrado puede ser bajo en una retenida (los umbrales se aplican a la probabilidad cruda) y la cola
usaba un piso arbitrario de 50 % para los casos de reglas. Solución: `train.py` mide la **precisión de cada
regla en agosto** (suavizado de Laplace) y la guarda en `report.json`; la prioridad es
`max(probabilidad, precisión de las reglas activadas) × monto`. La cola muestra además el **nivel del modelo**.
Precisiones medidas: lista restrictiva 78,6 %, SIM swap 91,7 %, dispositivo y destino nuevos 75,3 %, clave y
destino nuevo 78,0 %, intentos fallidos 98,6 %, red de mulas 50 % (sin disparos: sin evidencia). La lógica vive en
`blindaje/cola.py`. Evidencia: `tests/test_train.py`, `tests/test_cola.py`. Commits `78cb385`, `d428444`.

**D1-06 · Brecha en la red de mulas.**
Solución: regla `RED_MULA` (desafiar) en `rules.py` y `blindaje.rego`: salida a un destino nuevo que en 24 h
recibió de `red_victimas_min` (3) o más clientes que le enviaban por primera vez. El umbral sale de los datos:
con 2 desafiaría 2 legítimas en agosto; con 3, ninguna. Las decisiones de sep–oct no cambian (el modelo ya
retenía los 2 casos del patrón) y `mula_solo_red` de `probar_casos.py` pasa de `aprobar` a `desafiar`.
Evidencia: pruebas en Python y Rego, y **paridad Python ↔ OPA con 400 entradas aleatorias**. Commit `78cb385`.

**D1-07 · Escrituras no atómicas en Valkey.**
Solución: `ValkeyStore._actualizar()` con `WATCH/MULTI/EXEC` y reintentos; la lógica de `apply_txn` sigue en
un solo lugar (no se duplicó en Lua). También se corrigió un caso borde: la transferencia a la propia cuenta
escribía dos copias del mismo documento. Evidencia: `tests/test_state.py` (concurrencia real con hilos,
paridad memoria ↔ Valkey); la versión anterior guardaba 63 de 320 actualizaciones; costo: p50 3,4 ms por
escritura. Commit `ef9b5ae`.

**D1-08 · `POST /v1/estado/recargar` expuesto.**
Solución: solo existe con `BLINDAJE_MODO_PRUEBAS=1`; sin la bandera responde 404 y no aparece en `/docs`. El
puente se detiene con un mensaje claro si no puede reiniciar el estado (evita métricas contaminadas).
Evidencia: `tests/test_api.py` (con un motor falso, corre en el CI). Commit `294288e`.

**D1-09 · Sin CI.**
Solución: `.github/workflows/ci.yml` con dos trabajos: Python (ruff + pytest con cobertura) y reglas (`opa test`
con los umbrales de ejemplo). `ruff.toml` y `requirements-dev.txt`. Las pruebas que necesitan los datos del caso
(NDA) o el modelo se **saltan con el motivo**, así el CI corre sin filtrar datos. Evidencia: simulación local sin
datos ni modelo ni `policies/data.json`. Commit `0d6916e`.

**D1-10 · La consola sin pruebas.**
Solución: `tests/test_console.py` con `streamlit.testing.v1.AppTest` sobre una bitácora sintética: orden de la
cola, filtros, etiquetado, bloqueo con confirmación, analista vacío, auditoría, indicadores y bitácora vacía. La
lógica pura se sacó a `blindaje/cola.py` (`tests/test_cola.py`). Commit `d428444`.

**D1-11 · Sin Docker para la aplicación.**
Solución: `Dockerfile` (Python 3.13 slim, usuario sin privilegios) y perfiles de compose: `app` (API + consola),
`evaluacion` (sandbox + puente) y `carga` (Locust). Los datos del caso, el modelo y el estado se montan y **nunca
entran a la imagen** (`.dockerignore`). El sandbox del reto escucha solo en `127.0.0.1` y no se modifica: el
puente comparte su red (`network_mode: service:sandbox`). Evidencia: ⟨pendiente⟩. Commit `cdd34f5`.

### P3

**D1-12 · La recarga no funcionaba con Valkey.**
Solución: `reload()` en ambos estados; `warm_state` reutiliza `ValkeyStore.replace_with`. Evidencia:
`test_valkey_recarga_desde_snapshot`. Commit `ef9b5ae`.

**D1-13 · Prometheus solo veía una API.**
Solución: etiqueta `instancia` (`local`, `local-stack-completo`, `contenedor`) y variable `$instancia` en Grafana;
latencia y operaciones por segundo por instancia. Evidencia: ⟨pendiente⟩. Commit `cdd34f5`.

**D1-14 · Redis Insight sin la conexión.**
Solución: servicio `redisinsight-init` que registra `valkey:6379` por la API de Redis Insight si no existe.
Evidencia: se borró la conexión, el servicio la recreó y una segunda corrida solo informó que ya existía.
Commit `cdd34f5`.

**D1-15 · Locust en Windows.**
Solución: Locust corre en Linux (perfil `carga`) contra la API del contenedor. Evidencia: ⟨pendiente⟩.
Commit `cdd34f5`.

## 4. Calidad del código

**Pruebas por tipo.**

| Tipo | Archivos | Necesita |
|---|---|---|
| Unitarias | `test_bridge`, `test_train`, `test_cola`, `test_audit`, `test_rules_decision`, parte de `test_api` y `test_state` | nada (corren en el CI) |
| De punta a punta de la consola | `test_console` | nada |
| Con datos y modelo | `test_features` (sin información del futuro, paridad entrenamiento ↔ línea), `test_model`, `test_baseline`, parte de `test_api` | datos del caso y `models/` (local) |
| Integración | `-m integracion`: concurrencia y recarga en Valkey, paridad Python ↔ OPA | `docker compose up -d valkey opa` |
| Del sistema | `probar_casos.py --infra` (16 casos de decisión, contrato HTTP, 9 servicios) | API corriendo |

**Código muerto o duplicado eliminado.**

- Lista de columnas de la API repetida en 5 archivos → `datos.operaciones_api()` y `datos.NO_API`.
- `Literal` de la API repetidos a mano → salen de `features.TIPOS_OPERACION` / `TIPOS_DESTINO`.
- Cálculo de alertas escaladas duplicado en `train.py`; asignación muerta en `datos.stream()`.
- `Scorer.score_one` y `Scorer.raw` (solo los usaba una prueba).
- Registro de dispositivos duplicado en `apply_txn` / `apply_event` → `_recordar_dispositivo()`.
- Bucle de aplicación del flujo repetido en `replay.build_features` / `warm` → `_aplicar()`.
- Formatos de días y minutos repetidos en `reasons.py` y la consola → `blindaje/variables.py`.
- Vaciado + carga de Valkey repetidos en `warm_state` → `ValkeyStore.replace_with()`.
- `ORDEN` copiado en `probar_casos.py`; el mecanismo de "brechas" quedó sin uso al cerrar D1-06.
- Respaldo para la llave antigua `decisiones_escudo` y la variable `_IDX` sin uso en `reasons.py`.
- `zip(strict=True)` donde las secuencias deben coincidir: un desfase ahora falla en vez de perder datos.

**Un error que introduje y atrapé.** Al pasar los decimales a coma, una variable `dec` tapó la función `dec()`
y la pestaña de auditoría se caía (`TypeError`). Lo detectó la revisión en el navegador; hoy lo cubre
`test_auditoria_muestra_valores_y_nivel`.

## 5. Qué hace hoy el sistema

BLINDAJE PSA califica cada operación de Yuma Pay **antes de autorizarla** y responde `aprobar`, `desafiar`,
`retener` o `rechazar` con un puntaje, el nivel que decidía el modelo solo, hasta 3 razones en español y un
mensaje para el cliente. **Nunca bloquea cuentas**: eso lo decide un analista en la consola.

**Flujo de una operación** (`POST /v1/score`, `blindaje/engine.py`):

1. Lee el estado vivo del cliente y del destino (memoria o Valkey, `state.py`).
2. Calcula 50 variables con el estado **anterior** a la operación (`features.py`, la misma función que usa el
   entrenamiento; la paridad está probada).
3. Isolation Forest (anomalía) + XGBoost → probabilidad cruda → nivel del modelo por umbrales (`model.py`).
4. Reglas duras en Python o en OPA (`rules.py` ≡ `blindaje.rego`); gana la decisión más estricta (`decision.py`).
5. Razones desde SHAP y las reglas (`reasons.py`); el estado se actualiza con la operación (atómico en Valkey).
6. La bitácora guarda la decisión, `nivel_modelo`, variables, contribuciones y versiones en segundo plano
   (`audit.py`).

**Componentes.**

| Componente | Qué hace | Dónde |
|---|---|---|
| API de decisión | `/v1/score`, `/v1/eventos`, `/v1/lista`, `/v1/salud`, `/metrics`; `/v1/estado/recargar` solo en modo pruebas | `blindaje/api.py` |
| Entrenamiento | split temporal may–jul / ago / sep–oct, umbrales, reporte con línea base, equidad y precisión de reglas | `blindaje/train.py` |
| Puente al sandbox | evaluación oficial operación por operación | `blindaje/bridge.py` |
| Consola de analistas | cola priorizada, etiquetado, bloqueo con confirmación, indicadores, auditoría | `console/app.py`, `blindaje/cola.py` |
| Infraestructura | Valkey, OPA, PostgreSQL, Kafka, Prometheus, Grafana, Adminer, Redis Insight, Kafka UI | `docker-compose.yml` |
| Aplicación en contenedores | perfiles `app`, `evaluacion`, `carga` | `Dockerfile`, `docker-compose.yml` |

**Resultados actuales (septiembre–octubre, nunca vistos por el modelo).**

⟨pendiente: tabla con la evaluación oficial nueva⟩

## 6. Cómo verificarlo

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m ruff check .                                   # 0 hallazgos
python -m pytest                                         # todo (sin datos/modelo, se saltan con motivo)
docker compose up -d valkey opa; python -m pytest -m integracion
MSYS_NO_PATHCONV=1 docker compose run --rm opa test /policies -v     # 9/9 (Git Bash)

$env:BLINDAJE_MODO_PRUEBAS="1"; uvicorn blindaje.api:app --host 127.0.0.1 --port 8000
python probar_casos.py --infra                           # 16 casos + contrato + servicios
docker compose --profile app up -d --build               # app en contenedores
docker compose --profile app --profile carga run --rm locust
```

## 7. Lo que queda abierto (honesto)

- **El CI todavía no corrió en GitHub**: el repo no tiene remoto. El workflow se validó reproduciendo sus pasos
  en local (pruebas sin datos ni modelo, `opa test` con los umbrales de ejemplo). Corre en el primer `push`.
- **Las pruebas con datos no corren en el CI** porque los datos del caso están bajo NDA. Corren en local.
- `RED_MULA` está validada con casos construidos; en los datos reales del caso no hay suficientes ejemplos del
  patrón para medir su precisión (por eso la consola la ordena con 50 %, "sin evidencia").
- Las deudas de fases 2 a 5 siguen en [`deudas.md`](deudas.md).
