import os

import pandas as pd

from src import config
from tools import validar_fechamento
from tools.validar_fechamento import itens_gritsch_com_referencia

COLUNAS = [
    "Placa",
    "NumeroNF",
    "OrdemServico",
    "DescricaoItem",
    "ValorTotal",
    "FILIAL",
    "MovFilialDestino",
    "UnidadeDeFaturamento",
    "UnidadeDeFaturamentoContrato",
]

# Casos reais de Novembro/2026
ITENS = pd.DataFrame(
    [
        # movimentado para a Referência e cobrado da MATRIZ (erro da view)
        ("TAX-1C54", "444", "1", "OLEO", 530.0, "GRITSCH - MATRIZ", "REFERÊNCIA MARINGÁ", "REFERÊNCIA CURITIBA", None),
        ("TAX-1C54", "444", "1", "FILTRO", 1176.0, "GRITSCH - MATRIZ", "REFERÊNCIA MARINGÁ", "REFERÊNCIA CURITIBA", None),
        ("TBE-3C56", "116", "2", "REPARO", 800.0, "GRITSCH - MATRIZ", "REFERÊNCIA MARINGÁ", "RATEIO - GRI", None),
        # faturado na Referência, sem movimentação (decisão de negócio pendente)
        ("SEK-8H47", "426", "3", "PECA", 820.0, "GRITSCH - MATRIZ", None, "REFERÊNCIA CURITIBA", None),
        # normais
        ("BDD-0B38", "113", "4", "REPARAR", 3500.0, "GRITSCH - CHA", "GRITSCH - CHA", "GRITSCH - CHA", None),
        ("UBK-4B52", "131125", "5", "LONA", 355.0, "GRITSCH - BLN", None, "GRITSCH - BLN", None),
    ],
    columns=COLUNAS,
)


def test_aponta_movimentacao_e_faturamento_na_referencia():
    apontados = itens_gritsch_com_referencia(ITENS)
    assert sorted(apontados["Placa"].unique()) == ["SEK-8H47", "TAX-1C54", "TBE-3C56"]


def test_ignora_item_que_ja_esta_na_referencia():
    df = ITENS.copy()
    df["FILIAL"] = "REFERÊNCIA MARINGÁ"
    assert itens_gritsch_com_referencia(df).empty


def test_funciona_sem_as_colunas_opcionais():
    df = ITENS.drop(columns=["UnidadeDeFaturamento", "UnidadeDeFaturamentoContrato"])
    assert sorted(itens_gritsch_com_referencia(df)["Placa"].unique()) == ["TAX-1C54", "TBE-3C56"]


def test_validar_manutencao_agrupa_por_placa_e_nota(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DIRETORIO_BASE_SAIDA", str(tmp_path))
    pasta = "Teste"
    nome = f"{config.obter_numero_mes()}{config.ANO[-2:]} MANUTENÇÃO GRITSCH TRANSPORTES GERAL.xlsx"
    os.makedirs(tmp_path / pasta)
    ITENS.to_excel(tmp_path / pasta / nome, index=False)

    anomalias = [
        a
        for a in validar_fechamento.validar_manutencao(pasta)
        if a["tipo"] == "Nota da REFERÊNCIA cobrada de filial Gritsch"
    ]

    assert len(anomalias) == 3  # TAX-1C54 tem 2 itens na mesma nota: uma linha só
    tax = next(a for a in anomalias if a["placa"] == "TAX-1C54")
    assert "NF 444" in tax["detalhe"]
    assert "2 item(ns), R$ 1,706.00" in tax["detalhe"]
    assert "REFERÊNCIA MARINGÁ" in tax["detalhe"]
