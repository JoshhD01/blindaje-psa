# BLINDAJE PSA · Funcionalidades del MVP

Documento de apoyo para el pitch: qué hace cada parte, cuándo actúa, cómo detiene el fraude y qué tecnología se
encarga de cada cosa. Los números salen de la evaluación oficial con el sandbox del caso (septiembre–octubre, datos que
el modelo nunca vio). Los umbrales reales no aparecen aquí: son confidenciales.

---

## 1. En una frase

BLINDAJE PSA califica cada operación de Yuma Pay **antes de autorizarla**, en milisegundos, y responde `aprobar`,
`desafiar`, `retener` o `rechazar`, con un puntaje, las razones en español y el mensaje para el cliente.
**Nunca bloquea una cuenta**: eso solo lo decide un analista.

| Hoy (motor actual) | Con BLINDAJE PSA |
|---|---|
| Detecta hasta 15 min **después** de autorizar; el dinero ya salió | Decide **antes** de autorizar (p99 de 12 ms en el sandbox, todo en Docker) |
| 91,7 % de falsos positivos | **46,8 %** (meta < 60 %) |
| 56,5 % del fraude detectado | **99,8 %** (493 de 494) |
| 3.352 alertas para analistas | **918** (−73 %) |
| Sin explicación de la alerta | Razones por operación (reglas + SHAP) y bitácora auditable |

---

## 2. Recorrido de una operación

```
Cliente envía dinero en la app
        │
        ▼
POST /v1/score ──► ¿credencial de servicio? ¿ya llegó? ¿fecha válida?   (protección de la entrada)
        │
        ▼
Estado vivo del cliente y del destino (historial, dispositivos, sesiones, remitentes, lista restrictiva)
        │
        ▼
50 variables calculadas con el estado ANTERIOR a la operación
        │
        ├──► Isolation Forest (¿es rara?) ──► XGBoost (probabilidad de fraude) ──► nivel del modelo
        │
        └──► 6 reglas duras (OPA o Python) ──► acciones de las reglas
        │
        ▼
Gana la decisión más estricta  ──►  aprobar · desafiar · retener · rechazar
        │
        ▼
Razones (SHAP + reglas) + mensaje al cliente  ──►  respuesta al orquestador de pagos
        │
        ├──► el estado vivo se actualiza con este intento
        └──► la bitácora lo guarda en segundo plano  ──►  cola de analistas (si se detuvo)
```

**Cuándo actúa:** en cada operación, en el momento en que el cliente la envía y antes de que el dinero se mueva.
Los eventos de sesión (inicios de sesión, registro de dispositivo, cambio de clave, cambio de SIM) llegan por
`/v1/eventos` o por Kafka y actualizan el estado vivo antes de que llegue la operación siguiente.

---

## 3. Las cuatro decisiones: qué le pasa al cliente

| Decisión | Cuándo | Qué ve el cliente | Qué pasa con el dinero |
|---|---|---|---|
| **aprobar** | Operación coherente con su historial (95,0 % de las operaciones van sin fricción) | «Tu operación fue aprobada.» | Sale normal |
| **desafiar** | Riesgo moderado o una regla de toma de cuenta | «Confirma que eres tú con la biometría de la app…» | Sale solo si el cliente se autentica |
| **retener** | Riesgo alto o SIM swap | «Detuvimos tu operación para protegerte. Tu dinero sigue en tu cuenta…» | Queda retenido; un analista lo revisa en la cola |
| **rechazar** | Solo si el destino está en la lista restrictiva por fraude confirmado | «No pudimos enviar dinero a este destino porque fue reportado por fraude…» | No sale |

`desafiar` tiene un presupuesto: como mucho el 3 % de las operaciones legítimas, para no trasladar la fricción al
cliente. Cuenta las legítimas desafiadas por el modelo y por las reglas: en agosto, donde se fija el
umbral, es justo el 3 %, y en sep–oct fue el 2,79 %. Ninguna decisión bloquea la cuenta.

---

## 4. Funcionalidades

