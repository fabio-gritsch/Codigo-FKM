from collections.abc import Mapping
import os

import pandas as pd
import pytest

from src import config
from src.filial_mapping import (
    APLICAR_EXCECOES_CUSTOS,
    APLICAR_EXCECOES_MANUAIS,
    EXCECOES_COMBUSTIVEL,
    EXCECOES_COMBUSTIVEL_ATIVAS,
    EXCECOES_FORCADAS,
    EXCECOES_FORCADAS_ATIVAS,
    _partes_alteracao_unidade,
    aplicar_excecoes_manutencao,
    aplicar_filial_manutencao,
    canonizar_filial_excecao,
    construir_contexto_filiais,
    normalizar_filial,
    resolver_filial_na_data,
    selecionar_colunas_de_saida,
)


COLUNAS_TRANSFERENCIA = [
    "DataTransferencia",
    "IdVeiculo",
    "Placa",
    "FilialOrigem",
    "FilialDestino",
    "DescricaoOriginal",
]
COLUNAS_VEICULO = ["IdVeiculo", "Placa", "FilialOperacional"]


@pytest.mark.parametrize(
    "nome",
    [
        "GRITSCH - SÃO (BASE)",
        "GRITSCH - SAO (BASE)",
        "GRITSCH - SAO BASE",
        "GRITSCH - SAO (PERUS)",
        "GRITSCH - SAO (FREGUESIA)",
        "GRITSCH - SAO PAULO",
    ],
)
def test_sao_paulo_usa_nome_oficial_base(nome):
    assert normalizar_filial(nome) == "GRITSCH - SÃO (BASE)"
    assert canonizar_filial_excecao(nome) == "GRITSCH - SÃO (BASE)"


def test_pasta_de_sao_paulo_permanece_ascii():
    caminho = config.obter_caminho_saida_filial("GRITSCH - SÃO (BASE)")
    assert os.path.basename(caminho) == "GRITSCH - SAO BASE"


def test_saida_operacional_mantem_apenas_colunas_de_entrada_e_a_ordem():
    entrada = ["Placa", "Garagem", "Centro de custo"]
    dados = pd.DataFrame(
        {
            "Placa": ["ABC1D23"],
            "Garagem": ["GRITSCH - CWB (BASE)"],
            "Centro de custo": ["GRITSCH - CWB (BASE)"],
            "Placa_Clean": ["ABC1D23"],
            "Filial_Final": ["GRITSCH - CWB (BASE)"],
            "Garagem (Original)": ["GRITSCH - CSC"],
        }
    )

    resultado = selecionar_colunas_de_saida(dados, entrada)

    assert list(resultado.columns) == entrada
    assert resultado.loc[0, "Garagem"] == "GRITSCH - CWB (BASE)"


def _transferencias(*linhas):
    return pd.DataFrame(linhas, columns=COLUNAS_TRANSFERENCIA)


def _veiculos(*linhas):
    return pd.DataFrame(linhas, columns=COLUNAS_VEICULO)


def _evento(
    id_veiculo,
    data,
    origem,
    destino,
    placa="ABC1D23",
    descricao=None,
):
    if descricao is None:
        descricao = (
            "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
            f"{origem} PARA {destino}"
        )
    return (data, id_veiculo, placa, origem, destino, descricao)


def _assert_fonte_contem(resultado, trecho):
    assert trecho.casefold() in str(resultado.fonte).casefold()


def _campo_evento(evento, nome):
    """Aceita evento de auditoria como dict/Series ou objeto imutável."""
    if isinstance(evento, Mapping):
        return evento[nome]
    if hasattr(evento, "get"):
        valor = evento.get(nome)
        if valor is not None:
            return valor
    return getattr(evento, nome)


