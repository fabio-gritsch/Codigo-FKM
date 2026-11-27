"""
Gerador de Resumos de Manutenção por Filial
COLUNAS LADO A LADO com 2 COLUNAS VAZIAS entre cada natureza
"""

import os

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

# Importar função de normalização de filiais
from src.filial_mapping import (
    aplicar_excecoes_manutencao,
    aplicar_filial_manutencao,
    normalizar_filial,
    selecionar_colunas_de_saida,
)


def limpar_e_converter_numero(valor):
    """Converte valores com vírgula decimal para float"""
    if pd.isna(valor):
        return np.nan
    if isinstance(valor, (int, float)):
        return float(valor)
    valor_str = str(valor).strip().replace("R$", "").replace(" ", "")
    if "." in valor_str and "," in valor_str:
        valor_str = valor_str.replace(".", "").replace(",", ".")
    elif "," in valor_str:
        valor_str = valor_str.replace(",", ".")
    try:
        return float(valor_str)
    except:
        return np.nan


def tratar_dados(df):
    """Trata os dados do DataFrame"""
    print("🔧 Tratando dados...")
    colunas_numericas = ["Quantidade", "ValorUnitario", "ValorTotal"]
    for col in colunas_numericas:
        if col in df.columns:
            print(f"   Convertendo: {col}")
            df[col] = df[col].apply(limpar_e_converter_numero)

    if "Placa" in df.columns:
        print("   Removendo hífens das placas")
        df["Placa"] = df["Placa"].astype(str).str.replace("-", "", regex=False)

    print("✅ Dados tratados com sucesso!")
    return df


def normalizar_sao_paulo_base(df, coluna="FILIAL"):
    """Consolida nomes históricos de São Paulo em SÃO (BASE)."""
    if coluna in df.columns:
        df[coluna] = df[coluna].apply(normalizar_filial)
        print("🔄 São Paulo normalizada para SÃO (BASE)")
    return df


def alinhar_filial_ao_veiculo(df, coluna_filial="FILIAL"):
    """Cobra a manutenção de quem é o veículo, não de onde o serviço foi feito.

    A coluna FILIAL vem pronta da view do Bluefleet, que decide por OCORRÊNCIA:
    serviço realizado em outra filial fica com quem executou. Isso contraria a
    regra do fechamento — o custo segue o veículo, e só muda de filial quando
    existe transferência registrada na data. Um carro de Rio Verde que faz
    revisão em Perus continua sendo custo de Rio Verde.

    Aqui TODAS as linhas são recalculadas pela mesma linha do tempo que o
    combustível usa (HistoricoSituacaoVeiculos por IdVeiculo). A filial da
    ocorrência continua na planilha, como informação, mas não decide mais.

    Para manter um serviço com quem executou, use EXCECOES_MANUTENCAO (ou
    EXCECOES_PNEUS / EXCECOES_LATARIA) — de propósito, caso a caso.
    """
    col_veiculo = "FilialOperacional"
    col_data = "DataCriacao"
    if not {col_veiculo, col_data}.issubset(df.columns):
        return df

    recorte = aplicar_filial_manutencao(
        df.copy(),
        {},
        coluna_placa="Placa",
        coluna_garagem=col_veiculo,
        coluna_data=col_data,
        coluna_id_veiculo="IdVeiculo",
    )

    # Rede de proteção: o recálculo usa o FilialOperacional do veículo como
    # fallback, e ele pode ser uma unidade Referência (outra empresa do grupo),
    # que não recebe FKM. Aceitar isso faria o item evaporar em silêncio.
    nova = recorte["Filial_Final"]
    eh_nao_operacional = nova.astype(str).str.upper().str.contains("REFER", na=False)
    if eh_nao_operacional.any():
        print(f"   🛡️  {int(eh_nao_operacional.sum())} item(ns) cairiam em unidade "
              f"Referência no recálculo; mantida a filial original para não sumir do FKM.")
        nova = nova.where(~eh_nao_operacional)

    mudou = nova.notna() & (
        nova.astype(str).str.strip().str.upper()
        != df[coluna_filial].astype(str).str.strip().str.upper()
    )
    if mudou.any():
        valor = float(df.loc[mudou, "ValorTotal"].sum()) if "ValorTotal" in df.columns else 0.0
        print(f"   🔄 {int(mudou.sum())} item(ns) de manutenção reposicionados para a "
              f"filial do veículo (R$ {valor:,.2f}).")
        df.loc[nova.index[mudou], coluna_filial] = nova[mudou]

    # Mantém a trilha que explica cada decisão na aba de dados brutos.
    for coluna_auditoria in (
        "IdVeiculo_Resolvido",
        "Fonte_Filial_Final",
        "Data_Transferencia_Referencia",
        "Descricao_Transferencia_Referencia",
    ):
        if coluna_auditoria in recorte.columns:
            df[coluna_auditoria] = recorte[coluna_auditoria]
    return df


