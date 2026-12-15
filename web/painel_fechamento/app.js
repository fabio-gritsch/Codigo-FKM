const estado = {
  dados: null,
  filtro: "TODOS",
  busca: "",
  filialAberta: null,
  pagina: "fechamento",
  contatosDados: null,
  filtroContatos: "TODOS",
  buscaContatos: "",
  editorContato: null,
  operacaoDados: null,
  cobrancasDados: null,
  jobTimer: null,
  custosDados: null,
  custosFilial: null,
  manutencaoDados: null,
};

const $ = (seletor) => document.querySelector(seletor);
const escapeHtml = (valor) => String(valor ?? "")
  .replaceAll("&", "&amp;")
  .replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;")
  .replaceAll('"', "&quot;")
  .replaceAll("'", "&#039;");

const dinheiro = (valor) => new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
}).format(Number(valor || 0));

const numero = (valor) => new Intl.NumberFormat("pt-BR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
}).format(Number(valor || 0));

function dataHora(valor) {
  if (!valor) return "—";
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(valor));
}

function dataHoraCompleta(valor) {
  if (!valor) return "—";
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(valor));
}

const rotuloStatus = {
  APROVADO: "Aprovado",
  REJEITADO: "Com erros",
  AGUARDANDO: "Aguardando",
};

function statusPill(status) {
  return `<span class="status-pill status-${status}">${rotuloStatus[status]}</span>`;
}

function totalPendencias(filial) {
  const p = filial.pendencias;
  return p.divergencias.length + p.placas_faltantes.length + p.placas_extras.length + p.outros.length;
}

function resumoPendencias(filial) {
  if (filial.status === "AGUARDANDO") {
    if (filial.origem_conjunta) {
      return { principal: "Aguardando retorno conjunto", meta: `O FKM de ${filial.origem_conjunta_nome} cobre esta filial` };
    }
    if (!filial.retorno_exigido) {
      return { principal: "Retorno não recebido", meta: "Acompanhada sem cobrança automática" };
    }
    return { principal: "Retorno não recebido", meta: "Aguardando arquivo na pasta" };
  }
  if (filial.status === "APROVADO") {
    const compra = filial.compra_direta.total > 0 ? ` · compra direta ${dinheiro(filial.compra_direta.total)}` : "";
    return { principal: "Sem divergências", meta: `Pronto para fechamento${compra}` };
  }
  const quantidade = totalPendencias(filial);
  const valores = [];
  if (filial.pendencias.falta_declarar > 0) valores.push(`falta ${dinheiro(filial.pendencias.falta_declarar)}`);
  if (filial.pendencias.declarado_a_mais > 0) valores.push(`a mais ${dinheiro(filial.pendencias.declarado_a_mais)}`);
  return {
    principal: `${quantidade} ${quantidade === 1 ? "pendência" : "pendências"}`,
    meta: valores.join(" · ") || `${filial.erros.length} ${filial.erros.length === 1 ? "erro identificado" : "erros identificados"}`,
  };
}

function renderMetricas() {
  const r = estado.dados.resumo;
  const filiais = estado.dados.filiais;
  const acompanhadas = filiais.length;
  const entregues = filiais.filter((item) => item.entregue).length;
  const aprovadas = filiais.filter((item) => item.status === "APROVADO").length;
  const rejeitadas = filiais.filter((item) => item.status === "REJEITADO").length;
  const aguardando = filiais.filter((item) => item.status === "AGUARDANDO").length;
  $("#m-esperadas").textContent = acompanhadas;
  $("#m-entregues").textContent = entregues;
  $("#m-aprovadas").textContent = aprovadas;
  $("#m-rejeitadas").textContent = rejeitadas;
  $("#m-aguardando").textContent = aguardando;
  $("#f-todos").textContent = acompanhadas;
  $("#f-aprovadas").textContent = aprovadas;
  $("#f-rejeitadas").textContent = rejeitadas;
  $("#f-aguardando").textContent = aguardando;
  const semCobranca = r.sem_retorno_exigido || [];
  const fora = r.fora_acompanhamento || [];
  $("#escopo-acompanhamento").textContent =
    `${r.filiais_cadastradas} filiais no cadastro · ${r.configuracoes_envio} com envio próprio · `
    + `${acompanhadas} no acompanhamento. ${r.esperadas} filiais entram na regra de cobrança; `
    + `${semCobranca.length} ${semCobranca.length === 1 ? "acompanhada" : "acompanhadas"} sem cobrança automática${semCobranca.length ? ` (${semCobranca.join(", ")})` : ""}.`
    + `${fora.length ? ` Fora da lista nesta competência: ${fora.join(", ")}.` : ""}`;
  $("#periodo").textContent = `${estado.dados.periodo.mes}/${estado.dados.periodo.ano}`;
  $("#progresso-texto").textContent = `${entregues} de ${acompanhadas}`;
  const percentual = acompanhadas ? Math.min(100, (entregues / acompanhadas) * 100) : 0;
  $("#progresso-barra").style.width = `${percentual}%`;
  $("#ultima-atualizacao").textContent = `Atualizado em ${dataHoraCompleta(estado.dados.atualizado_em)}`;
}

function filiaisVisiveis() {
  const termo = estado.busca.trim().toLocaleLowerCase("pt-BR");
  return estado.dados.filiais.filter((filial) => {
    const statusOk = estado.filtro === "TODOS" || filial.status === estado.filtro;
    const buscaOk = !termo || `${filial.nome} ${filial.sigla} ${filial.filial}`.toLocaleLowerCase("pt-BR").includes(termo);
    return statusOk && buscaOk;
  });
}

function renderTabela() {
  const filiais = filiaisVisiveis();
  const corpo = $("#lista-filiais");
  corpo.innerHTML = filiais.map((filial) => {
    const resumo = resumoPendencias(filial);
    const versoes = filial.quantidade_arquivos > 1
      ? `<small>${filial.quantidade_arquivos} versões recebidas</small>`
      : `<small>${filial.entregue ? escapeHtml(filial.arquivo) : "Nenhum arquivo"}</small>`;
    return `
      <tr data-filial="${escapeHtml(filial.filial)}">
        <td>
          <div class="branch-cell">
            <div class="branch-avatar">${escapeHtml(filial.sigla.slice(0, 4))}</div>
            <div class="branch-name"><strong>${escapeHtml(filial.nome)}</strong>${versoes}</div>
          </div>
        </td>
        <td><div class="delivery ${filial.entregue ? "yes" : ""}"><span class="delivery-dot"></span>${filial.entregue ? "Recebido" : "Pendente"}</div></td>
        <td>${statusPill(filial.status)}</td>
        <td><div class="pending-main ${filial.status === "REJEITADO" ? "money-alert" : ""}">${escapeHtml(resumo.principal)}</div><div class="pending-meta">${escapeHtml(resumo.meta)}</div></td>
        <td class="date-cell">${dataHora(filial.modificado_em)}</td>
        <td><button class="open-button" type="button" data-abrir="${escapeHtml(filial.filial)}" aria-label="Ver ${escapeHtml(filial.nome)}">›</button></td>
      </tr>`;
  }).join("");
  $("#vazio").hidden = filiais.length > 0;
  $("#carregando").hidden = true;
  corpo.querySelectorAll("tr").forEach((linha) => {
    linha.addEventListener("click", () => abrirDrawer(linha.dataset.filial));
  });
}

function renderDesconhecidos() {
  const itens = estado.dados.arquivos_desconhecidos || [];
  $("#alerta-desconhecidos").hidden = itens.length === 0;
  $("#lista-desconhecidos").innerHTML = itens.map((item) => `
    <div class="unknown-file"><strong>${escapeHtml(item.arquivo)}</strong> · ${escapeHtml(item.filial)} · ${item.erros.length} erro(s)</div>
  `).join("");
}

function tabelaDivergencias(divergencias) {
  if (!divergencias.length) return "";
  return `<section class="detail-section">
    <h3>Corrigir na planilha</h3>
    <p>Valores comparados com as fontes oficiais do fechamento.</p>
    ${divergencias.map((grupo) => `
      <div class="correction-card">
        <h4>${escapeHtml(grupo.placa)}</h4>
        <table class="mini-table">
          <thead><tr><th>Campo</th><th>No FKM</th><th>Correto</th><th>Ajuste</th></tr></thead>
          <tbody>${grupo.itens.map((item) => {
            const formatar = item.litro ? (v) => `${numero(v)} L` : dinheiro;
            const diferenca = Number(item.oficial) - Number(item.fkm);
            const classe = diferenca >= 0 ? "adjust-positive" : "adjust-negative";
            return `<tr><td>${escapeHtml(item.campo)}</td><td>${formatar(item.fkm)}</td><td>${formatar(item.oficial)}</td><td class="${classe}">${diferenca >= 0 ? "+" : "−"}${formatar(Math.abs(diferenca))}</td></tr>
              ${item.detalhe ? `<tr><td colspan="4">Nota oficial: ${escapeHtml(item.detalhe)}</td></tr>` : ""}`;
          }).join("")}</tbody>
        </table>
      </div>`).join("")}
  </section>`;
}

