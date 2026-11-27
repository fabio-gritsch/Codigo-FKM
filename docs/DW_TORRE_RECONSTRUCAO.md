# Reconstrução do DW — schema `torre` (PostgreSQL)

> **Contexto:** o DW (`192.168.0.37:5433`) ficou inacessível em setembro/2026 e o repositório **nunca teve o DDL** desses objetos — só as queries que os consomem. Este documento reconstrói a lógica de cada um, para permitir recriá-los.
>
> **Nível de evidência de cada afirmação:**
> - ✅ **Observado** — medido na amostra real que sobrou em `dados/entrada/Combustivel 0826.xlsx` (5.200 linhas de agosto/2026, saída literal da view).
> - 🔵 **No código** — está escrito numa query ou regra do repositório; é fato, não palpite.
> - ⚠️ **Inferido** — dedução coerente com as duas anteriores, mas **não confirmada**. Confira antes de usar em produção.
>
> Não confundir com [n8n-migracao-plano.md](n8n-migracao-plano.md): aquele documento descreve um esquema **proposto e diferente** (`torre.combustivel_raw`, `torre.manutencao_raw`, `torre.indicadores_fkm`), que nenhum código consome. Não serve para restaurar nada.

---

## Panorama: quem depende de quê

| Objeto do DW | Consumidor | O que para de funcionar sem ele |
|---|---|---|
| `torre.vw_RelatorioFKM_Combustivel` | [`src/extrair_dados_bluefleet.py`](../src/extrair_dados_bluefleet.py) → `dados/entrada/Combustivel MMAA.xlsx` | **O fechamento mensal inteiro** — é a entrada de combustível de todas as etapas 2 a 7 |
| `torre.gold_truckpag_combustivel` | [`src/torre_dados.py`](../src/torre_dados.py) `_extrair_combustivel` | PDFs executivos da Torre (mensal e semestral) |
| `torre.gold_truckpag_pedagio` | [`src/torre_dados.py`](../src/torre_dados.py) `_extrair_pedagio` | Seção de pedágio dos PDFs da Torre |
| `torre.email_gritsch_filiais` | [`src/enviar_emails.py`](../src/enviar_emails.py) | Envio dos FKMs às filiais |

Manutenção e frota **não** vêm do DW (são SQL Server / Bluefleet) e seguem funcionando.

---

## 1. `torre.vw_RelatorioFKM_Combustivel`

O objeto mais crítico: é a face "relatório FKM" dos abastecimentos TruckPag, com nomes de coluna em português, com espaços e maiúsculas (por isso toda referência a ela no código vem entre aspas duplas).

### Como é consumida (🔵)

```sql
SELECT *
FROM torre.vw_RelatorioFKM_Combustivel
WHERE "Data da transacao" >= '2026-08-01' AND "Data da transacao" < '2026-09-01'
  AND "Status"   = 'APROVADA'
  AND "Servico"  = 'ABASTECIMENTO'
ORDER BY "Data da transacao" DESC, "Transacao" DESC;
```

O script salva o resultado em `dados/entrada/Combustivel MMAA.xlsx` **descartando `Status` e `Servico`** — daí a view ter 22 colunas e o arquivo, 20.

### Contrato de colunas

