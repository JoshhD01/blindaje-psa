# BLINDAJE PSA

Sistema antifraude en tiempo real para Yuma Pay (organización ficticia del reto de la hackatón). Califica cada operación **antes de autorizarla** (< 300 ms) y responde `aprobar`, `desafiar`, `retener` o `rechazar` con un puntaje, razones en español y un mensaje para el cliente. Nunca bloquea cuentas: eso lo decide un analista.

- Plan de ejecución, comandos y guion de la demo: [`PLAN.md`](PLAN.md)
- Problema: [`problematica.md`](problematica.md) · Mapa de flujo de valor: `VSM_Blindaje_PSA.drawio`
- Lo que falta del stack completo: [`deudas.md`](deudas.md)
- Cómo se cerraron las deudas de la Fase 1 y qué hace hoy el sistema: [`SOLUCION_DEUDAS_FASE1.md`](SOLUCION_DEUDAS_FASE1.md)

## Inicio rápido (sin Docker)

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy config\opa-data.example.json policies\data.json
python -m blindaje.train                       # modelo + models/report.json
pip install -r requirements-dev.txt; python -m ruff check .
python -m pytest                               # unitarias + las que usan datos y modelo
python -m blindaje.warm_state                  # estado hasta el 1 de septiembre
$env:BLINDAJE_MODO_PRUEBAS="1"; uvicorn blindaje.api:app --host 127.0.0.1 --port 8000
python Caso_de_estudio_Yuma_Pay\04_Sandbox_API\mock_api.py
python -m blindaje.bridge --mostrar            # evaluación oficial en el sandbox
cd web; npm ci; npm run build; cd ..           # interfaz de analistas → http://127.0.0.1:8000/app
```

Datos 100 % sintéticos del paquete del reto. `data/`, `models/` y `policies/data.json` no se suben a Git.