function listaFaltantes(itens) {
  if (!itens.length) return "";
  return `<section class="detail-section"><h3>Incluir no FKM</h3><p>Veículos da frota que não apareceram no retorno.</p><ul class="item-list">
    ${itens.map((item) => {
      const custos = [];
      if (item.litros || item.valor_comb) custos.push(`${numero(item.litros)} L · ${dinheiro(item.valor_comb)}`);
      if (item.arla) custos.push(`Arla ${dinheiro(item.arla)}`);
      if (item.manutencao) custos.push(`Manutenção ${dinheiro(item.manutencao)}`);
      return `<li><strong>${escapeHtml(item.placa)}</strong> · ${escapeHtml(item.modelo || "Modelo não informado")}<br>${custos.length ? custos.join(" · ") : "Sem custo no mês — incluir a linha zerada."}</li>`;
    }).join("")}
  </ul></section>`;
}

function listaExtras(itens) {
  if (!itens.length) return "";
  return `<section class="detail-section"><h3>Remover do FKM</h3><p>Placas que não pertencem à filial neste fechamento.</p><ul class="item-list">
    ${itens.map((item) => `<li><strong>${escapeHtml(item.placa)}</strong> · ${item.sugestao ? `provável digitação; trocar por ${escapeHtml(item.sugestao)}` : "remover da planilha"}${item.localizacao ? `<br>${escapeHtml(item.localizacao)}` : ""}</li>`).join("")}
  </ul></section>`;
}

function listaMensagens(titulo, descricao, itens) {
  if (!itens.length) return "";
  return `<section class="detail-section"><h3>${escapeHtml(titulo)}</h3><p>${escapeHtml(descricao)}</p><ul class="item-list">${itens.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul></section>`;
}

function compraDireta(filial) {
  const compra = filial.compra_direta;
  if (!compra || compra.total <= 0) return "";
  return `<section class="detail-section"><h3>Compra direta do mês</h3><p>Informativo fora da TruckPag para conferência com a filial.</p>
    <div class="drawer-summary">
      <div class="summary-box"><span>Combustível</span><strong>${dinheiro(compra.combustivel)}</strong></div>
      <div class="summary-box"><span>Arla</span><strong>${dinheiro(compra.arla)}</strong></div>
      <div class="summary-box"><span>Total</span><strong>${dinheiro(compra.total)}</strong></div>
    </div>${compra.placas?.length ? `<p>Placas citadas na NF: ${escapeHtml(compra.placas.join(" · "))}</p>` : ""}</section>`;
}

function historicoVersoes(filial) {
  if (filial.versoes.length <= 1) return "";
  return `<section class="detail-section"><h3>Versões recebidas</h3><p>O painel usa sempre o arquivo modificado mais recentemente.</p><ul class="item-list">
    ${filial.versoes.map((item, indice) => `<li><strong>${indice === 0 ? "Atual · " : ""}${escapeHtml(item.arquivo)}</strong><br>${statusPill(item.status)} · ${dataHoraCompleta(item.modificado_em)} · ${item.erros} erro(s)</li>`).join("")}
  </ul></section>`;
}

function textoResumo(filial) {
  const linhas = [`FKM ${filial.nome} — ${rotuloStatus[filial.status]}`];
  if (!filial.entregue) {
    linhas.push(filial.origem_conjunta
      ? `Aguardando retorno conjunto pelo FKM de ${filial.origem_conjunta_nome}.`
      : "Retorno ainda não recebido.");
    return linhas.join("\n");
  }
  const p = filial.pendencias;
  if (p.falta_declarar) linhas.push(`Falta declarar: ${dinheiro(p.falta_declarar)}`);
  if (p.declarado_a_mais) linhas.push(`Declarado a mais: ${dinheiro(p.declarado_a_mais)}`);
  if (p.divergencias.length) linhas.push(`Placas com valores divergentes: ${p.divergencias.map((item) => item.placa).join(", ")}`);
  if (p.placas_faltantes.length) linhas.push(`Incluir: ${p.placas_faltantes.map((item) => item.placa).join(", ")}`);
  if (p.placas_extras.length) linhas.push(`Remover: ${p.placas_extras.map((item) => item.placa).join(", ")}`);
  p.outros.forEach((item) => linhas.push(`Conferir: ${item}`));
  return linhas.join("\n");
}

function abrirDrawer(chave) {
  const filial = estado.dados.filiais.find((item) => item.filial === chave);
  if (!filial) return;
  estado.filialAberta = chave;
  $("#drawer-sigla").textContent = filial.sigla;
  $("#drawer-title").textContent = filial.nome;
  const p = filial.pendencias;
  let corpo = `<div class="drawer-summary">
    <div class="summary-box"><span>Status</span><strong>${rotuloStatus[filial.status]}</strong></div>
    <div class="summary-box"><span>Falta declarar</span><strong>${dinheiro(p.falta_declarar)}</strong></div>
    <div class="summary-box"><span>Declarado a mais</span><strong>${dinheiro(p.declarado_a_mais)}</strong></div>
  </div>`;

  if (filial.status === "AGUARDANDO") {
    corpo += filial.origem_conjunta
      ? `<section class="detail-section"><h3>Aguardando retorno conjunto</h3><p>O FKM de ${escapeHtml(filial.origem_conjunta_nome)} cobre esta filial. Não é necessário receber um arquivo separado.</p></section>`
      : `<section class="detail-section"><h3>Retorno ainda não recebido</h3><p>Assim que o arquivo .xls ou .xlsx for colocado em dados/retornados, clique em Atualizar e ele aparecerá aqui.</p></section>`;
  } else if (filial.status === "APROVADO") {
    corpo += `<section class="detail-section"><h3>Arquivo aprovado</h3><p>A auditoria não encontrou divergências que impeçam o fechamento.</p><div class="file-meta"><span>${escapeHtml(filial.arquivo)}</span><span>${dataHoraCompleta(filial.modificado_em)}</span></div></section>`;
  } else {
    corpo += tabelaDivergencias(p.divergencias);
    corpo += listaFaltantes(p.placas_faltantes);
    corpo += listaExtras(p.placas_extras);
    corpo += listaMensagens("Conferir à parte", "Pendências que não são apenas ajuste de valor.", p.outros);
  }
  corpo += compraDireta(filial);
  if (p.fundo_fixo.length) {
    corpo += `<section class="detail-section"><h3>Manutenção com fundo fixo</h3><p>Total informado fora das notas oficiais: ${dinheiro(p.total_fundo_fixo)}.</p></section>`;
  }
  corpo += listaMensagens("Avisos", "Não alteram o status da auditoria.", filial.avisos);
  corpo += historicoVersoes(filial);
  if (filial.erros.length) {
    corpo += `<details><summary>Ver mensagens técnicas da auditoria (${filial.erros.length})</summary>${filial.erros.map((erro) => `<div class="raw-message">${escapeHtml(erro)}</div>`).join("")}</details>`;
  }
  corpo += `<div class="drawer-actions"><button class="copy-button" id="copiar-resumo" type="button">Copiar resumo para cobrança</button>${filial.status === "REJEITADO" && !filial.origem_conjunta ? '<button class="primary-button correction-email-button" id="enviar-correcao" type="button">Enviar cobrança por e-mail</button>' : ""}</div>`;
  $("#drawer-conteudo").innerHTML = corpo;
  $("#copiar-resumo").addEventListener("click", async () => {
    await navigator.clipboard.writeText(textoResumo(filial));
    mostrarToast("Resumo copiado.");
  });
  const botaoCorrecao = $("#enviar-correcao");
  if (botaoCorrecao) {
    botaoCorrecao.addEventListener("click", () => enviarCorrecaoEmail(filial, botaoCorrecao));
  }
  $("#drawer-backdrop").hidden = false;
  $("#drawer").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
  document.body.style.overflow = "hidden";
}

async function enviarCorrecaoEmail(filial, botao) {
  const confirmacao = window.prompt(
    `A cobrança real de ${filial.nome} incluirá todas as correções exibidas acima. Digite ENVIAR para confirmar:`,
  );
  if (confirmacao === null) return;
  botao.disabled = true;
  try {
    const retorno = await postJson("/api/correcoes/enviar", {
      filial: filial.filial,
      confirmacao,
    });
    mostrarToast(retorno.mensagem);
  } catch (erro) {
    mostrarToast(erro.message);
  } finally {
    botao.disabled = false;
  }
}

function fecharDrawer() {
  estado.filialAberta = null;
  $("#drawer").classList.remove("open");
  $("#drawer").setAttribute("aria-hidden", "true");
  $("#drawer-backdrop").hidden = true;
  document.body.style.overflow = "";
}

let toastTimer;
function mostrarToast(mensagem) {
  const toast = $("#toast");
  toast.textContent = mensagem;
  toast.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove("show"), 2600);
}

async function carregarDados(forcar = false) {
  const botao = $("#atualizar");
  botao.disabled = true;
  botao.classList.add("loading");
  if (!estado.dados) $("#carregando").hidden = false;
  try {
    const resposta = await fetch(`/api/status?t=${Date.now()}&forcar=${forcar ? 1 : 0}`, { cache: "no-store" });
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.detalhe || dados.erro || "Erro ao atualizar");
    estado.dados = dados;
    renderMetricas();
    renderTabela();
    renderDesconhecidos();
    if (estado.filialAberta) abrirDrawer(estado.filialAberta);
    mostrarToast("Auditoria atualizada.");
  } catch (erro) {
    $("#carregando").innerHTML = `<strong>Não foi possível carregar o painel.</strong><small>${escapeHtml(erro.message)}</small>`;
    mostrarToast("Falha ao atualizar a auditoria.");
  } finally {
    botao.disabled = false;
    botao.classList.remove("loading");
  }
}

