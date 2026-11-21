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
from blindaje.rules import RULE_TEXT  # noqa: E402

st.set_page_config(page_title="BLINDAJE PSA · Analistas", page_icon="🛡️", layout="wide")

# Operaciones sintéticas de pruebas y demos: no deben mezclarse con la cola real
PREFIJOS_PRUEBA = ("PRUEBA-%", "DEMO-%")
# Una regla dura detuvo la operación aunque el modelo diera poca probabilidad: para ordenar la cola se usa
# al menos este valor (si no, los casos de lista restrictiva o SIM swap quedarían al fondo).
PISO_RIESGO_REGLAS = 0.5

OPERACIONES = {"transferencia_inmediata": "Transferencia inmediata", "pago_qr": "Pago QR",
               "retiro_corresponsal": "Retiro en corresponsal", "retiro_cajero": "Retiro en cajero",
               "pago_servicios": "Pago de servicios", "recarga_celular": "Recarga de celular",
               "compra_tarjeta_virtual": "Compra con tarjeta virtual"}
MODALIDADES = {"cuenta_mula": "Cuenta mula", "engano_qr": "Engaño con QR", "ingenieria_social": "Ingeniería social",
               "sim_swapping": "SIM swap", "toma_de_cuenta": "Toma de cuenta"}
DECISIONES = {"aprobar": "Aprobar", "desafiar": "Desafiar", "retener": "Retener", "rechazar": "Rechazar"}
# Nombre legible de cada variable del modelo (blindaje/model.py · MODEL_FEATURES)
VARIABLES = {
    "log_monto": "monto (escala log)", "hora": "hora del día", "madrugada": "operación de madrugada",
    "destino_nuevo": "destino nuevo para el cliente", "dispositivo_nuevo": "dispositivo nuevo",
    "cambio_clave_24h": "cambio de clave en 24 h", "cambio_sim_48h": "cambio de SIM en 48 h",
    "ip_departamento_distinto": "IP en un departamento distinto al habitual",
    "log_antiguedad_cuenta": "antigüedad de la cuenta", "ratio_monto_saldo": "monto / saldo",
    "monto_vs_mediana": "monto frente a la mediana del cliente", "monto_vs_p95": "monto frente al p95 del cliente",
    "log_n_historial": "operaciones previas del cliente", "n_ops_10m": "operaciones en 10 min",
    "n_salidas_1h": "salidas en 1 h", "n_salidas_24h": "salidas en 24 h",
    "log_acumulado_salidas_24h": "monto acumulado de salidas en 24 h", "destinos_nuevos_24h": "destinos nuevos en 24 h",
    "destinos_distintos_1h": "destinos distintos en 1 h", "fallidos_1h": "ingresos fallidos en 1 h",
    "fallidos_24h": "ingresos fallidos en 24 h", "min_desde_registro_disp": "minutos desde el registro del dispositivo",
    "min_desde_cambio_clave": "minutos desde el cambio de clave", "min_desde_cambio_sim": "minutos desde el cambio de SIM",
    "dispositivos_7d": "dispositivos usados en 7 días", "dispositivo_conocido": "dispositivo conocido",
    "secuencia_toma_cuenta": "secuencia de toma de cuenta", "dest_remitentes_24h": "remitentes del destino en 24 h",
    "dest_remitentes_7d": "remitentes del destino en 7 días",
    "dest_victimas_nuevas_24h": "víctimas nuevas del destino en 24 h",
    "dest_es_cuenta_yuma": "destino es cuenta Yuma", "dest_log_antiguedad": "antigüedad del destino",
    "origen_log_entradas_24h": "entradas del cliente en 24 h", "origen_remitentes_24h": "remitentes del cliente en 24 h",
    "ratio_salida_entradas": "salida / entradas recientes (mula)", "dest_en_lista": "destino en lista restrictiva",
    "anomalia_iforest": "anomalía (Isolation Forest)",
}


