"""
Script de Auditoria de FKMs Retornados pelas Filiais
Valida os arquivos preenchidos pelos gerentes de filiais contra os dados oficiais gerados pelo sistema.
Detecta placas digitadas incorretamente, valores divergentes de combustível/Arla/manutenção e divergências de hodômetro.
"""

import argparse
import os
import glob
import re
import sys
import unicodedata
from pathlib import Path
import pandas as pd
import numpy as np
from src import config
from src.filial_mapping import (
    canonizar_filial_excecao,
    EXCECOES_COMBUSTIVEL_ATIVAS as EXCECOES_COMBUSTIVEL,
    EXCECOES_FORCADAS_ATIVAS as EXCECOES_FORCADAS,
    EXCECOES_MANUTENCAO_ATIVAS as EXCECOES_MANUTENCAO,
    FILIAIS_ANEXADAS_JUNTO,
    PLACAS_EXCLUIDAS_ATIVAS as PLACAS_EXCLUIDAS,
)
from src.filiais_tratadas import FILIAIS_SEM_RETORNO


def _pasta_oficial_mes():
    tratados = os.path.join(config.DIRETORIO_BASE_SAIDA, config.PASTA_PERIODO)
    if os.path.isdir(tratados):
        return tratados
    return os.path.join(config.PROJECT_ROOT, "dados", "historico", config.PASTA_PERIODO)

# Mapeamento do nome da filial preenchido na célula B2/F2 para a pasta oficial do sistema
MAPA_FILIAIS_NOME_PASTA = {
    "Gritsch Blumenau": "GRITSCH - BLN",
    "Gritsch Brasília": "GRITSCH - BSB",
    "Gritsch Campo Grande": "GRITSCH - CGR",
    # Filiais que não existem no cadastro do Bluefleet e só chegam ao
    # fechamento pelas EXCECOES_FORCADAS. Sem estas linhas a auditoria não
    # cobra o FKM delas nem reconhece o arquivo devolvido.
    "Gritsch Bertuzo": "GRITSCH - BERTUZO",
    "Bertuzo": "GRITSCH - BERTUZO",
    "Gritsch Nova Alvorada": "GRITSCH - NAL",
    "Gritsch NAL": "GRITSCH - NAL",
    "Gritsch Santo Ângelo": "GRITSCH - GEL",
    "Gritsch Santo Angelo": "GRITSCH - GEL",
    "Gritsch GEL": "GRITSCH - GEL",
    "Gritsch Cascavel": "GRITSCH - CSC",
    "Gritsch Caxias do Sul": "GRITSCH - CXJ",
    "Gritsch Chapecó": "GRITSCH - CHA",
    "Gritsch Criciuma": "GRITSCH - CRI",
    "Gritsch Criciúma": "GRITSCH - CRI",
    "Gritsch Cuiabá": "GRITSCH - CGB",
    "Gritsch Curitiba": "GRITSCH - CWB (BASE)",
    "Gritsch Curitiba Base": "GRITSCH - CWB (BASE)",
    "Gritsch Curitiba Dir": "GRITSCH - CWB (DIR)",
    "Gritsch Diretoria": "GRITSCH - CWB (DIR)",
    "Gritsch Curitibanos": "GRITSCH - CTB",
    "Gritsch Florianópolis": "GRITSCH - FLN",
    "Gritsch Goiânia": "GRITSCH - GOI",
    "Gritsch Guarapuava": "GRITSCH - GPA",
    "Gritsch Itumbiara": "GRITSCH - ITR",
    "Gritsch Joinville": "GRITSCH - JOI",
    "Gritsch Londrina": "GRITSCH - LDB",
    "Gritsch Matriz": "GRITSCH - MATRIZ",
    "Gritsch Maringá": "GRITSCH - MGA",
    "Gritsch Pato Branco": "GRITSCH - PBC",
    "Gritsch Petrolina": "GRITSCH - PET",
    "Gritsch Pelotas": "GRITSCH - PET",
    "Gritsch PET": "GRITSCH - PET",
    "Gritsch Ponta Grossa": "GRITSCH - PGR",
    "Gritsch Palmas": "GRITSCH - PMW",
    "Gritsch Porto Alegre": "GRITSCH - POA",
    "Gritsch Rondonópolis": "GRITSCH - RDN",
    "Gritsch Rio Verde": "GRITSCH - RVD",
    "Gritsch São Paulo": "GRITSCH - SÃO (BASE)",
    "Gritsch São Paulo Base": "GRITSCH - SÃO (BASE)",
    "Gritsch São Paulo Perus": "GRITSCH - SÃO (BASE)",
    "Gritsch Sinop": "GRITSCH - SNO",
    "Gritsch Salvador": "GRITSCH - SSA",
    "Gritsch Santa Maria": "GRITSCH - RIA",
    "Gritsch RIA": "GRITSCH - RIA",
}

# Cores do terminal
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
BLUE = "\033[94m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _chave_texto(valor):
    """Texto comparável sem acento, pontuação ou diferença de caixa."""
    texto = unicodedata.normalize("NFD", str(valor or "").upper())
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return "".join(c for c in texto if c.isalnum())


def _arquivo_oficial(pasta, prefixo, nome_derivado):
    """Localiza o arquivo mesmo se pasta e nome diferirem em acento.

    São Paulo usa a pasta física ``SAO BASE`` e arquivos com ``SÃO BASE``.
    O prefixo é suficiente para identificar cada arquivo dentro da pasta da
    filial e também torna a auditoria tolerante a variações de pontuação.
    """
    esperado = os.path.join(pasta, f"{prefixo} - {nome_derivado}.xlsx")
    if os.path.exists(esperado):
        return esperado
    candidatos = sorted(glob.glob(os.path.join(pasta, f"{prefixo} - *.xlsx")))
    return candidatos[0] if candidatos else esperado

# O contador de progresso usa "\r" para se sobrescrever: só faz sentido num
# terminal. Redirecionado para arquivo, viraria uma linha gigante de lixo.
_INTERATIVO = sys.stdout.isatty()

# Filiais com manutenção por fora (fundo fixo, emergenciais sem NF)
FILIAIS_MANUT_POR_FORA = [
    "Gritsch Rondonópolis"
]

# ----------------------------------------------------------------------
# Formatação numérica
#
# O relatório é lido por gestor de filial conferindo planilha, então número
# sai no padrão brasileiro (1.234,56) e não no default do Python (1,234.56),
# que já foi confundido com valor errado. Litro sai com sufixo "L" — antes
# a tabela de correção imprimia "R$" na linha de litragem.
# ----------------------------------------------------------------------
def _num(valor, casas=2):
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _brl(valor):
    return f"R$ {_num(valor)}"


def _litros(valor):
    return f"{_num(valor)} L"


def _normalizar_placas(serie):
    """'SDU-9F94' -> 'SDU9F94' — mesma normalização usada no resto do script."""
    return serie.astype(str).str.replace("-", "", regex=False).str.strip().str.upper()


COLUNAS_COMB_PADRAO = ["Placa", "Litragem", "Valor total", "Combustivel", "Hodometro/Horimetro", "Hodometro/Horimetro anterior", "Data da transacao"]
NOME_ABA_COMPRA_DIRETA = "Compra Direta (Fora TruckPag)"

def _ler_combustivel_oficial(caminho_comb):
    # Filiais que passaram por src.injetar_compra_direta ganham abas extras
    # ("Resumo Geral", "Compra Direta...") na frente da aba de transações, então
    # a aba de índice 0 (padrão do pd.read_excel) nem sempre é "Dados Brutos".
    if not os.path.exists(caminho_comb):
        return pd.DataFrame(columns=COLUNAS_COMB_PADRAO)
    with pd.ExcelFile(caminho_comb) as xl:
        sheet = "Dados Brutos" if "Dados Brutos" in xl.sheet_names else xl.sheet_names[0]
        df = xl.parse(sheet)
    if "Placa" not in df.columns:
        return pd.DataFrame(columns=COLUNAS_COMB_PADRAO)
    return df


def _compra_direta_info(caminho_comb):
    """(tem_combustivel_fora, tem_arla_fora) para o mês, lendo a aba real
    injetada por src.injetar_compra_direta — em vez de uma lista fixa de
    filiais, que fica desatualizada assim que a compra direta muda de filial
    de um mês para o outro (caso real: Londrina, Sinop, Cuiabá e Porto Alegre
    tiveram compra direta em Julho/2026 sem estar em nenhuma lista fixa)."""
    if not os.path.exists(caminho_comb):
        return False, False
    with pd.ExcelFile(caminho_comb) as xl:
        if NOME_ABA_COMPRA_DIRETA not in xl.sheet_names:
            return False, False
        df = xl.parse(NOME_ABA_COMPRA_DIRETA)
    if "Natureza" not in df.columns:
        return False, False
    natureza = df[df["Natureza"].astype(str).str.upper() != "TOTAL COMPRA DIRETA"]["Natureza"].astype(str).str.upper()
    tem_arla = natureza.str.contains("ARLA", na=False).any()
    tem_combustivel = natureza.str.contains("COMBUST", na=False).any()
    return bool(tem_combustivel), bool(tem_arla)


def resumo_compra_direta_do_mes():
    """Lista, por filial, quanto teve de compra direta fora da TruckPag este
    mês — puramente informativo (filial, combustível, Arla), sem tentar
    conferir contra o que o gestor declarou no FKM. Varre direto as pastas
    de `Dados Tratados/{Mês Ano}/`, então funciona mesmo antes de qualquer
    FKM ser devolvido — não depende de `dados/retornados/`.

    A compra direta é um lançamento financeiro sem placa associada, então
    tentar bater o valor exato contra uma placa específica do FKM não dá
    resultado confiável (era o que a auditoria fazia antes; ficou difícil
    de interpretar e gerava rejeição sem um jeito claro de corrigir — ver
    item 19 do DEBITO_TECNICO_E_RISCOS.md). Aqui só reporta quanto e onde,
    pra cobrar manualmente da filial certa."""
    pasta_periodo = _pasta_oficial_mes()
    if not os.path.isdir(pasta_periodo):
        return []

    resultados = []
    for nome_pasta in sorted(os.listdir(pasta_periodo)):
        caminho_pasta = os.path.join(pasta_periodo, nome_pasta)
        if not os.path.isdir(caminho_pasta):
            continue
        candidatos = glob.glob(os.path.join(caminho_pasta, "Combustivel - *.xlsx"))
        if not candidatos:
            continue
        with pd.ExcelFile(candidatos[0]) as xl:
            if NOME_ABA_COMPRA_DIRETA not in xl.sheet_names:
                continue
            df = xl.parse(NOME_ABA_COMPRA_DIRETA)
        if "Natureza" not in df.columns or "Valor" not in df.columns:
            continue
        df = df[df["Natureza"].astype(str).str.upper() != "TOTAL COMPRA DIRETA"]
        natureza = df["Natureza"].astype(str).str.upper()
        eh_arla = natureza.str.contains("ARLA", na=False)
        valor_combustivel = float(df.loc[~eh_arla, "Valor"].sum())
        valor_arla = float(df.loc[eh_arla, "Valor"].sum())
        if valor_combustivel <= 0 and valor_arla <= 0:
            continue
        # Placas citadas na NF, quando quem lançou escreveu (coluna opcional:
        # arquivos gerados antes de 11/09/2026 não têm).
        placas = []
        if "Placa (NF)" in df.columns:
            for celula in df["Placa (NF)"].dropna().astype(str):
                placas.extend(p.strip() for p in celula.split("·") if p.strip())

        resultados.append({
            "filial": nome_pasta,
            "combustivel": valor_combustivel,
            "arla": valor_arla,
            "placas": sorted(set(placas)),
        })
    return resultados