const rotuloEntregaContato = {
  NORMAL: "Envio próprio",
  ANEXADA: "Enviada junto",
  SEM_FKM: "Sem FKM",
  SEM_RETORNO: "Sem retorno",
};

const rotuloStatusContato = {
  OK: "Completo",
  PENDENCIA: "Responsável pendente",
  SEM_CADASTRO: "Sem cadastro",
  ESPECIAL: "Regra especial",
};

function mudarPagina(pagina) {
  estado.pagina = ["operacao", "fechamento", "contatos", "custos", "manutencao"].includes(pagina) ? pagina : "operacao";
  $("#pagina-custos").hidden = estado.pagina !== "custos";
  $("#pagina-manutencao").hidden = estado.pagina !== "manutencao";
  $("#pagina-operacao").hidden = estado.pagina !== "operacao";
  $("#pagina-fechamento").hidden = estado.pagina !== "fechamento";
  $("#pagina-contatos").hidden = estado.pagina !== "contatos";
  document.querySelectorAll(".nav-button").forEach((botao) => {
    botao.classList.toggle("active", botao.dataset.pagina === estado.pagina);
  });
  $("#atualizar").hidden = false;
  $(".period-chip").hidden = false;
  history.replaceState(null, "", `#${estado.pagina}`);
  if (estado.pagina === "contatos" && !estado.contatosDados) carregarContatos();
  if (estado.pagina === "fechamento" && !estado.dados) carregarDados();
  if (estado.pagina === "operacao") carregarOperacao(true);
  if (estado.pagina === "custos" && !estado.custosDados) carregarCustos();
  if (estado.pagina === "manutencao" && !estado.manutencaoDados) carregarManutencao();
}

async function carregarManutencao() {
  const periodo = $("#manutencao-periodo").value;
  $("#manutencao-conteudo").textContent = "Carregando relatório…";
  try {
    const resposta = await fetch(`/api/relatorio-manutencao?periodo=${encodeURIComponent(periodo)}&t=${Date.now()}`, { cache: "no-store" });
    const payload = await resposta.json();
    if (!resposta.ok) throw new Error(payload.erro || "Falha ao carregar manutenção");
    const dados = payload.dados;
    estado.manutencaoDados = dados;
    const seletor = $("#manutencao-periodo");
    seletor.innerHTML = payload.periodos.map((item) => `<option value="${escapeHtml(item.chave)}">${escapeHtml(item.nome)}</option>`).join("");
    seletor.value = dados.periodo;
    $("#manutencao-titulo").textContent = `Manutenção · ${dados.nome_periodo}`;
    $("#manutencao-pdf").href = `/api/relatorio-manutencao/pdf?periodo=${encodeURIComponent(dados.periodo)}`;
    const maxFilial = dados.filiais[0]?.valor || 1;
    const filiais = dados.filiais.slice(0, 7).map((item, i) => `<div class="maintenance-bar-row"><span>${String(i + 1).padStart(2, "0")}</span><b>${escapeHtml(nomeFilialCusto(item.nome))}</b><div class="maintenance-bar-track"><i style="width:${Math.max(2, item.valor / maxFilial * 100)}%"></i></div><strong>${dinheiro(item.valor)}</strong></div>`).join("");
    const maiorAcao = dados.acoes.filter((item) => item.categoria === "Redução de orçamento").slice(0, 3);
    const original = dados.acoes.filter((item) => item.categoria === "Redução de orçamento").reduce((s, item) => s + item.original, 0);
    const final = original - dados.reducoes;
    const avisoAcoes = dados.acoes_disponiveis ? "" : `<p class="maintenance-caption">${escapeHtml(dados.aviso_acoes || "Consulta da Torre indisponivel.")}</p>`;
    const mudanca = dados.variacao_pct === null ? "Comparação indisponível" : `${dados.variacao_pct >= 0 ? "+" : ""}${numero(dados.variacao_pct)}%`;
    const comparativo = dados.total_anterior === null ? `<div class="maintenance-no-prior">Sem base de manutenção do mês anterior</div>` : `<div class="maintenance-compare"><div><span>${escapeHtml(dados.periodo_anterior)}</span><b>${dinheiro(dados.total_anterior)}</b><i style="width:${Math.min(100, dados.total_anterior / Math.max(dados.total, dados.total_anterior) * 100)}%"></i></div><div><span>${escapeHtml(dados.periodo)}</span><b>${dinheiro(dados.total)}</b><i style="width:${Math.min(100, dados.total / Math.max(dados.total, dados.total_anterior) * 100)}%"></i></div></div>`;
    const queda = dados.total_anterior !== null && dados.total < dados.total_anterior;
    const destaques = queda
      ? [...dados.aumentos_filiais].reverse().filter((item) => item.diferenca < 0).slice(0, 3)
      : dados.aumentos_filiais.filter((item) => item.diferenca > 0).slice(0, 3);
    const contrapontos = queda
      ? dados.aumentos_filiais.filter((item) => item.diferenca > 0).slice(0, 3)
      : [...dados.aumentos_filiais].reverse().filter((item) => item.diferenca < 0).slice(0, 3);
    $("#manutencao-conteudo").innerHTML = `
      <div class="maintenance-lead ${queda ? "decrease" : ""}">
        <div><p class="eyebrow">O mês em uma leitura</p><span>Custo realizado de manutenção</span><strong>${dinheiro(dados.total)}</strong><p>${dados.lancamentos} ${dados.unidade_media === "lançamento" ? "lançamentos" : "registros de placa"} · ${dados.placas} placas com gasto</p></div>
        <div class="maintenance-lead-side"><span>Variação mensal</span><strong>${escapeHtml(mudanca)}</strong><small>${dados.total_anterior === null ? "Mês anterior ainda sem dados" : `ante ${escapeHtml(dados.periodo_anterior)} · ${dinheiro(dados.total_anterior)}`}</small></div>
      </div>
      <div class="maintenance-story-grid">
        <section class="maintenance-panel"><p class="eyebrow">01 · Evolução</p><h4>O custo subiu ou caiu?</h4><div class="${queda ? "maintenance-decrease" : ""}">${comparativo}</div><p class="maintenance-caption">${dados.total_anterior === null ? "A comparação aparecerá quando houver manutenção do mês anterior." : escapeHtml(dados.comparacao_alerta || "Comparação entre os valores registrados em cada competência.")}</p></section>
        <section class="maintenance-panel"><p class="eyebrow">02 · Preço</p><h4>Quanto custa cada registro?</h4><div class="maintenance-price"><strong>${dinheiro(dados.preco_medio)}</strong><span>média por ${escapeHtml(dados.unidade_media)}</span></div><div class="maintenance-median"><span>Valor central (mediana)</span><b>${dinheiro(dados.preco_mediano)}</b></div><p class="maintenance-caption">A média sobe quando poucos reparos têm valor alto; a mediana ajuda a enxergar o custo típico.</p></section>
      </div>
      <div class="maintenance-story-grid maintenance-story-grid-wide">
        <section class="maintenance-panel"><p class="eyebrow">03 · Concentração</p><h4>Onde o gasto pesa mais?</h4><div class="maintenance-bars">${filiais}</div></section>
        <section class="maintenance-panel maintenance-action-panel"><p class="eyebrow">04 · Controle de preço</p><h4>O que foi feito para reduzir?</h4><div class="maintenance-savings"><span>Redução de orçamentos registrada</span><strong>${dados.acoes_disponiveis ? dinheiro(dados.reducoes) : "Sem dados"}</strong><small>${dados.acoes_disponiveis ? `${dados.reducoes_count} ações com valor original e final` : "Consulta indisponível"}</small></div>${avisoAcoes}<div class="maintenance-budget" ${dados.acoes_disponiveis ? "" : "hidden"}><div><span>Orçamentos originais</span><b>${dinheiro(original)}</b><i style="width:100%"></i></div><div><span>Orçamentos após ação</span><b>${dinheiro(final)}</b><i style="width:${original ? Math.max(2, final / original * 100) : 0}%"></i></div></div><p class="maintenance-caption">${dados.evitado_adiado ? `${dinheiro(dados.evitado_adiado)} em ação evitada/adiada, mostrado à parte.` : ""} As diferenças são estimativas; não são abatidas do custo realizado.</p></section>
      </div>
      ${destaques.length ? `<section class="maintenance-panel maintenance-full"><p class="eyebrow">Leitura da variação</p><h4>${queda ? "Quem puxou a redução" : "Quem puxou o aumento"}</h4><div class="maintenance-cause-list">${destaques.map((item) => `<div><strong>${escapeHtml(nomeFilialCusto(item.filial))}</strong><span>${dinheiro(item.anterior)} → ${dinheiro(item.atual)}</span><b class="${queda ? "saving" : ""}">${queda ? "−" : "+"}${dinheiro(Math.abs(item.diferenca))}</b></div>`).join("")}</div></section>` : ""}
      ${contrapontos.length ? `<details class="maintenance-countermoves"><summary>Ver filiais que ${queda ? "aumentaram" : "reduziram"} o custo</summary><div class="maintenance-cause-list">${contrapontos.map((item) => `<div><strong>${escapeHtml(nomeFilialCusto(item.filial))}</strong><span>${dinheiro(item.anterior)} → ${dinheiro(item.atual)}</span><b class="${queda ? "" : "saving"}">${queda ? "+" : "−"}${dinheiro(Math.abs(item.diferenca))}</b></div>`).join("")}</div></details>` : ""}
      <div class="maintenance-story-grid"><section class="maintenance-panel"><p class="eyebrow">05 · Casos concretos</p><h4>Ações que mudaram o orçamento</h4><div class="maintenance-examples">${maiorAcao.map((item) => `<article><div><b>${escapeHtml(item.placa)} · ${escapeHtml(item.filial)}</b><strong>− ${dinheiro(item.diferenca)}</strong></div><p>${escapeHtml(item.tipo)} · ${escapeHtml(item.servico)}</p><small>${escapeHtml(item.descricao)}</small></article>`).join("") || escapeHtml(dados.aviso_acoes || "Nenhuma ação com valor final informada.")}</div></section>
      <section class="maintenance-panel"><p class="eyebrow">06 · Veículos</p><h4>Placas de maior impacto</h4><div class="maintenance-plates">${dados.placas_top.slice(0, 6).map((item, i) => `<div><span>${i + 1}</span><strong>${escapeHtml(item.placa)}</strong><small>${escapeHtml(nomeFilialCusto(item.filial))}</small><b>${dinheiro(item.valor)}</b></div>`).join("")}</div></section></div>
      <details class="maintenance-all-actions"><summary>Ver todas as ${dados.acoes_count} ações da competência</summary><div>${dados.acoes.map((item) => `<article><div><strong>${escapeHtml(item.placa)} · ${escapeHtml(item.filial)}</strong><b>${dinheiro(item.diferenca)}</b></div><p>${escapeHtml(item.tipo)} · ${escapeHtml(item.servico)} · ${escapeHtml(item.descricao)}</p><small>${dinheiro(item.original)} → ${dinheiro(item.final)} · ${escapeHtml(item.categoria)}</small></article>`).join("") || escapeHtml(dados.aviso_acoes || "Nenhuma ação preenchida.")}</div></details>
      <p class="maintenance-source">${escapeHtml(dados.fonte_manutencao)} · Ações: ${escapeHtml(dados.fonte_acoes)}, competência ${escapeHtml(dados.periodo)}. ${escapeHtml(dados.observacao)} ${escapeHtml(dados.aviso_acoes || "")}</p>`;
  } catch (erro) {
    $("#manutencao-conteudo").textContent = erro.message;
  }
}

