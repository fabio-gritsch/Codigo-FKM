from email import message_from_string

from src import enviar_emails
from src.enviar_emails import carregar_destinatarios_csv


def test_csv_de_emails_normaliza_filial_e_aproveita_linha_com_virgulas(tmp_path):
    arquivo = tmp_path / "emails.csv"
    arquivo.write_text(
        "Filial,Nome_Exibicao,Responsavel,Email,Cc\n"
        "GRITSCH - CWB BASE,Curitiba (Base),Anderson,"
        "curitiba@gritsch.com.br;anderson@gritsch.com.br,"
        "adilson@gritsch.com.br;torre@gritsch.com.br\n"
        "GRITSCH - CSC,Cascavel,Clovis,cascavel@gritsch.com.br,"
        "clovis@gritsch.com.br,Email jefferson@gritsch.com.br;"
        "torre@gritsch.com.br\n",
        encoding="utf-8",
    )

    configuracoes = carregar_destinatarios_csv(arquivo)

    assert configuracoes[0]["filial"] == "GRITSCH - CWB (BASE)"
    assert configuracoes[0]["destinatarios"] == [
        "curitiba@gritsch.com.br",
        "anderson@gritsch.com.br",
    ]
    assert configuracoes[0]["cc"] == [
        "adilson@gritsch.com.br",
        "torre@gritsch.com.br",
    ]
    # Mesmo com vírgulas indevidas, os três endereços continuam sendo enviados.
    assert configuracoes[1]["destinatarios"] == ["cascavel@gritsch.com.br"]
    assert configuracoes[1]["cc"] == [
        "clovis@gritsch.com.br",
        "jefferson@gritsch.com.br",
        "torre@gritsch.com.br",
    ]


def test_smtp_rele_configuracao_alterada_apos_abertura_do_painel(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "SMTP_HOST=novo.smtp.local\n"
        "SMTP_PORT=587\n"
        "SMTP_USER=usuario@exemplo.com\n"
        "SMTP_PASSWORD=senha-nova\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(enviar_emails.config, "PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("SMTP_HOST", "antigo.smtp.local")
    monkeypatch.setenv("SMTP_PORT", "25")
    monkeypatch.setenv("SMTP_USER", "antigo@exemplo.com")
    monkeypatch.setenv("SMTP_PASSWORD", "senha-antiga")
    chamadas = []

    class SmtpFalso:
        def __init__(self, host, port):
            chamadas.append((host, port))

        def starttls(self):
            chamadas.append("tls")

        def login(self, usuario, senha):
            chamadas.append((usuario, senha))

    monkeypatch.setattr(enviar_emails.smtplib, "SMTP", SmtpFalso)
    enviar_emails.obter_conexao_smtp()

    assert chamadas == [
        ("novo.smtp.local", 587),
        "tls",
        ("usuario@exemplo.com", "senha-nova"),
    ]


def test_anexo_com_acento_e_reconhecido_pelo_leitor_de_email(tmp_path, monkeypatch):
    nome = "Manutenção - SÃO BASE.xlsx"
    conteudo = b"arquivo-de-teste"
    (tmp_path / nome).write_bytes(conteudo)
    monkeypatch.setattr(
        enviar_emails.config, "obter_caminho_saida_filial", lambda _: str(tmp_path)
    )
    monkeypatch.setenv("SMTP_USER", "remetente@exemplo.com")
    mensagens = []

    class SmtpFalso:
        def sendmail(self, remetente, destinatarios, texto):
            mensagens.append(message_from_string(texto))

    assert enviar_emails.enviar_email_filial(
        SmtpFalso(), "GRITSCH - SÃO (BASE)", "São Paulo (Base)", "Gestor",
        "gestor@exemplo.com", "", "Novembro 2026"
    )
    anexos = list(mensagens[0].iter_attachments()) if hasattr(mensagens[0], "iter_attachments") else [
        parte for parte in mensagens[0].walk()
        if parte.get_content_disposition() == "attachment"
    ]
    assert len(anexos) == 1
    assert anexos[0].get_filename() == nome
    assert anexos[0].get_payload(decode=True) == conteudo
