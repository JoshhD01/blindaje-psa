import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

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
  /** Qué mide cada valor, para el detalle al pasar el cursor ("transacciones detenidas"). */
  unidad?: string;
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

/**
 * El punto elegido con el cursor, el dedo o las flechas del teclado: la gráfica dice la cifra exacta en vez de
 * dejar que el analista la estime contra el eje.
 */
function useSeleccion(n: number, xDe: (i: number) => number, ancho: number) {
  const [i, setI] = useState<number | null>(null);
  const indice = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) * ancho) / r.width;
    let mejor = 0;
    for (let k = 1; k < n; k++) if (Math.abs(xDe(k) - px) < Math.abs(xDe(mejor) - px)) mejor = k;
    return mejor;
  };
  const eventos = {
    tabIndex: 0,
    onPointerMove: (e: PointerEvent<SVGSVGElement>) => setI(indice(e)),
    onPointerDown: (e: PointerEvent<SVGSVGElement>) => setI(indice(e)),
    onPointerLeave: () => setI(null),
    onBlur: () => setI(null),
    onFocus: () => setI((v) => v ?? n - 1),
    onKeyDown: (e: KeyboardEvent<SVGSVGElement>) => {
      if (e.key === "ArrowRight") { e.preventDefault(); setI((v) => Math.min(n - 1, (v ?? -1) + 1)); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); setI((v) => Math.max(0, (v ?? n) - 1)); }
      else if (e.key === "Escape") setI(null);
    },
  };
  return [i, eventos] as const;
}

/** El cuadro con la cifra exacta, junto al punto y sin salirse de la gráfica. */
function Detalle({ x, ancho, etiqueta, valor, unidad }: { x: number; ancho: number; etiqueta: string; valor: string; unidad?: string }) {
  const derecha = x > ancho - 180;
  return (
    <div className="detalle-grafica" style={derecha ? { right: ancho - x + 12 } : { left: x + 12 }} role="status">
      <span className="muted">{etiqueta}</span>
      <strong className="num">{valor}</strong>
      {unidad && <span className="muted">{unidad}</span>}
    </div>
  );
}

/** Barras verticales desde cero. `resaltar` pinta tramos en otro color (ámbar por defecto). */
export function Barras({ etiquetas, valores, formato, descripcion, unidad, alto = 200, cada, resaltar = [], color = "var(--color-accent)", colorResaltado = "var(--color-accent-2)" }: Comun & { resaltar?: number[]; color?: string; colorResaltado?: string }) {
  const [ref, ancho] = useAncho<HTMLDivElement>();
  const max = techo(Math.max(0, ...valores.map((v) => v ?? 0)));
  const n = valores.length;
  const iw = Math.max(0, ancho - PAD.izq - PAD.der);
  const ih = alto - PAD.arr - PAD.aba;
  const paso = n ? iw / n : 0;
  const grueso = Math.min(24, Math.max(2, paso - 3));
  const salto = cada ?? Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));
  const centro = (i: number) => PAD.izq + i * paso + paso / 2;
  const [sel, eventos] = useSeleccion(n, centro, ancho);
  return (
    <div ref={ref} className="grafica">
      {ancho > 0 && (
        <svg width={ancho} height={alto} viewBox={`0 0 ${ancho} ${alto}`} role="img" aria-label={`${descripcion}. Usa las flechas para leer cada valor.`} {...eventos}>
          <Ejes ancho={ancho} alto={alto} max={max} formato={formato} />
          {sel != null && <rect x={PAD.izq + sel * paso} y={PAD.arr} width={paso} height={ih} fill="var(--color-paper-2)" />}
          {valores.map((v, i) => {
            const h = v ? (ih * v) / max : 0;
            return (
              <g key={i}>
                {h > 0 && <rect x={PAD.izq + i * paso + (paso - grueso) / 2} y={PAD.arr + ih - h} width={grueso} height={h} fill={resaltar.includes(i) ? colorResaltado : color} />}
                {i % salto === 0 && (
                  <text x={centro(i)} y={alto - 6} textAnchor="middle">
                    {etiquetas[i]}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      )}
      {sel != null && <Detalle x={centro(sel)} ancho={ancho} etiqueta={etiquetas[sel]} valor={formato(valores[sel] ?? 0)} unidad={unidad} />}
    </div>
  );
}

/**
 * Una línea de 2 px con un punto en cada tramo; los tramos sin dato se saltan. `referencia` dibuja una meta en línea
 * fina con su nombre. Al pasar el cursor (o con las flechas) muestra la cifra exacta del punto.
 */
export function Linea({ etiquetas, valores, formato, descripcion, unidad, alto = 200, cada, referencia, puntos = true }: Comun & { referencia?: { valor: number; nombre: string }; puntos?: boolean }) {
  const [ref, ancho] = useAncho<HTMLDivElement>();
  const max = techo(Math.max(referencia?.valor ?? 0, ...valores.map((v) => v ?? 0)));
  const n = valores.length;
  const iw = Math.max(0, ancho - PAD.izq - PAD.der - 8);
  const ih = alto - PAD.arr - PAD.aba;
  const x = (i: number) => PAD.izq + 8 + (n <= 1 ? iw / 2 : (i * iw) / (n - 1));
  const y = (v: number) => PAD.arr + ih - (ih * v) / max;
  const salto = cada ?? Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));
  const [sel, eventos] = useSeleccion(n, x, ancho);
  let d = "";
  let abierto = false;
  valores.forEach((v, i) => {
    if (v == null) { abierto = false; return; }
    d += `${abierto ? "L" : "M"}${x(i)},${y(v)}`;
    abierto = true;
  });
  const valorSel = sel != null ? valores[sel] : null;
  return (
    <div ref={ref} className="grafica">
      {ancho > 0 && (
        <svg width={ancho} height={alto} viewBox={`0 0 ${ancho} ${alto}`} role="img" aria-label={`${descripcion}. Usa las flechas para leer cada valor.`} {...eventos}>
          <Ejes ancho={ancho} alto={alto} max={max} formato={formato} />
          {referencia && (
            <g>
              <line x1={PAD.izq} x2={ancho - PAD.der} y1={y(referencia.valor)} y2={y(referencia.valor)} stroke="var(--color-ink)" strokeWidth={1} />
              <text x={ancho - PAD.der} y={y(referencia.valor) - 6} textAnchor="end" style={{ fill: "var(--color-ink)" }}>
                {referencia.nombre}
              </text>
            </g>
          )}
          {sel != null && <line x1={x(sel)} x2={x(sel)} y1={PAD.arr} y2={PAD.arr + ih} stroke="var(--color-ink)" strokeWidth={1} />}
          <path d={d} fill="none" stroke="var(--color-accent)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {valores.map((v, i) =>
            v == null || (!puntos && i !== sel) ? null : (
              <circle key={i} cx={x(i)} cy={y(v)} r={i === sel ? 5 : 3} fill={i === sel ? "var(--color-accent)" : "var(--color-paper)"} stroke="var(--color-accent)" strokeWidth={2} />
            ),
          )}
          {etiquetas.map((e, i) =>
            i % salto === 0 ? (
              <text key={i} x={x(i)} y={alto - 6} textAnchor={i === 0 ? "start" : "middle"}>
                {e}
              </text>
            ) : null,
          )}
        </svg>
      )}
      {sel != null && valorSel != null && <Detalle x={x(sel)} ancho={ancho} etiqueta={etiquetas[sel]} valor={formato(valorSel)} unidad={unidad} />}
    </div>
  );
}