async function carregarCustos(periodo = $("#custos-periodo").value) {
  try {
    const resposta = await fetch(`/api/custos?periodo=${encodeURIComponent(periodo)}&t=${Date.now()}`, { cache: "no-store" });
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.erro || "Erro ao carregar custos");
    estado.custosDados = dados;
    estado.custosFilial = null;
    $("#custos-detalhe").hidden = true;
    $("#custos-periodo").innerHTML = dados.periodos.map((item) => `<option value="${escapeHtml(item.chave)}">${escapeHtml(item.nome)}</option>`).join("");
    $("#custos-periodo").value = dados.chave;
    $("#periodo").textContent = dados.periodo.replace(" ", "/");
    renderCustos();
  } catch (erro) {
    $("#custos-fonte").textContent = erro.message;
  }
}

function nomeFilialCusto(filial) {
  return filial.replace(/^GRITSCH\s*-\s*/i, "");
}

function renderCustos() {
  const dados = estado.custosDados;
  if (!dados) return;
  if (!dados.disponivel) {
    $("#custos-fonte").textContent = dados.motivo;
    $("#custos-filiais").innerHTML = "";
    $("#custos-linhas").innerHTML = "";
    return;
  }
  const totais = dados.filiais.reduce((soma, item) => {
    soma.total += item.total; soma.comb += item.combustivel; soma.manut += item.manutencao;
    return soma;
  }, { total: 0, comb: 0, manut: 0 });
  $("#custos-total").textContent = dinheiro(totais.total);
  $("#custos-comb").textContent = dinheiro(totais.comb);
  $("#custos-manut").textContent = dinheiro(totais.manut);
  $("#custos-placas").textContent = dados.placas.length;
  $("#custos-fonte").textContent = `Fonte: ${dados.fonte}. Total por placa inclui combustível e manutenção; compra direta sem placa não entra neste ranking.`;
  renderVariacaoCustos(dados.variacao);
  const busca = $("#busca-custos").value.trim().toLocaleLowerCase("pt-BR");
  const filiaisComPlaca = new Set(dados.placas.filter((item) => item.placa.toLocaleLowerCase("pt-BR").includes(busca)).map((item) => item.filial));
  const filiais = dados.filiais.filter((item) => !busca || item.filial.toLocaleLowerCase("pt-BR").includes(busca) || filiaisComPlaca.has(item.filial));
  const maior = dados.filiais[0]?.total || 1;
  $("#custos-filiais").innerHTML = filiais.map((item, indice) => `<button class="cost-branch ${estado.custosFilial === item.filial ? "selected" : ""}" data-cost-filial="${escapeHtml(item.filial)}" type="button"><span><strong>${indice + 1}. ${escapeHtml(nomeFilialCusto(item.filial))}</strong><b>${dinheiro(item.total)}</b></span><small>${item.na_frota} na frota${item.placas > item.na_frota ? ` · ${item.placas - item.na_frota} com custo fora da relação` : ""} · combustível ${dinheiro(item.combustivel)} · manutenção ${dinheiro(item.manutencao)}</small><i style="width:${Math.max(1, 100 * item.total / maior)}%"></i></button>`).join("") || '<p class="costs-empty">Nenhuma filial encontrada.</p>';
  $("#custos-filiais").querySelectorAll("[data-cost-filial]").forEach((botao) => botao.addEventListener("click", () => { estado.custosFilial = botao.dataset.costFilial; renderCustos(); }));
  const placas = dados.placas.filter((item) => (!estado.custosFilial || item.filial === estado.custosFilial) && (!busca || `${item.placa} ${item.filial} ${item.modelo}`.toLocaleLowerCase("pt-BR").includes(busca)));
  $("#custos-titulo").textContent = estado.custosFilial ? nomeFilialCusto(estado.custosFilial) : "Todas as filiais";
  $("#custos-subtitulo").textContent = `${placas.length} registro(s) por filial e placa · ordenados pelo custo total`;
  $("#custos-linhas").innerHTML = placas.map((item) => `<tr class="cost-plate-row" data-placa="${escapeHtml(item.placa)}" data-filial="${escapeHtml(item.filial)}"><td><strong>${escapeHtml(item.placa)}</strong><small>${escapeHtml(item.modelo || item.grupo || "Modelo não informado")}</small></td><td>${escapeHtml(nomeFilialCusto(item.filial))}</td><td>${escapeHtml(item.situacao || (item.na_frota ? "Na frota" : "Fora da relação de frota"))}</td><td>${numero(item.litros)}</td><td>${dinheiro(item.combustivel)}</td><td>${dinheiro(item.manutencao)}</td><td><strong>${dinheiro(item.total)}</strong></td></tr>`).join("") || '<tr><td colspan="7">Nenhuma placa encontrada.</td></tr>';
  $("#custos-linhas").querySelectorAll(".cost-plate-row").forEach((linha) => linha.addEventListener("click", () => abrirDetalheCusto(linha.dataset.filial, linha.dataset.placa)));
}

function renderVariacaoCustos(variacao) {
  const painel = $("#custos-variacao");
  if (!variacao?.disponivel) {
    painel.hidden = true;
    return;
  }
  painel.hidden = false;
  const diferenca = variacao.total_atual - variacao.total_anterior;
  const queda = diferenca < 0;
  const principal = queda ? false : true;
  const verboPrincipal = queda ? "reduziram" : "elevaram";
  const verboSecundario = queda ? "elevaram" : "reduziram";
  const maiores = (lista, positivos) => (positivos ? lista.filter((item) => item.diferenca > 0).slice(0, 5) : [...lista].reverse().filter((item) => item.diferenca < 0).slice(0, 5));
  const linhas = (itens, tipo) => itens.map((item) => `<button class="cost-driver" type="button" data-driver-tipo="${tipo}" data-driver-filial="${escapeHtml(item.filial)}" data-driver-atual="${item.atual}" data-driver-anterior="${item.anterior}" ${tipo === "placa" ? `data-driver-placa="${escapeHtml(item.placa)}"` : ""}><span><strong>${escapeHtml(tipo === "placa" ? item.placa : nomeFilialCusto(item.filial))}</strong><small>${tipo === "placa" ? `${escapeHtml(nomeFilialCusto(item.filial))} · ` : ""}${dinheiro(item.anterior)} → ${dinheiro(item.atual)}</small></span><b class="${item.diferenca < 0 ? "saving" : ""}">${item.diferenca > 0 ? "+" : "−"}${dinheiro(Math.abs(item.diferenca))}</b></button>`).join("") || '<p class="costs-empty">Nenhuma alteração nesta categoria.</p>';
  painel.innerHTML = `<div class="cost-variation-head"><div><p class="eyebrow">O que explica a diferença?</p><h3>Manutenção: ${escapeHtml(variacao.periodo_anterior)} → ${escapeHtml(estado.custosDados.chave)}</h3><small>${dinheiro(variacao.total_anterior)} → ${dinheiro(variacao.total_atual)}</small></div><strong class="${queda ? "saving" : ""}">${queda ? "−" : "+"}${dinheiro(Math.abs(diferenca))}</strong></div><div class="cost-driver-grid"><div><h4>Filiais que ${verboPrincipal}</h4>${linhas(maiores(variacao.filiais, principal), "filial")}</div><div><h4>Placas que ${verboPrincipal}</h4>${linhas(maiores(variacao.placas, principal), "placa")}</div></div><details class="cost-driver-reductions"><summary>Ver ${queda ? "aumentos" : "reduções"} de custo por filial e placa</summary><div class="cost-driver-grid"><div><h4>Filiais que ${verboSecundario}</h4>${linhas(maiores(variacao.filiais, !principal), "filial")}</div><div><h4>Placas que ${verboSecundario}</h4>${linhas(maiores(variacao.placas, !principal), "placa")}</div></div></details><p class="cost-variation-note">Clique em uma filial para filtrar o ranking ou em uma placa para ver a manutenção que compõe o valor. A placa é comparada dentro de cada filial; transferências aparecem nas filiais correspondentes. ${variacao.fontes_diferentes ? "A comparação é indicativa: o mês anterior usa FKMs devolvidos, com custo consolidado por placa; o mês selecionado usa planilhas tratadas com lançamentos individuais." : ""}</p>`;
  painel.querySelectorAll("[data-driver-tipo]").forEach((botao) => botao.addEventListener("click", async () => {
    if (botao.dataset.driverTipo === "filial") {
      if (Number(botao.dataset.driverAtual) === 0 && Number(botao.dataset.driverAnterior) > 0) {
        await carregarCustos(variacao.periodo_anterior);
      }
      estado.custosFilial = botao.dataset.driverFilial;
      renderCustos();
      $("#custos-titulo").scrollIntoView({ behavior: "smooth", block: "center" });
    } else {
      const atual = Number(botao.dataset.driverAtual);
      const periodo = atual > 0 ? estado.custosDados.chave : variacao.periodo_anterior;
      abrirDetalheCusto(botao.dataset.driverFilial, botao.dataset.driverPlaca, periodo,
        `Manutenção anterior: ${dinheiro(Number(botao.dataset.driverAnterior))} · mês selecionado: ${dinheiro(atual)}.`,
        Number(botao.dataset.driverAnterior) > 0 && periodo !== variacao.periodo_anterior ? variacao.periodo_anterior : null,
        true);
    }
  }));
}

