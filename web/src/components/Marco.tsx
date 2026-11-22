import { useQuery } from "@tanstack/react-query";
import { Menu, Moon, Search, Sun, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { miles } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

function Escudo() {
  return (
    <svg width="24" height="24" viewBox="0 0 32 32" aria-hidden>
      <path d="M16 2 4 6.5v8.2c0 7.3 5.1 12.9 12 15.3 6.9-2.4 12-8 12-15.3V6.5Z" fill="var(--color-ink)" />
      <path d="m10.5 16.2 3.9 3.9 7.4-8" fill="none" stroke="var(--color-paper)" strokeWidth="2.6" strokeLinecap="square" />
    </svg>
  );
}

/** Quién está revisando: hasta cerrar D2-01 la identidad viaja en la cabecera X-Analista. */
function Identidad() {
  const { analista, setAnalista } = usePreferencias();
  const [editando, setEditando] = useState(!analista);
  const [valor, setValor] = useState(analista);
  if (editando) {
    const guardar = (e: FormEvent) => {
      e.preventDefault();
      if (!valor.trim()) return;
      setAnalista(valor);
      setEditando(false);
    };
    return (
      <form onSubmit={guardar} className="flex items-center gap-2">
        <label htmlFor="analista">Tu usuario</label>
        <input id="analista" name="analista" autoComplete="username" className="control" style={{ width: 170 }} value={valor} maxLength={80} onChange={(e) => setValor(e.target.value)} placeholder="nombre.apellido" />
        <button className="btn" type="submit" disabled={!valor.trim()}>
          Usar
        </button>
      </form>
    );
  }
  return (
    <span className="flex items-center gap-2">
      Revisa <strong className="font-medium">{analista}</strong>
      <button type="button" className="btn texto small" onClick={() => setEditando(true)}>
        Cambiar
      </button>
    </span>
  );
}

export function Marco({ children }: { children: ReactNode }) {
  const { tema, cambiarTema, incluirPruebas, setIncluirPruebas } = usePreferencias();
  const [menu, setMenu] = useState(false);
  const [busqueda, setBusqueda] = useState("");
  const navegar = useNavigate();
  const { pathname } = useLocation();
  // Solo el número de pendientes: la consulta liviana de la cola, no el resumen completo
  const cola = useQuery({ queryKey: ["pendientes", incluirPruebas], queryFn: () => api.casos({ limite: 1, incluir_pruebas: incluirPruebas }), staleTime: 15_000 });
  const pendientes = cola.data?.conteos.todos;

  const buscar = (e: FormEvent) => {
    e.preventDefault();
    const t = busqueda.trim();
    if (!t) return;
    // Un id de operación abre el caso; cualquier otra cosa filtra la cola (cliente, destino, parte del id)
    if (/^(T|PRUEBA-|DEMO-)\S+$/i.test(t) && t.length >= 8) navegar(`/casos/${t.toUpperCase()}`);
    else navegar(`/casos?texto=${encodeURIComponent(t)}`);
    setMenu(false);
  };

  const enlace = (a: string, texto: string, extra?: ReactNode) => (
    <NavLink to={a} end={a === "/"} className="nav" onClick={() => setMenu(false)}>
      {texto}
      {extra}
    </NavLink>
  );

  return (
    <div className="marco">
      <header className="superior">
        <div className="container">
          <Link to="/" className="marca" aria-label="BLINDAJE PSA, inicio">
            <Escudo />
            <span>BLINDAJE PSA</span>
          </Link>
          <nav className={`navegacion ${menu ? "abierta" : ""}`} aria-label="Secciones">
            {enlace("/", "Inicio")}
            {enlace("/casos", "Cola", pendientes ? <span className="cuenta num" aria-label={`${pendientes} casos pendientes`}>{miles(pendientes)}</span> : null)}
            {enlace("/revisados", "Revisados")}
            {enlace("/guia", "Guía")}
          </nav>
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
          <button type="button" className="btn icono" onClick={cambiarTema} aria-label={tema === "claro" ? "Usar tema oscuro" : "Usar tema claro"}>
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
            <Identidad />
          </div>
        </div>
      </div>

      <main className="hoja" key={pathname}>
        {children}
      </main>
    </div>
  );
}
