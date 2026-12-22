/* Planejamento: fechamento do mês, vencimentos da renda fixa e objetivos. Dados: /api/planejamento */
(function () {
  const $ = (id) => document.getElementById(id);
  const e = (s) => String(s ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  const n = (v) => Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const brl = (v) => "R$ " + n(v);
  const sinal = (v) => `<span class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${v > 0 ? "+" : v < 0 ? "−" : ""}${brl(Math.abs(v))}</span>`;
  const dataBR = (d) => `${d.slice(8, 10)}/${d.slice(5, 7)}/${d.slice(0, 4)}`;
  const mesBR = (m) => ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][+m.slice(5) - 1] + "/" + m.slice(2, 4);
  let D = null;

  async function carregar() {
    try {
      D = await (await fetch("/api/planejamento", { cache: "no-store" })).json();
      render();
    } catch (err) {
      $("pl-fech").innerHTML = `<p class="neg">Não deu para montar o planejamento (${e(err.message)}).</p>`;
    }
  }

  const quando = (x) => (x.dias < 0 ? `venceu há ${-x.dias} dia(s)` : x.dias === 0 ? "vence hoje" : `vence em ${x.dias} dia(s)`);

  function render() {
    const f = D.fechamentos, v = D.vencimentos;
    $("pl-fech").innerHTML = f.length ? `<div class="table-wrap"><table class="ca-tab" data-testid="pl-tab-fechamento"><thead><tr><th>Mês</th>
        <th class="num">Começou</th><th class="num">Terminou</th><th class="num">Dinheiro novo</th><th class="num">Valorização</th>
        <th class="num">Proventos</th><th class="num">CDI no período</th></tr></thead><tbody>${f.map((m) => `<tr>
        <td>${mesBR(m.mes)}${m.parcial ? ' <span class="muted">(parcial)</span>' : ""}<div class="muted ca-sub">de ${dataBR(m.desde)} a ${dataBR(m.ate)}</div></td>
        <td class="num">${brl(m.inicio)}</td><td class="num">${brl(m.fim)}</td><td class="num">${sinal(m.aportes)}</td>
        <td class="num">${sinal(m.valorizacao)}</td><td class="num">${brl(m.proventos)}</td><td class="num">${m.cdi_pct == null ? "—" : n(m.cdi_pct) + "%"}</td></tr>`).join("")}
        </tbody></table></div>
        <p class="muted">Vale a partir do primeiro dia que o app registrou. "Dinheiro novo" é o quanto o valor aplicado mudou, inclusive o que você cadastrou ou importou no período.</p>`
      : '<p class="muted">O app ainda não registrou nenhum dia do seu patrimônio.</p>';

    $("pl-venc").innerHTML = (v.com_data.length ? `<div class="table-wrap"><table class="ca-tab" data-testid="pl-tab-vencimentos"><thead><tr>
        <th>Aplicação</th><th class="num">Vence em</th><th class="num">Valor hoje</th><th>Situação</th></tr></thead><tbody>${v.com_data.map((x) => `<tr>
        <td>${e(x.nome || x.ticker)}</td><td class="num">${dataBR(x.vencimento)}</td><td class="num">${brl(x.valor)}</td>
        <td><span class="${x.situacao === "longe" ? "muted" : "neg"}">${quando(x)}</span></td></tr>`).join("")}</tbody></table></div>`
      : '<p class="muted">Nenhuma aplicação com data de vencimento.</p>')
      + (v.sem_data.length ? `<p class="muted">Sem vencimento cadastrado: ${v.sem_data.map((x) => `${e(x.nome || x.ticker)} (${brl(x.valor)})`).join(", ")}. Para informar, clique na aplicação em Posições.</p>` : "");

    $("pl-obj").innerHTML = D.objetivos.map((o) => `<div class="pl-meta" data-testid="pl-objetivo">
        <div><strong>${e(o.nome)}</strong> · ${brl(o.atual)} de ${brl(o.meta)} (${n(o.pct)}%)</div>
        <div class="pl-barra"><i style="width:${Math.min(o.pct, 100)}%"></i></div>
        <div class="muted">${o.falta ? "Faltam " + brl(o.falta) : "Meta atingida"}${o.falta && o.por_mes != null ? (o.meses ? ` · ${brl(o.por_mes)} por mês até ${dataBR(o.prazo)}` : ` · prazo ${dataBR(o.prazo)}`) : ""}</div>
        <button type="button" class="link-btn" data-pl-editar="${o.id}" data-testid="pl-editar">Editar</button>
        <button type="button" class="link-btn" data-pl-excluir="${o.id}" data-testid="pl-excluir">Excluir</button></div>`).join("")
      || '<p class="muted">Nenhum objetivo ainda. Crie o primeiro abaixo.</p>';
    marcar($("pl-form").id.value);
    renderReserva();
    renderAporte();
  }

  function renderReserva() {
    const r = D.reserva, f = $("pl-res-form");
    $("pl-res").innerHTML = r.cobre_meses == null ? '<p class="muted">Ainda não configurada.</p>'
      : `<div class="pl-meta" data-testid="pl-res-resumo"><div><strong>Cobre ${r.cobre_meses.toLocaleString("pt-BR")} ${r.cobre_meses === 1 ? "mês" : "meses"}</strong> · ${brl(r.atual)} de ${brl(r.alvo)}</div>
        <div class="pl-barra"><i style="width:${Math.min(r.pct, 100)}%"></i></div>
        <div class="muted">${r.falta ? `Faltam ${brl(r.falta)} para ${r.meses_meta} meses` : "Reserva completa"}</div></div>`;
    if (f.contains(document.activeElement)) return;
    f.gasto_mensal.value = r.gasto_mensal ? n(r.gasto_mensal) : "";
    f.reserva_meses.value = r.meses_meta;
    $("pl-res-ativos").innerHTML = D.ativos.map((a) => `<label><input type="checkbox" value="${a.id}" data-testid="pl-res-ativo-${e(a.ticker)}" ${r.ativos.includes(a.id) ? "checked" : ""}> ${e(a.nome || a.ticker)} · ${brl(a.valor)}</label>`).join("");
  }

  function renderAporte() {
    const a = D.aportes, f = $("pl-ap-form");
    if (!f.contains(document.activeElement)) f.aporte_meta.value = a.meta ? n(a.meta) : "";
    $("pl-ap").innerHTML = `<div class="table-wrap"><table class="ca-tab" data-testid="pl-tab-aporte"><thead><tr><th>Mês</th><th class="num">Entrou</th><th class="num">Saiu</th>
        <th class="num">Saldo</th><th class="num">Da meta</th></tr></thead><tbody>${a.meses.map((m) => `<tr><td>${mesBR(m.mes)}${m.parcial ? ' <span class="muted">(parcial)</span>' : ""}</td>
        <td class="num">${brl(m.entrou)}</td><td class="num">${brl(m.saiu)}</td><td class="num">${sinal(m.liquido)}</td>
        <td class="num">${m.pct == null ? "—" : `<span class="${m.pct >= 100 ? "pos" : ""}">${n(m.pct)}%</span>`}</td></tr>`).join("")}</tbody></table></div>`;
  }

  async function carregarRendimento() {
    const pct = (v) => (v == null ? "—" : n(v) + "%");
    $("pl-rend").innerHTML = '<p class="muted">Calculando...</p>';
    try {
      const r = await (await fetch("/api/rendimento", { cache: "no-store" })).json();
      $("pl-rend").innerHTML = !r.periodos.length ? '<p class="muted">Ainda não há meses fechados para comparar.</p>'
        : r.periodos.map((p) => `<div class="pl-meta" data-testid="pl-rend-periodo"><div><strong>${p.rotulo}</strong> <span class="muted">(${mesBR(p.de)} a ${mesBR(p.ate)})</span></div>
            <div>Carteira ${pct(p.carteira_pct)} · CDI ${pct(p.cdi_pct)} · IPCA ${pct(p.ipca_pct)}</div>
            <div class="${p.real_pct >= 0 ? "pos" : "neg"}">${p.real_pct >= 0 ? "Ganhou da inflação em " : "Perdeu da inflação em "}${n(Math.abs(p.real_pct))}%</div></div>`).join("")
          + `<div class="table-wrap"><table class="ca-tab" data-testid="pl-tab-rendimento"><thead><tr><th>Mês</th><th class="num">Carteira</th><th class="num">CDI</th><th class="num">IPCA</th></tr></thead>
            <tbody>${r.meses.map((m) => `<tr><td>${mesBR(m.mes)}${m.parcial ? ' <span class="muted">(parcial)</span>' : ""}</td><td class="num">${pct(m.carteira)}</td><td class="num">${pct(m.cdi)}</td><td class="num">${pct(m.ipca)}</td></tr>`).join("")}</tbody></table></div>`;
    } catch (err) {
      $("pl-rend").innerHTML = `<p class="neg">Não deu para comparar (${e(err.message)}).</p>`;
    }
  }

  async function salvarConfig(form, corpo) {
    const r = await (await fetch("/api/planejamento/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) })).json();
    form.querySelector('[role="alert"]').textContent = r.ok ? "" : r.erro;
    if (r.ok) { document.activeElement?.blur(); await carregar(); window.toast?.("Salvo.", "ok"); }
  }
  $("pl-res-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const f = ev.currentTarget;
    salvarConfig(f, { gasto_mensal: f.gasto_mensal.value, reserva_meses: f.reserva_meses.value,
      reserva_ativos: [...f.querySelectorAll("#pl-res-ativos input:checked")].map((c) => c.value) });
  });
  $("pl-ap-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    salvarConfig(ev.currentTarget, { aporte_meta: ev.currentTarget.aporte_meta.value });
  });

  // as caixas de escolha dos ativos: quem já está em outro objetivo diz qual, para a pessoa saber que vai mudar de lugar
  function marcar(id) {
    const meus = (D.objetivos.find((o) => String(o.id) === String(id)) || {}).ativos || [];
    $("pl-ativos").innerHTML = D.ativos.map((a) => {
      const outro = D.objetivos.find((o) => String(o.id) !== String(id) && o.ativos.includes(a.id));
      return `<label><input type="checkbox" value="${a.id}" data-testid="pl-ativo-${e(a.ticker)}" ${meus.includes(a.id) ? "checked" : ""}> ${e(a.nome || a.ticker)} · ${brl(a.valor)}${outro ? ` <span class="muted">(em ${e(outro.nome)})</span>` : ""}</label>`;
    }).join("");
  }

  const form = $("pl-form");
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const corpo = { id: form.id.value, nome: form.nome.value, meta: form.meta.value, prazo: form.prazo.value,
      ativos: [...form.querySelectorAll("#pl-ativos input:checked")].map((c) => c.value) };
    const r = await (await fetch("/api/objetivos", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) })).json();
    $("pl-erro").textContent = r.ok ? "" : r.erro;
    if (r.ok) { form.reset(); await carregar(); }
  });
  // o campo oculto não volta sozinho no reset
  form.addEventListener("reset", () => { form.querySelector('[name="id"]').value = ""; $("pl-erro").textContent = ""; setTimeout(() => D && marcar(""), 0); });

  $("pl-obj").addEventListener("click", async (ev) => {
    const ed = ev.target.closest("[data-pl-editar]"), ex = ev.target.closest("[data-pl-excluir]");
    if (ed) {
      const o = D.objetivos.find((x) => String(x.id) === ed.dataset.plEditar);
      form.querySelector('[name="id"]').value = o.id;
      form.nome.value = o.nome; form.meta.value = n(o.meta); form.prazo.value = o.prazo || "";
      marcar(o.id);
      form.nome.focus();
    }
    if (ex && confirm("Excluir este objetivo? Os ativos continuam na carteira.")) {
      await fetch("/api/objetivos/" + ex.dataset.plExcluir, { method: "DELETE" });
      form.reset();
      await carregar();
    }
  });

  async function avisar() {
    try {
      const v = (await (await fetch("/api/planejamento", { cache: "no-store" })).json()).vencimentos;
      const perto = v.com_data.filter((x) => x.situacao !== "longe");
      $("pl-aviso").classList.toggle("hidden", !perto.length);
      $("pl-aviso").innerHTML = perto.map((x) => `<div><strong>${e(x.nome || x.ticker)}</strong> ${quando(x)} (${dataBR(x.vencimento)}) · ${brl(x.valor)}</div>`).join("");
    } catch (err) { console.error(err); }
  }

  $("pl-rel-mes").value = new Date().toLocaleDateString("sv-SE").slice(0, 7);
  const abrirAba = () => { carregar(); carregarRendimento(); };
  window.ganchoAba("planejamento", abrirAba);
  window.ganchoAba("carteira", avisar);
  if ($("tab-planejamento").classList.contains("active")) abrirAba();
  if ($("tab-carteira").classList.contains("active")) avisar();
})();