async function abrirDetalheCusto(filial, placa, periodo = estado.custosDados.chave, resumo = "", periodoAnterior = null, somenteManutencao = false) {
  const detalhe = $("#custos-detalhe");
  detalhe.hidden = false;
  detalhe.textContent = `Carregando lançamentos de ${placa}…`;
  try {
    const resposta = await fetch(`/api/custos/placa?periodo=${encodeURIComponent(periodo)}&filial=${encodeURIComponent(filial)}&placa=${encodeURIComponent(placa)}`);
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.erro || "Falha ao ler lançamentos");
    const lancamentos = somenteManutencao ? dados.lancamentos.filter((item) => item.tipo === "Manutenção") : dados.lancamentos;
    detalhe.innerHTML = `<div class="cost-detail-title"><div><p class="eyebrow">${somenteManutencao ? "Manutenção" : "Composição"} · ${escapeHtml(periodo)}</p><h3>${escapeHtml(placa)} · ${escapeHtml(nomeFilialCusto(filial))}</h3></div><div class="cost-detail-actions">${periodoAnterior ? '<button class="secondary-button" type="button" id="ver-custo-anterior">Ver mês anterior</button>' : ""}<button class="secondary-button" type="button" id="fechar-custo">Fechar</button></div></div>${resumo ? `<p><strong>${escapeHtml(resumo)}</strong></p>` : ""}<p>${escapeHtml(dados.aviso)}</p><div class="table-shell"><table><thead><tr><th>Data</th><th>Tipo</th><th>Descrição / local</th><th>Natureza</th><th>Valor</th></tr></thead><tbody>${lancamentos.map((item) => `<tr><td>${escapeHtml(item.data.slice(0, 10))}</td><td>${escapeHtml(item.tipo)}</td><td>${escapeHtml(item.descricao)}</td><td>${escapeHtml(item.natureza)}</td><td>${dinheiro(item.valor)}</td></tr>`).join("") || '<tr><td colspan="5">Sem manutenção para esta placa nesta filial.</td></tr>'}</tbody></table></div>`;
    $("#fechar-custo").addEventListener("click", () => { detalhe.hidden = true; });
    $("#ver-custo-anterior")?.addEventListener("click", () => abrirDetalheCusto(filial, placa, periodoAnterior, resumo, null, somenteManutencao));
    detalhe.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (erro) { detalhe.textContent = erro.message; }
}

function aplicarStatusEtapa(id, status, rotulo) {
  const elemento = $(`#etapa-${id}`);
  if (!elemento) return;
  elemento.classList.remove("done", "running", "error");
  if (status) elemento.classList.add(status);
  const badge = elemento.querySelector(".step-status");
  if (badge && rotulo) badge.textContent = rotulo;
}

function renderOperacao() {
  const dados = estado.operacaoDados;
  if (!dados) return;
  const periodo = `${dados.periodo.mes}/${dados.periodo.ano}`;
  $("#op-periodo").textContent = periodo;
  $("#periodo").textContent = periodo;
  const ex = dados.excecoes;
  const regrasCusto = ex.combustivel + ex.manutencao + ex.pneus + ex.lataria;
  $("#excecoes-resumo").textContent = `${ex.placas_forcadas} placas forçadas, ${ex.placas_excluidas} excluídas e ${regrasCusto} regras específicas de custo.`;
  aplicarStatusEtapa("excecoes", ex.revisadas_em ? "done" : "", ex.revisadas_em ? "Revisado" : "Pendente");
  $("#confirmar-excecoes").textContent = ex.revisadas_em ? `Revisado em ${dataHora(ex.revisadas_em)}` : "Marcar como revisadas";
  $("#fechamento-orientacao").hidden = Boolean(ex.revisadas_em);

  const saidaPronta = dados.saida.arquivos > 0;
  $("#saida-resumo").textContent = saidaPronta ? `${dados.saida.arquivos} planilhas detectadas` : "Nenhuma saída detectada";
  const fechamento = dados.execucoes.fechamento;
  aplicarStatusEtapa("fechamento", fechamento?.status === "ERRO" ? "error" : (saidaPronta ? "done" : ""), fechamento?.status === "ERRO" ? "Com erro" : (saidaPronta ? "Gerado" : "Pendente"));
  const envio = dados.execucoes.enviar_fkms;
  aplicarStatusEtapa("enviar_fkms", envio?.status === "SUCESSO" ? "done" : (envio?.status === "ERRO" ? "error" : ""), envio?.status === "SUCESSO" ? "Enviado" : (envio?.status === "ERRO" ? "Com erro" : "Pendente"));
  const envioConcluido = envio?.status === "SUCESSO";
  const origemEnvio = envio?.origem === "EXTERNO" ? "fora do painel" : "pelo painel";
  $("#envio-resumo").textContent = envioConcluido
    ? `Enviado ${origemEnvio} em ${dataHoraCompleta(envio.finalizado_em)}`
    : (envio?.status === "ERRO" ? "O último disparo teve falhas; revise o log" : "Ainda não registrado nesta competência");
  $("#marcar-envio-externo").textContent = envioConcluido ? "Reabrir etapa" : "Marcar como já enviado";
  const botaoEnviar = document.querySelector('[data-executar="enviar_fkms"]');
  botaoEnviar.hidden = envioConcluido;
  $("#envio-reprocessado").hidden = !(envioConcluido && fechamento?.status === "SUCESSO" &&
    Date.parse(fechamento.finalizado_em) > Date.parse(envio.finalizado_em));
  $("#envio-orientacao").hidden = saidaPronta || envioConcluido;

  const a = dados.auditoria;
  $("#retornos-resumo").textContent = `${a.entregues} de ${a.esperadas} recebidos · ${a.aprovadas} aprovados · ${a.rejeitadas} com erros.`;
  aplicarStatusEtapa("retornos", a.esperadas > 0 && a.aprovadas === a.esperadas ? "done" : "running", a.esperadas > 0 && a.aprovadas === a.esperadas ? "Concluído" : "Em andamento");
  const cobrancas = dados.cobrancas_pendentes || { total: a.aguardando, aptas: a.aguardando };
  $("#cobranca-resumo").textContent = cobrancas.total
    ? `${cobrancas.total} filial(is) para cobrar · ${cobrancas.aptas} com contato pronto`
    : "Nenhuma filial normal precisa ser cobrada";
  aplicarStatusEtapa("cobrancas", cobrancas.total === 0 ? "done" : "running", cobrancas.total === 0 ? "Em dia" : `${cobrancas.total} pendentes`);
  const pdfOk = dados.artefatos.pdf_mensal;
  aplicarStatusEtapa("pdfs", pdfOk ? "done" : "", pdfOk ? "Gerado" : "Opcional");
  aplicarStatusEtapa("arquivar", dados.artefatos.arquivado ? "done" : "", dados.artefatos.arquivado ? "Arquivado" : "Etapa final");
  const bloqueioArquivo = $("#arquivar-orientacao");
  const pendenciasArquivo = [];
  if (a.aguardando > 0) pendenciasArquivo.push(`${a.aguardando} retorno(s) aguardando`);
  if (a.rejeitadas > 0) pendenciasArquivo.push(`${a.rejeitadas} retorno(s) com erros`);
  bloqueioArquivo.hidden = dados.artefatos.arquivado || pendenciasArquivo.length === 0;
  bloqueioArquivo.textContent = pendenciasArquivo.length
    ? `Antes de arquivar, conclua a validação da etapa 4: ${pendenciasArquivo.join(" e ")}.`
    : "";

  const concluidas = [ex.revisadas_em, saidaPronta, envio?.status === "SUCESSO", a.esperadas > 0 && a.aprovadas === a.esperadas, cobrancas.total === 0, pdfOk, dados.artefatos.arquivado].filter(Boolean).length;
  $("#op-progress-label").textContent = `${concluidas} de 7 concluídas`;
  const jobAtivo = dados.job?.status === "EXECUTANDO";
  $("#marcar-envio-externo").disabled = jobAtivo;
  const seletorReenvio = $("#reenvio-filial");
  const filialSelecionada = seletorReenvio.value;
  seletorReenvio.innerHTML = '<option value="">Selecione a filial</option>' +
    (dados.filiais_envio || []).map((item) => `<option value="${escapeHtml(item.filial)}">${escapeHtml(item.nome)}</option>`).join("");
  seletorReenvio.value = filialSelecionada;
  $("#reenvio-controles").hidden = !envioConcluido;
  seletorReenvio.disabled = jobAtivo;
  $("#reenviar-filial").disabled = jobAtivo || !seletorReenvio.value;
  document.querySelectorAll("[data-executar]").forEach((botao) => {
    let bloqueado = jobAtivo;
    if (botao.dataset.executar === "fechamento") bloqueado ||= !ex.revisadas_em;
    if (botao.dataset.executar === "enviar_fkms") bloqueado ||= !saidaPronta || envioConcluido;
    if (botao.dataset.executar === "arquivar") {
      bloqueado ||= dados.artefatos.arquivado || a.aguardando > 0 || a.rejeitadas > 0;
      botao.textContent = dados.artefatos.arquivado ? "Arquivado" : "Arquivar competência";
    }
    botao.disabled = bloqueado;
    if (botao.dataset.executar === "fechamento") botao.title = !ex.revisadas_em ? "Conclua a etapa 1: revisar exceções." : "";
    if (botao.dataset.executar === "enviar_fkms") botao.title = !saidaPronta ? "Conclua a etapa 2: processar fechamento." : "";
    if (botao.dataset.executar === "arquivar") botao.title = pendenciasArquivo.length ? "Conclua a etapa 4: validar retornos." : "";
  });
  renderJob(dados.job);
}