# A manutenção oficial do mês é a mesma para todas as filiais, mas era relida
# do disco a cada FKM auditado (uma vez dentro de auditar_arquivo e outra na
# exibição das exceções). Com 19 FKMs na pasta isso custava ~30s de leitura
# repetida do mesmo .xlsx de 2.500 linhas, e o script ficava mudo nesse tempo —
# parecia travado. Lê uma vez e reaproveita.
_CACHE_MANUT_OFICIAL = None


def _manutencao_oficial():
    """Manutenção oficial do mês inteiro (todas as filiais), já com Placa_Clean.

    Os consumidores só filtram este DataFrame, nunca o alteram — por isso pode
    ser compartilhado sem cópia.
    """
    global _CACHE_MANUT_OFICIAL
    if _CACHE_MANUT_OFICIAL is None:
        df = pd.read_excel(config.ARQUIVO_ENTRADA_MANUTENCAO)
        df["Placa_Clean"] = (
            df["Placa"].astype(str).str.replace("-", "", regex=False).str.strip().str.upper()
        )
        _CACHE_MANUT_OFICIAL = df
    return _CACHE_MANUT_OFICIAL


# Situações do Bluefleet que justificam tirar o veículo do FKM. Qualquer outra
# (LOCADO, DISPONÍVEL, USO INTERNO...) é veículo ativo, que a filial precisa
# declarar. Serve para conferir a lista manual PLACAS_EXCLUIDAS contra o que o
# cadastro diz hoje — ver _placas_excluidas_em_conflito().
SITUACOES_INATIVAS = {
    "VENDIDO",
    "DISPONÍVEL PARA VENDA",
    "DISPONIVEL PARA VENDA",
    "EM DESMOBILIZAÇÃO",
    "EM DESMOBILIZACAO",
    "SINISTRO",
}


# Ordem de preferência da coluna de natureza no arquivo oficial de manutenção.
# "Natureza_Correta" é a classificação reconciliada do fechamento; as outras são
# só fallback para arquivos antigos que ainda não tenham essa coluna.
_COLUNAS_NATUREZA = ("Natureza_Correta", "Natureza", "NaturezaFinanceira")

# A nova conferência começa no próximo FKM. Os retornos de 2026 já fechados
# continuam com o resultado da validação que receberam na época.
_PRIMEIRA_COMPETENCIA_NATUREZA = (2026, 12)
_COLUNA_POR_NATUREZA = {
    "03.02": "Lataria e Pintura",
    "03.03": "Manutenção em Geral",
    "03.05": "Rodas / Pneus",
}


def _conferencia_natureza_ativa(mes_ano_fkm):
    """Ativa as novas travas a partir de dezembro de 2026 (MMAA)."""
    if not re.fullmatch(r"\d{4}", str(mes_ano_fkm)):
        return False
    mes = int(mes_ano_fkm[:2])
    ano = 2000 + int(mes_ano_fkm[2:])
    return 1 <= mes <= 12 and (ano, mes) >= _PRIMEIRA_COMPETENCIA_NATUREZA


def _placas_esperadas_no_fkm(frota_plates, df_manut, mes_ano_fkm, df_comb=None):
    """Inclui placas com despesa oficial, mesmo fora da frota ativa do mês."""
    esperadas = set(frota_plates)
    if _conferencia_natureza_ativa(mes_ano_fkm):
        for fonte in (df_manut, df_comb):
            if fonte is not None and "Placa_Clean" in fonte:
                esperadas.update(
                    placa for placa in fonte["Placa_Clean"]
                    if re.fullmatch(r"[A-Z]{3}[0-9][A-Z0-9][0-9]{2}", placa)
                )
    return esperadas


def _erros_natureza_manutencao(df_fkm, df_manut):
    """Aponta trocas entre Lataria, Manutenção e Pneus quando o total bate.

    Só usa Natureza_Correta. Uma natureza não identificada ou um total já
    divergente deixa a placa com a conferência de total existente, evitando
    atribuir uma diferença à coluna errada sem evidência suficiente.
    """
    if "Natureza_Correta" not in df_manut.columns or df_manut.empty:
        return []

    oficial = df_manut[["Placa_Clean", "Natureza_Correta", "ValorTotal"]].copy()
    oficial["ValorTotal"] = pd.to_numeric(oficial["ValorTotal"], errors="coerce").fillna(0)
    oficial["codigo"] = oficial["Natureza_Correta"].astype(str).str.extract(
        r"^\s*(03\.(?:02|03|05))\b", expand=False
    )
    sem_natureza = set(oficial.loc[oficial["codigo"].isna(), "Placa_Clean"])
    totais = oficial.groupby(["Placa_Clean", "codigo"])["ValorTotal"].sum()
    placas_com_natureza = set(totais.index.get_level_values(0))
    mensagens = []

    for _, linha in df_fkm.iterrows():
        placa = linha["Placa_Clean"]
        if placa in sem_natureza or placa not in placas_com_natureza:
            continue
        esperado = totais.loc[placa]
        declarado = {
            coluna: float(linha[coluna]) for coluna in _COLUNA_POR_NATUREZA.values()
        }
        if abs(sum(declarado.values()) - float(esperado.sum())) > 1.0:
            continue
        diferencas = []
        for codigo, coluna in _COLUNA_POR_NATUREZA.items():
            valor_oficial = float(esperado.get(codigo, 0))
            if abs(declarado[coluna] - valor_oficial) > 1.0:
                diferencas.append(
                    f"{coluna}: FKM {_brl(declarado[coluna])}, "
                    f"oficial {_brl(valor_oficial)}"
                )
        if diferencas:
            mensagens.append(
                f"Natureza da manutenção Placa {placa}: o total confere, "
                f"mas as colunas divergem. {'; '.join(diferencas)}."
            )
    return mensagens


def _coluna_natureza(df):
    """Nome da coluna de natureza a usar, na ordem de confiabilidade."""
    for nome in _COLUNAS_NATUREZA:
        if nome in df.columns:
            return nome
    return None


def _rotulo_natureza(valor):
    """'03.03 - MANUTENÇÃO DE VEÍCULOS' -> 'MANUTENÇÃO DE VEÍCULOS'.

    A Natureza_Correta vem com o código contábil na frente; no relatório o
    código só ocupa espaço (mesma limpeza de torre_dados._limpar_natureza).
    """
    texto = str(valor).strip()
    if " - " in texto:
        texto = texto.split(" - ", 1)[1].strip()
    return texto.upper()


def _erros_resumo_mes(livro, df_fkm, mes_ano_fkm):
    """Confere o quadro por modelo com o total do Resumo do mês."""
    aba = next(
        (nome for nome in livro.sheet_names
         if nome.strip().casefold() == f"resumo {mes_ano_fkm}".casefold()),
        None,
    )
    if aba is None:
        return []
    resumo = livro.parse(aba, header=None)
    if resumo.shape[0] < 63 or resumo.shape[1] < 9:
        return []

    def numero(valor):
        convertido = pd.to_numeric(valor, errors="coerce")
        return float(convertido) if pd.notna(convertido) else 0.0

    total = [numero(resumo.iat[22, coluna]) for coluna in (3, 5, 8)]
    quadro = [
        sum(numero(valor) for valor in resumo.iloc[48:62, coluna])
        for coluna in (3, 4, 6)
    ]
    diferencas = [round(a - b, 2) for a, b in zip(total, quadro)]
    if abs(diferencas[0]) <= 0.5 and all(abs(valor) <= 0.05 for valor in diferencas[1:]):
        return []

    auxiliares_vazias = []
    if df_fkm.shape[1] > 31:
        for indice, linha in df_fkm.iterrows():
            placa = str(linha.iloc[2]).strip() if pd.notna(linha.iloc[2]) else ""
            grupo = linha.iloc[1]
            if len(placa) == 7 and placa.isalnum() and pd.notna(grupo) and pd.isna(linha.iloc[31]):
                auxiliares_vazias.append(f"AF{indice + 1} ({placa})")
    detalhe = (
        " Células auxiliares vazias: " + ", ".join(auxiliares_vazias) + "."
        if auxiliares_vazias else " Confira as fórmulas do quadro por modelo."
    )
    return [
        f"{aba}: quadro por modelo difere do total geral em "
        f"{diferencas[0]:.0f} km, R$ {diferencas[1]:.2f} de combustível e "
        f"R$ {diferencas[2]:.2f} de manutenção/Arla.{detalhe}"
    ]