def test_sem_historico_usa_cadastro_atual_e_depois_filial_original():
    contexto = construir_contexto_filiais(
        _transferencias(),
        _veiculos((101, "ABC-1D23", "GRITSCH - CTB")),
    )

    pelo_id = resolver_filial_na_data(
        contexto,
        id_veiculo=101,
        data_registro="2026-08-15 12:00:00",
        filial_original="GRITSCH - SNO",
    )
    pela_placa = resolver_filial_na_data(
        contexto,
        placa="abc1d23",
        data_registro="2026-08-15 12:00:00",
        filial_original="GRITSCH - SNO",
    )
    desconhecido = resolver_filial_na_data(
        contexto,
        placa="SEM0H00",
        data_registro="2026-08-15 12:00:00",
        filial_original="GRITSCH - SNO",
    )

    assert pelo_id.filial == "GRITSCH - CTB"
    assert pela_placa.filial == "GRITSCH - CTB"
    _assert_fonte_contem(pelo_id, "cadastro")
    _assert_fonte_contem(pela_placa, "cadastro")
    assert pelo_id.evento_referencia is None
    assert desconhecido.filial == "GRITSCH - SNO"
    _assert_fonte_contem(desconhecido, "original")
    assert desconhecido.evento_referencia is None


@pytest.mark.parametrize(
    ("data_registro", "filial_esperada"),
    [
        ("2026-07-20 09:59:59", "GRITSCH - SNO"),
        # No instante oficial (UltimaAtualizacao), o destino já está vigente.
        ("2026-07-20 10:00:00", "GRITSCH - MATRIZ"),
        ("2026-07-20 10:00:01", "GRITSCH - MATRIZ"),
    ],
)
def test_uma_transferencia_resolve_antes_no_instante_e_depois(
    data_registro, filial_esperada
):
    descricao = (
        "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
        "GRITSCH - SNO PARA GRITSCH - MATRIZ"
    )
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                123,
                "2026-07-20 10:00:00",
                "GRITSCH - SNO",
                "GRITSCH - MATRIZ",
                descricao=descricao,
            )
        ),
        _veiculos((123, "ABC1D23", "GRITSCH - MATRIZ")),
    )

    resultado = resolver_filial_na_data(
        contexto,
        id_veiculo=123,
        data_registro=data_registro,
        filial_original="GRITSCH - CTB",
    )

    assert resultado.filial == filial_esperada
    _assert_fonte_contem(resultado, "histor")
    assert resultado.evento_referencia is not None
    assert _campo_evento(resultado.evento_referencia, "DescricaoOriginal") == descricao


@pytest.mark.parametrize(
    ("data_registro", "filial_esperada"),
    [
        ("2026-07-19 23:59:59", "GRITSCH - SNO"),
        ("2026-07-20 10:00:00", "GRITSCH - MATRIZ"),
        ("2026-08-15 12:00:00", "GRITSCH - MATRIZ"),
        ("2026-09-01 08:00:00", "GRITSCH - CTB"),
        ("2026-10-10 12:00:00", "GRITSCH - CTB"),
    ],
)
def test_multiplas_transferencias_formam_linha_do_tempo(
    data_registro, filial_esperada
):
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                123,
                "2026-07-20 10:00:00",
                "GRITSCH - SNO",
                "GRITSCH - MATRIZ",
                placa="ABC1D23",
            ),
            _evento(
                123,
                "2026-09-01 08:00:00",
                "GRITSCH - MATRIZ",
                "GRITSCH - CTB",
                placa="XYZ9Z99",
            ),
        ),
        # O estado atual não pode apagar os períodos históricos anteriores.
        _veiculos((123, "XYZ-9Z99", "GRITSCH - CTB")),
    )

    resultado = resolver_filial_na_data(
        contexto,
        id_veiculo=123,
        data_registro=data_registro,
        filial_original="GRITSCH - POA",
    )

    assert resultado.filial == filial_esperada
    _assert_fonte_contem(resultado, "histor")


def test_origem_igual_destino_nao_cria_transferencia_efetiva():
    descricao = (
        "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
        "GRITSCH - MATRIZ PARA GRITSCH - MATRIZ"
    )
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                321,
                "2026-08-01 10:00:00",
                "GRITSCH - MATRIZ",
                "GRITSCH - MATRIZ",
                descricao=descricao,
            )
        ),
        _veiculos((321, "ABC1D23", "GRITSCH - GOI")),
    )

    resultado = resolver_filial_na_data(
        contexto,
        id_veiculo=321,
        data_registro="2026-08-15",
        filial_original="GRITSCH - SNO",
    )

    assert resultado.filial == "GRITSCH - GOI"
    _assert_fonte_contem(resultado, "cadastro")
    assert resultado.evento_referencia is None
    assert _partes_alteracao_unidade(descricao) == (None, None)