def nombre_variable(v: str) -> str:
    if v in VARIABLES:
        return VARIABLES[v]
    if v.startswith("op_"):
        return "operación: " + OPERACIONES.get(v[3:], v[3:])
    if v.startswith("dest_tipo_"):
        return "tipo de destino: " + v[10:].replace("_", " ")
    return v


COLOR_SUBE, COLOR_BAJA = "#e5484d", "#30a46c"
COLOR_ACTUAL, COLOR_BLINDAJE = "#8b8d98", "#3e93de"


def miles(v) -> str:
    return f"{float(v):,.0f}".replace(",", ".")


def dec(v, nd: int | None = None) -> str:
    """Número con coma decimal (es-CO): 99.98 → '99,98'."""
    t = f"{float(v):.{nd}f}" if nd is not None else f"{v}"
    return t.replace(".", ",")


def cop(v) -> str:
    return "$ " + miles(v)


def fecha(ts) -> str:
    return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M") if ts else ""


# ───────────────────────────── acceso a la bitácora ─────────────────────────────

@st.cache_resource
def get_sink():
    return make_sink()


sink = get_sink()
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


def filtro_pruebas(col: str, incluir: bool) -> tuple[str, tuple]:
    if incluir:
        return "", ()
    return "".join(f" AND {col} NOT LIKE ?" for _ in PREFIJOS_PRUEBA), PREFIJOS_PRUEBA


def avisar(tipo: str, msg: str) -> None:
    """Guarda el mensaje para mostrarlo después del st.rerun() (si no, se pierde)."""
    st.session_state.setdefault("avisos", []).append((tipo, msg))


def mostrar_avisos() -> None:
    for tipo, msg in st.session_state.pop("avisos", []):
        getattr(st, tipo)(msg)


def etiquetar(row: dict, etiqueta: str, analista: str, bloqueo: bool, nota: str) -> None:
    execute("INSERT INTO etiquetas (id_transaccion, etiqueta, analista, bloqueo_cuenta, nota, creado_en) "
            "VALUES (?, ?, ?, ?, ?, ?)", (row["id_transaccion"], etiqueta, analista, int(bloqueo), nota, time.time()))
    if etiqueta == "legitima":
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