def auditar_arquivo(caminho_fkm, mes_ano_fkm):
    erros = []
    avisos = []
    # Estrutura para armazenar valores oficiais para facilitar correção manual
    valores_corretos = {
        "placas_faltantes": [],
        "placas_extras": [],
        "combustivel": [],
        "manutencao": [],
        "hodometro": [],
        "manut_por_fora": [],  # Manutenções com fundo fixo (emergenciais sem NF)
        # Erros que não viram linha de valor a corrigir (hodômetro trocado,
        # soma de Km da própria planilha, custo de exceção): a exibição mostra
        # a mensagem como está, em vez de repetir a lista inteira de erros.
        "outros": []
    }
    
    # 1. Carregar o arquivo Excel
    try:
        xl = pd.ExcelFile(caminho_fkm)
    except Exception as e:
        return None, [f"Erro crítico ao abrir o arquivo: {e}"], [], valores_corretos
        
    # Identificar a aba correta do FKM do mês
    sheet_name = None
    mes_num_busca = mes_ano_fkm[:2]  # Ex: "05" de "0526"

    # Prioridade 1: match exato com MMyy (ex: "0526")
    for s in xl.sheet_names:
        if "fkm" in s.lower() and mes_ano_fkm in s:
            sheet_name = s
            break

    # Prioridade 2: match pelo mês com qualquer ano (ex: "05" em "FKm 0525")
    # Algumas planilhas usam sufixo de ano diferente no nome da aba
    if not sheet_name:
        for s in xl.sheet_names:
            if "fkm" in s.lower() and mes_num_busca in s and "resumo" not in s.lower():
                sheet_name = s
                break

    # Fallback para abas contendo fkm
    if not sheet_name:
        fkm_sheets = [s for s in xl.sheet_names if "fkm" in s.lower()]
        if fkm_sheets:
            sheet_name = fkm_sheets[-1]
            avisos.append(f"Aba específica '{mes_ano_fkm}' não localizada. Usando a aba '{sheet_name}'.")
        else:
            if len(xl.sheet_names) > 1:
                sheet_name = xl.sheet_names[1]  # Geralmente a segunda aba na planilha modelo
                avisos.append(f"Nenhuma aba FKM encontrada. Usando a segunda aba por padrão: '{sheet_name}'.")
            else:
                sheet_name = xl.sheet_names[0]
                avisos.append(f"Apenas uma aba disponível. Usando: '{sheet_name}'.")
                
    try:
        df_raw = xl.parse(sheet_name, header=None)
    except Exception as e:
        xl.close()
        return None, [f"Erro crítico ao ler aba '{sheet_name}': {e}"], avisos, valores_corretos

    try:
        erros_resumo = _erros_resumo_mes(xl, df_raw, mes_ano_fkm)
    finally:
        xl.close()
    erros.extend(erros_resumo)
    valores_corretos["outros"].extend(erros_resumo)
        
    # 2. Ler metadata da filial (Normalmente na Linha 1, Coluna 5)
    branch_name_raw = None
    if df_raw.shape[0] > 1 and df_raw.shape[1] > 5:
        branch_name_raw = df_raw.iloc[1, 5]
        
    if not branch_name_raw or pd.isna(branch_name_raw):
        # Tenta buscar a célula "Centralizadora:" na linha 1 e achar o valor ao lado
        for col_idx in range(df_raw.shape[1]):
            val = str(df_raw.iloc[1, col_idx]).strip() if pd.notna(df_raw.iloc[1, col_idx]) else ""
            if "Centralizadora:" in val and col_idx + 1 < df_raw.shape[1]:
                branch_name_raw = df_raw.iloc[1, col_idx + 1]
                break
                
    if not branch_name_raw or pd.isna(branch_name_raw):
        # Tenta na linha 0
        for col_idx in range(df_raw.shape[1]):
            val = str(df_raw.iloc[0, col_idx]).strip() if pd.notna(df_raw.iloc[0, col_idx]) else ""
            if "Centralizadora:" in val and col_idx + 1 < df_raw.shape[1]:
                branch_name_raw = df_raw.iloc[0, col_idx + 1]
                break
                
    if not branch_name_raw or pd.isna(branch_name_raw):
        # Fallback pelo nome do arquivo
        base_name = _chave_texto(os.path.basename(caminho_fkm))
        # Procura siglas de filiais no nome do arquivo
        sigla_encontrada = None
        for k, v in MAPA_FILIAIS_NOME_PASTA.items():
            sigla = _chave_texto(v.split("-")[-1].strip())
            if sigla in base_name:
                sigla_encontrada = sigla
                branch_name_raw = k
                break
        if not sigla_encontrada:
            return None, [f"Não foi possível identificar a filial pela célula de cabeçalho ou nome do arquivo."], avisos, valores_corretos
            
    branch_name = str(branch_name_raw).strip()
    folder_name = MAPA_FILIAIS_NOME_PASTA.get(branch_name)
    
    if not folder_name:
        return branch_name, [f"Filial '{branch_name}' identificada mas não está mapeada no sistema."], avisos, valores_corretos
        
    branch_dir = os.path.join(_pasta_oficial_mes(), folder_name)
    if not os.path.isdir(branch_dir) and os.path.isdir(_pasta_oficial_mes()):
        branch_dir = next((os.path.join(_pasta_oficial_mes(), nome)
                           for nome in os.listdir(_pasta_oficial_mes())
                           if canonizar_filial_excecao(nome) == canonizar_filial_excecao(folder_name)), branch_dir)
    
    if not os.path.exists(branch_dir):
        return branch_name, [f"Diretório oficial de fechamento não encontrado para esta filial: {branch_dir}"], avisos, valores_corretos
        
    # 3. Processar dados do FKM retornado
    # Descobrir a linha do cabeçalho
    header_row_idx = 3
    for idx in range(min(15, df_raw.shape[0])):
        row_vals = [str(x).lower().strip() for x in df_raw.iloc[idx].tolist() if pd.notna(x)]
        if "placa" in row_vals and "modelo" in row_vals:
            header_row_idx = idx
            break
            
    headers = df_raw.iloc[header_row_idx].tolist()
    df_fkm = df_raw.iloc[header_row_idx + 1:].copy()
    df_fkm.columns = [str(h).strip() if pd.notna(h) else f"col_{idx}" for idx, h in enumerate(headers)]
    
    # Limpar placas
    df_fkm["Placa_Clean"] = df_fkm["Placa"].astype(str).str.replace("-", "", regex=False).str.strip().str.upper()
    # Filtrar apenas linhas com placas válidas (7 caracteres)
    df_fkm = df_fkm[df_fkm["Placa_Clean"].str.len() == 7]
    
    colunas_km = ["Km Inicial", "Km Final", "Total de Km"]
    colunas_valores = [
        "Litros Comb.", "Valor Comb.", "Arla", 
        "Lataria e Pintura", "Manutenção em Geral", "Rodas / Pneus"
    ]

    def _clean_numeric(series, is_km=False):
        def _parse_val(val):
            if pd.isna(val):
                return 0.0
            if isinstance(val, (int, float)):
                return float(val)
            val_str = str(val).strip()
            if "," in val_str:
                val_str = val_str.replace(".", "").replace(",", ".")
            elif "." in val_str:
                parts = val_str.split(".")
                # Em KM (ex: 137.400 -> 137400), se tiver 3 digitos apos o ponto e is_km=True, é separador de milhar
                if is_km and len(parts) == 2 and len(parts[1]) == 3:
                    val_str = "".join(parts)
            return pd.to_numeric(val_str, errors="coerce")
        return series.apply(_parse_val).fillna(0.0)

    for col in colunas_km:
        if col in df_fkm.columns:
            df_fkm[col] = _clean_numeric(df_fkm[col], is_km=True)
        else:
            for c in df_fkm.columns:
                if col.lower() in c.lower() or c.lower() in col.lower():
                    df_fkm[col] = _clean_numeric(df_fkm[c], is_km=True)
                    break

    for col in colunas_valores:
        if col in df_fkm.columns:
            df_fkm[col] = _clean_numeric(df_fkm[col], is_km=False)
        else:
            for c in df_fkm.columns:
                if col.lower() in c.lower() or c.lower() in col.lower():
                    df_fkm[col] = _clean_numeric(df_fkm[c], is_km=False)
                    break
                    
    # 4. Carregar dados oficiais gerados pelo sistema
    filial_acronym = folder_name.replace(" - ", "  ")
    caminho_frota = _arquivo_oficial(branch_dir, "Frota", filial_acronym)
    caminho_comb = _arquivo_oficial(branch_dir, "Combustivel", filial_acronym)
    caminho_manut = _arquivo_oficial(branch_dir, "Manutencao", filial_acronym)
    
    df_frota = pd.read_excel(caminho_frota) if os.path.exists(caminho_frota) else pd.DataFrame(columns=["Placa"])
    df_comb = _ler_combustivel_oficial(caminho_comb)
    df_manut = pd.read_excel(caminho_manut) if os.path.exists(caminho_manut) else pd.DataFrame(columns=["Placa", "ValorTotal"])
    filial_abast_por_fora, filial_arla_por_fora = _compra_direta_info(caminho_comb)

    # O arquivo oficial de frota termina com a linha-resumo "Total de
    # Veículos". Nela, a quantidade ocupa a coluna Placa (ex.: 25), o que não
    # pode participar da conferência contra as placas do FKM devolvido.
    if (
        not df_frota.empty
        and str(df_frota.iloc[-1].get("IdVeiculo", "")).strip().upper()
        == "TOTAL DE VEÍCULOS"
    ):
        df_frota = df_frota.iloc[:-1].copy()
    
    df_frota["Placa_Clean"] = df_frota["Placa"].astype(str).str.replace("-", "", regex=False).str.strip().str.upper()
    df_comb["Placa_Clean"] = df_comb["Placa"].astype(str).str.replace("-", "", regex=False).str.strip().str.upper()
    df_manut["Placa_Clean"] = df_manut["Placa"].astype(str).str.replace("-", "", regex=False).str.strip().str.upper()
    
    # 5. Executar Auditorias
    
    # --- A. Validação de Placas ---
    fkm_plates = set(df_fkm["Placa_Clean"])
    frota_plates = set(df_frota[df_frota["Placa_Clean"] != "TOTAL DE VEÍCULOS"]["Placa_Clean"])
    
    missing_in_fkm = _placas_esperadas_no_fkm(frota_plates, df_manut, mes_ano_fkm, df_comb) - fkm_plates
    extra_in_fkm = fkm_plates - frota_plates
    
    if missing_in_fkm:
        # Obter os custos oficiais de cada placa para verificar omissão crítica
        custos_comb = {}
        if not df_comb.empty:
            # Filtrar Arla em combustível oficial
            df_comb_arla = df_comb[df_comb["Combustivel"].str.contains("Arla", case=False, na=False)].groupby("Placa_Clean").agg(
                Arla_Valor_Source=("Valor total", "sum")
            ).reset_index()
            df_comb_no_arla = df_comb[~df_comb["Combustivel"].str.contains("Arla", case=False, na=False)].groupby("Placa_Clean").agg(
                Fuel_Liters_Source=("Litragem", "sum"),
                Fuel_Valor_Source=("Valor total", "sum")
            ).reset_index()
            
            for _, r in df_comb_no_arla.iterrows():
                placa = r["Placa_Clean"]
                custos_comb[placa] = {
                    "litros": r["Fuel_Liters_Source"],
                    "valor": r["Fuel_Valor_Source"],
                    "arla": 0.0
                }
            for _, r in df_comb_arla.iterrows():
                placa = r["Placa_Clean"]
                if placa not in custos_comb:
                    custos_comb[placa] = {"litros": 0.0, "valor": 0.0, "arla": 0.0}
                custos_comb[placa]["arla"] = r["Arla_Valor_Source"]
                
        custos_manut = {}
        if not df_manut.empty:
            df_manut_agg = df_manut.groupby("Placa_Clean").agg(
                Manut_Source_Total=("ValorTotal", "sum")
            ).reset_index()
            for _, r in df_manut_agg.iterrows():
                custos_manut[r["Placa_Clean"]] = r["Manut_Source_Total"]

        for miss in sorted(list(missing_in_fkm)):
            c_info = custos_comb.get(miss, {"litros": 0.0, "valor": 0.0, "arla": 0.0})
            m_val = custos_manut.get(miss, 0.0)

            # Buscar modelo do veículo
            veiculo = df_frota[df_frota["Placa_Clean"] == miss]
            modelo = veiculo.iloc[0].get("Modelo", "") if not veiculo.empty else ""
            placa_formatada = veiculo.iloc[0]["Placa"] if not veiculo.empty else miss

            has_costs = c_info["litros"] > 0 or c_info["valor"] > 0 or c_info["arla"] > 0 or m_val > 0

            # Armazenar valores corretos para exibição
            valores_corretos["placas_faltantes"].append({
                "placa": placa_formatada,
                "modelo": modelo,
                "litros": c_info["litros"],
                "valor_comb": c_info["valor"],
                "arla": c_info["arla"],
                "manutencao": m_val
            })

            if has_costs:
                origem_placa = (
                    "pertence à frota oficial e possui custos registrados"
                    if miss in frota_plates else "tem custos oficiais, mesmo fora da frota ativa"
                )
                erros.append(
                    f"Veículo omisso no FKM: A placa '{miss}' {origem_placa} "
                    f"(L: {c_info['litros']:.2f}L, V: R$ {c_info['valor']:.2f}, Arla: R$ {c_info['arla']:.2f}, OS: R$ {m_val:.2f}), "
                    f"mas foi omitida da planilha pelo gerente."
                )
            else:
                # ALTERAÇÃO: Placa da frota oficial faltando é sempre ERRO GRAVE, mesmo sem custos registrados
                erros.append(
                    f"Veículo omisso no FKM: A placa '{miss}' pertence à frota oficial mas foi omitida da planilha. "
                    f"Mesmo sem custos registrados no mês, todos os veículos da frota devem constar no FKM."
                )
    if extra_in_fkm:
        # Calcular custos para verificar se placas extras têm custos válidos
        custos_comb_extra = {}
        if not df_comb.empty:
            df_comb_arla_extra = df_comb[df_comb["Combustivel"].str.contains("Arla", case=False, na=False)].groupby("Placa_Clean").agg(
                Arla_Valor_Source=("Valor total", "sum")
            ).reset_index()
            df_comb_no_arla_extra = df_comb[~df_comb["Combustivel"].str.contains("Arla", case=False, na=False)].groupby("Placa_Clean").agg(
                Fuel_Liters_Source=("Litragem", "sum"),
                Fuel_Valor_Source=("Valor total", "sum")
            ).reset_index()

            for _, r in df_comb_no_arla_extra.iterrows():
                placa = r["Placa_Clean"]
                custos_comb_extra[placa] = {
                    "litros": r["Fuel_Liters_Source"],
                    "valor": r["Fuel_Valor_Source"],
                    "arla": 0.0
                }
            for _, r in df_comb_arla_extra.iterrows():
                placa = r["Placa_Clean"]
                if placa not in custos_comb_extra:
                    custos_comb_extra[placa] = {"litros": 0.0, "valor": 0.0, "arla": 0.0}
                custos_comb_extra[placa]["arla"] = r["Arla_Valor_Source"]

        custos_manut_extra = {}
        if not df_manut.empty:
            df_manut_agg_extra = df_manut.groupby("Placa_Clean").agg(
                Manut_Source_Total=("ValorTotal", "sum")
            ).reset_index()
            for _, r in df_manut_agg_extra.iterrows():
                custos_manut_extra[r["Placa_Clean"]] = r["Manut_Source_Total"]

        # Verifica se alguma placa extra no FKM é parecida com alguma ausente da frota (possível typo do gerente)
        for extra in extra_in_fkm:
            # Verificar se a placa extra tem custos oficiais (ou se a filial abastece por fora)
            c_info_extra = custos_comb_extra.get(extra, {"litros": 0.0, "valor": 0.0, "arla": 0.0})
            m_val_extra = custos_manut_extra.get(extra, 0.0)

            # Buscar também os valores declarados no próprio FKM retornado pelo gerente
            linha_fkm_extra = df_fkm[df_fkm["Placa_Clean"] == extra]
            val_comb_fkm = float(linha_fkm_extra["Valor Comb."].sum()) if not linha_fkm_extra.empty and "Valor Comb." in linha_fkm_extra.columns else 0.0
            lit_comb_fkm = float(linha_fkm_extra["Litros Comb."].sum()) if not linha_fkm_extra.empty and "Litros Comb." in linha_fkm_extra.columns else 0.0
            val_manut_fkm = float(linha_fkm_extra["Only_Manut_FKM"].sum()) if not linha_fkm_extra.empty and "Only_Manut_FKM" in linha_fkm_extra.columns else 0.0

            has_costs_extra = (
                c_info_extra["litros"] > 0 or c_info_extra["valor"] > 0 or c_info_extra["arla"] > 0 or m_val_extra > 0 or
                ((val_comb_fkm > 0 or lit_comb_fkm > 0 or val_manut_fkm > 0) and filial_abast_por_fora)
            )

            # Se a placa tem custos oficiais ou declarados em filial que abastece por fora, é VÁLIDA
            if has_costs_extra:
                continue  # Válido, não é erro

            # Se NÃO tem custos, verificar se é erro de digitação
            sugestoes = []
            for miss in missing_in_fkm:
                # Calcula distância de Hamming rápida
                diffs = sum(1 for a, b in zip(extra, miss) if a != b)
                if diffs <= 2:
                    sugestoes.append(miss)

            # Onde essa placa realmente está — quase sempre é de outra filial,
            # e saber qual resolve o caso sem ninguém precisar procurar.
            localizacao = _localizar_placa(extra)

            # Armazenar para exibição
            valores_corretos["placas_extras"].append({
                "placa": extra,
                "sugestao": sugestoes[0] if sugestoes else None,
                "localizacao": localizacao,
            })

            if sugestoes:
                erros.append(f"Placa inválida/extra no FKM: '{extra}' (provável erro de digitação para: {sugestoes})")
            elif localizacao:
                erros.append(
                    f"Placa '{extra}' não é de {branch_name} — {localizacao}. "
                    f"Remova do FKM e cobre a declaração da filial correta."
                )
            else:
                erros.append(
                    f"Placa '{extra}' não pertence a {branch_name} e não foi localizada na frota "
                    f"nem nos custos do mês. Provável erro de digitação, veículo de terceiro, "
                    f"ou frota oficial desatualizada."
                )
                
    # --- B. Validação de Combustível e Arla ---
    # Agrupar colunas por placa caso a mesma placa apareça em múltiplas linhas no FKM
    df_fkm_grouped = df_fkm.groupby("Placa_Clean").agg(
        Placa=("Placa", "first"),
        Km_Inicial=("Km Inicial", "min"),
        Km_Final=("Km Final", "max"),
        Total_de_Km=("Total de Km", "sum"),
        Litros_Comb=("Litros Comb.", "sum"),
        Valor_Comb=("Valor Comb.", "sum"),
        Arla=("Arla", "sum"),
        Lataria_e_Pintura=("Lataria e Pintura", "sum"),
        Manutencao_em_Geral=("Manutenção em Geral", "sum"),
        Rodas_Pneus=("Rodas / Pneus", "sum")
    ).reset_index()
    
    df_fkm_grouped["Km Inicial"] = df_fkm_grouped["Km_Inicial"]
    df_fkm_grouped["Km Final"] = df_fkm_grouped["Km_Final"]
    df_fkm_grouped["Total de Km"] = df_fkm_grouped["Total_de_Km"]
    df_fkm_grouped["Litros Comb."] = df_fkm_grouped["Litros_Comb"]
    df_fkm_grouped["Valor Comb."] = df_fkm_grouped["Valor_Comb"]
    df_fkm_grouped["Lataria e Pintura"] = df_fkm_grouped["Lataria_e_Pintura"]
    df_fkm_grouped["Manutenção em Geral"] = df_fkm_grouped["Manutencao_em_Geral"]
    df_fkm_grouped["Rodas / Pneus"] = df_fkm_grouped["Rodas_Pneus"]
    
    # Substituir df_fkm pela versão agrupada para as validações seguintes
    df_fkm = df_fkm_grouped

    # Filtrar Arla em combustível oficial
    df_comb_arla = df_comb[df_comb["Combustivel"].str.contains("Arla", case=False, na=False)].groupby("Placa_Clean").agg(
        Arla_Liters_Source=("Litragem", "sum"),
        Arla_Valor_Source=("Valor total", "sum")
    ).reset_index()
    
    df_comb_no_arla = df_comb[~df_comb["Combustivel"].str.contains("Arla", case=False, na=False)].groupby("Placa_Clean").agg(
        Fuel_Liters_Source=("Litragem", "sum"),
        Fuel_Valor_Source=("Valor total", "sum")
    ).reset_index()
    
    df_comp_comb = df_fkm[["Placa_Clean", "Placa", "Litros Comb.", "Valor Comb.", "Arla"]]
    df_comp_comb = df_comp_comb.merge(df_comb_arla, on="Placa_Clean", how="outer").merge(df_comb_no_arla, on="Placa_Clean", how="outer").fillna(0)
    
    # Calcular diferenças
    df_comp_comb["Diff_Litros"] = df_comp_comb["Litros Comb."] - df_comp_comb["Fuel_Liters_Source"]
    df_comp_comb["Diff_Valor"] = df_comp_comb["Valor Comb."] - df_comp_comb["Fuel_Valor_Source"]
    df_comp_comb["Diff_Arla"] = df_comp_comb["Arla"] - df_comp_comb["Arla_Valor_Source"]
    
    # Identificar divergências significativas
    # Para filiais com abastecimento por fora, registrar diferenças sem gerar erro
    # (filial_abast_por_fora / filial_arla_por_fora já calculados acima, a partir
    # da aba real de Compra Direta do mês, não de uma lista fixa de filiais)

    for _, r in df_comp_comb.iterrows():
        placa = r["Placa_Clean"]
        # Ignorar placas não presentes no FKM (já reportadas como ausentes)
        if placa not in fkm_plates:
            continue

        # Verificar divergências
        div_pos_litros = r["Diff_Litros"] > 0.5
        div_neg_litros = r["Diff_Litros"] < -0.5
        
        div_pos_valor = r["Diff_Valor"] > 1.0
        div_neg_valor = r["Diff_Valor"] < -1.0
        
        div_pos_arla = r["Diff_Arla"] > 0.5
        div_neg_arla = r["Diff_Arla"] < -0.5

        # 1. Combustível/litros: diferença a maior não vira erro quando a filial
        # tem compra direta fora da TruckPag este mês — provavelmente é o
        # gestor somando aquele custo na placa, e não dá pra conferir o valor
        # exato porque a compra direta não tem placa associada no financeiro
        # (ver o resumo de compra direta do mês, seção separada no final).
        if not filial_abast_por_fora:
            if div_pos_litros:
                valores_corretos["combustivel"].append({
                    "placa": placa,
                    "tipo": "Litros",
                    "valor_fkm": r['Litros Comb.'],
                    "valor_oficial": r['Fuel_Liters_Source']
                })
                erros.append(f"Combustível Placa {placa}: Litragem divergente (a maior)! Preenchido: {r['Litros Comb.']:.2f}L | Oficial: {r['Fuel_Liters_Source']:.2f}L (Dif: {r['Diff_Litros']:.2f}L)")

            if div_pos_valor:
                valores_corretos["combustivel"].append({
                    "placa": placa,
                    "tipo": "Valor Combustível",
                    "valor_fkm": r['Valor Comb.'],
                    "valor_oficial": r['Fuel_Valor_Source']
                })
                erros.append(f"Combustível Placa {placa}: Custo de combustível divergente (a maior)! Preenchido: R$ {r['Valor Comb.']:.2f} | Oficial: R$ {r['Fuel_Valor_Source']:.2f} (Dif: R$ {r['Diff_Valor']:.2f})")

        # Arla: mesma lógica, mas a lista de filiais "por fora" é a de Arla
        if div_pos_arla and not filial_arla_por_fora:
            valores_corretos["combustivel"].append({
                "placa": placa,
                "tipo": "Arla",
                "valor_fkm": r['Arla'],
                "valor_oficial": r['Arla_Valor_Source']
            })
            erros.append(f"Arla Placa {placa}: Valor divergente (a maior)! Preenchido: R$ {r['Arla']:.2f} | Oficial: R$ {r['Arla_Valor_Source']:.2f} (Dif: R$ {r['Diff_Arla']:.2f})")

        # 2. Diferenças negativas (sempre são erros, pois FKM < Oficial)
        if div_neg_litros:
            valores_corretos["combustivel"].append({
                "placa": placa,
                "tipo": "Litros",
                "valor_fkm": r['Litros Comb.'],
                "valor_oficial": r['Fuel_Liters_Source']
            })
            erros.append(f"Combustível Placa {placa}: Litragem menor que a oficial! Preenchido: {r['Litros Comb.']:.2f}L | Oficial: {r['Fuel_Liters_Source']:.2f}L (Dif: {r['Diff_Litros']:.2f}L)")
        
        if div_neg_valor:
            valores_corretos["combustivel"].append({
                "placa": placa,
                "tipo": "Valor Combustível",
                "valor_fkm": r['Valor Comb.'],
                "valor_oficial": r['Fuel_Valor_Source']
            })
            erros.append(f"Combustível Placa {placa}: Custo de combustível menor que o oficial! Preenchido: R$ {r['Valor Comb.']:.2f} | Oficial: R$ {r['Fuel_Valor_Source']:.2f} (Dif: R$ {r['Diff_Valor']:.2f})")

        if div_neg_arla:
            valores_corretos["combustivel"].append({
                "placa": placa,
                "tipo": "Arla",
                "valor_fkm": r['Arla'],
                "valor_oficial": r['Arla_Valor_Source']
            })
            erros.append(f"Arla Placa {placa}: Valor menor que o oficial! Preenchido: R$ {r['Arla']:.2f} | Oficial: R$ {r['Arla_Valor_Source']:.2f} (Dif: R$ {r['Diff_Arla']:.2f})")
            
    # --- C. Validação de Manutenção ---
    df_manut_agg = df_manut.groupby("Placa_Clean").agg(
        Manut_Source_Total=("ValorTotal", "sum")
    ).reset_index()

    # Detalhamento por natureza, que diz ao gestor em QUAL das três colunas do
    # FKM (Lataria / Manutenção em Geral / Rodas e Pneus) o valor deve entrar.
    #
    # Tem de ser a Natureza_Correta, não a NaturezaFinanceira: a primeira é a
    # classificação já reconciliada pelo mapeamento do fechamento (sql/Criacao -
    # Relatorio Fechamento.sql), e é a que todo o resto do sistema usa — o
    # "Resumo por Natureza" que a filial recebe, o relatório de KPIs, o FKM
    # digital. A NaturezaFinanceira é a categoria crua do financeiro e diverge:
    # em Agosto/2026, a placa SDU9F93 aparecia como "LATARIA E PINTURA" nela e
    # como "MANUTENÇÃO DE VEÍCULOS" na Natureza_Correta, ou seja, a auditoria
    # mandava o gestor preencher a coluna errada do FKM.
    col_nat_oficial = _coluna_natureza(df_manut)

    dict_nat_oficial = {}
    if col_nat_oficial:
        for placa_c, df_p in df_manut.groupby("Placa_Clean"):
            soma = df_p.groupby(col_nat_oficial)["ValorTotal"].sum()
            nat_str = " · ".join(
                f"{_rotulo_natureza(n)}: {_brl(v)}" for n, v in soma.items() if v > 0
            )
            dict_nat_oficial[placa_c] = nat_str

    df_fkm["Only_Manut_FKM"] = df_fkm["Lataria e Pintura"] + df_fkm["Manutenção em Geral"] + df_fkm["Rodas / Pneus"]

    df_comp_manut = df_fkm[["Placa_Clean", "Placa", "Lataria e Pintura", "Manutenção em Geral", "Rodas / Pneus", "Only_Manut_FKM"]]
    df_comp_manut = df_comp_manut.merge(df_manut_agg, on="Placa_Clean", how="outer").fillna(0)
    df_comp_manut["Diff_Manut"] = df_comp_manut["Only_Manut_FKM"] - df_comp_manut["Manut_Source_Total"]

    # Para filiais com manutenção por fora (fundo fixo), registrar diferenças sem gerar erro
    filial_manut_por_fora = branch_name in FILIAIS_MANUT_POR_FORA

    for _, r in df_comp_manut.iterrows():
        placa = r["Placa_Clean"]
        if placa not in fkm_plates:
            continue

        diff_manut = r["Diff_Manut"]

        if abs(diff_manut) > 1.0: # Margem de R$ 1.00
            # Montar detalhamento das 3 colunas preenchidas pelo gerente
            partes_fkm = []
            if r["Lataria e Pintura"] > 0:
                partes_fkm.append(f"Lataria: {_brl(r['Lataria e Pintura'])}")
            if r["Manutenção em Geral"] > 0:
                partes_fkm.append(f"Manut. Geral: {_brl(r['Manutenção em Geral'])}")
            if r["Rodas / Pneus"] > 0:
                partes_fkm.append(f"Pneus: {_brl(r['Rodas / Pneus'])}")

            detalhe_fkm_str = " + ".join(partes_fkm) if partes_fkm else "nada preenchido"
            detalhe_oficial_str = dict_nat_oficial.get(placa, "")
            sufixo_oficial = f" ({detalhe_oficial_str})" if detalhe_oficial_str else ""

            if diff_manut > 1.0:
                # Diferença positiva (FKM > Oficial) -> fundo fixo
                if filial_manut_por_fora:
                    valores_corretos["manut_por_fora"].append({
                        "placa": placa,
                        "valor_fkm": r['Only_Manut_FKM'],
                        "valor_oficial": r['Manut_Source_Total'],
                        "valor_fundo_fixo": diff_manut
                    })
                else:
                    valores_corretos["manutencao"].append({
                        "placa": placa,
                        "valor_fkm": r['Only_Manut_FKM'],
                        "valor_oficial": r['Manut_Source_Total'],
                        "detalhe_fkm": detalhe_fkm_str,
                        "detalhe_oficial": detalhe_oficial_str,
                    })
                    erros.append(f"Manutenção Placa {placa}: Valor preenchido MAIOR que o oficial! Preenchido: R$ {r['Only_Manut_FKM']:.2f} [{detalhe_fkm_str}] | Oficial: R$ {r['Manut_Source_Total']:.2f}{sufixo_oficial} (Dif: R$ {diff_manut:.2f})")
            else:
                # Diferença negativa (FKM < Oficial) -> erro de lançamento/faltou nota
                valores_corretos["manutencao"].append({
                    "placa": placa,
                    "valor_fkm": r['Only_Manut_FKM'],
                    "valor_oficial": r['Manut_Source_Total'],
                    "detalhe_fkm": detalhe_fkm_str,
                    "detalhe_oficial": detalhe_oficial_str,
                })
                erros.append(f"Manutenção Placa {placa}: Valor preenchido MENOR que o oficial! Preenchido: R$ {r['Only_Manut_FKM']:.2f} [{detalhe_fkm_str}] | Oficial: R$ {r['Manut_Source_Total']:.2f}{sufixo_oficial} (Dif: R$ {diff_manut:.2f})")

    if _conferencia_natureza_ativa(mes_ano_fkm):
        erros_natureza = _erros_natureza_manutencao(df_fkm, df_manut)
        erros.extend(erros_natureza)
        valores_corretos["outros"].extend(erros_natureza)
            
    # --- D. Validação de Quilometragem (KM) ---
    if not df_comb.empty:
        df_comb["Hodometro/Horimetro"] = pd.to_numeric(df_comb["Hodometro/Horimetro"], errors="coerce")
        df_comb["Hodometro/Horimetro anterior"] = pd.to_numeric(df_comb["Hodometro/Horimetro anterior"], errors="coerce")
        df_comb_sorted = df_comb.sort_values(by=["Data da transacao", "Transacao"])
        
        df_kms_source = df_comb_sorted.groupby("Placa_Clean").agg(
            Min_Odo_Anterior=("Hodometro/Horimetro anterior", "first"),
            Max_Odo=("Hodometro/Horimetro", "last")
        ).reset_index()
        
        df_comp_km = df_fkm[["Placa_Clean", "Placa", "Km Inicial", "Km Final", "Total de Km"]]
        df_comp_km = df_comp_km.merge(df_kms_source, on="Placa_Clean", how="inner").fillna(0)
        
        # Guardar placas que tem km inicial invertido ou de outras placas
        km_iniciais = df_comp_km.set_index("Placa_Clean")["Km Inicial"].to_dict()
        primeiros_odos = df_comp_km.set_index("Placa_Clean")["Min_Odo_Anterior"].to_dict()
        
        # 1. Checar Km Inicial (admite diferença se veículo iniciou zerado/outro)
        for _, r in df_comp_km.iterrows():
            placa = r["Placa_Clean"]
            k_ini_fkm = r["Km Inicial"]
            k_ini_oficial = r["Min_Odo_Anterior"]
            
            # Se for divergente de forma considerável (> 20 km) e ambos maiores que 0
            if abs(k_ini_fkm - k_ini_oficial) > 20 and k_ini_fkm > 0 and k_ini_oficial > 0:
                # Verificar se o gerente inverteu os odômetros com outro veículo da frota
                trocado_com = None
                for outra_placa, outro_val in primeiros_odos.items():
                    if outra_placa != placa and abs(k_ini_fkm - outro_val) <= 20:
                        trocado_com = outra_placa
                        break
                if trocado_com:
                    msg = (f"Hodômetro Placa {placa}: o Km Inicial preenchido ({k_ini_fkm:,.0f}) "
                           f"parece ser o da placa '{trocado_com}' ({outro_val:,.0f}) — odômetros trocados.")
                    erros.append(msg)
                    valores_corretos["outros"].append(msg)
                # Divergências de km sem inversão são toleráveis - removido aviso

        # 2. Checar Km Final - divergências toleráveis, removido aviso
                
        # 3. Checar cálculo interno da planilha (Km Final - Km Inicial != Total de Km)
        for _, r in df_comp_km.iterrows():
            placa = r["Placa_Clean"]
            diff_calc = abs((r["Km Final"] - r["Km Inicial"]) - r["Total de Km"])
            if diff_calc > 1.0: # Margem de tolerância
                msg = (f"Cálculo de Km Placa {placa}: {r['Km Final']:,.0f} (final) - {r['Km Inicial']:,.0f} (inicial) "
                       f"= {(r['Km Final'] - r['Km Inicial']):,.0f} km, mas a coluna 'Total de Km' diz {r['Total de Km']:,.0f} km.")
                erros.append(msg)
                valores_corretos["outros"].append(msg)
                
    # --- E. Verificar placas de EXCECOES_MANUTENCAO que têm custo NF mas não foram declaradas no FKM ---
    # Carregar manutenção oficial completa (não filtrada por filial) para checar exceções
    df_manut_raw = _manutencao_oficial()

    def _sigla(nome):
        """Extrai e normaliza a sigla de um nome de filial para comparação."""
        return _chave_texto(nome.split("- ")[-1])

    for placa_exc, filial_exc in EXCECOES_MANUTENCAO.items():
        # Só verificar se o FKM auditado é da filial destino desta exceção (compara por sigla)
        if _sigla(folder_name) != _sigla(filial_exc):
            continue

        # Verificar se há custo NF para esta placa
        df_exc = df_manut_raw[df_manut_raw["Placa_Clean"] == placa_exc]
        valor_nf = df_exc["ValorTotal"].sum()
        if valor_nf <= 0:
            continue

        # Verificar se o gestor declarou essa placa no FKM
        valor_fkm_dec = 0.0
        if placa_exc in fkm_plates:
            linha_fkm = df_fkm[df_fkm["Placa_Clean"] == placa_exc]
            if not linha_fkm.empty:
                valor_fkm_dec = float(
                    linha_fkm["Only_Manut_FKM"].sum()
                    if "Only_Manut_FKM" in linha_fkm.columns
                    else (
                        linha_fkm.get("Lataria e Pintura", pd.Series([0])).sum()
                        + linha_fkm.get("Manutenção em Geral", pd.Series([0])).sum()
                        + linha_fkm.get("Rodas / Pneus", pd.Series([0])).sum()
                    )
                )

        if abs(valor_fkm_dec - valor_nf) > 1.0:
            itens = df_exc["DescricaoItem"].tolist() if "DescricaoItem" in df_exc.columns else []
            itens_str = " | ".join(itens[:3]) + (f" (+{len(itens)-3} itens)" if len(itens) > 3 else "")
            msg = (
                f"CUSTO DE EXCEÇÃO NÃO DECLARADO — Placa {placa_exc}: manutenção feita em outra "
                f"filial e redirecionada para {filial_exc}. Sistema (NF): {_brl(valor_nf)} | "
                f"declarado no FKM: {_brl(valor_fkm_dec)}. Itens: {itens_str}. "
                f"Declarar {_brl(valor_nf)} no FKM desta placa."
            )
            erros.append(msg)
            valores_corretos["outros"].append(msg)

    return branch_name, erros, avisos, valores_corretos


