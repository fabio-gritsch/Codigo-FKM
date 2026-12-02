# Mapeamento do código FKM

Este documento descreve o repositório por arquivo, com entradas, responsabilidade,
retornos e efeitos externos. Foram excluídos `.venv`, `__pycache__`, `.pytest_cache`,
caches `.pkl` e planilhas geradas em `Dados Tratados`, pois são ambiente ou saída de
execução, não código-fonte.

## Fluxo principal

```text
fechar_mes.py
  ├─ extrair_dados_bluefleet       → entradas mensais de manutenção e frota
  ├─ executar_resumos              → combustível por filial
  ├─ executar_manutencao           → manutenção por filial
  ├─ executar_frota                → frota válida no mês por filial
  ├─ injetar_compra_direta         → combustível/Arla fora da TruckPag
  └─ gerar_relatorio_kpis          → consolidado gerencial em Excel

filial_mapping.py é compartilhado por combustível, manutenção, frota, KPI e Torre:
registro → IdVeiculo → linha do tempo HSV → filial válida no instante
```

O fechamento lê SQL Server/Bluefleet, PostgreSQL/DW e planilhas Excel. Os arquivos
por filial são gravados sob `Dados Tratados/<mês e ano>/<filial>/`. E-mail e
validação de retorno são etapas separadas e não são executadas automaticamente no
orquestrador atual.

## Raiz do projeto

| Arquivo | O que faz | Entrada | Retorno/saída |
|---|---|---|---|
| `fechar_mes.py` | Orquestra as seis etapas mensais em subprocessos e interrompe no primeiro erro. | `src.config`, módulos executáveis. | Código de saída do processo e arquivos produzidos pelas etapas. |
| `config.yaml` | Configuração operacional editável. | Valores de período/diretórios definidos pelo usuário. | Consumido pelos módulos; não executa código. |
| `conteudo_mensal.yaml` | Textos, observações e justificativas do PDF mensal. | Conteúdo editorial. | Dicionário carregado pelo gerador mensal. |
| `conteudo_torre.yaml` | Textos e observações do relatório semestral da Torre. | Conteúdo editorial. | Dicionário carregado pelo gerador da Torre. |
| `pyproject.toml` | Metadados do pacote, dependências mínimas e configuração do pytest. | — | Configuração de instalação/testes. |
| `requirements.txt` | Lista operacional de dependências Python. | — | Entrada para `pip install -r`. |
| `README.md` | Visão geral, instalação e operação. | — | Documentação. |
| `GUIA_PASSO_A_PASSO.md` | Procedimento operacional detalhado. | — | Documentação. |

## Pacote `src`

### Configuração e regras centrais

| Arquivo | O que faz | Entrada | Retorno/saída |
|---|---|---|---|
| `src/__init__.py` | Marca `src` como pacote Python. | — | — |
| `src/config.py` | Carrega `.env`, detecta mês/ano, localiza entradas e monta caminhos de saída. | Variáveis de ambiente, nomes de arquivos e relógio/calendário. | Constantes globais e funções de caminho/validação. |
| `src/filiais_tratadas.py` | Guarda filiais válidas, exceções gerais por placa, placas excluídas e regras estruturais de entrega. | Edição manual versionada. | Conjuntos/dicionários de configuração. `APLICAR_EXCECOES_MANUAIS` liga/desliga somente as regras gerais. |
| `src/excecoes_custos.py` | Guarda exceções específicas de combustível, manutenção, pneus e lataria. | Edição manual versionada. | Dicionários preservados e aplicados pelas versões `*_ATIVAS` quando `APLICAR_EXCECOES_CUSTOS=True`, independentemente das exceções gerais. |
| `src/filial_mapping.py` | Ponto central da filial temporal. Mantém a query de referência de `HistoricoSituacaoVeiculos`, extrai eventos, constrói índices por `IdVeiculo` e resolve a filial na data/hora do registro. | Histórico HSV, cadastro atual de veículos e DataFrames de custos/frota. | `ContextoFiliais`, `ResultadoFilial` e DataFrames com `Filial_Final`, fonte, ID resolvido, data e descrição do evento. Também conserva funções legadas prefixadas com `_..._legado` para comparação. |
| `src/frota_mapping.py` | Carrega/classifica a frota, normaliza placa/grupo, enriquece custos com grupo/modelo e registra modelos pendentes. | Excel de frota e CSVs de mapeamento. | DataFrames enriquecidos e possíveis atualizações do mapa de modelos. |

### Etapas do fechamento

