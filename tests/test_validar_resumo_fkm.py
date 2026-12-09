import pandas as pd

from tools.validar_retorno_fkms import _erros_resumo_mes


class LivroFalso:
    sheet_names = ["Resumo 1126"]

    def __init__(self, resumo):
        self.resumo = resumo

    def parse(self, nome, header=None):
        return self.resumo


def test_resumo_aponta_linhas_sem_formula_auxiliar():
    resumo = pd.DataFrame(index=range(63), columns=range(9))
    resumo.iloc[22, [3, 5, 8]] = [91668, 91198.98, 37971.54]
    resumo.iloc[51, [3, 4, 6]] = [89231, 89166.96, 35465.76]
    fkm = pd.DataFrame(index=range(29), columns=range(32))
    for indice, placa in ((17, "SFD5C34"), (28, "UBR9B20")):
        fkm.iloc[indice, 1] = "Pesado"
        fkm.iloc[indice, 2] = placa

    erros = _erros_resumo_mes(LivroFalso(resumo), fkm, "1126")

    assert len(erros) == 1
    assert "2437 km" in erros[0]
    assert "2032.02" in erros[0]
    assert "2505.78" in erros[0]
    assert "AF18 (SFD5C34)" in erros[0]
    assert "AF29 (UBR9B20)" in erros[0]


def test_resumo_sem_diferenca_nao_aponta_erro():
    resumo = pd.DataFrame(index=range(63), columns=range(9))
    resumo.iloc[22, [3, 5, 8]] = [100, 200, 300]
    resumo.iloc[48, [3, 4, 6]] = [100, 200, 300]

    assert _erros_resumo_mes(LivroFalso(resumo), pd.DataFrame(), "1126") == []
