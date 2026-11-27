# Guía del equipo · cómo usar BLINDAJE PSA paso a paso

Para quien se une al proyecto y necesita levantar el sistema, usarlo y mostrarlo. Qué hace cada parte está en
[`FUNCIONALIDADES.md`](FUNCIONALIDADES.md); los comandos completos, en [`PLAN.md`](PLAN.md).

Todo está pensado para **Windows con PowerShell** y se corre desde la carpeta del proyecto (`C:\YUMA`).

---

## 0. Antes de empezar: tres reglas que no se rompen

1. **El paquete del reto es confidencial (NDA).** La carpeta `Caso_de_estudio_Yuma_Pay/` no está en git. Pídela al
   líder y cópiala en la raíz del proyecto. **No abras ni uses `00_Organizadores/`**: muestra cómo se simuló el fraude.
   No modifiques nada dentro de esa carpeta.
2. **Nunca subas a git** `data/`, `models/`, `policies/data.json` (umbrales reales) ni `.env`. Ya están en
   `.gitignore`; no los fuerces. En presentaciones usa los archivos de `config/*.example.json`.
3. **Usa `127.0.0.1`, nunca `localhost`.** En Windows `localhost` intenta IPv6 primero y cada llamada tarda ~2 s.

---

## Camino corto: solo Docker (para usar y mostrar, sin instalar Python ni Node)

Necesitas Git y Docker Desktop encendido.

```powershell
git clone https://github.com/JoshhD01/blindaje-psa.git      # privado: pide que te agreguen como colaborador
cd blindaje-psa
# 1. Copia aquí la carpeta Caso_de_estudio_Yuma_Pay/ que te entrega el líder
# 2. Para las cifras oficiales: copia también policies\data.json (umbrales reales) del líder
copy .env.example .env
```

En `.env`:
- pon tu clave en `BLINDAJE_API_KEY=`. Es una contraseña que inventas tú: qué es y para qué sirve, en la
  sección 1, paso 3. Genérala en PowerShell, sin páginas externas:
  ```powershell
  $b = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b)
  ```
- cambia a `BLINDAJE_DEMO=1` y `BLINDAJE_MODO_PRUEBAS=1`.

Después:
```powershell
docker compose --profile app up -d --build
docker compose logs -f preparar        # la primera vez: imagen + modelo + estado, ~2 min
```

Cuando `preparar` diga «Listo», abre http://127.0.0.1:8000/app. Probado con un clon limpio: los 16 casos de
`probar_casos.py` y el contrato de la API dan «TODO OK» contra el contenedor.

**Qué hace `preparar`:**
- Revisa que esté el paquete del caso; si falta, se detiene y lo dice.
- Copia los umbrales de ejemplo si no hay reales.
- Entrena si no hay modelo o si quedó viejo.
- Calcula el estado al 1 de septiembre si no existe.
- Las veces siguientes no rehace nada y la API arranca en segundos.

**El modelo que entrena Docker es el oficial.** Las cifras del pitch salen de él: Docker es la plataforma de
referencia. Con los umbrales reales, cualquier equipo con Docker obtiene el mismo modelo y las mismas cifras.

Windows y Linux no entrenan exactamente el mismo modelo, por el punto flotante de cada plataforma. Si entrenas en
Windows con `python -m blindaje.train`, las cifras salen apenas distintas (por ejemplo, 46,3 % de falsos positivos en
vez de 46,8 %). La puerta de calidad aprueba en los dos, pero esas cifras **no** son las oficiales. Para tener el
modelo oficial aunque trabajes en Windows sin Docker para el resto:
```powershell
docker compose --profile app run --rm preparar python -m blindaje.preparar --forzar   # escribe en .\models
```
Después, la API de Windows (`uvicorn ...`) carga ese modelo y decide igual que el contenedor. `/v1/salud` muestra
dónde se entrenó el modelo cargado (`modelo_entrenado_en`).

Con este camino puedes **usar** todo: secciones 4 a 6. Para **programar** (editar, correr pruebas y hacer commits)
sigue la instalación completa de la sección 1.

---

## 1. Instalar (una sola vez, ~15 min)

**Necesitas:** Git, **Python 3.13**, **Node.js 22** y VS Code. Docker Desktop solo si vas a usar la infraestructura
opcional (sección 7).

```powershell
# 1. Entorno de Python
python -m venv .venv
.venv\Scripts\Activate.ps1          # si PowerShell lo bloquea: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements-dev.txt # núcleo + ruff + cobertura

# 2. Configuración local
copy .env.example .env
copy config\opa-data.example.json policies\data.json   # umbrales de ejemplo; los reales los da el líder
```

**3. La credencial de servicio (`BLINDAJE_API_KEY`).**

