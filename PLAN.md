# Plan de ejecución en VS Code — BLINDAJE PSA (MVP, Fase 1)

**Objetivo del MVP:** calificar cada operación de Yuma Pay **antes de autorizarla**, en menos de 300 ms y con picos de 150 transacciones por segundo, bajando los falsos positivos por debajo del 60 % sin dejar pasar más fraude, explicando cada decisión y sin bloquear cuentas sin un analista.

El repositorio está construido sobre el paquete del reto (`Caso_de_estudio_Yuma_Pay/`): sus datos (`03_Datos/`), su línea base (`linea_base.py`) y su sandbox (`04_Sandbox_API/mock_api.py`). El núcleo corre **sin Docker**. Valkey, OPA, PostgreSQL, Kafka, Prometheus y Grafana son adaptadores opcionales en `docker-compose.yml`. Lo que falta del stack completo está en [`deudas.md`](deudas.md).

---

## 0. Mapa: paso del VSM → archivo → tecnología

| Paso del VSM | Qué hace | Archivo | Tecnología (por defecto → opcional) |
|---|---|---|---|
| 1. Capturar el evento | Recibe operaciones y eventos de sesión | `blindaje/api.py` (`/v1/score`, `/v1/eventos`), `blindaje/bridge.py`, `blindaje/stream.py` | HTTP → Apache Kafka |
| 2. Enriquecer el contexto | Perfil vivo, secuencia de toma de cuenta, señales de mula y lista restrictiva | `blindaje/features.py`, `blindaje/state.py` | Memoria → Valkey |
| 3. Calificar el riesgo | Modelo + reglas duras | `blindaje/model.py`, `blindaje/train.py`, `blindaje/rules.py`, `policies/blindaje.rego` | XGBoost + Isolation Forest; reglas en Python → OPA |
| 4. Explicar la decisión | Razones en español, mensaje al cliente y bitácora | `blindaje/reasons.py`, `blindaje/audit.py` | SHAP nativo de XGBoost; SQLite → PostgreSQL |
| 5. Decidir con fricción justa | `aprobar` / `desafiar` / `retener` / `rechazar` | `blindaje/decision.py`, `blindaje/engine.py` | FastAPI |
| 6. Revisar casos priorizados | Cola por riesgo × monto; bloqueo solo por analista | `web/`, `blindaje/api_analistas.py` | React + FastAPI |
| 7. Aprender | Etiquetas del analista para reentrenar | tabla `etiquetas` (Fase 2: Airflow + MLflow) | SQLite / PostgreSQL |
| 8. Vigilar | Latencia, TPS, decisiones y fallas de reglas | `/metrics`, `infra/prometheus.yml`, `infra/grafana/` | Prometheus + Grafana |
| 9. Proteger y cumplir | No discriminación, confidencialidad | `blindaje/fairness.py`, `.gitignore` | Auditoría propia (Fase 2: Fairlearn) |
| Evidencia | Línea base, sandbox y carga | `blindaje/baseline.py`, `models/report.json`, `models/sandbox_metrics.json`, `loadtest/locustfile.py` | Locust |

```
YUMA/
├── Caso_de_estudio_Yuma_Pay/   # paquete del reto (no se modifica)
├── blindaje/                   # paquete Python: datos, variables, modelo, reglas, API, puente, Kafka
├── web/                        # interfaz de analistas y del administrador (React + Vite), servida en /app y /app/admin
├── policies/                   # reglas en Rego + pruebas (data.json local, confidencial)
├── config/                     # umbrales y reglas de EJEMPLO (ficticios)
├── loadtest/                   # Locust
├── infra/                      # Postgres, Prometheus, Grafana
├── tests/                      # pytest
├── data/  models/              # se generan; NO se suben a Git
├── docker-compose.yml          # infraestructura opcional
├── deudas.md                   # lo que falta del stack completo
└── .vscode/                    # depuración, tareas y extensiones
```

---

## 1. Lo que el caso cambió frente al plan original

