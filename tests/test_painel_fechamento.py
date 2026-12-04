import math

from tools import painel_fechamento as painel
from tools.validar_retorno_fkms import resumir_pendencias


def _valores_vazios():
    return {
        "placas_faltantes": [],
        "placas_extras": [],
        "combustivel": [],
        "manutencao": [],
        "hodometro": [],
        "manut_por_fora": [],
        "outros": [],
    }


def test_resumir_pendencias_calcula_valores_e_placa_faltante():
    valores = _valores_vazios()
    valores["combustivel"] = [
        {
            "placa": "ABC1D23",
            "tipo": "Valor Combustível",
            "valor_fkm": 80.0,
            "valor_oficial": 100.0,
        }
    ]
    valores["manutencao"] = [
        {
            "placa": "ABC1D23",
            "valor_fkm": 70.0,
            "valor_oficial": 50.0,
            "detalhe_oficial": "MANUTENÇÃO DE VEÍCULOS: R$ 50,00",
        }
    ]
    valores["placas_faltantes"] = [
        {
            "placa": "XYZ9Z99",
            "modelo": "UTILITÁRIO",
            "litros": 10.0,
            "valor_comb": 60.0,
            "arla": 5.0,
            "manutencao": 35.0,
        }
    ]

    resumo = resumir_pendencias(valores)

    assert resumo["falta_declarar"] == 120.0
    assert resumo["declarado_a_mais"] == 20.0
    assert list(resumo["divergencias_por_placa"]) == ["ABC1D23"]


def test_montar_dados_painel_combina_entregue_e_aguardando(monkeypatch):
    valores = _valores_vazios()
    coleta = {
        "resultados": [
            {
                "arquivo": "FKM BLN.xls",
                "caminho": "FKM BLN.xls",
                "modificado_em": 1_700_000_000.0,
                "filial": "Gritsch Blumenau",
                "status": "APROVADO",
                "erros": [],
                "avisos": [],
                "valores_corretos": valores,
            }
        ],
        "esperadas": {"GRITSCH - BLN", "GRITSCH - BSB"},
        "recebidas": {"GRITSCH - BLN"},
        "faltantes": {"GRITSCH - BSB"},
        "arquivos": ["FKM BLN.xls"],
    }
    monkeypatch.setattr(
        painel.auditoria, "coletar_resultados_auditoria", lambda *args, **kwargs: coleta
    )
    monkeypatch.setattr(
        painel.auditoria, "resumo_compra_direta_do_mes", lambda: []
    )

    dados = painel.montar_dados_painel()

    assert dados["resumo"]["esperadas"] == 2
    assert dados["resumo"]["entregues"] == 1
    assert dados["resumo"]["aprovadas"] == 1
    assert dados["resumo"]["aguardando"] == 1
    assert {item["status"] for item in dados["filiais"]} == {
        "APROVADO",
        "AGUARDANDO",
    }
    assert not math.isnan(dados["resumo"]["falta_declarar"])


def test_esperadas_usam_codigos_oficiais_e_excluem_retornos_especiais(tmp_path, monkeypatch):
    for nome in (
        "GRITSCH - CWB BASE", "GRITSCH - CWB DIR", "GRITSCH - SAO BASE",
        "GRITSCH - CGR", "GRITSCH - BERTUZO", "GRITSCH - MATRIZ",
        "GRITSCH - PET", "GRITSCH - NAL", "GRITSCH - RIA",
    ):
        (tmp_path / nome).mkdir()
    monkeypatch.setattr(painel.auditoria, "_pasta_oficial_mes", lambda: str(tmp_path))

    assert painel.auditoria._filiais_esperadas() == {
        "GRITSCH - CWB (BASE)", "GRITSCH - SÃO (BASE)",
        "GRITSCH - CGR", "GRITSCH - PET", "GRITSCH - NAL", "GRITSCH - RIA",
    }


