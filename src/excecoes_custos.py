"""
Exceções de CUSTO por placa — onde cada tipo de gasto deve ser cobrado.

Este arquivo é de configuração: edite os dicionários abaixo, salve e rode o
fechamento de novo. Cada execução recalcula tudo do zero, então o custo sai da
filial antiga e entra na nova — não acumula nem duplica.

   EXCECOES_COMBUSTIVEL  -> move só os abastecimentos
   EXCECOES_MANUTENCAO   -> move TODA a manutenção da placa
   EXCECOES_PNEUS        -> move só os itens de Rodas e Pneus
   EXCECOES_LATARIA      -> move só os itens de Lataria e Pintura

As três últimas são as três colunas que o gestor preenche no FKM. Quando a
placa está em mais de uma, vence a mais específica: pneus e lataria ganham de
EXCECOES_MANUTENCAO para as linhas daquela natureza.

O nome da filial precisa existir em FILIAIS_VALIDAS (src/filiais_tratadas.py);
nome fora da lista é descartado com aviso na tela, para não criar filial falsa.

Estas correções são independentes das exceções gerais de filial/placa. Elas
representam divergências conhecidas do banco e, por isso, permanecem ativas
mesmo quando APLICAR_EXCECOES_MANUAIS=False em src/filiais_tratadas.py.
"""

# True = aplica os quatro dicionários deste arquivo em todos os produtos
# (fechamento, KPI, Torre e auditoria). Não controla EXCECOES_FORCADAS nem
# PLACAS_EXCLUIDAS, que possuem a própria flag em filiais_tratadas.py.
APLICAR_EXCECOES_CUSTOS = True

# Exceções exclusivas para COMBUSTÍVEL (ajusta só a filial dos abastecimentos)
# Frota e manutenção da placa NÃO mudam — para mover tudo, use EXCECOES_FORCADAS.
# Tem prioridade sobre EXCECOES_FORCADAS no combustível, por ser a regra mais
# específica. O nome da filial precisa ser exatamente o do fechamento
# ("GRITSCH - CWB (BASE)", maiúsculas e parênteses): nome fora do padrão cria
# uma pasta de filial nova e o custo some das filiais reais.
# ATENÇÃO: ZERAR ESTE DICIONÁRIO A CADA NOVO FECHAMENTO MENSAL!
EXCECOES_COMBUSTIVEL = {
   "TAN9C60": "GRITSCH - POA" # Retirar quando fechar o FKM de Dezembro/2026
}

# Exceções exclusivas para MANUTENÇÃO (ajusta a filial de manutenção das placas)
# ATENÇÃO: ZERAR ESTE DICIONÁRIO A CADA NOVO FECHAMENTO MENSAL!
EXCECOES_MANUTENCAO = {

}

# Exceções exclusivas para RODAS E PNEUS (ajusta só os itens dessa natureza)
# Move SÓ as linhas cuja Natureza_Correta é "03.05 - RODAS E PNEUS"; o resto da
# manutenção da placa fica onde estava. Mesma lógica da lataria.
# ATENÇÃO: ZERAR ESTE DICIONÁRIO A CADA NOVO FECHAMENTO MENSAL!
EXCECOES_PNEUS = {
}

# Exceções exclusivas para LATARIA E PINTURA (ajusta só os itens dessa natureza)
# Move SÓ as linhas de manutenção cuja Natureza_Correta é "03.02 - LATARIA E
# PINTURA"; o resto da manutenção da placa (mecânica, pneus) fica onde estava.
# Tem prioridade sobre EXCECOES_MANUTENCAO por ser a regra mais específica.
# ATENÇÃO: ZERAR ESTE DICIONÁRIO A CADA NOVO FECHAMENTO MENSAL!
EXCECOES_LATARIA = {
}