### 4.1 Calificación en tiempo real (API de decisión)
- **Qué hace:** recibe la operación con el esquema del sandbox y devuelve la decisión completa.
- **Cuándo actúa:** en cada operación, antes de autorizar.
- **Cómo detiene:** su respuesta es la que el orquestador de pagos aplica: el dinero no sale si la respuesta es
  `retener` o `rechazar`, ni si el `desafiar` no se supera.
- **Tecnología:** FastAPI + Uvicorn (Python 3.13), Pydantic para validar el esquema.
- **Dónde:** `blindaje/api.py`, `blindaje/engine.py`.
- **Medido:** 150 TPS sostenidos con 0 fallas y p99 de 39 ms. Al doble del pico (≈286 TPS), 0 fallas y p99 de 282 ms.

### 4.2 Protección de la entrada
- **Qué hace:** solo el orquestador puede escribir el estado vivo, y cada operación se aplica una sola vez.
- **Cuándo actúa:** antes de calificar.
- **Cómo detiene:**
  - sin credencial de servicio (`X-API-Key`) responde 401;
  - sin la credencial configurada, la API se cierra y responde 503 (falla cerrada);
  - la misma operación otra vez devuelve la decisión guardada sin tocar el historial;
  - el mismo id con otro contenido responde 409;
  - una fecha futura responde 422, porque borraría el historial de una cuenta mula.
- **Por qué importa:** un atacante que siembra eventos falsos podría volver «conocido» su dispositivo antes de
  robar.
- **Tecnología:** FastAPI (dependencias), `hmac.compare_digest`, huella SHA-256 del contenido.

### 4.3 Perfil vivo del cliente y del destino
- **Qué hace:** guarda, por cliente y por destino, lo que se necesita para comparar la operación con su historia:
  montos, frecuencia, dispositivos, sesiones fallidas, cambios de clave y de SIM, y quién le envía a cada destino.
- **Cuándo actúa:** se lee al calificar y se actualiza después de cada operación y de cada evento.
- **Tecnología:** en memoria por defecto (arranca de un snapshot hasta el 1 de septiembre). Opcional: **Valkey**, con
  escrituras atómicas (WATCH/MULTI) para varios procesos.
- **Dónde:** `blindaje/state.py`, `blindaje/warm_state.py`.

### 4.4 Variables (50 señales)
- **Qué hace:** convierte la operación y el perfil en 50 números que lee el modelo (más el puntaje de anomalía: 51 entradas). Hay cuatro grupos:
  - **Operación:** tipo, destino, monto, hora y madrugada.
  - **Comportamiento:** monto frente a su mediana y su percentil 95, monto frente al saldo, operaciones en 10 min,
    salidas en 1 h y 24 h, destinos nuevos.
  - **Secuencia de toma de cuenta:** ingresos fallidos, minutos desde el registro del dispositivo, desde el cambio de
    clave y desde el cambio de SIM, dispositivos en 7 días.
  - **Red de cuentas:** cuántos remitentes nuevos recibe el destino en 24 h y 7 días, víctimas nuevas, y cuánto sale
    frente a lo que entra (la mula que vacía).
- **Garantía:** el mismo código calcula las variables al entrenar y en línea, y solo usa información anterior a la
  operación (hay pruebas que lo verifican).
- **No discriminación:** no usa departamento, edad, región de la IP en bruto, saldo en bruto ni tipo de cliente.
- **Dónde:** `blindaje/features.py`.

### 4.5 Modelo de riesgo
- **Qué hace:** Isolation Forest mide qué tan rara es la operación y su puntaje entra como una variable más a
  XGBoost, que estima la probabilidad de fraude. Dos umbrales (calibrados en agosto) dan el nivel: aprobar, desafiar o
  retener.
- **Cuándo actúa:** en cada operación (~5 ms de CPU).
- **Entrenamiento honesto:** se entrena con mayo–julio, se calibra con agosto y se decide solo sobre sep–oct.
  Determinista, ~20 s.
- **Tecnología:** XGBoost, scikit-learn (Isolation Forest, calibración isotónica), pandas, numpy, joblib.
- **Dónde:** `blindaje/train.py`, `blindaje/model.py`.