def relatar_fora_do_fkm(df, coluna_filial="FILIAL"):
    """Mostra o que não vai ser cobrado de filial nenhuma, com placa e valor.

    Manutenção de unidade Referência (outra empresa do grupo) não entra em FKM.
    Isso é regra antiga e correta, mas saía sem nenhuma linha na tela — e custo
    que some calado é como uma divergência vira prejuízo: ninguém confere o que
    não aparece.
    """
    if coluna_filial not in df.columns:
        return
    fora = df[df[coluna_filial].astype(str).str.upper().str.contains("REFER", na=False)]
    if fora.empty:
        return

    print(f"\n⏭️  FORA DO FKM — unidades não operacionais (ninguém é cobrado por isto):")
    total = 0.0
    for filial, grupo in fora.groupby(coluna_filial):
        valor = float(grupo["ValorTotal"].sum())
        total += valor
        placas = sorted(grupo["Placa"].astype(str).unique())
        resumo = ", ".join(placas[:4]) + (f" (+{len(placas) - 4})" if len(placas) > 4 else "")
        print(f"      - {filial}: R$ {valor:,.2f} em {len(grupo)} item(ns) · {resumo}")
    print(f"      {'TOTAL FORA DO FKM:':<28} R$ {total:,.2f}")


def _aplicar_excecoes_placa_legado(df, coluna_filial="FILIAL", coluna_placa="Placa"):
    """
    Aplica EXCECOES_FORCADAS e EXCECOES_MANUTENCAO (de src.filial_mapping) na
    manutenção, redirecionando os registros de cada placa para a filial correta.
    """
    # Normalizar placa para busca (mantido para compatibilidade)
    if coluna_placa in df.columns:
        df["Placa_Clean"] = (
            df[coluna_placa]
            .astype(str)
            .str.replace("-", "", regex=False)
            .str.strip()
            .str.upper()
        )

    from src.filial_mapping import (
        EXCECOES_FORCADAS_ATIVAS,
        EXCECOES_LATARIA_ATIVAS,
        EXCECOES_MANUTENCAO_ATIVAS,
        EXCECOES_PNEUS_ATIVAS,
    )

    # Os dicionários originais continuam preservados nos arquivos de
    # configuração; cada versão ativa respeita sua própria chave de controle.
    excecoes = {**EXCECOES_FORCADAS_ATIVAS, **EXCECOES_MANUTENCAO_ATIVAS}
    
    # Aplica para placas que estão na lista de exceções forçadas ou de manutenção
    for placa, filial_correta in excecoes.items():
        if "Placa_Clean" in df.columns:
            mask = df["Placa_Clean"] == placa
        else:
            mask = df[coluna_placa] == placa
            
        registros_afetados = mask.sum()
        if registros_afetados > 0:
            df.loc[mask, coluna_filial] = filial_correta
            print(f"   📍 Placa {placa} forçada para filial {filial_correta} ({registros_afetados} registros de manutenção ajustados)")

    # Exceções por NATUREZA: movem só as linhas daquela natureza, deixando o
    # resto da manutenção da placa onde está. Aplicadas DEPOIS das anteriores de
    # propósito — são as regras mais específicas, então vencem para essas linhas.
    for nome_regra, excecoes_natureza, palavra_chave, icone in (
        ("EXCECOES_PNEUS", EXCECOES_PNEUS_ATIVAS, "PNEU", "🛞"),
        ("EXCECOES_LATARIA", EXCECOES_LATARIA_ATIVAS, "LATARIA", "🎨"),
    ):
        if not excecoes_natureza:
            continue
        col_natureza = next(
            (c for c in ("Natureza_Correta", "Natureza", "NaturezaFinanceira")
             if c in df.columns),
            None,
        )
        if col_natureza is None:
            print(f"   ⚠️  {nome_regra} ignorada: coluna de natureza não encontrada.")
            continue
        da_natureza = df[col_natureza].astype(str).str.contains(
            palavra_chave, case=False, na=False
        )
        for placa, filial_correta in excecoes_natureza.items():
            if "Placa_Clean" in df.columns:
                mask = (df["Placa_Clean"] == placa) & da_natureza
            else:
                mask = (df[coluna_placa] == placa) & da_natureza
            if mask.sum() > 0:
                df.loc[mask, coluna_filial] = filial_correta
                print(f"   {icone} Placa {placa}: {int(mask.sum())} item(ns) de "
                      f"{palavra_chave.title()} movidos para {filial_correta} "
                      f"(o resto da manutenção não mudou)")

    return df


