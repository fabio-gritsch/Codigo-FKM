"""Dados e PDF de manutenção do fechamento, com ações da Torre de Controle."""

from __future__ import annotations

import io
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from statistics import median

from openpyxl import load_workbook
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Flowable

from src import config
from src.filial_mapping import canonizar_filial_excecao
from tools.validar_retorno_fkms import MAPA_FILIAIS_NOME_PASTA
from tools.filial_fkm import identificar_filial_fkm


MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho",
         "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro")
URL_ACOES = os.environ.get("TORRE_URL", "http://192.168.0.16").rstrip("/") + "/api/acoes/painel"


def periodos_disponiveis():
    base = Path(config.DIRETORIO_BASE_SAIDA)
    periodos = []
    for ano in range(2024, datetime.now().year + 2):
        for mes, nome in enumerate(MESES, 1):
            pasta = base / f"{nome} {ano}"
            historico = Path(config.PROJECT_ROOT) / "dados" / "historico" / f"{nome} {ano}"
            if (any(pasta.glob("*/Manutencao*.xlsx")) or
                any(historico.glob("*/Manutencao*.xlsx")) or
                any(historico.rglob("*.xls"))):
                periodos.append({"chave": f"{ano}-{mes:02d}", "nome": f"{nome}/{ano}"})
    return sorted(periodos, key=lambda item: item["chave"], reverse=True)


def _periodo(chave):
    if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", chave or ""):
        raise ValueError("Competência inválida.")
    ano, mes = map(int, chave.split("-"))
    pasta = Path(config.DIRETORIO_BASE_SAIDA) / f"{MESES[mes - 1]} {ano}"
    return ano, mes, pasta


def _valor(valor):
    try:
        numero = float(valor or 0)
        return numero if math.isfinite(numero) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _manutencoes(chave):
    ano, mes, pasta = _periodo(chave)
    arquivos = sorted(pasta.glob("*/Manutencao*.xlsx"))
    if not arquivos:
        arquivos = sorted((Path(config.PROJECT_ROOT) / "dados" / "historico" /
                           f"{MESES[mes - 1]} {ano}").glob("*/Manutencao*.xlsx"))
    if not arquivos:
        historico = Path(config.PROJECT_ROOT) / "dados" / "historico" / f"{MESES[mes - 1]} {ano}"
        arquivos_xls = sorted(historico.rglob("*.xls"))
        if not arquivos_xls:
            raise FileNotFoundError(f"Não há planilhas de manutenção para {chave}.")
        registros = []
        nome_aba = f"fkm {mes:02d}{ano % 100:02d}"
        for arquivo in arquivos_xls:
            with pd.ExcelFile(arquivo) as livro:
                aba = next((nome for nome in livro.sheet_names if nome.casefold().strip() == nome_aba), None)
                if not aba:
                    continue
                dados = pd.read_excel(livro, sheet_name=aba, header=None)
            nome_filial = str(dados.iat[1, 5]).strip() if dados.shape[0] > 1 and dados.shape[1] > 5 else ""
            filial_oficial = (canonizar_filial_excecao(MAPA_FILIAIS_NOME_PASTA.get(nome_filial))
                              or identificar_filial_fkm(arquivo.name))
            if not filial_oficial:
                raise ValueError(f"Filial não identificada no FKM arquivado: {arquivo.name} ({nome_filial}).")
            for linha in dados.itertuples(index=False, name=None):
                if len(linha) < 20:
                    continue
                placa = re.sub(r"[^A-Z0-9]", "", str(linha[2]).upper())
                if len(placa) != 7:
                    continue
                valor = sum(_valor(linha[i]) for i in (17, 18, 19))
                if valor > 0:
                    registros.append({"filial": filial_oficial.removeprefix("GRITSCH - "), "placa": placa,
                                      "valor": valor, "origem": "FKM arquivado"})
        if not registros:
            raise FileNotFoundError(f"Os FKMs arquivados de {chave} não contêm manutenção legível.")
        return registros
    lancamentos = []
    for arquivo in arquivos:
        livro = load_workbook(arquivo, read_only=True, data_only=True)
        try:
            aba = livro["Dados Brutos"]
            for linha in aba.iter_rows(min_row=2, values_only=True):
                if len(linha) <= 18 or not linha[7]:
                    continue
                placa = re.sub(r"[^A-Z0-9]", "", str(linha[7]).upper())
                if len(placa) != 7:
                    continue
                valor = _valor(linha[18])
                if valor <= 0:
                    continue
                filial = canonizar_filial_excecao(arquivo.parent.name) or arquivo.parent.name
                lancamentos.append({"filial": filial.removeprefix("GRITSCH - "),
                                    "placa": placa, "valor": valor, "origem": "Dados Brutos"})
        finally:
            livro.close()
    return lancamentos