### 4.6 Reglas duras
Red de seguridad auditable, escrita en dos lenguajes que deciden igual (hay una prueba que lo compara).

| Regla | Detecta | Decisión |
|---|---|---|
| `LISTA_RESTRICTIVA` | El destino fue reportado por fraude confirmado | rechazar (otra entidad o comercio) · desafiar (cuenta Yuma) |
| `SIM_RECIENTE` | Cambio de SIM reciente + salida desde un dispositivo nuevo (SIM swap) | retener |
| `DISPOSITIVO_Y_DESTINO_NUEVOS` | Dispositivo recién registrado enviando a un destino nuevo | desafiar |
| `CLAVE_Y_DESTINO_NUEVO` | Cambio de clave reciente + envío a un destino nuevo | desafiar |
| `INTENTOS_FALLIDOS` | Varios ingresos fallidos en la última hora | desafiar |
| `RED_MULA` | El destino recibe en 24 h de varios clientes que le envían por primera vez | desafiar |

- **Cuándo actúa:** en cada operación, junto con el modelo.
- **Tecnología:** **OPA / Rego** (opcional, con pruebas en Rego) y las mismas reglas en Python. Si OPA no responde en
  50 ms, deciden las reglas en Python y la decisión lo indica (`python-respaldo`).
- **Dónde:** `policies/blindaje.rego`, `blindaje/rules.py`.

### 4.7 Combinación
- **Qué hace:** entre el nivel del modelo y las acciones de las reglas, gana la más estricta
  (aprobar < desafiar < retener < rechazar). El código tiene una garantía explícita de que nunca sale «bloquear cuenta».
- **Dónde:** `blindaje/decision.py`.

### 4.8 Explicación de cada decisión
- **Qué hace:** cuando la operación no se aprueba, calcula qué variables empujaron el riesgo (SHAP nativo de XGBoost),
  las traduce a frases en español con sus valores y les suma el texto de cada regla activada. Además elige el mensaje
  para el cliente.
- **Para quién:** el cliente recibe el mensaje; el analista, las razones; el auditor, la bitácora.
- **Dónde:** `blindaje/reasons.py`, `blindaje/variables.py`.

### 4.9 Bitácora
- **Qué hace:** guarda cada decisión con sus versiones de modelo y reglas, razones, latencia y contribuciones SHAP.
  Las contribuciones de las aprobadas se calculan en lote, fuera del camino crítico.
- **Cuándo actúa:** en segundo plano, después de responder.
- **Tecnología:** SQLite por defecto; **PostgreSQL** opcional.
- **Dónde:** `blindaje/audit.py`, `infra/postgres/init.sql`.

### 4.10 Lista restrictiva
- **Qué hace:** cuando un analista confirma un fraude, el destino entra a la lista y las siguientes operaciones hacia
  él se rechazan (o se desafían, si es una cuenta Yuma).
- **Cómo se protege:**
  - solo entran cuentas y comercios; nunca un cajero o un corresponsal, que bloquearía a todos los clientes de ese
    punto;
  - cada entrada queda registrada y puede vencer;
  - quitar un destino exige doble aprobación;
  - si el estado se recarga, la administración puede reaplicar la lista.
- **Dónde:** `blindaje/lista.py`, `/v1/lista`, `/v1/admin/lista`.

### 4.11 Interfaz de analistas (`/app`)
- **Qué hace:**
  - **Cola** de operaciones detenidas, ordenada por *monto en riesgo* (la probabilidad, o la precisión de la regla
    activada, por el monto).
  - **Caso** con la operación, el origen de la detención (modelo, reglas, o modelo y reglas), las razones y el gráfico
    SHAP.
  - **Revisión:** el analista marca «legítima» o «fraude confirmado».
  - **Bloqueo de cuenta:** solo con fraude confirmado más la confirmación del analista.
  - **Revisados** y una **guía** de reglas y variables.
- **Cuándo actúa:** cuando el motor retiene o rechaza. El analista decide lo que el motor no puede decidir solo.
- **Separación de funciones:** un administrador no puede revisar casos (403). Si un bloqueo se devuelve, lo resuelve
  un analista distinto al que bloqueó.
