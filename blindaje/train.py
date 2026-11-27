"""Entrenamiento de BLINDAJE PSA con split temporal (sin información del futuro).

    python -m blindaje.train [--target-precision 0.55] [--challenge-budget 0.03]

1. Recorre el histórico en orden de tiempo y calcula las variables (blindaje/replay.py).
2. Isolation Forest aprende lo normal (entrenamiento may–jul) y aporta un puntaje de anomalía.
3. XGBoost aprende de los fraudes confirmados: número de árboles elegido con julio como validación
   interna y luego reentrenado con may–jul. Calibración isotónica con agosto.
4. Umbrales elegidos en agosto: RETENER = máximo fraude detectado con precisión >= objetivo;
   DESAFIAR = la franja siguiente hasta que las legítimas desafiadas (modelo + reglas) llenen el presupuesto.

El modelo oficial se entrena en la imagen Docker (plataforma de referencia): Windows y Linux no dan el mismo modelo
bit a bit (punto flotante de cada plataforma), así que las cifras oficiales salen de un solo lugar (D2-12):
    docker compose --profile app run --rm preparar python -m blindaje.preparar --forzar
5. Mide septiembre–octubre (nunca visto) contra el motor actual en la misma ventana -> models/report.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from datetime import datetime

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.ensemble import IsolationForest
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score

from blindaje import config
from blindaje.baseline import baseline_report, indicadores
from blindaje.datos import load_all, split_masks, to_epoch
from blindaje.decision import ORDEN, combine
from blindaje.fairness import audit
from blindaje.features import FEATURE_INDEX
from blindaje.model import MODEL_FEATURES, add_anomaly
from blindaje.replay import build_features
from blindaje.rules import RULE_TEXT, USED_FEATURES, evaluate_rules, load_rule_data
from blindaje.simulacion import guardar as guardar_simulacion

AVISO_REFERENCIA = ("El modelo oficial (las cifras del pitch) se entrena en la imagen Docker: "
                    "docker compose --profile app run --rm preparar python -m blindaje.preparar --forzar")


def plataforma() -> dict:
    """Dónde se entrenó: Windows y Linux no dan el mismo modelo bit a bit; el oficial es el del contenedor (D2-12)."""
    return {"so": f"{platform.system()} {platform.machine()}", "python": platform.python_version(),
            "xgboost": xgb.__version__, "contenedor": config.EN_CONTENEDOR}


XGB_PARAMS = {
    "objective": "binary:logistic", "eval_metric": "aucpr", "eta": 0.05, "max_depth": 5,
    "min_child_weight": 2, "subsample": 0.8, "colsample_bytree": 0.8, "lambda": 1.0, "nthread": 4, "seed": 7,
}


def pick_thresholds(raw: np.ndarray, y: np.ndarray, target_precision: float, budget: float,
                    rule_rank: np.ndarray | None = None) -> dict:
    """Umbrales sobre la probabilidad cruda, elegidos en agosto.

    RETENER: el corte más bajo cuya precisión aún llega a `target_precision`.
    DESAFIAR: el corte más bajo con el que las legítimas desafiadas, por el modelo **o por una regla**, no pasan de
    `budget` de las legítimas. Es lo mismo que mide la puerta de calidad en sep–oct. Antes el presupuesto se contaba
    sobre todas las operaciones y sin las reglas: agosto quedaba en 3,27 % y la puerta pasaba o fallaba según el ruido
    de la plataforma (D2-12). `rule_rank` es el ORDEN de la acción más estricta de las reglas en cada operación
    (0 = ninguna); sin él se calcula como si no hubiera reglas.
    """
    raw, y = np.asarray(raw, dtype=float), np.asarray(y).astype(bool)
    rank = np.zeros(len(raw), dtype=int) if rule_rank is None else np.asarray(rule_rank, dtype=int)
    order = np.argsort(-raw)
    s, yy = raw[order], y[order]
    prec = np.cumsum(yy) / np.arange(1, len(s) + 1)
    # solo cortes en cambios de puntaje (empates juntos)
    valid = np.r_[s[1:] != s[:-1], True]
    ok = np.where(valid & (prec >= target_precision))[0]
    t_ret = float(s[int(ok.max()) if len(ok) else 0])

    legit, bajo = ~y, raw < t_ret
    ya_desafiadas = int((legit & bajo & (rank == ORDEN["desafiar"])).sum())   # una regla las desafía igual
    permitido = int(budget * legit.sum()) - ya_desafiadas
    # Legítimas que pasarían de aprobar a desafiar al bajar el umbral (ni regla ni retener del modelo)
    cand = np.sort(raw[legit & bajo & (rank == ORDEN["aprobar"])])[::-1]
    t_des = t_ret
    k = min(max(permitido, 0), len(cand))
    while 0 < k < len(cand) and cand[k - 1] == cand[k]:      # un empate en el corte haría pasar el tope
        k -= 1
    if k > 0:
        t_des = float(cand[k - 1])
    return {"retener": t_ret, "desafiar": min(t_des, t_ret)}


def precision_reglas(acciones_por_op: list[list[dict]], y: np.ndarray, mask: np.ndarray) -> dict:
    """Precisión de cada regla dura en `mask` (validación), suavizada: (fraudes + 1) / (disparos + 2).

    La interfaz de analistas la usa como probabilidad mínima para ordenar los casos que detuvo una regla aunque el modelo
    diera poca probabilidad (D1-05). El suavizado evita 0 % o 100 % con pocos disparos: una regla que no
    disparó en validación queda en 50 % (sin evidencia).
    """
    out = {}
    for regla in RULE_TEXT:
        disparo = np.fromiter((any(a["id"] == regla for a in acc) for acc in acciones_por_op), bool,
                              count=len(acciones_por_op)) & mask
        n, k = int(disparo.sum()), int(y[disparo].sum())
        out[regla] = {"disparos": n, "fraudes": k, "precision_suavizada": round((k + 1) / (n + 2), 3)}
    return out


def decide_batch(raw, rules_out) -> pd.Series:
    return pd.Series([combine(lvl, r)[0] for lvl, r in zip(raw, rules_out, strict=True)])


def model_levels(raw: np.ndarray, thr: dict) -> np.ndarray:
    return np.where(raw >= thr["retener"], "retener", np.where(raw >= thr["desafiar"], "desafiar", "aprobar"))


def evaluate(sub: pd.DataFrame, decision: pd.Series, raw: np.ndarray) -> dict:
    y = sub["es_fraude"].to_numpy()
    dec = decision.to_numpy()
    bloquea = np.isin(dec, ["retener", "rechazar"])
    detect = bloquea | (dec == "desafiar")
    legit = y == 0
    ind_sandbox = indicadores(sub["es_fraude"], pd.Series(detect), sub["monto_cop"], sub["modalidad_fraude"])
    ind_ret = indicadores(sub["es_fraude"], pd.Series(bloquea), sub["monto_cop"], sub["modalidad_fraude"])
    tpr = float(bloquea[~legit].mean())
    fpr = float(bloquea[legit].mean())
    pi = config.REAL_PREVALENCE
    p_real = tpr * pi / max(tpr * pi + fpr * (1 - pi), 1e-12)
    # falsos positivos al estilo sandbox: legítimas retenidas sobre fraudes detectados + legítimas retenidas
    vp = int(detect[~legit].sum())
    fp = int(bloquea[legit].sum())
    return {
        "operaciones": int(len(y)),
        "fraudes": int((~legit).sum()),
        "decisiones": {k: int(v) for k, v in pd.Series(dec).value_counts().items()},
        "sandbox": {
            "fraude_detectado_pct": ind_sandbox["fraude_detectado_pct"],
            "falsos_positivos_pct": round(100 * fp / max(vp + fp, 1), 1),
            "monto_fraude_protegido_pct": ind_sandbox["monto_fraude_protegido_pct"],
            "clientes_legitimos_bloqueados_pct": round(100 * fpr, 3),
            "nota": "Igual que /v1/metricas: desafiar cuenta como detectado; FP = legítima retenida o rechazada.",
        },
        "solo_retener": {
            "alertas_a_analista": int(bloquea.sum()),
            "falsos_positivos_pct": ind_ret["falsos_positivos_pct"],
            "fraude_detenido_sin_desafio_pct": ind_ret["fraude_detectado_pct"],
            "monto_protegido_pct": ind_ret["monto_fraude_protegido_pct"],
        },
        "friccion": {
            "operaciones_sin_friccion_pct": round(100 * float((dec == "aprobar").mean()), 2),
            "legitimas_desafiadas_pct": round(100 * float((dec == "desafiar")[legit].mean()), 2),
            "legitimas_retenidas_pct": round(100 * fpr, 3),
        },
        "por_modalidad_detectado_pct": {
            m: round(100 * float(detect[(sub["modalidad_fraude"] == m).to_numpy()].mean()), 1)
            for m in sorted(sub.loc[sub["es_fraude"] == 1, "modalidad_fraude"].unique())
        },
        "pr_auc": round(float(average_precision_score(y, raw)), 4),
        "prevalencia_real": {
            "supuesto": "1 fraude por cada 10.000 operaciones y 1,8 M de operaciones al día (cifras del caso)",
            "precision_retener_ajustada_pct": round(100 * p_real, 2),
            "retenidas_por_dia_tasa_cruda": int(round(fpr * config.REAL_DAILY_TXNS + tpr * pi * config.REAL_DAILY_TXNS)),
            "alertas_por_dia_hoy": 4000,
            "lectura": "La muestra trae 1,41 % de fraude; en producción es ~0,01 %. Además la muestra también está "
                       "enriquecida en operaciones legítimas riesgosas: el motor actual alerta el 8 % aquí y solo "
                       "el 0,22 % en producción (4.000 de 1,8 M). Por eso la tasa cruda sobreestima; la proyección "
                       "escalada frente al motor actual es la comparable. El piloto en sombra (Fase 2) la confirma.",
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--target-precision", type=float, default=0.55)
    ap.add_argument("--challenge-budget", type=float, default=0.03)
    args = ap.parse_args(argv)
    t0 = time.time()
    out = config.MODELS_DIR
    out.mkdir(parents=True, exist_ok=True)

    print("1/5 Cargando datos del caso y calculando variables en orden de tiempo…")
    data = load_all()
    X, done, _ = build_features(data)
    assert done.all()
    tx = data.tx
    y = tx["es_fraude"].to_numpy()
    m_tr, m_va, m_te = (m.to_numpy() for m in split_masks(tx))
    print(f"   {len(tx):,} operaciones · entrenamiento {m_tr.sum():,} · validación {m_va.sum():,} · prueba {m_te.sum():,}")

    print("2/5 Isolation Forest (anomalía) con may–jul…")
    iforest = IsolationForest(n_estimators=100, max_samples=4096, random_state=7, n_jobs=-1).fit(X[m_tr])
    Xa = add_anomaly(iforest, X)

    print("3/5 XGBoost…")
    t_jul = int(to_epoch(pd.Series(["2026-07-01 00:00:00"])).iloc[0])
    inner_tr = m_tr & (tx["ts"].to_numpy() < t_jul)
    inner_va = m_tr & ~inner_tr
    pos = max(1, int(y[m_tr].sum()))
    params = dict(XGB_PARAMS, scale_pos_weight=float(np.sqrt((m_tr.sum() - pos) / pos)))
    d_in = xgb.DMatrix(Xa[inner_tr], label=y[inner_tr], feature_names=MODEL_FEATURES)
    d_iv = xgb.DMatrix(Xa[inner_va], label=y[inner_va], feature_names=MODEL_FEATURES)
    probe = xgb.train(params, d_in, 1500, evals=[(d_iv, "jul")], early_stopping_rounds=100, verbose_eval=False)
    n_rounds = int(probe.best_iteration) + 1
    booster = xgb.train(params, xgb.DMatrix(Xa[m_tr], label=y[m_tr], feature_names=MODEL_FEATURES), n_rounds)
    raw = booster.inplace_predict(Xa)
    print(f"   árboles: {n_rounds} · PR-AUC validación {average_precision_score(y[m_va], raw[m_va]):.4f}")

    print("4/5 Calibración y umbrales con agosto…")
    calibrator = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(raw[m_va], y[m_va])
    # Las reglas no dependen del modelo: se evalúan antes para que sus desafíos cuenten en el presupuesto
    rule_data = load_rule_data()
    rec = tx.to_dict("records")
    rules_all = [evaluate_rules(r, X[i], rule_data) for i, r in enumerate(rec)]
    rule_rank = np.array([max((ORDEN[a["accion"]] for a in acc), default=0) for acc in rules_all])
    thr = pick_thresholds(raw[m_va], y[m_va], args.target_precision, args.challenge_budget, rule_rank[m_va])
    thr.update({"objetivo_precision_retener": args.target_precision, "presupuesto_desafios": args.challenge_budget})
    print(f"   umbrales: retener >= {thr['retener']:.4f} · desafiar >= {thr['desafiar']:.4f}")
    if thr["desafiar"] >= thr["retener"]:
        print("   AVISO: las reglas ya llenan el presupuesto de desafíos; el modelo no desafía por su cuenta")

    levels = model_levels(raw, thr)
    decision = decide_batch(levels, rules_all)

    print("5/5 Midiendo septiembre–octubre contra el motor actual…")
    version = datetime.now().strftime("%Y%m%d-%H%M%S")
    sub_te = tx[m_te].reset_index(drop=True)
    sub_va = tx[m_va].reset_index(drop=True)
    model_only_te = pd.Series(levels[m_te])
    report = {
        "version_modelo": version,
        "ventanas": {"entrenamiento": "2026-05-01 a 2026-07-31", "validacion": "2026-08-01 a 2026-08-31",
                     "prueba": "2026-09-01 a 2026-10-31"},
        "umbrales_confidenciales": "models/thresholds.json (no se publica)",
        "linea_base_motor_actual_prueba": baseline_report(tx, pd.Series(m_te)),
        "blindaje_prueba": evaluate(sub_te, decision[m_te].reset_index(drop=True), raw[m_te]),
        "blindaje_prueba_solo_modelo": evaluate(sub_te, model_only_te, raw[m_te]),
        "blindaje_validacion": evaluate(sub_va, decision[m_va].reset_index(drop=True), raw[m_va]),
        "equidad_prueba": audit(sub_te, decision[m_te].reset_index(drop=True), data.clientes),
        "precision_reglas_validacion": precision_reglas(rules_all, y, m_va),
        "importancia_variables": {k: round(v, 2) for k, v in sorted(
            booster.get_score(importance_type="gain").items(), key=lambda kv: -kv[1])[:15]},
        "plataforma": plataforma(),
    }
    # El presupuesto se cumple en agosto por construcción; sep–oct se mide con la misma definición (la puerta)
    report["presupuesto_desafios"] = {
        "presupuesto_pct": round(100 * args.challenge_budget, 2),
        "agosto_legitimas_desafiadas_pct": report["blindaje_validacion"]["friccion"]["legitimas_desafiadas_pct"],
        "sep_oct_legitimas_desafiadas_pct": report["blindaje_prueba"]["friccion"]["legitimas_desafiadas_pct"],
    }
    esc, base = report["blindaje_prueba"], report["linea_base_motor_actual_prueba"]
    ratio = esc["solo_retener"]["alertas_a_analista"] / max(base["marcadas"], 1)
    esc["prevalencia_real"]["alertas_por_dia_escaladas_vs_motor_actual"] = int(round(4000 * ratio))
    gate = {
        "falsos_positivos_lt_60": esc["sandbox"]["falsos_positivos_pct"] < 60,
        "detecta_mas_que_motor_actual": esc["sandbox"]["fraude_detectado_pct"] > base["fraude_detectado_pct"],
        "detecta_mas_que_62_6_de_la_muestra": esc["sandbox"]["fraude_detectado_pct"] > 62.6,
        "protege_mas_monto": esc["sandbox"]["monto_fraude_protegido_pct"] > base["monto_fraude_protegido_pct"],
        "desafios_dentro_del_presupuesto": esc["friccion"]["legitimas_desafiadas_pct"] <= 100 * args.challenge_budget,
    }
    gate = {k: bool(v) for k, v in gate.items()}
    report["puerta_de_calidad"] = dict(gate, aprobada=all(gate.values()))

    booster.save_model(out / "model.json")
    joblib.dump(iforest, out / "iforest.joblib")
    joblib.dump(calibrator, out / "calibrator.joblib")
    (out / "thresholds.json").write_text(json.dumps(thr, indent=2), encoding="utf-8")
    meta = {"version": version, "features": MODEL_FEATURES, "n_rounds": n_rounds, "xgb_params": params,
            "model_sha256": hashlib.sha256((out / "model.json").read_bytes()).hexdigest()[:16],
            "plataforma": plataforma(),
            "excluidas_no_discriminacion": ["departamento", "rango_edad", "departamento_ip", "saldo_antes_cop (bruto)",
                                            "tipo_cliente"]}
    (out / "metadata.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    # Agosto para simular cambios de reglas y umbrales desde la administración (blindaje/simulacion.py)
    va = tx.loc[m_va, ["tipo_operacion", "tipo_destino", "monto_cop", "destino_nuevo", "dispositivo_nuevo",
                       "cambio_clave_24h", "cambio_sim_48h", "es_fraude", "modalidad_fraude", "fecha_hora"]].copy()
    for k in USED_FEATURES:
        va[k] = X[m_va, FEATURE_INDEX[k]]
    va["raw"] = raw[m_va]
    guardar_simulacion(va, out / "simulacion_agosto.pkl")

    print("\nResultado en septiembre–octubre (nunca visto por el modelo)")
    print("-" * 66)
    print(f"{'':34s}{'Motor actual':>16s}{'BLINDAJE PSA':>16s}")
    print(f"{'Falsos positivos':34s}{base['falsos_positivos_pct']:>15.1f}%{esc['sandbox']['falsos_positivos_pct']:>15.1f}%")
    print(f"{'Fraude detectado':34s}{base['fraude_detectado_pct']:>15.1f}%{esc['sandbox']['fraude_detectado_pct']:>15.1f}%")
    print(f"{'Monto de fraude protegido':34s}{base['monto_fraude_protegido_pct']:>15.1f}%"
          f"{esc['sandbox']['monto_fraude_protegido_pct']:>15.1f}%")
    print(f"{'Momento':34s}{'después (lote)':>16s}{'antes de autorizar':>16s}")
    print(f"{'Operaciones sin fricción':34s}{'':>16s}{esc['friccion']['operaciones_sin_friccion_pct']:>15.2f}%")
    print(f"{'Alertas a analista':34s}{base['marcadas']:>16,}{esc['solo_retener']['alertas_a_analista']:>16,}")
    pres = report["presupuesto_desafios"]
    print(f"{'Legítimas desafiadas (ago · sep–oct)':34s}{'':>16s}{pres['agosto_legitimas_desafiadas_pct']:>8.2f}% · "
          f"{pres['sep_oct_legitimas_desafiadas_pct']:.2f}% (presupuesto {pres['presupuesto_pct']:.0f} %)")
    print(f"Puerta de calidad: {'APROBADA' if report['puerta_de_calidad']['aprobada'] else 'NO aprobada'} {gate}")
    print(f"Listo en {time.time() - t0:.0f} s → {out}")
    if not config.EN_CONTENEDOR:
        print(f"Nota: entrenado fuera del contenedor ({report['plataforma']['so']}). {AVISO_REFERENCIA}")
    return report


if __name__ == "__main__":
    main()
