import pytest

from src.filiais_tratadas import FILIAIS_VALIDAS
from src.torre_dados import (
    CIDADE_PARA_FILIAL,
    ROTULO_NAO_ALOCADO,
    ROTULO_SEM_CENTRO,
    ROTULO_SEM_EQUIVALENCIA,
    centro_custo_para_filial,
)


def test_todo_codigo_de_cidade_e_uma_filial_valida():
    # O código vira o nome da pasta onde a compra direta é injetada. Um código
    # que não é filial (como "CBL" para Curitibanos) deixava o valor só num
    # aviso "SEM PASTA" do log, fora do FKM da filial.
    invalidos = {
        cidade: codigo
        for cidade, codigo in CIDADE_PARA_FILIAL.items()
        if f"GRITSCH - {codigo}" not in FILIAIS_VALIDAS
    }
    assert invalidos == {}


@pytest.mark.parametrize(
    ("centro", "esperado"),
    [
        # centros de custo reais da compra direta de 2026
        ("CARGAS - CURITIBANOS", "CTB"),
        ("BASSO - CURITIBANOS X NOVA ALVORADA", "CTB"),  # rota fica na origem
        ("ADMINISTRATIVO - CURITIBA ECT", "CWB (BASE)"),
        ("ADMINISTRATIVO - CURITIBA", "CWB (BASE)"),
        ("ADMINISTRATIVO - SÃO PAULO", "SÃO (BASE)"),
        ("FEBRABAN - VÁRZEA GRANDE", "CGB"),
        ("FEBRABAN - URUAÇU", "GOI"),
        ("ADMINISTRATIVO - RATEIO GRI", ROTULO_NAO_ALOCADO),
        ("TRANSPORTES GRITSCH LTDA", ROTULO_SEM_EQUIVALENCIA),
        ("", ROTULO_SEM_CENTRO),
        # filiais que só existem por exceção manual
        ("ADMINISTRATIVO - NOVA ALVORADA", "NAL"),
        ("CARGAS - SANTO ÂNGELO", "GEL"),
        ("CARGAS - SANTA MARIA", "RIA"),
    ],
)
def test_centro_de_custo_vai_para_a_filial_certa(centro, esperado):
    assert centro_custo_para_filial(centro) == esperado
