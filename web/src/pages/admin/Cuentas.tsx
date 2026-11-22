import { Titulo } from "../../components/Admin";
import { Panel } from "../../components/Comunes";

// Maqueta (D2-01): datos de ejemplo. Las funciones ya existen en Supabase (supabase/migrations/…_auth_roles.sql):
// public.asignar_rol(), suspender y reactivar cuentas, dominios_bloqueados y auditoria_cuentas.
const CUENTAS = [
  { correo: "ana.gomez@ejemplo.test", nombre: "Ana Gómez", rol: "administrador", estado: "activa", ultimo: "hoy, 08:12" },
  { correo: "luis.perez@ejemplo.test", nombre: "Luis Pérez", rol: "administrador", estado: "activa", ultimo: "hoy, 07:55" },
  { correo: "eva.rios@ejemplo.test", nombre: "Eva Ríos", rol: "analista", estado: "activa", ultimo: "ayer, 22:40" },
  { correo: "juan.mora@ejemplo.test", nombre: "Juan Mora", rol: "analista", estado: "suspendida", ultimo: "hace 12 días" },
  { correo: "sofia.lara@ejemplo.test", nombre: "Sofía Lara", rol: "usuario", estado: "activa", ultimo: "hace 3 días" },
];
const DOMINIOS = ["correo-temporal.test", "desechable.test"];
const MOVIMIENTOS = [
  ["hoy, 08:20", "ana.gomez", "Cambió el rol de eva.rios de usuario a analista"],
  ["ayer, 18:02", "luis.perez", "Suspendió la cuenta de juan.mora"],
  ["hace 2 días", "ana.gomez", "Bloqueó el dominio correo-temporal.test"],
];
const ROL: Record<string, string> = { administrador: "Administrador", analista: "Analista", usuario: "Usuario" };

export function Cuentas() {
  return (
    <>
      <Titulo titulo="Cuentas y roles" sub="Quién entra a cada interfaz. Los permisos se comprueban contra la tabla de roles de Supabase, no contra el token de la sesión." />
      <section className="banda-campana" aria-label="Pantalla en maqueta">
        <div>
          <strong>Maqueta con datos de ejemplo: se activa al cerrar la deuda D2-01</strong>
          <p className="small">
            Mientras el ingreso con código de Supabase no esté conectado, la identidad viaja en una cabecera sin verificar y esta pantalla no puede cambiar roles reales. La base de datos ya tiene las funciones: asignar rol, suspender y reactivar cuentas, dominios bloqueados y auditoría de cuentas.
          </p>
        </div>
      </section>
      <div className="fila-caso ancha">
        <div className="rejilla">
          <Panel titulo="Cuentas" der="Ejemplo">
            <div className="desliza">
              <table className="tabla fijar-primera" style={{ minWidth: 720 }}>
                <thead>
                  <tr>
                    <th>Cuenta</th>
                    <th>Rol</th>
                    <th>Estado</th>
                    <th className="der">Último ingreso</th>
                    <th className="der">Acciones</th>
                  </tr>
                </thead>
                <tbody>
                  {CUENTAS.map((c) => (
                    <tr key={c.correo} style={{ cursor: "default" }}>
                      <td>
                        <div className="dos-lineas">
                          <span className="font-medium">{c.nombre}</span>
                          <span className="linea2">{c.correo}</span>
                        </div>
                      </td>
                      <td>
                        <label className="visually-hidden" htmlFor={`rol-${c.correo}`}>
                          Rol de {c.nombre}
                        </label>
                        <select id={`rol-${c.correo}`} name={`rol-${c.correo}`} className="control" defaultValue={c.rol} disabled>
                          {Object.entries(ROL).map(([k, v]) => (
                            <option key={k} value={k}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </td>
                      <td>{c.estado === "activa" ? <span className="pill legitima">Activa</span> : <span className="pill retener">Suspendida</span>}</td>
                      <td className="der nowrap muted">{c.ultimo}</td>
                      <td className="der">
                        <button type="button" className="btn texto small" disabled>
                          {c.estado === "activa" ? "Suspender" : "Reactivar"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          <Panel titulo="Movimientos de cuentas" der="Ejemplo">
            <table className="tabla">
              <thead>
                <tr>
                  <th>Cuándo</th>
                  <th>Quién</th>
                  <th>Qué hizo</th>
                </tr>
              </thead>
              <tbody>
                {MOVIMIENTOS.map(([cuando, quien, que]) => (
                  <tr key={cuando + que} style={{ cursor: "default" }}>
                    <td className="nowrap muted">{cuando}</td>
                    <td>{quien}</td>
                    <td>{que}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </div>
        <aside className="grid gap-8">
          <Panel titulo="Protecciones que ya aplica la base">
            <ul className="grid gap-3" style={{ margin: 0, paddingLeft: 18 }}>
              <li>Toda cuenta nueva nace como usuario; los roles superiores solo los da un administrador.</li>
              <li>Nunca queda el sistema sin administradores: no se le quita el rol al último.</li>
              <li>Un administrador no suspende ni reactiva su propia cuenta.</li>
              <li>Una sesión abierta con contraseña no recibe permisos: el ingreso es con código por correo.</li>
              <li>Cada cambio de rol o de estado queda en la auditoría de cuentas.</li>
            </ul>
          </Panel>
          <Panel titulo="Dominios de correo bloqueados" der="Ejemplo">
            <ul className="grid gap-2" style={{ margin: 0, paddingLeft: 18 }}>
              {DOMINIOS.map((d) => (
                <li key={d} className="id">
                  {d}
                </li>
              ))}
            </ul>
            <p className="small muted mt-3">Correos desechables no pueden crear cuentas.</p>
          </Panel>
        </aside>
      </div>
    </>
  );
}