def test_veiculo_ausente_do_cadastro_continua_resolvendo_pelo_historico():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                404,
                "2026-08-10 15:30:00",
                "GRITSCH - CWB (BASE)",
                "GRITSCH - PBC",
                placa="SUM-1D00",
            )
        ),
        _veiculos(),
    )

    antes = resolver_filial_na_data(
        contexto, id_veiculo=404, data_registro="2026-08-10 15:29:59"
    )
    depois = resolver_filial_na_data(
        contexto, placa="SUM1D00", data_registro="2026-08-10 15:30:00"
    )

    assert antes.filial == "GRITSCH - CWB (BASE)"
    assert depois.filial == "GRITSCH - PBC"
    _assert_fonte_contem(antes, "histor")
    _assert_fonte_contem(depois, "histor")


def test_placa_reutilizada_por_ids_distintos_fica_ambigua_e_nao_relaciona():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                11,
                "2026-07-01",
                "GRITSCH - SNO",
                "GRITSCH - CTB",
                placa="ABC1D23",
            ),
            _evento(
                22,
                "2026-08-01",
                "GRITSCH - GOI",
                "GRITSCH - RVD",
                placa="ABC-1D23",
            ),
        ),
        _veiculos(
            (11, "OUT-1D11", "GRITSCH - CTB"),
            (22, "ABC1D23", "GRITSCH - RVD"),
        ),
    )

    resultado = resolver_filial_na_data(
        contexto,
        placa="abc-1d23",
        data_registro="2026-09-01",
        filial_original="GRITSCH - MATRIZ",
    )

    assert resultado.filial == "GRITSCH - MATRIZ"
    _assert_fonte_contem(resultado, "original")
    assert resultado.evento_referencia is None


def test_id_veiculo_prevalece_sobre_placa_ambigua_ou_divergente():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                11,
                "2026-07-01",
                "GRITSCH - SNO",
                "GRITSCH - CTB",
                placa="ABC1D23",
            ),
            _evento(
                22,
                "2026-08-01",
                "GRITSCH - GOI",
                "GRITSCH - RVD",
                placa="ABC1D23",
            ),
        ),
        _veiculos(),
    )

    resultado = resolver_filial_na_data(
        contexto,
        id_veiculo=11,
        placa="ABC1D23",
        data_registro="2026-09-01",
        filial_original="GRITSCH - MATRIZ",
    )

    assert resultado.filial == "GRITSCH - CTB"
    _assert_fonte_contem(resultado, "histor")


def test_placa_antiga_e_atual_resolvem_o_mesmo_id_estavel():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                77,
                "2026-06-01",
                "GRITSCH - SNO",
                "GRITSCH - MATRIZ",
                placa="OLD1A23",
            ),
            _evento(
                77,
                "2026-08-01",
                "GRITSCH - MATRIZ",
                "GRITSCH - CTB",
                placa="NEW9B87",
            ),
        ),
        _veiculos((77, "NEW-9B87", "GRITSCH - CTB")),
    )

    placa_antiga = resolver_filial_na_data(
        contexto, placa="OLD-1A23", data_registro="2026-07-15"
    )
    placa_atual = resolver_filial_na_data(
        contexto, placa="NEW9B87", data_registro="2026-09-15"
    )

    assert placa_antiga.filial == "GRITSCH - MATRIZ"
    assert placa_atual.filial == "GRITSCH - CTB"
    _assert_fonte_contem(placa_antiga, "histor")
    _assert_fonte_contem(placa_atual, "histor")


def test_descricao_original_e_preservada_no_evento_de_auditoria():
    descricao = (
        "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
        "GRITSCH - MATRIZ PARA GRITSCH - CTB"
    )
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                808,
                "2026-09-01 08:00:00",
                "GRITSCH - MATRIZ",
                "GRITSCH - CTB",
                descricao=descricao,
            )
        ),
        _veiculos(),
    )

    resultado = resolver_filial_na_data(
        contexto, id_veiculo=808, data_registro="2026-09-02"
    )

    assert resultado.evento_referencia is not None
    assert _campo_evento(resultado.evento_referencia, "DescricaoOriginal") == descricao


