"""
Filiais tratadas à mão — amarração de placa a filial fora do Bluefleet.

Este arquivo é de configuração. Serve para o caso em que o cadastro do Bluefleet
não representa a realidade: filial que ainda não existe lá (PET, RIA, NAL, GEL,
BERTUZO), veículo que deve sempre ser cobrado de outra filial, veículo que não
entra em FKM nenhum.

   FILIAIS_VALIDAS          -> nomes oficiais aceitos (filial nova entra aqui ANTES de ser usada)
   EXCECOES_FORCADAS        -> placa -> filial (vale para combustível, manutenção e frota)
   PLACAS_EXCLUIDAS         -> placas que não entram em FKM nenhum
   FILIAIS_SEM_FKM          -> filiais sem envio próprio nem devolução
   FILIAIS_SEM_RETORNO      -> filiais sem devolução, mesmo que recebam o envio inicial
   FILIAIS_ANEXADAS_JUNTO   -> filial cujos arquivos vão no e-mail de outra
   UNIDADES_NAO_OPERACIONAIS-> unidades do Bluefleet que não são FKM Gritsch

Para mover só um tipo de custo (combustível, pneus, lataria), use
src/excecoes_custos.py em vez de EXCECOES_FORCADAS.
"""

# =============================================================================
# CONTROLE DAS EXCEÇÕES GERAIS DE FILIAL/PLACA
#
# Enquanto esta flag for False, nenhum redirecionamento geral nem exclusão
# manual por placa participa do fechamento. Esta chave não controla exceções
# específicas de custo, que corrigem divergências conhecidas do banco e possuem
# flag própria em src/excecoes_custos.py.
# =============================================================================
APLICAR_EXCECOES_MANUAIS = True  # True = ativa, False = desativa

# Nomes oficiais: as filiais do cadastro do Bluefleet (conferido em 14/09/2026)
# mais as que só existem por exceção manual (RIA, PET). Filial nova precisa
# entrar aqui antes de ser usada numa exceção.
FILIAIS_VALIDAS = {
    "GRITSCH - BLN", "GRITSCH - BSB", "GRITSCH - CGB", "GRITSCH - CGR",
    "GRITSCH - CHA", "GRITSCH - CRI", "GRITSCH - CSC", "GRITSCH - CTB",
    "GRITSCH - CWB (BASE)", "GRITSCH - CWB (DIR)", "GRITSCH - CXJ",
    "GRITSCH - FLN", "GRITSCH - GOI", "GRITSCH - GPA", "GRITSCH - ITR",
    "GRITSCH - JOI", "GRITSCH - LDB", "GRITSCH - MATRIZ", "GRITSCH - MGA",
    "GRITSCH - PBC", "GRITSCH - PET", "GRITSCH - PGR", "GRITSCH - PMW",
    "GRITSCH - POA", "GRITSCH - RDN", "GRITSCH - RIA", "GRITSCH - RVD",
    "GRITSCH - SÃO (BASE)", "GRITSCH - SNO", "GRITSCH - SSA",
    # Filiais que ainda NÃO existem no cadastro do Bluefleet e só chegam ao
    # fechamento pelas EXCECOES_FORCADAS (como PET e RIA). Quando forem criadas
    # lá, as placas delas podem sair das exceções.
    "GRITSCH - NAL",      # Nova Alvorada
    "GRITSCH - GEL",      # Santo Ângelo
    "GRITSCH - BERTUZO",  # contrato Bertuzo
}

# Filiais que NÃO devolvem FKM: têm pasta e arquivos (para acompanhamento
# interno), mas não há gestor que receba e preencha. Sem esta lista, elas
# apareceriam em "Não recebidos" na auditoria todo mês — e um aviso que sempre
# aparece é um aviso que ninguém lê.
FILIAIS_SEM_FKM = {
    "GRITSCH - MATRIZ",
}

# A Diretoria recebe o FKM inicial, mas não precisa devolver a planilha.
# Também ficam fora da cobrança as unidades sem FKM próprio.
FILIAIS_SEM_RETORNO = FILIAIS_SEM_FKM | {"GRITSCH - CWB (DIR)"}

