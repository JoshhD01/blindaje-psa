"""Consola de analistas de BLINDAJE PSA (Streamlit).

    streamlit run console/app.py

- Cola de operaciones retenidas o rechazadas, ordenada por monto en riesgo, con filtros y sus razones.
- Cada decisión del analista queda como etiqueta (tabla `etiquetas`) para reentrenar.
- Fraude confirmado: el destino entra a la lista restrictiva de la API.
- Bloquear la cuenta exige confirmación explícita: el bloqueo definitivo siempre lo decide una persona.
- Auditoría: reconstruye cualquier decisión con sus variables, contribuciones y versiones.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

import altair as alt
import httpx
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blindaje import config  # noqa: E402
from blindaje.audit import SqliteSink, make_sink  # noqa: E402
from blindaje.cola import (  # noqa: E402
    DECISIONES,
    MODALIDADES,
    OPERACIONES,
    cop,
    dec,
    filtrar,
    filtro_sql_pruebas,
    miles,
    precision_reglas,
    preparar,
)
from blindaje.rules import RULE_TEXT  # noqa: E402
from blindaje.variables import etiqueta, nombre, valor  # noqa: E402

st.set_page_config(page_title="BLINDAJE PSA · Analistas", page_icon="🛡️", layout="wide")

COLOR_SUBE, COLOR_BAJA = "#e5484d", "#30a46c"
COLOR_ACTUAL, COLOR_BLINDAJE = "#8b8d98", "#3e93de"


def fecha(ts) -> str:
    return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M") if ts else ""


# ───────────────────────────── acceso a la bitácora ─────────────────────────────

@st.cache_resource
def get_sink(backend: str, ruta: str):
    """Una conexión por bitácora configurada (la ruta entra en la llave del caché)."""
    return make_sink(backend)


sink = get_sink(config.AUDIT_BACKEND, str(config.SQLITE_PATH))
PH = "?" if isinstance(sink, SqliteSink) else "%s"


def query(sql: str, params=()) -> pd.DataFrame:
    con = sink.connect()
    try:
        cur = con.cursor()
        cur.execute(sql.replace("?", PH), params)
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        con.close()


def execute(sql: str, params=()) -> None:
    con = sink.connect()
    try:
        con.cursor().execute(sql.replace("?", PH), params)
        con.commit()
    finally:
        con.close()


def avisar(tipo: str, msg: str) -> None:
    """Guarda el mensaje para mostrarlo después del st.rerun() (si no, se pierde)."""
    st.session_state.setdefault("avisos", []).append((tipo, msg))


def mostrar_avisos() -> None:
    for tipo, msg in st.session_state.pop("avisos", []):
        getattr(st, tipo)(msg)


def etiquetar(row: dict, etiqueta_: str, analista: str, bloqueo: bool, nota: str) -> None:
    execute("INSERT INTO etiquetas (id_transaccion, etiqueta, analista, bloqueo_cuenta, nota, creado_en) "
            "VALUES (?, ?, ?, ?, ?, ?)", (row["id_transaccion"], etiqueta_, analista, int(bloqueo), nota, time.time()))
    if etiqueta_ == "legitima":
        avisar("success", f"{row['id_transaccion']} liberada. La etiqueta queda para reentrenar.")
        return
    try:
        httpx.post(f"{config.API_URL}/v1/lista", json={"destino": row["id_destino"]}, timeout=2).raise_for_status()
        avisar("success", f"{row['id_transaccion']}: fraude confirmado. El destino {row['id_destino']} "
                          "entra a la lista restrictiva.")
    except httpx.HTTPError:
        avisar("warning", f"Fraude confirmado, pero la API no respondió en {config.API_URL}: el destino "
                          f"{row['id_destino']} entrará a la lista en la próxima carga del estado.")
    if bloqueo:
        avisar("error", f"Cuenta {row['id_cliente']} marcada para bloqueo por {analista}.")


# ───────────────────────────── gráficas ─────────────────────────────

def grafica_contribuciones(contrib: dict, variables: dict, n: int = 12) -> alt.Chart:
    """SHAP con el valor de cada variable: "destino nuevo para el cliente = no" (D1-03)."""
    s = pd.Series(contrib, dtype=float)
    s = s[s != 0].reindex(s.abs().sort_values(ascending=False).index).head(n)
    df = pd.DataFrame({"variable": [etiqueta(v, variables[v]) if v in variables else nombre(v) for v in s.index],
                       "codigo": s.index, "contribucion": s.values})
    df["efecto"] = df["contribucion"].map(lambda v: "sube el riesgo" if v > 0 else "baja el riesgo")
    return (alt.Chart(df).mark_bar()
            .encode(y=alt.Y("variable:N", sort=list(df["variable"]), title=None,
                            axis=alt.Axis(labelLimit=320, labelOverlap=False, labelFontSize=12)),
                    x=alt.X("contribucion:Q", title="Contribución (SHAP, escala logit)"),
                    color=alt.Color("efecto:N", title=None, legend=alt.Legend(orient="top"),
                                    scale=alt.Scale(domain=["sube el riesgo", "baja el riesgo"],
                                                    range=[COLOR_SUBE, COLOR_BAJA])),
                    tooltip=["variable", "codigo", alt.Tooltip("contribucion:Q", format="+.3f"), "efecto"])
            .properties(height=alt.Step(30)))


def grafica_modalidades(base: dict, nuevo: dict) -> alt.Chart:
    filas = [{"Modalidad": MODALIDADES.get(k, k), "Sistema": s, "Detectado": v}
             for s, d in (("Motor actual", base), ("BLINDAJE PSA", nuevo)) for k, v in d.items()]
    df = pd.DataFrame(filas)
    enc = dict(x=alt.X("Modalidad:N", title=None, axis=alt.Axis(labelAngle=0, labelLimit=160)),
               xOffset=alt.XOffset("Sistema:N", sort=["Motor actual", "BLINDAJE PSA"]),
               y=alt.Y("Detectado:Q", title="% del fraude detectado", scale=alt.Scale(domain=[0, 110])))
    barras = alt.Chart(df).mark_bar().encode(
        **enc, color=alt.Color("Sistema:N", title=None, legend=alt.Legend(orient="top"),
                               scale=alt.Scale(domain=["Motor actual", "BLINDAJE PSA"],
                                               range=[COLOR_ACTUAL, COLOR_BLINDAJE])),
        tooltip=["Modalidad", "Sistema", alt.Tooltip("Detectado:Q", format=".1f")])
    textos = alt.Chart(df).mark_text(dy=-8, fontSize=12, color="#c8c9cf").encode(
        **enc, text=alt.Text("Detectado:Q", format=".0f"))
    return (barras + textos).properties(height=320)


def detalle_decision(r: dict) -> None:
    """Explicación completa de una decisión de la bitácora."""
    c = st.columns(4)
    nivel = r.get("nivel_modelo")
    c[0].metric("Decisión", DECISIONES.get(r["decision"], r["decision"]),
                help=f"El modelo solo: {DECISIONES.get(nivel, 'sin dato')}" if isinstance(nivel, str) else None)
    c[1].metric("Probabilidad de fraude (modelo)", f"{dec(float(r['puntaje']) * 100, 1)} %")
    c[2].metric("Latencia", f"{dec(r['latencia_ms'], 1)} ms")
    c[3].metric("Motor de reglas", "respondió" if int(r["reglas_ok"]) else "NO respondió")
    st.caption(f"Modelo {r['version_modelo']} · reglas {r['version_reglas']} · operación del {r['fecha_hora']}")
    reglas = json.loads(r["reglas"] or "[]")
    st.markdown("**Razones**\n" + "\n".join(f"- {x}" for x in json.loads(r["razones"])))
    st.markdown("**Reglas activadas**\n" + ("\n".join(f"- `{x}` · {RULE_TEXT.get(x, '')}" for x in reglas)
                                           if reglas else "- ninguna (decidió el modelo)"))
    contrib = json.loads(r.get("contribuciones") or "{}")
    variables = json.loads(r.get("variables") or "{}")
    if contrib:
        st.markdown("**Qué pesó en el modelo**")
        st.caption("Cada barra es una variable con su valor en esta operación. Rojo: ese valor sube el riesgo; "
                   "verde: lo baja (por ejemplo, «destino nuevo = no» baja el riesgo porque el destino ya era "
                   "conocido).")
        st.altair_chart(grafica_contribuciones(contrib, variables), width="stretch")
    if variables:
        with st.expander("Variables completas"):
            st.dataframe(pd.DataFrame({"variable": [nombre(v) for v in variables],
                                       "valor": [valor(v, x) for v, x in variables.items()],
                                       "código": list(variables), "valor crudo": list(variables.values())}),
                         hide_index=True, width="stretch")


# ───────────────────────────── página ─────────────────────────────

st.title("🛡️ BLINDAJE PSA · Consola de analistas")
analista = st.sidebar.text_input("Analista", value="analista_1").strip()
if not analista:
    st.sidebar.error("Escribe tu usuario: cada etiqueta queda a nombre de un analista.")
incluir_pruebas = st.sidebar.toggle("Incluir operaciones de prueba", value=False,
                                    help="Operaciones PRUEBA-* (probar_casos.py) y DEMO-* (ejemplos).")
st.sidebar.caption("Datos sintéticos del caso Yuma Pay (organización ficticia). Sin umbrales ni reglas reales.")
mostrar_avisos()

tab_cola, tab_ind, tab_aud = st.tabs(["Cola priorizada", "Indicadores", "Auditoría de una decisión"])

with tab_cola:
    filtro, params = filtro_sql_pruebas("d.id_transaccion", incluir_pruebas)
    try:
        cola = query(
            "SELECT d.id_transaccion, d.fecha_hora, d.id_cliente, d.id_destino, d.tipo_operacion, d.monto_cop, "
            "d.decision, d.nivel_modelo, d.puntaje, d.razones, d.reglas FROM decisiones d "
            "LEFT JOIN etiquetas e ON e.id_transaccion = d.id_transaccion "
            "WHERE d.decision IN ('retener', 'rechazar') AND e.id IS NULL" + filtro, params)
        filtro_e, params_e = filtro_sql_pruebas("id_transaccion", incluir_pruebas)
        resueltos = query("SELECT etiqueta, SUM(bloqueo_cuenta) AS bloqueos, COUNT(*) AS n FROM etiquetas "
                          "WHERE 1=1" + filtro_e + " GROUP BY etiqueta", params_e)
    except Exception as e:  # noqa: BLE001 — base vacía o sin crear
        st.info(f"Todavía no hay decisiones en la bitácora ({e}). Corre la API y el puente al sandbox.")
        cola, resueltos = pd.DataFrame(), pd.DataFrame(columns=["etiqueta", "bloqueos", "n"])

    r = {row.etiqueta: row for row in resueltos.itertuples()}
    m = st.columns(4)
    m[0].metric("Pendientes", miles(len(cola)))
    m[1].metric("Fraude confirmado", int(r["fraude_confirmado"].n) if "fraude_confirmado" in r else 0)
    m[2].metric("Legítimas liberadas", int(r["legitima"].n) if "legitima" in r else 0)
    m[3].metric("Cuentas para bloqueo", int(r["fraude_confirmado"].bloqueos or 0) if "fraude_confirmado" in r else 0)

    if cola.empty:
        st.success("No hay casos pendientes. 🎉")
    else:
        precision = precision_reglas(config.MODELS_DIR)
        cola = preparar(cola, precision)

        with st.expander("Filtros", expanded=False):
            f = st.columns([1, 2, 1, 2])
            f_dec = f[0].multiselect("Decisión", ["Retener", "Rechazar"], default=["Retener", "Rechazar"])
            f_op = f[1].multiselect("Tipo de operación", sorted(cola["operacion"].unique()))
            f_monto = f[2].number_input("Monto mínimo (COP)", min_value=0, step=100_000, value=0)
            f_txt = f[3].text_input("Buscar id, cliente o destino").strip()
            f_origen = st.radio("Origen de la decisión", ["todos", *sorted(cola["origen"].unique())],
                                horizontal=True,
                                help="«modelo»: el modelo solo la detenía · «reglas»: una regla dura la detuvo y "
                                     "el modelo no · «modelo y reglas»: ambos.")
        vista = filtrar(cola, f_dec, f_op, f_monto, f_txt, f_origen)
        pisos = ", ".join(f"{k} {dec(100 * v, 0)} %" for k, v in sorted(precision.items()))
        st.caption(f"Mostrando {miles(len(vista))} de {miles(len(cola))} casos, ordenados por monto en riesgo: "
                   "probabilidad × monto. Si una regla dura detuvo la operación, la probabilidad es al menos la "
                   "precisión de esa regla en validación" + (f" ({pisos})" if pisos else "")
                   + ". Marca la casilla de una fila para revisarla.")
        if vista.empty:
            st.info("Ningún caso cumple los filtros.")
        else:
            tabla = vista[["fecha_hora", "id_transaccion", "operacion", "monto_cop", "decision_txt", "nivel_txt",
                           "puntaje", "origen", "razones_txt"]]
            sel = st.dataframe(
                tabla.style.format({"monto_cop": cop}), on_select="rerun",
                key=f"cola_{hash((tuple(f_dec), tuple(f_op), f_monto, f_txt, f_origen, incluir_pruebas, len(cola)))}",
                selection_mode="single-row", hide_index=True, width="stretch", height=420,
                column_config={
                    "fecha_hora": st.column_config.TextColumn("Fecha y hora"),
                    "id_transaccion": st.column_config.TextColumn("Operación"),
                    "operacion": st.column_config.TextColumn("Tipo"),
                    "monto_cop": st.column_config.TextColumn("Monto (COP)"),
                    "decision_txt": st.column_config.TextColumn("Decisión"),
                    "nivel_txt": st.column_config.TextColumn(
                        "Nivel del modelo", help="Lo que el modelo decidía solo, antes de las reglas duras"),
                    "puntaje": st.column_config.ProgressColumn("Prob. de fraude", min_value=0, max_value=1,
                                                               format="percent"),
                    "origen": st.column_config.TextColumn("Origen"),
                    "razones_txt": st.column_config.TextColumn("Razones", width="large"),
                })
            filas = sel.selection.rows if sel and sel.selection else []
            row = vista.iloc[filas[0] if filas and filas[0] < len(vista) else 0].to_dict()
            sid = row["id_transaccion"]

            st.divider()
            st.subheader(f"{sid} · {OPERACIONES.get(row['tipo_operacion'], row['tipo_operacion'])} · "
                         f"{cop(row['monto_cop'])} → {row['decision'].upper()}")
            st.write(f"Cliente `{row['id_cliente']}` → destino `{row['id_destino']}` · {row['fecha_hora']} · "
                     f"probabilidad de fraude {dec(row['puntaje'] * 100, 1)} % · origen: {row['origen']}")
            for rz in row["razones_l"]:
                st.markdown(f"- {rz}")
            with st.expander("¿Por qué? (auditoría completa)"):
                d = query("SELECT * FROM decisiones WHERE id_transaccion = ?", (sid,))
                if not d.empty:
                    detalle_decision(d.iloc[0].to_dict())

            nota = st.text_input("Nota (opcional)", key=f"nota_{sid}")
            bloquear = st.checkbox(f"Bloquear también la cuenta del cliente {row['id_cliente']}", key=f"blk_{sid}")
            confirmado = True
            if bloquear:
                confirmado = st.checkbox("Confirmo que contacté al cliente o tengo evidencia suficiente para "
                                         "bloquear la cuenta (el bloqueo solo lo decide un analista)",
                                         key=f"conf_{sid}")
            b1, b2 = st.columns(2)
            if b1.button("✅ Legítima: liberar", key=f"lib_{sid}", disabled=not analista or bloquear,
                         width="stretch"):
                etiquetar(row, "legitima", analista, False, nota)
                st.rerun()
            texto_fraude = "⛔ Fraude confirmado + bloquear cuenta" if bloquear else "🚨 Fraude confirmado"
            if b2.button(texto_fraude, key=f"fr_{sid}", type="primary", width="stretch",
                         disabled=not analista or not confirmado):
                etiquetar(row, "fraude_confirmado", analista, bloquear, nota)
                st.rerun()

with tab_ind:
    rep_path, sb_path = config.MODELS_DIR / "report.json", config.MODELS_DIR / "sandbox_metrics.json"
    sb = json.loads(sb_path.read_text(encoding="utf-8")) if sb_path.exists() else None
    if rep_path.exists():
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        base, esc = rep["linea_base_motor_actual_prueba"], rep["blindaje_prueba"]
        # Se prefiere lo medido por el sandbox; el reporte offline redondea (p. ej. 99,98 → 100,0)
        fuente = sb if sb and sb.get("transacciones_decididas", 0) >= base["operaciones"] else esc["sandbox"]
        st.subheader("Septiembre–octubre (datos nunca vistos por el modelo)")
        tabla = pd.DataFrame({
            "Motor actual": [f"{dec(base['falsos_positivos_pct'])} %", f"{dec(base['fraude_detectado_pct'])} %",
                             f"{dec(base['monto_fraude_protegido_pct'])} %", miles(base['marcadas']),
                             "después de autorizar (lote 15 min)"],
            "BLINDAJE PSA": [f"{dec(fuente['falsos_positivos_pct'])} %", f"{dec(fuente['fraude_detectado_pct'])} %",
                             f"{dec(fuente['monto_fraude_protegido_pct'])} %",
                             miles(esc['solo_retener']['alertas_a_analista']),
                             "antes de autorizar"],
        }, index=["Falsos positivos", "Fraude detectado", "Monto de fraude protegido", "Alertas a analista",
                  "Momento de la decisión"])
        st.table(tabla)
        st.caption(f"Fraude detectado incluye desafiar (criterio del sandbox). Operaciones sin fricción: "
                   f"{dec(esc['friccion']['operaciones_sin_friccion_pct'])} % · legítimas desafiadas: "
                   f"{dec(esc['friccion']['legitimas_desafiadas_pct'])} % · legítimas retenidas: "
                   f"{dec(esc['friccion']['legitimas_retenidas_pct'])} %")
        st.markdown("**Fraude detectado por modalidad**")
        st.altair_chart(grafica_modalidades(base["por_modalidad_pct"], esc["por_modalidad_detectado_pct"]),
                        width="stretch")
    else:
        st.info("Falta models/report.json: corre `python -m blindaje.train`.")
    if sb:
        st.subheader("Medido por el sandbox de Yuma Pay")
        c = st.columns(4)
        c[0].metric("Operaciones decididas", miles(sb['transacciones_decididas']))
        c[1].metric("Fraude detectado", f"{dec(sb['fraude_detectado_pct'])} %",
                    help=f"{sb['fraudes_en_lo_decidido']} fraudes en lo decidido")
        c[2].metric("Falsos positivos", f"{dec(sb['falsos_positivos_pct'])} %")
        c[3].metric("Legítimas detenidas", f"{dec(sb['clientes_legitimos_bloqueados_pct'])} %")
        c = st.columns(4)
        c[0].metric("Monto de fraude protegido", f"{dec(sb['monto_fraude_protegido_pct'])} %")
        c[1].metric("Desafíos", miles(sb['desafios']))
        c[2].metric("Latencia p50", f"{dec(sb['latencia_ms_p50'])} ms")
        c[3].metric("Latencia p99", f"{dec(sb['latencia_ms_p99'])} ms", help="meta < 300 ms")
        conteo = sb.get("decisiones_blindaje", {})
        if conteo:
            st.caption("Decisiones: " + " · ".join(f"{DECISIONES.get(k, k)} {miles(v)}"
                                                   for k, v in sorted(conteo.items(), key=lambda kv: -kv[1])))
        st.caption(sb.get("nota", ""))
        if sb.get("corrida", "completa") != "completa" or sb.get("transacciones_decididas", 0) < 40_000:
            st.warning("Esta medición viene de una corrida corta (--limite). La evaluación completa de "
                       "septiembre–octubre son ~41.575 operaciones: `python -m blindaje.bridge`.")
        with st.expander("JSON completo"):
            st.json(sb)

with tab_aud:
    tid = st.text_input("Operación (id_transaccion)", placeholder="T00081518").strip().upper()
    if tid:
        d = query("SELECT * FROM decisiones WHERE id_transaccion = ?", (tid,))
        if d.empty:
            st.warning(f"{tid} no está en la bitácora.")
        else:
            r = d.iloc[0].to_dict()
            st.subheader(f"{tid} · {OPERACIONES.get(r['tipo_operacion'], r['tipo_operacion'])} · "
                         f"{cop(r['monto_cop'])}")
            st.write(f"Cliente `{r['id_cliente']}` → destino `{r['id_destino']}`")
            detalle_decision(r)
            et = query("SELECT etiqueta, analista, bloqueo_cuenta, nota, creado_en FROM etiquetas "
                       "WHERE id_transaccion = ? ORDER BY creado_en", (tid,))
            st.markdown("**Revisión humana**")
            if et.empty:
                st.caption("Sin revisión todavía." if r["decision"] in ("retener", "rechazar")
                           else "No requiere revisión (no fue retenida ni rechazada).")
            else:
                et["creado_en"] = et["creado_en"].map(fecha)
                et["bloqueo_cuenta"] = et["bloqueo_cuenta"].map(lambda b: "sí" if int(b) else "no")
                st.dataframe(et.rename(columns={"etiqueta": "Etiqueta", "analista": "Analista",
                                                "bloqueo_cuenta": "Bloqueo de cuenta", "nota": "Nota",
                                                "creado_en": "Fecha"}), hide_index=True, width="stretch")
