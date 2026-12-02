# Débito Técnico e Riscos Conhecidos

> Resultado de uma revisão completa do código feita em 2026-08-27, na saída do mantenedor original, para deixar registrado o que um novo responsável precisa saber antes de mexer no sistema. Itens organizados por impacto. Onde há número de linha, trate como aproximado — confirme pelo nome da função/constante, que é o que não muda.
>
> **Atualização (2026-08-27, mesma data): rodada de limpeza.** Vários itens abaixo marcados **✅ RESOLVIDO** foram corrigidos/removidos numa limpeza de código feita logo após esta auditoria. Mantidos aqui (em vez de apagados) como registro do que existia e por quê foi removido.

---

## 🔴 Alto risco — pode gerar dado errado sem nenhum aviso

### 1. ✅ RESOLVIDO — Docstring contradizia o código em `src/executar_manutencao.py`

`aplicar_excecoes_placa()` (linha ~70) tinha a docstring *"DESABILITADO: Não usar exceções forçadas"*, mas o corpo da função **aplicava ativamente** `EXCECOES_FORCADAS` + `EXCECOES_MANUTENCAO`, e a função **era chamada de fato** na geração real (linha ~322). Confirmado lendo o código antes da correção: o comentário estava errado, não o comportamento. Docstring corrigida em 2026-08-27 para descrever o que a função realmente faz.

### 2. Quatro mecanismos independentes e não sincronizados para forçar a filial de uma placa

Não existe um único lugar que decide "essa placa pertence a essa filial, sempre". Existem quatro, cada um editado separadamente:

1. `EXCECOES_FORCADAS` (dict Python) em `src/filial_mapping.py`
2. Lista de placas PET embutida direto numa query SQL em `src/extrair_dados_bluefleet.py` (linhas ~132, ~140)
3. Três listas de placas (PET, CXJ, PMW) embutidas em `CASE WHEN` no script antigo `sql/Criacao - Relatorio Fechamento.sql` — **as placas CXJ e PMW não têm equivalente em nenhum arquivo `.py`**. Em 02/12/2026 o arquivo foi trocado pela definição real da view, que **não usa essas listas**; elas só existem no histórico do git (commit `249983c`)
4. Overrides por usuário-criador do lançamento (`#UsuariosFiliais`, 44 usuários mapeados para filiais "REFERÊNCIA X"), que também só existiam no script antigo e também não estão na view em produção

**Risco concreto**: atualizar uma exceção de placa em `filial_mapping.py` não garante nada sobre os outros três lugares. Uma placa pode estar "corrigida" no Python e continuar errada no relatório que depende da view SQL.

**Ação recomendada**: pelo menos documentar explicitamente os 4 lugares sempre que uma exceção for criada/removida; idealmente, consolidar em uma fonte única (ex.: uma tabela no banco que todos os mecanismos leem).

### 3. ✅ RESOLVIDO — Duas cópias divergentes do mapa nome-de-pasta-da-filial

`tools/validar_retorno_fkms.py` tinha `MAPA_FILIAIS_NOME_PASTA` com 35 entradas (a versão "canônica", mais recente). `tools/gerar_relatorio_validacao.py` mantinha sua **própria cópia separada** com 32 entradas, **desatualizada** (sem Santa Maria/RIA, por exemplo). Resolvido em 2026-08-27 removendo `tools/gerar_relatorio_validacao.py` inteiro (era uma versão Excel duplicada e não usada do auditor de retorno — `validar_retorno_fkms.py`, no terminal, é a versão em uso). Agora só existe uma cópia do mapa.

### 4. ✅ RESOLVIDO — `tools/diagnostico_placa.py` estava desatualizado e podia enganar

