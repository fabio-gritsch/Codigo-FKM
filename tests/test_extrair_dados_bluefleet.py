import pandas as pd
import pytest

from src import extrair_dados_bluefleet as extracao


@pytest.mark.parametrize("falha", ["manutencao", "frota", "combustivel"])
def test_falha_na_extracao_nao_reaproveita_planilha_antiga(tmp_path, monkeypatch, falha):
    monkeypatch.setattr(extracao.config, "DIRETORIO_ENTRADA", str(tmp_path))
    entrada_antiga = tmp_path / f"Manutencao {extracao.config.obter_numero_mes()}{extracao.config.ANO[-2:]}.xlsx"
    entrada_antiga.write_bytes(b"base anterior")
    dados = pd.DataFrame({"Placa": ["ABC1D23"]})
    monkeypatch.setattr(
        extracao, "extrair_manutencao", lambda *args: None if falha == "manutencao" else dados
    )
    monkeypatch.setattr(extracao, "extrair_frota", lambda: None if falha == "frota" else dados)
    monkeypatch.setattr(
        extracao, "extrair_combustivel", lambda *args: None if falha == "combustivel" else dados
    )

    with pytest.raises(RuntimeError, match="fechamento interrompido"):
        extracao.main()

    assert entrada_antiga.read_bytes() == b"base anterior"
    assert len(list(tmp_path.glob("*.xlsx"))) == 1