| Arquivo | O que faz | Entrada | Retorno/saída |
|---|---|---|---|
| `src/extrair_dados_bluefleet.py` | Extrai manutenção e frota do SQL Server e combustível do DW. O `CASE` manual de PET foi preservado atrás da flag de exceções. | Bluefleet, DW, mês/ano. | Planilhas mensais de Manutenção, Frota e Combustível na raiz/estrutura configurada. |
| `src/executar_resumos.py` | Limpa combustível, combina data e hora, resolve a filial temporal e cria resumos por filial/tipo/posto. Correções manuais por posto ficam inativas com a flag global. | Planilha mensal de combustível e contexto histórico. | Excel por filial e arquivo geral de combustível. |
| `src/executar_manutencao.py` | Limpa manutenção, usa `IdVeiculo` e `DataCriacao`, realinha o custo à filial válida e separa resumos por natureza. | Planilha mensal de manutenção e contexto histórico. | Excel por filial e arquivo geral, com colunas de auditoria da transferência. |
| `src/executar_frota.py` | Calcula em quais filiais cada `IdVeiculo` esteve durante o mês. Uma transferência no mês pode colocar o veículo nas duas filiais, sem relacionar pela placa. | Cadastro atual, HSV e período configurado. | Excel de frota por filial e geral. A implementação anterior está preservada em `_extrair_frota_bluefleet_legado`. |
| `src/injetar_compra_direta.py` | Acrescenta aos arquivos por filial as compras diretas de combustível/Arla e cria detalhe/resumo. | Dados da Torre/financeiro, arquivos já gerados e cache. | Novas abas/valores nos Excels de combustível. |
| `src/gerar_relatorio_kpis.py` | Consolida combustível, manutenção e frota em indicadores e abas analíticas. Ambos os custos passam pelo mesmo contexto histórico. | Três entradas mensais, mapas e HSV. | Relatório Excel consolidado de KPIs. |
| `src/enviar_emails.py` | Monta e envia e-mails por filial, incluindo anexos de filiais vinculadas. | CSV de destinatários, SMTP e arquivos gerados. | Mensagens SMTP; retorna/relata sucesso ou erro por filial. |

### Torre de Controle e PDFs

| Arquivo | O que faz | Entrada | Retorno/saída |
|---|---|---|---|
| `src/torre_dados.py` | Extrai combustível, manutenção, pedágio, compra direta e frota; resolve filial temporal; calcula KPIs e quebras mensais/semestrais. O nome do cache possui versão da regra histórica para não reutilizar cache antigo. | DW, Bluefleet, período e caches. | Dicionário serializável com indicadores; opcionalmente cache `.pkl`. |
| `src/torre_layout.py` | Biblioteca visual compartilhada: formatação brasileira, textos, caixas, gráficos, cabeçalho/rodapé e montagem de páginas. | Canvas ReportLab, figuras Matplotlib e contexto. | Elementos desenhados no canvas/PDF. |
| `src/gerar_pdf_mensal.py` | Define as páginas do relatório executivo mensal e chama `torre_dados.calcular_dados_mes`. | Mês/ano, YAML editorial e dados calculados. | PDF mensal. |
| `src/gerar_pdf_torre.py` | Define as páginas do relatório semestral/bimestral da Torre. | Semestre/ano, YAML editorial e dados calculados. | PDF da Torre de Controle. |

### Carregadores

| Arquivo | O que faz | Entrada | Retorno/saída |
|---|---|---|---|
| `src/loaders/__init__.py` | Marca o subpacote de carregadores. | — | — |
| `src/loaders/excel_loader.py` | Separa combustível/Arla, calcula hodômetros e resumos por posto e grava abas formatadas. | DataFrame de uma filial. | Dicionário de resumos em memória e arquivo Excel por filial. |

## Pasta `tools`

Esses módulos são utilitários executados sob demanda; não fazem parte das seis
etapas automáticas de `fechar_mes.py`.

| Arquivo | O que faz | Entrada | Retorno/saída |
|---|---|---|---|
| `tools/__init__.py` | Marca `tools` como pacote. | — | — |
| `tools/analisar_datas_placa.py` | Diagnóstico cronológico de combustível/manutenção para uma placa. | Placa e planilhas mensais. | Relatório textual no terminal. |
| `tools/arquivar_mes.py` | Move/organiza artefatos ao encerrar o mês. | Arquivos configurados do período. | Estrutura arquivada e mensagens de operação. |
| `tools/consulta_custos_placas.py` | Consulta combustível/manutenção de placas específicas e informa a filial observada. | Lista de placas e planilhas. | Tabelas/resumo no terminal; exceções exibidas são apenas as ativas. |
| `tools/diagnostico_conferencia.py` | Compara garagem, filial, unidades Referência, placas multifilial e hodômetros. | Planilhas gerais. | Diagnóstico textual e arquivo de relatório. |
| `tools/gerar_fkm_digital.py` | Agrega custos oficiais e preenche modelos FKM digitais por filial. | Arquivos por filial, mapa de modelos e templates `.xls`. | Planilhas FKM preenchidas. |
| `tools/gerar_fkm_matriz.py` | Monta o FKM da Matriz com presença física baseada em movimentos, mais custos do período. Essa semântica é distinta da unidade operacional histórica. | `dbo.Movimentos`, cadastro e arquivos gerais. | FKM específico da Matriz. |
| `tools/gerar_relatorio_informativos.py` | Gera abas informativas para veículos à venda e unidades Referência. | Combustível e manutenção gerais. | Workbook informativo. |
| `tools/restaurar_backups.py` | Restaura backups criados por rotinas de alteração de arquivos. | Arquivos de backup esperados. | Arquivos restaurados e log textual. |
| `tools/validar_fechamento.py` | Confere existência, estrutura e totais dos arquivos de combustível/manutenção. | Pasta do período. | Resultado de validação no terminal. |
| `tools/validar_retorno_fkms.py` | Audita FKMs preenchidos contra os arquivos oficiais, detalha placas/valores/KM, compra direta e pendências. Prefere a frota geral já resolvida historicamente para localizar placas. | FKMs devolvidos e arquivos oficiais do mês. | Relatório de aprovação/rejeição no terminal; não altera os FKMs. |

