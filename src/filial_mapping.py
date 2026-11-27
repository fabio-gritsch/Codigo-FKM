"""
Módulo de Mapeamento de Filiais - FKM
Mapeia placas para suas respectivas filiais de manutenção
Usa lógica temporal: para cada abastecimento, busca a manutenção
mais recente ANTES daquela data e usa a filial desse registro.
"""

import os
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

# A configuração editável à mão vive em dois arquivos próprios; aqui ficam só as
# regras. Os nomes seguem sendo importados deste módulo por todo o sistema, por
# isso são reexportados abaixo.
from src.excecoes_custos import (
    APLICAR_EXCECOES_CUSTOS,
    EXCECOES_COMBUSTIVEL,
    EXCECOES_LATARIA,
    EXCECOES_MANUTENCAO,
    EXCECOES_PNEUS,
)
from src.filiais_tratadas import (
    APLICAR_EXCECOES_MANUAIS,
    EXCECOES_FORCADAS,
    FILIAIS_ANEXADAS_JUNTO,
    FILIAIS_SEM_FKM,
    FILIAIS_VALIDAS,
    PLACAS_EXCLUIDAS,
    UNIDADES_NAO_OPERACIONAIS,
)

# =============================================================================
# CONFERÊNCIA DAS EXCEÇÕES DIGITADAS À MÃO
#
# O nome da filial numa exceção vira nome de pasta e de arquivo do fechamento.
# Um detalhe de digitação ("CWB (base)" em minúsculas, "GRITSCH - GRITSCH - CTB")
# fazia o pipeline criar uma filial nova e tirar o custo da filial real — sem
# erro nenhum. Por isso, ao carregar este módulo, cada exceção é conferida:
#   - diferença só de escrita (maiúsculas, espaços, parênteses, prefixo GRITSCH
#     repetido) é corrigida sozinha para o nome oficial;
#   - filial que não existe é DESCARTADA com aviso na tela, em vez de virar
#     pasta falsa. O aviso aparece em toda execução até a linha ser corrigida.
# =============================================================================

def _chave_filial(nome):
    """Só letras e números, em maiúsculas e sem acento, para comparar escritas."""
    texto = str(nome or "").upper()
    for com_acento, sem_acento in (("Ê", "E"), ("É", "E"), ("Ã", "A"), ("Á", "A"),
                                   ("Â", "A"), ("Í", "I"), ("Ó", "O"), ("Ô", "O"),
                                   ("Õ", "O"), ("Ú", "U"), ("Ç", "C")):
        texto = texto.replace(com_acento, sem_acento)
    return "".join(ch for ch in texto if ch.isalnum())


_FILIAL_POR_CHAVE = {_chave_filial(f): f for f in FILIAIS_VALIDAS}

# São Paulo mudou de SAO (PERUS) para SÃO (BASE). Os aliases antigos continuam
# aceitos na entrada para que planilhas e cadastros históricos não criem uma
# segunda filial, mas toda saída usa somente o nome oficial novo.
_CHAVES_SAO_BASE = {
    _chave_filial(nome)
    for nome in (
        "GRITSCH - SÃO (BASE)",
        "GRITSCH - SAO (BASE)",
        "GRITSCH - SAO BASE",
        "GRITSCH - SAO (PERUS)",
        "GRITSCH - SAO PERUS",
        "GRITSCH - SAO (FREGUESIA)",
        "GRITSCH - SAO FREGUESIA",
        "GRITSCH - SAO PAULO",
        "GRITSCH - SAO PAULO BASE",
        "SÃO (BASE)",
        "SAO (BASE)",
        "SAO BASE",
        "SAO (PERUS)",
        "SAO PERUS",
        "SAO (FREGUESIA)",
        "SAO FREGUESIA",
        "SAO PAULO",
        "SAO PAULO BASE",
    )
}
for _alias_sao in _CHAVES_SAO_BASE:
    _FILIAL_POR_CHAVE[_alias_sao] = "GRITSCH - SÃO (BASE)"


def canonizar_filial_excecao(nome):
    """Nome oficial da filial digitada numa exceção, ou None se não existir."""
    texto = " ".join(str(nome or "").split()).upper()
    # "GRITSCH - GRITSCH - CTB" -> "GRITSCH - CTB"
    while texto.startswith("GRITSCH - GRITSCH"):
        texto = texto[len("GRITSCH - "):]
    if _chave_filial(texto).startswith("REFERENCIA"):
        return texto  # unidade Referência é destino legítimo (outra empresa do grupo)
    return _FILIAL_POR_CHAVE.get(_chave_filial(texto))


def _conferir_excecoes(nome_dicionario, excecoes):
    """Valida uma cópia, sem alterar os valores de configuração preservados."""
    validadas = {}
    for placa_digitada, filial_digitada in excecoes.items():
        placa = str(placa_digitada).replace("-", "").replace(" ", "").upper()
        filial = canonizar_filial_excecao(filial_digitada)
        if filial is None:
            print(f"⚠️  {nome_dicionario}: '{placa}' -> '{filial_digitada}' IGNORADA — "
                  f"filial não existe. Corrija o nome em src/filial_mapping.py "
                  f"(filiais válidas em FILIAIS_VALIDAS).")
            continue
        validadas[placa] = filial
    return validadas


_EXCECOES_FORCADAS_VALIDAS = _conferir_excecoes(
    "EXCECOES_FORCADAS", EXCECOES_FORCADAS
)
_EXCECOES_MANUTENCAO_VALIDAS = _conferir_excecoes(
    "EXCECOES_MANUTENCAO", EXCECOES_MANUTENCAO
)
_EXCECOES_COMBUSTIVEL_VALIDAS = _conferir_excecoes(
    "EXCECOES_COMBUSTIVEL", EXCECOES_COMBUSTIVEL
)
_EXCECOES_LATARIA_VALIDAS = _conferir_excecoes(
    "EXCECOES_LATARIA", EXCECOES_LATARIA
)
_EXCECOES_PNEUS_VALIDAS = _conferir_excecoes("EXCECOES_PNEUS", EXCECOES_PNEUS)

# IMPORTANTE: as coleções originais acima permanecem intactas. Todos os pontos
# executáveis devem consumir somente as versões *_ATIVAS. As regras gerais e as
# correções de custo têm chaves independentes, pois estas últimas corrigem dados
# sabidamente errados no banco.
EXCECOES_FORCADAS_ATIVAS = (
    _EXCECOES_FORCADAS_VALIDAS if APLICAR_EXCECOES_MANUAIS else {}
)
EXCECOES_MANUTENCAO_ATIVAS = (
    _EXCECOES_MANUTENCAO_VALIDAS if APLICAR_EXCECOES_CUSTOS else {}
)
EXCECOES_COMBUSTIVEL_ATIVAS = (
    _EXCECOES_COMBUSTIVEL_VALIDAS if APLICAR_EXCECOES_CUSTOS else {}
)
EXCECOES_LATARIA_ATIVAS = (
    _EXCECOES_LATARIA_VALIDAS if APLICAR_EXCECOES_CUSTOS else {}
)
EXCECOES_PNEUS_ATIVAS = (
    _EXCECOES_PNEUS_VALIDAS if APLICAR_EXCECOES_CUSTOS else {}
)
PLACAS_EXCLUIDAS_ATIVAS = PLACAS_EXCLUIDAS if APLICAR_EXCECOES_MANUAIS else set()

# Exceções por ID de Transação (Prioridade Máxima)
# IDs que devem ser vinculados a filiais específicas independente de placa ou data
EXCECOES_TRANSACOES = {
}