**Qué es:** una contraseña larga y aleatoria que **inventas tú**. No viene de ningún servicio ni hay que pedirla.

**Para qué sirve:** en producción, el sistema de pagos de Yuma Pay le pregunta al motor «¿apruebo esta operación?».
La clave demuestra que quien pregunta es ese sistema y no un atacante. Sin ella, cualquiera podría:
- mandar operaciones o eventos falsos, por ejemplo para que el celular del atacante parezca «conocido»;
- meter una cuenta inocente en la lista restrictiva.

Viaja en la cabecera `X-API-Key`.

**Cómo generarla:**
```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
Copia el resultado en `.env`, en la línea `BLINDAJE_API_KEY=...`, y reinicia la API.

**Qué cambia sin ella:**

| Sin la clave | Con la clave |
|---|---|
| `/v1/score`, `/v1/eventos` y `/v1/lista` responden 503 (la API se cierra a propósito) | Deciden normal |
| La web de analistas, la administración y el simulador **sí funcionan** (corren en el navegador y no la usan) | Igual |
| El puente al sandbox, `probar_casos.py`, las pruebas de carga y `requests.http` fallan | La leen solos de `.env` |

Cada compañero genera **la suya**: cada uno corre su propia API, así que no tiene que coincidir con la de nadie.
**No la compartas** por chat ni la subas a git (`.env` está en `.gitignore`).

**4. La web.**
```powershell
cd web; npm ci; npm run build; cd ..
```

**5. En VS Code:** `Ctrl+Shift+P` → *Python: Select Interpreter* → `.venv`.

**Listo cuando:** estos dos comandos terminan sin errores.
```powershell
python -m ruff check .
python -m pytest
```
Si falta el paquete del caso o el modelo, algunas pruebas se **saltan con el motivo**. Eso no es un fallo.

---

## 2. Preparar el modelo y el estado (una vez, y cada vez que cambie el modelo)

```powershell
python -m blindaje.train        # ~20 s. Deja en models/ el modelo, los umbrales, report.json y simulacion_agosto.pkl
python -m blindaje.warm_state   # historial hasta el 1 de septiembre → data/state_snapshot.pkl
```

- El entrenamiento es determinista: todos obtienen el mismo modelo con los mismos datos.
- Si alguien te pasa una carpeta `models/` vieja, vuelve a entrenar. Sin `simulacion_agosto.pkl`, la administración
  no puede simular.

---

## 3. Arrancar el sistema

### Opción A: VS Code (recomendada)
Panel **Run and Debug** (`Ctrl+Shift+D`) → **Demo completa**. Levanta a la vez:
- **0. Sandbox Yuma Pay**: el simulador oficial del caso, en `:8080`.
- **4. API de decisión**: en `:8000`, ya con el modo pruebas y la demo encendidos.
- **6. Web de analistas**: en `:5173`, con recarga en vivo para quien edita la web.

### Opción B: terminal
```powershell
$env:BLINDAJE_MODO_PRUEBAS="1"; $env:BLINDAJE_DEMO="1"
uvicorn blindaje.api:app --host 127.0.0.1 --port 8000
```

| Bandera | Para qué sirve | Sin ella |
|---|---|---|
| `BLINDAJE_MODO_PRUEBAS=1` | Repetir corridas contra el sandbox (recarga el estado) | `/v1/estado/recargar` responde 404 y el puente no corre |
| `BLINDAJE_DEMO=1` | Simulador del cliente en `/app/cliente` | `/v1/demo/*` responde 404 |

**Comprueba que está arriba:** abre http://127.0.0.1:8000/v1/salud. Debe decir `"estado": "ok"` y
`"credencial_servicio": true`.

| Qué | Dónde |
|---|---|
| Interfaz de analistas | http://127.0.0.1:8000/app |
| Administración | http://127.0.0.1:8000/app/admin |
| Simulador del cliente | http://127.0.0.1:8000/app/cliente |
| Documentación de la API | http://127.0.0.1:8000/docs |
| Métricas | http://127.0.0.1:8000/metrics |

> Si cambias algo en `web/`, vuelve a correr `npm run build`, o trabaja en http://127.0.0.1:5173/app con
> `npm run dev`.

---

## 4. Usarlo

### 4.1 Simulador del cliente: ver una decisión en vivo
1. Entra a http://127.0.0.1:8000/app/cliente.
2. **Operación normal:** elige un cliente, paga un servicio frecuente y envía. Debe salir «Listo, enviado» en
   milisegundos.
3. **Fraude:** en el panel elige **Sospechosa** y un patrón: SIM swap, toma de cuenta, red mula, destino reportado,
   monto atípico o «Sorpréndeme». Luego envía.
4. Mira las dos caras:
   - el celular muestra lo que vería el cliente;
   - el panel muestra lo esperado frente a lo que decidió el motor, con la regla y las razones.
5. Si la decisión es **desafiar**, el celular pide la huella (simulada). «No fui yo» cancela.
6. **Ver en la cola del analista** te lleva al caso.
7. **Reiniciar demo** devuelve el estado al 1 de septiembre. La bitácora se conserva.

### 4.2 Analista: revisar lo que el motor detuvo
1. Entra a http://127.0.0.1:8000/app.
2. **Identifícate** con tu usuario en la franja de abajo de la barra superior. Es temporal, hasta conectar el login
   (D2-01).
3. **Inicio:** casos pendientes, monto en riesgo y los 5 más urgentes.
4. **Revisar el más urgente** o **Cola de revisión**. Están ordenados por monto en riesgo y se pueden filtrar por tipo,
   origen y monto.
5. En el **caso**: qué decidió el motor, qué decía el modelo solo, quién lo detuvo (modelo, reglas o los dos), las
   razones y el gráfico SHAP con el valor de cada variable.
6. Decide:
   - **Legítima:** libera el caso.
   - **Fraude confirmado:** si el destino es una cuenta o un comercio, entra a la lista restrictiva y las operaciones
     siguientes hacia él se rechazan.
   - **Bloquear la cuenta:** solo con fraude confirmado y marcando que contactaste al cliente o tienes evidencia.
7. Tienes de apoyo **Revisados** (historial) y la **Guía del analista** (reglas y variables). Junto a cada concepto
   hay una ayuda `?`.

### 4.3 Administrador: gobernar el motor
Hacen falta **dos personas con nombres distintos**: una propone y otra aprueba.

1. Entra a http://127.0.0.1:8000/app/admin con tu usuario de administrador.
2. **Reglas y umbrales:**
   1. Cambia un umbral o un parámetro, o apaga una regla.
   2. **Simular en agosto:** muestra cuánto fraude más se detendría y cuántas alertas más habría, sin tocar sep–oct.
   3. **Proponer.**
   4. Otra persona entra con su nombre y **aprueba**.
   5. El cambio se aplica en caliente. `/v1/salud` muestra la versión nueva.
3. **Modo campaña:** si todos los cambios endurecen, una sola persona puede activarlo por un máximo de 24 h y vuelve
   solo. Se rechaza si más que duplicaría las alertas o los desafíos de agosto.
4. **Lista restrictiva:** muestra quién agregó cada destino y por qué. Para quitar uno hace falta doble aprobación.
   Si aparece «destinos sin aplicar», usa **Volver a aplicar el registro**.
5. **Equipo:** asignar casos y devolver bloqueos a revisión. Los resuelve un analista distinto al que bloqueó.
6. **Modelo** y **Operación:** calidad, equidad, latencia y adaptadores.
7. **Cumplimiento:** búsqueda, expediente imprimible, hábeas data y auditoría.
8. El administrador **no puede revisar casos**: la API lo rechaza (403). Es intencional, por separación de funciones.

### 4.4 La API directo (backend)
Abre `requests.http` en VS Code con la extensión **REST Client**: ya lee la clave de tu `.env`. O usa
http://127.0.0.1:8000/docs.

Respuestas que vas a ver:

| Código | Significa |
|---|---|
| 200 con `repetida: true` | La operación ya había llegado: se devuelve la decisión guardada |
| 401 | Falta la cabecera `X-API-Key` o es incorrecta |
| 409 | El mismo `id_transaccion` llegó con otro contenido |
| 422 | El esquema está mal o la fecha va en el futuro |
| 503 | Falta `BLINDAJE_API_KEY` en `.env` |

---

## 5. Medir: la evidencia para el jurado

Con la API arriba en modo pruebas:

```powershell
# Sandbox oficial (en otra terminal, si no usaste "Demo completa")
python Caso_de_estudio_Yuma_Pay\04_Sandbox_API\mock_api.py

# Evaluación oficial sep–oct: ~20 min, escribe models/sandbox_metrics.json
python -m blindaje.bridge --mostrar

# Versión corta para ensayar: no pisa la oficial (va a sandbox_metrics_demo.json)
python -m blindaje.bridge --mostrar --limite 500

# Casos de punta a punta + contrato HTTP: debe terminar en "TODO OK"
python probar_casos.py

# Carga: 150 operaciones por segundo durante 60 s
python -m loadtest.carga_abierta --tps 150 --segundos 60
```

- La carga y el simulador cambian el estado vivo. Antes de volver a correr el puente no hace falta hacer nada: el
  puente recarga el estado solo.
- Para que la cola del analista no se llene con operaciones de carga, levanta la API con
  `$env:BLINDAJE_SQLITE="data/carga.db"`.
- La línea base del motor actual se calcula con `python -m blindaje.baseline`.

---

## 6. Ensayar la demo (5 min)

**Antes:** sección 2 completa y **Demo completa** arriba. Comprueba que existe `models/simulacion_agosto.pkl`.

1. **Problema (30 s):** hoy el fraude se detecta hasta 15 min después; 91,7 % de falsos positivos.
2. **Normal (30 s):** simulador → pago frecuente → aprobado al instante.
3. **SIM swap (1 min):** simulador → Sospechosa → SIM swap → «Detuvimos tu operación» → Ver en la cola.
4. **Analista (1 min):** razones y SHAP → fraude confirmado → el destino entra a la lista.
5. **Escala (1 min):** Grafana durante la carga (sección 7): 150 TPS y p99 < 300 ms.
6. **Gobierno (1 min):** bajar un umbral → simular en agosto → proponer → otra persona lo aprueba.
7. **Cierre (30 s):** resultados y lectura honesta (`FUNCIONALIDADES.md` §1 y §7).

---

## 7. Infraestructura opcional (Docker)

Solo para mostrar el stack completo. El núcleo funciona sin nada de esto.

```powershell
docker compose up -d
```

| Servicio | Para qué | Cómo se activa en la API (en `.env`) |
|---|---|---|
| Valkey `:6379` | Estado compartido entre varios procesos | `BLINDAJE_STATE=valkey` y luego `python -m blindaje.warm_state` |
| OPA `:8181` | Reglas duras como política | `BLINDAJE_RULES=opa` |
| PostgreSQL `:15432` | Bitácora de producción | `BLINDAJE_AUDIT=postgres` |
| Kafka `:29092` | Eventos de sesión como flujo | `python -m blindaje.stream` + `python -m blindaje.bridge --kafka` |
| Grafana http://127.0.0.1:3000 (admin/admin) | Tablero «Operación» | Lee `/metrics` vía Prometheus |
| Adminer `:8088` · Redis Insight `:5540` · Kafka UI `:8089` | Ver Postgres, Valkey y Kafka en el navegador | — |

Pruebas que necesitan estos servicios:
```powershell
python -m pytest -m integracion
python probar_casos.py --infra
```

La aplicación entera en contenedores (ver «Camino corto: solo Docker» al inicio):
```powershell
docker compose --profile app up -d --build
```

---

## 8. Antes de hacer un commit

1. `python -m ruff check .` sin errores.
2. `python -m pytest` pasa. Si tocaste `web/`: `cd web; npm test; npm run build`.
3. Revisa `git status`: que no aparezcan `data/`, `models/`, `policies/data.json` ni `.env`.
4. Trabaja en una rama, no en `main`.
5. Mensaje estilo Conventional Commits, en español, con el ID de la deuda si aplica:
   `fix(api): ... (D2-10)`.
6. Si agregas o cambias una **regla dura**, va en los dos lenguajes: `blindaje/rules.py` y `policies/blindaje.rego`,
   con sus pruebas.
7. Si agregas o cambias una **variable**, va solo en `blindaje/features.py` y hay que reentrenar.
8. Las listas completas están en `CLAUDE.md`.

---

## 9. Si algo falla

| Síntoma | Qué hacer |
|---|---|
| Todo tarda ~2 s | Estás usando `localhost`: cámbialo por `127.0.0.1` |
| 503 «Falta configurar BLINDAJE_API_KEY» | Pon la clave en `.env` (sección 1) y reinicia la API |
| 401 en el puente o en `probar_casos.py` | La clave de `.env` no es la misma con la que arrancó la API: reinicia la API |
| `FileNotFoundError: models/metadata.json` | Falta `python -m blindaje.train` |
| El puente dice «La API no está en modo pruebas» | Arranca la API con `BLINDAJE_MODO_PRUEBAS=1` |
| `/app/cliente` da 404 | Arranca la API con `BLINDAJE_DEMO=1` |
| `/app` dice «La interfaz no está compilada» | `cd web; npm ci; npm run build` |
| La cola está vacía | Todavía nada fue detenido: usa el simulador o corre el puente con `--limite 500` |
| «Sin simulación: falta models/simulacion_agosto.pkl» | `python -m blindaje.train` y reinicia la API |
| «N destinos del registro no bloquean envíos» | Se recargó el estado: **Volver a aplicar el registro** en `/app/admin/lista` |
| Decisiones con `python-respaldo` | OPA está apagado o lento: las reglas corrieron en Python. Levanta OPA o usa `BLINDAJE_RULES=python` |
| Acentos raros en la terminal | `$env:PYTHONIOENCODING="utf-8"` |
| Puerto `8000` ocupado | Ya hay una API corriendo: ciérrala o usa otro puerto con `--port 8010` |

Más casos en `PLAN.md` §9.