function renderJob(job) {
  const dot = $("#job-dot");
  dot.className = "run-dot";
  if (!job) {
    $("#job-titulo").textContent = "Nenhum processo ativo";
    $("#job-meta").textContent = "Quando uma etapa for executada, o andamento aparecerá aqui.";
    $("#job-log").textContent = "Aguardando uma execução.";
    return;
  }
  $("#job-titulo").textContent = job.titulo;
  $("#job-meta").textContent = job.status === "EXECUTANDO"
    ? `Em execução desde ${dataHoraCompleta(job.iniciado_em)}${job.pid ? ` · processo ${job.pid}` : ""}`
    : `${job.status === "SUCESSO" ? "Concluído" : "Encerrado com erro"} em ${dataHoraCompleta(job.finalizado_em)}`;
  dot.classList.add(job.status === "EXECUTANDO" ? "active" : (job.status === "SUCESSO" ? "success" : "error"));
  const log = $("#job-log");
  log.textContent = job.log?.length ? job.log.join("\n") : "Iniciando processo…";
  log.scrollTop = log.scrollHeight;
}

function agendarAcompanhamentoJob(atraso = 1200) {
  clearTimeout(estado.jobTimer);
  estado.jobTimer = setTimeout(atualizarJob, atraso);
}

async function atualizarJob() {
  try {
    const resposta = await fetch(`/api/operacao/job?t=${Date.now()}`, { cache: "no-store" });
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.erro || "Erro ao consultar o processo");
    if (estado.operacaoDados) {
      estado.operacaoDados.job = dados.job;
      estado.operacaoDados.execucoes = dados.execucoes;
    }
    renderJob(dados.job);
    if (dados.job?.status === "EXECUTANDO") agendarAcompanhamentoJob();
    else await carregarOperacao(true);
  } catch (erro) {
    $("#job-meta").textContent = "Conexão com o painel interrompida. Tentando reconectar…";
    agendarAcompanhamentoJob(3000);
  }
}

async function carregarOperacao(silencioso = false) {
  try {
    const resposta = await fetch(`/api/operacao?t=${Date.now()}`, { cache: "no-store" });
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.erro || "Erro ao carregar a operação");
    estado.operacaoDados = dados;
    renderOperacao();
    clearTimeout(estado.jobTimer);
    if (dados.job?.status === "EXECUTANDO") agendarAcompanhamentoJob();
  } catch (erro) {
    if (!silencioso) mostrarToast(erro.message);
    if (estado.pagina === "operacao") {
      $("#job-meta").textContent = "Conexão com o painel interrompida. Tentando reconectar…";
      agendarAcompanhamentoJob(3000);
    }
  }
}

async function postJson(url, payload) {
  const resposta = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-FKM-Request": "1" },
    body: JSON.stringify(payload),
  });
  const dados = await resposta.json();
  if (!resposta.ok) throw new Error(dados.erro || "Não foi possível concluir a ação.");
  return dados;
}

async function executarEtapa(botao) {
  const etapa = botao.dataset.executar;
  const palavra = botao.dataset.confirmacao;
  let confirmacao = null;
  if (palavra) {
    if (etapa === "arquivar") {
      const confirmou = window.confirm(
        "Confirmar o arquivamento desta competência? Os arquivos de entrada e retorno serão movidos para o histórico.",
      );
      if (!confirmou) return;
      confirmacao = palavra;
    } else {
      confirmacao = window.prompt(`Esta ação terá efeito real. Digite ${palavra} para confirmar:`);
      if (confirmacao === null) return;
    }
  }
  botao.disabled = true;
  try {
    const retorno = await postJson("/api/operacao/executar", { etapa, confirmacao });
    if (estado.operacaoDados) {
      estado.operacaoDados.job = retorno.job;
      renderOperacao();
    }
    mostrarToast(retorno.mensagem);
    agendarAcompanhamentoJob(0);
  } catch (erro) {
    mostrarToast(erro.message);
  } finally {
    if (estado.operacaoDados) renderOperacao();
    else botao.disabled = false;
  }
}

async function marcarExcecoes() {
  try {
    const retorno = await postJson("/api/operacao/excecoes", { revisadas: true });
    estado.operacaoDados = retorno.dados;
    renderOperacao();
    mostrarToast(retorno.mensagem);
  } catch (erro) { mostrarToast(erro.message); }
}

async function alternarEnvioExterno() {
  const envio = estado.operacaoDados?.execucoes?.enviar_fkms;
  const concluido = envio?.status === "SUCESSO";
  const pergunta = concluido
    ? "Reabrir a etapa de envio? O botão de disparo será habilitado novamente."
    : "Confirmar que as planilhas desta competência já foram enviadas por fora do painel? Nenhum e-mail será disparado agora.";
  if (!window.confirm(pergunta)) return;
  try {
    const retorno = await postJson("/api/operacao/envio", { enviado: !concluido });
    estado.operacaoDados = retorno.dados;
    renderOperacao();
    mostrarToast(retorno.mensagem);
  } catch (erro) { mostrarToast(erro.message); }
}

async function reenviarFilial() {
  const seletor = $("#reenvio-filial");
  const filial = seletor.value;
  if (!filial) return;
  const nome = seletor.selectedOptions[0].textContent;
  const confirmacao = window.prompt(
    `Reenviar somente o FKM de ${nome} com os anexos desta competência? Digite REENVIAR para confirmar:`,
  );
  if (confirmacao === null) return;
  const botao = $("#reenviar-filial");
  botao.disabled = true;
  try {
    const retorno = await postJson("/api/operacao/reenviar-filial", { filial, confirmacao });
    estado.operacaoDados = retorno.dados;
    renderOperacao();
    mostrarToast(retorno.mensagem);
  } catch (erro) {
    mostrarToast(erro.message);
  } finally {
    botao.disabled = false;
  }
}

async function abrirCobrancas() {
  $("#cobranca-backdrop").hidden = false;
  $("#cobranca-drawer").classList.add("open");
  $("#cobranca-drawer").setAttribute("aria-hidden", "false");
  document.body.style.overflow = "hidden";
  $("#lista-cobrancas").innerHTML = '<div class="loading-state"><span class="spinner"></span><strong>Calculando pendências…</strong></div>';
  try {
    const resposta = await fetch(`/api/cobrancas?t=${Date.now()}`, { cache: "no-store" });
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.erro || "Erro ao calcular cobranças");
    estado.cobrancasDados = dados;
    $("#billing-summary").textContent = `${dados.total} filial(is) sem retorno; ${dados.aptas} com contato pronto para envio. Regras especiais já foram removidas.`;
    $("#opcao-chat").classList.toggle("disabled", !dados.chat_configurado);
    $("#opcao-chat input").disabled = !dados.chat_configurado;
    $("#lista-cobrancas").innerHTML = dados.pendentes.map((item) => `<label class="billing-item ${item.pode_enviar ? "" : "blocked"}">
      <input type="checkbox" data-filial-cobranca="${escapeHtml(item.filial)}" ${item.pode_enviar ? "checked" : "disabled"} />
      <span class="branch-avatar">${escapeHtml(item.sigla.slice(0, 4))}</span>
      <span><strong>${escapeHtml(item.nome)}</strong><small>${item.pode_enviar ? `${escapeHtml(item.responsavel || "Responsável não informado")} · ${escapeHtml(item.destinatarios.join(", "))}` : escapeHtml(item.motivo_bloqueio)}</small></span>
    </label>`).join("") || '<div class="empty-state"><strong>Nenhum envio pendente</strong><span>Todas as filiais esperadas já retornaram.</span></div>';
  } catch (erro) {
    $("#lista-cobrancas").innerHTML = `<div class="form-alert">${escapeHtml(erro.message)}</div>`;
  }
}