| Tema | Plan original | Caso real → decisión |
|---|---|---|
| Datos | `data_gen.py` sintético propio | Se usan los CSV del caso: `transacciones.csv` (120.972, 1,41 % fraude), `eventos_app.csv`, `clientes.csv`, `alertas.csv` |
| Decisiones | APROBAR / VERIFICAR / RETENER | Las del sandbox: `aprobar`, `desafiar`, `retener`, `rechazar` (`rechazar` solo con destino reportado) |
| Línea base | 92,7 % de FP simulado | `linea_base.py`: 89,0 % FP y 62,6 % detectado en toda la muestra; **91,7 % FP y 56,5 % en sep–oct** |
| Señales | `call_active`, `rooted_device` | No existen en los datos; se usan las que trae el caso más las calculadas (sección 4) |
| Evaluación | `report.json` propio | Split temporal + sandbox oficial: solo se deciden sep–oct (lo anterior entrena y calienta el estado) |
| Desafiar | — | El sandbox cuenta `desafiar` como detectado y no como falso positivo → **presupuesto de desafíos de 3 %** para no trasladar la fricción al cliente |
| `00_Organizadores/` | — | No se lee: muestra cómo se simuló el fraude y el README pide no compartirlo |

---

## 2. Requisitos y entorno (15 minutos)