def _filiais_esperadas():
    """Filiais que deveriam devolver FKM neste mês.

    A fonte é a pasta do fechamento: se o mês gerou planilha para a filial,
    é dela que se espera retorno. Filial sem pasta (sem movimento no mês) não
    entra na cobrança.
    """
    pasta_mes = _pasta_oficial_mes()
    if not os.path.isdir(pasta_mes):
        return set()
    # A Diretoria recebe o envio inicial, mas não devolve FKM. Bertuzo volta
    # junto com Campo Grande e também não exige retorno próprio.
    anexadas = {filial for filiais in FILIAIS_ANEXADAS_JUNTO.values() for filial in filiais}
    conhecidas = {canonizar_filial_excecao(nome) for nome in MAPA_FILIAIS_NOME_PASTA.values()}
    conhecidas -= FILIAIS_SEM_RETORNO | anexadas | {None}
    esperadas = set()
    for nome in os.listdir(pasta_mes):
        if not os.path.isdir(os.path.join(pasta_mes, nome)):
            continue
        equivalente = canonizar_filial_excecao(nome)
        if equivalente:
            if equivalente in conhecidas:
                esperadas.add(equivalente)
    return esperadas


_CACHE_LOCALIZACAO = None


def limpar_caches_auditoria():
    """Força a próxima auditoria a reler os arquivos oficiais do mês."""
    global _CACHE_MANUT_OFICIAL, _CACHE_LOCALIZACAO
    _CACHE_MANUT_OFICIAL = None
    _CACHE_LOCALIZACAO = None


