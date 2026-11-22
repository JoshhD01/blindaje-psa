import type { RegistroAuditoria } from "../lib/apiAdmin";
import { marcaDeTiempo } from "../lib/formato";

/** Nombre legible de cada acción que queda en la auditoría del administrador. */
export const ACCIONES: Record<string, string> = {
  proponer_config: "Propuso un cambio de configuración",
  aprobar_solicitud: "Aprobó una solicitud",
  rechazar_solicitud: "Rechazó una solicitud",
  activar_version: "Activó una versión",
  registrar_entrenamiento: "Registró la configuración del entrenamiento",
  iniciar_campana: "Inició el modo campaña",
  terminar_campana: "Terminó el modo campaña",
  vencer_campana: "Venció el modo campaña",
  revisar_campana: "Revisó un modo campaña",
  agregar_lista: "Agregó un destino a la lista",
  proponer_quitar_lista: "Propuso quitar un destino de la lista",
  quitar_lista: "Quitó un destino de la lista",
  vencer_lista: "Venció un destino de la lista",
  asignar: "Asignó casos",
  desasignar: "Quitó una asignación",
  devolver_bloqueo: "Devolvió un bloqueo a revisión",
  revertir_bloqueo: "Revirtió un bloqueo",
  mantener_bloqueo: "Mantuvo un bloqueo",
  registrar_habeas: "Registró una solicitud de hábeas data",
  consultar_habeas: "Consultó los datos de un cliente",
  ver_expediente: "Abrió un expediente",
};

export function nombreAccion(a: string): string {
  return ACCIONES[a] ?? a;
}

export function TablaAuditoria({ registros, vacio }: { registros: RegistroAuditoria[]; vacio: string }) {
  if (registros.length === 0) return <p className="vacio">{vacio}</p>;
  return (
    <div className="desliza">
      <table className="tabla" style={{ minWidth: 640 }}>
        <thead>
          <tr>
            <th>Cuándo</th>
            <th>Quién</th>
            <th>Qué hizo</th>
            <th>Sobre</th>
          </tr>
        </thead>
        <tbody>
          {registros.map((r) => (
            <tr key={r.id} style={{ cursor: "default" }}>
              <td className="nowrap num">{marcaDeTiempo(r.creado_en)}</td>
              <td>
                <div className="dos-lineas">
                  <span>{r.quien}</span>
                  <span className="linea2">{r.rol}</span>
                </div>
              </td>
              <td>{nombreAccion(r.accion)}</td>
              <td className="id recorta" style={{ maxWidth: 260 }} title={r.objeto}>
                {r.objeto || "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