- VS Code, **Python 3.12 o 3.13**, Git. Docker Desktop solo para la infraestructura opcional.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt            # núcleo
pip install -r requirements-dev.txt        # calidad: ruff y cobertura (incluye el núcleo)
pip install -r requirements-infra.txt      # opcional: Valkey, Postgres, Kafka
copy .env.example .env
copy config\opa-data.example.json policies\data.json   # umbrales de reglas (luego los reales, confidenciales)
```

`Ctrl+Shift+P` → **Python: Select Interpreter** → `.venv`. Si PowerShell bloquea la activación: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

> **Windows:** usa `127.0.0.1` y no `localhost`. Con `localhost` cada conexión intenta primero IPv6 y espera ~2 s.

**Listo cuando:** `python -m ruff check .` no reporta nada y `python -m pytest` pasa. Sin los datos del caso o
sin modelo entrenado, las pruebas que los necesitan se saltan con el motivo (así corre el CI en GitHub Actions,
`.github/workflows/ci.yml`). Las de integración (`-m integracion`) necesitan Valkey y OPA del compose.

---

## 3. Construcción paso a paso (núcleo, sin Docker)

### Paso A — Línea base (Datos)
```powershell
python -m blindaje.baseline
```
Reproduce el caso (9.687 alertas, 89,0 % FP, 62,6 % detectado, 85,4 % del monto) y calcula la misma medida en sep–oct.

### Paso B — Variables (Datos)
`blindaje/features.py` es la **única fuente de verdad**. El mismo código se usa al entrenar (recorrido temporal en `replay.py`) y en línea (`engine.py`). Las pruebas `test_sin_informacion_del_futuro` y `test_paridad_entrenamiento_vs_linea` lo garantizan.

- **De la operación:** tipo, canal, tipo de destino, monto, hora y madrugada, destino nuevo, dispositivo nuevo, cambio de clave en 24 h, cambio de SIM en 48 h, IP en un departamento distinto al habitual, antigüedad de la cuenta.
- **Comportamiento:** monto/saldo, monto frente a la mediana y al p95 del cliente, ráfagas en 10 min, 1 h y 24 h, acumulado, destinos nuevos y distintos.
- **Toma de cuenta:** logins fallidos en 1 h y 24 h, minutos desde el registro de dispositivo, el cambio de clave y el de SIM, dispositivos en 7 días, dispositivo conocido, secuencia "dispositivo nuevo → cambio → salida".
- **Red de cuentas:** remitentes distintos del destino en 24 h y 7 d, víctimas nuevas del destino, antigüedad del destino, entradas y remitentes del origen, razón salida/entradas (mula).
- **Lista restrictiva dinámica:** destinos con fraude confirmado por un analista en `alertas.csv`, activos desde el momento de la revisión (sin futuro).
- **Excluidas (no discriminación):** departamento, rango de edad, departamento de la IP en bruto, saldo en bruto (equivale a ingresos), tipo de cliente.

### Paso C — Modelo (ML)
```powershell
python -m blindaje.train        # ~30 s
```
1. Entrenamiento may–jul. Isolation Forest aporta un puntaje de anomalía.
2. XGBoost: número de árboles elegido con julio y reentrenado con may–jul.
3. Agosto: calibración isotónica y umbrales. RETENER = máximo fraude detectado con precisión ≥ 55 %; DESAFIAR = la franja siguiente hasta que las **legítimas desafiadas, por el modelo o por una regla, lleguen al 3 % de las legítimas** (`--target-precision`, `--challenge-budget`). Es la misma medida de la puerta de calidad en sep–oct, así que agosto la cumple por construcción y sep–oct queda con margen (D2-12).
6. **El modelo oficial se entrena en Docker**, la plataforma de referencia: `docker compose --profile app run --rm preparar python -m blindaje.preparar --forzar`, que escribe en `./models` también en Windows. Windows y Linux no dan el mismo modelo bit a bit (punto flotante de cada plataforma). Entrenar en Windows sirve para desarrollar, pero no da las cifras oficiales. `metadata.json["plataforma"]` y `/v1/salud` (`modelo_entrenado_en`) dicen dónde se entrenó.
4. Septiembre–octubre (nunca visto): comparación con el motor actual en la misma ventana → `models/report.json`, que incluye la puerta de calidad, el detalle por modalidad, la fricción, la auditoría de equidad y la proyección a la prevalencia real.
5. Agosto puntuado → `models/simulacion_agosto.pkl`, que usa la administración para simular cambios de reglas y umbrales (Paso H). Solo lo escribe este paso: si `models/` viene de otro equipo o es anterior a la rama `admin`, hay que reentrenar.

### Paso D — Reglas duras (Seguridad + Cumplimiento)
`blindaje/rules.py` ≡ `policies/blindaje.rego` (mismo contrato). Aplican siempre; gana la decisión más estricta.
- `rechazar`: destino de otra entidad o comercio reportado por fraude confirmado.
- `desafiar`: cuenta Yuma reportada (también recibe pagos legítimos), dispositivo y destino nuevos, cambio de clave y destino nuevo, varios logins fallidos, y red de mulas (`RED_MULA`: salida a un destino nuevo que en 24 h recibió de varios clientes que le enviaban por primera vez).
- `retener`: cambio de SIM reciente + dispositivo nuevo + monto alto (posible SIM swap).

Los umbrales viven en `policies/data.json` (confidencial, en `.gitignore`). Para presentar se usa `config/opa-data.example.json`.
Hallazgo de validación: donde el modelo no marca, las reglas no encuentran fraude adicional. Quedan como red de seguridad ante modalidades nuevas o una falla del modelo. `train.py` guarda la precisión de cada regla en agosto (`precision_reglas_validacion` en `report.json`); la consola la usa para ordenar la cola. Una prueba de integración compara Python y OPA con 400 entradas aleatorias.

### Paso E — API de decisión (Backend)
Run and Debug → **4. API de decisión**, o:
```powershell
python -m blindaje.warm_state                 # estado hasta 2026-09-01 → data/state_snapshot.pkl
$env:BLINDAJE_MODO_PRUEBAS="1"                # solo para repetir corridas del sandbox (habilita /v1/estado/recargar)
uvicorn blindaje.api:app --host 127.0.0.1 --port 8000
```
Antes, una vez: `BLINDAJE_API_KEY` en `.env` (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). Es la
credencial del orquestador en `X-API-Key`; el puente, `probar_casos.py`, la carga y `requests.http` la leen de ahí.
Sin ella `/v1/score`, `/v1/eventos` y `/v1/lista` responden 503.
- Docs: http://127.0.0.1:8000/docs · Ejemplos: `requests.http` (extensión REST Client).
- Respuesta: `decision`, `nivel_modelo` (lo que decidía el modelo solo), `puntaje`, `razones` (hasta 3, en español), `reglas_activadas`, `mensaje_cliente`, `version_modelo`, `version_reglas`, `reglas_ok`, `latencia_ms`, `repetida` y `degradada`.
- Cada decisión queda en la bitácora (`data/blindaje.db`) con `nivel_modelo`, variables, contribuciones SHAP y versiones, escrita en segundo plano. Una bitácora anterior se migra sola al arrancar.
- `POST /v1/estado/recargar` solo existe con `BLINDAJE_MODO_PRUEBAS=1` (la configuración "4. API" de VS Code ya la trae); sin la bandera responde 404.
- La API **nunca bloquea cuentas**.

**Contrato de falla para el orquestador (D2-11).** Ninguna respuesta autoriza en silencio:

| Respuesta de `/v1/score` | Qué significa | Qué hace el orquestador |
|---|---|---|
| 200 | Decisión del motor | La aplica |
| 200 con `degradada: true` | El estado, el modelo o las reglas fallaron; decidió `blindaje/degradacion.py` con los campos de la operación (`version_reglas: degradacion-1`, `nivel_modelo: sin_modelo`) | La aplica igual. Retener y desafiar se cumplen como siempre. No escribe estado: un reintento posterior con el mismo id califica de verdad |
| 200 con `repetida: true` | Ese id ya se calificó | Aplica la decisión guardada |
| 401 / 503 por credencial | `X-API-Key` falta o no coincide, o la API no tiene `BLINDAJE_API_KEY` | Error de configuración: **desafiar** y alertar |
| 409 | El mismo id llegó con otro contenido, o la misma operación se está calificando en paralelo | Otro contenido: **retener** y revisar (posible manipulación). En paralelo: reintentar en unos milisegundos, que devuelve la decisión guardada |
| 422 | Esquema inválido o fecha futura | Corregir la operación; no se autoriza |
| Tiempo agotado (> 300 ms), 5xx o sin conexión | La API no respondió | **Desafiar** y reintentar con el mismo `id_transaccion` (idempotente) |

`/v1/eventos` responde 503 si el estado falla: se reintenta con los mismos `id_evento` (los aplicados no se repiten).
La política de degradación, medida solo en agosto y sin estado, detecta 85,6 % del fraude (93,8 % del monto) con
41,6 % de falsos positivos y desafía al 11 % de las legítimas mientras dura la falla; el monto alto es
`BLINDAJE_DEGRADACION_MONTO`. Alertas en Prometheus (`infra/prometheus-alertas.yml`, http://127.0.0.1:9090/alerts):
decisiones degradadas, bitácora con filas perdidas (`blindaje_bitacora_descartadas`), eventos fallidos, reglas en
respaldo o sin evaluar, y p99 > 300 ms.

### Paso F — Sandbox oficial (todo el equipo)
```powershell
python Caso_de_estudio_Yuma_Pay\04_Sandbox_API\mock_api.py      # :8080
python -m blindaje.bridge --mostrar                             # sep–oct, ~30 min
```
El puente reinicia el sandbox y recarga el estado de la API. Descarta sin decidir lo anterior al 1 de septiembre, envía los eventos de sesión y la lista restrictiva en orden de tiempo, califica cada operación y publica la decisión. El resultado queda en `models/sandbox_metrics.json`. Para una demo corta: `--limite 500`, que escribe en `models/sandbox_metrics_demo.json` y no pisa la evaluación oficial (`--salida` elige otro archivo). La API debe estar en modo pruebas; si no, el puente se detiene con un aviso.

### Paso G — Interfaz de analistas (Producto/UX)
```powershell
cd web; npm ci; npm run build     # una vez; FastAPI la sirve en http://127.0.0.1:8000/app
npm run dev                       # desarrollo con recarga: http://127.0.0.1:5173/app (las llamadas /v1 van a la API)
```
Web en React + Vite + Tailwind (tema Wayfind de Hallmark, Chivo Mono, claro y oscuro) sobre los endpoints `/v1/analista/*` (`blindaje/api_analistas.py`, consultas en `blindaje/bitacora.py`, lógica de la cola en `blindaje/cola.py`):
- **Inicio:** casos pendientes y monto en riesgo, los 5 más urgentes, el **embudo de decisiones** (operaciones → aprobadas → desafiadas → detenidas → revisadas, frente a las alertas del motor actual), detenidas y latencia p99 por día y por qué se detienen los casos (la comparación oficial frente al motor actual está en Administración → Modelo).
- **Cola de revisión:** tarjetas de conteo que filtran (todos, retenidas, rechazadas), filtros por texto, tipo, origen y monto (guardados en la URL), orden por riesgo × monto.
- **Detalle del caso:** decisión final, lo que decía el modelo, probabilidad y quién la detuvo; razones, reglas con su precisión en validación, contribuciones SHAP con el valor de cada variable y todas las variables por grupo. El panel de decisión libera, confirma fraude (el destino entra a la lista restrictiva solo si es una cuenta o un comercio) o bloquea la cuenta con la confirmación del analista.
- **Revisados** y **Guía del analista** (decisiones, orígenes, prioridad, reglas sin umbrales y variables).
- Ayuda en línea (`?`) junto a cada concepto. Mientras se conecta Supabase (deuda crítica D2-01) el analista se identifica con su usuario en la franja bajo la barra superior (cabecera `X-Analista`).

### Paso H — Interfaz del administrador (Seguridad + Producto/UX)
En http://127.0.0.1:8000/app/admin (enlace «Administración» en la franja), mismo diseño, endpoints `/v1/admin/*`. El administrador gobierna el motor y supervisa; no revisa casos.
- **Resumen:** lo que espera su aprobación, el modo campaña activo y las campañas por revisar, versiones del motor y últimos cambios.
- **Reglas y umbrales:** umbrales del modelo, parámetros de cada regla, encender y apagar reglas; **simular en agosto** frente a la versión activa y proponer. Lo aprueba **otro** administrador. Si todo endurece, puede activarse como **modo campaña** (≤ 24 h, vuelve solo). Historial de versiones.
- **Lista restrictiva:** quién agregó cada destino y por qué (caso, API, administración), vencimiento opcional; quitar pide doble aprobación. Recargar el estado (`POST /v1/estado/recargar`, lo hace el puente) deja en el motor solo lo del snapshot, a propósito para medir sep–oct limpio; la pantalla lo avisa y «Volver a aplicar el registro» devuelve lo vigente.
- **Equipo:** carga y espera por analista, pendientes por antigüedad y hora, asignación de casos («Solo asignados a mí» en la cola) y bloqueos de cuenta devueltos a revisión.
- **Modelo y Operación:** puerta de calidad, sep–oct frente al motor actual, equidad por grupo; latencia, pico por segundo y adaptadores.
- **Cumplimiento:** búsqueda en toda la bitácora, expediente imprimible (sin umbrales), hábeas data (reporte y registro; la supresión no borra) y auditoría.
- **Cuentas:** maqueta hasta cerrar D2-01 (D2-02).

Para la simulación: `python -m blindaje.train` una vez (escribe `models/simulacion_agosto.pkl`). Sin ese archivo la pantalla muestra los cambios pero no las métricas, con la nota «Sin simulación: falta models/simulacion_agosto.pkl»; `GET /v1/admin/config` lo dice en `simulacion_disponible`.

### Paso I — Simulador del cliente (Producto/UX)
```powershell
$env:BLINDAJE_DEMO="1"; uvicorn blindaje.api:app --host 127.0.0.1 --port 8000   # sin la bandera /v1/demo/* responde 404
```
En http://127.0.0.1:8000/app/cliente (enlace «Simulador del cliente» en la franja del analista): la app de Yuma Pay dentro de
un celular y, al lado, el panel de la demo. Cada envío pasa por `POST /v1/demo/calificar` (la misma calificación que
`/v1/score`; el navegador no guarda la credencial) con id `SIM-*`; lo retenido o rechazado
entra a la cola del analista con la marca «Simulador» (a diferencia de `DEMO-*` y `PRUEBA-*`, que se ocultan).
- **Cliente:** clientes sintéticos del reto con su historia hasta el 1 sep (saldo, celular habitual, destinos frecuentes);
  sin departamento, edad ni tipo de cliente. Mulas confirmadas excluidas.
- **Convencional:** el cliente opera y el panel prende señales de la sesión (SIM 48 h, dispositivo nuevo, clave 24 h, IP en
  otro departamento, madrugada). Cada señal siembra el evento que la explica.
- **Sospechosa:** un patrón (SIM swap, clave y destino nuevo, dispositivo y destino nuevos, intentos fallidos, red mula,
  destino reportado, monto atípico o «Sorpréndeme») genera una operación al azar con un cliente nuevo, usa los umbrales
  vivos (respeta reglas apagadas por la administración, sin mostrarlos) y siembra sus antecedentes directo en el estado,
  sin bitácora. El panel muestra lo esperado frente a lo que decidió el escudo.
- **Desafiar:** el celular pide la huella (simulada); «No fui yo» cancela. El cliente nunca ve razones ni puntaje.
- **Reiniciar demo:** vuelve el estado al snapshot del 1 sep y borra los movimientos del celular; la bitácora se conserva.

---

## 4. Infraestructura opcional (Docker)

```powershell
docker compose up -d
docker compose run --rm opa test /policies -v    # PASS 9/9  (en Git Bash: anteponer MSYS_NO_PATHCONV=1)
```

**La aplicación en contenedores** (perfiles). Solo piden `Caso_de_estudio_Yuma_Pay/` y `.env` con `BLINDAJE_API_KEY`: el servicio `preparar` (`python -m blindaje.preparar`) copia los umbrales de ejemplo si falta `policies/data.json`, entrena si el modelo falta o no coincide con `features.py` y calcula el estado si falta, y la API arranca cuando termina. Lo que entrena el contenedor es el modelo oficial (Paso C, punto 6); con los umbrales de ejemplo las métricas no son las oficiales. Los datos del caso, el modelo y el estado se montan desde el equipo y nunca entran a la imagen; se montan carpetas, no archivos sueltos:

```powershell
docker compose --profile app up -d --build                                    # API :8000 con la web en /app
$env:BLINDAJE_MODO_PRUEBAS="1"; docker compose --profile app --profile evaluacion up   # + sandbox y puente
docker compose --profile app --profile carga run --rm locust                  # Locust en Linux
```
Si la API local ya ocupa :8000, usar `$env:BLINDAJE_API_PORT="8010"`.

| Servicio | Puerto | Se activa con |
|---|---|---|
| Valkey | 127.0.0.1:6379 | `BLINDAJE_STATE=valkey` y luego `python -m blindaje.warm_state` |
| OPA | 127.0.0.1:8181 | `BLINDAJE_RULES=opa` (si no responde en 50 ms decide el modelo y sale `reglas_ok=false`) |
| PostgreSQL | 127.0.0.1:15432 (blindaje/blindaje) | `BLINDAJE_AUDIT=postgres` (15432 porque 5432/5433 suelen estar ocupados) |
| Kafka | 127.0.0.1:29092 | `python -m blindaje.stream` + `python -m blindaje.bridge --kafka` (requiere Valkey) |
| Prometheus | http://127.0.0.1:9090 | lee `/metrics` de cada API con la etiqueta `instancia`: `local` (:8000), `local-stack-completo` (:8001) y `contenedor` |
| Grafana | http://127.0.0.1:3000 (admin/admin) | carpeta **BLINDAJE PSA** → tablero **Operación**; el selector **API** filtra por instancia |
| Adminer (UI de PostgreSQL) | http://127.0.0.1:8088 | Sistema **PostgreSQL**, servidor `postgres`, usuario/clave/base `blindaje` |
| Redis Insight (UI de Valkey) | http://127.0.0.1:5540 | `redisinsight-init` registra la conexión a `valkey:6379` al levantar el compose |
| Kafka UI | http://127.0.0.1:8089 | Clúster `blindaje` precargado: tópicos `session-events` y `lista-restrictiva` |

> Valkey (6379), PostgreSQL (15432) y Kafka (29092) no son páginas web: el navegador muestra error aunque estén arriba. Para verlos se usan las tres interfaces de arriba o `python probar_casos.py --infra`.

### Prueba de carga (DevOps)
```powershell
python -m loadtest.carga_abierta --tps 150 --segundos 60          # evidencia en Windows
locust -f loadtest\locustfile.py --host http://127.0.0.1:8000 --headless -u 150 -r 50 -t 60s   # Linux/Docker
```
**Listo cuando:** 150 TPS, 0 fallas y p99 < 300 ms. Captura de Grafana durante la prueba = evidencia para el jurado. La carga también modifica el estado vivo: después llamar a `POST /v1/estado/recargar` antes de volver a correr el puente. Conviene levantar la API con `BLINDAJE_SQLITE=data/carga.db` para no llenar la cola de la consola con operaciones de prueba.

---

## 5. Resultados (septiembre–octubre, nunca vistos por el modelo)

Modelo oficial entrenado en Docker (Paso C, punto 6), con el presupuesto de desafíos sobre las legítimas (D2-12). Medido por el **sandbox oficial** (`models/sandbox_metrics.json`, 41.575 operaciones decididas una a una por HTTP, API en Windows cargando el modelo de Docker). El reporte offline (`models/report.json`, generado en el contenedor) da exactamente las mismas decisiones: 39.504 aprobar, 1.153 desafiar, 770 retener y 148 rechazar.

| Indicador (sep–oct) | Motor actual | BLINDAJE PSA |
|---|---|---|
| Falsos positivos | 91,7 % | **46,8 %** (meta < 60 %) |
| Fraude detectado | 56,5 % | **99,8 %** (493 de 494) |
| Monto de fraude protegido | 80,1 % alertado (71,5 % sin contar la segunda salida de las mulas) | **99,98 %** |
| Momento de la decisión | hasta 15 min **después** de autorizar | **antes** de autorizar |
| Alertas para analistas | 3.352 | **918** (−73 %) |
| Operaciones sin fricción | — | 95,0 % (2,79 % de las legítimas con desafío, presupuesto 3 %; 1,05 % retenidas) |
| Latencia en el sandbox | — | Docker (referencia): p50 5,1 ms · p99 11,9 ms (la API sola: p50 0,74 · p99 2,02). Windows: p50 14 ms · p99 33 ms |
| Por modalidad (detectado) | toma de cuenta 58,6 · SIM swap 86,0 · ingeniería social 12,7 · QR 30,0 · mula 86,1 | 100 · 100 · 98,7 · 100 · 100 |

**Carga** (`python -m loadtest.carga_abierta --tps 150 --segundos 60`, un solo proceso, estado en memoria): 150,0 TPS sostenidos, 0 fallas, p50 3 ms, p99 39 ms, ninguna sobre 300 ms. Al doble del pico (≈286 TPS): 0 fallas y p99 de 282 ms. En lazo cerrado la API rinde ~550 operaciones/s.
> En Windows, Locust (gevent) y los clientes asyncio con cientos de conexiones se saturan antes que la API y miden su propia cola. Por eso la evidencia local se toma con `carga_abierta.py`. En Linux, Locust corre en un contenedor contra la API del perfil `app`: `docker compose --profile app --profile carga run --rm locust` (resultados en `data/locust_linux_*.csv`).

**Lectura honesta para el jurado:**
- Los datos del caso son sintéticos y sus modalidades son muy separables. El PR-AUC de validación es 0,98, así que con datos reales los números serán más bajos.
- La muestra trae 1,41 % de fraude frente a ~0,01 % real, y también está enriquecida en operaciones legítimas riesgosas. Escalando frente al motor actual se proyectan **~1.095 alertas al día frente a 4.000**. La tasa cruda de legítimas retenidas no se puede extrapolar a producción; el piloto en sombra (Fase 2) recalibra los umbrales.
- Equidad: ningún rango de edad queda marcado. **Cauca** queda marcado (19 legítimas retenidas frente a ~8,5 esperadas, p < 0,01), por cuentas más nuevas y montos más altos, no por variables de región. Queda en vigilancia (`deudas.md`).
- Las reglas duras no agregan detección sobre el modelo en validación. Se mantienen como red de seguridad y como control auditable.

---

## 6. Reparto del equipo

| Rol | Responsable de | Archivos |
|---|---|---|
| Backend / integración | API, puente al sandbox, Kafka | `blindaje/api.py`, `engine.py`, `bridge.py`, `stream.py` |
| Ingeniería de datos | Lectura del caso, variables, estado | `blindaje/datos.py`, `features.py`, `state.py`, `replay.py` |
| Ciencia de datos / ML | Modelo, umbrales, reporte | `blindaje/train.py`, `model.py`, `baseline.py` |
| Seguridad + Cumplimiento | Reglas, equidad, confidencialidad | `policies/`, `blindaje/rules.py`, `fairness.py`, `.gitignore` |
| DevOps | Docker, Grafana, Locust | `docker-compose.yml`, `infra/`, `loadtest/` |
| Producto / UX | Interfaz de analistas, mensajes al cliente, pitch | `web/`, `blindaje/api_analistas.py`, `blindaje/reasons.py` |

---

## 7. Guion de la demo (5 minutos)

Antes de empezar, en el equipo de la demo: `python -m blindaje.train` (~20 s, determinista; deja el modelo, los umbrales y `models/simulacion_agosto.pkl`) y luego `python -m blindaje.warm_state`. Comprobar que existe `models/simulacion_agosto.pkl`; sin él, el paso 6 se queda sin métricas.

1. **El problema (30 s):** hoy el fraude se detecta hasta 15 minutos después y el dinero sale en segundos. En sep–oct el motor actual tiene 91,7 % de falsos positivos y alerta el 56,5 % del fraude.
2. **Una operación normal (30 s):** `/app/cliente` → pagar un servicio frecuente desde el celular → «Listo, enviado» en milisegundos, sin fricción (o `requests.http`).
3. **Una toma de cuenta (1 min):** en el simulador, «Sospechosa» → SIM swap → Enviar: el celular dice «Detuvimos tu operación» y el panel muestra RETENER con la regla y las razones; «Ver en la cola del analista» lleva al caso (o `bridge --mostrar --limite 500`).
4. **El analista (1 min):** http://127.0.0.1:8000/app → «Revisar el más urgente» → por qué se detuvo (reglas y SHAP con valores) → fraude confirmado → el destino entra a la lista restrictiva y aparece el siguiente caso.
5. **Escala (1 min):** Grafana durante Locust: 150 TPS y p99 < 300 ms.
6. **La administración (1 min, opcional):** `/app/admin/reglas` → bajar «Retener desde» → simular en agosto (más fraude detenido, más alertas) → proponer como ana → aprobar como luis → `/v1/salud` muestra la versión nueva.
7. **Resultados y roadmap (1 min):** tabla de la sección 5, auditoría de equidad, `deudas.md` y fases 2 a 5.

---

## 8. Reglas del equipo

- Nunca se suben a Git `data/`, `models/` ni `policies/data.json`. Revisar `git status` antes de cada `push`.
- En la presentación no se muestran umbrales ni reglas reales: usar `config/*.example.json`.
- Solo los datos sintéticos del caso, dentro del entorno de la hackatón.
- La API nunca bloquea cuentas: el bloqueo definitivo es solo del analista.
- No se usa `Caso_de_estudio_Yuma_Pay/00_Organizadores/`.

---

## 9. Problemas comunes

| Síntoma | Solución |
|---|---|
| Cada llamada tarda ~2 s | Usar `127.0.0.1` en vez de `localhost` (Windows intenta IPv6 primero). |
| `/v1/score` → 503 «Falta configurar BLINDAJE_API_KEY» | Poner la clave en `.env` y reiniciar la API (falla cerrada, D2-10). |
| `/v1/score` → 401 | El cliente no manda `X-API-Key` o no coincide con la de la API. |
| `/v1/score` → 409 | El mismo `id_transaccion` llegó con otro contenido. Un reintento idéntico devuelve la decisión guardada (`repetida: true`). |
| `/v1/score` → 422 «adelante del reloj del servidor» | La fecha va en el futuro; revisar el reloj del orquestador (`BLINDAJE_MAX_ADELANTO_S`). |
| `FileNotFoundError: models/metadata.json` | Falta `python -m blindaje.train`. |
| Lista: «N destinos del registro no bloquean envíos» | Se recargó el estado (puente o `POST /v1/estado/recargar`). Botón «Volver a aplicar el registro» en `/app/admin/lista`. |
| Administración: «Sin simulación: falta models/simulacion_agosto.pkl» | `python -m blindaje.train` (el archivo solo sale de ahí). La simulación lo toma sin reiniciar; reiniciar la API igual, para que cargue el modelo reentrenado. |
| Métricas del sandbox infladas o estado raro | El puente reinicia el sandbox y recarga el estado; si la API usa Valkey, repetir `warm_state`. |
| `ports are not available ... 5432` | Hay un Postgres local; el compose usa 15432. |
| `opa test` no encuentra `/policies` en Git Bash | `MSYS_NO_PATHCONV=1 docker compose run --rm opa test /policies -v` |
| Decisiones con reglas `python-respaldo:…` | OPA apagado o lento con `BLINDAJE_RULES=opa`: las reglas corrieron en Python (métrica `blindaje_reglas_respaldo_total`). Levantar OPA. |
| `reglas_ok=false` | Ni OPA ni el respaldo en Python evaluaron las reglas; revisar `policies/data.json` y el registro de la API. |
| Modo campaña: «multiplica las alertas…» o «Sin la simulación de agosto…» | Tope de `BLINDAJE_CAMPANA_MAX_X` (2) medido en agosto. Proponer el cambio normal (lo aprueba otro administrador) o correr `python -m blindaje.train`. |
| `POST /v1/estado/recargar` → 404, o el puente dice "La API no está en modo pruebas" | Levantar la API con `BLINDAJE_MODO_PRUEBAS=1`. |
| Redis Insight sin la base de Valkey | `docker compose up redisinsight-init` la registra. |
| Consola vacía | La API debe haber decidido algo (correr el puente) y usar la misma bitácora. |

---

## 10. Después del MVP

Orden de trabajo (detalle y porqué en [`deudas.md`](deudas.md), «Prioridad después del MVP»):
1. Credencial de servicio e idempotencia en `/v1/score`, `/v1/eventos` y `/v1/lista` (D2-10).
2. Supabase JWT para analistas y administradores (D2-01, D2-03, D2-02).
3. Contrato de falla de `/v1/score` y Alertmanager (D2-11).
4. Passkeys FIDO2 para ejecutar `desafiar` (WebAuthn directo).
5. Gitleaks y TLS (deuda #8).
6. Red de cuentas con NetworkX en el caso del analista.
7. Evidently (deriva agosto frente a sep–oct). 8. MLflow, sin Airflow.

Las fases 2 a 5 del VSM (Flink, Kubernetes + KEDA, Apache AGE, OpenSearch, CAMARA, Chaos Mesh…) siguen como
arquitectura objetivo, no como orden de trabajo.