def _mapa_localizacao_placas():
    """Placa normalizada → onde ela está, segundo a frota oficial do mês.

    Uma placa digitada no FKM que não é da filial quase sempre é de outra
    filial. Dizer qual poupa o gestor de sair caçando de quem é o veículo.
    """
    global _CACHE_LOCALIZACAO
    if _CACHE_LOCALIZACAO is not None:
        return _CACHE_LOCALIZACAO

    mapa = {}
    pasta_mes = _pasta_oficial_mes()
    gerais = sorted(
        glob.glob(os.path.join(pasta_mes, "* FROTA GRITSCH TRANSPORTES GERAL.xlsx"))
    )
    # Prefere a frota já processada pelo fechamento: ela contém a alocação
    # temporal por IdVeiculo e pode listar a mesma placa em duas filiais quando
    # houve transferência durante o mês. O arquivo de entrada/cadastro atual é
    # apenas fallback quando a etapa de frota ainda não foi executada.
    caminho = gerais[-1] if gerais else config.ARQUIVO_ENTRADA_FROTA
    if caminho and os.path.exists(caminho):
        try:
            df = pd.read_excel(caminho)
            df["_Placa_Auditoria"] = (
                df["Placa"].astype(str).str.replace("-", "", regex=False).str.strip().str.upper()
            )
            for placa, linhas in df.groupby("_Placa_Auditoria"):
                linha = linhas.iloc[0]
                filiais = sorted({
                    str(v).strip()
                    for v in linhas.get("FilialOperacional", pd.Series(dtype=object)).dropna()
                    if str(v).strip()
                })
                mapa[placa] = {
                    "filial": " / ".join(filiais),
                    "modelo": str(linha.get("Modelo") or "").strip(),
                    "situacao": str(linha.get("SituacaoVeiculo") or "").strip(),
                }
        except Exception as e:
            print(f"⚠️  Não foi possível ler a frota para localizar placas: {e}")

    _CACHE_LOCALIZACAO = mapa
    return mapa


