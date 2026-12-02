import pandas as pd
import pytest

from src.gerar_relatorio_kpis import conferir_custo_por_placa, montar_custo_por_placa


def _combustivel(linhas):
    return pd.DataFrame(
        linhas, columns=["Placa_Clean", "Filial_Final", "Litragem", "Valor total"]
    )


def _manutencao(linhas):
    return pd.DataFrame(linhas, columns=["Placa_Clean", "FILIAL", "ValorTotal"])


@pytest.fixture
def custo():
    # Casos reais de Novembro/2026: a BDD0B38 abasteceu em duas filiais (saía
    # com a manutenção em dobro) e a TAJ3D96 tem combustível e manutenção em
    # duas filiais cada (saía em 4 linhas).
    df_comb = _combustivel(
        [
            ("BDD0B38", "GRITSCH - BLN", 207.35, 1412.96),
            ("BDD0B38", "GRITSCH - CHA", 78.49, 564.34),
            ("TAJ3D96", "GRITSCH - POA", 2000.0, 13691.12),
            ("TAJ3D96", "GRITSCH - CXJ", 300.0, 1958.29),
        ]
    )
    df_manut = _manutencao(
        [
            ("BDD0B38", "GRITSCH - CHA", 3500.00),
            ("BDD0B38", "GRITSCH - CHA", 3252.50),
            ("TAJ3D96", "GRITSCH - POA", 2500.90),
            ("TAJ3D96", "GRITSCH - CXJ", 1078.00),
            ("SEMCOMB1", "GRITSCH - GOI", 100.00),
        ]
    )
    tabela = montar_custo_por_placa(df_comb, df_manut, pd.DataFrame())
    return df_comb, df_manut, tabela.set_index("Placa")


def test_uma_linha_por_placa(custo):
    _, _, tabela = custo
    assert sorted(tabela.index) == ["BDD0B38", "SEMCOMB1", "TAJ3D96"]


def test_manutencao_nao_repete_quando_abastece_em_varias_filiais(custo):
    _, _, tabela = custo
    assert tabela.loc["BDD0B38", "Manutenção (R$)"] == pytest.approx(6752.50)
    assert tabela.loc["BDD0B38", "Combustível (R$)"] == pytest.approx(1977.30)
    assert tabela.loc["BDD0B38", "Litros"] == pytest.approx(285.84)


def test_combustivel_nao_repete_quando_manutencao_em_varias_filiais(custo):
    _, _, tabela = custo
    assert tabela.loc["TAJ3D96", "Combustível (R$)"] == pytest.approx(15649.41)
    assert tabela.loc["TAJ3D96", "Manutenção (R$)"] == pytest.approx(3578.90)


def test_somas_batem_com_os_totais_do_mes(custo):
    df_comb, df_manut, tabela = custo
    assert tabela["Combustível (R$)"].sum() == pytest.approx(df_comb["Valor total"].sum())
    assert tabela["Manutenção (R$)"].sum() == pytest.approx(df_manut["ValorTotal"].sum())
    assert (
        conferir_custo_por_placa(
            tabela.reset_index(), df_comb["Valor total"].sum(), df_manut["ValorTotal"].sum()
        )
        == []
    )


def test_filial_e_a_de_maior_gasto(custo):
    _, _, tabela = custo
    # combustível manda; sem combustível, vale a filial da manutenção
    assert tabela.loc["BDD0B38", "Filial"] == "GRITSCH - BLN"
    assert tabela.loc["TAJ3D96", "Filial"] == "GRITSCH - POA"
    assert tabela.loc["SEMCOMB1", "Filial"] == "GRITSCH - GOI"


def test_percentuais(custo):
    _, _, tabela = custo
    assert tabela.loc["SEMCOMB1", "% Manutenção"] == 100.0
    assert tabela.loc["SEMCOMB1", "% Combustível"] == 0.0
    assert tabela.loc["BDD0B38", "% Manutenção"] == pytest.approx(77.3)


def test_conferencia_acusa_placa_repetida_e_soma_inflada():
    # Formato que o código antigo gerava para a BDD0B38
    repetida = pd.DataFrame(
        {
            "Placa": ["BDD0B38", "BDD0B38"],
            "Combustível (R$)": [1412.96, 564.34],
            "Manutenção (R$)": [6752.50, 6752.50],
        }
    )
    problemas = conferir_custo_por_placa(repetida, 1977.30, 6752.50)
    assert len(problemas) == 2
    assert "BDD0B38" in problemas[0]
    assert "Manutenção" in problemas[1]
