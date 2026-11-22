import type { ReactNode } from "react";
import { usePreferencias } from "../lib/preferencias";

/** Las páginas de administración no consultan la API hasta saber quién administra (cabecera X-Admin, D2-01). */
export function RequiereAdmin({ children }: { children: ReactNode }) {
  const { admin } = usePreferencias();
  if (!admin) {
    return (
      <>
        <div className="titulo">
          <div>
            <h1>Administración</h1>
            <p className="sub">Escribe tu usuario de administración en la franja de arriba para continuar.</p>
          </div>
        </div>
        <p className="vacio">
          Mientras se conecta el ingreso con código (deuda D2-01), cada acción queda en la auditoría con el nombre que escribas. Los cambios que relajan el control piden la aprobación de un segundo administrador.
        </p>
      </>
    );
  }
  return <>{children}</>;
}

/** Título de página con subtítulo y acciones a la derecha, igual que en la interfaz del analista. */
export function Titulo({ titulo, sub, der }: { titulo: ReactNode; sub?: ReactNode; der?: ReactNode }) {
  return (
    <div className="titulo">
      <div>
        <h1>{titulo}</h1>
        {sub && <p className="sub">{sub}</p>}
      </div>
      {der && <div className="acciones">{der}</div>}
    </div>
  );
}