def normalizar_filial(filial):
    """
    Normaliza nomes de filiais para consolidação
    - CWB (ECT) → CWB (BASE)
    - CWB (BASE) → CWB (BASE)
    - CWB (DIR) permanece separada
    - SAO (PERUS) / SAO (FREGUESIA) / SAO BASE → SÃO (BASE)
    - RATEIO GRI / GRITSCH MATRIZ → GRITSCH - MATRIZ
    - Outras filiais permanecem inalteradas
    """
    if pd.isna(filial):
        return filial

    filial_str = str(filial).strip()

    # Normalizar espaços múltiplos para comparação
    filial_normalizada = " ".join(filial_str.split())
    filial_upper = filial_normalizada.upper()

    # A nomenclatura oficial de São Paulo mudou em novembro/2026. Essa regra
    # também absorve grafias sem acento e os nomes históricos da filial.
    if _chave_filial(filial_normalizada) in _CHAVES_SAO_BASE:
        return "GRITSCH - SÃO (BASE)"

    # Consolidar CWB (ECT) em CWB (BASE)
    if "CWB (ECT)" in filial_upper or "CWB(ECT)" in filial_upper:
        return filial_str.replace("CWB (ECT)", "CWB (BASE)").replace(
            "CWB(ECT)", "CWB (BASE)"
        )

    # Consolidar RATEIO GRI, RATEIO - GRI e GRITSCH MATRIZ em GRITSCH - MATRIZ
    if (
        "RATEIO GRI" in filial_upper
        or "RATEIO - GRI" in filial_upper
        or "GRITSCH RATEIO" in filial_upper
        or "GRITSCH MATRIZ" in filial_upper
        or "GRITSCH - MATRIZ" in filial_upper
    ):
        return "GRITSCH - MATRIZ"

    # Consolidar CBL (Campos Belos) em GOI
    if (
        "GRITSCH - CBL" in filial_upper
        or "GRITSCH CBL" in filial_upper
        or filial_upper == "CBL"
    ):
        return "GRITSCH - GOI"

    return filial_str


def criar_mapa_filiais(caminho_manutencao):
    """
    Lê a planilha de manutenção e cria um histórico temporal por placa.

    Para cada placa, retorna uma lista de (data, filial) ordenada por data.
    Assim, para cada abastecimento, podemos buscar a manutenção mais recente
    ANTES daquela data e usar a filial daquele registro.

    Args:
        caminho_manutencao: Caminho para o arquivo Excel de manutenção

    Returns:
        dict: {placa_normalizada: [(data1, filial1), (data2, filial2), ...]}
              Ordenado por data (mais antiga primeiro)
    """
    try:
        print("🔍 Carregando dados de manutenção para mapeamento de filiais...")
        df_manut = pd.read_excel(caminho_manutencao)

        if "Placa" not in df_manut.columns or "FILIAL" not in df_manut.columns:
            print(
                "⚠️ Colunas 'Placa' ou 'FILIAL' não encontradas na planilha de manutenção"
            )
            return {}

        # Normalizar placas
        df_manut["Placa_Clean"] = (
            df_manut["Placa"]
            .astype(str)
            .str.replace("-", "", regex=False)
            .str.strip()
            .str.upper()
        )

        # Normalizar filiais
        df_manut["FILIAL"] = df_manut["FILIAL"].apply(normalizar_filial)
        print("🔄 Filiais normalizadas (CWB ECT → CWB BASE, RATEIO GRI → MATRIZ)")

        # Aplicar exceções de manutenção
        for placa_manut, filial_manut in EXCECOES_MANUTENCAO_ATIVAS.items():
            mask_manut = df_manut["Placa_Clean"] == placa_manut
            if mask_manut.sum() > 0:
                df_manut.loc[mask_manut, "FILIAL"] = filial_manut

        # Remover placas vazias ou inválidas
        df_manut = df_manut[df_manut["Placa_Clean"].str.len() > 0]
        df_manut = df_manut[df_manut["Placa_Clean"] != "NAN"]

        # Converter data de emissão
        if "DataEmissao" in df_manut.columns:
            df_manut["DataEmissao"] = pd.to_datetime(
                df_manut["DataEmissao"], dayfirst=True, format="mixed", errors="coerce"
            )
        else:
            df_manut["DataEmissao"] = pd.NaT

        # Construir histórico temporal por placa
        historico = {}

        for placa in df_manut["Placa_Clean"].unique():
            df_placa = df_manut[df_manut["Placa_Clean"] == placa]

            # Pegar combinações únicas de data + filial
            registros = []
            for _, row in (
                df_placa[["DataEmissao", "FILIAL"]].drop_duplicates().iterrows()
            ):
                data = row["DataEmissao"]
                filial = row["FILIAL"]
                if pd.notna(filial):
                    registros.append((data, filial))

            if registros:
                # Ordenar por data (mais antiga primeiro), NaT vai pro final
                registros.sort(
                    key=lambda x: (
                        pd.isna(x[0]),
                        x[0] if pd.notna(x[0]) else pd.Timestamp.max,
                    )
                )
                historico[placa] = registros

        total_placas = len(historico)
        multi_filial = sum(
            1 for h in historico.values() if len(set(f for _, f in h)) > 1
        )

        print(f"✅ Histórico temporal criado: {total_placas} placas mapeadas")
        print(f"   � {multi_filial} placas com múltiplas filiais no histórico")

        return historico

    except Exception as e:
        print(f"❌ Erro ao criar mapa de filiais: {e}")
        import traceback

        traceback.print_exc()
        return {}


def _partes_alteracao_unidade_legado(texto):
    """(origem, destino) de "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE X PARA Y".

    Sem regex de propósito: o texto é gerado pelo próprio sistema e tem formato
    fixo, então partir na frase é mais legível e não quebra com acento.
    Devolve (None, None) para qualquer linha fora do padrão.
    """
    frase = str(texto or "").strip().rstrip(".")
    if " ALTERADA DE " not in frase or " PARA " not in frase:
        return (None, None)
    depois = frase.split(" ALTERADA DE ", 1)[1]
    origem, destino = depois.rsplit(" PARA ", 1)
    origem, destino = origem.strip(), destino.strip()

    # "ALTERADA DE GRITSCH - MATRIZ PARA GRITSCH - MATRIZ": o sistema grava uma
    # linha mesmo quando a ficha é salva sem trocar a unidade. Tratar isso como
    # mudança real jogava o custo na filial da linha e ganhava, pela data, da
    # posição verdadeira — R$ 224 mil mudavam de dono, quase tudo para a MATRIZ.
    if origem.upper() == destino.upper():
        return (None, None)

    return (origem or None, destino or None)


