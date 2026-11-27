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