- **Tecnología:** React 19 + Vite + Tailwind 4, TanStack Query, React Router, gráficas SVG propias, tema Wayfind
  (Hallmark).
- **Dónde:** `web/src/pages/`, `blindaje/api_analistas.py`, `blindaje/cola.py`.

### 4.12 Interfaz del administrador (`/app/admin`)
Supervisa y gobierna el motor, no revisa casos.

| Pantalla | Qué hace |
|---|---|
| **Resumen** | Cambios que esperan aprobación, campañas por revisar, últimos cambios |
| **Reglas** | Propone cambios de reglas y umbrales, los **simula en agosto** (nunca en sep–oct) y otro administrador los aprueba. La versión activa se aplica en caliente al motor y a OPA |
| **Modo campaña** | Endurece por ≤ 24 h ante un ataque en curso y vuelve solo. No puede más que duplicar las alertas ni los desafíos de agosto |
| **Lista** | Registro de la lista restrictiva, vencimientos, quitar con doble aprobación y reaplicar |
| **Equipo** | Asigna casos, ve las cuentas bloqueadas y devuelve bloqueos a revisión |
| **Modelo** | Puerta de calidad, comparación con el motor actual, detección por modalidad y equidad |
| **Operación** | Decisiones y latencia p99 por hora, estado de los adaptadores |
| **Expediente** | Todo sobre una operación: la operación, la decisión, SHAP y la revisión |
| **Hábeas data** | Reporte para el titular (Ley 1581): qué operaciones suyas calificó el motor y qué pasó |
| **Cumplimiento** | Registro y atención de solicitudes |
| **Cuentas** | Maqueta: roles y suspensión de cuentas. Ya existe en Supabase, falta conectarla (D2-01) |

Toda acción queda en `auditoria_admin`. Dónde: `blindaje/api_admin.py`, `blindaje/configuracion.py`,
`blindaje/simulacion.py`, `blindaje/administracion.py`.

### 4.13 Simulador del cliente (`/app/cliente`, solo en la demo)
- **Qué hace:** muestra la app de Yuma Pay en un celular. Se elige un cliente real del caso y se ejecuta una
  operación normal o una modalidad de fraude:
  - SIM swap;
  - tres variantes de toma de cuenta;
  - cuenta mula;
  - destino reportado;
  - monto atípico.
- **Cómo actúa:** siembra los antecedentes (el cambio de SIM, los ingresos fallidos…) y envía la operación a la misma
  calificación que `/v1/score`. El celular muestra el mensaje real y la operación aparece en la cola del analista.
- **Seguridad:** solo existe con `BLINDAJE_DEMO=1` y solo acepta ids `SIM-*`.
- **Dónde:** `web/src/pages/cliente/`, `web/src/components/cliente/`, `blindaje/api_demo.py`,
  `blindaje/simulador.py`.

### 4.14 Vigilancia
- **Qué hace:** expone la latencia, las decisiones por tipo, las reglas que fallaron o corrieron en respaldo, los
  eventos aplicados y las operaciones repetidas. Seis alertas: decisiones degradadas, bitácora con filas perdidas,
  eventos no aplicados, reglas sin evaluar o en respaldo, y p99 > 300 ms.
