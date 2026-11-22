import { decimal } from "../lib/formato";

interface Fila {
  etiqueta: string;
  contribucion: number;
}

/** Barras divergentes de SHAP: a la derecha lo que sube el riesgo, a la izquierda lo que lo baja. Una fila por
 *  variable con su valor ("destino nuevo para el cliente = no"), ordenadas por tamaño del efecto. */
export function Contribuciones({ filas }: { filas: Fila[] }) {
  const max = Math.max(0.01, ...filas.map((f) => Math.abs(f.contribucion)));
  if (!filas.length) return <p className="vacio">El modelo no registró contribuciones para esta operación.</p>;
  return (
    <div>
      <div className="mb-3 flex gap-5 small muted" aria-hidden>
        <span className="flex items-center gap-2">
          <span style={{ width: 10, height: 10, borderRadius: 0, background: "var(--color-accent-2)" }} /> sube el riesgo
        </span>
        <span className="flex items-center gap-2">
          <span style={{ width: 10, height: 10, borderRadius: 0, background: "var(--color-ink-2)" }} /> baja el riesgo
        </span>
      </div>
      <ul className="grid" style={{ listStyle: "none", margin: 0, padding: 0, gap: 4 }}>
        {filas.map((f) => {
          const sube = f.contribucion > 0;
          const ancho = `${(50 * Math.abs(f.contribucion)) / max}%`;
          return (
            <li key={f.etiqueta} className="shap-fila">
              <span className="recorta" title={f.etiqueta}>
                {f.etiqueta}
              </span>
              <span className="relative block" style={{ height: 14 }} aria-hidden>
                <span className="absolute" style={{ left: "50%", top: -4, bottom: -4, width: 1, background: "var(--color-ink)" }} />
                <span
                  className="absolute"
                  style={{
                    top: 0, height: 14, borderRadius: 0, width: ancho,
                    background: sube ? "var(--color-accent-2)" : "var(--color-ink-2)",
                    ...(sube ? { left: "50%" } : { right: "50%" }),
                  }}
                />
              </span>
              <span className="num text-right small" style={{ color: "var(--color-ink)", fontWeight: sube ? 800 : 400 }}>
                {sube ? "+" : "−"}
                {decimal(Math.abs(f.contribucion), 2)}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
