"""
Módulo de Mapeamento de Frota - FKM
Carrega e mapeia dados da frota para enriquecimento de análises
"""

import csv
import io
import os

import pandas as pd


def carregar_frota(caminho_frota):
    """
    Carrega o arquivo de frota e retorna um DataFrame normalizado

    Realiza:
    - Normalização de placas (remove hífens, espaços, uppercase)
    - Normalização do campo Grupo (uppercase para resolver variações de case)
    - Remove duplicatas de placas

    Args:
        caminho_frota: Caminho para o arquivo Excel de frota

    Returns:
        DataFrame com colunas: Placa_Clean, Grupo, Modelo Simplificado
        Retorna DataFrame vazio se arquivo não existir ou houver erro
    """
    try:
        if not caminho_frota:
            print("⚠️  Nenhum arquivo de frota fornecido")
            return pd.DataFrame(columns=["Placa_Clean", "Grupo", "Modelo Simplificado"])

        print(f"🔍 Carregando dados de frota: {caminho_frota}")
        df_frota = pd.read_excel(caminho_frota)

        # Validar colunas esperadas
        colunas_esperadas = ["Placa", "Grupo", "Modelo Simplificado"]
        colunas_faltantes = [col for col in colunas_esperadas if col not in df_frota.columns]

        if colunas_faltantes:
            print(f"⚠️  Colunas faltantes no arquivo de frota: {colunas_faltantes}")
            print(f"   Colunas disponíveis: {df_frota.columns.tolist()}")
            return pd.DataFrame(columns=["Placa_Clean", "Grupo", "Modelo Simplificado"])

        # Normalizar placas (mesmo padrão do filial_mapping)
        df_frota["Placa_Clean"] = (
            df_frota["Placa"]
            .astype(str)
            .str.replace("-", "", regex=False)
            .str.strip()
            .str.upper()
        )

        # Normalizar Grupo para uppercase (resolve LEVE/Leve/leve e MEDIO/Medio)
        df_frota["Grupo"] = (
            df_frota["Grupo"]
            .astype(str)
            .str.strip()
            .str.upper()
        )

        # Remover placas vazias ou inválidas
        df_frota = df_frota[df_frota["Placa_Clean"].str.len() > 0]
        df_frota = df_frota[df_frota["Placa_Clean"] != "NAN"]

        # Remover placas excluídas (sinistrados, baixados, veículos para venda)
        from src.filial_mapping import PLACAS_EXCLUIDAS_ATIVAS
        if PLACAS_EXCLUIDAS_ATIVAS:
            excluidas_count = df_frota["Placa_Clean"].isin(PLACAS_EXCLUIDAS_ATIVAS).sum()
            if excluidas_count > 0:
                df_frota = df_frota[~df_frota["Placa_Clean"].isin(PLACAS_EXCLUIDAS_ATIVAS)]
                print(f"   🚫 Removidas {excluidas_count} placas excluídas da frota (para venda/sinistrados)")

        # Manter apenas colunas relevantes
        df_frota = df_frota[["Placa_Clean", "Grupo", "Modelo Simplificado"]].copy()

        # Remover duplicatas (manter primeira ocorrência)
        placas_antes = len(df_frota)
        df_frota = df_frota.drop_duplicates(subset=["Placa_Clean"], keep="first")
        placas_depois = len(df_frota)

        if placas_antes > placas_depois:
            print(f"   ℹ️  Removidas {placas_antes - placas_depois} placas duplicadas")

        print(f"✅ Frota carregada: {len(df_frota)} veículos")
        print(f"   📊 Grupos únicos: {df_frota['Grupo'].nunique()}")
        print(f"   📊 Modelos únicos: {df_frota['Modelo Simplificado'].nunique()}")

        return df_frota

    except FileNotFoundError:
        print(f"⚠️  Arquivo de frota não encontrado: {caminho_frota}")
        return pd.DataFrame(columns=["Placa_Clean", "Grupo", "Modelo Simplificado"])
    except Exception as e:
        print(f"❌ Erro ao carregar frota: {e}")
        return pd.DataFrame(columns=["Placa_Clean", "Grupo", "Modelo Simplificado"])


