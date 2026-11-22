import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { adminActual, analistaActual, guardarAdmin, guardarAnalista } from "./api";

type Tema = "claro" | "oscuro";

interface Preferencias {
  tema: Tema;
  cambiarTema: () => void;
  incluirPruebas: boolean;
  setIncluirPruebas: (v: boolean) => void;
  analista: string;
  setAnalista: (v: string) => void;
  admin: string;
  setAdmin: (v: string) => void;
}

const Ctx = createContext<Preferencias | null>(null);

function leer(clave: string): string | null {
  try {
    return localStorage.getItem(clave);
  } catch {
    return null;
  }
}

function escribir(clave: string, valor: string): void {
  try {
    localStorage.setItem(clave, valor);
  } catch {
    /* sin almacenamiento: la preferencia dura lo que la pestaña */
  }
}

function temaInicial(): Tema {
  const guardado = leer("blindaje.tema");
  if (guardado === "claro" || guardado === "oscuro") return guardado;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "oscuro" : "claro";
}

export function ProveedorPreferencias({ children }: { children: ReactNode }) {
  const [tema, setTema] = useState<Tema>(temaInicial);
  const [incluirPruebas, setPruebas] = useState(() => leer("blindaje.pruebas") === "1");
  const [analista, setNombre] = useState(analistaActual);
  const [admin, setNombreAdmin] = useState(adminActual);

  useEffect(() => {
    document.documentElement.dataset.theme = tema === "oscuro" ? "dark" : "light";
  }, [tema]);

  const cambiarTema = useCallback(() => {
    setTema((t) => {
      const nuevo = t === "claro" ? "oscuro" : "claro";
      escribir("blindaje.tema", nuevo);
      return nuevo;
    });
  }, []);
  const setIncluirPruebas = useCallback((v: boolean) => {
    escribir("blindaje.pruebas", v ? "1" : "0");
    setPruebas(v);
  }, []);
  const setAnalista = useCallback((v: string) => {
    guardarAnalista(v);
    setNombre(v.trim());
  }, []);

  const setAdmin = useCallback((v: string) => {
    guardarAdmin(v);
    setNombreAdmin(v.trim());
  }, []);

  const valor = useMemo(
    () => ({ tema, cambiarTema, incluirPruebas, setIncluirPruebas, analista, setAnalista, admin, setAdmin }),
    [tema, cambiarTema, incluirPruebas, setIncluirPruebas, analista, setAnalista, admin, setAdmin],
  );
  return <Ctx.Provider value={valor}>{children}</Ctx.Provider>;
}

export function usePreferencias(): Preferencias {
  const v = useContext(Ctx);
  if (!v) throw new Error("usePreferencias fuera de ProveedorPreferencias");
  return v;
}