def test_acompanhamento_mostra_filiais_sem_cobranca_e_nomes_do_cadastro(tmp_path, monkeypatch):
    (tmp_path / "GRITSCH - CWB DIR").mkdir()
    monkeypatch.setattr(painel.auditoria, "_pasta_oficial_mes", lambda: str(tmp_path))
    coleta = {
        "resultados": [],
        "esperadas": {"GRITSCH - CGR", "GRITSCH - PET", "GRITSCH - NAL", "GRITSCH - RIA"},
    }
    monkeypatch.setattr(painel.auditoria, "coletar_resultados_auditoria", lambda *args: coleta)
    monkeypatch.setattr(painel.auditoria, "resumo_compra_direta_do_mes", lambda: [])
    monkeypatch.setattr(painel, "carregar_destinatarios_csv", lambda _: [
        {"filial": "GRITSCH - PET", "nome_exibicao": "Pelotas"},
        {"filial": "GRITSCH - NAL", "nome_exibicao": "Nova Alvorada"},
        {"filial": "GRITSCH - RIA", "nome_exibicao": "Santa Maria"},
        {"filial": "GRITSCH - CWB (DIR)", "nome_exibicao": "Curitiba (Diretoria)"},
    ])

    dados = painel.montar_dados_painel()
    por_filial = {item["filial"]: item for item in dados["filiais"]}

    assert dados["resumo"]["esperadas"] == 4
    assert dados["resumo"]["acompanhadas"] == 6
    assert set(dados["resumo"]["sem_retorno_exigido"]) == {"Bertuzo", "Curitiba (Diretoria)"}
    assert "GRITSCH - BERTUZO" in por_filial
    assert por_filial["GRITSCH - BERTUZO"]["origem_conjunta"] == "GRITSCH - CGR"
    assert por_filial["GRITSCH - BERTUZO"]["origem_conjunta_nome"] == "Campo Grande"
    assert por_filial["GRITSCH - CWB (DIR)"]["nome"] == "Curitiba (Diretoria)"
    assert por_filial["GRITSCH - CWB (DIR)"]["status"] == "AGUARDANDO"
    assert por_filial["GRITSCH - PET"]["nome"] == "Pelotas"
    assert por_filial["GRITSCH - NAL"]["nome"] == "Nova Alvorada"
    assert por_filial["GRITSCH - RIA"]["nome"] == "Santa Maria"


def _contato(filial="GRITSCH - BLN", responsavel="Responsável"):
    return {
        "filial": filial,
        "nome_exibicao": "Blumenau",
        "responsavel": responsavel,
        "destinatarios": ["gestor@example.com"],
        "cc": ["torre@example.com"],
    }


def test_normalizar_contato_remove_repetidos_e_prioriza_destinatario():
    contato = _contato()
    contato["destinatarios"] = ["GESTOR@example.com", "gestor@example.com"]
    contato["cc"] = ["gestor@example.com", "torre@example.com", "torre@example.com"]

    normalizado = painel.normalizar_contato(contato)

    assert normalizado["destinatarios"] == ["gestor@example.com"]
    assert normalizado["cc"] == ["torre@example.com"]


def test_salvar_e_restaurar_contatos_com_backup(tmp_path):
    arquivo = tmp_path / "emails_filiais.csv"
    backups = tmp_path / "backups"
    original = _contato()
    painel._escrever_csv_contatos(arquivo, [original])

    alterado = _contato(responsavel="Novo responsável")
    backup = painel.salvar_contatos_csv([alterado], arquivo, backups)

    assert backup is not None and backup.exists()
    assert arquivo.read_text(encoding="utf-8-sig").splitlines()[0] == (
        "Filial,Nome_Exibicao,Responsavel,Email,Cc"
    )
    assert painel.carregar_destinatarios_csv(arquivo)[0]["responsavel"] == (
        "Novo responsável"
    )

    painel.restaurar_ultimo_backup(arquivo, backups)

    assert painel.carregar_destinatarios_csv(arquivo)[0]["responsavel"] == (
        "Responsável"
    )
    assert not list(backups.glob("backup_emails_filiais_*.csv"))


