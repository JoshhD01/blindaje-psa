import { AlertCircle } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { Decision, Etiqueta } from "../lib/api";

const NOMBRE_DECISION: Record<Decision, string> = { aprobar: "Aprobar", desafiar: "Desafiar", retener: "Retener", rechazar: "Rechazar" };

export function PillDecision({ d }: { d: Decision | null }) {
  if (!d) return <span className="muted">sin dato</span>;
  return <span className={`pill ${d}`}>{NOMBRE_DECISION[d]}</span>;
}

export function PillEtiqueta({ e, bloqueo }: { e: Etiqueta; bloqueo?: boolean }) {
  return (
    <span className="flex items-center gap-2">
      <span className={`pill ${e === "fraude_confirmado" ? "fraude" : "legitima"}`}>{e === "fraude_confirmado" ? "Fraude confirmado" : "Legítima"}</span>
      {bloqueo && <span className="pill rechazar">Cuenta bloqueada</span>}
    </span>
  );
}

export function nombreDecision(d: Decision | null): string {
  // «sin_modelo»: el motor no estaba disponible y decidió la política de degradación (D2-11)
  return d ? (NOMBRE_DECISION[d] ?? "no calificó (respaldo)") : "sin dato";
}

/** Una explicación corta al lado de un concepto: se abre con clic o con el teclado, se cierra con Escape. */
export function Ayuda({ titulo, children }: { titulo: string; children: ReactNode }) {
  const [abierta, setAbierta] = useState(false);
  const id = useId();
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!abierta) return;
    const fuera = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setAbierta(false);
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && setAbierta(false);
    document.addEventListener("mousedown", fuera);
    document.addEventListener("keydown", tecla);
    return () => {
      document.removeEventListener("mousedown", fuera);
      document.removeEventListener("keydown", tecla);
    };
  }, [abierta]);
  return (
    <span className="ayuda" ref={ref}>
      <button type="button" aria-expanded={abierta} aria-controls={id} aria-label={`Qué es: ${titulo}`} onClick={() => setAbierta((v) => !v)}>
        ?
      </button>
      {abierta && (
        <span className="burbuja" id={id} role="note">
          <strong>{titulo}</strong>
          {children}
        </span>
      )}
    </span>
  );
}

export function ErrorBloque({ error, reintentar }: { error: unknown; reintentar?: () => void }) {
  const msg = error instanceof Error ? error.message : "Error desconocido";
  return (
    <div className="error" role="alert">
      <AlertCircle aria-hidden />
      <span>No se pudo cargar: {msg}.</span>
      {reintentar && (
        <button type="button" className="btn texto" onClick={reintentar}>
          Reintentar
        </button>
      )}
    </div>
  );
}

/** Barra gris del tamaño del valor que todavía no llega (sin brillo animado). */
export function Esqueleto({ ancho = "100%", alto = 16 }: { ancho?: number | string; alto?: number }) {
  return <span className="esqueleto" style={{ display: "block", width: ancho, height: alto }} aria-hidden />;
}

/** Una sección con su regla de tinta encima. `tarjeta` la convierte en la única caja con borde de la pantalla. */
export function Panel({ titulo, der, children, className = "", cuerpo = true, tarjeta = false }: { titulo: ReactNode; der?: ReactNode; children: ReactNode; className?: string; cuerpo?: boolean; tarjeta?: boolean }) {
  return (
    <section className={`panel ${tarjeta ? "tarjeta" : ""} ${className}`}>
      <header>
        <h2>{titulo}</h2>
        {der && <div className="der">{der}</div>}
      </header>
      {cuerpo ? <div className="cuerpo">{children}</div> : children}
    </section>
  );
}
