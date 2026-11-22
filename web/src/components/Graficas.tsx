import { useEffect, useRef, useState } from "react";

/** Ancho real del contenedor, para dibujar el SVG a escala 1:1 (el texto no se deforma). */
function useAncho<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [ancho, setAncho] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setAncho(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, ancho];
}

/** Techo "redondo" del eje: 1, 2, 2,5 o 5 por potencia de diez, dividido en cuatro pasos. */
function techo(max: number): number {
  const v = Math.max(1, max) / 4;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return 4 * (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

interface Comun {
  etiquetas: string[];
  valores: (number | null)[];
  formato: (v: number) => string;
  descripcion: string;
  alto?: number;
  /** Cada cuántas etiquetas se escribe una en el eje x. */
  cada?: number;
}

const PAD = { izq: 44, der: 8, arr: 8, aba: 24 };

function Ejes({ ancho, alto, max, formato }: { ancho: number; alto: number; max: number; formato: (v: number) => string }) {
  const ih = alto - PAD.arr - PAD.aba;
  return (
    <>
      {[0, 1, 2, 3, 4].map((k) => {
        const y = PAD.arr + (ih * k) / 4;
        return (
          <g key={k}>
            <line x1={PAD.izq} x2={ancho - PAD.der} y1={y} y2={y} stroke="var(--color-rule)" strokeWidth={k === 4 ? 2 : 1} />
            <text x={PAD.izq - 8} y={y + 4} textAnchor="end">
              {formato((max * (4 - k)) / 4)}
            </text>
          </g>
        );
      })}
    </>
  );
}

/** Barras verticales desde cero. Una sola serie en el color que argumenta; `resaltar` pinta tramos en ámbar. */
export function Barras({ etiquetas, valores, formato, descripcion, alto = 200, cada, resaltar = [], color = "var(--color-accent)", colorResaltado = "var(--color-accent-2)" }: Comun & { resaltar?: number[]; color?: string; colorResaltado?: string }) {
  const [ref, ancho] = useAncho<HTMLDivElement>();
  const max = techo(Math.max(0, ...valores.map((v) => v ?? 0)));
  const n = valores.length;
  const iw = Math.max(0, ancho - PAD.izq - PAD.der);
  const ih = alto - PAD.arr - PAD.aba;
  const paso = n ? iw / n : 0;
  const grueso = Math.min(24, Math.max(2, paso - 3));
  const salto = cada ?? Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));
  return (
    <div ref={ref} className="grafica">
      {ancho > 0 && (
        <svg width={ancho} height={alto} viewBox={`0 0 ${ancho} ${alto}`} role="img" aria-label={descripcion}>
          <Ejes ancho={ancho} alto={alto} max={max} formato={formato} />
          {valores.map((v, i) => {
            const h = v ? (ih * v) / max : 0;
            const x = PAD.izq + i * paso + (paso - grueso) / 2;
            return (
              <g key={i}>
                {h > 0 && (
                  <rect x={x} y={PAD.arr + ih - h} width={grueso} height={h} fill={resaltar.includes(i) ? colorResaltado : color}>
                    <title>{`${etiquetas[i]}: ${formato(v ?? 0)}`}</title>
                  </rect>
                )}
                {i % salto === 0 && (
                  <text x={PAD.izq + i * paso + paso / 2} y={alto - 6} textAnchor="middle">
                    {etiquetas[i]}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
}

/** Una línea de 2 px; los tramos sin dato se saltan. `referencia` dibuja una meta en línea fina con su nombre. */
export function Linea({ etiquetas, valores, formato, descripcion, alto = 200, cada, referencia }: Comun & { referencia?: { valor: number; nombre: string } }) {
  const [ref, ancho] = useAncho<HTMLDivElement>();
  const max = techo(Math.max(referencia?.valor ?? 0, ...valores.map((v) => v ?? 0)));
  const n = valores.length;
  const iw = Math.max(0, ancho - PAD.izq - PAD.der);
  const ih = alto - PAD.arr - PAD.aba;
  const x = (i: number) => PAD.izq + (n <= 1 ? iw / 2 : (i * iw) / (n - 1));
  const y = (v: number) => PAD.arr + ih - (ih * v) / max;
  const salto = cada ?? Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));
  let d = "";
  let abierto = false;
  valores.forEach((v, i) => {
    if (v == null) { abierto = false; return; }
    d += `${abierto ? "L" : "M"}${x(i)},${y(v)}`;
    abierto = true;
  });
  const ultimo = valores.map((v, i) => (v == null ? -1 : i)).filter((i) => i >= 0).at(-1);
  return (
    <div ref={ref} className="grafica">
      {ancho > 0 && (
        <svg width={ancho} height={alto} viewBox={`0 0 ${ancho} ${alto}`} role="img" aria-label={descripcion}>
          <Ejes ancho={ancho} alto={alto} max={max} formato={formato} />
          {referencia && (
            <g>
              <line x1={PAD.izq} x2={ancho - PAD.der} y1={y(referencia.valor)} y2={y(referencia.valor)} stroke="var(--color-ink)" strokeWidth={1} />
              <text x={ancho - PAD.der} y={y(referencia.valor) - 6} textAnchor="end" style={{ fill: "var(--color-ink)" }}>
                {referencia.nombre}
              </text>
            </g>
          )}
          <path d={d} fill="none" stroke="var(--color-accent)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {ultimo != null && valores[ultimo] != null && <circle cx={x(ultimo)} cy={y(valores[ultimo]!)} r={3.5} fill="var(--color-accent)" />}
          {etiquetas.map((e, i) =>
            i % salto === 0 ? (
              <text key={i} x={x(i)} y={alto - 6} textAnchor={i === 0 ? "start" : "middle"}>
                {e}
              </text>
            ) : null,
          )}
        </svg>
      )}
    </div>
  );
}