def test_montar_contatos_inclui_regras_especiais(tmp_path):
    arquivo = tmp_path / "emails_filiais.csv"
    painel._escrever_csv_contatos(arquivo, [_contato()])

    dados = painel.montar_dados_contatos(arquivo, tmp_path / "backups")
    por_filial = {item["filial"]: item for item in dados["contatos"]}

    assert por_filial["GRITSCH - BERTUZO"]["entrega"] == "ANEXADA"
    assert not por_filial["GRITSCH - BERTUZO"]["editavel"]
    assert por_filial["GRITSCH - MATRIZ"]["entrega"] == "SEM_FKM"
    assert not por_filial["GRITSCH - MATRIZ"]["editavel"]
    assert por_filial["GRITSCH - CWB (DIR)"]["entrega"] == "SEM_RETORNO"
    assert por_filial["GRITSCH - CWB (DIR)"]["editavel"]


def test_montar_cobrancas_exclui_regras_especiais(monkeypatch):
    monkeypatch.setattr(
        painel,
        "obter_dados_painel",
        lambda: {
            "periodo": {"mes": "Outubro", "ano": "2026"},
            "filiais": [
                {"filial": "GRITSCH - BLN", "nome": "Blumenau", "sigla": "BLN", "status": "AGUARDANDO"},
                {"filial": "GRITSCH - BERTUZO", "nome": "Bertuzo", "sigla": "BERTUZO", "status": "AGUARDANDO"},
                {"filial": "GRITSCH - MATRIZ", "nome": "Matriz", "sigla": "MATRIZ", "status": "AGUARDANDO"},
                {"filial": "GRITSCH - CWB (DIR)", "nome": "Diretoria", "sigla": "CWB DIR", "status": "AGUARDANDO"},
            ],
        },
    )
    monkeypatch.setattr(
        painel,
        "montar_dados_contatos",
        lambda: {
            "contatos": [
                {
                    "filial": "GRITSCH - BLN",
                    "responsavel": "Gestor",
                    "destinatarios": ["gestor@example.com"],
                    "cc": [],
                }
            ]
        },
    )

    dados = painel.montar_dados_cobranca()

    assert dados["total"] == 1
    assert dados["aptas"] == 1
    assert dados["pendentes"][0]["filial"] == "GRITSCH - BLN"
    assert "GRITSCH - BERTUZO" in dados["ignoradas"]
    assert "GRITSCH - MATRIZ" in dados["ignoradas"]
    assert "GRITSCH - CWB (DIR)" in dados["ignoradas"]


def test_etapa_sensivel_exige_palavra_de_confirmacao():
    try:
        painel.iniciar_etapa("enviar_fkms", "nao")
    except ValueError as erro:
        assert "ENVIAR" in str(erro)
    else:
        raise AssertionError("A etapa de envio não exigiu confirmação explícita.")


def test_reenvio_individual_preserva_envio_geral_e_registra_filial(tmp_path, monkeypatch):
    monkeypatch.setattr(painel, "ARQUIVO_ESTADO_OPERACAO", tmp_path / "operacao.json")
    monkeypatch.setattr(painel, "JOB_ATUAL", None)
    painel.registrar_envio_externo()
    contato = {
        "filial": "GRITSCH - SÃO (BASE)",
        "nome_exibicao": "São Paulo (Base)",
        "responsavel": "Gestor",
        "destinatarios": ["gestor@exemplo.com"],
        "cc": [],
    }
    monkeypatch.setattr(painel, "carregar_destinatarios_csv", lambda: [contato])
    monkeypatch.setattr(painel, "arquivos_para_anexar", lambda _: [("arquivo.xlsx", "arquivo.xlsx")])
    chamadas = []

    class SmtpFalso:
        def quit(self):
            chamadas.append("quit")

    monkeypatch.setattr(painel, "obter_conexao_smtp", SmtpFalso)
    monkeypatch.setattr(
        painel, "enviar_email_filial",
        lambda _, filial, *args: chamadas.append(filial) or True,
    )

    assert painel.reenviar_fkm_filial("GRITSCH - SÃO (BASE)") == 1
    estado = painel._ler_estado_operacao()
    assert chamadas == ["GRITSCH - SÃO (BASE)", "quit"]
    assert estado["execucoes"]["enviar_fkms"]["status"] == "SUCESSO"
    assert estado["reenvios"][0]["filial"] == "GRITSCH - SÃO (BASE)"
    assert estado["reenvios"][0]["anexos"] == 1