def _carregar_movimentacoes_banco_legado():
    """Retorna o DataFrame de movimentos e veículos ativos do Bluefleet."""
    import os

    import pyodbc

    host = os.getenv("DB_HOST")
    db = os.getenv("DB_NAME")
    user = os.getenv("DB_USER")
    pwd = os.getenv("DB_PASSWORD")

    if not all([host, db, user, pwd]):
        raise EnvironmentError(
            "Variáveis de ambiente do BlueFleet incompletas. "
            "Configure DB_HOST, DB_NAME, DB_USER e DB_PASSWORD no arquivo .env"
        )

    conn_str = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={host},1433;"
        f"DATABASE={db};"
        f"UID={user};"
        f"PWD={pwd};"
        f"TrustServerCertificate=yes;"
        f"Connection Timeout=30;"
    )

    conn = pyodbc.connect(conn_str)

    query_mov = """
    SELECT
        Data_da_movimentação,
        Placa,
        Unidade_de_Origem,
        Unidade_de_Destino
    FROM
        dbo.Movimentos
    WHERE
        Unidade_movimentada = 'OPERAÇÃO'
    ORDER BY
        Placa, Data_da_movimentação;
    """
    df_mov = pd.read_sql(query_mov, conn)

    # Segunda fonte de troca de filial: a edição do cadastro.
    #
    # dbo.Movimentos só registra movimentação FÍSICA do veículo entre unidades.
    # Quando alguém troca a unidade operacional direto na ficha do veículo, não
    # nasce movimento nenhum — a mudança fica só no histórico de alterações, que
    # é a tela "HISTÓRICO DE ALTERAÇÕES" do Bluefleet. Sem ler isso, o
    # fechamento continuava obedecendo uma movimentação velha e mandava o custo
    # para a filial errada (caso da BEP1I25: movimentação de 25/05/2026 para
    # GPA, alteração de 10/07/2026 devolvendo para CWB (BASE) — o custo de
    # agosto foi para Guarapuava).
    #
    # As duas fontes se complementam, não competem: juntas acertam a filial
    # atual de 85,8% da frota ativa, contra 81,7% só com movimentos, e cobrem
    # 388 placas em vez de 317 (medido em 11/09/2026).
    query_alteracoes = """
    SELECT
        UltimaAtualizacao AS Data_da_movimentação,
        Placa,
        Informacoes
    FROM
        dbo.HistoricoSituacaoVeiculos
    WHERE
        Informacoes LIKE 'UNIDADE OPERACIONAL%'
    """
    df_alt = pd.read_sql(query_alteracoes, conn)
    if not df_alt.empty:
        partes = df_alt["Informacoes"].apply(_partes_alteracao_unidade_legado)
        df_alt["Unidade_de_Origem"] = [p[0] for p in partes]
        df_alt["Unidade_de_Destino"] = [p[1] for p in partes]
        df_alt = df_alt.dropna(subset=["Unidade_de_Destino"])
        df_mov = pd.concat(
            [df_mov, df_alt[["Data_da_movimentação", "Placa",
                             "Unidade_de_Origem", "Unidade_de_Destino"]]],
            ignore_index=True,
        )

    query_vei = """
    SELECT
        Placa,
        FilialOperacional
    FROM
        dbo.Veiculos;
    """
    df_vei = pd.read_sql(query_vei, conn)

    conn.close()

    return df_mov, df_vei


def _criar_mapa_movimentacoes_e_veiculos_legado():
    """
    Lê os movimentos e veículos do banco de dados e cria um histórico de filiais para cada placa.
    """
    try:
        print(
            "🔍 Carregando dados de movimentação e cadastro de veículos do banco de dados..."
        )
        df_mov, df_vei = _carregar_movimentacoes_banco_legado()

        # Normalizar placas e filiais
        df_mov["Placa_Clean"] = (
            df_mov["Placa"]
            .astype(str)
            .str.replace("-", "", regex=False)
            .str.strip()
            .str.upper()
        )
        df_vei["Placa_Clean"] = (
            df_vei["Placa"]
            .astype(str)
            .str.replace("-", "", regex=False)
            .str.strip()
            .str.upper()
        )

        df_mov["Unidade_de_Origem"] = df_mov["Unidade_de_Origem"].apply(
            normalizar_filial
        )
        df_mov["Unidade_de_Destino"] = df_mov["Unidade_de_Destino"].apply(
            normalizar_filial
        )
        df_vei["FilialOperacional"] = df_vei["FilialOperacional"].apply(
            normalizar_filial
        )

        df_mov["Data_da_movimentação"] = pd.to_datetime(df_mov["Data_da_movimentação"])

        # Mapear veículos para filial operacional atual (como fallback)
        fallback_veiculos = df_vei.set_index("Placa_Clean")[
            "FilialOperacional"
        ].to_dict()

        # Agrupar movimentos por placa
        mapa_movs = {}
        for placa, group in df_mov.groupby("Placa_Clean"):
            # Ordenar por data
            group_sorted = group.sort_values("Data_da_movimentação")
            movs_lista = []
            for _, row in group_sorted.iterrows():
                data = row["Data_da_movimentação"]
                origem = row["Unidade_de_Origem"]
                destino = row["Unidade_de_Destino"]
                if pd.notna(destino):
                    movs_lista.append((data, origem, destino))
            if movs_lista:
                mapa_movs[placa] = movs_lista

        print(f"   ✅ Histórico de movimentações mapeado para {len(mapa_movs)} placas.")
        return mapa_movs, fallback_veiculos

    except Exception as e:
        print(f"⚠️ Erro ao criar mapa de movimentações: {e}")
        return {}, {}


def _buscar_filial_por_movimentacao_legado(placa, data_comb, mapa_movs, fallback_veiculos):
    """
    Busca a filial onde o veículo estava na data de combustível com base nas movimentações.
    """
    if placa not in mapa_movs:
        return fallback_veiculos.get(placa)

    hist = mapa_movs[placa]

    if pd.isna(data_comb):
        return hist[-1][2]

    melhor_destino = None
    for data_mov, origem, destino in hist:
        if data_mov <= data_comb:
            melhor_destino = destino
        else:
            break

    if melhor_destino is None:
        melhor_destino = hist[0][1]

    return melhor_destino