def enriquecer_com_frota(df, df_frota, coluna_placa="Placa_Clean"):
    """
    Enriquece um DataFrame com dados da frota (Grupo e Modelo Simplificado)

    Realiza left-merge por Placa_Clean e preenche valores ausentes com:
    - "SEM GRUPO" para veículos sem registro na frota
    - "SEM MODELO" para veículos sem registro na frota

    Args:
        df: DataFrame a ser enriquecido
        df_frota: DataFrame da frota (retornado por carregar_frota)
        coluna_placa: Nome da coluna de placa no DataFrame (deve estar normalizada)

    Returns:
        DataFrame enriquecido com colunas Grupo e Modelo Simplificado
    """
    # Se df_frota está vazio, adicionar colunas com valores padrão
    if len(df_frota) == 0:
        print("⚠️  DataFrame de frota vazio - usando valores padrão")
        df["Grupo"] = "SEM GRUPO"
        df["Modelo Simplificado"] = "SEM MODELO"
        return df

    # Validar que a coluna de placa existe
    if coluna_placa not in df.columns:
        print(f"⚠️  Coluna '{coluna_placa}' não encontrada no DataFrame")
        df["Grupo"] = "SEM GRUPO"
        df["Modelo Simplificado"] = "SEM MODELO"
        return df

    # Realizar left merge
    df_enriquecido = pd.merge(
        df,
        df_frota[["Placa_Clean", "Grupo", "Modelo Simplificado"]],
        left_on=coluna_placa,
        right_on="Placa_Clean",
        how="left",
        suffixes=("", "_frota")
    )

    # Remover coluna duplicada se houver
    if "Placa_Clean_frota" in df_enriquecido.columns:
        df_enriquecido = df_enriquecido.drop(columns=["Placa_Clean_frota"])

    # Preencher valores ausentes
    df_enriquecido["Grupo"] = df_enriquecido["Grupo"].fillna("SEM GRUPO")
    df_enriquecido["Modelo Simplificado"] = df_enriquecido["Modelo Simplificado"].fillna("SEM MODELO")

    # Estatísticas
    total_registros = len(df_enriquecido)
    sem_grupo = (df_enriquecido["Grupo"] == "SEM GRUPO").sum()

    if sem_grupo > 0:
        placas_sem_grupo = df_enriquecido[df_enriquecido["Grupo"] == "SEM GRUPO"][coluna_placa].nunique()
        print(f"   ℹ️  {sem_grupo} registros ({placas_sem_grupo} placas únicas) sem grupo na frota")

    return df_enriquecido


# ==================== CLASSIFICAÇÃO A PARTIR DOS MAPAS ====================
#
# O Bluefleet não tem os campos "Grupo" e "Modelo Simplificado" — são
# classificações internas da Torre, mantidas à mão em dois CSVs:
#
#   dados/mapa_frota.csv   — por PLACA. Traz Grupo E Modelo_Simplificado.
#   dados/mapa_modelo.csv  — por MODELO. Traz Grupo e Modelo_Padrao. Cobre
#                            automaticamente qualquer placa nova de um modelo
#                            já conhecido, então é a que vale a pena manter.
#
# Modelo sem classificação em nenhum dos dois é acrescentado ao mapa_modelo.csv
# com o Grupo marcado como "SEM CADASTRO", para ser preenchido à mão. Enquanto
# estiver assim, o veículo aparece como "SEM GRUPO" no relatório — visível,
# nunca omitido.

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPA_FROTA_CSV = os.path.join(PROJECT_ROOT, "dados", "mapa_frota.csv")
MAPA_MODELO_CSV = os.path.join(PROJECT_ROOT, "dados", "mapa_modelo.csv")

SEM_GRUPO = "SEM GRUPO"
SEM_MODELO = "SEM MODELO"

# Marcador gravado na coluna Grupo do mapa_modelo.csv quando o modelo entra
# sem classificação. É proposital que salte aos olhos: campo em branco no fim
# de uma linha CSV passa despercebido, este dá para achar com Ctrl+F. Trocar
# o texto aqui muda em todo o sistema — é só garantir que não colida com um
# nome de grupo real (Leve, Pesado, Caminhão12Ton...).
GRUPO_PENDENTE = "SEM CADASTRO"


def _normalizar_placa(serie):
    return serie.astype(str).str.replace("-", "", regex=False).str.strip().str.upper()


def _vazio(serie):
    """True onde o valor é NaN ou string vazia."""
    return serie.isna() | (serie.astype(str).str.strip() == "")


def _sem_classificacao(serie):
    """True onde o Grupo ainda não foi definido: vazio ou o marcador pendente."""
    return _vazio(serie) | (
        serie.astype(str).str.strip().str.upper() == GRUPO_PENDENTE.upper()
    )


def _carregar_mapa(caminho, colunas):
    if not os.path.exists(caminho):
        print(f"⚠️  Mapa de referência não encontrado: {os.path.basename(caminho)}")
        return pd.DataFrame(columns=colunas)
    try:
        return pd.read_csv(caminho, encoding="utf-8", dtype=str)
    except Exception as e:
        print(f"⚠️  Erro ao ler {os.path.basename(caminho)}: {e}")
        return pd.DataFrame(columns=colunas)


def registrar_modelos_pendentes(modelos):
    """Acrescenta ao mapa_modelo.csv os modelos ainda sem classificação.

    Só adiciona; nunca altera nem remove linha existente. O Grupo recebe o
    marcador GRUPO_PENDENTE em vez de ficar vazio, para a pendência saltar aos
    olhos ao abrir o arquivo. O Modelo_Padrao vem pré-preenchido com o nome
    bruto do Bluefleet apenas para a linha não ficar pela metade.
    """
    if not modelos:
        return

    novo_arquivo = not os.path.exists(MAPA_MODELO_CSV)
    with io.open(MAPA_MODELO_CSV, "a", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f, lineterminator="\n")
        if novo_arquivo:
            escritor.writerow(["Modelo_Original", "Modelo_Padrao", "Grupo"])
        for modelo in modelos:
            escritor.writerow([modelo, modelo, GRUPO_PENDENTE])

    print(f"\n📝 {len(modelos)} modelo(s) sem classificação adicionados a "
          f"dados/{os.path.basename(MAPA_MODELO_CSV)} como '{GRUPO_PENDENTE}':")
    for modelo in modelos:
        print(f"      • {modelo}")
    print(f"   👉 Abra o arquivo, procure por '{GRUPO_PENDENTE}' e troque pelo grupo correto.")
    print("      (edite no VS Code, não no Excel — o arquivo é UTF-8 e o Excel corrompe os acentos)")


