import { useQuery } from "@tanstack/react-query";
import { BookOpen, CheckCheck, Inbox, LayoutDashboard, Menu, Moon, Search, Sun, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { miles } from "../lib/formato";
import { usePreferencias } from "../lib/preferencias";

function Escudo() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden>
      <path d="M16 2 4 6.5v8.2c0 7.3 5.1 12.9 12 15.3 6.9-2.4 12-8 12-15.3V6.5Z" fill="var(--accent)" />
      <path d="m10.5 16.2 3.9 3.9 7.4-8" fill="none" stroke="var(--surface)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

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
      <form onSubmit={guardar} className="campo">
        <label htmlFor="analista">Tu usuario de analista</label>
        <div className="flex gap-2">
          <input id="analista" className="control flex-1" value={valor} maxLength={80} onChange={(e) => setValor(e.target.value)} placeholder="nombre.apellido" />
          <button className="btn" type="submit" disabled={!valor.trim()}>
            Usar
          </button>
        </div>
      </form>
    );
  }
  return (
    <div className="flex items-center gap-3 px-2">
      <span aria-hidden className="grid h-7 w-7 place-items-center rounded-full text-xs font-semibold" style={{ background: "var(--active)" }}>
        {analista.slice(0, 1).toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <div className="recorta font-medium">{analista}</div>
        <div className="small muted">Analista</div>
      </div>
      <button className="btn texto small" onClick={() => setEditando(true)}>
        Cambiar
      </button>
    </div>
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

  const enlace = (a: string, icono: ReactNode, texto: string, extra?: ReactNode) => (
    <NavLink to={a} end={a === "/"} className="nav" onClick={() => setMenu(false)}>
      {icono}
      <span>{texto}</span>
      {extra}
    </NavLink>
  );

  return (
    <div className="marco">
      <aside className={`lateral ${menu ? "abierta" : ""}`} aria-label="Navegación">
        <div className="flex items-center">
          <div className="marca">
            <Escudo />
            <div>
              BLINDAJE PSA
              <small>Yuma Pay · fraude</small>
            </div>
          </div>
          <button className="btn icono texto solo-movil ml-auto" aria-label="Cerrar menú" onClick={() => setMenu(false)}>
            <X />
          </button>
        </div>
        {enlace("/", <LayoutDashboard />, "Inicio")}
        {enlace("/casos", <Inbox />, "Cola de revisión", pendientes ? <span className="cuenta num" aria-label={`${pendientes} casos pendientes`}>{miles(pendientes)}</span> : null)}
        {enlace("/revisados", <CheckCheck />, "Revisados")}
        <div className="grupo-nav">Ayuda</div>
        {enlace("/guia", <BookOpen />, "Guía del analista")}
        <div className="pie">
          <label className="check px-2 small muted">
            <input type="checkbox" checked={incluirPruebas} onChange={(e) => setIncluirPruebas(e.target.checked)} />
            Incluir operaciones de prueba
          </label>
          <p className="aviso-dev">Acceso sin inicio de sesión: el ingreso con código de Supabase está pendiente (deuda crítica D2-01).</p>
          <Identidad />
        </div>
      </aside>

      <div className="superior">
        <button className="btn icono texto solo-movil" aria-label="Abrir menú" onClick={() => setMenu(true)}>
          <Menu />
        </button>
        <form className="buscar" role="search" onSubmit={buscar}>
          <Search aria-hidden />
          <input
            aria-label="Buscar una operación, un cliente o un destino"
            placeholder="Buscar operación, cliente o destino"
            value={busqueda}
            onChange={(e) => setBusqueda(e.target.value)}
          />
        </form>
        <button className="btn icono texto" onClick={cambiarTema} aria-label={tema === "claro" ? "Usar tema oscuro" : "Usar tema claro"}>
          {tema === "claro" ? <Moon /> : <Sun />}
        </button>
      </div>

      <main className="hoja" key={pathname}>
        {children}
      </main>
    </div>
  );
}