def aplicar_excecoes_placa(df, coluna_filial="FILIAL", coluna_placa="Placa"):
    """Compatibilidade: delega todas as exceções ao ponto central."""
    return aplicar_excecoes_manutencao(
        df,
        coluna_filial=coluna_filial,
        coluna_placa=coluna_placa,
    )


def gerar_resumos_manutencao(df_filial, nome_filial, caminho_saida):
    """
    Gera arquivo Excel com naturezas LADO A LADO
    com 2 COLUNAS VAZIAS entre cada natureza
    """

    # Obter naturezas únicas e ordenar
    naturezas = sorted(df_filial["Natureza_Correta"].fillna("(vazio)").unique())

    # Criar resumos para cada natureza
    resumos_dict = {}
    max_linhas = 0

    for natureza in naturezas:
        # Filtrar dados dessa natureza
        if natureza == "(vazio)":
            df_natureza = df_filial[df_filial["Natureza_Correta"].isna()].copy()
        else:
            df_natureza = df_filial[df_filial["Natureza_Correta"] == natureza].copy()

        if len(df_natureza) > 0:
            # Agrupar por placa
            resumo = (
                df_natureza.groupby("Placa").agg({"ValorTotal": "sum"}).reset_index()
            )

            resumo.columns = [natureza, "Valor"]

            # Adicionar total
            total = pd.DataFrame(
                [[" Total Geral", resumo["Valor"].sum()]], columns=[natureza, "Valor"]
            )
            resumo = pd.concat([resumo, total], ignore_index=True)

            resumos_dict[natureza] = resumo
            max_linhas = max(max_linhas, len(resumo))

    # Criar DataFrame consolidado lado a lado
    df_consolidado = pd.DataFrame()

    for idx, (natureza, resumo) in enumerate(resumos_dict.items()):
        # Adicionar linhas vazias se o resumo for menor que max_linhas
        while len(resumo) < max_linhas:
            resumo = pd.concat(
                [resumo, pd.DataFrame([[" ", " "]], columns=[natureza, "Valor"])],
                ignore_index=True,
            )

        # Concatenar horizontalmente
        if df_consolidado.empty:
            df_consolidado = resumo
        else:
            df_consolidado = pd.concat([df_consolidado, resumo], axis=1)

        # Adicionar 2 COLUNAS VAZIAS de separação (exceto depois da última natureza)
        if idx < len(resumos_dict) - 1:
            coluna_vazia1 = pd.DataFrame({f"_sep1_{idx}": [" "] * max_linhas})
            coluna_vazia2 = pd.DataFrame({f"_sep2_{idx}": [" "] * max_linhas})
            df_consolidado = pd.concat(
                [df_consolidado, coluna_vazia1, coluna_vazia2], axis=1
            )

    # Salvar Excel
    with pd.ExcelWriter(caminho_saida, engine="openpyxl") as writer:
        # Aba 1: Dados Brutos
        df_filial.to_excel(writer, sheet_name="Dados Brutos", index=False)

        # Aba 2: Resumo Consolidado
        df_consolidado.to_excel(writer, sheet_name="Resumo por Natureza", index=False)

    # Aplicar formatação
    wb = load_workbook(caminho_saida)
    ws = wb["Resumo por Natureza"]

    # Cores da empresa (Azul, Vermelho, Amarelo)
    cores_empresa = [
        {
            "fill": PatternFill(
                start_color="0070C0", end_color="0070C0", fill_type="solid"
            ),
            "font_color": "FFFFFF",
        },  # Azul (fonte branca)
        {
            "fill": PatternFill(
                start_color="FF0000", end_color="FF0000", fill_type="solid"
            ),
            "font_color": "FFFFFF",
        },  # Vermelho (fonte branca)
        {
            "fill": PatternFill(
                start_color="FFFF00", end_color="FFFF00", fill_type="solid"
            ),
            "font_color": "000000",
        },  # Amarelo (fonte preta)
    ]

    cor_cinza = PatternFill(start_color="D3D3D3", end_color="D3D3D3", fill_type="solid")
    fonte_negrito = Font(bold=True)
    alinhamento_centro = Alignment(horizontal="center", vertical="center")

    # Formatar cabeçalhos com cores da empresa (rotacionando)
    num_naturezas = len(resumos_dict)

    for i in range(num_naturezas):
        # Calcular índices das colunas (1-based)
        col_start = 1 + i * 4
        col_end = col_start + 1

        # Escolher cor (rotacionar)
        estilo_atual = cores_empresa[i % len(cores_empresa)]
        fill_atual = estilo_atual["fill"]
        font_atual = Font(bold=True, color=estilo_atual["font_color"])

        # Aplicar cor no cabeçalho (linha 1)
        if col_start <= ws.max_column:
            ws.cell(1, col_start).fill = fill_atual
            ws.cell(1, col_start).font = font_atual
            ws.cell(1, col_start).alignment = alinhamento_centro

        if col_end <= ws.max_column:
            ws.cell(1, col_end).fill = fill_atual
            ws.cell(1, col_end).font = font_atual
            ws.cell(1, col_end).alignment = alinhamento_centro

    # Última linha de cada seção (Total Geral) - cinza
    for row in range(2, ws.max_row + 1):
        for col in range(1, ws.max_column + 1):
            col_name = ws.cell(1, col).value
            if col_name and "_sep" in str(col_name):
                continue

            if (
                ws.cell(row, col).value
                and str(ws.cell(row, col).value).strip() == "Total Geral"
            ):
                # Formatar essa linha como total (placa + valor)
                ws.cell(row, col).fill = cor_cinza
                ws.cell(row, col).font = fonte_negrito
                if col + 1 <= ws.max_column:
                    ws.cell(row, col + 1).fill = cor_cinza
                    ws.cell(row, col + 1).font = fonte_negrito

    # Formatar valores monetários
    for row in range(2, ws.max_row + 1):
        for col in range(1, ws.max_column + 1):
            col_name = ws.cell(1, col).value
            if col_name and "_sep" in str(col_name):
                continue
            if col_name and col_name == "Valor":
                if ws.cell(row, col).value and ws.cell(row, col).value != " ":
                    try:
                        ws.cell(row, col).number_format = "R$ #,##0.00"
                    except:
                        pass

    # Ajustar largura das colunas
    for col in range(1, ws.max_column + 1):
        col_letter = (
            chr(64 + col) if col <= 26 else chr(64 + (col // 26)) + chr(64 + (col % 26))
        )
        col_name = ws.cell(1, col).value

        if col_name and "_sep" in str(col_name):
            # Coluna de separação - estreita
            ws.column_dimensions[col_letter].width = 2
        elif col_name and col_name == "Valor":
            # Coluna de valor
            ws.column_dimensions[col_letter].width = 18
        else:
            # Coluna de placa/natureza
            ws.column_dimensions[col_letter].width = 35

    # Limpar textos dos cabeçalhos de separação (deixar em branco)
    for col in range(1, ws.max_column + 1):
        col_name = ws.cell(1, col).value
        if col_name and "_sep" in str(col_name):
            ws.cell(1, col).value = ""

    wb.save(caminho_saida)
    return True


from src import config

# ==================== CONFIGURAÇÕES ====================
print("=" * 80)
print(f"GERADOR DE RESUMOS DE MANUTENÇÃO - {config.MES}/{config.ANO}")
print("=" * 80)

arquivo_excel = config.ARQUIVO_ENTRADA_MANUTENCAO
nome_coluna_filial = "FILIAL"
prefixo_saida = "Manutencao - "

print(f"\n📁 Arquivo de entrada: {os.path.basename(arquivo_excel)}")
print(f"📁 Pasta de destino: {os.path.join(config.DIRETORIO_BASE_SAIDA, config.PASTA_PERIODO)}")

# ==================== PROCESSAMENTO ====================

if not os.path.exists(arquivo_excel):
    print(f"\n❌ ERRO: O arquivo '{arquivo_excel}' não foi encontrado.")
    print("Verifique se o nome do arquivo está correto no config.py")
else:
    try:
        print(f"\n🔄 Lendo o arquivo '{os.path.basename(arquivo_excel)}'...")
        df = pd.read_excel(arquivo_excel)
        colunas_entrada = list(df.columns)
        print("✅ Leitura concluída com sucesso.")

        df = tratar_dados(df)

        # Normalizar filiais (consolidar CWB ECT e BASE)
        if nome_coluna_filial in df.columns:
            df[nome_coluna_filial] = df[nome_coluna_filial].apply(normalizar_filial)
            print("🔄 Filiais normalizadas (CWB ECT → CWB BASE)")

        # Consolidar nomes antigos de São Paulo na nova BASE
        df = normalizar_sao_paulo_base(df, nome_coluna_filial)

        # Aplicar exceções forçadas de placas
        df = alinhar_filial_ao_veiculo(df, nome_coluna_filial)
        relatar_fora_do_fkm(df, nome_coluna_filial)
        df = aplicar_excecoes_placa(df, nome_coluna_filial, "Placa")

        if nome_coluna_filial not in df.columns:
            print(f"\n❌ ERRO: A coluna '{nome_coluna_filial}' não foi encontrada.")
        else:
            filiais_unicas = df[nome_coluna_filial].dropna().unique()

            if len(filiais_unicas) == 0:
                print("\n⚠️ AVISO: Nenhuma filial encontrada.")
            else:
                print(f"\n✅ {len(filiais_unicas)} filiais únicas encontradas")
                print("\n" + "=" * 80)
                print("GERANDO ARQUIVOS POR FILIAL")
                print("=" * 80)

                for idx, filial in enumerate(filiais_unicas, 1):
                    df_filial = df[df[nome_coluna_filial] == filial].copy()
                    df_filial_saida = selecionar_colunas_de_saida(
                        df_filial, colunas_entrada
                    )

                    # Criar pasta da filial
                    pasta_filial = config.obter_caminho_saida_filial(filial)
                    os.makedirs(pasta_filial, exist_ok=True)

                    nome_filial_limpo = "".join(
                        c for c in str(filial) if c.isalnum() or c in (" ", "_")
                    ).rstrip()
                    nome_arquivo_saida = f"{prefixo_saida}{nome_filial_limpo}.xlsx"
                    caminho_completo_saida = os.path.join(
                        pasta_filial, nome_arquivo_saida
                    )

                    print(f"\n[{idx}/{len(filiais_unicas)}] 📊 {filial}")
                    print(f"      Registros: {len(df_filial)}")
                    print(f"      Pasta: {filial}/")
                    print(f"      Gerando: {nome_arquivo_saida}")

                    if os.path.exists(caminho_completo_saida):
                        try:
                            os.remove(caminho_completo_saida)
                            print(f"      🗑️  Arquivo antigo removido")
                        except Exception as e:
                            print(f"      ⚠️  Não foi possível remover: {e}")
                            continue

                    gerar_resumos_manutencao(
                        df_filial_saida, filial, caminho_completo_saida
                    )
                    print(f"      ✅ Concluído!")

                print("\n" + "=" * 80)
                print("SALVANDO ARQUIVO GERAL")
                print("=" * 80)

                # Nome dinâmico: MMAA MANUTENÇÃO...
                mes_num = config.obter_numero_mes()
                ano_short = config.ANO[-2:]
                nome_arquivo_geral = (
                    f"{mes_num}{ano_short} MANUTENÇÃO GRITSCH TRANSPORTES GERAL.xlsx"
                )
                pasta_periodo = os.path.join(config.DIRETORIO_BASE_SAIDA, config.PASTA_PERIODO)
                os.makedirs(pasta_periodo, exist_ok=True)
                caminho_completo_geral = os.path.join(
                    pasta_periodo, nome_arquivo_geral
                )

                print(f"\n🔄 Salvando arquivo geral...")
                selecionar_colunas_de_saida(df, colunas_entrada).to_excel(
                    caminho_completo_geral,
                    index=False,
                    engine="openpyxl",
                )
                print(f"✅ Arquivo geral salvo!")

                print("\n" + "=" * 80)
                print("🎉 PROCESSO CONCLUÍDO COM SUCESSO!")
                print("=" * 80)
                print(f"\n📁 Arquivos salvos em: {pasta_periodo}")
                print(f"\n✨ Estrutura:")
                print(f"   📂 {config.PASTA_PERIODO}/")
                for filial in sorted(filiais_unicas):
                    nome_limpo = "".join(
                        c for c in str(filial) if c.isalnum() or c in (" ", "_", "-")
                    ).strip()
                    print(f"      📂 {nome_limpo}/")
                    print(f"         📋 Manutencao - *.xlsx")

    except Exception as e:
        print(f"\n❌ Erro: {e}")
        import traceback

        traceback.print_exc()
