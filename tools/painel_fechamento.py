"""Painel web local para auditar FKMs e administrar contatos de envio.

Uso:
    python -m tools.painel_fechamento
    python -m tools.painel_fechamento --porta 8765 --sem-abrir

O servidor escuta apenas em 127.0.0.1 e não envia dados para serviços externos.
"""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from email.message import EmailMessage
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from src import config
from src.enviar_emails import (
    ARQUIVO_EMAILS_FILIAIS,
    PADRAO_EMAIL,
    arquivos_para_anexar,
    carregar_destinatarios_csv,
    enviar_email_filial,
    obter_conexao_smtp,
)
from src.filial_mapping import (
    FILIAIS_ANEXADAS_JUNTO,
    FILIAIS_SEM_FKM,
    canonizar_filial_excecao,
)
from src.filiais_tratadas import EXCECOES_FORCADAS, FILIAIS_SEM_RETORNO, FILIAIS_VALIDAS
from tools import validar_retorno_fkms as auditoria
from tools.relatorio_manutencao import periodos_disponiveis, montar_relatorio, gerar_pdf
from tools.relatorio_manutencao import _manutencoes as lancamentos_manutencao_periodo
from tools.relatorio_manutencao import MESES as NOMES_MESES
from tools.filial_fkm import identificar_filial_fkm


RAIZ = Path(config.PROJECT_ROOT)
PASTA_WEB = RAIZ / "web" / "painel_fechamento"
LOGO = RAIZ / "assets" / "logo_gritsch.png"
ARQUIVO_CONTATOS = Path(ARQUIVO_EMAILS_FILIAIS)
DIRETORIO_BACKUPS_CONTATOS = RAIZ / "dados" / "backups" / "emails_filiais"
TRAVA_AUDITORIA = threading.Lock()
TRAVA_CONTATOS = threading.Lock()
CACHE_PAINEL = {"dados": None, "gerado_em": 0.0}
CACHE_CUSTOS = {"chave": None, "dados": None}
ARQUIVO_ESTADO_OPERACAO = RAIZ / "dados" / "painel" / "operacao.json"
TRAVA_ESTADO = threading.Lock()
TRAVA_JOB = threading.Lock()
JOB_ATUAL = None

ETAPAS_EXECUTAVEIS = {
    "fechamento": {
        "titulo": "Processar fechamento",
        "comando": lambda: [sys.executable, str(RAIZ / "fechar_mes.py")],
        "confirmacao": None,
    },
    "enviar_fkms": {
        "titulo": "Enviar FKMs às filiais",
        "comando": lambda: [sys.executable, "-m", "src.enviar_emails"],
        "confirmacao": "ENVIAR",
    },
    "pdf_mensal": {
        "titulo": "Gerar PDF mensal",
        "comando": lambda: [
            sys.executable,
            "-m",
            "src.gerar_pdf_mensal",
            "--mes",
            config.obter_numero_mes(),
            "--ano",
            config.ANO,
        ],
        "confirmacao": None,
    },
    "pdf_torre": {
        "titulo": "Gerar PDF semestral",
        "comando": lambda: [
            sys.executable,
            "-m",
            "src.gerar_pdf_torre",
            "--semestre",
            "1" if int(config.obter_numero_mes()) <= 6 else "2",
            "--ano",
            config.ANO,
        ],
        "confirmacao": None,
    },
    "arquivar": {
        "titulo": "Arquivar mês",
        "comando": lambda: [sys.executable, "-m", "tools.arquivar_mes"],
        "confirmacao": "ARQUIVAR",
    },
}