function fecharCobrancas() {
  $("#cobranca-drawer").classList.remove("open");
  $("#cobranca-drawer").setAttribute("aria-hidden", "true");
  $("#cobranca-backdrop").hidden = true;
  document.body.style.overflow = "";
}

async function enviarCobrancas() {
  const filiais = [...document.querySelectorAll("[data-filial-cobranca]:checked")].map((item) => item.dataset.filialCobranca);
  if (!filiais.length) { mostrarToast("Selecione ao menos uma filial."); return; }
  const canal = document.querySelector('input[name="canal-cobranca"]:checked').value;
  const confirmacao = window.prompt(`Serão enviadas ${filiais.length} cobrança(s) reais. Digite COBRAR para confirmar:`);
  if (confirmacao === null) return;
  const botao = $("#enviar-cobrancas");
  botao.disabled = true;
  try {
    const retorno = await postJson("/api/cobrancas/enviar", { filiais, canal, confirmacao });
    fecharCobrancas();
    mostrarToast(retorno.mensagem);
    await carregarOperacao(true);
  } catch (erro) { mostrarToast(erro.message); }
  finally { botao.disabled = false; }
}

function renderMetricasContatos() {
  const resumo = estado.contatosDados.resumo;
  if (estado.contatosDados.periodo) {
    $("#periodo").textContent = `${estado.contatosDados.periodo.mes}/${estado.contatosDados.periodo.ano}`;
  }
  $("#c-cadastradas").textContent = resumo.cadastradas;
  $("#c-pendencias").textContent = resumo.pendencias;
  $("#c-especiais").textContent = resumo.especiais;
  $("#c-enderecos").textContent = resumo.destinatarios + resumo.copias;
  $("#cf-todos").textContent = estado.contatosDados.contatos.length;
  $("#cf-pendencias").textContent = resumo.pendencias;
  $("#cf-especiais").textContent = resumo.especiais;
  const restaurar = $("#restaurar-contatos");
  restaurar.disabled = !estado.contatosDados.backup.disponivel;
  restaurar.title = estado.contatosDados.backup.disponivel
    ? `Backup criado em ${dataHoraCompleta(estado.contatosDados.backup.criado_em)}`
    : "Nenhum backup disponível";
}

function emailPreview(emails) {
  if (!emails.length) return `<span class="responsible-missing">Não cadastrado</span>`;
  const visiveis = emails.slice(0, 2);
  return `<div class="email-preview">${visiveis.map((email) => `<span title="${escapeHtml(email)}">${escapeHtml(email)}</span>`).join("")}${emails.length > 2 ? `<span class="more-chip">+${emails.length - 2}</span>` : ""}</div>`;
}

function contatosVisiveis() {
  const termo = estado.buscaContatos.trim().toLocaleLowerCase("pt-BR");
  return estado.contatosDados.contatos.filter((contato) => {
    const pendente = ["PENDENCIA", "SEM_CADASTRO"].includes(contato.status);
    const statusOk = estado.filtroContatos === "TODOS"
      || (estado.filtroContatos === "PENDENCIA" && pendente)
      || contato.status === estado.filtroContatos;
    const texto = [
      contato.filial,
      contato.nome_exibicao,
      contato.responsavel,
      ...contato.destinatarios,
      ...contato.cc,
    ].join(" ").toLocaleLowerCase("pt-BR");
    return statusOk && (!termo || texto.includes(termo));
  });
}

function renderTabelaContatos() {
  const contatos = contatosVisiveis();
  const corpo = $("#lista-contatos");
  corpo.innerHTML = contatos.map((contato) => {
    const responsavel = contato.responsavel
      ? escapeHtml(contato.responsavel)
      : `<span class="responsible-missing">Não definido</span>`;
    const acao = contato.editavel
      ? (contato.cadastrado ? "Editar" : "Cadastrar")
      : "Ver regra";
    return `<tr data-contato="${escapeHtml(contato.filial)}">
      <td><div class="branch-cell"><div class="branch-avatar">${escapeHtml(contato.sigla.slice(0, 4))}</div><div class="branch-name"><strong>${escapeHtml(contato.nome_exibicao)}</strong><small>${escapeHtml(contato.sigla)}</small></div></div></td>
      <td>${responsavel}</td>
      <td>${emailPreview(contato.destinatarios)}</td>
      <td>${emailPreview(contato.cc)}</td>
      <td><span class="delivery-badge delivery-${contato.entrega}" title="${escapeHtml(contato.motivo)}">${rotuloEntregaContato[contato.entrega]}</span></td>
      <td><span class="contact-status contact-status-${contato.status}">${rotuloStatusContato[contato.status]}</span></td>
      <td><button class="open-button" type="button" aria-label="${acao} ${escapeHtml(contato.nome_exibicao)}">›</button></td>
    </tr>`;
  }).join("");
  $("#contatos-vazio").hidden = contatos.length > 0;
  $("#contatos-carregando").hidden = true;
  corpo.querySelectorAll("tr").forEach((linha) => {
    linha.addEventListener("click", () => abrirEditorContato(linha.dataset.contato));
  });
}

async function carregarContatos() {
  if (!estado.contatosDados) $("#contatos-carregando").hidden = false;
  try {
    const resposta = await fetch(`/api/contatos?t=${Date.now()}`, { cache: "no-store" });
    const dados = await resposta.json();
    if (!resposta.ok) throw new Error(dados.erro || "Erro ao carregar contatos");
    estado.contatosDados = dados;
    renderMetricasContatos();
    renderTabelaContatos();
  } catch (erro) {
    $("#contatos-carregando").innerHTML = `<strong>Não foi possível carregar os contatos.</strong><small>${escapeHtml(erro.message)}</small>`;
    mostrarToast("Falha ao carregar o cadastro de contatos.");
  }
}

function mostrarErroContato(mensagem) {
  const alerta = $("#contato-form-alert");
  alerta.textContent = mensagem;
  alerta.hidden = !mensagem;
}

function renderChipsContato() {
  if (!estado.editorContato) return;
  for (const grupo of ["destinatarios", "cc"]) {
    const container = $(`#chips-${grupo}`);
    const somenteLeitura = estado.editorContato.modo === "leitura";
    container.innerHTML = estado.editorContato[grupo].map((email, indice) => `
      <span class="email-chip"><span>${escapeHtml(email)}</span>${somenteLeitura ? "" : `<button type="button" data-remover-email="${grupo}" data-indice="${indice}" aria-label="Remover ${escapeHtml(email)}">×</button>`}</span>
    `).join("") || `<span class="pending-meta">Nenhum endereço cadastrado.</span>`;
  }
}

function renderPrevisaoEntrega(contato) {
  let texto = `<strong>Entrega:</strong> ${escapeHtml(contato?.motivo || "Envio próprio para a filial.")}`;
  if (contato?.anexos_incluidos?.length) {
    texto += `<br><strong>Anexos adicionais:</strong> ${contato.anexos_incluidos.map((filial) => escapeHtml(filial.replace("GRITSCH - ", ""))).join(", ")}.`;
  }
  $("#previsao-entrega").innerHTML = texto;
}

function abrirEditorContato(chave = null) {
  const existente = chave
    ? estado.contatosDados.contatos.find((item) => item.filial === chave)
    : null;
  if (!existente && chave) return;
  if (!existente && !estado.contatosDados.filiais_disponiveis.length) {
    mostrarToast("Todas as filiais com envio próprio já estão cadastradas.");
    return;
  }

  const modo = existente
    ? (existente.editavel ? (existente.cadastrado ? "editar" : "novo") : "leitura")
    : "novo";
  const filialInicial = existente?.filial || estado.contatosDados.filiais_disponiveis[0];
  const opcoes = modo === "novo"
    ? estado.contatosDados.filiais_disponiveis
    : [filialInicial];
  const select = $("#contato-filial");
  select.innerHTML = opcoes.map((filial) => `<option value="${escapeHtml(filial)}">${escapeHtml(filial)}</option>`).join("");
  select.value = filialInicial;
  select.disabled = modo !== "novo";

  estado.editorContato = {
    modo,
    filialOriginal: existente?.filial || null,
    destinatarios: [...(existente?.destinatarios || [])],
    cc: [...(existente?.cc || [])],
  };
  $("#contato-nome").value = existente?.nome_exibicao || filialInicial.replace("GRITSCH - ", "");
  $("#contato-responsavel").value = existente?.responsavel || "";
  $("#contato-nome").disabled = modo === "leitura";
  $("#contato-responsavel").disabled = modo === "leitura";
  document.querySelectorAll(".email-add-row").forEach((item) => item.hidden = modo === "leitura");
  $("#contato-drawer-title").textContent = modo === "leitura"
    ? existente.nome_exibicao
    : (modo === "novo" ? "Cadastrar contato" : `Editar ${existente.nome_exibicao}`);
  $("#contato-drawer-kicker").textContent = modo === "leitura" ? "Regra especial" : "Cadastro de envio";
  $("#excluir-contato").hidden = modo !== "editar";
  $("#salvar-contato").hidden = modo === "leitura";
  $("#cancelar-contato").textContent = modo === "leitura" ? "Fechar" : "Cancelar";
  mostrarErroContato("");
  renderChipsContato();
  renderPrevisaoEntrega(existente);
  $("#contato-backdrop").hidden = false;
  $("#contato-drawer").classList.add("open");
  $("#contato-drawer").setAttribute("aria-hidden", "false");
  document.body.style.overflow = "hidden";
}