| # | Coluna | Tipo (✅) | Semântica | Usada pelo código? |
|---|---|---|---|---|
| 1 | `Cliente` | text | Constante `'TRANSPORTES GRITSCH'` na amostra inteira ✅ | não |
| 2 | `Transacao` | bigint | ID da transação na TruckPag. **Único em 5.200/5.200 linhas ✅ — é a chave natural** | sim (ordenação, auditoria) |
| 3 | `Data da transacao` | date | Data do abastecimento (sem hora) | sim — é o filtro de período |
| 4 | `Hora da transacao` | text `'HH:MM'` ✅ | Hora separada, como texto | não |
| 5 | `Estabelecimento` | text | `'REDE - POSTO 0182-00 - REGIONAL'` ✅ | sim (ranking de postos) |
| 6 | `Estado` | char(2) | UF do posto — 13 UFs na amostra ✅ | sim |
| 7 | `Cidade` | text | Cidade do posto | sim |
| 8 | `Placa` | text | **Sem hífen e em maiúscula** (`UBR9B09`) — 0 ocorrências de hífen em 5.200 ✅. Difere do Bluefleet, que grava `SFA-0J40` | sim (chave de tudo) |
| 9 | `Modelo` | text | Modelo do veículo no cadastro TruckPag | sim |
| 10 | `Ano` | int | Ano-modelo | não |
| 11 | `Motorista` | text | Nome do motorista (vem com espaço à direita ✅) | não |
| 12 | `Hodometro/Horimetro` | int | Odômetro **desta** transação | sim |
| 13 | `Hodometro/Horimetro anterior` | int | Odômetro da transação anterior da mesma placa | sim |
| 14 | `Percorrido` | int | **Derivada: `Hodometro/Horimetro - Hodometro/Horimetro anterior`, confere em 5.200/5.200 ✅.** Pode ser negativa (13 casos ✅) — a view não trata odômetro digitado errado | pouco |
| 15 | `Litragem` | numeric(?,3) ✅ | Litros abastecidos | sim |
| 16 | `Combustivel` | text | 8 valores na amostra ✅: `Diesel S10`, `Diesel S10 Aditivado`, `Diesel Aditivado`, `Gasolina Comum`, `Gasolina Aditivada`, `Alcool Comum`, `Alcool Aditivado`, `Arla 32` — **sem acento em "Alcool"** | sim |
| 17 | `Preco` | numeric(?,3) ✅ | Preço por litro | sim |
| 18 | `Valor total` | numeric(?,2) | **Derivada: `round(Litragem * Preco, 2)`, confere em 5.200/5.200 ✅** | sim |
| 19 | `Garagem` | text | Filial da placa no formato `'GRITSCH - XXX'` — 29 valores ✅, com parênteses em `GRITSCH - SAO (PERUS)` e `GRITSCH - CWB (BASE)`. **É por aqui que o pipeline separa as filiais** | sim |
| 20 | `Centro de custo` | text | Campo livre do cadastro TruckPag: **igual à Garagem em só 2.241 de 5.200 linhas ✅**; no resto traz grupo de veículo (`MEDIO`, `PESADO`, `CAMINHAO 10,5TON`), outra filial, ou nulo. **Não é confiável e nenhum código o usa** | não |
| 21 | `Status` | text | Filtrado por `= 'APROVADA'` 🔵 — existem transações não aprovadas na origem | filtro |
| 22 | `Servico` | text | Filtrado por `= 'ABASTECIMENTO'` 🔵 — a base tem outros serviços | filtro |

### Grão

Uma linha por **transação** (não por veículo/dia). A mesma placa, no mesmo minuto e no mesmo posto, gera linhas separadas para Diesel e para Arla — cada uma com seu `Transacao` ✅.

### Relação com a `gold_truckpag_combustivel` (⚠️)

As duas descrevem o mesmo universo (abastecimentos TruckPag) com formatos diferentes: a view em português para o relatório FKM, a gold em `snake_case` para a Torre. O mais provável é que **a view seja construída sobre a gold** — as garagens têm formato idêntico e as duas filtram serviço/estorno. Mapeamento coerente com o observado:

| View (português) | Gold (snake_case) |
|---|---|
| `Data da transacao` | `data` |
| `Placa` | `placa` |
| `Valor total` | `valor` |
| `Litragem` | `litragem` |
| `Preco` | `preco_unitario` |
| `Combustivel` | `nome_combustivel` |
| `Hodometro/Horimetro` | `hodometro` |
| `Garagem` | `garagem` |
| `Status = 'APROVADA'` | `transacao_estornada = false` |
| `Servico = 'ABASTECIMENTO'` | `servico = 'ABASTECIMENTO'` |

