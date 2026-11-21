import { useEffect, useRef } from "react";
import "../lib/charts.js";

// charts.js (tasteskill) dibuja SVG con las reglas de las pantallas de aplicación y registra window.Charts.
// Él mismo se redibuja al cambiar el ancho; este envoltorio solo redibuja cuando cambian los datos o el tema.
type DibujoCharts = (el: HTMLElement, datos: unknown) => unknown;
declare global {
  interface Window {
    Charts: Record<string, DibujoCharts>;
  }
}

interface Props {
  tipo: "bars" | "line";
  /** Opciones de charts.js (labels, values/series, format, reference, height…). */
  datos: Record<string, unknown>;
  /** Cambia cuando cambian los datos: decide cuándo redibujar (las funciones de formato no se comparan). */
  clave: string;
  etiqueta: string;
}

export function Grafica({ tipo, datos, clave, etiqueta }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const ultimos = useRef(datos);
  ultimos.current = datos;

  useEffect(() => {
    const cont = ref.current;
    if (!cont) return;
    const dibujar = () => {
      // Un nodo nuevo por dibujo: los observadores de tamaño del dibujo anterior quedan en un nodo suelto.
      const lienzo = document.createElement("div");
      cont.replaceChildren(lienzo);
      window.Charts[tipo](lienzo, ultimos.current);
    };
    dibujar();
    const tema = new MutationObserver(dibujar);
    tema.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => tema.disconnect();
  }, [tipo, clave]);

  return <div ref={ref} className="grafica" role="img" aria-label={etiqueta} />;
}