## Testes

| Arquivo | Cobertura | Retorno |
|---|---|---|
| `tests/test_loaders.py` | Regras de resumo, Arla e hodômetros zerados. | Asserções pytest. |
| `tests/test_filial_mapping.py` | Sem histórico, uma/múltiplas transferências, limites de timestamp, no-op, veículo removido, placa ambígua, prioridade do ID, descrição original, hora da transação, `VEÍCULOS PARA VENDA` e precedência das exceções gerais/específicas de custo. | Asserções pytest sem acessar banco. |

## SQL, dados, modelos e ativos

| Caminho | Papel | Retorno/uso |
|---|---|---|
| `sql/Criacao - Relatorio Fechamento.sql` | Definição da view `torre_vw_FechamentoManutencao`, copiada da produção em 02/12/2026, com a correção que tira da MATRIZ o veículo movimentado para uma REFERÊNCIA. O join de veículo é pela placa. | `CREATE OR ALTER VIEW` executado manualmente no banco. |
| `dados/emails_filiais.csv` | Destinatários, cópias e responsáveis por filial. | Entrada de `enviar_emails.py`. |
| `dados/mapa_frota.csv` | Classificação/grupo de frota por placa. | Entrada de `frota_mapping.py`. |
| `dados/mapa_modelo.csv` | Modelo completo para modelo simplificado/grupo. | Entrada e possível saída incremental de classificação. |
| `dados/cache/` | Cache regenerável da Torre e compra direta. | Não é fonte oficial; caches antigos são invalidados pela versão no nome. |
| `modelos FKM/*.xls` | Templates binários por filial. | Entrada para geração/preenchimento de FKM. |
| `assets/logo_gritsch.png`, `assets/logo_g.png` | Identidade visual. | Imagens embutidas nos relatórios. |
| `docs/*.md` | Arquitetura, dicionário, runbook, riscos, acessos e planos. | Documentação; não executa lógica. |
| `docs/relatorio torre controle B2 vs B3.pdf` | Exemplo/referência visual. | Artefato estático. |

## Regra temporal de filial implementada

1. `QUERY_HISTORICO_TRANSFERENCIAS_REFERENCIA` mantém a consulta solicitada e
   preserva `DescricaoOriginal` e os campos atuais apenas para auditoria/fallback.
2. O evento só é aceito se a descrição começar exatamente por
   `UNIDADE OPERACIONAL DO VEÍCULO ALTERADA DE` e possuir origem/destino.
3. A descrição é revalidada para nomes que contêm ` PARA `, como
   `VEÍCULOS PARA VENDA`; origem igual ao destino é descartada.
4. Os eventos efetivos são ordenados por `UltimaAtualizacao` e agrupados por
   `IdVeiculo`.
5. Antes do primeiro evento vale sua origem; no instante do evento e depois vale
   o destino do último evento ocorrido.
6. O cadastro atual nunca sobrescreve um período histórico. Ele só é fallback de
   veículos sem histórico. A filial original do registro é o último fallback.
7. Fontes sem `IdVeiculo`, como combustível/pedágio, usam placa somente para
   descobrir um único ID. Placa ligada a mais de um ID não gera join arbitrário.
8. Cada resultado registra a fonte da decisão e, quando aplicável, a data e a
   descrição original da transferência.

## Casos que ainda podem exigir regra manual

- contratos ou filiais que não existem como unidade no Bluefleet (por exemplo,
  PET, GEL, NAL e BERTUZO);
- rateio contábil específico de um tipo de custo;
- exclusão administrativa de veículo ainda ativo no cadastro;
- registro sem ID e com placa ausente, errada ou reutilizada;
- evento futuro cujo texto não permita separar origem/destino sem ambiguidade;
- compra direta sem placa estruturada no lançamento financeiro.

As exceções permanecem nos arquivos de configuração justamente para esses casos.
As regras gerais são controladas por `APLICAR_EXCECOES_MANUAIS`; as correções de
custo usam `APLICAR_EXCECOES_CUSTOS` e podem permanecer ativas mesmo quando as
regras gerais estiverem desligadas.