def _json_seguro(valor):
    """Converte valores Pandas/NumPy e datas em estruturas JSON válidas."""
    if valor is None:
        return None
    if isinstance(valor, dict):
        return {str(chave): _json_seguro(item) for chave, item in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [_json_seguro(item) for item in valor]
    if isinstance(valor, (datetime, pd.Timestamp)):
        return valor.isoformat()
    if isinstance(valor, np.generic):
        return _json_seguro(valor.item())
    if isinstance(valor, float) and (math.isnan(valor) or math.isinf(valor)):
        return None
    if pd.isna(valor) if not isinstance(valor, (str, bytes)) else False:
        return None
    return valor


def _nome_exibicao(pasta):
    candidatos = [
        nome
        for nome, pasta_mapeada in auditoria.MAPA_FILIAIS_NOME_PASTA.items()
        if pasta_mapeada == pasta and nome.startswith("Gritsch ")
    ]
    if candidatos:
        nome = min(candidatos, key=len).replace("Gritsch ", "", 1)
    else:
        nome = pasta.replace("GRITSCH - ", "")
    return nome


def _sigla(pasta):
    return pasta.replace("GRITSCH - ", "").replace(" (", " ").replace(")", "")


def _momento_arquivo(timestamp):
    return datetime.fromtimestamp(timestamp).astimezone().isoformat()


def _resultado_para_versao(resultado):
    return {
        "arquivo": resultado["arquivo"],
        "status": resultado["status"],
        "modificado_em": _momento_arquivo(resultado["modificado_em"]),
        "erros": len(resultado["erros"]),
        "avisos": len(resultado["avisos"]),
    }


def _normalizar_placa_web(valor):
    return "".join(caractere for caractere in str(valor or "").upper() if caractere.isalnum())


def _placas_bertuzo():
    return {
        _normalizar_placa_web(placa)
        for placa, filial in EXCECOES_FORCADAS.items()
        if filial == "GRITSCH - BERTUZO"
    }


def _aplicar_tolerancias_web(pasta, resultado):
    """Suaviza regras de apresentação sem alterar a auditoria oficial do terminal."""
    if pasta != "GRITSCH - CGR" or not resultado:
        return resultado
    toleradas = _placas_bertuzo()
    if not toleradas:
        return resultado

    ajustado = copy.deepcopy(resultado)
    valores = ajustado.get("valores_corretos", {})
    removidas = set()
    for chave, itens in list(valores.items()):
        if not isinstance(itens, list):
            continue
        mantidos = []
        for item in itens:
            placa = _normalizar_placa_web(item.get("placa") if isinstance(item, dict) else None)
            if placa and placa in toleradas:
                removidas.add(placa)
            else:
                mantidos.append(item)
        valores[chave] = mantidos

    def menciona_bertuzo(mensagem):
        normalizada = _normalizar_placa_web(mensagem)
        return any(placa in normalizada for placa in toleradas)

    ajustado["erros"] = [
        erro for erro in ajustado.get("erros", []) if not menciona_bertuzo(erro)
    ]
    resumo = auditoria.resumir_pendencias(valores)
    tem_pendencia = bool(
        resumo["divergencias_por_placa"]
        or resumo["placas_faltantes"]
        or resumo["placas_extras"]
        or resumo["outros"]
        or ajustado["erros"]
    )
    ajustado["status"] = "REJEITADO" if tem_pendencia else "APROVADO"
    if removidas:
        ajustado.setdefault("avisos", []).append(
            "Regra exclusiva do painel web: placas de Bertuzo podem permanecer no "
            "FKM de Campo Grande. A auditoria pelo terminal continua sinalizando-as."
        )
    return ajustado


def _montar_filial(pasta, resultados, compra_direta):
    resultados_web = [_aplicar_tolerancias_web(pasta, item) for item in resultados]
    versoes = sorted(
        resultados_web,
        key=lambda resultado: resultado["modificado_em"],
        reverse=True,
    )
    atual = versoes[0] if versoes else None
    if atual:
        resumo = auditoria.resumir_pendencias(atual["valores_corretos"])
        divergencias = [
            {"placa": placa, "itens": itens}
            for placa, itens in resumo["divergencias_por_placa"].items()
        ]
        fundo_fixo = atual["valores_corretos"].get("manut_por_fora", [])
        retorno = {
            "filial": pasta,
            "nome": _nome_exibicao(pasta),
            "sigla": _sigla(pasta),
            "status": atual["status"],
            "entregue": True,
            "arquivo": atual["arquivo"],
            "modificado_em": _momento_arquivo(atual["modificado_em"]),
            "quantidade_arquivos": len(versoes),
            "versoes": [_resultado_para_versao(item) for item in versoes],
            "erros": atual["erros"],
            "avisos": atual["avisos"],
            "pendencias": {
                "divergencias": divergencias,
                "placas_faltantes": resumo["placas_faltantes"],
                "placas_extras": resumo["placas_extras"],
                "outros": resumo["outros"],
                "falta_declarar": resumo["falta_declarar"],
                "declarado_a_mais": resumo["declarado_a_mais"],
                "fundo_fixo": fundo_fixo,
                "total_fundo_fixo": sum(
                    float(item.get("valor_fundo_fixo", 0) or 0)
                    for item in fundo_fixo
                ),
            },
        }
    else:
        retorno = {
            "filial": pasta,
            "nome": _nome_exibicao(pasta),
            "sigla": _sigla(pasta),
            "status": "AGUARDANDO",
            "entregue": False,
            "arquivo": None,
            "modificado_em": None,
            "quantidade_arquivos": 0,
            "versoes": [],
            "erros": [],
            "avisos": [],
            "pendencias": {
                "divergencias": [],
                "placas_faltantes": [],
                "placas_extras": [],
                "outros": [],
                "falta_declarar": 0.0,
                "declarado_a_mais": 0.0,
                "fundo_fixo": [],
                "total_fundo_fixo": 0.0,
            },
        }

    retorno["compra_direta"] = compra_direta or {
        "combustivel": 0.0,
        "arla": 0.0,
        "placas": [],
    }
    retorno["compra_direta"]["total"] = float(
        retorno["compra_direta"].get("combustivel", 0) or 0
    ) + float(retorno["compra_direta"].get("arla", 0) or 0)
    return retorno


def _aplicar_entregas_conjuntas_web(filiais):
    """No painel, a devolução da anfitriã vale também para a filial anexada."""
    por_filial = {item["filial"]: item for item in filiais}
    for anfitria, anexadas in FILIAIS_ANEXADAS_JUNTO.items():
        origem = por_filial.get(anfitria)
        if not origem:
            continue
        for filial_anexada in anexadas:
            destino = por_filial.get(filial_anexada)
            if not destino:
                continue
            if not origem["entregue"]:
                if not destino["entregue"]:
                    destino["origem_conjunta"] = anfitria
                    destino["origem_conjunta_nome"] = origem["nome"]
                continue
            destino.update(
                {
                    "status": origem["status"],
                    "entregue": True,
                    "arquivo": origem["arquivo"],
                    "modificado_em": origem["modificado_em"],
                    "quantidade_arquivos": origem["quantidade_arquivos"],
                    "versoes": copy.deepcopy(origem["versoes"]),
                    "erros": copy.deepcopy(origem["erros"]),
                    "avisos": [
                        f"Retorno conjunto: esta filial foi recebida e validada dentro do arquivo de {origem['nome']}."
                    ],
                    "pendencias": copy.deepcopy(origem["pendencias"]),
                    "origem_conjunta": anfitria,
                    "origem_conjunta_nome": origem["nome"],
                }
            )
    return filiais


def montar_dados_painel():
    """Monta o retrato atual do fechamento usando a auditoria oficial."""
    auditoria.limpar_caches_auditoria()
    pasta_retornos = RAIZ / "dados" / "retornados"
    pasta_historico = RAIZ / "dados" / "historico" / config.PASTA_PERIODO
    origem_dados = "RETORNOS"
    if (
        not auditoria.listar_arquivos_retorno(str(pasta_retornos))
        and pasta_historico.is_dir()
        and auditoria.listar_arquivos_retorno(str(pasta_historico))
    ):
        pasta_retornos = pasta_historico
        origem_dados = "HISTORICO"
    coleta = auditoria.coletar_resultados_auditoria(str(pasta_retornos))
    por_filial = {}
    desconhecidos = []
    for resultado in coleta["resultados"]:
        pasta = auditoria.MAPA_FILIAIS_NOME_PASTA.get(resultado["filial"])
        if pasta:
            por_filial.setdefault(pasta, []).append(resultado)
        else:
            desconhecidos.append(
                {
                    "arquivo": resultado["arquivo"],
                    "filial": resultado["filial"],
                    "erros": resultado["erros"],
                    "modificado_em": _momento_arquivo(resultado["modificado_em"]),
                }
            )

    compras = {
        item["filial"]: dict(item)
        for item in auditoria.resumo_compra_direta_do_mes()
    }
    anexadas_do_mes = {
        anexada
        for anfitria, anexadas in FILIAIS_ANEXADAS_JUNTO.items()
        if anfitria in coleta["esperadas"]
        for anexada in anexadas
    }
    pasta_mes = Path(auditoria._pasta_oficial_mes())
    sem_cobranca_visiveis = (
        {canonizar_filial_excecao(pasta.name) for pasta in pasta_mes.iterdir() if pasta.is_dir()}
        & (FILIAIS_SEM_RETORNO - FILIAIS_SEM_FKM)
        if pasta_mes.is_dir() else set()
    )
    pastas = sorted(set(coleta["esperadas"]) | set(por_filial) | anexadas_do_mes | sem_cobranca_visiveis)
    filiais = [
        _montar_filial(pasta, por_filial.get(pasta, []), compras.get(pasta))
        for pasta in pastas
    ]
    nomes_cadastrados = {
        contato["filial"]: contato["nome_exibicao"]
        for contato in carregar_destinatarios_csv(ARQUIVO_CONTATOS)
    }
    for filial in filiais:
        filial["nome"] = nomes_cadastrados.get(filial["filial"], filial["nome"])
    _aplicar_entregas_conjuntas_web(filiais)
    ordem_status = {"REJEITADO": 0, "AGUARDANDO": 1, "APROVADO": 2}
    filiais.sort(key=lambda item: (ordem_status[item["status"]], item["nome"]))

    esperadas = set(coleta["esperadas"])
    for filial in filiais:
        filial["retorno_exigido"] = filial["filial"] in esperadas
    filiais_esperadas = [item for item in filiais if item["filial"] in esperadas]
    cadastradas_sem_lista = FILIAIS_VALIDAS - {item["filial"] for item in filiais}
    anexadas = {anexada for filiais_anexadas in FILIAIS_ANEXADAS_JUNTO.values()
                for anexada in filiais_anexadas}
    resumo = {
        "filiais_cadastradas": len(FILIAIS_VALIDAS),
        "configuracoes_envio": sum(
            filial in FILIAIS_VALIDAS and filial not in anexadas | FILIAIS_SEM_FKM
            for filial in nomes_cadastrados
        ),
        "acompanhadas": len(filiais),
        "sem_retorno_exigido": [item["nome"] for item in filiais if not item["retorno_exigido"]],
        "fora_acompanhamento": [
            nomes_cadastrados.get(filial, _nome_exibicao(filial))
            for filial in sorted(cadastradas_sem_lista)
        ],
        "esperadas": len(filiais_esperadas),
        "entregues": sum(item["entregue"] for item in filiais_esperadas),
        "aprovadas": sum(item["status"] == "APROVADO" for item in filiais_esperadas),
        "rejeitadas": sum(item["status"] == "REJEITADO" for item in filiais_esperadas),
        "aguardando": sum(item["status"] == "AGUARDANDO" for item in filiais_esperadas),
        "falta_declarar": sum(
            item["pendencias"]["falta_declarar"] for item in filiais_esperadas
        ),
        "declarado_a_mais": sum(
            item["pendencias"]["declarado_a_mais"] for item in filiais_esperadas
        ),
        "arquivos_desconhecidos": len(desconhecidos),
    }
    return _json_seguro(
        {
            "periodo": {"mes": config.MES, "ano": config.ANO},
            "origem_dados": origem_dados,
            "atualizado_em": datetime.now().astimezone().isoformat(),
            "resumo": resumo,
            "filiais": filiais,
            "arquivos_desconhecidos": desconhecidos,
        }
    )


def obter_dados_painel(forcar=False):
    """Evita repetir a leitura pesada em recargas simultâneas do navegador."""
    with TRAVA_AUDITORIA:
        idade = time.monotonic() - CACHE_PAINEL["gerado_em"]
        if not forcar and CACHE_PAINEL["dados"] is not None and idade < 30:
            return CACHE_PAINEL["dados"]
        dados = montar_dados_painel()
        CACHE_PAINEL["dados"] = dados
        CACHE_PAINEL["gerado_em"] = time.monotonic()
        return dados


def _periodo_custos(chave):
    if chave is None:
        chave = f"{config.ANO}-{config.obter_numero_mes()}"
    if not isinstance(chave, str) or len(chave) != 7 or chave[4] != "-" or not chave[:4].isdigit() or not chave[5:].isdigit():
        raise ValueError("Competência inválida.")
    ano, mes = int(chave[:4]), int(chave[5:])
    if not 1 <= mes <= 12 or not 2024 <= ano <= datetime.now().year + 1:
        raise ValueError("Competência inválida.")
    nome = f"{NOMES_MESES[mes - 1]} {ano}"
    pasta = Path(config.DIRETORIO_BASE_SAIDA) / nome
    if not pasta.is_dir():
        pasta = RAIZ / "dados" / "historico" / nome
    return chave, nome, pasta


def montar_dados_custos(chave=None):
    """Soma lançamentos oficiais por filial e placa, incluindo frota sem custo."""
    chave, nome_periodo, pasta = _periodo_custos(chave)
    custos_arquivos = sorted(
        [*pasta.glob("*/Combustivel*.xlsx"), *pasta.glob("*/Manutencao*.xlsx")]
    )
    arquivos_fkm = (
        [Path(caminho) for caminho in auditoria.listar_arquivos_retorno(str(pasta))]
        if not custos_arquivos and pasta.is_dir() else []
    )
    if not custos_arquivos and not arquivos_fkm:
        return {"periodo": nome_periodo, "chave": chave, "disponivel": False,
                "motivo": "Não há planilhas de custo disponíveis para esta competência.",
                "filiais": [], "placas": []}
    frota_arquivos = sorted(pasta.glob("*/Frota*.xlsx"))
    chave_cache = (chave, tuple((str(p), p.stat().st_mtime_ns) for p in [*custos_arquivos, *frota_arquivos, *arquivos_fkm]))
    if CACHE_CUSTOS["chave"] == chave_cache:
        return CACHE_CUSTOS["dados"]
    placas = {}
    def registro(filial, placa):
        return placas.setdefault((filial, placa), {
            "filial": filial, "placa": placa, "grupo": "", "modelo": "",
            "situacao": "", "na_frota": False, "litros": 0.0,
            "combustivel": 0.0, "manutencao": 0.0, "total": 0.0,
        })

    for arquivo in custos_arquivos:
        filial = canonizar_filial_excecao(arquivo.parent.name)
        if filial not in FILIAIS_VALIDAS:
            continue
        combustivel = arquivo.name.startswith("Combustivel")
        livro = load_workbook(arquivo, read_only=True, data_only=True)
        try:
            aba = livro["Dados Brutos"]
            for linha in aba.iter_rows(min_row=2, values_only=True):
                if len(linha) <= 18 or not linha[7]:
                    continue
                placa = _normalizar_placa_web(linha[7])
                if len(placa) != 7:
                    continue
                item = registro(filial, placa)
                if combustivel:
                    item["combustivel"] += float(linha[17] or 0)
                    item["litros"] += float(linha[14] or 0)
                    item["modelo"] = item["modelo"] or str(linha[8] or "")
                else:
                    item["manutencao"] += float(linha[18] or 0)
        finally:
            livro.close()
    if not custos_arquivos:
        aba_esperada = f"fkm {chave[5:]}{chave[2:4]}"
        def valor_fkm(valor):
            numero = pd.to_numeric(valor, errors="coerce")
            return float(numero) if pd.notna(numero) else 0.0
        for arquivo in arquivos_fkm:
            filial = canonizar_filial_excecao(identificar_filial_fkm(arquivo.name))
            if filial not in FILIAIS_VALIDAS:
                continue
            with pd.ExcelFile(arquivo) as livro:
                aba = next((nome for nome in livro.sheet_names if nome.casefold().strip() == aba_esperada), None)
                if not aba:
                    continue
                planilha = pd.read_excel(livro, sheet_name=aba, header=None)
            for linha in planilha.itertuples(index=False, name=None):
                if len(linha) < 20:
                    continue
                placa = _normalizar_placa_web(linha[2])
                if len(placa) != 7:
                    continue
                item = registro(filial, placa)
                item["modelo"] = item["modelo"] or (str(linha[0]) if pd.notna(linha[0]) else "")
                item["combustivel"] += valor_fkm(linha[13])
                item["litros"] += valor_fkm(linha[12])
                item["manutencao"] += sum(valor_fkm(linha[i]) for i in (17, 18, 19))
    for arquivo in frota_arquivos:
        filial = canonizar_filial_excecao(arquivo.parent.name)
        if filial not in FILIAIS_VALIDAS:
            continue
        livro = load_workbook(arquivo, read_only=True, data_only=True)
        try:
            for linha in list(livro.worksheets[0].values)[1:]:
                if not linha[1]:
                    continue
                # O rodapé "Total de Veículos" põe a quantidade na coluna Placa.
                if str(linha[0] or "").strip().casefold().startswith("total de ve"):
                    continue
                placa = _normalizar_placa_web(linha[1])
                if len(placa) != 7:
                    continue
                item = registro(filial, placa)
                item["na_frota"] = True
                item["modelo"] = item["modelo"] or str(linha[2] or "")
                item["situacao"] = str(linha[5] or "")
        finally:
            livro.close()
    por_filial = {}
    for item in placas.values():
        item["total"] = item["combustivel"] + item["manutencao"]
        resumo = por_filial.setdefault(item["filial"], {
            "filial": item["filial"], "placas": 0, "na_frota": 0,
            "combustivel": 0.0, "manutencao": 0.0, "total": 0.0,
        })
        resumo["placas"] += 1
        resumo["na_frota"] += int(item["na_frota"])
        for campo in ("combustivel", "manutencao", "total"):
            resumo[campo] += item[campo]
    dados = {"periodo": nome_periodo, "chave": chave, "disponivel": True,
             "fonte": ("Dados Brutos das planilhas de cada filial" if custos_arquivos else
                       "FKMs devolvidos do histórico, valores consolidados por placa"), "filiais": sorted(por_filial.values(),
             key=lambda x: x["total"], reverse=True),
             "placas": sorted(placas.values(), key=lambda x: x["total"], reverse=True)}
    CACHE_CUSTOS.update(chave=chave_cache, dados=dados)
    return dados


def montar_variacao_custos(chave):
    atual = montar_dados_custos(chave)
    ano, mes = map(int, chave.split("-"))
    anterior = f"{ano - 1}-12" if mes == 1 else f"{ano}-{mes - 1:02d}"
    try:
        registros_anteriores = lancamentos_manutencao_periodo(anterior)
    except FileNotFoundError:
        return {"periodo_anterior": anterior, "disponivel": False,
                "motivo": "Não há manutenção do mês anterior para comparar.",
                "filiais": [], "placas": []}
    por_placa_atual = {(item["filial"], item["placa"]): item["manutencao"]
                       for item in atual["placas"] if item["manutencao"] > 0}
    por_placa_anterior = {}
    for item in registros_anteriores:
        filial = canonizar_filial_excecao(f"GRITSCH - {item['filial']}")
        if filial:
            chave_placa = (filial, item["placa"])
            por_placa_anterior[chave_placa] = por_placa_anterior.get(chave_placa, 0) + item["valor"]
    placas = []
    filial_atual, filial_anterior = {}, {}
    for (filial, placa) in por_placa_atual.keys() | por_placa_anterior.keys():
        valor_atual = por_placa_atual.get((filial, placa), 0)
        valor_anterior = por_placa_anterior.get((filial, placa), 0)
        placas.append({"filial": filial, "placa": placa,
                       "atual": round(valor_atual, 2), "anterior": round(valor_anterior, 2),
                       "diferenca": round(valor_atual - valor_anterior, 2)})
        filial_atual[filial] = filial_atual.get(filial, 0) + valor_atual
        filial_anterior[filial] = filial_anterior.get(filial, 0) + valor_anterior
    filiais = [{"filial": filial, "atual": round(filial_atual.get(filial, 0), 2),
                "anterior": round(filial_anterior.get(filial, 0), 2),
                "diferenca": round(filial_atual.get(filial, 0) - filial_anterior.get(filial, 0), 2)}
               for filial in filial_atual.keys() | filial_anterior.keys()]
    return {"periodo_anterior": anterior, "disponivel": True,
            "total_atual": round(sum(filial_atual.values()), 2),
            "total_anterior": round(sum(filial_anterior.values()), 2),
            "fontes_diferentes": atual["fonte"].startswith("Dados Brutos") !=
                                  (registros_anteriores[0]["origem"] == "Dados Brutos"),
            "filiais": sorted(filiais, key=lambda item: item["diferenca"], reverse=True),
            "placas": sorted(placas, key=lambda item: item["diferenca"], reverse=True)}


def detalhar_custo_placa(filial, placa, chave=None):
    filial = canonizar_filial_excecao(filial)
    placa = _normalizar_placa_web(placa)
    if filial not in FILIAIS_VALIDAS or len(placa) != 7:
        raise ValueError("Filial ou placa inválida.")
    base = montar_dados_custos(chave)
    if not any(p["filial"] == filial and p["placa"] == placa for p in base["placas"]):
        raise KeyError("Placa não encontrada na competência.")
    _, _, pasta = _periodo_custos(chave)
    detalhes = []
    for diretorio in pasta.iterdir():
        if not diretorio.is_dir() or canonizar_filial_excecao(diretorio.name) != filial:
            continue
        for prefixo, tipo in (("Combustivel", "Combustível"), ("Manutencao", "Manutenção")):
            for arquivo in diretorio.glob(f"{prefixo}*.xlsx"):
                livro = load_workbook(arquivo, read_only=True, data_only=True)
                try:
                    aba = livro["Dados Brutos"]
                    for linha in aba.iter_rows(min_row=2, values_only=True):
                        indice_placa = 7
                        if len(linha) <= indice_placa or _normalizar_placa_web(linha[indice_placa]) != placa:
                            continue
                        if tipo == "Combustível":
                            data, descricao, natureza, valor = linha[2], linha[4], linha[15], linha[17]
                        else:
                            data = linha[27] if len(linha) > 27 else None
                            descricao, natureza, valor = linha[8], linha[15], linha[18]
                        detalhes.append({"tipo": tipo, "data": data.isoformat() if hasattr(data, "isoformat") else str(data or ""),
                                         "descricao": str(descricao or ""), "natureza": str(natureza or ""),
                                         "valor": float(valor or 0)})
                finally:
                    livro.close()
    detalhes.sort(key=lambda x: x["data"], reverse=True)
    if not detalhes:
        item = next(p for p in base["placas"] if p["filial"] == filial and p["placa"] == placa)
        detalhes = [
            {"tipo": tipo, "data": "", "descricao": "Valor consolidado no FKM devolvido",
             "natureza": "Sem lançamentos individuais neste arquivo", "valor": item[campo]}
            for tipo, campo in (("Combustível", "combustivel"), ("Manutenção", "manutencao"))
            if item[campo] > 0
        ]
    return {"filial": filial, "placa": placa, "lancamentos": detalhes,
            "aviso": ("O FKM arquivado informa valores consolidados por placa; não contém os lançamentos individuais."
                      if base["fonte"].startswith("FKMs") else
                      "O total do ranking soma estes lançamentos das planilhas de combustível e manutenção da filial.")}


def _sem_duplicados(valores):
    return list(dict.fromkeys(valores))


def _normalizar_lista_emails(valores, campo):
    if valores is None:
        return []
    if not isinstance(valores, list):
        raise ValueError(f"{campo} deve ser uma lista de endereços.")
    normalizados = []
    for valor in valores:
        email = str(valor or "").strip().lower()
        if not email:
            continue
        if PADRAO_EMAIL.fullmatch(email) is None:
            raise ValueError(f"E-mail inválido em {campo}: {email}")
        normalizados.append(email)
    return _sem_duplicados(normalizados)


def normalizar_contato(dados):
    """Valida e normaliza um registro antes de gravá-lo no CSV oficial."""
    if not isinstance(dados, dict):
        raise ValueError("Dados do contato inválidos.")
    filial = canonizar_filial_excecao(dados.get("filial"))
    if filial is None or filial not in FILIAIS_VALIDAS:
        raise ValueError("Selecione uma filial válida.")
    nome_exibicao = " ".join(str(dados.get("nome_exibicao") or "").split())
    if not nome_exibicao:
        raise ValueError("Informe o nome de exibição.")
    responsavel = " ".join(str(dados.get("responsavel") or "").split())
    destinatarios = _normalizar_lista_emails(
        dados.get("destinatarios"), "destinatários"
    )
    if not destinatarios:
        raise ValueError("Informe pelo menos um destinatário principal.")
    cc = _normalizar_lista_emails(dados.get("cc"), "cópias")
    cc = [email for email in cc if email not in destinatarios]
    return {
        "filial": filial,
        "nome_exibicao": nome_exibicao,
        "responsavel": responsavel,
        "destinatarios": destinatarios,
        "cc": cc,
    }


def _contatos_comparaveis(contatos):
    return sorted(
        (
            contato["filial"],
            contato["nome_exibicao"],
            contato["responsavel"],
            tuple(contato["destinatarios"]),
            tuple(contato["cc"]),
        )
        for contato in contatos
    )


def _escrever_csv_contatos(caminho, contatos):
    with open(caminho, "w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.writer(arquivo, lineterminator="\n")
        escritor.writerow(["Filial", "Nome_Exibicao", "Responsavel", "Email", "Cc"])
        for contato in sorted(contatos, key=lambda item: item["filial"]):
            escritor.writerow(
                [
                    contato["filial"],
                    contato["nome_exibicao"],
                    contato["responsavel"],
                    ";".join(contato["destinatarios"]),
                    ";".join(contato["cc"]),
                ]
            )


def salvar_contatos_csv(
    contatos,
    caminho=ARQUIVO_CONTATOS,
    diretorio_backups=DIRETORIO_BACKUPS_CONTATOS,
):
    """Valida, cria backup e substitui o CSV de forma atômica."""
    caminho = Path(caminho)
    diretorio_backups = Path(diretorio_backups)
    normalizados = [normalizar_contato(contato) for contato in contatos]
    filiais = [contato["filial"] for contato in normalizados]
    if len(filiais) != len(set(filiais)):
        raise ValueError("Há filiais duplicadas na configuração.")

    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = None
    backup = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8-sig",
            newline="",
            delete=False,
            dir=caminho.parent,
            prefix="emails_filiais_",
            suffix=".tmp",
        ) as arquivo_temporario:
            temporario = Path(arquivo_temporario.name)
        _escrever_csv_contatos(temporario, normalizados)

        relidos = carregar_destinatarios_csv(temporario)
        if _contatos_comparaveis(relidos) != _contatos_comparaveis(normalizados):
            raise ValueError("A validação do arquivo salvo não reproduziu os dados informados.")

        if caminho.exists():
            diretorio_backups.mkdir(parents=True, exist_ok=True)
            carimbo = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            backup = diretorio_backups / f"backup_emails_filiais_{carimbo}.csv"
            shutil.copy2(caminho, backup)
        os.replace(temporario, caminho)
        temporario = None
        return backup
    finally:
        if temporario is not None and temporario.exists():
            temporario.unlink()


def _backups_disponiveis(diretorio_backups=DIRETORIO_BACKUPS_CONTATOS):
    diretorio = Path(diretorio_backups)
    if not diretorio.is_dir():
        return []
    return sorted(
        diretorio.glob("backup_emails_filiais_*.csv"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )


def restaurar_ultimo_backup(
    caminho=ARQUIVO_CONTATOS,
    diretorio_backups=DIRETORIO_BACKUPS_CONTATOS,
):
    """Restaura o backup mais recente e preserva o estado substituído."""
    caminho = Path(caminho)
    diretorio_backups = Path(diretorio_backups)
    backups = _backups_disponiveis(diretorio_backups)
    if not backups:
        raise FileNotFoundError("Nenhum backup disponível para restauração.")
    origem = backups[0]
    contatos_backup = carregar_destinatarios_csv(origem)
    if not contatos_backup:
        raise ValueError("O backup mais recente não contém contatos válidos.")

    temporario = None
    try:
        with NamedTemporaryFile(
            delete=False,
            dir=caminho.parent,
            prefix="restaurar_emails_",
            suffix=".tmp",
        ) as arquivo_temporario:
            temporario = Path(arquivo_temporario.name)
        shutil.copy2(origem, temporario)
        if caminho.exists():
            carimbo = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            estado_anterior = (
                diretorio_backups / f"pre_restauracao_emails_filiais_{carimbo}.csv"
            )
            shutil.copy2(caminho, estado_anterior)
        os.replace(temporario, caminho)
        temporario = None
        restaurado = origem.with_name(origem.name.replace("backup_", "restaurado_", 1))
        os.replace(origem, restaurado)
        return restaurado
    finally:
        if temporario is not None and temporario.exists():
            temporario.unlink()


def _filiais_especiais():
    anexadas = {
        filial_anexada: anfitria
        for anfitria, filiais in FILIAIS_ANEXADAS_JUNTO.items()
        for filial_anexada in filiais
    }
    return anexadas


def montar_dados_contatos(
    caminho=ARQUIVO_CONTATOS,
    diretorio_backups=DIRETORIO_BACKUPS_CONTATOS,
):
    """Retorna as filiais oficiais combinadas com a configuração de e-mail."""
    contatos_lidos = carregar_destinatarios_csv(caminho)
    por_filial = {contato["filial"]: contato for contato in contatos_lidos}
    anexadas = _filiais_especiais()
    linhas = []
    for filial in sorted(FILIAIS_VALIDAS):
        contato = por_filial.get(filial)
        anfitria = anexadas.get(filial)
        sem_fkm = filial in FILIAIS_SEM_FKM
        especial = bool(anfitria or sem_fkm)
        if anfitria:
            entrega = "ANEXADA"
            motivo = f"Arquivos enviados junto com {anfitria.replace('GRITSCH - ', '')}."
        elif sem_fkm:
            entrega = "SEM_FKM"
            motivo = "Filial interna sem devolução de FKM."
        elif filial in FILIAIS_SEM_RETORNO:
            entrega = "SEM_RETORNO"
            motivo = "Recebe o FKM inicial, mas não precisa devolvê-lo."
        else:
            entrega = "NORMAL"
            motivo = "Envio próprio para os destinatários cadastrados."

        if especial:
            status = "ESPECIAL"
        elif contato is None:
            status = "SEM_CADASTRO"
        elif not contato["responsavel"]:
            status = "PENDENCIA"
        else:
            status = "OK"
        linhas.append(
            {
                "filial": filial,
                "sigla": _sigla(filial),
                "nome_exibicao": (
                    contato["nome_exibicao"] if contato else _nome_exibicao(filial)
                ),
                "responsavel": contato["responsavel"] if contato else "",
                "destinatarios": contato["destinatarios"] if contato else [],
                "cc": contato["cc"] if contato else [],
                "cadastrado": contato is not None,
                "editavel": not especial,
                "status": status,
                "entrega": entrega,
                "motivo": motivo,
                "anfitria": anfitria,
                "anexos_incluidos": FILIAIS_ANEXADAS_JUNTO.get(filial, []),
            }
        )
    linhas.sort(key=lambda item: item["nome_exibicao"])
    backups = _backups_disponiveis(diretorio_backups)
    resumo = {
        "filiais": len(FILIAIS_VALIDAS),
        "cadastradas": len(contatos_lidos),
        "pendencias": sum(
            item["status"] in {"PENDENCIA", "SEM_CADASTRO"} for item in linhas
        ),
        "especiais": sum(item["status"] == "ESPECIAL" for item in linhas),
        "destinatarios": sum(len(item["destinatarios"]) for item in linhas),
        "copias": sum(len(item["cc"]) for item in linhas),
    }
    return {
        "periodo": {"mes": config.MES, "ano": config.ANO},
        "resumo": resumo,
        "contatos": linhas,
        "filiais_disponiveis": [
            item["filial"]
            for item in linhas
            if item["editavel"] and not item["cadastrado"]
        ],
        "backup": {
            "disponivel": bool(backups),
            "criado_em": (
                _momento_arquivo(backups[0].stat().st_mtime) if backups else None
            ),
        },
    }


def criar_contato(dados):
    contato = normalizar_contato(dados)
    if contato["filial"] in _filiais_especiais() or contato["filial"] in FILIAIS_SEM_FKM:
        raise ValueError("Esta filial usa uma regra especial e não possui envio próprio.")
    atuais = carregar_destinatarios_csv(ARQUIVO_CONTATOS)
    if any(item["filial"] == contato["filial"] for item in atuais):
        raise FileExistsError("A filial já possui uma configuração de e-mail.")
    salvar_contatos_csv([*atuais, contato])


def atualizar_contato(filial_original, dados):
    filial_original = canonizar_filial_excecao(filial_original)
    if filial_original is None:
        raise KeyError("Filial não encontrada.")
    contato = normalizar_contato(dados)
    if contato["filial"] != filial_original:
        raise ValueError("A filial de um cadastro existente não pode ser alterada.")
    atuais = carregar_destinatarios_csv(ARQUIVO_CONTATOS)
    encontrado = False
    novos = []
    for item in atuais:
        if item["filial"] == filial_original:
            novos.append(contato)
            encontrado = True
        else:
            novos.append(item)
    if not encontrado:
        raise KeyError("Configuração de e-mail não encontrada.")
    salvar_contatos_csv(novos)


def excluir_contato(filial):
    filial = canonizar_filial_excecao(filial)
    if filial is None:
        raise KeyError("Filial não encontrada.")
    atuais = carregar_destinatarios_csv(ARQUIVO_CONTATOS)
    novos = [item for item in atuais if item["filial"] != filial]
    if len(novos) == len(atuais):
        raise KeyError("Configuração de e-mail não encontrada.")
    salvar_contatos_csv(novos)


def _estado_operacao_vazio():
    return {"periodo": config.PASTA_PERIODO, "excecoes_revisadas": None, "execucoes": {}, "cobrancas": []}


def _arquivo_estado_da_competencia():
    """Um arquivo por competência preserva o histórico após a virada do mês."""
    nome = f"operacao_{config.ANO}_{config.obter_numero_mes()}.json"
    return ARQUIVO_ESTADO_OPERACAO.with_name(nome)


def _ler_estado_operacao():
    with TRAVA_ESTADO:
        caminho = _arquivo_estado_da_competencia()
        # Compatibilidade com a primeira versão, que usava um único operacao.json.
        if not caminho.exists() and ARQUIVO_ESTADO_OPERACAO.exists():
            caminho = ARQUIVO_ESTADO_OPERACAO
        if not caminho.exists():
            return _estado_operacao_vazio()
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return _estado_operacao_vazio()
        if dados.get("periodo") != config.PASTA_PERIODO:
            return _estado_operacao_vazio()
        base = _estado_operacao_vazio()
        base.update(dados)
        return base


def _salvar_estado_operacao(dados):
    with TRAVA_ESTADO:
        caminho = _arquivo_estado_da_competencia()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        temporario = caminho.with_suffix(".tmp")
        temporario.write_text(
            json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(temporario, caminho)


def registrar_excecoes_revisadas(revisadas=True):
    dados = _ler_estado_operacao()
    dados["excecoes_revisadas"] = (
        datetime.now().astimezone().isoformat() if revisadas else None
    )
    _salvar_estado_operacao(dados)


def registrar_envio_externo(enviado=True):
    """Registra um disparo feito fora do painel, sem enviar nenhuma mensagem."""
    dados = _ler_estado_operacao()
    execucoes = dados.setdefault("execucoes", {})
    if enviado:
        execucoes["enviar_fkms"] = {
            "status": "SUCESSO",
            "finalizado_em": datetime.now().astimezone().isoformat(),
            "detalhe": "Envio realizado fora do painel e confirmado manualmente.",
            "origem": "EXTERNO",
        }
    else:
        execucoes.pop("enviar_fkms", None)
    _salvar_estado_operacao(dados)


def _registrar_execucao(etapa, status, detalhe=None):
    dados = _ler_estado_operacao()
    dados.setdefault("execucoes", {})[etapa] = {
        "status": status,
        "finalizado_em": datetime.now().astimezone().isoformat(),
        "detalhe": detalhe,
        "origem": "PAINEL",
    }
    _salvar_estado_operacao(dados)


def reenviar_fkm_filial(filial):
    """Reenvia uma filial sem reabrir ou repetir o disparo geral."""
    with TRAVA_JOB:
        if JOB_ATUAL and JOB_ATUAL["status"] == "EXECUTANDO":
            raise FileExistsError("Aguarde a etapa em execução terminar.")
    estado = _ler_estado_operacao()
    if estado.get("execucoes", {}).get("enviar_fkms", {}).get("status") != "SUCESSO":
        raise ValueError("Conclua o envio inicial antes de reenviar uma filial.")
    contato = next(
        (item for item in carregar_destinatarios_csv() if item["filial"] == filial),
        None,
    )
    if contato is None:
        raise ValueError("Filial sem contato de envio cadastrado.")
    arquivos = arquivos_para_anexar(filial)
    if not arquivos:
        raise ValueError("A filial não possui planilhas para reenviar nesta competência.")
    servidor = obter_conexao_smtp()
    try:
        enviado = enviar_email_filial(
            servidor, filial, contato["nome_exibicao"], contato["responsavel"],
            ";".join(contato["destinatarios"]), ";".join(contato["cc"]),
            config.PASTA_PERIODO,
        )
    finally:
        servidor.quit()
    if not enviado:
        raise RuntimeError("O envio individual não foi concluído.")
    estado = _ler_estado_operacao()
    estado.setdefault("reenvios", []).append({
        "filial": filial,
        "enviado_em": datetime.now().astimezone().isoformat(),
        "anexos": len(arquivos),
    })
    _salvar_estado_operacao(estado)
    return len(arquivos)


def _executar_job(etapa, comando):
    global JOB_ATUAL
    try:
        ambiente = os.environ.copy()
        # No Windows, stdout redirecionado para PIPE costuma cair em cp1252.
        # Os scripts do FKM imprimem acentos e emojis; force UTF-8 no processo
        # filho para que a geração não falhe antes mesmo de começar.
        ambiente["PYTHONIOENCODING"] = "utf-8"
        ambiente["PYTHONUTF8"] = "1"
        ambiente["PYTHONUNBUFFERED"] = "1"
        processo = subprocess.Popen(
            comando,
            cwd=RAIZ,
            env=ambiente,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        with TRAVA_JOB:
            JOB_ATUAL["pid"] = processo.pid
        for linha in processo.stdout or []:
            with TRAVA_JOB:
                JOB_ATUAL["log"].append(linha.rstrip())
                JOB_ATUAL["log"] = JOB_ATUAL["log"][-600:]
        codigo = processo.wait()
        status = "SUCESSO" if codigo == 0 else "ERRO"
        detalhe = None if codigo == 0 else f"Processo encerrado com código {codigo}."
        if etapa == "enviar_fkms" and status == "SUCESSO":
            with TRAVA_JOB:
                linhas = list(JOB_ATUAL["log"])
            resumo_falhas = next(
                (linha for linha in linhas if "Falhas/Ignorados:" in linha), None
            )
            if resumo_falhas and not resumo_falhas.rstrip().endswith(": 0"):
                status = "ERRO"
                detalhe = "O disparo terminou com filiais ignoradas ou com falha; revise o log."
    except Exception as erro:
        status, detalhe = "ERRO", str(erro)
        with TRAVA_JOB:
            JOB_ATUAL["log"].append(f"ERRO: {erro}")
    _registrar_execucao(etapa, status, detalhe)
    with TRAVA_JOB:
        JOB_ATUAL.update(
            {
                "status": status,
                "detalhe": detalhe,
                "finalizado_em": datetime.now().astimezone().isoformat(),
            }
        )
        retrato = {**JOB_ATUAL, "log": list(JOB_ATUAL["log"])}
    estado = _ler_estado_operacao()
    estado["ultimo_job"] = retrato
    _salvar_estado_operacao(estado)


def iniciar_etapa(etapa, confirmacao=None):
    global JOB_ATUAL
    definicao = ETAPAS_EXECUTAVEIS.get(etapa)
    if definicao is None:
        raise KeyError("Etapa desconhecida.")
    exigida = definicao["confirmacao"]
    if exigida and str(confirmacao or "").strip().upper() != exigida:
        raise ValueError(f"Confirme a ação digitando {exigida}.")
    estado = _ler_estado_operacao()
    if etapa == "fechamento" and not estado.get("excecoes_revisadas"):
        raise ValueError("Marque as exceções como revisadas antes de processar o fechamento.")
    if etapa == "enviar_fkms":
        envio_anterior = estado.get("execucoes", {}).get("enviar_fkms", {})
        if envio_anterior.get("status") == "SUCESSO":
            raise FileExistsError(
                "As planilhas desta competência já estão marcadas como enviadas. Reabra a etapa antes de reenviar."
            )
        saida = Path(config.DIRETORIO_BASE_SAIDA) / config.PASTA_PERIODO
        if not saida.is_dir() or not any(saida.rglob("*.xlsx")):
            raise ValueError("Nenhuma planilha do período foi gerada para envio.")
    if etapa == "arquivar":
        historico = RAIZ / "dados" / "historico" / config.PASTA_PERIODO
        tratados = Path(config.DIRETORIO_BASE_SAIDA) / config.PASTA_PERIODO
        retornados = RAIZ / "dados" / "retornados"
        pendentes = (any(tratados.rglob("*.xlsx")) if tratados.is_dir() else False) or (
            any(p.suffix.lower() in {".xls", ".xlsx", ".csv", ".bak"}
                for p in retornados.iterdir() if p.is_file()) if retornados.is_dir() else False
        )
        if historico.is_dir() and any(historico.iterdir()) and not pendentes:
            criado_em = datetime.fromtimestamp(historico.stat().st_ctime).astimezone()
            raise FileExistsError(
                "Esta competência já foi arquivada em "
                f"{criado_em.strftime('%d/%m/%Y às %H:%M')}."
            )
        resumo = obter_dados_painel(forcar=True)["resumo"]
        if resumo["aguardando"] or resumo["rejeitadas"]:
            raise ValueError(
                "O mês ainda possui retornos aguardando ou com erros; conclua a validação antes de arquivar."
            )
    with TRAVA_JOB:
        if JOB_ATUAL and JOB_ATUAL["status"] == "EXECUTANDO":
            raise FileExistsError("Já existe uma etapa em execução.")
        JOB_ATUAL = {
            "etapa": etapa,
            "titulo": definicao["titulo"],
            "status": "EXECUTANDO",
            "iniciado_em": datetime.now().astimezone().isoformat(),
            "finalizado_em": None,
            "pid": None,
            "log": [],
            "detalhe": None,
        }
        retrato = dict(JOB_ATUAL)
    threading.Thread(
        target=_executar_job,
        args=(etapa, definicao["comando"]()),
        daemon=True,
        name=f"fkm-{etapa}",
    ).start()
    return retrato


def obter_job_atual():
    with TRAVA_JOB:
        if not JOB_ATUAL:
            return None
        retorno = dict(JOB_ATUAL)
        retorno["log"] = list(JOB_ATUAL["log"])
        return retorno


def montar_status_job(estado=None):
    """Andamento leve para o terminal do painel, sem recalcular a auditoria."""
    estado = estado if estado is not None else _ler_estado_operacao()
    job = obter_job_atual() or estado.get("ultimo_job")
    if not job:
        execucoes = estado.get("execucoes", {})
        concluidas = [
            (etapa, registro) for etapa, registro in execucoes.items()
            if registro.get("finalizado_em")
        ]
        if concluidas:
            etapa, registro = max(concluidas, key=lambda item: item[1]["finalizado_em"])
            job = {
                "etapa": etapa,
                "titulo": ETAPAS_EXECUTAVEIS.get(etapa, {}).get("titulo", etapa),
                "status": registro["status"],
                "iniciado_em": None,
                "finalizado_em": registro["finalizado_em"],
                "pid": None,
                "log": [registro.get("detalhe") or "Execução concluída. O log da sessão anterior não está disponível."],
                "detalhe": registro.get("detalhe"),
            }
    return {"job": job, "execucoes": estado.get("execucoes", {})}


def _contagens_excecoes():
    from src import excecoes_custos, filiais_tratadas

    return {
        "placas_forcadas": len(filiais_tratadas.EXCECOES_FORCADAS),
        "placas_excluidas": len(filiais_tratadas.PLACAS_EXCLUIDAS),
        "combustivel": len(excecoes_custos.EXCECOES_COMBUSTIVEL),
        "manutencao": len(excecoes_custos.EXCECOES_MANUTENCAO),
        "pneus": len(excecoes_custos.EXCECOES_PNEUS),
        "lataria": len(excecoes_custos.EXCECOES_LATARIA),
    }


def montar_dados_operacao():
    estado = _ler_estado_operacao()
    auditoria_atual = obter_dados_painel()
    cobrancas_pendentes = montar_dados_cobranca()
    saida = Path(config.DIRETORIO_BASE_SAIDA) / config.PASTA_PERIODO
    historico = RAIZ / "dados" / "historico" / config.PASTA_PERIODO
    saida_efetiva = saida if saida.is_dir() else historico
    arquivos_saida = list(saida_efetiva.rglob("*.xlsx")) if saida_efetiva.is_dir() else []
    pdf_mensal = RAIZ / f"Torre_Controle_Mensal_{config.ANO}_{config.obter_numero_mes()}.pdf"
    semestre = 1 if int(config.obter_numero_mes()) <= 6 else 2
    pdf_torre = RAIZ / f"Torre_Controle_{config.ANO}_S{semestre}.pdf"
    return {
        "periodo": {"mes": config.MES, "ano": config.ANO},
        "excecoes": {
            **_contagens_excecoes(),
            "revisadas_em": estado.get("excecoes_revisadas"),
        },
        "saida": {"existe": saida_efetiva.is_dir(), "arquivos": len(arquivos_saida)},
        "auditoria": auditoria_atual["resumo"],
        "cobrancas_pendentes": {
            "total": cobrancas_pendentes["total"],
            "aptas": cobrancas_pendentes["aptas"],
        },
        "execucoes": estado.get("execucoes", {}),
        "filiais_envio": [
            {"filial": item["filial"], "nome": item["nome_exibicao"]}
            for item in carregar_destinatarios_csv()
        ],
        "reenvios": estado.get("reenvios", [])[-20:],
        "cobrancas": estado.get("cobrancas", [])[-20:],
        "artefatos": {
            "pdf_mensal": pdf_mensal.exists(),
            "pdf_torre": pdf_torre.exists(),
            "arquivado": historico.is_dir() and any(historico.iterdir()),
        },
        "job": montar_status_job(estado)["job"],
        "chat_configurado": bool(os.getenv("GOOGLE_CHAT_WEBHOOK_URL")),
    }


def montar_dados_cobranca():
    painel = obter_dados_painel()
    contatos = montar_dados_contatos()["contatos"]
    por_filial = {item["filial"]: item for item in contatos}
    anexadas = set(_filiais_especiais())
    ignoradas = set(FILIAIS_SEM_RETORNO) | anexadas
    pendentes = []
    for filial in painel["filiais"]:
        if filial["status"] != "AGUARDANDO" or filial["filial"] in ignoradas:
            continue
        contato = por_filial.get(filial["filial"])
        pendentes.append(
            {
                "filial": filial["filial"],
                "nome": filial["nome"],
                "sigla": filial["sigla"],
                "responsavel": contato["responsavel"] if contato else "",
                "destinatarios": contato["destinatarios"] if contato else [],
                "cc": contato["cc"] if contato else [],
                "pode_enviar": bool(contato and contato["destinatarios"]),
                "motivo_bloqueio": None if contato and contato["destinatarios"] else "Sem destinatário cadastrado.",
            }
        )
    return {
        "periodo": painel["periodo"],
        "pendentes": pendentes,
        "total": len(pendentes),
        "aptas": sum(item["pode_enviar"] for item in pendentes),
        "ignoradas": sorted(ignoradas),
        "chat_configurado": bool(os.getenv("GOOGLE_CHAT_WEBHOOK_URL")),
    }


def _corpo_cobranca(item):
    saudacao = item["responsavel"].strip() or f"equipe de {item['nome']}"
    assunto = f"Pendência de envio FKM - {config.MES}/{config.ANO} - {item['nome']}"
    texto = (
        f"Olá, {saudacao}.\n\n"
        f"Ainda não identificamos o retorno do FKM de {config.MES}/{config.ANO} "
        f"da filial {item['nome']}. Por favor, encaminhe o arquivo preenchido para "
        "torredecontrole@gritsch.com.br.\n\n"
        "Se o envio já foi realizado, desconsidere esta mensagem e nos avise para conferência.\n\n"
        "Atenciosamente,\nTorre de Controle\nGRITSCH Transportes"
    )
    return assunto, texto


def _moeda_br(valor):
    numero = float(valor or 0)
    formatado = f"{numero:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {formatado}"


def _texto_cobranca_correcao(filial, contato):
    pendencias = filial["pendencias"]
    responsavel = contato.get("responsavel", "").strip() or f"equipe de {filial['nome']}"
    assunto = f"Correções necessárias no FKM - {config.MES}/{config.ANO} - {filial['nome']}"
    linhas = [
        f"Olá, {responsavel}.",
        "",
        f"Recebemos o FKM de {config.MES}/{config.ANO} da filial {filial['nome']}, "
        "mas a validação encontrou os pontos abaixo:",
        "",
    ]
    for grupo in pendencias["divergencias"]:
        linhas.append(f"PLACA {grupo['placa']} — ajustar valores")
        for item in grupo["itens"]:
            unidade = " L" if item.get("litro") else ""
            if unidade:
                informado = f"{float(item.get('fkm') or 0):.2f}".replace(".", ",") + unidade
                correto = f"{float(item.get('oficial') or 0):.2f}".replace(".", ",") + unidade
            else:
                informado = _moeda_br(item.get("fkm"))
                correto = _moeda_br(item.get("oficial"))
            linhas.append(f"  • {item['campo']}: informado {informado}; correto {correto}.")
        linhas.append("")
    if pendencias["placas_faltantes"]:
        linhas.append("INCLUIR NO FKM")
        for item in pendencias["placas_faltantes"]:
            linhas.append(f"  • {item['placa']} — {item.get('modelo') or 'modelo não informado'}.")
        linhas.append("")
    if pendencias["placas_extras"]:
        linhas.append("RETIRAR DO FKM")
        for item in pendencias["placas_extras"]:
            detalhe = item.get("localizacao") or item.get("sugestao") or "placa não pertence à filial"
            linhas.append(f"  • {item['placa']} — {detalhe}.")
        linhas.append("")
    if pendencias["outros"]:
        linhas.append("OUTROS PONTOS")
        linhas.extend(f"  • {mensagem}" for mensagem in pendencias["outros"])
        linhas.append("")
    linhas.extend(
        [
            "Por favor, corrija a planilha e encaminhe uma nova versão para "
            "torredecontrole@gritsch.com.br.",
            "",
            "Atenciosamente,",
            "Torre de Controle",
            "GRITSCH Transportes",
        ]
    )
    return assunto, "\n".join(linhas)


def enviar_cobranca_correcao(filial_chave):
    filial_chave = canonizar_filial_excecao(filial_chave)
    if filial_chave is None:
        raise KeyError("Filial não encontrada.")
    painel = obter_dados_painel(forcar=True)
    filial = next(
        (item for item in painel["filiais"] if item["filial"] == filial_chave), None
    )
    if filial is None:
        raise KeyError("Filial não encontrada no acompanhamento atual.")
    if filial.get("origem_conjunta"):
        raise ValueError("Esta filial é recebida junto com a anfitriã; envie a correção pela filial anfitriã.")
    if filial["status"] != "REJEITADO":
        raise ValueError("A filial não possui correções pendentes no painel web.")
    contato = next(
        (
            item
            for item in montar_dados_contatos()["contatos"]
            if item["filial"] == filial_chave
        ),
        None,
    )
    if not contato or not contato["destinatarios"]:
        raise ValueError("A filial não possui destinatário cadastrado.")

    assunto, texto = _texto_cobranca_correcao(filial, contato)
    mensagem = EmailMessage()
    mensagem["From"] = os.getenv("SMTP_USER")
    mensagem["To"] = ", ".join(contato["destinatarios"])
    if contato["cc"]:
        mensagem["Cc"] = ", ".join(contato["cc"])
    mensagem["Subject"] = assunto
    mensagem.set_content(texto)
    servidor = obter_conexao_smtp()
    try:
        servidor.send_message(
            mensagem,
            to_addrs=contato["destinatarios"] + contato["cc"],
        )
    finally:
        servidor.quit()
    _registrar_cobranca("email_correcao", [filial_chave])
    return filial


def enviar_cobrancas_email(filiais):
    dados = montar_dados_cobranca()
    por_filial = {item["filial"]: item for item in dados["pendentes"]}
    selecionadas = [por_filial[chave] for chave in filiais if chave in por_filial]
    bloqueadas = [item["filial"] for item in selecionadas if not item["pode_enviar"]]
    if bloqueadas:
        raise ValueError("Há filiais sem destinatário: " + ", ".join(bloqueadas))
    if not selecionadas:
        raise ValueError("Selecione ao menos uma filial pendente.")
    servidor = obter_conexao_smtp()
    resultados = []
    try:
        for item in selecionadas:
            assunto, texto = _corpo_cobranca(item)
            mensagem = EmailMessage()
            mensagem["From"] = os.getenv("SMTP_USER")
            mensagem["To"] = ", ".join(item["destinatarios"])
            if item["cc"]:
                mensagem["Cc"] = ", ".join(item["cc"])
            mensagem["Subject"] = assunto
            mensagem.set_content(texto)
            servidor.send_message(
                mensagem,
                to_addrs=item["destinatarios"] + item["cc"],
            )
            resultados.append(item["filial"])
    finally:
        servidor.quit()
    _registrar_cobranca("email", resultados)
    return resultados


def enviar_cobranca_chat(filiais):
    webhook = os.getenv("GOOGLE_CHAT_WEBHOOK_URL")
    if not webhook:
        raise EnvironmentError("Defina GOOGLE_CHAT_WEBHOOK_URL no .env para usar o Google Chat.")
    dados = montar_dados_cobranca()
    por_filial = {item["filial"]: item for item in dados["pendentes"]}
    selecionadas = [por_filial[chave] for chave in filiais if chave in por_filial]
    if not selecionadas:
        raise ValueError("Selecione ao menos uma filial pendente.")
    nomes = "\n".join(f"• {item['nome']} ({item['sigla']})" for item in selecionadas)
    texto = (
        f"⚠️ *FKM {config.MES}/{config.ANO} — retornos pendentes*\n"
        f"{nomes}\n\nFavor enviar para torredecontrole@gritsch.com.br."
    )
    requisicao = urllib.request.Request(
        webhook,
        data=json.dumps({"text": texto}).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(requisicao, timeout=20) as resposta:
            if resposta.status >= 300:
                raise RuntimeError(f"Google Chat respondeu com status {resposta.status}.")
    except urllib.error.URLError as erro:
        raise RuntimeError(f"Falha ao enviar ao Google Chat: {erro.reason}") from erro
    enviadas = [item["filial"] for item in selecionadas]
    _registrar_cobranca("google_chat", enviadas)
    return enviadas


def _registrar_cobranca(canal, filiais):
    estado = _ler_estado_operacao()
    estado.setdefault("cobrancas", []).append(
        {
            "canal": canal,
            "filiais": filiais,
            "enviado_em": datetime.now().astimezone().isoformat(),
        }
    )
    estado["cobrancas"] = estado["cobrancas"][-100:]
    _salvar_estado_operacao(estado)


class PainelHandler(SimpleHTTPRequestHandler):
    """Entrega a interface e as APIs locais de auditoria e contatos."""

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def _json(self, status, dados):
        conteudo = json.dumps(
            dados, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(conteudo)))
        self.end_headers()
        try:
            self.wfile.write(conteudo)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # O navegador pode cancelar uma atualização ao trocar de aba ou fechar.
            pass

    def _autorizar_mutacao(self):
        if self.headers.get("X-FKM-Request") != "1":
            self._json(403, {"erro": "Requisição de alteração não autorizada."})
            return False
        return True

    def _ler_json(self):
        tipo = self.headers.get("Content-Type", "").split(";", 1)[0].strip()
        if tipo != "application/json":
            raise ValueError("A requisição precisa usar application/json.")
        tamanho = int(self.headers.get("Content-Length", "0") or 0)
        if tamanho <= 0 or tamanho > 131072:
            raise ValueError("Conteúdo da requisição vazio ou muito grande.")
        try:
            return json.loads(self.rfile.read(tamanho).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as erro:
            raise ValueError("JSON inválido.") from erro

    def _erro_api(self, erro):
        if isinstance(erro, FileExistsError):
            status = 409
        elif isinstance(erro, (KeyError, FileNotFoundError)):
            status = 404
        elif isinstance(erro, PermissionError):
            status = 423
        elif isinstance(erro, ValueError):
            status = 400
        else:
            status = 500
        detalhe = str(erro).strip("'")
        if isinstance(erro, PermissionError):
            detalhe = "Não foi possível salvar. Feche o CSV no Excel e tente novamente."
        self._json(status, {"erro": detalhe or "Erro inesperado."})

    def do_GET(self):
        requisicao = urlparse(self.path)
        caminho = requisicao.path
        if caminho in ("/api/relatorio-manutencao", "/api/relatorio-manutencao/pdf"):
            try:
                parametros = parse_qs(requisicao.query)
                periodos = periodos_disponiveis()
                chave = parametros.get("periodo", [periodos[0]["chave"] if periodos else ""])[0]
                dados = montar_relatorio(chave)
                if caminho.endswith("/pdf"):
                    conteudo = gerar_pdf(dados)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/pdf")
                    self.send_header("Content-Disposition", f'attachment; filename="Manutencao_FKM_{chave}.pdf"')
                    self.send_header("Content-Length", str(len(conteudo)))
                    self.end_headers()
                    self.wfile.write(conteudo)
                else:
                    self._json(200, {"periodos": periodos, "dados": dados})
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/api/custos":
            try:
                parametros = parse_qs(requisicao.query)
                periodos = periodos_disponiveis()
                chave = parametros.get("periodo", [periodos[0]["chave"] if periodos else None])[0]
                dados = montar_dados_custos(chave)
                dados = {**dados, "periodos": periodos,
                         "variacao": montar_variacao_custos(chave) if dados["disponivel"] else None}
                self._json(200, dados)
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/api/custos/placa":
            try:
                parametros = parse_qs(requisicao.query)
                dados = detalhar_custo_placa(parametros.get("filial", [""])[0],
                                             parametros.get("placa", [""])[0],
                                             parametros.get("periodo", [None])[0])
                self._json(200, dados)
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/api/status":
            try:
                parametros = parse_qs(requisicao.query)
                forcar = parametros.get("forcar", ["0"])[0] == "1"
                dados = obter_dados_painel(forcar=forcar)
                self._json(200, dados)
            except Exception as erro:
                self._json(
                    500,
                    {
                        "erro": "Não foi possível atualizar a auditoria.",
                        "detalhe": str(erro),
                    },
                )
            return
        if caminho == "/api/contatos":
            try:
                with TRAVA_CONTATOS:
                    dados = montar_dados_contatos()
                self._json(200, dados)
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/api/operacao":
            try:
                self._json(200, montar_dados_operacao())
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/api/operacao/job":
            try:
                self._json(200, montar_status_job())
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/api/cobrancas":
            try:
                self._json(200, montar_dados_cobranca())
            except Exception as erro:
                self._erro_api(erro)
            return
        if caminho == "/logo.png":
            if not LOGO.exists():
                self.send_error(404)
                return
            conteudo = LOGO.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(conteudo)))
            self.end_headers()
            self.wfile.write(conteudo)
            return
        super().do_GET()

    def do_POST(self):
        if not self._autorizar_mutacao():
            return
        caminho = urlparse(self.path).path
        try:
            if caminho == "/api/operacao/excecoes":
                dados = self._ler_json()
                registrar_excecoes_revisadas(bool(dados.get("revisadas", True)))
                self._json(200, {"mensagem": "Revisão de exceções registrada.", "dados": montar_dados_operacao()})
                return
            if caminho == "/api/operacao/envio":
                dados = self._ler_json()
                enviado = bool(dados.get("enviado"))
                registrar_envio_externo(enviado)
                mensagem = (
                    "Envio externo registrado para esta competência."
                    if enviado
                    else "Etapa de envio reaberta."
                )
                self._json(200, {"mensagem": mensagem, "dados": montar_dados_operacao()})
                return
            if caminho == "/api/operacao/executar":
                dados = self._ler_json()
                job = iniciar_etapa(dados.get("etapa"), dados.get("confirmacao"))
                self._json(202, {"mensagem": "Etapa iniciada.", "job": job})
                return
            if caminho == "/api/operacao/reenviar-filial":
                dados = self._ler_json()
                if str(dados.get("confirmacao") or "").strip().upper() != "REENVIAR":
                    raise ValueError("Confirme o reenvio digitando REENVIAR.")
                filial = dados.get("filial")
                anexos = reenviar_fkm_filial(filial)
                self._json(200, {
                    "mensagem": f"FKM reenviado para {filial} com {anexos} anexo(s).",
                    "dados": montar_dados_operacao(),
                })
                return
            if caminho == "/api/cobrancas/enviar":
                dados = self._ler_json()
                if str(dados.get("confirmacao") or "").strip().upper() != "COBRAR":
                    raise ValueError("Confirme o disparo digitando COBRAR.")
                filiais = dados.get("filiais")
                if not isinstance(filiais, list):
                    raise ValueError("A lista de filiais é inválida.")
                canal = dados.get("canal", "email")
                if canal == "email":
                    enviadas = enviar_cobrancas_email(filiais)
                elif canal == "google_chat":
                    enviadas = enviar_cobranca_chat(filiais)
                else:
                    raise ValueError("Canal de cobrança inválido.")
                self._json(200, {"mensagem": f"Cobrança enviada para {len(enviadas)} filial(is).", "filiais": enviadas})
                return
            if caminho == "/api/correcoes/enviar":
                dados = self._ler_json()
                if str(dados.get("confirmacao") or "").strip().upper() != "ENVIAR":
                    raise ValueError("Confirme o disparo digitando ENVIAR.")
                filial = enviar_cobranca_correcao(dados.get("filial"))
                self._json(
                    200,
                    {
                        "mensagem": f"Cobrança de correções enviada para {filial['nome']}.",
                        "filial": filial["filial"],
                    },
                )
                return
            with TRAVA_CONTATOS:
                if caminho == "/api/contatos":
                    dados = self._ler_json()
                    criar_contato(dados)
                    mensagem = "Contato cadastrado com sucesso."
                elif caminho == "/api/contatos/restaurar":
                    restaurar_ultimo_backup()
                    mensagem = "Última alteração desfeita com sucesso."
                else:
                    self._json(404, {"erro": "Rota não encontrada."})
                    return
                resposta = montar_dados_contatos()
            self._json(200, {"mensagem": mensagem, "dados": resposta})
        except Exception as erro:
            self._erro_api(erro)

    def do_PUT(self):
        if not self._autorizar_mutacao():
            return
        caminho = urlparse(self.path).path
        prefixo = "/api/contatos/"
        if not caminho.startswith(prefixo):
            self._json(404, {"erro": "Rota não encontrada."})
            return
        try:
            filial = unquote(caminho[len(prefixo):])
            dados = self._ler_json()
            with TRAVA_CONTATOS:
                atualizar_contato(filial, dados)
                resposta = montar_dados_contatos()
            self._json(
                200,
                {"mensagem": "Contato atualizado com sucesso.", "dados": resposta},
            )
        except Exception as erro:
            self._erro_api(erro)

    def do_DELETE(self):
        if not self._autorizar_mutacao():
            return
        caminho = urlparse(self.path).path
        prefixo = "/api/contatos/"
        if not caminho.startswith(prefixo):
            self._json(404, {"erro": "Rota não encontrada."})
            return
        try:
            filial = unquote(caminho[len(prefixo):])
            with TRAVA_CONTATOS:
                excluir_contato(filial)
                resposta = montar_dados_contatos()
            self._json(
                200,
                {"mensagem": "Configuração excluída com sucesso.", "dados": resposta},
            )
        except Exception as erro:
            self._erro_api(erro)

    def log_message(self, formato, *args):
        if args and str(args[1]) == "200":
            return
        super().log_message(formato, *args)


def executar(porta=8765, abrir=True):
    if not PASTA_WEB.is_dir():
        raise FileNotFoundError(f"Interface web não encontrada: {PASTA_WEB}")
    handler = partial(PainelHandler, directory=str(PASTA_WEB))
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), handler)
    endereco = f"http://127.0.0.1:{servidor.server_port}"
    print("=" * 72)
    print(f"PAINEL DO FECHAMENTO FKM — {config.MES}/{config.ANO}")
    print("=" * 72)
    print(f"Painel disponível em: {endereco}")
    print("Os dados permanecem neste computador. Pressione Ctrl+C para encerrar.")
    if abrir:
        threading.Timer(0.8, webbrowser.open, args=(endereco,)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nPainel encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Abre o painel web local do fechamento FKM."
    )
    parser.add_argument("--porta", type=int, default=8765)
    parser.add_argument(
        "--sem-abrir",
        action="store_true",
        help="Inicia o servidor sem abrir o navegador automaticamente.",
    )
    argumentos = parser.parse_args()
    executar(porta=argumentos.porta, abrir=not argumentos.sem_abrir)