def test_estado_operacao_e_isolado_por_periodo(tmp_path, monkeypatch):
    arquivo = tmp_path / "operacao.json"
    monkeypatch.setattr(painel, "ARQUIVO_ESTADO_OPERACAO", arquivo)

    painel.registrar_excecoes_revisadas()
    estado = painel._ler_estado_operacao()

    assert estado["periodo"] == painel.config.PASTA_PERIODO
    assert estado["excecoes_revisadas"] is not None


def test_envio_externo_persiste_por_competencia_e_impede_duplicidade(tmp_path, monkeypatch):
    arquivo = tmp_path / "operacao.json"
    monkeypatch.setattr(painel, "ARQUIVO_ESTADO_OPERACAO", arquivo)

    painel.registrar_envio_externo()
    estado = painel._ler_estado_operacao()

    envio = estado["execucoes"]["enviar_fkms"]
    assert envio["status"] == "SUCESSO"
    assert envio["origem"] == "EXTERNO"
    assert (tmp_path / f"operacao_{painel.config.ANO}_{painel.config.obter_numero_mes()}.json").exists()

    try:
        painel.iniciar_etapa("enviar_fkms", "ENVIAR")
    except FileExistsError as erro:
        assert "já estão marcadas como enviadas" in str(erro)
    else:
        raise AssertionError("Um segundo envio foi permitido para a mesma competência.")


def test_virada_de_mes_abre_novo_estado(tmp_path, monkeypatch):
    monkeypatch.setattr(painel, "ARQUIVO_ESTADO_OPERACAO", tmp_path / "operacao.json")
    painel.registrar_envio_externo()

    mes_atual = int(painel.config.obter_numero_mes())
    mes_seguinte = mes_atual % 12 + 1
    ano_seguinte = int(painel.config.ANO) + (mes_atual == 12)
    nome_mes = painel.NOMES_MESES[mes_seguinte - 1]
    novo_periodo = f"{nome_mes} {ano_seguinte}"
    monkeypatch.setattr(painel.config, "MES", nome_mes)
    monkeypatch.setattr(painel.config, "ANO", str(ano_seguinte))
    monkeypatch.setattr(painel.config, "PASTA_PERIODO", novo_periodo)

    novo_estado = painel._ler_estado_operacao()

    assert novo_estado["periodo"] == novo_periodo
    assert "enviar_fkms" not in novo_estado["execucoes"]


def test_executor_forca_utf8_e_saida_sem_buffer(tmp_path, monkeypatch):
    capturado = {}

    class ProcessoFalso:
        pid = 123
        stdout = ["linha de teste\n"]

        def wait(self):
            return 0

    def popen_falso(comando, **opcoes):
        capturado.update(opcoes)
        return ProcessoFalso()

    monkeypatch.setattr(painel.subprocess, "Popen", popen_falso)
    monkeypatch.setattr(painel, "ARQUIVO_ESTADO_OPERACAO", tmp_path / "operacao.json")
    monkeypatch.setattr(painel, "_registrar_execucao", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        painel,
        "JOB_ATUAL",
        {"status": "EXECUTANDO", "log": [], "pid": None},
    )

    painel._executar_job("pdf_mensal", ["python", "-m", "src.gerar_pdf_mensal"])

    assert capturado["env"]["PYTHONIOENCODING"] == "utf-8"
    assert capturado["env"]["PYTHONUTF8"] == "1"
    assert capturado["env"]["PYTHONUNBUFFERED"] == "1"
    assert capturado["encoding"] == "utf-8"
    assert painel._ler_estado_operacao()["ultimo_job"]["log"] == ["linha de teste"]


def test_status_job_recupera_execucao_concluida_sem_auditoria(tmp_path, monkeypatch):
    monkeypatch.setattr(painel, "ARQUIVO_ESTADO_OPERACAO", tmp_path / "operacao.json")
    monkeypatch.setattr(painel, "JOB_ATUAL", None)
    painel._salvar_estado_operacao({
        "periodo": painel.config.PASTA_PERIODO,
        "execucoes": {"fechamento": {
            "status": "SUCESSO",
            "finalizado_em": "2026-12-04T11:50:05-03:00",
            "detalhe": None,
            "origem": "PAINEL",
        }},
    })
    monkeypatch.setattr(
        painel, "obter_dados_painel",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("auditoria chamada")),
    )

    status = painel.montar_status_job()

    assert status["job"]["status"] == "SUCESSO"
    assert status["job"]["titulo"] == "Processar fechamento"
    assert status["job"]["log"]