def _localizar_placa(placa):
    """Frase curta dizendo de quem é a placa. None quando não dá para afirmar."""
    info = _mapa_localizacao_placas().get(placa)
    partes = []

    if info and info["filial"]:
        texto = f"é de {info['filial']}"
        detalhe = ", ".join(d for d in (info["modelo"], info["situacao"]) if d)
        if detalhe:
            texto += f" ({detalhe})"
        partes.append(texto)

    if EXCECOES_FORCADAS.get(placa):
        partes.append(f"exceção forçada para {EXCECOES_FORCADAS[placa]}")
    if EXCECOES_COMBUSTIVEL.get(placa):
        partes.append(f"combustível redirecionado para {EXCECOES_COMBUSTIVEL[placa]}")
    if EXCECOES_MANUTENCAO.get(placa):
        partes.append(f"manutenção redirecionada para {EXCECOES_MANUTENCAO[placa]}")
    if placa in PLACAS_EXCLUIDAS:
        situacao = (info or {}).get("situacao", "").strip().upper()
        if situacao and situacao not in SITUACOES_INATIVAS:
            # A lista PLACAS_EXCLUIDAS é manual e não tem data nem motivo; o
            # cadastro é a fonte viva. Quando os dois discordam, dizer as duas
            # coisas — antes o relatório afirmava "venda/sinistro" para um
            # veículo que o Bluefleet mostra LOCADO e em uso.
            partes.append(
                f"⚠ está em PLACAS_EXCLUIDAS, mas o cadastro diz {situacao} — lista desatualizada"
            )
        else:
            partes.append("consta como excluída da frota (venda/sinistro)")

    return " · ".join(partes) if partes else None


def _casa_filtro(texto, filtro):
    """True se o filtro digitado aparece no texto, ignorando caixa.

    Regra única do --filial, usada por todas as seções do relatório para que
    nenhuma escape do filtro e mostre dados de outra filial.
    """
    if not filtro:
        return True
    return filtro.strip().upper() in str(texto or "").upper()


def _corresponde_filial(resultado, filtro):
    """Casa o filtro digitado com o resultado da auditoria.

    Aceita a sigla (BLN), o nome da pasta (GRITSCH - BLN) ou o nome da filial
    no FKM (Gritsch Blumenau) — em qualquer caixa.
    """
    filial = resultado.get("filial")
    return _casa_filtro(filial, filtro) or _casa_filtro(
        MAPA_FILIAIS_NOME_PASTA.get(filial), filtro
    )


def listar_arquivos_retorno(pasta_retorno=None):
    """Lista retornos .xls/.xlsx sem confundir arquivos gerados no histórico."""
    pasta_retorno = pasta_retorno or os.path.join(
        config.PROJECT_ROOT, "dados", "retornados"
    )
    pasta = Path(pasta_retorno)
    if not pasta.is_dir():
        return []
    no_historico = "historico" in (parte.casefold() for parte in pasta.parts)
    return sorted(
        str(arquivo)
        for arquivo in pasta.rglob("*")
        if arquivo.is_file()
        and arquivo.suffix.lower() in {".xls", ".xlsx"}
        and "Zone.Identifier" not in arquivo.name
        and not arquivo.name.startswith(("~$", "."))
        and (
            not no_historico
            or arquivo.suffix.lower() == ".xls"
            or re.search(r"(?<![A-Z0-9])FKM(?![A-Z0-9])", arquivo.stem, re.I)
        )
    )


def coletar_resultados_auditoria(pasta_retorno=None, progresso=None):
    """Executa a auditoria e devolve dados estruturados, sem imprimir relatório.

    Esta é a fonte compartilhada entre o relatório de terminal e o painel web.
    ``progresso``, quando informado, recebe ``(indice, total, nome_arquivo)``.
    """
    pasta_retorno = pasta_retorno or os.path.join(
        config.PROJECT_ROOT, "dados", "retornados"
    )
    arquivos = listar_arquivos_retorno(pasta_retorno)

    mes_ano_cod = f"{config.obter_numero_mes()}{config.ANO[-2:]}"
    resultados = []
    total = len(arquivos)
    for indice, caminho in enumerate(arquivos, 1):
        nome_arquivo = os.path.basename(caminho)
        if progresso:
            progresso(indice, total, nome_arquivo)
        branch_name, erros, avisos, valores_corretos = auditar_arquivo(
            caminho, mes_ano_cod
        )
        resultados.append(
            {
                "arquivo": nome_arquivo,
                "caminho": caminho,
                "modificado_em": os.path.getmtime(caminho),
                "filial": branch_name or "Desconhecido",
                "status": "REJEITADO" if erros else "APROVADO",
                "erros": erros,
                "avisos": avisos,
                "valores_corretos": valores_corretos,
            }
        )

    esperadas = _filiais_esperadas()
    recebidas = {
        MAPA_FILIAIS_NOME_PASTA.get(r["filial"])
        for r in resultados
        if MAPA_FILIAIS_NOME_PASTA.get(r["filial"])
    }
    return {
        "pasta_retorno": pasta_retorno,
        "arquivos": arquivos,
        "resultados": resultados,
        "esperadas": esperadas,
        "recebidas": recebidas,
        "faltantes": esperadas - recebidas,
    }