# Exceções forçadas para filiais específicas (centralizado)
# Placas que devem SEMPRE ir para uma filial específica, independente da lógica temporal.
# ATENÇÃO: ZERAR ESTE DICIONÁRIO A CADA NOVO FECHAMENTO MENSAL PARA EVITAR QUE REGRAS
# ANTIGAS AFETEM OS DADOS DO MÊS ATUAL!
EXCECOES_FORCADAS = {
   
    # ── Pelotas (PET) — a filial ainda NÃO existe no cadastro do Bluefleet ──
    # Estes veículos estão cadastrados em GRITSCH - POA porque não há unidade
    # PET para apontar; o redirecionamento só pode ser feito aqui, na mão.
    # Enquanto Pelotas não for criada no Bluefleet, estas linhas NÃO expiram
    # com a virada do mês — tirá-las manda o custo para Porto Alegre e some com
    # a filial inteira do fechamento (aconteceu em 10/09/2026: PET ficou sem
    # nenhum veículo e R$ 35.428,62 foram parar no FKM de POA).
    "SFG4I64": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "TAV9E95": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBK4B56": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBN9E24": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBN9E25": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBN9E26": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBR9B03": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBR9B05": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet
    "UBR9B07": "GRITSCH - PET",  # Pelotas — enquanto a filial não existir no Bluefleet

    # ── Contrato Bertuzo (BERTUZO) — filial não existe no cadastro do Bluefleet ──
    # Os veículos estão cadastrados em CGR, GOI e RDN; o contrato só é separado
    # aqui, na mão. NÃO expiram na virada do mês enquanto a filial não existir.
    "UBW4G96": "GRITSCH - BERTUZO",  # cadastro: CGR
    #"UBW4G97": "GRITSCH - BERTUZO",  # cadastro: GOI
    "UBW4G98": "GRITSCH - BERTUZO",  # cadastro: CGR
    "UBW4G99": "GRITSCH - BERTUZO",  # cadastro: CGR
    "UBW3I53": "GRITSCH - BERTUZO",  # cadastro: CGR
    "UBW3I55": "GRITSCH - BERTUZO",  # cadastro: CGR

    # ── Santo Ângelo (GEL) — filial não existe no cadastro do Bluefleet ──
    # Sete vêm de POA e uma de CSC; o redirecionamento só pode ser feito aqui.
    # NÃO expiram na virada do mês enquanto a filial não existir no Bluefleet.
    "UBR9B06": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "UBR9B12": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "SFI4A19": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "UBF1G83": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "UBF1G86": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "UBF1G84": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "SDR4D32": "GRITSCH - GEL",  # cadastro: POA (LOCADO)
    "UBD6I31": "GRITSCH - GEL",  # cadastro: POA (LOCADO)

    # ── Nova Alvorada (NAL) — filial não existe no cadastro do Bluefleet ──
    # NÃO expiram na virada do mês enquanto a filial não existir.
    "TBO2D64": "GRITSCH - NAL",  # cadastro: POA (DISPONÍVEL)
    "TAW7H89": "GRITSCH - NAL",  # cadastro: POA (DISPONÍVEL PARA VENDA)
    "SFG3J43": "GRITSCH - NAL",  # cadastro: MATRIZ (LOCADO)
    "TAX1C53": "GRITSCH - NAL",


    # ── Santa Maria (RIA) — Placas transferidas de POA a partir de Agosto/2026 ──
    "UBH2J71": "GRITSCH - RIA",     # Agosto/2026 - CRISTHIAN
    "UBR9B22": "GRITSCH - RIA",     # Agosto/2026 - IVO
    "UBR9B09": "GRITSCH - RIA",     # Agosto/2026 - FABRICIO
    "SEP6E34": "GRITSCH - RIA",     # Agosto/2026 - GUILHERME (Saveiro Reserva)
    "UBR9B08": "GRITSCH - RIA",     # Agosto/2026 - MAURICIO
    "UBR9A97": "GRITSCH - RIA",     # Agosto/2026 - RUI
    "UBR9B27": "GRITSCH - RIA",     # Agosto/2026 - LUCIANO RIBAS
    "UBR9A92": "GRITSCH - RIA",     # Agosto/2026 - TIAGO
    "UBR9B16": "GRITSCH - RIA",     # Agosto/2026 - GILSON
    "UCB4H75": "GRITSCH - RIA",     # Agosto/2026 - JOAO (3/4)
    "SFK1E50": "GRITSCH - RIA",     # Agosto/2026 - LEANDRO (Toco)
    "TAI9A24": "GRITSCH - RIA",     # Agosto/2026 - GUILHERME (Strada Alegrete - Envelopamento)
    #"SFD2H37": "GRITSCH - RIA", # ATIVAR REGRAS PARA O FKM DE DEZEMBRO!!!!!!!!! NÃO ESQUECER

    "SFI8F38": "GRITSCH - MATRIZ",
    "SEL1F32": "GRITSCH - MATRIZ",
    "RHL1D81": "GRITSCH - MATRIZ",
    "TAN9C60": "GRITSCH - MATRIZ",
    "BDU5G86": "GRITSCH - POA",
    "SDV8E52": "GRITSCH - CWB (BASE)",
    "SFD9G27": "GRITSCH - CWB (BASE)",
    "RHL3E04": "GRITSCH - BLN",

    "TAJ3D96": "GRITSCH - RIA",
    "SFD2H37": "GRITSCH - RIA",
}