function fecharEditorContato() {
  estado.editorContato = null;
  $("#contato-drawer").classList.remove("open");
  $("#contato-drawer").setAttribute("aria-hidden", "true");
  $("#contato-backdrop").hidden = true;
  document.body.style.overflow = "";
}

function adicionarEmailContato(grupo) {
  const input = grupo === "destinatarios" ? $("#novo-destinatario") : $("#novo-cc");
  const email = input.value.trim().toLowerCase();
  const formato = /^[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}$/i;
  if (!formato.test(email)) {
    mostrarErroContato("Digite um endereço de e-mail válido.");
    input.focus();
    return;
  }
  if (grupo === "cc" && estado.editorContato.destinatarios.includes(email)) {
    mostrarErroContato("Este endereço já está entre os destinatários principais.");
    return;
  }
  if (estado.editorContato[grupo].includes(email)) {
    mostrarErroContato("Este endereço já foi adicionado.");
    return;
  }
  if (grupo === "destinatarios") {
    estado.editorContato.cc = estado.editorContato.cc.filter((item) => item !== email);
  }
  estado.editorContato[grupo].push(email);
  input.value = "";
  mostrarErroContato("");
  renderChipsContato();
}

async function requisicaoContatos(url, opcoes) {
  const resposta = await fetch(url, opcoes);
  const retorno = await resposta.json();
  if (!resposta.ok) throw new Error(retorno.erro || "Não foi possível concluir a alteração.");
  estado.contatosDados = retorno.dados;
  renderMetricasContatos();
  renderTabelaContatos();
  return retorno;
}

async function salvarEditorContato(evento) {
  evento.preventDefault();
  if (!estado.editorContato || estado.editorContato.modo === "leitura") return;
  if (!estado.editorContato.destinatarios.length) {
    mostrarErroContato("Informe pelo menos um destinatário principal.");
    return;
  }
  const payload = {
    filial: $("#contato-filial").value,
    nome_exibicao: $("#contato-nome").value,
    responsavel: $("#contato-responsavel").value,
    destinatarios: estado.editorContato.destinatarios,
    cc: estado.editorContato.cc,
  };
  const novo = estado.editorContato.modo === "novo";
  const url = novo ? "/api/contatos" : `/api/contatos/${encodeURIComponent(estado.editorContato.filialOriginal)}`;
  const botao = $("#salvar-contato");
  botao.disabled = true;
  try {
    const retorno = await requisicaoContatos(url, {
      method: novo ? "POST" : "PUT",
      headers: { "Content-Type": "application/json", "X-FKM-Request": "1" },
      body: JSON.stringify(payload),
    });
    fecharEditorContato();
    mostrarToast(retorno.mensagem);
  } catch (erro) {
    mostrarErroContato(erro.message);
  } finally {
    botao.disabled = false;
  }
}

async function excluirEditorContato() {
  if (!estado.editorContato?.filialOriginal) return;
  const filial = estado.editorContato.filialOriginal;
  if (!window.confirm(`Excluir a configuração de ${filial}? A filial ficará marcada como sem destinatário.`)) return;
  try {
    const retorno = await requisicaoContatos(`/api/contatos/${encodeURIComponent(filial)}`, {
      method: "DELETE",
      headers: { "X-FKM-Request": "1" },
    });
    fecharEditorContato();
    mostrarToast(retorno.mensagem);
  } catch (erro) {
    mostrarErroContato(erro.message);
  }
}

async function restaurarContatos() {
  if (!window.confirm("Desfazer a última alteração feita no cadastro de contatos?")) return;
  const botao = $("#restaurar-contatos");
  botao.disabled = true;
  try {
    const retorno = await requisicaoContatos("/api/contatos/restaurar", {
      method: "POST",
      headers: { "X-FKM-Request": "1" },
    });
    mostrarToast(retorno.mensagem);
  } catch (erro) {
    mostrarToast(erro.message);
  } finally {
    botao.disabled = !estado.contatosDados?.backup.disponivel;
  }
}

$("#atualizar").addEventListener("click", async () => {
  const botao = $("#atualizar");
  botao.disabled = true;
  botao.classList.add("loading");
  try {
    if (estado.pagina === "operacao") await carregarOperacao();
    else if (estado.pagina === "contatos") await carregarContatos();
    else if (estado.pagina === "custos") await carregarCustos();
    else if (estado.pagina === "manutencao") await carregarManutencao();
    else await carregarDados(true);
  } finally {
    botao.disabled = false;
    botao.classList.remove("loading");
  }
});
$("#manutencao-periodo").addEventListener("change", carregarManutencao);
$("#custos-periodo").addEventListener("change", () => carregarCustos());
$("#busca-custos").addEventListener("input", renderCustos);
$("#custos-todas").addEventListener("click", () => { estado.custosFilial = null; renderCustos(); });
$("#confirmar-excecoes").addEventListener("click", marcarExcecoes);
$("#marcar-envio-externo").addEventListener("click", alternarEnvioExterno);
$("#reenvio-filial").addEventListener("change", () => {
  $("#reenviar-filial").disabled = !$("#reenvio-filial").value;
});
$("#reenviar-filial").addEventListener("click", reenviarFilial);
document.querySelectorAll("[data-executar]").forEach((botao) => botao.addEventListener("click", () => executarEtapa(botao)));
document.querySelectorAll("[data-ir]").forEach((botao) => botao.addEventListener("click", () => mudarPagina(botao.dataset.ir)));
$("#abrir-cobrancas").addEventListener("click", abrirCobrancas);
$("#fechar-cobrancas").addEventListener("click", fecharCobrancas);
$("#cancelar-cobrancas").addEventListener("click", fecharCobrancas);
$("#cobranca-backdrop").addEventListener("click", fecharCobrancas);
$("#enviar-cobrancas").addEventListener("click", enviarCobrancas);
$("#busca").addEventListener("input", (evento) => {
  estado.busca = evento.target.value;
  renderTabela();
});
$("#filtros").addEventListener("click", (evento) => {
  const botao = evento.target.closest("button[data-status]");
  if (!botao) return;
  estado.filtro = botao.dataset.status;
  document.querySelectorAll("#filtros .filter").forEach((item) => item.classList.toggle("active", item === botao));
  renderTabela();
});
document.querySelectorAll(".nav-button").forEach((botao) => {
  botao.addEventListener("click", () => mudarPagina(botao.dataset.pagina));
});
$("#busca-contatos").addEventListener("input", (evento) => {
  estado.buscaContatos = evento.target.value;
  renderTabelaContatos();
});
$("#filtros-contatos").addEventListener("click", (evento) => {
  const botao = evento.target.closest("button[data-contact-status]");
  if (!botao) return;
  estado.filtroContatos = botao.dataset.contactStatus;
  document.querySelectorAll("#filtros-contatos .filter").forEach((item) => item.classList.toggle("active", item === botao));
  renderTabelaContatos();
});
$("#novo-contato").addEventListener("click", () => abrirEditorContato());
$("#restaurar-contatos").addEventListener("click", restaurarContatos);
$("#form-contato").addEventListener("submit", salvarEditorContato);
$("#excluir-contato").addEventListener("click", excluirEditorContato);
$("#cancelar-contato").addEventListener("click", fecharEditorContato);
$("#fechar-contato-drawer").addEventListener("click", fecharEditorContato);
$("#contato-backdrop").addEventListener("click", fecharEditorContato);
document.querySelectorAll("[data-adicionar-email]").forEach((botao) => {
  botao.addEventListener("click", () => adicionarEmailContato(botao.dataset.adicionarEmail));
});
for (const input of [$("#novo-destinatario"), $("#novo-cc")]) {
  input.addEventListener("keydown", (evento) => {
    if (evento.key === "Enter") {
      evento.preventDefault();
      adicionarEmailContato(input.id === "novo-cc" ? "cc" : "destinatarios");
    }
  });
}
for (const container of [$("#chips-destinatarios"), $("#chips-cc")]) {
  container.addEventListener("click", (evento) => {
    const botao = evento.target.closest("button[data-remover-email]");
    if (!botao || !estado.editorContato) return;
    estado.editorContato[botao.dataset.removerEmail].splice(Number(botao.dataset.indice), 1);
    renderChipsContato();
  });
}
$("#fechar-drawer").addEventListener("click", fecharDrawer);
$("#drawer-backdrop").addEventListener("click", fecharDrawer);
document.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape") {
    fecharDrawer();
    fecharEditorContato();
    fecharCobrancas();
  }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && estado.pagina === "operacao") carregarOperacao(true);
});

mudarPagina(["#operacao", "#fechamento", "#contatos", "#custos", "#manutencao"].includes(location.hash) ? location.hash.slice(1) : "operacao");
