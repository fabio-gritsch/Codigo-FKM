import pandas as pd

from tools.validar_retorno_fkms import (
    _conferencia_natureza_ativa,
    _erros_natureza_manutencao,
    _placas_esperadas_no_fkm,
)


def test_detecta_pneus_lancados_na_coluna_manutencao_com_total_correto():
    fkm = pd.DataFrame([{
        "Placa_Clean": "BDU5G86",
        "Lataria e Pintura": 0,
        "Manutenção em Geral": 26442.25,
        "Rodas / Pneus": 0,
    }])
    oficial = pd.DataFrame([
        {"Placa_Clean": "BDU5G86", "Natureza_Correta": "03.03 - MANUTENÇÃO DE VEÍCULOS", "ValorTotal": 20562.25},
        {"Placa_Clean": "BDU5G86", "Natureza_Correta": "03.05 - RODAS E PNEUS", "ValorTotal": 5880},
    ])

    erros = _erros_natureza_manutencao(fkm, oficial)

    assert len(erros) == 1
    assert "BDU5G86" in erros[0]
    assert "Manutenção em Geral" in erros[0]
    assert "Rodas / Pneus" in erros[0]


def test_total_divergente_ou_natureza_desconhecida_fica_na_conferencia_existente():
    fkm = pd.DataFrame([{
        "Placa_Clean": "BDU5G86",
        "Lataria e Pintura": 0,
        "Manutenção em Geral": 20000.0,
        "Rodas / Pneus": 0,
    }])
    oficial = pd.DataFrame([
        {"Placa_Clean": "BDU5G86", "Natureza_Correta": "03.03 - MANUTENÇÃO DE VEÍCULOS", "ValorTotal": 20562.25},
        {"Placa_Clean": "BDU5G86", "Natureza_Correta": "03.05 - RODAS E PNEUS", "ValorTotal": 5880},
    ])
    assert _erros_natureza_manutencao(fkm, oficial) == []

    fkm.loc[0, "Manutenção em Geral"] = 26442.25
    oficial.loc[1, "Natureza_Correta"] = "SEM CLASSIFICAÇÃO"
    assert _erros_natureza_manutencao(fkm, oficial) == []


def test_placa_com_manutencao_fora_da_frota_passa_a_ser_exigida_no_proximo_mes():
    oficial = pd.DataFrame({"Placa_Clean": ["SFD5C34", "SEMPLACA"]})
    combustivel = pd.DataFrame({"Placa_Clean": ["ABC1D23"]})
    frota = {"BDU5G86"}

    assert not _conferencia_natureza_ativa("1126")
    assert _conferencia_natureza_ativa("1226")
    assert _placas_esperadas_no_fkm(frota, oficial, "1126", combustivel) == frota
    assert _placas_esperadas_no_fkm(frota, oficial, "1226", combustivel) == frota | {"SFD5C34", "ABC1D23"}