def _aplicar_filial_manutencao_legado(
    df,
    historico_filiais,
    mapa_datas_manutencao=None,
    coluna_placa="Placa",
    coluna_garagem="Garagem",
    coluna_data="Data da transacao",
    coluna_id="Id transacao",
    excecoes_placa_exclusivas=None,
):
    """
    Aplica a filial de manutenção ao DataFrame usando LÓGICA TEMPORAL e DE MOVIMENTAÇÕES.

    Para cada abastecimento:
    1. Verifica exceções por ID de transação (EXCECOES_TRANSACOES)
    2. Verifica exceções forçadas por placa (EXCECOES_FORCADAS)
    3. Busca no histórico de movimentações (planilha de movimentos) a filial de destino na data do abastecimento
    4. Caso não encontre movimentos, usa o histórico de manutenção
    5. Se não houver histórico, mantém garagem original
    """
    # Normalizar placas
    df["Placa_Clean"] = (
        df[coluna_placa]
        .astype(str)
        .str.replace("-", "", regex=False)
        .str.strip()
        .str.upper()
    )

    # Converter data de combustível
    if coluna_data in df.columns:
        df["Data_Combustivel_Parsed"] = pd.to_datetime(
            df[coluna_data], dayfirst=True, format="mixed", errors="coerce"
        )

    stats = {
        "total": 0,
        "excecao_forcada": 0,
        "excecao_exclusiva": 0,
        "sem_historico": 0,
        "referencia_manteve_garagem": 0,
        "temporal_match": 0,
        "sem_data_fallback": 0,
    }

    # Carregar dados de movimentação e veículos ativos do banco de dados
    mapa_movs, fallback_veiculos = _criar_mapa_movimentacoes_e_veiculos_legado()

    def determinar_filial(row):
        stats["total"] += 1
        placa = row["Placa_Clean"]
        garagem_original = row[coluna_garagem]

        # PRIORIDADE 0: Exceções por ID de Transação (Robust Match)
        id_col_real = (
            coluna_id
            if coluna_id in row.index
            else next(
                (
                    c
                    for c in row.index
                    if str(c).lower()
                    in [
                        "transacao",
                        "transação",
                        "id transacao",
                        "id transação",
                        "id",
                        "identificador",
                        "número tr.",
                        "nº transação",
                    ]
                ),
                None,
            )
        )

        if id_col_real:
            val_raw = row[id_col_real]
            if pd.notna(val_raw):
                try:
                    id_trans = str(int(float(val_raw))).strip()
                except:
                    id_trans = str(val_raw).split(".")[0].strip()

        # TAI9A24 agora é tratada via EXCECOES_FORCADAS (→ GRITSCH - RIA)
        # A exceção hardcoded anterior para POA foi removida em Agosto/2026.

        # PRIORIDADE 1a: exceção exclusiva do tipo de custo (ex.: EXCECOES_COMBUSTIVEL,
        # passada só pelo executar_resumos). Vem antes das forçadas por ser mais
        # específica; o recálculo da manutenção não passa este parâmetro.
        if excecoes_placa_exclusivas and placa in excecoes_placa_exclusivas:
            stats["excecao_exclusiva"] += 1
            return excecoes_placa_exclusivas[placa]

        # PRIORIDADE 1b: Exceções forçadas por placa
        if placa in EXCECOES_FORCADAS_ATIVAS:
            stats["excecao_forcada"] += 1
            return EXCECOES_FORCADAS_ATIVAS[placa]

        data_comb = row.get("Data_Combustivel_Parsed", pd.NaT)

        # Removidas em 02/10/2026 três exceções que viviam cravadas aqui, fora
        # dos arquivos de configuração — regra invisível para quem lê o
        # excecoes_custos.py. Pela regra única do fechamento (o custo segue o
        # veículo, e só muda com transferência registrada), elas não se
        # sustentavam: SFA6I75, SFA6I76 e SFD9G67 eram forçadas para MATRIZ
        # enquanto a linha do tempo as coloca em CHA, CTB e CWB (BASE);
        # SFD3E82 -> MGA e RHA3E79 -> CWB (BASE) apenas repetiam o que a linha
        # do tempo já devolvia. Para reativar qualquer uma, escreva em
        # EXCECOES_FORCADAS (src/filiais_tratadas.py).

        # PRIORIDADE 2: Tabela de movimentos do BlueFleet (dbo.Movimentos)
        # Regra: o custo segue o veículo — usa a filial onde o veículo estava na data
        filial_movimento = _buscar_filial_por_movimentacao_legado(
            placa, data_comb, mapa_movs, fallback_veiculos
        )
        if filial_movimento and pd.notna(filial_movimento):
            filial_mov_norm = normalizar_filial(filial_movimento)
            if filial_mov_norm:
                filial_upper = str(filial_mov_norm).upper()
                if "REFER" in filial_upper:
                    # Unidade de outra empresa do grupo → manter garagem TruckPag
                    stats["referencia_manteve_garagem"] += 1
                    return garagem_original

                if pd.notna(data_comb):
                    stats["temporal_match"] += 1
                else:
                    stats["sem_data_fallback"] += 1
                return filial_mov_norm

        # Sem filial válida via movimentos → manter garagem original do TruckPag
        stats["sem_historico"] += 1
        return garagem_original

    # Aplicar
    df["Filial_Final"] = df.apply(determinar_filial, axis=1)

    # Normalizar
    df["Filial_Final"] = df["Filial_Final"].apply(normalizar_filial)
    df[coluna_garagem] = df[coluna_garagem].apply(normalizar_filial)

    # Estatísticas
    total_registros = len(df)
    realocados = df[df["Filial_Final"] != df[coluna_garagem]]
    placas_realocadas = (
        realocados["Placa_Clean"].nunique() if len(realocados) > 0 else 0
    )
    registros_realocados = len(realocados)

    print(f"📊 Realocação de filiais:")
    print(f"   - {placas_realocadas} placas únicas realocadas")
    print(
        f"   - {registros_realocados}/{total_registros} registros afetados ({registros_realocados / total_registros * 100:.1f}%)"
    )
    print(f"\n📅 Por movimentações (dbo.Movimentos):")
    if stats["excecao_exclusiva"]:
        print(f"   - {stats['excecao_exclusiva']} registros: exceção exclusiva do tipo de custo (manual)")
    print(f"   - {stats['excecao_forcada']} registros: exceção forçada (manual)")
    print(f"   - {stats['temporal_match']} registros: filial via movimentação")
    print(f"   - {stats['sem_data_fallback']} registros: sem data (usou FilialOperacional)")
    print(f"   - {stats['referencia_manteve_garagem']} registros: unidade REFERÊNCIA → manteve garagem TruckPag")
    print(f"   - {stats['sem_historico']} registros: sem movimentação → manteve garagem TruckPag")

    return df


# =============================================================================
# LINHA DO TEMPO OFICIAL DE FILIAIS (IdVeiculo)
#
# As definições abaixo substituem, por compatibilidade de nome, o resolvedor
# legado acima. O bloco anterior permanece no arquivo durante a comparação para
# facilitar auditoria, mas não é mais chamado pelos fluxos do fechamento.
# =============================================================================

PREFIXO_TRANSFERENCIA = "UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE "
SEPARADOR_TRANSFERENCIA = " PARA "

# Query fornecida como referência funcional. Ela é mantida literalmente e sem o
# filtro origem <> destino; esse filtro pertence à construção da linha do tempo.
QUERY_HISTORICO_TRANSFERENCIAS_REFERENCIA = """
SELECT
    hsv.[UltimaAtualizacao] AS [DataTransferencia],
    hsv.[IdVeiculo],
    hsv.[Placa],

    LTRIM(
        RTRIM(
            SUBSTRING(
                hsv.[Informacoes],
                LEN('UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE ') + 1,
                CHARINDEX(
                    ' PARA ',
                    hsv.[Informacoes],
                    LEN('UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE ') + 1
                ) - LEN('UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE ') - 1
            )
        )
    ) AS [FilialOrigem],

    LTRIM(
        RTRIM(
            SUBSTRING(
                hsv.[Informacoes],
                CHARINDEX(
                    ' PARA ',
                    hsv.[Informacoes],
                    LEN('UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE ') + 1
                ) + LEN(' PARA '),
                LEN(hsv.[Informacoes])
            )
        )
    ) AS [FilialDestino],

    hsv.[AtualizadoPor] AS [UsuarioResponsavel],
    hsv.[DataAtualizacaoDados],
    hsv.[Informacoes] AS [DescricaoOriginal],

    v.[SituacaoVeiculo] AS [SituacaoAtualVeiculo],
    v.[LocalizacaoVeiculo] AS [LocalizacaoAtualVeiculo],
    v.[Filial] AS [FilialCompraAtual],
    v.[FilialOperacional] AS [FilialOperacionalAtual],
    v.[Patio] AS [PatioAtual],
    v.[DataAtualizacaoDados] AS [DataAtualizacaoCadastro]
FROM [dbo].[HistoricoSituacaoVeiculos] AS hsv
LEFT JOIN [dbo].[Veiculos] AS v
    ON v.[IdVeiculo] = hsv.[IdVeiculo]
WHERE hsv.[Informacoes] LIKE
    'UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE % PARA %'
ORDER BY
    hsv.[UltimaAtualizacao] DESC,
    hsv.[Placa];
"""

QUERY_VEICULOS_ATUAIS = """
SELECT
    [IdVeiculo],
    [Placa],
    [FilialOperacional],
    [SituacaoVeiculo],
    [LocalizacaoVeiculo],
    [Filial],
    [Patio],
    [DataAtualizacaoDados]
FROM [dbo].[Veiculos];
"""


@dataclass(frozen=True)
class EventoTransferencia:
    """Uma transferência efetiva, preservando os campos necessários à auditoria."""

    data_transferencia: pd.Timestamp
    id_veiculo: str
    placa: str | None
    filial_origem: str
    filial_destino: str
    descricao_original: str | None
    usuario_responsavel: object = None
    data_atualizacao_dados: object = None

    # Nomes iguais aos aliases SQL facilitam auditoria e mantêm o objeto
    # interoperável com código que antes recebia uma Series do pandas.
    @property
    def DescricaoOriginal(self):
        return self.descricao_original

    @property
    def DataTransferencia(self):
        return self.data_transferencia