def classificar_frota(df, coluna_placa="Placa", coluna_modelo="Modelo"):
    """Adiciona 'Grupo' e 'Modelo Simplificado' ao DataFrame da frota.

    Cruza primeiro por placa (mapa_frota.csv, mais específico) e usa o modelo
    (mapa_modelo.csv) como reserva. O que não casar em nenhum dos dois fica
    como SEM GRUPO / SEM MODELO e é registrado como pendente.
    """
    df = df.copy()

    mapa_frota = _carregar_mapa(
        MAPA_FROTA_CSV, ["Placa", "Grupo", "Modelo_Padrao", "Modelo_Simplificado"]
    )
    mapa_modelo = _carregar_mapa(
        MAPA_MODELO_CSV, ["Modelo_Original", "Modelo_Padrao", "Grupo"]
    )

    df["_placa"] = _normalizar_placa(df[coluna_placa])
    df["_modelo"] = df[coluna_modelo].astype(str).str.strip().str.upper()

    # --- 1. por placa ---
    if not mapa_frota.empty:
        mf = mapa_frota.copy()
        mf["_placa"] = _normalizar_placa(mf["Placa"])
        mf = mf.drop_duplicates("_placa", keep="first")
        df = df.merge(
            mf[["_placa", "Grupo", "Modelo_Simplificado"]].rename(
                columns={"Grupo": "_grupo_placa", "Modelo_Simplificado": "_modelo_placa"}
            ),
            on="_placa", how="left",
        )
    else:
        df["_grupo_placa"] = pd.NA
        df["_modelo_placa"] = pd.NA

    # --- 2. por modelo ---
    if not mapa_modelo.empty:
        mm = mapa_modelo.copy()
        mm["_modelo"] = mm["Modelo_Original"].astype(str).str.strip().str.upper()
        mm = mm.drop_duplicates("_modelo", keep="first")
        df = df.merge(
            mm[["_modelo", "Grupo", "Modelo_Padrao"]].rename(
                columns={"Grupo": "_grupo_modelo", "Modelo_Padrao": "_modelo_modelo"}
            ),
            on="_modelo", how="left",
        )
        modelos_conhecidos = set(mm["_modelo"])
    else:
        df["_grupo_modelo"] = pd.NA
        df["_modelo_modelo"] = pd.NA
        modelos_conhecidos = set()

    # --- 3. consolidar (placa tem prioridade) ---
    # O marcador GRUPO_PENDENTE conta como "ainda não classificado": um modelo
    # já registrado à espera de preenchimento não pode virar um grupo de verdade.
    grupo = df["_grupo_placa"].where(
        ~_sem_classificacao(df["_grupo_placa"]), df["_grupo_modelo"]
    )
    modelo_simp = df["_modelo_placa"].where(~_vazio(df["_modelo_placa"]), df["_modelo_modelo"])

    df["Grupo"] = (
        grupo.where(~_sem_classificacao(grupo), SEM_GRUPO).astype(str).str.strip()
    )
    df["Modelo Simplificado"] = (
        modelo_simp.where(~_vazio(modelo_simp), SEM_MODELO).astype(str).str.strip()
    )

    # --- 4. relatar e registrar pendências ---
    sem_grupo = df["Grupo"] == SEM_GRUPO
    print(f"🏷️  Classificação da frota: {(~sem_grupo).sum()} de {len(df)} veículos "
          f"({(~sem_grupo).mean():.0%}) com grupo definido")

    if sem_grupo.any():
        print(f"   ⚠️  {sem_grupo.sum()} veículo(s) sem grupo")
        # Só entra como pendente o modelo que ainda não existe no mapa_modelo.csv.
        # O que já está lá marcado como GRUPO_PENDENTE continua aguardando
        # preenchimento e não é registrado de novo.
        novos = sorted(
            {
                m
                for m in df.loc[sem_grupo, coluna_modelo].astype(str).str.strip()
                if m and m.upper() not in modelos_conhecidos
            }
        )
        if novos:
            registrar_modelos_pendentes(novos)
        else:
            print(f"   👉 Já registrados em dados/{os.path.basename(MAPA_MODELO_CSV)} "
                  f"como '{GRUPO_PENDENTE}' — procure por esse texto e preencha o grupo.")

    return df.drop(
        columns=[
            c for c in ["_placa", "_modelo", "_grupo_placa", "_modelo_placa",
                        "_grupo_modelo", "_modelo_modelo"] if c in df.columns
        ]
    )