# Placas excluídas da frota (sinistrados, indenizados, baixados, veículos para venda / desmobilizados)
#
# ZERADA EM 10/09/2026, por decisão de negócio: o FKM cobra a filial pelo que
# o veículo gastou, então nenhum veículo do cadastro deve sumir da planilha por
# uma lista manual — quem decide se o veículo está ativo é a SituacaoVeiculo do
# Bluefleet. Recorte de frota para leitura executiva é assunto do relatório da
# diretoria, não do fechamento por filial.
#
# Antes de repovoar esta lista, saiba o que ela faz: a placa some da frota que
# a filial recebe (executar_frota.py), some do relatório de KPIs
# (frota_mapping.carregar_frota) e, se o gestor declarar mesmo assim, a
# auditoria manda remover. Se o veículo voltar a rodar, o custo dele fica sem
# dono — não aparece em FKM nenhum. Ver item 22 de
# docs/DEBITO_TECNICO_E_RISCOS.md.
PLACAS_EXCLUIDAS = {
    # As 7 Saveiro de Campo Grande: não devem entrar em FKM nenhum (decisão do
    # usuário em 11/09/2026). Atenção: o cadastro do Bluefleet mostra as sete
    # como LOCADO em GRITSCH - CGR, então a auditoria vai listar o conflito na
    # seção "🚫 PLACAS_EXCLUIDAS x CADASTRO" a cada fechamento — de propósito.
    # O alerta some quando a situação delas for corrigida no Bluefleet; enquanto
    # isso, ele é o aviso de que, se alguma voltar a rodar, o custo dela não
    # aparece em FKM nenhum.
    "SDU9F84",
    "SDU9F94",
    "SDU9G06",
    "SEP6E12",
    "SEP6E23",
    "SEP6E24",
    "SEP6E35",
    "BEB5D96",
    "RHM8F11",
    "BEX0F69",
    "SDY1F98",
    "SDW2G50", # Carro parado faz dias para venda - PÁTIO REFERÊNCIA SINOP
    "SEE9I31", # Carro parado faz dias para venda - PÁTIO REFERÊNCIA SINOP
    "SFC4I42", # Carro parado faz dias para venda - PÁTIO REFERÊNCIA SINOP
    "SFD5C40", # Carro VENDIDO
    "SFE4B63", # Carro VENDIDO
    "SEI5B85", # Carro parado faz dias para venda - PÁTIO REFERÊNCIA RDN
    
}

# Filiais cujos arquivos viajam junto com os de outra filial no envio do FKM.
# A filial continua com pasta e arquivos próprios (para acompanhar o contrato
# à parte); muda só a entrega: quem recebe e preenche é o gestor da filial
# anfitriã, num e-mail só, com os dois conjuntos anexados.
#   {filial anfitriã: [filiais que vão junto]}
FILIAIS_ANEXADAS_JUNTO = {
    "GRITSCH - CGR": ["GRITSCH - BERTUZO"],  # contrato Bertuzo é tocado por Campo Grande
}

# Unidades do BlueFleet que não pertencem ao FKM Gritsch
# Veículos nessas unidades são excluídos do fechamento
UNIDADES_NAO_OPERACIONAIS = {
    "VEÍCULOS PARA VENDA",
    "VEÍCULOS VENDIDOS",
    "VEÍCULOS ROUBADOS",
    "VEÍCULOS PARTICULARES",
    "VEÍCULOS A DEFINIR",
    "VEÍCULOS A DEFINIR SP",
    "X FILIAL TESTE",
}