`Hodometro/Horimetro anterior` e `Percorrido` **não existem na gold** — o `torre_dados.py` recalcula o percorrido por `diff()` do hodômetro. Ou seja: se a view for reconstruída sobre a gold, essas duas colunas precisam sair de uma janela `LAG(hodometro) OVER (PARTITION BY placa ORDER BY data, hodometro)`.

### DDL de reconstrução (⚠️ — colunas e tipos conferidos, origem inferida)

```sql
CREATE OR REPLACE VIEW torre.vw_RelatorioFKM_Combustivel AS
WITH base AS (
    SELECT
        'TRANSPORTES GRITSCH'::text            AS "Cliente",
        g.transacao                            AS "Transacao",
        g.data                                 AS "Data da transacao",
        to_char(g.hora, 'HH24:MI')             AS "Hora da transacao",
        g.estabelecimento                      AS "Estabelecimento",
        g.uf                                   AS "Estado",
        g.cidade                               AS "Cidade",
        upper(replace(g.placa, '-', ''))       AS "Placa",
        g.modelo                               AS "Modelo",
        g.ano                                  AS "Ano",
        g.motorista                            AS "Motorista",
        g.hodometro                            AS "Hodometro/Horimetro",
        LAG(g.hodometro) OVER (PARTITION BY g.placa ORDER BY g.data, g.hodometro)
                                               AS "Hodometro/Horimetro anterior",
        g.litragem                             AS "Litragem",
        g.nome_combustivel                     AS "Combustivel",
        g.preco_unitario                       AS "Preco",
        round(g.litragem * g.preco_unitario, 2) AS "Valor total",
        g.garagem                              AS "Garagem",
        g.centro_custo                         AS "Centro de custo",
        CASE WHEN g.transacao_estornada THEN 'ESTORNADA' ELSE 'APROVADA' END AS "Status",
        g.servico                              AS "Servico"
    FROM torre.gold_truckpag_combustivel g
)
SELECT b.*,
       (b."Hodometro/Horimetro" - b."Hodometro/Horimetro anterior") AS "Percorrido"
FROM base b;
```

> A ordem das colunas importa pouco (o código lê por nome), mas os **nomes têm de bater exatamente**, incluindo espaços, barras e maiúsculas.

---

## 2. `torre.gold_truckpag_combustivel`

### Como é consumida (🔵) — [`torre_dados.py:400`](../src/torre_dados.py#L400)

```sql
SELECT data, placa, valor, litragem, preco_unitario, grupo_combustivel,
       nome_combustivel, garagem, hodometro
FROM torre.gold_truckpag_combustivel
WHERE servico = 'ABASTECIMENTO' AND transacao_estornada = false
  AND data >= '{inicio}' AND data < '{fim}'
```

### Contrato de colunas

| Coluna | Tipo | Semântica |
|---|---|---|
| `data` | date/timestamp | Convertida com `pd.to_datetime`; o mês sai de `data.dt.month` 🔵 |
| `placa` | text | Chave de agrupamento; o código faz `groupby("placa")` sem normalizar, então **precisa vir já sem hífen** ⚠️ |
| `valor` | numeric | Valor total da transação |
| `litragem` | numeric | Litros |
| `preco_unitario` | numeric | Preço por litro |
| `grupo_combustivel` | text | **Categoria grossa.** Valores exatos exigidos pelo `ROTULO_COMBUSTIVEL` 🔵: `Diesel`, `Gasolina`, `Álcool` (**com acento**), `Arla`. Qualquer outro valor some do PDF |
| `nome_combustivel` | text | **Nome detalhado** — os mesmos 8 valores da coluna `Combustivel` da view ✅ (`Alcool` sem acento aqui). Usado por `startswith('DIESEL S10')` após `.upper()` 🔵, que casa com `Diesel S10` e `Diesel S10 Aditivado` |
| `garagem` | text | `'GRITSCH - XXX'`; vira filial por `_limpar_filial()` (corta tudo antes do primeiro `-` e joga para maiúscula) 🔵 |
| `hodometro` | numeric | Base do KM rodado |
| `servico` | text | Filtro `= 'ABASTECIMENTO'` |
| `transacao_estornada` | **boolean** | Filtro `= false` — comparação com `false`, então é booleano de verdade, não texto 🔵 |

