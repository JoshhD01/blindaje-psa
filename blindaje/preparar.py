"""Deja el equipo listo para levantar la API: umbrales de las reglas, modelo entrenado y estado del 1 de septiembre.

    python -m blindaje.preparar             # solo hace lo que falta
    python -m blindaje.preparar --forzar    # reentrena y recalcula el estado aunque ya existan

En Docker lo corre el servicio `preparar` antes de la API (`docker compose --profile app up -d --build`): con el
paquete del caso copiado y `.env`, un clon nuevo queda corriendo sin instalar Python. Respeta la evaluación honesta:
entrena con may–jul y calibra con agosto (train.py), y el estado llega hasta el 1 de septiembre (warm_state.py).
"""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

from blindaje import config

DATOS = "transacciones.csv"


def _sin_carpeta_fantasma(p: Path) -> None:
    """Las versiones anteriores del compose montaban archivos sueltos: si faltaban, Docker creaba en su lugar una
    carpeta vacía con ese nombre, que impide escribir el archivo."""
    if p.is_dir() and not any(p.iterdir()):
        p.rmdir()
        print(f"[preparar] {p} era una carpeta vacía (la había creado Docker): se quitó")


def motivo_para_entrenar() -> str | None:
    """None si el modelo de models/ carga con las variables de features.py y trae la simulación de agosto."""
    from blindaje.model import Scorer
    from blindaje.simulacion import ARCHIVO

    try:
        Scorer()
    except Exception as e:  # noqa: BLE001 — cualquier falla al cargar se resuelve reentrenando
        return str(e)
    if not (config.MODELS_DIR / ARCHIVO).exists():
        return f"falta models/{ARCHIVO} (la usa la simulación de la administración)"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--forzar", action="store_true", help="reentrena y recalcula el estado aunque ya existan")
    args = ap.parse_args(argv)
    t0 = time.time()

    datos = config.DATA_DIR / DATOS
    if not datos.exists():
        print(f"[preparar] Falta {datos}.\n"
              f"  Copia el paquete del reto (Caso_de_estudio_Yuma_Pay/, bajo NDA y fuera de git) en la raíz del\n"
              f"  proyecto; lo entrega el líder del equipo. Ver GUIA_EQUIPO.md.", file=sys.stderr)
        return 1

    reglas = config.POLICIES_DIR / "data.json"
    _sin_carpeta_fantasma(reglas)
    if reglas.exists():
        print("[preparar] Umbrales de las reglas: policies/data.json")
    else:
        shutil.copyfile(config.CONFIG_DIR / "opa-data.example.json", reglas)
        print("[preparar] policies/data.json no existía: se copiaron los umbrales de EJEMPLO "
              "(config/opa-data.example.json). Los reales son confidenciales y los entrega el líder.")

    motivo = "--forzar" if args.forzar else motivo_para_entrenar()
    if motivo:
        print(f"[preparar] Entrenando el modelo ({motivo})…\n"
              "  Para las cifras oficiales del pitch, copia models/ del líder en vez de entrenar aquí: en Linux "
              "(Docker) el entrenamiento no da exactamente el mismo modelo que en Windows (D2-12).", flush=True)
        from blindaje import train
        train.main([])
    else:
        print("[preparar] Modelo listo en models/")

    _sin_carpeta_fantasma(config.SNAPSHOT_PATH)
    if args.forzar or not config.SNAPSHOT_PATH.exists():
        print("[preparar] Calculando el estado hasta el 1 de septiembre…", flush=True)
        config.SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        from blindaje import warm_state
        warm_state.main([])
    else:
        print(f"[preparar] Estado listo en {config.SNAPSHOT_PATH}")

    if not config.API_KEY:
        print("[preparar] AVISO: falta BLINDAJE_API_KEY en .env. La web y el simulador funcionan, pero /v1/score, "
              "/v1/eventos y /v1/lista responderán 503. Generarla: "
              'python -c "import secrets; print(secrets.token_urlsafe(32))"', file=sys.stderr)
    print(f"[preparar] Listo en {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