def test_tolerancia_bertuzo_aprova_cgr_apenas_no_retrato_web(monkeypatch):
    monkeypatch.setattr(
        painel,
        "EXCECOES_FORCADAS",
        {"ABC1D23": "GRITSCH - BERTUZO"},
    )
    valores = _valores_vazios()
    valores["placas_extras"] = [{"placa": "ABC1D23", "localizacao": "Bertuzo"}]
    valores["manutencao"] = [
        {"placa": "ABC1D23", "valor_fkm": 100.0, "valor_oficial": 0.0}
    ]
    resultado_terminal = {
        "status": "REJEITADO",
        "erros": ["Placa ABC1D23 é de GRITSCH - BERTUZO"],
        "avisos": [],
        "valores_corretos": valores,
    }

    resultado_web = painel._aplicar_tolerancias_web(
        "GRITSCH - CGR", resultado_terminal
    )

    assert resultado_web["status"] == "APROVADO"
    assert resultado_web["erros"] == []
    assert resultado_web["valores_corretos"]["placas_extras"] == []
    assert "exclusiva do painel web" in resultado_web["avisos"][0]
    assert resultado_terminal["status"] == "REJEITADO"
    assert resultado_terminal["valores_corretos"]["placas_extras"]


def test_retorno_de_cgr_tambem_entrega_bertuzo_no_web():
    pendencias = {
        "divergencias": [],
        "placas_faltantes": [],
        "placas_extras": [],
        "outros": [],
        "falta_declarar": 0.0,
        "declarado_a_mais": 0.0,
        "fundo_fixo": [],
        "total_fundo_fixo": 0.0,
    }
    filiais = [
        {
            "filial": "GRITSCH - CGR",
            "nome": "Campo Grande",
            "status": "APROVADO",
            "entregue": True,
            "arquivo": "FKM CGR.xls",
            "modificado_em": "2026-11-09T12:00:00-03:00",
            "quantidade_arquivos": 1,
            "versoes": [{"arquivo": "FKM CGR.xls", "status": "APROVADO"}],
            "erros": [],
            "avisos": [],
            "pendencias": pendencias,
        },
        {
            "filial": "GRITSCH - BERTUZO",
            "nome": "Bertuzo",
            "status": "AGUARDANDO",
            "entregue": False,
            "arquivo": None,
            "modificado_em": None,
            "quantidade_arquivos": 0,
            "versoes": [],
            "erros": [],
            "avisos": [],
            "pendencias": pendencias.copy(),
        },
    ]

    painel._aplicar_entregas_conjuntas_web(filiais)
    bertuzo = next(item for item in filiais if item["filial"] == "GRITSCH - BERTUZO")

    assert bertuzo["entregue"] is True
    assert bertuzo["status"] == "APROVADO"
    assert bertuzo["arquivo"] == "FKM CGR.xls"
    assert bertuzo["origem_conjunta"] == "GRITSCH - CGR"
    assert "Retorno conjunto" in bertuzo["avisos"][0]


def test_email_de_correcao_leva_placas_e_valores():
    filial = {
        "nome": "Blumenau",
        "pendencias": {
            "divergencias": [
                {
                    "placa": "ABC1D23",
                    "itens": [
                        {
                            "campo": "Combustível",
                            "fkm": 80.0,
                            "oficial": 100.0,
                            "litro": False,
                        }
                    ],
                }
            ],
            "placas_faltantes": [{"placa": "DEF4G56", "modelo": "UTILITÁRIO"}],
            "placas_extras": [{"placa": "XYZ9Z99", "localizacao": "outra filial"}],
            "outros": ["Conferir hodômetro"],
        },
    }
    assunto, texto = painel._texto_cobranca_correcao(
        filial, {"responsavel": "Gestor"}
    )

    assert "Correções necessárias" in assunto
    assert "ABC1D23" in texto
    assert "informado R$ 80,00; correto R$ 100,00" in texto
    assert "INCLUIR NO FKM" in texto and "DEF4G56" in texto
    assert "RETIRAR DO FKM" in texto and "XYZ9Z99" in texto


