import { Menu, Moon, Search, Sun, X } from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { usePreferencias } from "../lib/preferencias";

export function Escudo() {
  return (
    <svg width="24" height="24" viewBox="0 0 32 32" aria-hidden>
      <path d="M16 2 4 6.5v8.2c0 7.3 5.1 12.9 12 15.3 6.9-2.4 12-8 12-15.3V6.5Z" fill="var(--color-ink)" />
      <path d="m10.5 16.2 3.9 3.9 7.4-8" fill="none" stroke="var(--color-paper)" strokeWidth="2.6" strokeLinecap="square" />
    </svg>
  );
}

/** Quién está trabajando: hasta cerrar D2-01 la identidad viaja en la cabecera X-Analista o X-Admin. */
function Identidad({ modoAdmin }: { modoAdmin: boolean }) {
  const { analista, setAnalista, admin, setAdmin } = usePreferencias();
  const actual = modoAdmin ? admin : analista;
  const guardar = modoAdmin ? setAdmin : setAnalista;
  const [editando, setEditando] = useState(!actual);
  const [valor, setValor] = useState(actual);
  const id = modoAdmin ? "admin" : "analista";
  if (editando || !actual) {
    const enviar = (e: FormEvent) => {
      e.preventDefault();
      if (!valor.trim()) return;
      guardar(valor);
      setEditando(false);
    };
    return (
      <form onSubmit={enviar} className="flex items-center gap-2">
        <label htmlFor={id}>{modoAdmin ? "Tu usuario de administración" : "Tu usuario"}</label>
        <input id={id} name={id} autoComplete="username" className="control" style={{ width: 170 }} value={valor} maxLength={80} onChange={(e) => setValor(e.target.value)} placeholder="nombre.apellido" />
        <button className="btn" type="submit" disabled={!valor.trim()}>
          Usar
        </button>
      </form>
    );
  }
  return (
    <span className="flex items-center gap-2">
      {modoAdmin ? "Administra" : "Revisa"} <strong className="font-medium">{actual}</strong>
      <button type="button" className="btn texto small" onClick={() => { setValor(actual); setEditando(true); }}>
        Cambiar
      </button>
    </span>
  );
}

const NAV_ANALISTA: [string, string][] = [
  ["/", "Inicio"],
  ["/casos", "Por revisar"],
  ["/revisados", "Revisados"],
  ["/guia", "Guía"],
];

const NAV_ADMIN: [string, string][] = [
  ["/admin", "Resumen"],
  ["/admin/reglas", "Reglas"],
  ["/admin/lista", "Lista"],
  ["/admin/equipo", "Equipo"],
  ["/admin/modelo", "Modelo"],
  ["/admin/operacion", "Operación"],
  ["/admin/cumplimiento", "Cumplimiento"],
  ["/admin/cuentas", "Cuentas"],
];

export function Marco({ children }: { children: ReactNode }) {
  const { tema, cambiarTema, incluirPruebas, setIncluirPruebas } = usePreferencias();
  const [menu, setMenu] = useState(false);
  const [busqueda, setBusqueda] = useState("");
  const navegar = useNavigate();
  const { pathname } = useLocation();
  const modoAdmin = pathname === "/admin" || pathname.startsWith("/admin/");
  useEffect(() => {
    document.title = modoAdmin ? "BLINDAJE PSA · Administración" : "BLINDAJE PSA · Analistas";
  }, [modoAdmin]);

  const buscar = (e: FormEvent) => {
    e.preventDefault();
    const t = busqueda.trim();
    if (!t) return;
    // Un id de operación abre el caso; cualquier otra cosa filtra la cola (cliente, destino, parte del id)
    if (/^(T|PRUEBA-|DEMO-|SIM-)\S+$/i.test(t) && t.length >= 8) navegar(`/casos/${t.toUpperCase()}`);
    else navegar(`/casos?texto=${encodeURIComponent(t)}`);
    setMenu(false);
  };

  const enlace = (a: string, texto: string, extra?: ReactNode) => (
    <NavLink to={a} end={a === "/" || a === "/admin"} className="nav" onClick={() => setMenu(false)}>
      {texto}
      {extra}
    </NavLink>
  );

  return (
    <div className="marco">
      <header className={`superior ${modoAdmin ? "admin" : ""}`}>
        <div className="container">
          <Link to={modoAdmin ? "/admin" : "/"} className="marca" aria-label={modoAdmin ? "BLINDAJE PSA, administración" : "BLINDAJE PSA, inicio"}>
            <Escudo />
            <span>BLINDAJE PSA</span>
            {modoAdmin && <span className="marca-modo">Admin</span>}
          </Link>
          <nav className={`navegacion ${menu ? "abierta" : ""}`} aria-label="Secciones">
            {(modoAdmin ? NAV_ADMIN : NAV_ANALISTA).map(([a, texto]) => enlace(a, texto))}
          </nav>
          {/* En administración la búsqueda vive en Cumplimiento: la barra lleva ocho destinos */}
          {!modoAdmin && (
            <form className="buscar" role="search" onSubmit={buscar}>
              <Search aria-hidden />
              <input
                name="buscar"
                aria-label="Buscar una operación, un cliente o un destino"
                placeholder="Operación, cliente o destino"
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
              />
              <button type="submit" className="visually-hidden" tabIndex={-1}>
                Buscar
              </button>
            </form>
          )}
          <button type="button" className={`btn icono sin-borde ${modoAdmin ? "empuja" : ""}`} onClick={cambiarTema} aria-label={tema === "claro" ? "Usar tema oscuro" : "Usar tema claro"}>
            {tema === "claro" ? <Moon /> : <Sun />}
          </button>
          <button type="button" className="btn icono solo-movil" aria-label={menu ? "Cerrar menú" : "Abrir menú"} aria-expanded={menu} onClick={() => setMenu((v) => !v)}>
            {menu ? <X /> : <Menu />}
          </button>
        </div>
      </header>
      <div className="estado">
        <div className="container">
          <span className="aviso" title="El ingreso con código de Supabase está pendiente (deuda crítica D2-01).">Acceso sin inicio de sesión (D2-01)</span>
          <div className="identidad">
            <label className="check">
              <input type="checkbox" name="pruebas" checked={incluirPruebas} onChange={(e) => setIncluirPruebas(e.target.checked)} />
              Incluir operaciones de prueba
            </label>
            <Identidad key={modoAdmin ? "admin" : "analista"} modoAdmin={modoAdmin} />
            {!modoAdmin && <Link to="/cliente" className="enlace-modo">Simulador del cliente</Link>}
            {modoAdmin ? (
              <Link to="/" className="enlace-modo">Volver a análisis</Link>
            ) : (
              <Link to="/admin" className="enlace-modo">Administración</Link>
            )}
          </div>
        </div>
      </div>

      <main className="hoja" key={pathname}>
        {children}
      </main>
    </div>
  );
}