### Regras de negócio que vivem no código, não na tabela (🔵)

O `percorrido` (KM rodado) **não é coluna** — é calculado em [`torre_dados.py:417`](../src/torre_dados.py#L417):

```python
df = df.sort_values(["placa", "data", "hodometro"])
df["percorrido"] = df.groupby("placa")["hodometro"].diff().fillna(0)
# zera o percorrido quando o dado é implausível:
#   - negativo (odômetro digitado errado / troca de veículo)
#   - acima de 50.000 km entre abastecimentos (LIMITE_PERCORRIDO)
#   - com mais de 45 dias de intervalo (LIMITE_DIAS_GAP)
```

Isso importa na reconstrução: a gold guarda o **estado bruto** (hodômetro como veio da TruckPag, sem saneamento), e a limpeza é responsabilidade do consumidor.

### Atenção com os tipos: a gold provavelmente guardava tudo como texto (⚠️)

Um diagnóstico que existiu no repositório e foi apagado no commit `636b9e8` (`tools/diagnostico_cobertura_b1.py`, recuperável com `git show 636b9e8^:tools/diagnostico_cobertura_b1.py`) consultava a gold assim:

```sql
SELECT data::date AS dia,
       COUNT(*), COUNT(DISTINCT placa),
       SUM(valor::numeric), SUM(litragem::numeric)
FROM torre.gold_truckpag_combustivel
WHERE servico = 'ABASTECIMENTO' AND transacao_estornada = false
```

Os casts explícitos `valor::numeric`, `litragem::numeric` e `data::date` indicam que **`valor`, `litragem` e `data` eram colunas de texto** — típico de ingestão bruta que grava tudo como veio da origem. O `torre_dados.py` reforça isso: ele aplica `pd.to_numeric(..., errors="coerce")` em `valor`, `litragem`, `preco_unitario` e `hodometro` depois de ler 🔵. Já `transacao_estornada` é comparado com `false` sem cast, então esse é boolean de verdade.

Ou seja: existem dois caminhos válidos de reconstrução — recriar a tabela **tipada** (o DDL abaixo, mais correto) ou **fiel ao original** (colunas `TEXT`, exceto `transacao_estornada`). Se optar pela tipada, revalide os consumidores: nada quebra, porque o Python já converte de qualquer jeito.

### DDL de reconstrução (⚠️)

```sql
CREATE TABLE IF NOT EXISTS torre.gold_truckpag_combustivel (
    transacao            BIGINT PRIMARY KEY,
    data                 DATE NOT NULL,
    hora                 TIME,
    placa                VARCHAR(10) NOT NULL,      -- sem hífen, maiúscula
    modelo               VARCHAR(120),
    ano                  INTEGER,
    motorista            VARCHAR(200),
    estabelecimento      VARCHAR(200),
    cidade               VARCHAR(120),
    uf                   CHAR(2),
    litragem             NUMERIC(12,3),
    preco_unitario       NUMERIC(12,3),
    valor                NUMERIC(14,2),
    grupo_combustivel    VARCHAR(20),               -- Diesel | Gasolina | Álcool | Arla
    nome_combustivel     VARCHAR(40),               -- Diesel S10, Arla 32, ...
    hodometro            NUMERIC(12,0),
    garagem              VARCHAR(60),               -- 'GRITSCH - XXX'
    centro_custo         VARCHAR(120),
    servico              VARCHAR(40),               -- ABASTECIMENTO, ...
    transacao_estornada  BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS ix_gold_comb_data  ON torre.gold_truckpag_combustivel (data);
CREATE INDEX IF NOT EXISTS ix_gold_comb_placa ON torre.gold_truckpag_combustivel (placa, data);
```

Derivação do `grupo_combustivel` a partir do nome (coerente com os 8 valores observados):

```sql
CASE
  WHEN nome_combustivel ILIKE 'Diesel%'   THEN 'Diesel'
  WHEN nome_combustivel ILIKE 'Gasolina%' THEN 'Gasolina'
  WHEN nome_combustivel ILIKE 'Alcool%'   THEN 'Álcool'   -- destino COM acento
  WHEN nome_combustivel ILIKE 'Arla%'     THEN 'Arla'
END
```

---

## 3. `torre.gold_truckpag_pedagio`

### Como é consumida (🔵) — [`torre_dados.py:545`](../src/torre_dados.py#L545)

```sql
SELECT data, placa, valor, operadora, garagem, filial_nome,
       cidade_posto, uf_posto
FROM torre.gold_truckpag_pedagio
WHERE data >= '{inicio}' AND data < '{fim}'
```

Sem filtro de serviço nem de estorno — a tabela é **só de pedágio** e o consumidor assume que tudo que está lá é válido.

### Contrato de colunas

| Coluna | Tipo | Semântica |
|---|---|---|
| `data` | date/timestamp | Data da passagem |
| `placa` | text | Placa (mesmo formato da gold de combustível) |
| `valor` | numeric | Valor da passagem |
| `operadora` | text | **Praça de pedágio completa**, no formato `'CONCESSIONÁRIA - RODOVIA - KM ...'`. O código extrai a concessionária pegando o texto antes do **primeiro `' - '`** 🔵 (`_concessionaria`): `'EPR IGUACU - BR 277 - KM 123'` → `'EPR IGUACU'`. **Esse formato precisa ser preservado**, senão o ranking de concessionárias do PDF quebra |
| `garagem` | text | `'GRITSCH - XXX'` — é daqui que sai a filial 🔵 |
| `filial_nome` | text | Nome da filial; **lido na query mas nunca usado** — o código prefere derivar de `garagem` 🔵 |
| `cidade_posto` | text | Cidade da praça (top cidades por concessionária no PDF) |
| `uf_posto` | char(2) | UF da praça (top UFs por concessionária) |

### Grão (🔵)

**Uma linha por passagem.** O KPI "Número de passagens pedágio" é literalmente `len(df_ped)` — se o grão virar agregado, o indicador fica errado sem dar erro.

### DDL de reconstrução (⚠️)

```sql
CREATE TABLE IF NOT EXISTS torre.gold_truckpag_pedagio (
    transacao     BIGINT PRIMARY KEY,
    data          DATE NOT NULL,
    placa         VARCHAR(10) NOT NULL,
    valor         NUMERIC(14,2),
    operadora     VARCHAR(200),   -- 'CONCESSIONARIA - RODOVIA - KM ...'
    garagem       VARCHAR(60),    -- 'GRITSCH - XXX'
    filial_nome   VARCHAR(120),
    cidade_posto  VARCHAR(120),
    uf_posto      CHAR(2)
);
CREATE INDEX IF NOT EXISTS ix_gold_ped_data ON torre.gold_truckpag_pedagio (data);
```

---

## 4. `torre.email_gritsch_filiais`

A mais simples e a única **100% reconstruível** com o que existe hoje.

### Como é consumida (🔵) — [`enviar_emails.py:133`](../src/enviar_emails.py#L133)

```sql
SELECT filial_operacional, email_destino, email_cc
FROM torre.email_gritsch_filiais
WHERE ativo = TRUE
ORDER BY id ASC
```

### Contrato de colunas

| Coluna | Tipo | Semântica |
|---|---|---|
| `id` | serial | Só define a **ordem de disparo** dos e-mails 🔵 |
| `filial_operacional` | text | `'GRITSCH - XXX'`. **Não é só rótulo: é usado para localizar a pasta** `Dados Tratados/[Mês Ano]/[filial_operacional]/` de onde saem os anexos 🔵. Tem de bater exatamente com o nome da pasta gerada pelo fechamento |
| `email_destino` | text | Um ou vários e-mails **na mesma string**; o código aceita `;` e `,` como separador (faz `replace(",", ";").split(";")`) 🔵. Vazio/nulo → a filial é pulada com aviso |
| `email_cc` | text | Idem, para cópia |
| `ativo` | boolean | Filtro `= TRUE` |

### Fonte para repopular

`dados/emails_filiais.csv` — 29 filiais, com o mapeamento `Filial → filial_operacional`, `Email → email_destino`, `Cc → email_cc`. **Mas o CSV não é um drop-in limpo**, tem 3 linhas malformadas (validadas em 2026-09-04):

| Linha | Problema |
|---|---|
| `GRITSCH - CSC` (Cascavel) | Vírgula separando dois e-mails empurrou os campos: virou 6 colunas, e o Cc começa com o texto literal `"Email jefferson.silva@..."` |
| `GRITSCH - PBC` (Pato Branco) | Só 4 colunas — falta o `Responsavel`, então os e-mails estão deslocados uma coluna à esquerda |
| `GRITSCH - POA` (Porto Alegre) | 6 colunas — `"Moises"` ficou num campo solto, separado do e-mail dele |

O cabeçalho também vem sujo (`Cc;;;`). Vale corrigir essas 3 linhas à mão **antes** de gerar os INSERTs.

### DDL de reconstrução (⚠️ na PK, ✅ no resto)

```sql
CREATE TABLE IF NOT EXISTS torre.email_gritsch_filiais (
    id                  SERIAL PRIMARY KEY,
    filial_operacional  VARCHAR(60) NOT NULL,
    email_destino       TEXT,
    email_cc            TEXT,
    ativo               BOOLEAN NOT NULL DEFAULT TRUE
);
```

---

## 5. Como o DW era alimentado — e por que as views não estão aqui

**As definições das views nunca existiram neste repositório.** Isso foi verificado em todo o histórico do git (não só no estado atual):

| Busca em `git log --all -S` | Ocorrências |
|---|---|
| `to_sql` (gravação via pandas) | 0 commits |
| `execute_values`, `copy_from`, `psycopg2.extras` (bulk insert) | 0 commits |
| `CREATE OR REPLACE VIEW` | 0 commits |
| `INSERT INTO torre` | 1 commit — e é só o texto do [n8n-migracao-plano.md](n8n-migracao-plano.md) |

Todo acesso ao PostgreSQL no código é **somente leitura** (`pd.read_sql` e `cursor.execute` de `SELECT`). Este repositório é consumidor do DW, nunca produtor.

### O que se sabe sobre o processo original (🔵)

1. **Existia um ETL em Python, fora deste repositório.** O objetivo declarado do [n8n-migracao-plano.md](n8n-migracao-plano.md) é *"migrar a criação e população das tabelas do Data Warehouse **do código Python** para workflows no n8n"* — ou seja, na época em que o plano foi escrito havia um código Python que criava e populava o DW, e ele nunca esteve versionado aqui. Scripts antigos deste repositório referenciam caminhos como `/home/gabriel/Projetos/codigo-FKM/`, uma máquina Linux do mantenedor original (Gabriel Nardino) — provável lugar onde esse ETL vivia.
2. **A carga era periódica e podia falhar em dias isolados.** O `tools/diagnostico_cobertura_b1.py` (apagado no commit `636b9e8`, recuperável com `git show 636b9e8^:tools/diagnostico_cobertura_b1.py`) existia justamente para *"verificar dia a dia se há transações de combustível e pedágio no DW"* e *"identificar furos na coleta"*, classificando cada mês como `SEM DADOS` / `PARCIAL` / `COMPLETO` e listando os dias sem transação, ignorando domingos. Isso só faz sentido para uma ingestão diária automática, que de fato falhava às vezes — e o título ("Backfill B1") mostra que houve recarga retroativa de janeiro a junho/2026.
3. **A nomenclatura `gold_` indica arquitetura medalhão.** Provavelmente havia camadas `bronze`/`silver` (ou equivalentes) no mesmo banco, alimentadas pela TruckPag e transformadas até a `gold` — nenhuma delas referenciada por este repositório, então não sabemos os nomes.
4. **O plano de n8n nunca foi executado.** As tabelas que ele propõe (`torre.combustivel_raw`, `torre.manutencao_raw`, `torre.indicadores_fkm`, `torre.fkm_resumo`, `torre.filiais`…) não são consumidas por nenhuma linha de código, e o consumo real continua apontando para `gold_truckpag_*` e `vw_RelatorioFKM_Combustivel`. Era um plano futuro, com um modelo de dados diferente do que estava em produção.
5. **Onde o pipeline rodava não está documentado.** O [ACESSOS_CREDENCIAIS.md](ACESSOS_CREDENCIAIS.md) já registrava como pendência: *"Confirmar quem administra o driver ODBC / a máquina onde o pipeline roda hoje (agendado via cron/Task Scheduler? Rodado manualmente?) — isto não foi encontrado em nenhum arquivo do repositório"*.

### Onde a definição real das views ainda pode estar

Em ordem de probabilidade:

1. **Backup do PostgreSQL** — um `pg_dump` do banco `dw` traz o `CREATE VIEW` exato. Vale perguntar a quem administra o servidor `192.168.0.37` se há dump, snapshot de VM, ou volume Docker preservado.
2. **O próprio servidor** — se a máquina existe e só o serviço caiu, o `PGDATA` pode estar intacto. Antes de recriar qualquer coisa, confirme se o banco está perdido de fato ou só inacessível (o erro atual é *connection timed out*, que também acontece com VPN/firewall).
3. **A instância de n8n**, se o time de dados chegou a montar workflows de leitura/escrita nesse banco — as queries ficam salvas dentro dos nós.
4. **A máquina do mantenedor original**, onde vivia o ETL em Python.
5. **A TruckPag** — a origem dos dados. Mesmo sem o DW, o histórico de abastecimento e pedágio pode ser reexportado do portal deles e recarregado nas tabelas recriadas.

## 6. De onde vêm os dados para repopular

| Objeto | Fonte para recarregar | Situação |
|---|---|---|
| `email_gritsch_filiais` | `dados/emails_filiais.csv` | ✅ disponível, precisa da limpeza das 3 linhas |
| `vw_RelatorioFKM_Combustivel` | Export da TruckPag, ou a própria gold se ela for restaurada | ⚠️ depende de acesso à TruckPag |
| `gold_truckpag_combustivel` | Export da TruckPag | ⚠️ idem |
| `gold_truckpag_pedagio` | Export de pedágio da TruckPag | ⚠️ idem |

**O que existe de dado no repositório:** só agosto/2026, em `dados/entrada/Combustivel 0826.xlsx` (5.200 abastecimentos, já filtrados por `APROVADA` + `ABASTECIMENTO`). Serve para recriar a view e validar o formato, **não** para restaurar o histórico. Não há nenhuma cópia local de pedágio — `dados/cache/*.pkl`, que guardaria os dados brutos da Torre, não existe nesta máquina.

**Não vieram do DW e estão intactos:** `dbo.torre_vw_FechamentoManutencao`, `dbo.Veiculos`, `dbo.LancamentosComNaturezas` e `dbo.NotasFiscais` (SQL Server / Bluefleet). A tabela `dbo.Abastecimentos` do SQL Server *parece* uma alternativa para combustível, mas cobre só 13/06/2025 a 31/07/2025 (5.056 linhas) — é uma carga pontual antiga, não substitui a TruckPag.

## 7. Enquanto o DW não volta

O fechamento **não depende do DW depois da etapa 1**: as etapas 2 a 7 leem os `.xlsx` de `dados/entrada/`. Com os três arquivos de agosto/2026 já ali, dá para rodar resumos, manutenção, frota, compra direta, KPIs e auditoria normalmente. Ficam bloqueados: gerar o combustível de um **mês novo**, os PDFs executivos da Torre e o envio de e-mails.