def test_disparo_de_correcao_usa_contato_da_filial(monkeypatch):
    filial = {
        "filial": "GRITSCH - BLN",
        "nome": "Blumenau",
        "status": "REJEITADO",
        "pendencias": {
            "divergencias": [],
            "placas_faltantes": [{"placa": "ABC1D23", "modelo": "UTILITÁRIO"}],
            "placas_extras": [],
            "outros": [],
        },
    }
    enviado = {}

    class SmtpFalso:
        def send_message(self, mensagem, to_addrs):
            enviado["mensagem"] = mensagem
            enviado["destinatarios"] = to_addrs

        def quit(self):
            enviado["encerrou"] = True

    monkeypatch.setattr(
        painel, "obter_dados_painel", lambda forcar=False: {"filiais": [filial]}
    )
    monkeypatch.setattr(
        painel,
        "montar_dados_contatos",
        lambda: {
            "contatos": [
                {
                    "filial": "GRITSCH - BLN",
                    "responsavel": "Gestor",
                    "destinatarios": ["gestor@example.com"],
                    "cc": ["torre@example.com"],
                }
            ]
        },
    )
    monkeypatch.setattr(painel, "obter_conexao_smtp", lambda: SmtpFalso())
    monkeypatch.setattr(painel, "_registrar_cobranca", lambda *args: None)

    painel.enviar_cobranca_correcao("GRITSCH - BLN")

    assert enviado["destinatarios"] == ["gestor@example.com", "torre@example.com"]
    assert "Correções necessárias" in enviado["mensagem"]["Subject"]
    assert "ABC1D23" in enviado["mensagem"].get_content()
    assert enviado["encerrou"] is True


def test_arquivamento_ja_concluido_nao_pode_ser_repetido(tmp_path, monkeypatch):
    monkeypatch.setattr(painel, "RAIZ", tmp_path)
    monkeypatch.setattr(painel.config, "PASTA_PERIODO", "Outubro 2026")
    historico = tmp_path / "dados" / "historico" / "Outubro 2026"
    historico.mkdir(parents=True)
    (historico / "FKM CGR.xls").write_bytes(b"arquivado")

    try:
        painel.iniciar_etapa("arquivar", "ARQUIVAR")
    except FileExistsError as erro:
        assert "já foi arquivada" in str(erro)
    else:
        raise AssertionError("O painel permitiu arquivar novamente a mesma competência.")


def test_painel_le_retorno_do_historico_depois_de_arquivado(tmp_path, monkeypatch):
    monkeypatch.setattr(painel, "RAIZ", tmp_path)
    monkeypatch.setattr(painel.config, "PASTA_PERIODO", "Outubro 2026")
    historico = tmp_path / "dados" / "historico" / "Outubro 2026"
    historico.mkdir(parents=True)
    arquivo = historico / "FKM CGR.xls"
    arquivo.write_bytes(b"teste")
    caminho_usado = {}

    monkeypatch.setattr(painel.auditoria, "limpar_caches_auditoria", lambda: None)
    monkeypatch.setattr(
        painel.auditoria,
        "listar_arquivos_retorno",
        lambda pasta: [str(arquivo)] if "historico" in pasta else [],
    )
    monkeypatch.setattr(
        painel.auditoria,
        "coletar_resultados_auditoria",
        lambda pasta: caminho_usado.update({"pasta": pasta})
        or {
            "resultados": [],
            "esperadas": set(),
            "recebidas": set(),
            "faltantes": set(),
            "arquivos": [],
        },
    )
    monkeypatch.setattr(painel.auditoria, "resumo_compra_direta_do_mes", lambda: [])

    dados = painel.montar_dados_painel()

    assert dados["origem_dados"] == "HISTORICO"
    assert caminho_usado["pasta"] == str(historico)