def _acoes(chave):
    """Lê as ações da competência pela API usada na página /reducao."""
    token = os.environ.get("TORRE_API_TOKEN", "").strip()
    if not token:
        return [], "Consulta da Torre indisponível: configure TORRE_API_TOKEN no .env.", False
    consulta = urllib.parse.urlencode({"de": chave, "ate": chave})
    requisicao = urllib.request.Request(
        f"{URL_ACOES}?{consulta}", headers={"X-API-Token": token, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(requisicao, timeout=20) as resposta:
            dados = json.load(resposta)
    except urllib.error.HTTPError as erro:
        if erro.code in (401, 403):
            return [], "Consulta da Torre indisponível: token de integração inválido ou sem acesso a ações.", False
        return [], f"Consulta da Torre indisponível: API respondeu HTTP {erro.code}.", False
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as erro:
        return [], f"Consulta da Torre indisponível: {type(erro).__name__}.", False

    if not isinstance(dados, dict) or not isinstance(dados.get("itens"), list):
        return [], "Consulta da Torre indisponível: formato de resposta inesperado.", False
    acoes = []
    for item in dados["itens"]:
        if not isinstance(item, dict):
            continue
        competencia = str(item.get("competencia") or item.get("data_ocorrido") or "")
        if competencia and not competencia.startswith(chave):
            continue
        original, final = item.get("orcamento_original"), item.get("orcamento_final")
        if original is None or final is None:
            continue
        original, final = _valor(original), _valor(final)
        if original <= 0 or final < 0 or final > original:
            continue
        tipo = str(item.get("acao") or "Sem classificação")
        descricao = str(item.get("descricao") or "")
        texto = f"{tipo} {descricao}".casefold()
        adiada = any(termo in texto for termo in (
            "não autorizado", "nao autorizado", "adiado", "adiada", "venda de veículo",
            "venda de veiculo", "substituição de veículo", "substituicao de veiculo",
            "diagnóstico / teste", "diagnostico / teste",
        ))
        acoes.append({
            "placa": str(item.get("placa") or "—"),
            "filial": str(item.get("filial") or "—"),
            "servico": str(item.get("pecas_servico") or "—"),
            "tipo": tipo,
            "descricao": descricao,
            "original": original,
            "final": final,
            "diferenca": round(original - final, 2),
            "categoria": "Evitado/adiado" if adiada else "Redução de orçamento",
        })
    return acoes, None if acoes else f"Nenhuma ação com orçamento original e final em {chave}.", True


def montar_relatorio(chave):
    ano, mes, _ = _periodo(chave)
    lancamentos = _manutencoes(chave)
    origem = lancamentos[0]["origem"]
    acoes, aviso_acoes, acoes_disponiveis = _acoes(chave)
    total = sum(item["valor"] for item in lancamentos)
    por_filial, por_placa = defaultdict(float), defaultdict(float)
    for item in lancamentos:
        por_filial[item["filial"]] += item["valor"]
        por_placa[(item["filial"], item["placa"])] += item["valor"]
    chave_anterior = f"{ano - 1}-12" if mes == 1 else f"{ano}-{mes - 1:02d}"
    try:
        anteriores = _manutencoes(chave_anterior)
        origem_anterior = anteriores[0]["origem"]
        total_anterior = sum(item["valor"] for item in anteriores)
        variacao = (total / total_anterior - 1) * 100 if total_anterior else None
        anterior_filial = defaultdict(float)
        for item in anteriores:
            anterior_filial[item["filial"]] += item["valor"]
        aumentos_filiais = [
            {"filial": nome, "atual": round(por_filial.get(nome, 0), 2),
             "anterior": round(anterior_filial.get(nome, 0), 2),
             "diferenca": round(por_filial.get(nome, 0) - anterior_filial.get(nome, 0), 2)}
            for nome in set(por_filial) | set(anterior_filial)
        ]
        aumentos_filiais.sort(key=lambda item: item["diferenca"], reverse=True)
    except FileNotFoundError:
        total_anterior, variacao = None, None
        origem_anterior = None
        aumentos_filiais = []
    reducoes = [item for item in acoes if item["categoria"] == "Redução de orçamento"]
    adiadas = [item for item in acoes if item["categoria"] == "Evitado/adiado"]
    return {
        "periodo": chave, "nome_periodo": f"{MESES[mes - 1]}/{ano}",
        "fonte_manutencao": ("Dados Brutos das planilhas de manutenção das filiais" if origem == "Dados Brutos"
                             else "FKMs devolvidos e arquivados, manutenção consolidada por placa"),
        "unidade_media": "lançamento" if origem == "Dados Brutos" else "registro de placa",
        "fonte_acoes": URL_ACOES, "aviso_acoes": aviso_acoes,
        "acoes_disponiveis": acoes_disponiveis,
        "total": round(total, 2), "lancamentos": len(lancamentos),
        "placas": len({item["placa"] for item in lancamentos}),
        "preco_medio": round(total / len(lancamentos), 2) if lancamentos else 0,
        "preco_mediano": round(median(item["valor"] for item in lancamentos), 2) if lancamentos else 0,
        "total_anterior": round(total_anterior, 2) if total_anterior is not None else None,
        "variacao_pct": round(variacao, 1) if variacao is not None else None,
        "periodo_anterior": chave_anterior,
        "comparacao_alerta": ("A comparação usa fontes diferentes: mês atual em Dados Brutos e "
                              "mês anterior em FKMs devolvidos. A variação é indicativa."
                              if origem_anterior and origem_anterior != origem else None),
        "aumentos_filiais": aumentos_filiais,
        "reducoes": round(sum(item["diferenca"] for item in reducoes), 2),
        "evitado_adiado": round(sum(item["diferenca"] for item in adiadas), 2),
        "acoes_count": len(acoes), "reducoes_count": len(reducoes),
        "filiais": [{"nome": nome, "valor": round(valor, 2)} for nome, valor in
                    sorted(por_filial.items(), key=lambda x: x[1], reverse=True)],
        "placas_top": [{"filial": filial, "placa": placa, "valor": round(valor, 2)}
                       for (filial, placa), valor in sorted(por_placa.items(), key=lambda x: x[1], reverse=True)[:15]],
        "acoes": sorted(acoes, key=lambda item: item["diferenca"], reverse=True),
        "observacao": "Diferenças entre orçamentos são estimativas registradas pela equipe. "
                      "Não foram conciliadas com os pagamentos; não devem ser subtraídas do custo realizado. "
                      "Ações adiadas ou não autorizadas aparecem separadamente.",
    }


def gerar_pdf(dados):
    def moeda(valor):
        return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    vinho, verde = colors.HexColor("#8f2038"), colors.HexColor("#1f7a55")
    cinza, claro = colors.HexColor("#72767e"), colors.HexColor("#eee9e8")
    largura = A4[0] - 76

    class Destaque(Flowable):
        def __init__(self, rotulo, valor, detalhe, cor=vinho):
            Flowable.__init__(self)
            self.width, self.height = largura, 94
            self.rotulo, self.valor, self.detalhe, self.cor = rotulo, valor, detalhe, cor

        def draw(self):
            c = self.canv
            c.setFillColor(self.cor)
            c.roundRect(0, 0, self.width, self.height, 12, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 10)
            c.drawString(20, 68, self.rotulo.upper())
            c.setFont("Helvetica-Bold", 26)
            c.drawString(20, 34, self.valor)
            c.setFont("Helvetica", 9)
            c.drawString(20, 15, self.detalhe[:95])

    class Barras(Flowable):
        def __init__(self, itens, titulo, maximo=None, cor=vinho):
            Flowable.__init__(self)
            self.itens, self.titulo = itens, titulo
            self.width, self.height = largura, 25 + 32 * len(itens)
            self.maximo = maximo or max((v for _, v in itens), default=1) or 1
            self.cor = cor

        def draw(self):
            c = self.canv
            c.setFillColor(self.cor)
            c.setFont("Helvetica-Bold", 12)
            c.drawString(0, self.height - 13, self.titulo)
            for i, (nome, valor) in enumerate(self.itens):
                y = self.height - 36 - i * 32
                c.setFillColor(colors.HexColor("#34373b"))
                c.setFont("Helvetica-Bold", 9)
                c.drawString(0, y + 8, nome[:28])
                c.drawRightString(self.width, y + 8, moeda(valor))
                c.setFillColor(claro)
                c.roundRect(0, y - 5, self.width, 7, 3, fill=1, stroke=0)
                c.setFillColor(self.cor if i == 0 else
                               (colors.HexColor("#69ae8d") if self.cor == verde else colors.HexColor("#c85569")))
                c.roundRect(0, y - 5, max(3, self.width * valor / self.maximo), 7, 3, fill=1, stroke=0)

    memoria = io.BytesIO()
    doc = SimpleDocTemplate(memoria, pagesize=A4, rightMargin=38, leftMargin=38,
                            topMargin=42, bottomMargin=42)
    estilos = getSampleStyleSheet()
    estilos.add(ParagraphStyle(name="TituloFKM", parent=estilos["Title"], fontSize=21,
                                leading=25, textColor=vinho, spaceAfter=8, alignment=0))
    estilos.add(ParagraphStyle(name="TextoFKM", parent=estilos["BodyText"], fontSize=9,
                                leading=13, spaceAfter=8))
    estilos.add(ParagraphStyle(name="PequenoFKM", parent=estilos["BodyText"], fontSize=7.5,
                                leading=10, spaceAfter=6))
    def p(texto, estilo="TextoFKM"):
        return Paragraph(escape(str(texto)), estilos[estilo])

    historia = [p("MANUTENÇÃO | VISÃO EXECUTIVA", "PequenoFKM"),
                p(f"O que aconteceu em {dados['nome_periodo']}?", "TituloFKM"),
                Destaque("Custo realizado", moeda(dados["total"]),
                         f"{dados['lancamentos']} {dados['unidade_media']}s · {dados['placas']} placas"),
                Spacer(1, 18)]
    if dados["total_anterior"] is not None:
        queda = dados["total"] < dados["total_anterior"]
        percentual = (f"{dados['variacao_pct']:+.1f}%" if dados["variacao_pct"] is not None
                      else "sem base percentual")
        historia += [Barras([(dados["periodo_anterior"], dados["total_anterior"]),
                             (dados["periodo"], dados["total"])],
                            f"Variação mensal: {percentual}", cor=verde if queda else vinho), Spacer(1, 12)]
        if dados["comparacao_alerta"]:
            historia.append(p(dados["comparacao_alerta"], "PequenoFKM"))
        destaques = (sorted((x for x in dados["aumentos_filiais"] if x["diferenca"] < 0),
                            key=lambda x: x["diferenca"]) if queda else
                     [x for x in dados["aumentos_filiais"] if x["diferenca"] > 0])
        if destaques:
            valores = [(x["filial"][:25], abs(x["diferenca"])) for x in destaques[:3]]
            titulo = ("Filiais que mais contribuíram para a redução" if queda else
                      "Filiais que mais contribuíram para o aumento")
            historia += [Barras(valores, titulo, cor=verde if queda else vinho), Spacer(1, 12)]
    else:
        historia.append(p("Não há dados do mês anterior para calcular a variação."))
    historia += [p(f"Preço médio por {dados['unidade_media']}: {moeda(dados['preco_medio'])}. "
                   f"Mediana: {moeda(dados['preco_mediano'])}. A mediana ajuda a separar o custo típico "
                   "dos reparos de maior valor."), Spacer(1, 7),
                 Barras([(x["nome"][:25], x["valor"]) for x in dados["filiais"][:6]],
                        "Onde o gasto se concentrou"), Spacer(1, 14),
                 p(f"Fonte do custo: {dados['fonte_manutencao']}.", "PequenoFKM"), PageBreak(),
                 p("AÇÕES | CONTROLE DE PREÇO", "PequenoFKM"),
                 p("O que fizemos para reduzir?", "TituloFKM"),
                 Destaque("Redução de orçamentos",
                          moeda(dados["reducoes"]) if dados["acoes_disponiveis"] else "Sem dados",
                          (f"{dados['reducoes_count']} ações com orçamento original e final"
                           if dados["acoes_disponiveis"] else "Consulta à Torre indisponível")),
                 Spacer(1, 17)]
    reducoes = [x for x in dados["acoes"] if x["categoria"] == "Redução de orçamento"]
    original = sum(x["original"] for x in reducoes)
    if original:
        historia += [Barras([("Antes das ações", original), ("Após as ações", original - dados["reducoes"])],
                            "Orçamentos acompanhados"), Spacer(1, 12)]
    if dados["acoes_disponiveis"]:
        historia.append(p(f"Valor evitado ou adiado: {moeda(dados['evitado_adiado'])}. "
                           "É mostrado separadamente da redução de orçamento."))
    historia.append(p("Casos que ilustram as ações", "Heading2"))
    for acao in reducoes[:4]:
        historia.append(p(f"{acao['placa']} · {acao['filial']} — {acao['tipo']}: {acao['servico']}. "
                          f"Orçamento de {moeda(acao['original'])} para {moeda(acao['final'])}; "
                          f"diferença de {moeda(acao['diferenca'])}. {acao['descricao']}"))
    historia += [Spacer(1, 10), p(dados["observacao"], "PequenoFKM")]
    if dados["aviso_acoes"]:
        historia.append(p(dados["aviso_acoes"]))
    if dados["acoes"]:
        historia += [PageBreak(), p("REGISTRO DAS AÇÕES", "PequenoFKM"),
                     p(f"{dados['acoes_count']} ações em {dados['nome_periodo']}", "TituloFKM")]
        linhas = [[p(v, "PequenoFKM") for v in ("Placa / filial", "Ação e serviço", "Original", "Final", "Diferença")]]
        linhas += [[p(v, "PequenoFKM") for v in (f"{x['placa']} / {x['filial']}",
                   f"{x['tipo']}: {x['servico']}. {x['descricao']}", moeda(x["original"]),
                   moeda(x["final"]), moeda(x["diferenca"]))] for x in dados["acoes"]]
        t = Table(linhas, colWidths=[86, 188, 70, 70, 67], repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f4e8eb")),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#faf8f8")]),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        historia.append(t)
    historia += [Spacer(1, 12), p(f"Fontes: {dados['fonte_manutencao']}; "
                                  f"{dados['fonte_acoes']}, competência {dados['periodo']}.", "PequenoFKM")]
    def rodape(canvas, documento):
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(cinza)
        canvas.drawString(38, 25, f"FKM | Manutenção | {dados['nome_periodo']}")
        canvas.drawRightString(A4[0] - 38, 25, str(documento.page))
    doc.build(historia, onFirstPage=rodape, onLaterPages=rodape)
    return memoria.getvalue()
