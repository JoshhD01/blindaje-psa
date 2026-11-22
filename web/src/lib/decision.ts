import type { Etiqueta } from "./api";

// Mismo criterio que blindaje/datos.py (LISTABLE_RE): solo cuentas y comercios entran a la lista restrictiva.
const LISTABLE = /^(C\d|EXT|COM)/;

export function entraALista(destino: string): boolean {
  return LISTABLE.test(destino);
}

export interface Borrador {
  analista: string;
  etiqueta: Etiqueta | null;
  bloquear: boolean;
  confirmo: boolean;
}

/** Si el analista puede guardar, por qué no, y el texto del botón. El bloqueo de cuenta exige fraude y confirmación. */
export function estadoDecision(b: Borrador): { puede: boolean; motivo: string | null; boton: string } {
  const motivo = !b.analista.trim()
    ? "Escribe tu usuario de analista en la franja de arriba."
    : !b.etiqueta
      ? "Elige si la operación es legítima o fraude."
      : b.bloquear && b.etiqueta !== "fraude_confirmado"
        ? "Solo se bloquea una cuenta con fraude confirmado."
        : b.bloquear && !b.confirmo
          ? "Confirma que tienes evidencia para bloquear la cuenta."
          : null;
  const boton = b.etiqueta === "legitima" ? "Liberar la operación" : b.bloquear ? "Confirmar fraude y bloquear cuenta" : "Confirmar fraude";
  return { puede: motivo === null, motivo, boton };
}
