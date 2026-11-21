from blindaje.baseline import baseline_report


def test_reproduce_linea_base_del_caso(data):
    r = baseline_report(data.tx)
    assert r["marcadas"] == 9687
    assert r["falsos_positivos_pct"] == 89.0
    assert r["fraude_detectado_pct"] == 62.6
    assert r["monto_fraude_alertado_pct_caso"] == 85.4