def main(filial=None, detalhado=False):
    print("=" * 80)
    print(f"🕵️  SISTEMA DE AUDITORIA E VALIDAÇÃO DE RETORNOS DE FKM - {config.MES}/{config.ANO}")
    if filial:
        print(f"🔎 Filtrando pela filial: {filial}")
    print("=" * 80)

    pasta_retorno = os.path.join(config.PROJECT_ROOT, "dados", "retornados")
    
    if not os.path.exists(pasta_retorno):
        print(f"❌ Diretório de retornos não encontrado em: {pasta_retorno}")
        print("Crie esta pasta e insira os FKMs enviados pelas filiais para auditoria.")
        return
        
    # Os retornos podem ser salvos em qualquer um dos dois formatos do Excel.
    arquivos = listar_arquivos_retorno(pasta_retorno)
    
    if not arquivos:
        print(f"⚠️  Nenhum arquivo FKM (.xls ou .xlsx) localizado na pasta dados/retornados/.")
        # Mesmo sem nada para auditar, vale dizer de quem se espera retorno —
        # é a pergunta que se faz no começo do mês, antes do primeiro FKM chegar.
        esperadas = _filiais_esperadas()
        if esperadas:
            siglas = sorted(f.replace("GRITSCH - ", "") for f in esperadas)
            print(f"\n⏳ Aguardando o FKM de {len(siglas)} filial(is) de {config.MES}/{config.ANO}:")
            for i in range(0, len(siglas), 8):
                print(f"     {', '.join(siglas[i:i + 8])}")
        return
        
    # Processar todos os arquivos primeiro (silenciosamente)
    # Auditar leva alguns segundos por arquivo (lê o FKM e os oficiais da
    # filial). Sem nenhum sinal na tela, a espera parecia travamento — daí o
    # contador, que se apaga assim que o relatório começa.
    total_arquivos = len(arquivos)
    print(f"\n🔎 Auditando {total_arquivos} FKM(s) de dados/retornados/...")

    def _progresso(indice, total, nome_arq):
        if _INTERATIVO:
            print(
                f"   [{indice}/{total}] {nome_arq[:56]:<56}",
                end="\r",
                flush=True,
            )

    coleta = coletar_resultados_auditoria(
        pasta_retorno, progresso=_progresso
    )
    resultados = coleta["resultados"]

    if _INTERATIVO:
        print(f"   {' ' * 72}", end="\r")  # limpa a linha do contador

    # Quem já devolveu — calculado antes de qualquer filtro, para o resumo do
    # fim continuar mostrando o panorama do mês inteiro mesmo com --filial.
    esperadas = coleta["esperadas"]
    recebidas = coleta["recebidas"]
    faltantes = sorted(coleta["faltantes"])

    if filial:
        resultados = [r for r in resultados if _corresponde_filial(r, filial)]
        if not resultados:
            # Segue adiante de propósito: sem o FKM ainda não há o que auditar,
            # mas as pendências conhecidas da filial (compra direta, exceções de
            # manutenção) são exatamente o que se quer ver para cobrá-la.
            print(f"\n⚠️  Nenhum FKM de '{filial}' recebido ainda "
                  f"({len(arquivos)} arquivo(s) na pasta, de outras filiais).")
            print("   Abaixo, o que já se sabe que esta filial precisa declarar.")

    # Separar por status (apenas aprovados e rejeitados)
    aprovados = [r for r in resultados if r["status"] == "APROVADO"]
    rejeitados = [r for r in resultados if r["status"] == "REJEITADO"]

    # Somatório do que ainda falta declarar / do que foi declarado a mais,
    # acumulado por filial e repetido no resumo final.
    total_a_corrigir = 0.0
    total_a_estornar = 0.0

    # ========== EXIBIR APROVADOS ==========
    if aprovados:
        print(f"\n{GREEN}{'=' * 80}{RESET}")
        print(f"{GREEN}{BOLD}✅ FILIAIS APROVADAS ({len(aprovados)}){RESET}")
        print(f"{GREEN}{'=' * 80}{RESET}\n")

        for r in aprovados:
            print(f"  {GREEN}✓{RESET} {r['filial']}")

    # ========== EXIBIR REJEITADOS ==========
    if rejeitados:
        print(f"\n{RED}{'=' * 80}{RESET}")
        print(f"{RED}{BOLD}🚨 FILIAIS REJEITADAS ({len(rejeitados)}){RESET}")
        print(f"{RED}{'=' * 80}{RESET}")

        for r in rejeitados:
            falta, sobra = _exibir_filial_rejeitada(r, detalhado=detalhado)
            total_a_corrigir += falta
            total_a_estornar += sobra

    # ========== MANUTENÇÕES COM FUNDO FIXO ==========
    filiais_com_manut_fora = []
    for r in resultados:
        if r["valores_corretos"]["manut_por_fora"]:
            filiais_com_manut_fora.append(r)

    if filiais_com_manut_fora:
        print(f"\n{YELLOW}{'=' * 80}{RESET}")
        print(f"{YELLOW}{BOLD}🔧 MANUTENÇÕES COM FUNDO FIXO (Emergenciais sem NF){RESET}")
        print(f"{YELLOW}{'=' * 80}{RESET}")
        print(f"{YELLOW}Filiais que fazem manutenções emergenciais fora do sistema oficial{RESET}\n")

        total_geral_fundo_fixo = 0

        for r in filiais_com_manut_fora:
            print(f"{YELLOW}{'─' * 80}{RESET}")
            print(f"📄 {r['arquivo']}")
            print(f"   Filial: {BOLD}{r['filial']}{RESET}")
            print(f"{YELLOW}{'─' * 80}{RESET}\n")

            total_filial_fundo_fixo = 0

            print(f"  {'Placa':<12}{'Oficial (NF)':>16}{'No FKM':>16}{'Fundo fixo':>16}")
            print(f"  {'-' * 60}")

            for manut in r["valores_corretos"]["manut_por_fora"]:
                total_filial_fundo_fixo += manut['valor_fundo_fixo']
                total_geral_fundo_fixo += manut['valor_fundo_fixo']

                print(f"  {manut['placa']:<12}{_brl(manut['valor_oficial']):>16}"
                      f"{_brl(manut['valor_fkm']):>16}{_brl(manut['valor_fundo_fixo']):>16}")

            print(f"  {'-' * 60}")
            print(f"  {'TOTAL DA FILIAL:':<44}{_brl(total_filial_fundo_fixo):>16}\n")

        print(f"{YELLOW}{'=' * 80}{RESET}")
        print(f"{YELLOW}{BOLD}💰 TOTAL GERAL FUNDO FIXO: {_brl(total_geral_fundo_fixo)}{RESET}")
        print(f"{YELLOW}{'=' * 80}{RESET}")

    # ========== COMPRA DIRETA DO MÊS (fora da TruckPag) ==========
    # Puramente informativo — filial, combustível e Arla comprados fora da
    # rede credenciada este mês, direto da aba oficial. Não confere contra o
    # que o gestor declarou no FKM (ver resumo_compra_direta_do_mes()).
    compra_direta = resumo_compra_direta_do_mes()
    if filial:
        compra_direta = [c for c in compra_direta if _casa_filtro(c["filial"], filial)]

    if compra_direta:
        print(f"\n{CYAN}{'=' * 80}{RESET}")
        print(f"{CYAN}{BOLD}⛽ COMPRA DIRETA DO MÊS (Fora da TruckPag){RESET}")
        print(f"{CYAN}{'=' * 80}{RESET}")
        print(f"{CYAN}Informativo — não confere contra o FKM, só aponta filial e valor pra cobrança.")
        print(f"A placa só aparece quando quem lançou a nota fiscal a escreveu no texto;")
        print(f"sem ela, cobre a filial e pergunte de qual veículo foi o abastecimento.{RESET}\n")

        print(f"  {'Filial':<22}{'Combustível':>16}{'Arla':>16}{'Total':>16}")
        print(f"  {'-' * 70}")
        total_combustivel_mes = total_arla_mes = 0.0
        for item in compra_direta:
            total_item = item["combustivel"] + item["arla"]
            total_combustivel_mes += item["combustivel"]
            total_arla_mes += item["arla"]
            print(f"  {item['filial']:<22}{_brl(item['combustivel']):>16}"
                  f"{_brl(item['arla']):>16}{_brl(total_item):>16}")
            if item.get("placas"):
                print(f"      {CYAN}↳ placa(s) citada(s) na NF: {' · '.join(item['placas'])}{RESET}")
        print(f"  {'-' * 70}")
        print(f"  {'TOTAL:':<22}{_brl(total_combustivel_mes):>16}"
              f"{_brl(total_arla_mes):>16}{_brl(total_combustivel_mes + total_arla_mes):>16}")
        print(f"{CYAN}{'=' * 80}{RESET}")

    # ========== CUSTOS DE EXCEÇÃO PENDENTES (independente dos FKMs recebidos) ==========
    _exibir_excecoes_manutencao_pendentes(resultados, filial=filial)

    # ========== PLACAS EXCLUÍDAS QUE O CADASTRO MOSTRA ATIVAS ==========
    _exibir_placas_excluidas_em_conflito(filial=filial)

    # ========== RESUMO FINAL ==========
    print(f"\n{'=' * 80}")
    print(f"{BOLD}📊 RESUMO FINAL{RESET}")
    print(f"{'=' * 80}")
    print(f"  {GREEN}✅ Aprovados: {len(aprovados)}{RESET}")
    print(f"  {RED}🚨 Rejeitados: {len(rejeitados)}{RESET}")
    if total_a_corrigir:
        print(f"  {RED}💰 Falta declarar nos FKMs rejeitados: {BOLD}{_brl(total_a_corrigir)}{RESET}")
    if total_a_estornar:
        print(f"  {YELLOW}💰 Declarado a mais nos FKMs rejeitados: {BOLD}{_brl(total_a_estornar)}{RESET}")
    if esperadas:
        if faltantes:
            print(f"  {YELLOW}⏳ Não recebidos: {len(faltantes)} de {len(esperadas)}{RESET}")
            siglas = [f.replace("GRITSCH - ", "") for f in faltantes]
            # Quebra a lista em linhas curtas para caber no terminal sem rolar.
            for i in range(0, len(siglas), 8):
                rotulo = "     Faltam:" if i == 0 else "            "
                print(f"{YELLOW}{rotulo} {', '.join(siglas[i:i + 8])}{RESET}")
        else:
            print(f"  {GREEN}📬 Todas as {len(esperadas)} filiais do mês já devolveram o FKM{RESET}")
    if filiais_com_manut_fora:
        print(f"  {YELLOW}🔧 Com fundo fixo: {len(filiais_com_manut_fora)} ({BOLD}{_brl(total_geral_fundo_fixo)}{RESET}{YELLOW}){RESET}")
    if compra_direta:
        print(f"  {CYAN}⛽ Compra direta fora da TruckPag: {len(compra_direta)} filial(is) ({BOLD}{_brl(total_combustivel_mes + total_arla_mes)}{RESET}{CYAN}){RESET}")
    print(f"{'=' * 80}")

# Rótulo de cada tipo de divergência de combustível na tabela de correção.
_ROTULO_CAMPO = {
    "Litros": "Litragem",
    "Valor Combustível": "Combustível",
    "Arla": "Arla",
}
# Ordem de exibição dentro da placa: a mesma da linha do FKM, para o gestor
# conferir de cima para baixo sem pular coluna.
_ORDEM_CAMPO = {"Litragem": 0, "Combustível": 1, "Arla": 2, "Manutenção": 3}


def _divergencias_por_placa(valores):
    """Junta combustível, Arla e manutenção da MESMA placa num bloco só.

    Antes cada divergência virava uma linha solta em duas listas diferentes
    (a de erros e a de valores para correção), então uma placa com litragem,
    combustível e manutenção erradas aparecia seis vezes espalhadas pelo
    relatório. O gestor confere por linha da planilha, não por tipo de erro.
    """
    por_placa = {}
    for c in valores["combustivel"]:
        campo = _ROTULO_CAMPO.get(c["tipo"], c["tipo"])
        por_placa.setdefault(c["placa"], []).append({
            "campo": campo,
            "fkm": c["valor_fkm"],
            "oficial": c["valor_oficial"],
            "litro": campo == "Litragem",
            "detalhe": "",
        })
    for m in valores["manutencao"]:
        por_placa.setdefault(m["placa"], []).append({
            "campo": "Manutenção",
            "fkm": m["valor_fkm"],
            "oficial": m["valor_oficial"],
            "litro": False,
            "detalhe": m.get("detalhe_oficial", ""),
        })
    for itens in por_placa.values():
        itens.sort(key=lambda i: _ORDEM_CAMPO.get(i["campo"], 9))
    return dict(sorted(por_placa.items()))


def resumir_pendencias(valores):
    """Resume as correções de uma filial para terminal, API e painel web."""
    valores = valores or {}
    por_placa = (
        _divergencias_por_placa(valores)
        if valores.get("combustivel") is not None
        else {}
    )
    faltantes = valores.get("placas_faltantes", [])
    extras = valores.get("placas_extras", [])
    outros = valores.get("outros", [])
    itens_valor = [
        item
        for itens in por_placa.values()
        for item in itens
        if not item["litro"]
    ]
    falta = sum(
        item["oficial"] - item["fkm"]
        for item in itens_valor
        if item["oficial"] > item["fkm"]
    )
    sobra = sum(
        item["fkm"] - item["oficial"]
        for item in itens_valor
        if item["fkm"] > item["oficial"]
    )
    falta += sum(
        placa["valor_comb"] + placa["arla"] + placa["manutencao"]
        for placa in faltantes
    )
    return {
        "divergencias_por_placa": por_placa,
        "placas_faltantes": faltantes,
        "placas_extras": extras,
        "outros": outros,
        "falta_declarar": float(falta),
        "declarado_a_mais": float(sobra),
    }


def _exibir_filial_rejeitada(r, detalhado=False):
    """Imprime o que a filial precisa corrigir, agrupado por placa.

    Devolve (falta_declarar, declarado_a_mais) em reais, para o resumo final.
    """
    resumo_pendencias = resumir_pendencias(r["valores_corretos"])
    por_placa = resumo_pendencias["divergencias_por_placa"]
    faltantes = resumo_pendencias["placas_faltantes"]
    extras = resumo_pendencias["placas_extras"]
    outros = resumo_pendencias["outros"]
    falta = resumo_pendencias["falta_declarar"]
    sobra = resumo_pendencias["declarado_a_mais"]

    print(f"\n{RED}{'─' * 80}{RESET}")
    print(f"📄 {BOLD}{r['filial']}{RESET}  ·  {r['arquivo']}")

    resumo = []
    if por_placa:
        resumo.append(f"{len(por_placa)} placa(s) com valor errado")
    if faltantes:
        resumo.append(f"{len(faltantes)} a incluir")
    if extras:
        resumo.append(f"{len(extras)} a remover")
    if outros:
        resumo.append(f"{len(outros)} outra(s) pendência(s)")
    if resumo:
        print(f"   {' · '.join(resumo)}")
    if falta or sobra:
        conta = []
        if falta:
            conta.append(f"falta declarar {BOLD}{_brl(falta)}{RESET}")
        if sobra:
            conta.append(f"declarado a mais {BOLD}{_brl(sobra)}{RESET}")
        print(f"   💰 {' · '.join(conta)}")
    print(f"{RED}{'─' * 80}{RESET}")

    # Erro que impediu a leitura do arquivo (filial não identificada, aba
    # ilegível): não há o que tabular, mostra a mensagem crua.
    if not (por_placa or faltantes or extras or outros):
        for err in r["erros"]:
            print(f"  {RED}❌{RESET} {err}")
        return falta, sobra

    if por_placa:
        print(f"\n  {BOLD}📝 CORRIGIR NA PLANILHA{RESET}  "
              f"{CYAN}(coluna Ajuste: + aumentar · − reduzir){RESET}")
        print(f"    {'Campo':<13}{'No FKM':>16}{'Correto':>16}{'Ajuste':>16}")
        for placa, itens in por_placa.items():
            print(f"\n    {BOLD}{placa}{RESET}")
            for i in itens:
                fmt = _litros if i["litro"] else _brl
                dif = i["oficial"] - i["fkm"]
                ajuste = ("+" if dif > 0 else "−") + fmt(abs(dif))
                print(f"    {i['campo']:<13}{fmt(i['fkm']):>16}"
                      f"{fmt(i['oficial']):>16}{ajuste:>16}")
                if i["detalhe"]:
                    print(f"      {CYAN}↳ nota oficial: {i['detalhe']}{RESET}")

    if faltantes:
        print(f"\n  {BOLD}➕ INCLUIR NO FKM — estão na frota e ficaram de fora ({len(faltantes)}){RESET}")
        for p in faltantes:
            print(f"    {BOLD}{p['placa']}{RESET}  {p['modelo']}")
            partes = []
            if p['litros'] > 0 or p['valor_comb'] > 0:
                partes.append(f"Combustível {_litros(p['litros'])} = {_brl(p['valor_comb'])}")
            if p['arla'] > 0:
                partes.append(f"Arla {_brl(p['arla'])}")
            if p['manutencao'] > 0:
                partes.append(f"Manutenção {_brl(p['manutencao'])}")
            if partes:
                print(f"      declarar: {' · '.join(partes)}")
            else:
                print(f"      {CYAN}sem custo no mês — incluir a linha mesmo zerada{RESET}")

    if extras:
        print(f"\n  {BOLD}➖ TIRAR DO FKM — não são desta filial no fechamento ({len(extras)}){RESET}")
        for p in extras:
            if p['sugestao']:
                print(f"    {BOLD}{p['placa']}{RESET}  → trocar por {p['sugestao']} (provável erro de digitação)")
            else:
                print(f"    {BOLD}{p['placa']}{RESET}  → remover")
            if p.get("localizacao"):
                print(f"      {CYAN}↳ {p['localizacao']}{RESET}")
            elif not p['sugestao']:
                print(f"      {CYAN}↳ não achada na frota nem nos custos do mês — "
                      f"erro de digitação, veículo de terceiro ou frota desatualizada{RESET}")

    if outros:
        print(f"\n  {BOLD}⚠️  CONFERIR À PARTE ({len(outros)}){RESET}")
        for msg in outros:
            print(f"    • {msg}")

    if detalhado:
        print(f"\n  {CYAN}🔍 mensagens brutas da auditoria ({len(r['erros'])}):{RESET}")
        for err in r["erros"]:
            print(f"    · {err}")

    return falta, sobra