- **Tecnología:** Prometheus (`/metrics`, reglas de alerta en http://127.0.0.1:9090/alerts) y **Grafana**, con el
  tablero «Operación» por instancia.
- **Dónde:** `infra/prometheus.yml`, `infra/prometheus-alertas.yml`, `infra/grafana/`.

### 4.15 Si el motor falla: decisión de degradación
- **Qué hace:** si se cae el estado vivo (Valkey), el modelo o las reglas, `/v1/score` no responde un error sin
  instrucción: responde 200 con `degradada: true` y una decisión hecha solo con los campos de la operación. Retiene
  las combinaciones fuertes (destino nuevo con cambio de SIM, de clave o dispositivo nuevo), desafía las señales
  sueltas o los montos altos, y aprueba el resto. No escribe el estado; la decisión queda en la bitácora y las
  detenidas llegan a la cola.
- **Cuánto protege:** medida solo en agosto y sin historial, detecta 85,6 % del fraude (93,8 % del monto) con 41,6 %
  de falsos positivos. Es mejor que el motor actual, mientras dura la falla.
- **Contrato:** qué hace el orquestador con cada respuesta (200, degradada, 401/503, 409, 422, tiempo agotado) en
  `PLAN.md`, Paso E. Nunca se autoriza en silencio.
- **Dónde:** `blindaje/degradacion.py`, `blindaje/engine.py`.

### 4.15 Evidencia para el jurado
| Qué | Cómo | Resultado |
|---|---|---|
| Línea base del motor actual | `linea_base.py` del caso | 91,7 % FP, 56,5 % detectado (sep–oct) |
| Evaluación oficial | `blindaje/bridge.py` envía al sandbox las 41.575 operaciones de sep–oct, una a una por HTTP | `models/sandbox_metrics.json` |
| Carga | `loadtest/carga_abierta.py` (Windows) y Locust (Linux/Docker) | 150 TPS, p99 39 ms |
| Punta a punta | `probar_casos.py`: 16 casos + contrato HTTP + servicios Docker | «TODO OK» |
| Equidad | `blindaje/fairness.py` | por edad y región (ver sección 7) |

---

## 5. Cómo detiene cada modalidad de fraude

| Modalidad | Señales que la delatan | Quién la detiene | Decisión típica | Detectado sep–oct (actual → BLINDAJE) |
|---|---|---|---|---|
| **Toma de cuenta** | Ingresos fallidos, dispositivo recién registrado, cambio de clave, destino nuevo, secuencia de toma de cuenta | Reglas `INTENTOS_FALLIDOS`, `DISPOSITIVO_Y_DESTINO_NUEVOS`, `CLAVE_Y_DESTINO_NUEVO` + modelo | desafiar / retener | 58,6 % → **100 %** |
| **SIM swap** | Cambio de SIM reciente + dispositivo nuevo + salida de dinero | Regla `SIM_RECIENTE` + modelo | retener | 86,0 % → **100 %** |
| **Ingeniería social** | El propio cliente envía: monto atípico frente a su mediana y saldo, destino nuevo, hora | Modelo (no hay regla: la sesión es legítima) | retener | 12,7 % → **98,7 %** |
| **QR fraudulento** | Pago QR a un comercio nuevo o reportado, monto fuera de patrón | Modelo + `LISTA_RESTRICTIVA` | retener / rechazar | 30,0 % → **100 %** |
| **Cuenta mula** | El destino recibe de muchos remitentes nuevos y vacía lo que entra | Regla `RED_MULA` + variables de red de cuentas | desafiar / retener | 86,1 % → **100 %** |

Cuando un analista confirma el fraude, el destino entra a la lista restrictiva y **las víctimas siguientes ya no
pueden enviarle**.

---

## 6. Tecnologías: qué se encarga de qué

### Activas en el MVP (corren sin Docker)
| Tecnología | Se encarga de |
|---|---|
| Python 3.13 | Todo el motor |
| FastAPI + Uvicorn + Pydantic | API de decisión, interfaces de analistas, administración y demo; validación del esquema |
| pandas + numpy | Lectura del caso, variables, entrenamiento |
| XGBoost | Probabilidad de fraude y contribuciones SHAP |
| scikit-learn | Isolation Forest (anomalía) y calibración isotónica |
| joblib | Guardar y cargar el modelo |
| SQLite | Bitácora, etiquetas, versiones de configuración, lista y auditoría de la administración |
| prometheus_client | Métricas en `/metrics` |
| httpx | Puente al sandbox oficial y pruebas de punta a punta |
| React 19 + Vite + TypeScript + Tailwind 4 | Web de analistas, administrador y simulador |
| TanStack Query + React Router | Datos y rutas de la web |
| Hallmark (tema Wayfind, Chivo Mono) | Sistema de diseño y revisión visual de la web |
| pytest + vitest + ruff | Pruebas (Python y web) y lint |
| GitHub Actions | CI: lint, pruebas con cobertura, compilación de la web y pruebas de las reglas Rego |

### Docker: transportable y plataforma de referencia
Un clon con el paquete del caso y `.env` corre entero con `docker compose --profile app up -d --build`: el servicio
`preparar` entrena el modelo y calcula el estado si faltan, y la API arranca después. **El modelo oficial se entrena
en la imagen Docker** (Python 3.13.7 y librerías con versión fija). Windows y Linux no entrenan el mismo modelo bit a
bit, así que las cifras oficiales salen de un solo lugar, y la API en Windows carga ese mismo modelo.

### Opcionales (Docker Compose, se activan con una variable)
| Tecnología | Se encarga de | Se activa con |
|---|---|---|
| **Valkey** | Estado vivo compartido entre procesos (escrituras atómicas) | `BLINDAJE_STATE=valkey` |
| **OPA / Rego** | Reglas duras como política auditable, con respaldo en Python | `BLINDAJE_RULES=opa` |
| **PostgreSQL** | Bitácora y administración en producción | `BLINDAJE_AUDIT=postgres` |
| **Apache Kafka** | Eventos de sesión y lista restrictiva como flujo (`session-events`, `lista-restrictiva`) | `python -m blindaje.stream` |
| **Prometheus + Grafana** | Tablero de latencia, TPS y decisiones | `docker compose up -d` |
| **Locust** | Prueba de carga en Linux | perfil `carga` |
| Adminer · Redis Insight · Kafka UI | Ver Postgres, Valkey y Kafka en el navegador | `docker compose up -d` |

### Preparadas, sin conectar
| Tecnología | Estado |
|---|---|
| **Supabase** (ingreso con código por correo, roles `usuario` / `analista` / `administrador`) | Migración y 9 pruebas listas en `supabase/`; falta conectarla a la web y a la API (D2-01). Hoy la identidad viaja en una cabecera |

### Siguientes después del MVP (en orden)
Login con Supabase JWT → alertas con Alertmanager → passkeys FIDO2 para ejecutar el `desafiar` → cifrado y secretos
(Gitleaks, TLS) → red de cuentas con NetworkX en el caso del analista → Evidently (deriva) → MLflow. El detalle y el
porqué están en `deudas.md` § «Prioridad después del MVP».

---

## 7. Lectura honesta (para las preguntas del jurado)

- **Datos sintéticos:** las modalidades del caso son muy separables (PR-AUC de validación 0,98). Con datos reales los
  números bajarán; el piloto en sombra recalibra los umbrales.
- **Fraude enriquecido:** la muestra trae 1,41 % de fraude frente a ~0,01 % real. Escalado frente al motor actual,
  se proyectan ~1.095 alertas al día frente a 4.000.
- **`desafiar` simulado:** el sandbox cuenta el `desafiar` como detectado. En el simulador se ve la biometría, pero
  su resultado todavía no vuelve a la API (passkeys, paso 3 del orden de arriba).
- **Equidad:** ningún rango de edad queda marcado. Cauca sí (19 legítimas retenidas frente a ~8,5 esperadas), por
  cuentas más nuevas y montos más altos, no por variables de región, que el modelo no usa. Queda en vigilancia.
- **Reglas:** en validación no suman detección sobre el modelo. Se mantienen como red de seguridad y control
  auditable.
- **Login:** las interfaces todavía no exigen sesión (D2-01). La API de decisión sí exige credencial de servicio.

---

## 8. Guion corto de la demo

1. **Operación normal:** en `/app/cliente`, pagar un servicio frecuente → «Listo, enviado» en milisegundos.
2. **SIM swap:** elegir «Sospechosa» → SIM swap → el celular dice «Detuvimos tu operación» y el panel muestra
   RETENER con la regla y las razones.
3. **Analista:** en `/app`, «Revisar el más urgente» → razones y SHAP → fraude confirmado → el destino entra a la
   lista.
4. **Escala:** Grafana durante la carga: 150 TPS y p99 < 300 ms.
5. **Gobierno:** en `/app/admin/reglas`, cambiar un umbral → simular en agosto → proponer → otro administrador lo
   aprueba.
6. **Resultados:** tabla de la sección 1 y lectura honesta de la sección 7.