@dataclass
class ContextoFiliais:
    """Índices da linha do tempo; relacionamentos internos usam IdVeiculo."""

    eventos_por_id: dict
    filial_atual_por_id: dict
    id_por_placa: dict
    ids_por_placa: dict


@dataclass(frozen=True)
class ResultadoFilial:
    filial: object
    fonte: str
    id_veiculo: str | None
    evento_referencia: EventoTransferencia | None = None


def _normalizar_placa(placa):
    if placa is None or pd.isna(placa):
        return None
    placa = str(placa).replace("-", "").replace(" ", "").strip().upper()
    return None if not placa or placa == "NAN" else placa


def _sincronizar_campos_excecao(
    df, mascara, filial, id_unidade_faturamento=None
):
    """Mostra a filial forçada nos campos operacionais do arquivo de saída.

    Garagem, centro de custo, unidade de faturamento e campos operacionais
    vindos da TruckPag/Bluefleet podem continuar com a unidade antiga, mesmo
    quando a placa precisa ser cobrada por uma exceção. Para que o arquivo
    entregue à filial não fique contraditório, a linha excepcional passa a
    exibir o mesmo destino nesses campos. Os valores de origem são preservados
    em colunas de auditoria internas.
    """
    for coluna in (
        "Garagem",
        "Centro de custo",
        "Centro de Custo",
        "Centro Custo",
        "CentroCusto",
        "UnidadeDeFaturamento",
        "IdUnidadeDeFaturamento",
        "FilialOperacional",
        "FilialOperacionalOcorrencia",
        "MovFilialDestino",
    ):
        if coluna not in df.columns:
            continue
        if coluna == "IdUnidadeDeFaturamento" and id_unidade_faturamento is None:
            # Nunca inventar um ID: sem um valor oficial, preservamos o bruto.
            continue
        coluna_original = f"{coluna} (Original)"
        if coluna_original not in df.columns:
            df[coluna_original] = pd.NA
        sem_original_registrado = mascara & df[coluna_original].isna()
        df.loc[sem_original_registrado, coluna_original] = df.loc[
            sem_original_registrado, coluna
        ]
        df.loc[mascara, coluna] = (
            id_unidade_faturamento
            if coluna == "IdUnidadeDeFaturamento"
            else filial
        )
    return df


def selecionar_colunas_de_saida(df, colunas_entrada):
    """Remove campos técnicos antes de gravar os arquivos operacionais.

    A resolução temporal precisa de colunas auxiliares (ID, fonte, datas e
    descrições do histórico), mas o layout entregue às filiais deve continuar
    exatamente com as colunas do arquivo de entrada, na mesma ordem.
    """
    colunas_presentes = [coluna for coluna in colunas_entrada if coluna in df.columns]
    return df.loc[:, colunas_presentes].copy()


def _normalizar_id_veiculo(valor):
    """Evita que o mesmo ID vire chaves diferentes (123, 123.0 e '123')."""
    if valor is None or pd.isna(valor):
        return None
    if isinstance(valor, bool):
        return str(valor)
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    texto = str(valor).strip()
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return texto or None


def _partes_alteracao_unidade(texto, unidades_conhecidas=None):
    """Extrai somente a mensagem oficial de alteração de unidade operacional.

    O último separador é intencional: nomes reais como "VEÍCULOS PARA VENDA"
    contêm a palavra PARA. A query original permanece acima; a DescricaoOriginal
    é a fonte usada para validar e corrigir essa ambiguidade na linha do tempo.
    """
    if texto is None or pd.isna(texto):
        return (None, None)
    frase = str(texto).strip()
    if not frase.upper().startswith(PREFIXO_TRANSFERENCIA.upper()):
        return (None, None)
    corpo = frase[len(PREFIXO_TRANSFERENCIA):]
    if SEPARADOR_TRANSFERENCIA not in corpo:
        return (None, None)

    conhecidas = set(FILIAIS_VALIDAS) | set(UNIDADES_NAO_OPERACIONAIS)
    if unidades_conhecidas:
        conhecidas.update(unidades_conhecidas)
    chaves_conhecidas = {_chave_filial(normalizar_filial(u)) for u in conhecidas}

    # Testa todos os separadores e prefere a única divisão em que os dois lados
    # são unidades conhecidas. Isso resolve inclusive:
    # "VEÍCULOS PARA VENDA PARA VEÍCULOS PARA VENDA".
    candidatas = []
    inicio = 0
    while True:
        posicao = corpo.find(SEPARADOR_TRANSFERENCIA, inicio)
        if posicao < 0:
            break
        possivel_origem = corpo[:posicao].strip()
        possivel_destino = corpo[posicao + len(SEPARADOR_TRANSFERENCIA):].strip()
        if (
            _chave_filial(normalizar_filial(possivel_origem)) in chaves_conhecidas
            and _chave_filial(normalizar_filial(possivel_destino)) in chaves_conhecidas
        ):
            candidatas.append((possivel_origem, possivel_destino))
        inicio = posicao + 1

    if len(candidatas) == 1:
        origem, destino = candidatas[0]
    elif len(candidatas) > 1:
        return (None, None)
    else:
        # Compatibilidade para uma unidade nova ainda não cadastrada na lista
        # local. A descrição continua preservada para que o caso seja auditado.
        origem, destino = corpo.rsplit(SEPARADOR_TRANSFERENCIA, 1)
        origem, destino = origem.strip(), destino.strip()
    if not origem or not destino:
        return (None, None)
    # O critério do requisito é origem <> destino no evento original. Não use
    # normalizar_filial aqui: aliases distintos (por exemplo CWB ECT -> CWB
    # BASE) continuam sendo uma transferência auditável, embora consolidem no
    # mesmo nome de saída.
    if _chave_filial(origem) == _chave_filial(destino):
        return (None, None)
    return origem, destino


def _valor_linha(linha, *nomes):
    for nome in nomes:
        if nome in linha.index:
            return linha[nome]
    return None


def _timestamp_sem_fuso(valor):
    data = pd.to_datetime(valor, errors="coerce")
    if pd.isna(data):
        return pd.NaT
    data = pd.Timestamp(data)
    if data.tzinfo is not None:
        data = data.tz_localize(None)
    return data