@pytest.mark.parametrize(
    "texto",
    [
        "SITUAÇÃO DO VEÍCULO ALTERADO DE LOCADO PARA VENDIDO",
        "LOCALIZAÇÃO DO VEÍCULO ALTERADA DE PÁTIO PARA EM VIAGEM",
        "ODÔMETRO ALTERADO MANUALMENTE DE 100 PARA 200",
        "UNIDADE OPERACIONAL DO VEÍCULO DEFINIDA COMO GRITSCH - CTB",
        "UNIDADE OPERACIONAL ALTERADA DE GRITSCH - SNO PARA GRITSCH - CTB",
        "texto qualquer ALTERADA DE GRITSCH - SNO PARA GRITSCH - CTB",
        "",
        None,
    ],
)
def test_parser_rejeita_eventos_estranhos_ou_fora_do_padrao(texto):
    assert _partes_alteracao_unidade(texto) == (None, None)


def test_parser_aceita_somente_evento_exato_e_extrai_origem_destino():
    texto = (
        "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
        "GRITSCH - MATRIZ PARA GRITSCH - CTB"
    )

    assert _partes_alteracao_unidade(texto) == (
        "GRITSCH - MATRIZ",
        "GRITSCH - CTB",
    )


def test_data_ausente_usa_ultimo_destino_efetivo_do_historico():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                123,
                "2026-07-20 10:00:00",
                "GRITSCH - SNO",
                "GRITSCH - MATRIZ",
            ),
            _evento(
                123,
                "2026-09-01 08:00:00",
                "GRITSCH - MATRIZ",
                "GRITSCH - CTB",
            ),
        ),
        # Deliberadamente divergente: preserva o fallback temporal que já existia.
        _veiculos((123, "ABC1D23", "GRITSCH - POA")),
    )

    resultado = resolver_filial_na_data(
        contexto,
        id_veiculo=123,
        data_registro=None,
        filial_original="GRITSCH - SNO",
    )

    assert resultado.filial == "GRITSCH - CTB"
    _assert_fonte_contem(resultado, "histor")
    assert resultado.evento_referencia is not None


@pytest.mark.parametrize(
    ("origem", "destino"),
    [
        ("VEÍCULOS PARA VENDA", "GRITSCH - CGR"),
        ("GRITSCH - CGR", "VEÍCULOS PARA VENDA"),
    ],
)
def test_parser_trata_para_dentro_do_nome_da_unidade(origem, destino):
    texto = (
        "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
        f"{origem} PARA {destino}"
    )

    assert _partes_alteracao_unidade(texto) == (origem, destino)


def test_parser_ignora_noop_com_para_dentro_dos_dois_nomes():
    texto = (
        "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
        "VEÍCULOS PARA VENDA PARA VEÍCULOS PARA VENDA"
    )

    assert _partes_alteracao_unidade(texto) == (None, None)


def test_aliases_diferentes_continuam_evento_auditavel():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                404,
                "2026-08-01 12:00:00",
                "GRITSCH - CWB (ECT)",
                "GRITSCH - CWB (BASE)",
            )
        ),
        _veiculos((404, "ABC1D23", "GRITSCH - CWB (BASE)")),
    )

    # A saída consolida os aliases, mas origem <> destino no texto original
    # continua sendo uma transferência real e preservada para auditoria.
    assert len(contexto.eventos_por_id["404"]) == 1
    assert contexto.eventos_por_id["404"][0].descricao_original


def test_aplicacao_combina_data_e_hora_da_transacao():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                123,
                "2026-09-01 10:00:00",
                "GRITSCH - MATRIZ",
                "GRITSCH - CTB",
            )
        ),
        _veiculos((123, "ABC1D23", "GRITSCH - CTB")),
    )
    registros = pd.DataFrame(
        {
            "IdVeiculo": [123, 123],
            "Placa": ["ABC1D23", "ABC1D23"],
            "Data da transacao": ["01/09/2026", "01/09/2026"],
            "Hora da transacao": ["09:59:59", "10:00:00"],
            "Garagem": ["GRITSCH - POA", "GRITSCH - POA"],
        }
    )

    resultado = aplicar_filial_manutencao(
        registros,
        coluna_hora="Hora da transacao",
        contexto_filiais=contexto,
    )

    assert resultado["Filial_Final"].tolist() == [
        "GRITSCH - MATRIZ",
        "GRITSCH - CTB",
    ]


