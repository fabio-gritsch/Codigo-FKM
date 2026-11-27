# 🚚 Guia Passo a Passo — Fechamento FKM

> Guia operacional em linguagem simples, para quem vai **executar** o fechamento sem
> precisar entender o código. Para o detalhe técnico de cada etapa, veja
> [`docs/RUNBOOK_OPERACIONAL.md`](docs/RUNBOOK_OPERACIONAL.md). Para arquitetura e
> decisões de projeto, veja [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).
>
> **Versão navegável (com botões de copiar e checklist):**
> https://claude.ai/code/artifact/e57f8ba6-1ce1-4456-a4f7-af9ffb3d104a

---

## Antes de tudo: o ambiente está pronto?

O ambiente desta máquina foi configurado e testado em **02/09/2026**:

| Conexão | Status | Detalhe |
| :--- | :--- | :--- |
| Bluefleet (SQL Server 2019) | ✅ | Frota e manutenção |
| DW Torre (PostgreSQL 18.1) | ✅ | Combustível e destinatários — usuário `admin` |
| SMTP (Google Workspace) | ✅ | `smtp.gmail.com:587`, senha de app de 16 caracteres |

Se você está numa **máquina nova**, faça primeiro a instalação descrita no
[`README.md`](README.md#%EF%B8%8F-configuração-inicial-do-ambiente) e crie o `.env`
com as credenciais.

---

## Os 7 passos

Os passos **1 a 5** são a rotina de todo mês. Os passos **6 e 7** entram quando fizer
sentido — o PDF semestral não roda todo mês.

---

### Passo 1 — Abrir o terminal e ativar o ambiente

**Quando:** todo dia que for mexer no sistema. Leva 10 segundos.

Abra o PowerShell dentro da pasta do projeto. No VS Code: menu **Terminal → Novo Terminal**.

```powershell
.\.venv\Scripts\activate
```

Deu certo quando aparece `(.venv)` no início da linha. **Sem isso nada funciona** — o
Windows não encontra as bibliotecas e você recebe `ModuleNotFoundError`.

> **Se o Windows bloquear com "execução de scripts desabilitada":** é a política de
> segurança padrão. Libere uma vez, só para o seu usuário, e repita o comando acima:
>
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

---

### Passo 2 — Revisar as exceções de placas

**Quando:** antes de cada fechamento. **É o passo mais importante do mês.**

O arquivo [`src/filial_mapping.py`](src/filial_mapping.py) tem uma lista de placas
forçadas para uma filial específica, ignorando a regra automática. Ela deveria ser
esvaziada a cada mês — mas na prática vem acumulando.

> ⚠️ **Situação em 02/09/2026: 36 exceções cadastradas.**
> **21 delas estão marcadas como Julho/2026** e o fechamento é de Agosto. Se uma placa
> voltou para a filial de origem em agosto e a exceção de julho continuar ali, o
> combustível vai para a filial errada — **sem gerar erro nenhum**. O número sai errado
> e ninguém percebe. Não existe teste automatizado que pegue isso.

| Bloco | Quantas | O que fazer |
| :--- | :--- | :--- |
| `EXCECOES_FORCADAS` — marcadas Julho/2026 | 21 | Conferir uma a uma. Provavelmente remover. |
| `EXCECOES_FORCADAS` — marcadas Agosto/2026 | 12 | Transferências de POA para Santa Maria (RIA). Manter. |
| `EXCECOES_FORCADAS` — sem mês no comentário | 3 | Duas de Sinop, uma de Rondonópolis. Confirmar se são permanentes. |
| `EXCECOES_MANUTENCAO` | 3 | Todas de Julho/2026. Conferir. |

Antes de apagar qualquer linha, pergunte ao responsável pela filial se aquele veículo
continua rodando lá. Na dúvida, **mantenha e anote a dúvida** — remover uma exceção
ainda válida erra tanto quanto deixar uma vencida.

---

### Passo 3 — Rodar o fechamento

**Quando:** uma vez no início do mês. Leva alguns minutos.

```powershell
python fechar_mes.py
```

Executa seis etapas em sequência e **para na primeira que falhar**:

1. Extrai frota e manutenção do Bluefleet, e combustível do DW
2. Gera os resumos de combustível por filial
3. Gera os resumos de manutenção por filial
4. Gera os resumos de frota por filial
5. Injeta a compra direta — diesel e Arla comprados fora da TruckPag
6. Monta o relatório consolidado de KPIs (Excel de 10 abas)

No fim aparece **FECHAMENTO CONCLUÍDO COM SUCESSO** e os arquivos ficam em
`Dados Tratados/[Mês Ano]/`, uma subpasta por filial.

> **É seguro rodar de novo.** O comando só *lê* dos bancos e *escreve* planilhas — não
> altera nada no Bluefleet nem no DW, e não dispara e-mail. Se der erro no meio,
> corrija e rode outra vez.

> **O mês é detectado automaticamente.** O `src/config.py` calcula sempre o mês
> calendário anterior. Só edite manualmente se for reprocessar um mês fora da sequência.

---

### Passo 4 — Enviar as planilhas para as filiais

**Quando:** depois de conferir a saída do passo 3.

Confira antes se a pasta `Dados Tratados/[Mês Ano]/` tem todas as filiais. Só então:

```powershell
python -m src.enviar_emails
```

> ⚠️ **Não existe modo de teste.** Este comando **envia de verdade**, para os 33
> destinatários ativos, assim que você aperta Enter. Não há confirmação nem como
> cancelar depois.

Os destinatários vêm do arquivo `dados/emails_filiais.csv`. Para adicionar, trocar ou
remover um endereço do envio, atualize esse CSV antes de executar o comando.

---

### Passo 5 — Auditar os FKMs que voltarem

**Quando:** conforme os gestores devolvem. Repita quantas vezes precisar.

Salve cada planilha preenchida em `dados/retornados/` e rode:

```powershell
python -m tools.validar_retorno_fkms
```

```powershell
python -m tools.validar_retorno_fkms --filial LDB
```

Compara o preenchimento contra os sistemas oficiais e devolve **APROVADO** ou
**REJEITADO** por filial.

| Verificação | O que pega |
| :--- | :--- |
| Completude da frota | Veículo da filial que ficou de fora do FKM |
| Placas extras | Placa digitada errada ou que não é daquela filial |
| Combustível e Arla | Valor preenchido diferente do abastecimento TruckPag |
| OSs transferidas | Manutenção redirecionada que o gestor destino não declarou |

Rejeitou? Devolva ao gestor com o motivo e rode de novo quando ele corrigir. Só siga
adiante quando não sobrar rejeição pendente.

> **Compra direta é informativo.** O relatório lista quanto cada filial comprou fora da
> TruckPag, mas **não reprova por isso**. Compra direta não tem placa associada no
> financeiro, então não dá para conferir linha a linha — a lista serve para você saber
> de quem cobrar.

---

### Passo 6 — Gerar os PDFs executivos da Torre

**Quando:** o mensal todo mês; o semestral só ao fim de cada bimestre.

**Antes de gerar**, escreva os textos do mês em [`conteudo_mensal.yaml`](conteudo_mensal.yaml)
(e [`conteudo_torre.yaml`](conteudo_torre.yaml) no caso semestral). Os números vêm dos
bancos automaticamente; as análises, observações e ações são escritas à mão. Deixar em
branco gera um PDF com espaços vazios.

```powershell
# PDF mensal — ajuste o número do mês
python -m src.gerar_pdf_mensal --mes 8 --ano 2026

# PDF semestral — só ao fim do bimestre
python -m src.gerar_pdf_torre
```

A primeira geração do mês demora — salva um cache dos bancos em `dados/cache/`. As
seguintes rodam em segundos.

> **Número parece desatualizado?** O primeiro suspeito é sempre o cache. Rode de novo
> acrescentando `--sem-cache` no fim do comando.

---

### Passo 7 — Arquivar o mês

**Quando:** só depois de todo o resto conferido.

```powershell
python -m tools.arquivar_mes
```

Move os arquivos de `dados/entrada/`, `dados/retornados/` e
`Dados Tratados/[Mês Ano]/` para `dados/historico/[Mês Ano]/`. Cada filial
fica com suas planilhas tratadas e o FKM retornado na mesma pasta.

Rode por último. Depois de arquivar, reprocessar o mês exige trazer os arquivos de
volta do histórico.

---

## Checklist de fim de mês

- [ ] Exceções revisadas antes de rodar (as entradas de meses anteriores foram conferidas)
- [ ] Fechamento rodou até o fim, sem erro no meio
- [ ] Todas as filiais presentes em `Dados Tratados/[Mês Ano]/`
- [ ] E-mails enviados aos gestores
- [ ] FKMs validados, nenhuma rejeição pendente
- [ ] PDF mensal gerado e revisado (textos do YAML preenchidos, não genéricos)
- [ ] Mês arquivado em `dados/historico/`
- [ ] Exceções revisadas para o **próximo** mês

---

## Quando algo dá errado

| O que aparece na tela | O que significa e como resolver |
| :--- | :--- |
| `ModuleNotFoundError: No module named 'src'` | O ambiente virtual não está ativo. Volte ao passo 1 e confira o `(.venv)` na linha. |
| `password authentication failed` | Senha do PostgreSQL recusada. Confira o `.env` — o usuário correto é `admin`, uma conta de serviço, não login pessoal. |
| `535 authentication failed` | Login de e-mail recusado. O servidor tem que ser `smtp.gmail.com` na porta `587` — o domínio é Google Workspace. A senha é uma senha de app de 16 caracteres, colada **sem espaços**. |
| `Can't open lib 'ODBC Driver 18'` | Driver do SQL Server ausente. Instale o `msodbcsql18` da Microsoft (precisa de administrador): `winget install --id Microsoft.msodbcsql.18` |
| Arquivo de combustível não encontrado | Normal **antes** do passo 3 — é ele que cria os arquivos. Se aparecer depois, a extração falhou: leia o erro acima na tela. |
| Filial com "SEM GRUPO" ou "SEM MODELO" | O arquivo de frota não foi encontrado em `dados/entrada/`. O processo continua, mas sem os dados reais de frota. |

> **Regra geral:** leia a **primeira** linha de erro, não a última. O Python imprime o
> histórico inteiro, mas a causa costuma estar no topo.

---

## Onde fica cada coisa

| Pasta ou arquivo | Para que serve |
| :--- | :--- |
| `.env` | Senhas dos bancos e do e-mail. Fica só na sua máquina, nunca vai para o Git. |
| [`src/filial_mapping.py`](src/filial_mapping.py) | Exceções de placas — o arquivo do passo 2. |
| [`conteudo_mensal.yaml`](conteudo_mensal.yaml) | Textos e análises do PDF mensal. |
| `dados/entrada/` | Planilhas brutas do mês. Preenchida sozinha pelo passo 3. |
| `dados/retornados/` | Onde você salva os FKMs que os gestores devolvem. |
| `Dados Tratados/[Mês Ano]/` | O resultado: uma subpasta por filial, mais o KPI consolidado. |
| `dados/historico/` | Meses já arquivados. |
