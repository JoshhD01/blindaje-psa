"""Lista restrictiva con registro: quién agregó cada destino, por qué caso o motivo, y hasta cuándo.

El estado vivo (state.py) sigue siendo lo que consulta el motor en cada operación; esta tabla es su registro.
- Entra por la revisión de un analista (fraude confirmado, origen «caso»), por POST /v1/lista («api») o por un
  administrador con motivo («manual», con vencimiento opcional).
- Sale solo con doble aprobación (solicitud quitar_lista) o al vencer.
- Los destinos que ya traía el snapshot de warm_state aparecen como «historial» (sin registro).
Solo cuentas y comercios (datos.LISTABLE_RE): un cajero o un corresponsal bloquearía a todos sus clientes.
"""
from __future__ import annotations

import re
import time

from blindaje.administracion import Administracion
from blindaje.datos import LISTABLE_RE

SISTEMA = "sistema"


class DestinoNoListable(ValueError):
    pass


def listable(destino: str) -> bool:
    return re.match(LISTABLE_RE, destino) is not None


class ListaRestrictiva:
    def __init__(self, adm: Administracion, engine):
        self.adm = adm
        self.engine = engine

    def agregar(self, destino: str, origen: str, quien: str, motivo: str | None = None,
                id_transaccion: str | None = None, vence_en: float | None = None) -> int:
        destino = destino.strip().upper()
        if not listable(destino):
            raise DestinoNoListable(f"{destino} no es una cuenta ni un comercio: no entra a la lista restrictiva")
        self.engine.lista(destino)
        return self.adm._insertar(
            "INSERT INTO lista_restrictiva (destino, origen, id_transaccion, agregado_por, motivo, creado_en, vence_en) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", (destino, origen, id_transaccion, quien, motivo, time.time(), vence_en))

    def quitar(self, destino: str, quien: str, motivo: str) -> int:
        """Saca el destino del estado vivo y cierra sus entradas vigentes. Devuelve cuántas cerró."""
        self.engine.quitar_lista(destino)
        n = self.adm._cambiar("UPDATE lista_restrictiva SET quitado_en = ?, quitado_por = ?, motivo_retiro = ? "
                              "WHERE destino = ? AND quitado_en IS NULL", (time.time(), quien, motivo, destino))
        if n == 0:      # estaba solo en el snapshot: se deja constancia del retiro
            self.adm._insertar(
                "INSERT INTO lista_restrictiva (destino, origen, agregado_por, creado_en, quitado_en, quitado_por, "
                "motivo_retiro) VALUES (?, 'historial', ?, ?, ?, ?, ?)",
                (destino, SISTEMA, time.time(), time.time(), quien, motivo))
        return n

    def en_lista(self, destino: str) -> bool:
        return destino in self.engine.store.miembros_lista()

    def vigentes(self) -> list[dict]:
        """Un destino por fila: entradas vigentes del registro + los del estado vivo que no tienen registro."""
        df = self.adm.tabla("lista_restrictiva", "quitado_en IS NULL", orden="creado_en")
        filas: dict[str, dict] = {}
        for r in df.to_dict("records"):
            f = filas.setdefault(r["destino"], {"destino": r["destino"], "entradas": [], "vence_en": None})
            f["entradas"].append({k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()})
        for f in filas.values():
            ultima = f["entradas"][-1]
            vencimientos = [e["vence_en"] for e in f["entradas"]]
            f.update(origen=ultima["origen"], agregado_por=ultima["agregado_por"], creado_en=f["entradas"][0]["creado_en"],
                     id_transaccion=ultima["id_transaccion"], motivo=ultima["motivo"], reportes=len(f["entradas"]),
                     # sin vencimiento si alguna entrada no vence; si todas vencen, la más tardía
                     vence_en=None if any(v is None for v in vencimientos) else max(vencimientos))
        en_estado = self.engine.store.miembros_lista()
        for destino in sorted(en_estado - set(filas)):
            filas[destino] = {"destino": destino, "origen": "historial", "agregado_por": None, "creado_en": None,
                              "id_transaccion": None, "motivo": "Venía en el estado inicial (warm_state)",
                              "reportes": 0, "vence_en": None, "entradas": []}
        for f in filas.values():
            f["en_estado"] = f["destino"] in en_estado
        return sorted(filas.values(), key=lambda f: -(f["creado_en"] or 0))

    def sin_aplicar(self) -> list[str]:
        """Destinos con registro vigente que el estado vivo no tiene.

        Pasa al recargar el snapshot en modo pruebas (POST /v1/estado/recargar): el puente lo necesita para medir
        sep–oct sin lo que la administración agregó, así que la recarga no los vuelve a aplicar por su cuenta (D2-04).
        """
        ahora = time.time()
        return [f["destino"] for f in self.vigentes()
                if f["entradas"] and not f["en_estado"] and (f["vence_en"] is None or f["vence_en"] > ahora)]

    def reaplicar(self) -> list[str]:
        """Vuelve a poner en el estado vivo lo que el registro tiene vigente. Solo agrega: no relaja el control."""
        destinos = self.sin_aplicar()
        for destino in destinos:
            self.engine.lista(destino)
        return destinos

    def retirados(self, limite: int = 50) -> list[dict]:
        df = self.adm.tabla("lista_restrictiva", "quitado_en IS NOT NULL", orden="quitado_en DESC")
        return [{k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}
                for r in df.head(limite).to_dict("records")]

    def vencer(self) -> None:
        """Tarea periódica: saca los destinos cuyas entradas vencieron todas (condicional entre procesos)."""
        ahora = time.time()
        for f in self.vigentes():
            if f["vence_en"] is None or f["vence_en"] > ahora:
                continue
            n = self.adm._cambiar("UPDATE lista_restrictiva SET quitado_en = ?, quitado_por = ?, motivo_retiro = ? "
                                  "WHERE destino = ? AND quitado_en IS NULL AND vence_en <= ?",
                                  (ahora, SISTEMA, "venció", f["destino"], ahora))
            if n:
                self.engine.quitar_lista(f["destino"])
                self.adm.auditar(SISTEMA, "vencer_lista", f["destino"])