def test_excecoes_gerais_respeitam_flag_e_excecoes_de_custo_ficam_ativas():
    assert EXCECOES_FORCADAS
    assert bool(EXCECOES_FORCADAS_ATIVAS) is APLICAR_EXCECOES_MANUAIS
    assert APLICAR_EXCECOES_CUSTOS is True
    assert set(EXCECOES_COMBUSTIVEL_ATIVAS) == set(EXCECOES_COMBUSTIVEL)


def test_excecao_exclusiva_de_combustivel_prevalece_sobre_historico():
    contexto = construir_contexto_filiais(
        _transferencias(
            _evento(
                123,
                "2026-09-01 10:00:00",
                "GRITSCH - MATRIZ",
                "GRITSCH - CTB",
            )
        ),
        _veiculos((123, "ABC1D23", "GRITSCH - CTB")),
    )
    registros = pd.DataFrame(
        {
            "IdVeiculo": [123],
            "Placa": ["ABC1D23"],
            "Data da transacao": ["02/09/2026"],
            "Garagem": ["GRITSCH - CTB"],
            "Centro de custo": ["GRITSCH - CSC"],
        }
    )

    resultado = aplicar_filial_manutencao(
        registros,
        excecoes_placa_exclusivas={"ABC1D23": "GRITSCH - CRI"},
        contexto_filiais=contexto,
    )

    assert resultado.loc[0, "Filial_Final"] == "GRITSCH - CRI"
    assert resultado.loc[0, "Fonte_Filial_Final"] == "excecao_manual_tipo_custo"
    assert resultado.loc[0, "Garagem"] == "GRITSCH - CRI"
    assert resultado.loc[0, "Garagem (Original)"] == "GRITSCH - CTB"
    assert resultado.loc[0, "Centro de custo"] == "GRITSCH - CRI"
    assert resultado.loc[0, "Centro de custo (Original)"] == "GRITSCH - CSC"


def test_excecao_de_manutencao_e_aplicada_depois_do_historico(monkeypatch):
    from src import filial_mapping

    monkeypatch.setattr(
        filial_mapping,
        "EXCECOES_MANUTENCAO_ATIVAS",
        {"RHQ4D38": "GRITSCH - CWB (BASE)"},
    )
    registros = pd.DataFrame(
        {
            "Placa": ["RHQ-4D38"],
            "FILIAL": ["GRITSCH - GOI"],
            "Filial_Final": ["GRITSCH - GOI"],
            "Fonte_Filial_Final": ["historico_destino"],
            "IdUnidadeDeFaturamento": [65],
            "UnidadeDeFaturamento": ["RATEIO - GRI"],
            "FilialOperacional": ["GRITSCH - MATRIZ"],
            "MovFilialDestino": ["GRITSCH - MATRIZ"],
            "Natureza_Correta": ["03.01 - MANUTENÇÃO EM GERAL"],
        }
    )

    resultado = aplicar_excecoes_manutencao(
        registros,
        ids_unidades_faturamento={"GRITSCH - CWB (BASE)": 8},
    )

    assert resultado.loc[0, "FILIAL"] == "GRITSCH - CWB (BASE)"
    assert resultado.loc[0, "Filial_Final"] == "GRITSCH - CWB (BASE)"
    assert resultado.loc[0, "Fonte_Filial_Final"] == "excecao_custo_manutencao"
    assert resultado.loc[0, "IdUnidadeDeFaturamento"] == 8
    assert resultado.loc[0, "UnidadeDeFaturamento"] == "GRITSCH - CWB (BASE)"
    assert resultado.loc[0, "FilialOperacional"] == "GRITSCH - CWB (BASE)"
    assert resultado.loc[0, "MovFilialDestino"] == "GRITSCH - CWB (BASE)"
    assert resultado.loc[0, "FilialOperacional (Original)"] == "GRITSCH - MATRIZ"
    assert resultado.loc[0, "UnidadeDeFaturamento (Original)"] == "RATEIO - GRI"
    assert resultado.loc[0, "IdUnidadeDeFaturamento (Original)"] == 65