def construir_contexto_filiais(df_transferencias, df_veiculos=None):
    """Cria a linha do tempo efetiva por IdVeiculo a partir da fonte oficial.

    Eventos origem=destino ficam disponíveis no DataFrame bruto retornado pela
    consulta, mas são deliberadamente excluídos daqui. A placa só serve para
    descobrir o ID na borda quando uma fonte (como TruckPag) não fornece o ID;
    placas ligadas a mais de um ID são consideradas ambíguas e não são usadas.
    """
    if df_transferencias is None:
        df_transferencias = pd.DataFrame()
    if df_veiculos is None:
        df_veiculos = pd.DataFrame()

    eventos_por_id = {}
    placas_para_ids = {}

    unidades_conhecidas = set(FILIAIS_VALIDAS) | set(UNIDADES_NAO_OPERACIONAIS)
    # Não adicionamos FilialOrigem/FilialDestino vindas da própria query: no
    # caso ambíguo, justamente esses dois campos podem estar mal particionados.
    for quadro, colunas in (
        (df_veiculos, ("FilialOperacional", "FilialOperacionalAtual")),
    ):
        for coluna in colunas:
            if coluna in quadro.columns:
                unidades_conhecidas.update(
                    str(v).strip() for v in quadro[coluna].dropna() if str(v).strip()
                )

    for ordem, (_, linha) in enumerate(df_transferencias.iterrows()):
        id_veiculo = _normalizar_id_veiculo(_valor_linha(linha, "IdVeiculo"))
        data = _timestamp_sem_fuso(
            _valor_linha(linha, "DataTransferencia", "Data_da_movimentação")
        )
        descricao = _valor_linha(linha, "DescricaoOriginal", "Informacoes")

        # Quando há descrição, ela valida o tipo do evento e também corrige o
        # caso de nomes de unidade que contêm " PARA ".
        origem_texto, destino_texto = _partes_alteracao_unidade(
            descricao, unidades_conhecidas
        )
        if descricao is not None and pd.notna(descricao):
            origem, destino = origem_texto, destino_texto
        else:
            origem = _valor_linha(linha, "FilialOrigem", "Unidade_de_Origem")
            destino = _valor_linha(linha, "FilialDestino", "Unidade_de_Destino")

        if not id_veiculo or pd.isna(data) or not origem or not destino:
            continue

        if _chave_filial(origem) == _chave_filial(destino):
            continue
        origem = normalizar_filial(origem)
        destino = normalizar_filial(destino)
        if not origem or not destino:
            continue

        placa = _normalizar_placa(_valor_linha(linha, "Placa"))
        evento = EventoTransferencia(
            data_transferencia=data,
            id_veiculo=id_veiculo,
            placa=placa,
            filial_origem=origem,
            filial_destino=destino,
            descricao_original=(str(descricao) if descricao is not None and pd.notna(descricao) else None),
            usuario_responsavel=_valor_linha(linha, "UsuarioResponsavel", "AtualizadoPor"),
            data_atualizacao_dados=_valor_linha(linha, "DataAtualizacaoDados"),
        )
        # A ordem original desempata eventos com o mesmo instante de forma
        # estável; a regra de negócio continua sendo UltimaAtualizacao.
        eventos_por_id.setdefault(id_veiculo, []).append((data, ordem, evento))
        if placa:
            placas_para_ids.setdefault(placa, set()).add(id_veiculo)

    eventos_ordenados = {}
    for id_veiculo, itens in eventos_por_id.items():
        itens.sort(key=lambda item: (item[0], item[1]))
        eventos_ordenados[id_veiculo] = [item[2] for item in itens]

    filial_atual_por_id = {}
    for _, linha in df_veiculos.iterrows():
        id_veiculo = _normalizar_id_veiculo(_valor_linha(linha, "IdVeiculo"))
        placa = _normalizar_placa(_valor_linha(linha, "Placa"))
        filial = _valor_linha(linha, "FilialOperacional", "FilialOperacionalAtual")
        if id_veiculo:
            if filial is not None and pd.notna(filial):
                filial_atual_por_id[id_veiculo] = normalizar_filial(filial)
            if placa:
                placas_para_ids.setdefault(placa, set()).add(id_veiculo)

    ids_por_placa = {
        placa: frozenset(ids) for placa, ids in placas_para_ids.items()
    }
    id_por_placa = {
        placa: next(iter(ids))
        for placa, ids in ids_por_placa.items()
        if len(ids) == 1
    }
    return ContextoFiliais(
        eventos_por_id=eventos_ordenados,
        filial_atual_por_id=filial_atual_por_id,
        id_por_placa=id_por_placa,
        ids_por_placa=ids_por_placa,
    )


def resolver_filial_na_data(
    contexto,
    id_veiculo=None,
    data_registro=None,
    placa=None,
    filial_original=None,
):
    """Determina a filial válida no instante do registro analisado."""
    id_resolvido = _normalizar_id_veiculo(id_veiculo)
    if id_resolvido is None:
        id_resolvido = contexto.id_por_placa.get(_normalizar_placa(placa))

    eventos = contexto.eventos_por_id.get(id_resolvido, []) if id_resolvido else []
    data = _timestamp_sem_fuso(data_registro)

    if eventos:
        if pd.isna(data):
            evento = eventos[-1]
            return ResultadoFilial(
                evento.filial_destino,
                "historico_ultimo_destino_sem_data",
                id_resolvido,
                evento,
            )

        evento_aplicavel = None
        for evento in eventos:
            if evento.data_transferencia <= data:
                evento_aplicavel = evento
            else:
                break
        if evento_aplicavel is not None:
            return ResultadoFilial(
                evento_aplicavel.filial_destino,
                "historico_destino",
                id_resolvido,
                evento_aplicavel,
            )

        primeiro = eventos[0]
        return ResultadoFilial(
            primeiro.filial_origem,
            "historico_origem_anterior_primeiro_evento",
            id_resolvido,
            primeiro,
        )

    if id_resolvido in contexto.filial_atual_por_id:
        return ResultadoFilial(
            contexto.filial_atual_por_id[id_resolvido],
            "cadastro_atual_sem_historico",
            id_resolvido,
        )

    return ResultadoFilial(
        normalizar_filial(filial_original),
        "filial_original_sem_historico",
        id_resolvido,
    )


def _abrir_conexao_bluefleet():
    import pyodbc

    host = os.getenv("DB_HOST")
    db = os.getenv("DB_NAME")
    user = os.getenv("DB_USER")
    pwd = os.getenv("DB_PASSWORD")
    if not all([host, db, user, pwd]):
        raise EnvironmentError(
            "Variáveis de ambiente do BlueFleet incompletas. "
            "Configure DB_HOST, DB_NAME, DB_USER e DB_PASSWORD no arquivo .env"
        )
    conn_str = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={host},1433;DATABASE={db};UID={user};PWD={pwd};"
        "TrustServerCertificate=yes;Connection Timeout=30;"
    )
    return pyodbc.connect(conn_str)


@lru_cache(maxsize=8)
def buscar_ids_unidades_faturamento(filiais):
    """Busca no banco o ID oficial da unidade de faturamento de cada filial.

    A chave é a filial normalizada usada pelas exceções. O ID não é inferido a
    partir de ``IdFilialOperacional``: são cadastros distintos no Bluefleet.
    """
    filiais = tuple(sorted(set(filiais)))
    if not filiais:
        return {}

    marcadores = ", ".join("?" for _ in filiais)
    consulta = f"""
        SELECT DISTINCT IdUnidadeDeFaturamento, UnidadeDeFaturamento
        FROM dbo.NotasFiscais
        WHERE UnidadeDeFaturamento IN ({marcadores})
          AND IdUnidadeDeFaturamento IS NOT NULL
    """
    try:
        conexao = _abrir_conexao_bluefleet()
        try:
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                dados = pd.read_sql(consulta, conexao, params=list(filiais))
        finally:
            conexao.close()
    except Exception as erro:
        print(f"⚠️  Não foi possível buscar IDs de unidade de faturamento: {erro}")
        return {}

    resultado = {}
    for filial in filiais:
        ids = dados.loc[
            dados["UnidadeDeFaturamento"] == filial,
            "IdUnidadeDeFaturamento",
        ].dropna().unique()
        if len(ids) == 1:
            resultado[filial] = int(ids[0])
        elif len(ids) == 0:
            print(f"⚠️  Unidade de faturamento sem ID oficial encontrado: {filial}")
        else:
            print(
                f"⚠️  Unidade de faturamento com IDs conflitantes para {filial}: "
                f"{list(ids)}. ID original preservado."
            )
    return resultado


