"""Dispara os e-mails de fechamento conforme dados/emails_filiais.csv."""

import csv
import os
import re
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from dotenv import load_dotenv

from src import config
from src.filial_mapping import FILIAIS_ANEXADAS_JUNTO, canonizar_filial_excecao

load_dotenv()

ARQUIVO_EMAILS_FILIAIS = os.path.join(
    config.PROJECT_ROOT, "dados", "emails_filiais.csv"
)
PADRAO_EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)


def _extrair_emails(valor):
    """Extrai e normaliza endereços, inclusive de células mal delimitadas."""
    return [email.lower() for email in PADRAO_EMAIL.findall(str(valor or ""))]


def _sem_duplicados(emails):
    return list(dict.fromkeys(emails))


def carregar_destinatarios_csv(caminho=ARQUIVO_EMAILS_FILIAIS):
    """Lê a planilha CSV local, sem depender do cadastro de e-mails do DW.

    As três primeiras colunas são Filial, Nome_Exibicao e Responsavel. Como
    alguns endereços foram digitados com vírgula em vez de ponto e vírgula, a
    leitura identifica o primeiro campo que contém e-mail; o restante também é
    aproveitado como cópia para ninguém deixar de receber o fechamento.
    """
    configuracoes = []
    with open(caminho, "r", encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.reader(arquivo)
        next(leitor, None)  # cabeçalho
        for numero_linha, linha in enumerate(leitor, start=2):
            linha = [valor.strip() for valor in linha]
            if not linha or not any(linha):
                continue
            if len(linha) < 3:
                print(f"   ⚠️ Linha {numero_linha} ignorada: dados insuficientes no CSV.")
                continue

            filial_digitada = linha[0]
            filial = canonizar_filial_excecao(filial_digitada)
            if filial is None:
                print(
                    f"   ⚠️ Linha {numero_linha} ignorada: filial inválida "
                    f"'{filial_digitada}'."
                )
                continue
            nome_exibicao = linha[1] or filial.replace("GRITSCH - ", "")

            # Localiza a primeira célula que realmente contém e-mail. Isso
            # acomoda linhas com Responsavel em branco e vírgulas indevidas.
            indice_email = next(
                (indice for indice, valor in enumerate(linha[2:], start=2)
                 if _extrair_emails(valor)),
                None,
            )
            if indice_email is None:
                print(f"   ⚠️ {filial}: sem e-mail válido no CSV. Pulando...")
                continue

            responsavel = ", ".join(linha[2:indice_email]).strip()
            destinatarios = _sem_duplicados(_extrair_emails(linha[indice_email]))
            cc = _sem_duplicados(
                email
                for valor in linha[indice_email + 1:]
                for email in _extrair_emails(valor)
            )
            # Um endereço que já está em To não deve ser repetido em Cc.
            cc = [email for email in cc if email not in destinatarios]
            if not destinatarios:
                print(f"   ⚠️ {filial}: sem destinatário principal válido. Pulando...")
                continue
            configuracoes.append(
                {
                    "filial": filial,
                    "nome_exibicao": nome_exibicao,
                    "responsavel": responsavel,
                    "destinatarios": destinatarios,
                    "cc": cc,
                }
            )
    return configuracoes


def obter_conexao_smtp():
    # O painel pode continuar aberto quando o .env muda. Releia os dados de
    # SMTP antes de cada conexao para nao herdar o host antigo do processo pai.
    load_dotenv(os.path.join(config.PROJECT_ROOT, ".env"), override=True)
    host = os.getenv("SMTP_HOST")
    port = os.getenv("SMTP_PORT", "587")
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")

    if not all([host, user, password]):
        raise EnvironmentError(
            "Configurações SMTP incompletas no arquivo .env. "
            "Garanta que SMTP_HOST, SMTP_USER e SMTP_PASSWORD estão definidos."
        )

    server = smtplib.SMTP(host, int(port))
    server.starttls()
    server.login(user, password)
    return server


def arquivos_para_anexar(filial_folder_name):
    """[(caminho, nome)] dos .xlsx da filial e das que vão junto com ela.

    Devolve None quando a pasta da própria filial não existe — é o caso de
    "não gerou nada este mês", diferente de "gerou e está vazia".
    """
    caminho_filial = config.obter_caminho_saida_filial(filial_folder_name)
    if not os.path.exists(caminho_filial):
        return None

    pastas = [filial_folder_name] + FILIAIS_ANEXADAS_JUNTO.get(filial_folder_name, [])
    arquivos = []
    for pasta in pastas:
        caminho = config.obter_caminho_saida_filial(pasta)
        if not os.path.exists(caminho):
            if pasta != filial_folder_name:
                print(f"   ⚠️ Pasta de '{pasta}' não encontrada; nada a anexar dela.")
            continue
        for nome in sorted(os.listdir(caminho)):
            if nome.endswith(".xlsx"):
                arquivos.append((os.path.join(caminho, nome), nome))
    return arquivos


def enviar_email_filial(server, filial_folder_name, nome_exibicao, responsavel, destinatarios_str, cc_str, pasta_periodo):
    # Destinatários e Cc como listas (suporta tanto vírgula quanto ponto e vírgula como separadores)
    destinatarios = []
    if destinatarios_str:
        destinatarios = [d.strip() for d in str(destinatarios_str).replace(",", ";").split(";") if d.strip()]
        
    cc = []
    if cc_str:
        cc = [c.strip() for c in str(cc_str).replace(",", ";").split(";") if c.strip()]

    # Adicionar destinatários do e-mail de envio no To / Cc
    remetente = os.getenv("SMTP_USER")

    # Criar mensagem
    msg = MIMEMultipart()
    msg['From'] = remetente
    msg['To'] = ", ".join(destinatarios)
    if cc:
        msg['Cc'] = ", ".join(cc)

    msg['Subject'] = f"Fechamento FKM - {config.MES}/{config.ANO} - {nome_exibicao}"

    # Filiais cujos arquivos vão anexados neste mesmo e-mail (ex.: Bertuzo junto
    # com Campo Grande). O gestor precisa saber que são dois FKMs a preencher.
    juntas = FILIAIS_ANEXADAS_JUNTO.get(filial_folder_name, [])
    aviso_juntas = ""
    if juntas:
        nomes = ", ".join(j.replace("GRITSCH - ", "") for j in juntas)
        aviso_juntas = (
            f"<p><strong>Atenção:</strong> este e-mail traz também os arquivos de "
            f"<strong>{nomes}</strong>, que é acompanhada por esta filial. "
            f"São conjuntos separados e cada um deve ser preenchido e devolvido "
            f"no seu próprio arquivo.</p>"
        )

    corpo = f"""
    <html>
        <body style="font-family: Arial, sans-serif; font-size: 14px; line-height: 1.5; color: #333333;">
            <p>Olá,</p>
            <p>Seguem em anexo os relatórios de fechamento mensal (FKM) referentes ao período de <strong>{config.MES}/{config.ANO}</strong> da filial <strong>{nome_exibicao}</strong>.</p>
            <p><strong>Arquivos enviados:</strong></p>
            <ul>
                <li>Resumo do combustível (TruckPag)</li>
                <li>Resumo das manutenções (BlueFleet)</li>
                <li>Inventário da frota</li>
            </ul>
            {aviso_juntas}
            <p>Lembramos que o FKM validado deve ser enviado para: <strong>torredecontrole@gritsch.com.br</strong>.</p>
            <br>
            <p style="font-size: 12px; color: #777777;">Este é um e-mail automático enviado pelo Sistema de Fechamento FKM. Por favor, não responda diretamente a este remetente.</p>
            <p style="font-size: 14px; margin-top: 20px;">Atenciosamente,<br><strong>Torre de Controle</strong><br>GRITSCH Transportes</p>
        </body>
    </html>
    """

    msg.attach(MIMEText(corpo, 'html'))

    # Arquivos da filial + das filiais que viajam junto (ver FILIAIS_ANEXADAS_JUNTO)
    arquivos = arquivos_para_anexar(filial_folder_name)
    if arquivos is None:
        print(f"   ⚠️ Pasta não encontrada para a filial '{filial_folder_name}'. Pulando...")
        return False
    if not arquivos:
        print(f"   ⚠️ Nenhum arquivo Excel encontrado na pasta de '{filial_folder_name}'. Pulando...")
        return False

    if juntas:
        print(f"   📎 Anexando também os arquivos de: {', '.join(juntas)}")

    for caminho_arq, arq in arquivos:
        with open(caminho_arq, "rb") as attachment:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(attachment.read())
            encoders.encode_base64(part)
            # Passe o nome como parametro: o email codifica acentos conforme
            # RFC 2231. Codificar a linha inteira esconde o anexo do leitor.
            part.add_header("Content-Disposition", "attachment", filename=arq)
            msg.attach(part)

    # Todos os e-mails (To + Cc) para o SMTP
    todos_destinatarios = destinatarios + cc

    server.sendmail(remetente, todos_destinatarios, msg.as_string())
    print(f"   ✅ E-mail enviado com sucesso para {destinatarios_str} (Cc: {cc_str}) - {len(arquivos)} anexos.")
    return True


def main():
    print("=" * 80)
    print(f"DISPARO AUTOMÁTICO DE E-MAILS DE FECHAMENTO - {config.MES}/{config.ANO}")
    print("=" * 80)

    try:
        print("🔌 Conectando ao servidor SMTP...")
        server = obter_conexao_smtp()
        print("✅ Conectado com sucesso ao SMTP!")
    except Exception as e:
        print(f"❌ Falha ao conectar ao SMTP: {e}")
        sys.exit(1)

    try:
        print(f"📥 Lendo destinatários em: {ARQUIVO_EMAILS_FILIAIS}")
        rows = carregar_destinatarios_csv()
        print(f"✅ {len(rows)} filiais com destinatários válidos carregadas do CSV.")
    except Exception as e:
        server.quit()
        print(f"❌ Falha ao carregar e-mails do CSV: {e}")
        sys.exit(1)

    enviados = 0
    falhas = 0

    for idx, dados in enumerate(rows, 1):
        filial_op = dados["filial"]
        nome_exib = dados["nome_exibicao"]
        email_destino = ";".join(dados["destinatarios"])
        email_cc = ";".join(dados["cc"])

        print(f"\n[{idx}] Processando {nome_exib} ({filial_op})...")

        try:
            sucesso = enviar_email_filial(
                server,
                filial_op,
                nome_exib,
                dados["responsavel"],
                email_destino,
                email_cc,
                config.PASTA_PERIODO,
            )
            if sucesso:
                enviados += 1
            else:
                falhas += 1
        except Exception as e:
            print(f"   ❌ Erro ao enviar e-mail: {e}")
            falhas += 1

    server.quit()
    print("\n" + "=" * 80)
    print(f"🎉 DISPARO DE E-MAILS CONCLUÍDO!")
    print(f"   E-mails enviados: {enviados}")
    print(f"   Falhas/Ignorados: {falhas}")
    print("=" * 80)


if __name__ == "__main__":
    main()