def _exibir_placas_excluidas_em_conflito(filial=None):
    """Alerta sobre placas da lista manual PLACAS_EXCLUIDAS que o cadastro
    mostra ativas.

    PLACAS_EXCLUIDAS (src/filial_mapping.py) é uma lista fixa, sem data nem
    motivo, e ela ganha do cadastro: a placa some da frota que a filial recebe
    (executar_frota.py) e do relatório de KPIs (frota_mapping.py), em silêncio.
    Se o veículo voltou a rodar, ninguém percebe — e qualquer custo dele fica
    órfão, porque não existe linha no FKM de nenhuma filial para declará-lo.
    Esta seção torna esse conflito visível a cada fechamento.
    """
    mapa = _mapa_localizacao_placas()
    conflitos = []
    for placa in sorted(PLACAS_EXCLUIDAS):
        info = mapa.get(placa)
        if not info:
            continue  # sumiu da frota: exclusão coerente
        situacao = (info.get("situacao") or "").strip().upper()
        if situacao and situacao not in SITUACOES_INATIVAS:
            conflitos.append((placa, info))

    if filial:
        conflitos = [(p, i) for p, i in conflitos if _casa_filtro(i.get("filial"), filial)]

    if not conflitos:
        return

    # Custo do mês dessas placas: é o que fica sem dono se a exclusão continuar.
    placas_conflito = {p for p, _ in conflitos}
    custos = {p: {"comb": 0.0, "manut": 0.0} for p in placas_conflito}
    try:
        df_comb = pd.read_excel(config.ARQUIVO_ENTRADA_COMBUSTIVEL)
        df_comb["_P"] = _normalizar_placas(df_comb["Placa"])
        for placa, grupo in df_comb[df_comb["_P"].isin(placas_conflito)].groupby("_P"):
            custos[placa]["comb"] = float(grupo["Valor total"].sum())
    except Exception as e:
        print(f"⚠️  Não foi possível conferir o combustível das placas excluídas: {e}")

    df_manut = _manutencao_oficial()
    for placa, grupo in df_manut[df_manut["Placa_Clean"].isin(placas_conflito)].groupby("Placa_Clean"):
        custos[placa]["manut"] = float(grupo["ValorTotal"].sum())

    print(f"\n{YELLOW}{'=' * 80}{RESET}")
    print(f"{YELLOW}{BOLD}🚫 PLACAS_EXCLUIDAS x CADASTRO — {len(conflitos)} placa(s) em conflito{RESET}")
    print(f"{YELLOW}{'=' * 80}{RESET}")
    print(f"{YELLOW}Estão na lista fixa de excluídas (src/filial_mapping.py), mas o cadastro do")
    print(f"Bluefleet mostra veículo ativo. Enquanto estiverem na lista, somem da frota")
    print(f"que a filial recebe e do relatório de KPIs — e o custo delas fica sem dono.{RESET}\n")

    total_orfao = 0.0
    for placa, info in conflitos:
        custo = custos[placa]["comb"] + custos[placa]["manut"]
        total_orfao += custo
        print(f"  {BOLD}{placa}{RESET}  {info.get('situacao', '')} · {info.get('filial', '')}")
        print(f"     {info.get('modelo', '')}")
        if custo > 0:
            print(f"     {RED}custo no mês sem dono: {_brl(custo)}{RESET} "
                  f"(combustível {_brl(custos[placa]['comb'])} · manutenção {_brl(custos[placa]['manut'])})")
        else:
            print(f"     {CYAN}sem custo neste mês — o risco é o próximo mês em que rodar{RESET}")

    print(f"\n{YELLOW}👉 Decidir por placa: se voltou a rodar, tirar de PLACAS_EXCLUIDAS para ela")
    print(f"   entrar no FKM da filial; se saiu de vez, corrigir a situação no Bluefleet.{RESET}")
    if total_orfao > 0:
        print(f"{RED}{BOLD}💰 TOTAL SEM DONO NESTE MÊS: {_brl(total_orfao)}{RESET}")
    print(f"{YELLOW}{'=' * 80}{RESET}")


def _exibir_excecoes_manutencao_pendentes(resultados, filial=None):
    """
    Verifica todas as placas em EXCECOES_MANUTENCAO e exibe um alerta claro
    para cada placa cujo custo oficial (NF) não foi declarado ou foi declarado incorretamente
    no FKM da filial destino. Só exibe se houver divergência real.

    Com `filial` preenchido (--filial), mostra apenas as exceções cuja filial
    DESTINO casa com o filtro — é ela que precisa declarar o custo.
    """
    ORANGE = "\033[38;5;208m"

    def _sigla(nome):
        return _chave_texto(nome.split("- ")[-1])

    df_manut_raw = _manutencao_oficial()

    # Mapear folder_name → resultado do auditar_arquivo (contém erros já processados)
    fkms_recebidos = {}
    for r in resultados:
        folder_name_r = MAPA_FILIAIS_NOME_PASTA.get(r["filial"])
        if folder_name_r:
            fkms_recebidos[folder_name_r] = r

    # Para cada placa de exceção, verificar se o valor NF foi corretamente declarado no FKM
    # A seção E de auditar_arquivo já adiciona erro quando há divergência
    # Aqui extraímos esses erros para exibição consolidada + casos de FKM ainda não recebido
    alertas_pendentes = []

    for placa_exc, filial_exc in EXCECOES_MANUTENCAO.items():
        if not _casa_filtro(filial_exc, filial):
            continue

        df_exc = df_manut_raw[df_manut_raw["Placa_Clean"] == placa_exc]
        valor_nf = df_exc["ValorTotal"].sum()
        if valor_nf <= 0:
            continue

        # Encontrar folder_name da filial destino via sigla
        folder_exc = None
        sufixo = filial_exc.split("- ")[-1].strip()
        for nome, pasta in MAPA_FILIAIS_NOME_PASTA.items():
            if _sigla(pasta) == _sigla(filial_exc):
                folder_exc = pasta
                break

        fkm_recebido = folder_exc in fkms_recebidos if folder_exc else False

        if not fkm_recebido:
            # FKM ainda não chegou — alerta de pendência
            alertas_pendentes.append({
                "placa": placa_exc,
                "filial": filial_exc,
                "valor_nf": valor_nf,
                "valor_declarado": None,
                "status": "sem_fkm",
                "descricao_itens": df_exc["DescricaoItem"].tolist() if "DescricaoItem" in df_exc.columns else [],
            })
        else:
            # FKM recebido — verificar se a seção E gerou erro para esta placa
            r = fkms_recebidos[folder_exc]
            erro_exc = next(
                (e for e in r["erros"] if "CUSTO DE EXCEÇÃO" in e and placa_exc in e),
                None
            )
            if erro_exc:
                # Extrair valor declarado do erro gerado pela seção E
                alertas_pendentes.append({
                    "placa": placa_exc,
                    "filial": filial_exc,
                    "valor_nf": valor_nf,
                    "valor_declarado": 0.0,
                    "status": "nao_declarado",
                    "descricao_itens": df_exc["DescricaoItem"].tolist() if "DescricaoItem" in df_exc.columns else [],
                })
            # Se não há erro, o valor foi declarado corretamente → não aparece aqui

    if not alertas_pendentes:
        return

    print(f"\n{ORANGE}{'=' * 80}{RESET}")
    print(f"{ORANGE}{BOLD}⚠️  CUSTOS DE EXCEÇÃO — PENDENTES DE DECLARAÇÃO NO FKM{RESET}")
    print(f"{ORANGE}{'=' * 80}{RESET}")
    print(f"{ORANGE}Manutenções realizadas em outra filial, redirecionadas via mapeamento manual.")
    print(f"O gestor da filial destino NÃO visualiza essas OS no sistema e precisa ser informado.{RESET}\n")

    total_pendente = 0
    for alerta in alertas_pendentes:
        total_pendente += alerta["valor_nf"]
        if alerta["status"] == "sem_fkm":
            status_str = f"{RED}❌ FKM ainda NÃO recebido — não é possível confirmar declaração{RESET}"
        else:
            status_str = f"{RED}❌ FKM recebido, mas a placa não foi declarada{RESET}"

        itens = alerta["descricao_itens"]
        itens_str = " | ".join(itens[:5]) + (f" (+{len(itens)-5} itens)" if len(itens) > 5 else "")

        print(f"{ORANGE}{'─' * 80}{RESET}")
        print(f"  🚗 Placa:          {BOLD}{alerta['placa']}{RESET}")
        print(f"  📍 Filial destino: {BOLD}{alerta['filial']}{RESET}")
        print(f"  💰 Valor NF:       {BOLD}{_brl(alerta['valor_nf'])}{RESET}")
        print(f"  📄 Status FKM:     {status_str}")
        if itens_str:
            print(f"  🔧 Itens OS:       {itens_str}")
        print(f"  👉 Ação:           Informar o gestor para declarar {_brl(alerta['valor_nf'])} no FKM desta placa")

    print(f"{ORANGE}{'─' * 80}{RESET}")
    print(f"{ORANGE}{BOLD}💰 TOTAL PENDENTE DE DECLARAÇÃO: {_brl(total_pendente)}{RESET}")
    print(f"{ORANGE}{'=' * 80}{RESET}")



if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Audita os FKMs devolvidos pelas filiais em dados/retornados/."
    )
    parser.add_argument(
        "--filial",
        metavar="SIGLA",
        help="Audita só uma filial. Aceita a sigla (BLN), o nome da pasta "
             "(\"GRITSCH - BLN\") ou o nome no FKM (\"Gritsch Blumenau\"). "
             "Sem esta opção, audita todos os FKMs da pasta.",
    )
    parser.add_argument(
        "--detalhado",
        action="store_true",
        help="Mostra também as mensagens brutas da auditoria em cada filial "
             "rejeitada (útil para investigar um caso específico).",
    )
    args = parser.parse_args()
    main(filial=args.filial, detalhado=args.detalhado)