def grafica_contribuciones(contrib: dict, n: int = 12) -> alt.Chart:
    s = pd.Series(contrib, dtype=float)
    s = s[s != 0].reindex(s.abs().sort_values(ascending=False).index).head(n)
    df = pd.DataFrame({"variable": [nombre_variable(v) for v in s.index], "codigo": s.index,
                       "contribucion": s.values})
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
    c[0].metric("Decisión", DECISIONES.get(r["decision"], r["decision"]))
    c[1].metric("Probabilidad de fraude (modelo)", f"{dec(float(r['puntaje']) * 100, 1)} %")
    c[2].metric("Latencia", f"{dec(r['latencia_ms'], 1)} ms")
    c[3].metric("Motor de reglas", "respondió" if int(r["reglas_ok"]) else "NO respondió")
    st.caption(f"Modelo {r['version_modelo']} · reglas {r['version_reglas']} · operación del {r['fecha_hora']}")
    reglas = json.loads(r["reglas"] or "[]")
    st.markdown("**Razones**\n" + "\n".join(f"- {x}" for x in json.loads(r["razones"])))
    st.markdown("**Reglas activadas**\n" + ("\n".join(f"- `{x}` · {RULE_TEXT.get(x, '')}" for x in reglas)
                                           if reglas else "- ninguna (decidió el modelo)"))
    contrib = json.loads(r.get("contribuciones") or "{}")
    if contrib:
        st.markdown("**Qué pesó en el modelo**")
        st.altair_chart(grafica_contribuciones(contrib), width="stretch")
    variables = json.loads(r.get("variables") or "{}")
    if variables:
        with st.expander("Variables completas"):
            st.dataframe(pd.DataFrame({"variable": [nombre_variable(v) for v in variables],
                                       "código": list(variables), "valor": list(variables.values())}),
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
    filtro, params = filtro_pruebas("d.id_transaccion", incluir_pruebas)
    try:
        cola = query(
            "SELECT d.id_transaccion, d.fecha_hora, d.id_cliente, d.id_destino, d.tipo_operacion, d.monto_cop, "
            "d.decision, d.puntaje, d.razones, d.reglas FROM decisiones d "
            "LEFT JOIN etiquetas e ON e.id_transaccion = d.id_transaccion "
            "WHERE d.decision IN ('retener', 'rechazar') AND e.id IS NULL" + filtro, params)
        filtro_e, params_e = filtro_pruebas("id_transaccion", incluir_pruebas)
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
        cola["reglas_l"] = cola["reglas"].map(lambda s: json.loads(s or "[]"))
        cola["origen"] = cola["reglas_l"].map(lambda rg: "con reglas" if rg else "solo modelo")
        riesgo_cola = cola["puntaje"].where(cola["reglas_l"].map(len) == 0,
                                            cola["puntaje"].clip(lower=PISO_RIESGO_REGLAS))
        cola["prioridad"] = riesgo_cola * cola["monto_cop"]
        cola["razones_txt"] = cola["razones"].map(lambda s: " · ".join(json.loads(s)))
        cola["operacion"] = cola["tipo_operacion"].map(lambda t: OPERACIONES.get(t, t))
        cola["decision_txt"] = cola["decision"].map(DECISIONES)

        with st.expander("Filtros", expanded=False):
            f = st.columns([1, 2, 1, 2])
            f_dec = f[0].multiselect("Decisión", ["Retener", "Rechazar"], default=["Retener", "Rechazar"])
            f_op = f[1].multiselect("Tipo de operación", sorted(cola["operacion"].unique()))
            f_monto = f[2].number_input("Monto mínimo (COP)", min_value=0, step=100_000, value=0)
            f_txt = f[3].text_input("Buscar id, cliente o destino").strip().upper()
            f_origen = st.radio("Origen de la decisión", ["todos", "solo modelo", "con reglas"], horizontal=True,
                                help="«con reglas»: además del modelo se activó al menos una regla dura.")
        vista = cola[cola["decision_txt"].isin(f_dec) & (cola["monto_cop"] >= f_monto)]
        if f_op:
            vista = vista[vista["operacion"].isin(f_op)]
        if f_txt:
            vista = vista[vista[["id_transaccion", "id_cliente", "id_destino"]]
                          .apply(lambda c: c.str.upper().str.contains(f_txt, regex=False)).any(axis=1)]
        if f_origen != "todos":
            vista = vista[vista["origen"] == f_origen]
        vista = vista.sort_values("prioridad", ascending=False).reset_index(drop=True)

        st.caption(f"Mostrando {miles(len(vista))} de {miles(len(cola))} casos, ordenados por monto en riesgo "
                   f"(probabilidad × monto; si una regla detuvo la operación se toma al menos "
                   f"{PISO_RIESGO_REGLAS * 100:.0f} %). Marca la casilla de una fila para revisarla.")
        if vista.empty:
            st.info("Ningún caso cumple los filtros.")
        else:
            tabla = vista[["fecha_hora", "id_transaccion", "operacion", "monto_cop", "decision_txt", "puntaje",
                           "origen", "razones_txt"]]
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
            for rz in json.loads(row["razones"]):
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
        conteo = sb.get("decisiones_blindaje") or sb.get("decisiones_escudo") or {}
        if conteo:
            st.caption("Decisiones: " + " · ".join(f"{DECISIONES.get(k, k)} {miles(v)}"
                                                   for k, v in sorted(conteo.items(), key=lambda kv: -kv[1])))
        st.caption(sb.get("nota", ""))
        if sb.get("transacciones_decididas", 0) < 40_000:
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