def carregar_movimentacoes_banco():
    """Carrega a query oficial de transferências e o cadastro atual de fallback.

    O nome foi preservado para não quebrar integrações existentes. O primeiro
    DataFrame agora contém exclusivamente HistoricoSituacaoVeiculos; dbo.Movimentos
    não participa mais da decisão de filial.
    """
    import warnings

    conn = _abrir_conexao_bluefleet()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            df_historico = pd.read_sql(
                QUERY_HISTORICO_TRANSFERENCIAS_REFERENCIA, conn
            )
            df_veiculos = pd.read_sql(QUERY_VEICULOS_ATUAIS, conn)
    finally:
        conn.close()

    # Aliases mantêm leitores antigos operacionais enquanto expõem os campos
    # oficiais novos e DescricaoOriginal para auditoria.
    df_historico["Data_da_movimentação"] = df_historico["DataTransferencia"]
    df_historico["Unidade_de_Origem"] = df_historico["FilialOrigem"]
    df_historico["Unidade_de_Destino"] = df_historico["FilialDestino"]
    return df_historico, df_veiculos


def criar_contexto_filiais_banco():
    print("🔍 Carregando histórico oficial de filiais por IdVeiculo...")
    df_historico, df_veiculos = carregar_movimentacoes_banco()
    contexto = construir_contexto_filiais(df_historico, df_veiculos)
    total_eventos = sum(len(eventos) for eventos in contexto.eventos_por_id.values())
    ambiguas = sum(1 for ids in contexto.ids_por_placa.values() if len(ids) > 1)
    print(
        f"   ✅ {total_eventos} transferências efetivas de "
        f"{len(contexto.eventos_por_id)} veículos mapeadas por IdVeiculo."
    )
    if ambiguas:
        print(
            f"   ⚠️  {ambiguas} placa(s) associada(s) a mais de um IdVeiculo; "
            "não serão usadas como relacionamento."
        )
    return contexto


def criar_mapa_movimentacoes_e_veiculos():
    """Compatibilidade: devolve mapas por IdVeiculo, nunca por placa."""
    contexto = criar_contexto_filiais_banco()
    return contexto.eventos_por_id, contexto.filial_atual_por_id


def buscar_filial_por_movimentacao(chave, data_registro, mapa_movs, fallback_veiculos):
    """Compatibilidade com a API antiga, agora esperando chave IdVeiculo."""
    id_veiculo = _normalizar_id_veiculo(chave)
    eventos = mapa_movs.get(id_veiculo, [])
    if eventos and isinstance(eventos[0], EventoTransferencia):
        contexto = ContextoFiliais(mapa_movs, fallback_veiculos, {}, {})
        return resolver_filial_na_data(
            contexto, id_veiculo=id_veiculo, data_registro=data_registro
        ).filial

    # Aceita mapas legados somente para não quebrar uma chamada externa antiga.
    if not eventos:
        return fallback_veiculos.get(chave)
    data = _timestamp_sem_fuso(data_registro)
    if pd.isna(data):
        return eventos[-1][2]
    destino = None
    for data_evento, origem, filial_destino in eventos:
        if _timestamp_sem_fuso(data_evento) <= data:
            destino = filial_destino
        else:
            break
    return destino if destino is not None else eventos[0][1]


def _datas_com_hora(df, coluna_data, coluna_hora=None):
    if coluna_data not in df.columns:
        return pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    datas = pd.to_datetime(
        df[coluna_data], dayfirst=True, format="mixed", errors="coerce"
    )
    candidatos = [coluna_hora] if coluna_hora else []
    candidatos.extend(["Hora da transacao", "Hora da transação", "Hora"])
    hora_real = next((c for c in candidatos if c and c in df.columns), None)
    if hora_real is None:
        return datas

    combinadas = datas.copy()
    for indice in df.index:
        data = datas.loc[indice]
        hora = df.at[indice, hora_real]
        if pd.isna(data) or hora is None or pd.isna(hora):
            continue
        if hasattr(hora, "hour"):
            delta = pd.to_timedelta(
                hora.hour * 3600 + hora.minute * 60 + hora.second,
                unit="s",
            )
        elif isinstance(hora, (int, float)) and 0 <= hora < 1:
            delta = pd.to_timedelta(float(hora), unit="D")
        else:
            partes = str(hora).strip().split(":")
            if len(partes) in (2, 3) and all(p.replace(".", "", 1).isdigit() for p in partes):
                segundos = float(partes[2]) if len(partes) == 3 else 0.0
                delta = pd.to_timedelta(
                    int(partes[0]) * 3600 + int(partes[1]) * 60 + segundos,
                    unit="s",
                )
            else:
                delta = pd.to_timedelta(str(hora), errors="coerce")
        if pd.notna(delta):
            combinadas.loc[indice] = pd.Timestamp(data).normalize() + delta
    return combinadas


