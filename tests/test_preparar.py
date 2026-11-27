"""blindaje.preparar: solo hace lo que falta. Corre sin datos ni modelo (train y warm_state se reemplazan)."""
import pytest

from blindaje import config, preparar, train, warm_state


@pytest.fixture
def equipo(tmp_path, monkeypatch):
    """Un clon recién hecho con el paquete del caso copiado: sin umbrales, sin modelo y sin estado."""
    datos, politicas = tmp_path / "caso", tmp_path / "policies"
    datos.mkdir()
    politicas.mkdir()
    (datos / preparar.DATOS).write_text("id_transaccion\n", encoding="utf-8")
    monkeypatch.setattr(config, "DATA_DIR", datos)
    monkeypatch.setattr(config, "POLICIES_DIR", politicas)
    monkeypatch.setattr(config, "SNAPSHOT_PATH", tmp_path / "data" / "state_snapshot.pkl")
    monkeypatch.setattr(config, "API_KEY", "clave")
    hechos = []
    monkeypatch.setattr(train, "main", lambda argv: hechos.append("train"))
    monkeypatch.setattr(warm_state, "main", lambda argv: (hechos.append("warm"), config.SNAPSHOT_PATH.write_bytes(b"x")))
    monkeypatch.setattr(preparar, "motivo_para_entrenar", lambda: "no hay modelo")
    return tmp_path, hechos


def test_sin_el_paquete_del_caso_falla_con_instrucciones(equipo, monkeypatch, capsys):
    tmp, hechos = equipo
    monkeypatch.setattr(config, "DATA_DIR", tmp / "no-existe")
    assert preparar.main([]) == 1
    assert "Caso_de_estudio_Yuma_Pay" in capsys.readouterr().err
    assert hechos == []


def test_clon_nuevo_prepara_todo(equipo, capsys):
    tmp, hechos = equipo
    assert preparar.main([]) == 0
    assert hechos == ["train", "warm"]
    reglas = (tmp / "policies" / "data.json").read_text(encoding="utf-8")
    assert reglas == (config.CONFIG_DIR / "opa-data.example.json").read_text(encoding="utf-8")
    assert "EJEMPLO" in capsys.readouterr().out


def test_lo_que_ya_existe_no_se_rehace(equipo, monkeypatch):
    tmp, hechos = equipo
    (tmp / "policies" / "data.json").write_text('{"reales": true}', encoding="utf-8")
    config.SNAPSHOT_PATH.parent.mkdir()
    config.SNAPSHOT_PATH.write_bytes(b"estado")
    monkeypatch.setattr(preparar, "motivo_para_entrenar", lambda: None)
    assert preparar.main([]) == 0
    assert hechos == []
    assert (tmp / "policies" / "data.json").read_text(encoding="utf-8") == '{"reales": true}'   # no pisa los reales


def test_forzar_rehace_modelo_y_estado(equipo, monkeypatch):
    _, hechos = equipo
    config.SNAPSHOT_PATH.parent.mkdir()
    config.SNAPSHOT_PATH.write_bytes(b"estado")
    monkeypatch.setattr(preparar, "motivo_para_entrenar", lambda: None)
    assert preparar.main(["--forzar"]) == 0
    assert hechos == ["train", "warm"]


def test_quita_la_carpeta_vacia_que_creaba_docker(equipo):
    tmp, hechos = equipo
    (tmp / "policies" / "data.json").mkdir()               # el compose anterior montaba archivos sueltos
    config.SNAPSHOT_PATH.mkdir(parents=True)
    assert preparar.main([]) == 0
    assert (tmp / "policies" / "data.json").is_file()
    assert config.SNAPSHOT_PATH.is_file() and hechos == ["train", "warm"]


def test_avisa_si_falta_la_credencial(equipo, monkeypatch, capsys):
    monkeypatch.setattr(config, "API_KEY", "")
    assert preparar.main([]) == 0
    assert "BLINDAJE_API_KEY" in capsys.readouterr().err


@pytest.mark.parametrize("contenedor, esperado", [(True, "es el modelo oficial"), (False, "solo para desarrollo")])
def test_dice_si_el_modelo_es_el_oficial(equipo, monkeypatch, capsys, contenedor, esperado):
    monkeypatch.setattr(config, "EN_CONTENEDOR", contenedor)
    assert preparar.main([]) == 0
    out = capsys.readouterr().out
    assert esperado in out
    assert ("docker compose" in out) is not contenedor     # fuera del contenedor dice cómo sacar el oficial


def test_modelo_incompatible_pide_reentrenar(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    assert "metadata.json" in preparar.motivo_para_entrenar()