Reimplementava manualmente a lógica antiga de alocação (moda de `FILIAL` + comparação temporal manutenção×combustível), que **não era mais** a lógica real do sistema — `aplicar_filial_manutencao()` em `filial_mapping.py` prioriza a consulta à tabela `dbo.Movimentos` do Bluefleet, e esta ferramenta nem consultava essa tabela. Removida em 2026-08-27 (não usada no fechamento nem nos PDFs; risco de dar explicação incorreta era maior que o benefício de manter).

### 5. `EXCECOES_FORCADAS` não está sendo zerada mensalmente, como o próprio comentário no código manda

O comentário em `src/filial_mapping.py` (linhas ~16-17 e ~59) é explícito: *"ATENÇÃO: ZERAR ESTE DICIONÁRIO A CADA NOVO FECHAMENTO MENSAL PARA EVITAR QUE REGRAS ANTIGAS AFETEM OS DADOS DO MÊS ATUAL!"*. Na revisão de 2026-08-27, o dicionário tinha entradas de Julho **e** Agosto/2026 misturadas — ou seja, essa limpeza não vem acontecendo. Ver checklist no [RUNBOOK_OPERACIONAL.md](RUNBOOK_OPERACIONAL.md#1-antes-de-rodar-checklist-de-início-de-mês).

### 6. ✅ RESOLVIDO — `dados/emails_filiais.csv` não tinha efeito no envio real de e-mail

`src/enviar_emails.py` passou a ler `dados/emails_filiais.csv` diretamente; README, guia, arquitetura, dicionário e runbook foram alinhados com o comportamento atual.

### 19. ✅ RESOLVIDO — Compra direta fora da TruckPag podia fechar sem cobrar da filial

Descoberto em 2026-08-28 rodando o fechamento real de Julho/2026 como teste. Duas falhas relacionadas:

1. `tools/validar_retorno_fkms.py` só reconhecia "abastecimento por fora" como legítimo (em vez de erro) para uma lista fixa de 5-6 filiais hardcoded (`FILIAIS_ABAST_POR_FORA`/`FILIAIS_ARLA_POR_FORA`). Mas compra direta é um evento do mês, não uma característica fixa da filial — em Julho/2026, Londrina, Sinop, Cuiabá e Porto Alegre tiveram compra direta real sem estar em nenhuma lista, então um gestor que declarasse o valor corretamente seria rejeitado por engano.
2. Mesmo para as filiais reconhecidas, a validação só comparava por placa contra o valor TruckPag — nunca conferia o total do FKM contra o TOTAL REAL (TruckPag + Direta). Como a compra direta é um valor de filial sem placa associada, uma compra direta parcial ou não declarada passava sem nenhum alerta. Com dados reais de Julho/2026: Itumbiara, Rio Verde, Curitiba, Cuiabá e Sinop fecharam ~R$ 20.193 abaixo do total real sem nenhum erro acusado.
3. A causa raiz de fundo: `tools/injetar_compra_direta.py` (que gera a informação que os dois pontos acima consomem) era um passo **manual e opcional** do runbook ("se aplicável"), rodado separadamente depois de `fechar_mes.py` — fácil de esquecer, e desconectado do fluxo principal.

Corrigido em 3 passos: (1) `validar_retorno_fkms.py` passou a ler a aba real "Compra Direta"/"Resumo Geral" do arquivo oficial em vez de listas fixas. (2) ganhou uma checagem de total por filial (FKM inteiro vs TOTAL REAL). (3) o script que gera essa informação foi movido para `src/injetar_compra_direta.py` e virou etapa automática 5 de `fechar_mes.py` (depois de frota/manutenção, para que a pasta de toda filial já exista).

**Ajuste em seguida (mesmo dia):** a checagem de total (2) e a tabela por placa de (1) se mostraram difíceis de usar na prática — a compra direta é um lançamento financeiro sem placa associada, então bater valor exato linha a linha não dá resultado confiável, e as rejeições geradas não tinham correção óbvia. Substituídas por um relatório puramente informativo ("COMPRA DIRETA DO MÊS"): filial, valor de combustível, valor de Arla e total, sem tentar auditar contra o FKM. A supressão de erro por divergência positiva (pra não rejeitar por engano um gestor que declara a compra direta corretamente) foi mantida. Ver [RUNBOOK_OPERACIONAL.md](RUNBOOK_OPERACIONAL.md#2-extração-e-geração-dos-relatórios-por-filial) e [ARQUITETURA.md](ARQUITETURA.md).

---

## 🟡 Médio — dívida técnica que não é bug ativo, mas custa tempo/confiança

### 7. ✅ RESOLVIDO — Camada "arquitetura limpa" desconectada

`src/extractors/excel_extractor.py` e `src/transformers/fuel_transformer.py` (+ `schemas.py`, com validação Pandera) eram testados (`tests/test_transformers.py`) mas **não eram chamados por nenhum script de produção** — só `src/loaders/excel_loader.py` estava de fato em uso (via `executar_resumos.py`). Removidos por completo em 2026-08-27 (`src/extractors/`, `src/transformers/` e `tests/test_transformers.py`), já que confundiam mais do que ajudavam sem estar conectados ao pipeline real. `src/loaders/excel_loader.py` continua normalmente, é código de produção.

### 8. ✅ Parcialmente resolvido — `PLACA_EXCECAO = "TBU9D20"` era código morto

Estava definida em `src/filial_mapping.py`, não era referenciada em nenhum outro lugar da função — removida em 2026-08-27. A mesma exceção "TBU9D20 pode ir para REFERÊNCIA CURITIBA", que estava reimplementada de forma independente em dois lugares, agora só sobrevive em um: `tools/diagnostico_conferencia.py` (linhas ~191-202) — a outra cópia, em `tools/diagnostico_placa.py`, foi removida junto com o arquivo (item 4).

### 9. Zero cobertura de teste nos módulos mais críticos

`tests/` hoje só cobre `src/loaders/excel_loader.py` (`tests/test_loaders.py`) — `tests/test_transformers.py` foi removido em 2026-08-27 junto com o código que testava (item 7), que não era usado em produção mesmo. **Sem nenhum teste**: `src/filial_mapping.py` (o módulo com mais regras e exceções do sistema todo), `src/frota_mapping.py`, `src/torre_dados.py` (toda a matemática de KPI — dias úteis, custo/km, detecção de sinistro), `src/gerar_relatorio_kpis.py`, os dois geradores de PDF, e todos os arquivos de `tools/`.

### 10. ✅ RESOLVIDO — `DW_SCHEMA` no `.env` era uma variável vestigial

Na migração para o banco `bi`, `qualificar_objeto_dw()` passou a ler e validar `DW_SCHEMA`. As consultas usam `torre_controle` por configuração e os nomes migrados com prefixo de origem (`torre__*`).

### 11. Lista de feriados nacionais hardcoded só para 2026

`FERIADOS_NACIONAIS` em `src/torre_dados.py` (linhas ~138-151) tem só as 12 datas de 2026. **O cálculo de dias úteis vai ficar errado a partir de janeiro de 2027** se ninguém atualizar essa lista antes. Vale colocar um lembrete de calendário para isso ou trocar por uma biblioteca de feriados (ex. `holidays`).

### 12. Limiares de auditoria divergentes entre módulos

`tools/validar_fechamento.py` usa seus próprios limiares (litragem > 600L, salto de hodômetro > 4000km) para checagens conceitualmente equivalentes às que `src/torre_dados.py` faz com outros números (`LIMITE_PERCORRIDO=50000`, `LIMITE_DIAS_GAP=45`). Não é necessariamente um bug — pode ser intencional (contextos diferentes) — mas vale confirmar com quem decidiu esses números originalmente, porque hoje não há comentário explicando a diferença.

### 13. ✅ RESOLVIDO — Pequenos resquícios de código

- `src/extrair_dados_bluefleet.py` — `return None` duplicado dentro do `except` de `extrair_manutencao()`. Corrigido em 2026-08-27.
- `tests/test_transformers.py` — chave repetida num dict literal de teste. Arquivo inteiro removido junto com o código não usado que testava (item 7).

---

## 🟢 Organização e limpeza (baixo risco, fácil de resolver)

### 14. ✅ RESOLVIDO — Scripts de uso único removidos

Removidos em 2026-08-27, todos confirmados sem nenhuma referência cruzada no resto do código antes da remoção:

- `debug_fln.py`, `debug_formato.py`, `debug_formato2.py` (raiz) — investigação pontual do retorno do FKM de Florianópolis em Abril/2026, com caminhos e índice de aba daquele arquivo específico hardcoded.
- `tools/consulta_rapida.py` — caminho absoluto e lista de placas hardcoded, script de investigação descartável.
- `tools/diagnostico_cobertura_b1.py` — auditoria de backfill do 1º semestre/2026, uso único, já concluída.
- `tools/gerar_relatorio_extra.py` — relatório filtrado para 28 placas específicas de um pedido pontual de stakeholder, não genérico.
- `tools/gerar_relatorio_validacao.py` e `tools/diagnostico_placa.py` — ver itens 3 e 4.

Se algum desses fizer falta, o histórico do git preserva o conteúdo (`git log --diff-filter=D -- <caminho>`).

### 15. Pasta solta `dados/0626 - RETORNADAS/`

Fora do padrão usado pelo resto do código (`dados/retornados/`, sem data no nome). Parece resíduo de um fechamento anterior processado fora do fluxo oficial. Já coberta pelo `.gitignore` (padrão `dados/*RETORNADAS*/`); avaliar se pode ser apagada ou movida para `dados/historico/`.

### 16. `docs/HARDCODED_VALUES.md` está desatualizado

Documento de abril/2026 — quase nenhum valor concreto nele ainda bate com o código atual (`EXCECOES_FORCADAS` tinha 20 entradas, hoje tem ~34, quase todas com destino diferente; a exceção `EXCECOES_TRANSACOES` que ele descreve com 25 transações está hoje vazia; os arquivos de teste que ele cita como hardcoded não existem mais). Mantido no repositório com um aviso de arquivamento no topo — útil como *exemplo do tipo de auditoria a repetir*, não como referência viva. Esta lista (`DEBITO_TECNICO_E_RISCOS.md`) é a que deve ser mantida atualizada daqui para frente.

### 17. `docs/PLANO_MELHORIA_KPIs.md` — já implementado quase por completo

O plano de expandir o relatório de KPIs de 7 para 10 abas **foi implementado** (confirmado lendo `src/gerar_relatorio_kpis.py`), com pequenas exceções:
- Aba 1 (Resumo Geral): a linha "Veículos sem Custo no Período" é calculada (`placas_sem_custo`) mas nunca escrita no Excel final.
- Aba 9 (Ranking de Postos): faltam a seção D (tabela pivô Posto × Tipo de Combustível) e a seção E (insights de melhor/pior preço por tipo, lista de postos com preço elevado) — só as seções A, B e C foram implementadas.

Mantido no repositório com aviso de status no topo. Se alguém quiser fechar os 5-10% restantes, essas duas lacunas são o ponto de partida.

### 18. Status do `docs/n8n-migracao-plano.md`

Plano de migrar a criação/população das tabelas do DW de Python para n8n. Não foi possível confirmar, só pela leitura do código, se essa migração está em andamento, pausada ou abandonada — **confirme com o time de dados/BI atual** antes de assumir que ele reflete o estado real do banco. A credencial de banco que estava em texto puro nesse arquivo já foi removida (ver histórico do git, commit de segurança de 2026-08-27) — **a senha exposta deve ser trocada no PostgreSQL se ainda não foi**.

### 20. ✅ RESOLVIDO — Saída da auditoria repetia cada divergência duas vezes

Reportado em 2026-09-04 por quem usa o relatório para cobrar as filiais: `tools/validar_retorno_fkms.py` imprimia, para cada filial rejeitada, a lista crua de `❌ ERROS` **e depois** o bloco `📋 VALORES PARA CORREÇÃO` com exatamente os mesmos fatos em outra redação — uma placa com litragem, combustível e manutenção divergentes aparecia seis vezes. Além disso: número em formato americano (`R$ 1,393.31`), litragem impressa com prefixo `R$` na tabela de correção, e um `$` solto no título `❌ ERROS (8):$`.

Corrigido reescrevendo só a camada de exibição (nenhuma regra de auditoria mudou):
- Divergências agrupadas **por placa** (`_divergencias_por_placa`), numa tabela `No FKM | Correto | Ajuste` — a mesma ordem da linha do FKM.
- Formatação brasileira centralizada em `_num`/`_brl`/`_litros`, aplicada também às tabelas de fundo fixo, compra direta e exceções.
- O detalhamento oficial por natureza da manutenção, que só existia dentro da string de erro, virou campo (`detalhe_oficial`) do dado estruturado.
- Erros que não são valor a corrigir (odômetro trocado, soma de Km da planilha, custo de exceção) foram para `valores_corretos["outros"]` e saem num bloco próprio, "CONFERIR À PARTE".
- Cabeçalho por filial e resumo final passaram a somar quanto ainda falta declarar em R$.
- A lista crua de erros continua acessível via `--detalhado`, e continua sendo o que define APROVADO/REJEITADO.

### 21. ✅ RESOLVIDO — Auditoria detalhava a manutenção pela natureza errada

Apontado pelo usuário em 2026-09-10. Em `tools/validar_retorno_fkms.py`, a linha `↳ nota oficial:` (o detalhamento que diz ao gestor **em qual das três colunas do FKM** — Lataria / Manutenção em Geral / Rodas e Pneus — o valor deve entrar) escolhia a coluna de natureza assim:

```python
for c in df_manut.columns:
    if "natureza" in c.lower():
        col_nat_oficial = c
        break            # pega a PRIMEIRA que casar
```

No arquivo oficial de manutenção, `NaturezaFinanceira` vem na posição 35 e `Natureza_Correta` na 47 — então o `break` sempre pegava a **NaturezaFinanceira**, a categoria crua do financeiro, e não a `Natureza_Correta`, que é a classificação já reconciliada pelo mapeamento do fechamento (`sql/Criacao - Relatorio Fechamento.sql`). Todo o resto do sistema usa a `Natureza_Correta`: `executar_manutencao.py` (que monta o "Resumo por Natureza" enviado à filial), `gerar_relatorio_kpis.py`, `gerar_fkm_digital.py`, `gerar_fkm_matriz.py` e `torre_dados.py`. Só a auditoria destoava — ou seja, ela contradizia a própria planilha que a filial tinha em mãos.

**Impacto medido em Agosto/2026:** das 315 placas com manutenção no mês, **48 (15%) tinham detalhamento divergente** entre as duas colunas. Exemplos: `SDU9F93` saía como `LATARIA E PINTURA: R$ 60,00` quando o correto é `MANUTENÇÃO DE VEÍCULOS: R$ 60,00`; `SDR4E38` saía dividida em `LATARIA R$ 60,00 + MANUTENÇÃO R$ 1.655,00` quando o correto é `MANUTENÇÃO R$ 1.715,00`. A `NaturezaFinanceira` ainda tem uma quarta categoria, `ACESSÓRIOS DE VEÍCULOS`, que **não existe como coluna no FKM** — o gestor era mandado preencher um campo inexistente.

O **valor total cobrado nunca esteve errado** (`Manut_Source_Total` soma `ValorTotal` por placa, sem passar por natureza) — o que estava errado era a instrução de onde lançar.

Corrigido com uma ordem explícita de preferência (`_COLUNAS_NATUREZA = ("Natureza_Correta", "Natureza", "NaturezaFinanceira")`, as duas últimas só como fallback para arquivos antigos) e um `_rotulo_natureza()` que tira o código contábil do rótulo (`03.03 - MANUTENÇÃO DE VEÍCULOS` → `MANUTENÇÃO DE VEÍCULOS`), como já fazia `torre_dados._limpar_natureza`.

### 22. ✅ RESOLVIDO — `PLACAS_EXCLUIDAS` ganhava do cadastro e estava desatualizada

Apontado pelo usuário em 2026-09-10, ao ver a auditoria dizer que uma placa "consta como excluída da frota (venda/sinistro)" e, na mesma linha, "LOCADO".

`PLACAS_EXCLUIDAS` (em `src/filial_mapping.py`) é uma lista fixa de 10 placas, sem data e sem motivo por item. Ela é aplicada em três lugares e **sempre ganha da situação real do cadastro**:

| Onde | Efeito |
|---|---|
| `src/executar_frota.py:110` | A placa some da frota que a filial recebe — o gestor nunca vê o veículo para declarar |
| `src/frota_mapping.py:72` | Some do relatório de KPIs (frota subdimensionada) |
| `tools/validar_retorno_fkms.py` | Se o gestor digitar a placa mesmo assim, a auditoria manda remover |

**Estado conferido no Bluefleet em 2026-09-10:** das 10 placas da lista, **7 estão `LOCADO`** — todas Saveiro Robust de `GRITSCH - CGR` (`SDU9F84`, `SDU9F94`, `SDU9G06`, `SEP6E12`, `SEP6E23`, `SEP6E24`, `SEP6E35`). Só 3 são de fato inativas: `SEC7A68` (DISPONÍVEL PARA VENDA), `ASU8677` e `SDU9F70` (VENDIDO). Uma delas, a `SDU-9F94`, aparece no Bluefleet como LOCADO há 28 dias, localização "Em utilização".

O risco não é o valor de hoje — as 7 não tiveram custo em Agosto/2026 (0 abastecimentos, R$ 0 de manutenção). É **custo órfão** no mês em que qualquer uma voltar a rodar: como não existe linha dessa placa em nenhum FKM, o gasto não é cobrado de filial nenhuma e não aparece como divergência.

**O que foi feito (2026-09-10):** o conflito deixou de ser silencioso.
- `validar_retorno_fkms.py` ganhou a seção "🚫 PLACAS_EXCLUIDAS x CADASTRO", que a cada fechamento lista as placas da lista que o cadastro mostra ativas, com o custo do mês de cada uma e o total sem dono.
- A mensagem por placa deixou de afirmar "venda/sinistro" quando o cadastro discorda: agora sai "⚠ está em PLACAS_EXCLUIDAS, mas o cadastro diz LOCADO — lista desatualizada".
- A comparação usa `SITUACOES_INATIVAS` (VENDIDO, DISPONÍVEL PARA VENDA, EM DESMOBILIZAÇÃO, SINISTRO); qualquer outra situação conta como veículo ativo.

**Decisão tomada em 10/09/2026 (usuário):** a lista foi **zerada**. Razão: o FKM cobra a filial pelo que o veículo gastou, então nenhum veículo do cadastro deve sumir da planilha por lista manual — quem decide se está ativo é a `SituacaoVeiculo` do Bluefleet. Recorte de frota para leitura executiva é assunto do relatório da diretoria, não do fechamento por filial. `src/executar_frota.py` foi rodado em seguida; a frota das filiais foi de 582 para 588 placas, com 5 Saveiro voltando para `GRITSCH - CGR` e a `SEC7A68` (DISPONÍVEL PARA VENDA) para `GRITSCH - GOI`. A seção de alerta continua no código: se alguém repovoar a lista com uma placa ativa, o conflito volta a aparecer sozinho.

**Débito de fundo:** este é o quarto mecanismo manual que sobrepõe o cadastro (junto de `EXCECOES_FORCADAS`, `EXCECOES_MANUTENCAO` e `UNIDADES_NAO_OPERACIONAIS`) — ver o item 2 desta lista. Nenhum deles tem data, autor ou motivo por entrada, então não há como saber quando uma linha virou lixo. Um campo de data/motivo por entrada resolveria a classe inteira do problema.

### 23. ✅ RESOLVIDO — Compra direta inteira caiu em "CIDADE NÃO CADASTRADA" (R$ 65 mil sem filial)

Descoberto em 10/09/2026 ao regerar o fechamento de Agosto/2026: `src.injetar_compra_direta` terminou com **"0 filiais atualizadas | CIDADE NÃO CADASTRADA R$ 65.065,75 (17 lançamentos)"**, e a aba "Compra Direta (Fora TruckPag)" sumiu de todos os arquivos — ou seja, a seção de compra direta desapareceu da auditoria e nenhuma filial seria cobrada por esse valor.

**Causa:** mudança de dado na origem, não no código. A query de `torre_dados._extrair_combustivel_fora` resolvia a filial com `COALESCE(NULLIF(Unidade, ''), CentroCusto)` — Unidade primeiro. Nos lançamentos da Gritsch, o campo `Unidade` passou a vir preenchido com a razão social (`TRANSPORTES GRITSCH LTDA`), que não contém cidade nenhuma e portanto engole o `CentroCusto`, que é onde a cidade vive (`Administrativo - Rio Verde`, `Febraban - Uruaçu`, `ADMINISTRATIVO - SINOP`). Como `centro_custo_para_filial()` cruza pela cidade, tudo virou "sem equivalência". Antes o campo vinha vazio e o `COALESCE` caía no `CentroCusto` — por isso funcionava até então, sem nenhuma alteração no repositório.

**Correção:** inverter a preferência para `COALESCE(NULLIF(CentroCusto, ''), Unidade)`. O `WHERE` continua excluindo REFERÊNCIA/LOCAÇÃO olhando a `Unidade` primeiro, então essas linhas seguem fora. Resultado conferido contra a saída conhecida-boa: as mesmas 7 filiais e os mesmos valores de antes (CWB BASE R$ 6.890,00 · GOI R$ 25.571,12 · ITR R$ 16.025,60 · POA R$ 40,88 · RVD R$ 16.342,67 · SAO PERUS R$ 166,31 · SNO R$ 29,17 = R$ 65.065,75).

**Risco que isto expõe (continua aberto):** `injetar_compra_direta` avisa em texto quando não consegue mapear, mas **não falha** — o fechamento segue, os arquivos vão para as filiais sem a aba, e a auditoria simplesmente não mostra a seção. Nada distingue "não houve compra direta este mês" de "a compra direta inteira não foi mapeada". Valeria fazer o script sair com código de erro (ou o `fechar_mes.py` parar) quando o valor não mapeado passar de um limite.

**Lição de operação:** rodar `src.executar_resumos` **apaga** as abas "Compra Direta (Fora TruckPag)" e "Resumo Geral" dos arquivos de combustível, porque regrava o arquivo do zero. Depois de qualquer regeração de resumos é obrigatório rodar `python -m src.injetar_compra_direta` de novo — no `fechar_mes.py` isso é a etapa 5, mas quem roda etapas soltas precisa lembrar.

### 24. ✅ RESOLVIDO (código e view do FKM) — Manutenção de Novembro/2026 fechou com valores a mais

Apontado pelo usuário em 02/12/2026, ao cruzar o fechamento com o BI. Eram três problemas diferentes, conferidos item a item por `IdItemOrdemServico` entre o FKM, o BI e o Bluefleet.

**1. Aba "Custo por Placa" do relatório de KPIs repetia valores (código, resolvido).** `src/gerar_relatorio_kpis.py` agrupava combustível e manutenção por placa e filial e juntava os dois só pela placa. A placa que abasteceu em N filiais saía com a manutenção repetida N vezes; a placa com manutenção em duas filiais, com o combustível repetido. Em Novembro/2026: 508 linhas para 489 placas, **R$ 19.956,40 de manutenção e R$ 18.865,64 de combustível a mais** (BDD0B38 com R$ 13.505,00 em vez de R$ 6.752,50). A "Análise Frota" herdava os valores. Os FKMs das filiais e as abas por natureza e por filial **não** foram afetados. Corrigido em `montar_custo_por_placa()`, que soma cada lado por placa antes de juntar, e com `conferir_custo_por_placa()`, que avisa no console se a aba não bater com os totais do mês. Testes em `tests/test_relatorio_kpis.py`.

**2. View cobrava da Gritsch veículo operando na REFERÊNCIA (banco, resolvido em 02/12/2026).** Na `torre_vw_FechamentoManutencao` em produção, a regra `FilialOperacional IN ('GRITSCH - MATRIZ','GRITSCH - CWB (DIR)') → MATRIZ` vinha antes da regra da movimentação. Veículo cadastrado na Matriz e movimentado para uma REFERÊNCIA era cobrado da Gritsch. Em Novembro/2026: TAX-1C54, TBD-5E32 e TBE-3C56, movimentados para a REFERÊNCIA MARINGÁ, **14 itens, R$ 5.373,40** (R$ 4.173,40 no FKM da CWB DIR e R$ 1.200,00 no da MATRIZ). Junto entrou a regra para nota faturada numa REFERÊNCIA sem movimentação do veículo: SEK-8H47, **5 itens, R$ 2.625,00**, no FKM da CWB DIR. As duas regras foram aplicadas no banco, e `sql/Criacao - Relatorio Fechamento.sql` é a cópia exata da view em produção (o arquivo anterior era um script antigo e divergia dela). `tools/validar_fechamento.py` ganhou a checagem "Nota da REFERÊNCIA cobrada de filial Gritsch". Novembro foi reprocessado: **2.647 itens, R$ 751.616,12**, e o validador não aponta mais nenhuma nota da REFERÊNCIA. As views `torre_vw_kpitorre` e `torre_vw_FechamentoDiretoria`, que repetiam a regra antiga, receberam as mesmas duas linhas no mesmo dia, e a `torre_vw_kpitorre` passou a dar os mesmos R$ 751.616,12 para Novembro/2026. Este repositório não usa nenhuma das duas.

**3. BI contava nota duas vezes (banco do BI, fora deste repositório).** A tabela `torre_controle.torre_bi_manutencao_mensal`, por trás da `torre_vw_manutencao_telas`, guarda o que foi carregado em cada dia e não remove item cuja NF foi desvinculada depois no Bluefleet. Em Novembro/2026, a NF 131125 da UBK-4B52 foi relançada em 11/11 em itens novos, e o BI ficou com os antigos também: **5 itens, R$ 1.743,61**. Por isso o BI dava R$ 755.984,73. Os 5 itens foram apagados em 02/12/2026. No mesmo dia, a fonte do BI (`torre_vw_ManutencaoCompleta`) ganhou a regra da nota faturada na REFERÊNCIA. Os 5 itens da SEK-8H47 que já estavam no BI tiveram a filial corrigida à mão, porque o BI grava a filial de cada item uma vez só, na carga. Depois disso o BI e o FKM passaram a dar os mesmos **R$ 751.616,12**, com os mesmos 2.647 itens. Daqui não dá para conferir se a carga do BI deixou de só acrescentar itens novos: ela roda fora deste repositório.

**Risco que continua aberto:** a view junta `dbo.Veiculos` pela placa, não pelo `IdVeiculo`. Em 02/12/2026 havia 8 placas repetidas no cadastro, sem manutenção nos últimos 24 meses. Se uma delas tiver manutenção, os itens saem em dobro.