def aplicar_filial_manutencao(
    df,
    historico_filiais=None,
    mapa_datas_manutencao=None,
    coluna_placa="Placa",
    coluna_garagem="Garagem",
    coluna_data="Data da transacao",
    coluna_id="Id transacao",
    excecoes_placa_exclusivas=None,
    coluna_id_veiculo="IdVeiculo",
    coluna_hora=None,
    contexto_filiais=None,
):
    """Aplica a filial válida na data, usando IdVeiculo e o histórico oficial.

    ``historico_filiais`` e ``mapa_datas_manutencao`` permanecem na assinatura
    para compatibilidade, mas a única fonte histórica é
    dbo.HistoricoSituacaoVeiculos. A placa é usada apenas para localizar um ID
    inequívoco quando o arquivo de origem não oferece IdVeiculo.
    """
    del historico_filiais, mapa_datas_manutencao, coluna_id
    df = df.copy()
    if coluna_placa in df.columns:
        df["Placa_Clean"] = df[coluna_placa].apply(_normalizar_placa)
    else:
        df["Placa_Clean"] = None
    df["Data_Filial_Parsed"] = _datas_com_hora(df, coluna_data, coluna_hora)
    # Nome legado preservado para relatórios/diagnósticos existentes.
    df["Data_Combustivel_Parsed"] = df["Data_Filial_Parsed"]

    contexto = contexto_filiais or criar_contexto_filiais_banco()
    stats = {
        "historico": 0,
        "cadastro_atual": 0,
        "filial_original": 0,
        "excecao_manual": 0,
        "placa_ambigua": 0,
        "referencia": 0,
    }

    resultados = []
    for _, linha in df.iterrows():
        placa = linha.get("Placa_Clean")
        filial_original = linha.get(coluna_garagem)
        id_informado = linha.get(coluna_id_veiculo) if coluna_id_veiculo in df.columns else None

        # A exceção específica do tipo de custo tem precedência sobre histórico
        # e sobre a exceção geral da placa.
        if excecoes_placa_exclusivas and placa in excecoes_placa_exclusivas:
            resultado = ResultadoFilial(
                normalizar_filial(excecoes_placa_exclusivas[placa]),
                "excecao_manual_tipo_custo",
                _normalizar_id_veiculo(id_informado),
            )
        elif placa in EXCECOES_FORCADAS_ATIVAS:
            resultado = ResultadoFilial(
                EXCECOES_FORCADAS_ATIVAS[placa],
                "excecao_manual_forcada",
                _normalizar_id_veiculo(id_informado),
            )
        else:
            resultado = resolver_filial_na_data(
                contexto,
                id_veiculo=id_informado,
                data_registro=linha.get("Data_Filial_Parsed"),
                placa=placa,
                filial_original=filial_original,
            )

        if placa in contexto.ids_por_placa and len(contexto.ids_por_placa[placa]) > 1:
            if _normalizar_id_veiculo(id_informado) is None:
                stats["placa_ambigua"] += 1

        filial = normalizar_filial(resultado.filial)
        fonte = resultado.fonte
        if filial is not None and pd.notna(filial) and "REFER" in str(filial).upper():
            # Regra estrutural do FKM: unidades de outra empresa do grupo não
            # recebem arquivo. Mantemos a origem do registro, mas a auditoria do
            # evento histórico continua nas colunas de referência.
            filial = normalizar_filial(filial_original)
            fonte += "_referencia_manteve_original"
            stats["referencia"] += 1

        if fonte.startswith("historico"):
            stats["historico"] += 1
        elif fonte.startswith("cadastro_atual"):
            stats["cadastro_atual"] += 1
        elif fonte.startswith("excecao_manual"):
            stats["excecao_manual"] += 1
        else:
            stats["filial_original"] += 1
        resultados.append((resultado, filial, fonte))

    df["IdVeiculo_Resolvido"] = [r.id_veiculo for r, _, _ in resultados]
    df["Filial_Final"] = [filial for _, filial, _ in resultados]
    df["Fonte_Filial_Final"] = [fonte for _, _, fonte in resultados]
    df["Data_Transferencia_Referencia"] = [
        r.evento_referencia.data_transferencia if r.evento_referencia else pd.NaT
        for r, _, _ in resultados
    ]
    df["Descricao_Transferencia_Referencia"] = [
        r.evento_referencia.descricao_original if r.evento_referencia else None
        for r, _, _ in resultados
    ]

    # Em exceção, o arquivo precisa exibir a mesma filial na alocação e no
    # centro de custo; caso contrário, uma placa cobrada por CWB continuaria
    # aparentando ser CSC nos "Dados Brutos" do FKM.
    mascaras_excecao = df["Fonte_Filial_Final"].astype(str).str.startswith(
        "excecao_", na=False
    )
    if mascaras_excecao.any():
        for filial in df.loc[mascaras_excecao, "Filial_Final"].dropna().unique():
            _sincronizar_campos_excecao(
                df,
                mascaras_excecao & (df["Filial_Final"] == filial),
                filial,
            )

    if coluna_garagem in df.columns:
        df[coluna_garagem] = df[coluna_garagem].apply(normalizar_filial)
    total = len(df)
    coluna_garagem_original = f"{coluna_garagem} (Original)"
    garagem_para_comparacao = df.get(
        coluna_garagem_original,
        pd.Series(pd.NA, index=df.index),
    ).where(
        df.get(coluna_garagem_original, pd.Series(pd.NA, index=df.index)).notna(),
        df.get(coluna_garagem, pd.Series("", index=df.index)),
    )
    realocados = (
        df["Filial_Final"].fillna("").astype(str)
        != garagem_para_comparacao.fillna("").astype(str)
    )
    placas_realocadas = df.loc[realocados, "Placa_Clean"].nunique()
    print("📊 Filial por histórico de transferências (HistoricoSituacaoVeiculos):")
    print(f"   - {int(realocados.sum())}/{total} registros realocados; {placas_realocadas} placas")
    print(f"   - {stats['historico']} registros resolvidos pela linha do tempo")
    print(f"   - {stats['cadastro_atual']} sem histórico: fallback do cadastro atual")
    print(f"   - {stats['filial_original']} sem vínculo: filial original preservada")
    if stats["placa_ambigua"]:
        print(f"   - {stats['placa_ambigua']} registros com placa ambígua, sem join por placa")
    if stats["referencia"]:
        print(f"   - {stats['referencia']} em unidade Referência: filial original preservada")
    print(
        "   - exceções gerais por placa: "
        + ("ATIVAS" if APLICAR_EXCECOES_MANUAIS else "DESATIVADAS")
    )
    print(
        "   - exceções específicas de custo: "
        + ("ATIVAS" if APLICAR_EXCECOES_CUSTOS else "DESATIVADAS")
    )
    return df


def aplicar_excecoes_manutencao(
    df,
    coluna_filial="FILIAL",
    coluna_placa="Placa",
    coluna_natureza=None,
    ids_unidades_faturamento=None,
):
    """Aplica exceções gerais e específicas de manutenção de forma central.

    Ordem de precedência: EXCECOES_FORCADAS, EXCECOES_MANUTENCAO e, por fim,
    as regras mais específicas de pneus/lataria. As coleções de custo são
    controladas por APLICAR_EXCECOES_CUSTOS, independentemente da flag das
    exceções gerais.
    """
    df = df.copy()
    if coluna_placa not in df.columns or coluna_filial not in df.columns:
        return df
    if "Placa_Clean" not in df.columns:
        df["Placa_Clean"] = df[coluna_placa].apply(_normalizar_placa)

    regras_gerais = {
        **{placa: (filial, "excecao_manual_forcada")
           for placa, filial in EXCECOES_FORCADAS_ATIVAS.items()},
        **{placa: (filial, "excecao_custo_manutencao")
           for placa, filial in EXCECOES_MANUTENCAO_ATIVAS.items()},
    }
    if ids_unidades_faturamento is None and "IdUnidadeDeFaturamento" in df.columns:
        regras_de_custo = (
            EXCECOES_FORCADAS_ATIVAS,
            EXCECOES_MANUTENCAO_ATIVAS,
            EXCECOES_PNEUS_ATIVAS,
            EXCECOES_LATARIA_ATIVAS,
        )
        destinos = {
            filial
            for regras in regras_de_custo
            for placa, filial in regras.items()
            if (df["Placa_Clean"] == placa).any()
        }
        ids_unidades_faturamento = buscar_ids_unidades_faturamento(
            tuple(destinos)
        )
    ids_unidades_faturamento = ids_unidades_faturamento or {}
    for placa, (filial, fonte) in regras_gerais.items():
        mascara = df["Placa_Clean"] == placa
        quantidade = int(mascara.sum())
        if not quantidade:
            continue
        df.loc[mascara, coluna_filial] = filial
        if "Filial_Final" in df.columns:
            df.loc[mascara, "Filial_Final"] = filial
        if "Fonte_Filial_Final" in df.columns:
            df.loc[mascara, "Fonte_Filial_Final"] = fonte
        _sincronizar_campos_excecao(
            df,
            mascara,
            filial,
            ids_unidades_faturamento.get(filial),
        )
        print(
            f"   📍 Placa {placa} direcionada para {filial} "
            f"({quantidade} registros de manutenção)"
        )

    coluna_natureza = coluna_natureza or next(
        (
            coluna
            for coluna in (
                "Natureza_Correta",
                "Natureza",
                "NaturezaFinanceira",
                "natureza",
            )
            if coluna in df.columns
        ),
        None,
    )
    if coluna_natureza is None:
        return df

    for nome, regras, termo, fonte in (
        ("EXCECOES_PNEUS", EXCECOES_PNEUS_ATIVAS, "PNEU", "excecao_custo_pneus"),
        (
            "EXCECOES_LATARIA",
            EXCECOES_LATARIA_ATIVAS,
            "LATARIA",
            "excecao_custo_lataria",
        ),
    ):
        da_natureza = df[coluna_natureza].astype(str).str.contains(
            termo, case=False, na=False
        )
        for placa, filial in regras.items():
            mascara = (df["Placa_Clean"] == placa) & da_natureza
            quantidade = int(mascara.sum())
            if not quantidade:
                continue
            df.loc[mascara, coluna_filial] = filial
            if "Filial_Final" in df.columns:
                df.loc[mascara, "Filial_Final"] = filial
            if "Fonte_Filial_Final" in df.columns:
                df.loc[mascara, "Fonte_Filial_Final"] = fonte
            _sincronizar_campos_excecao(
                df,
                mascara,
                filial,
                ids_unidades_faturamento.get(filial),
            )
            print(
                f"   📍 {nome}: placa {placa} direcionada para {filial} "
                f"({quantidade} registros)"
            )
    return df
