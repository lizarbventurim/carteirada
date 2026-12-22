/* Ajustes: a chave "Abrir no celular". Dados: /api/celular */
(function () {
  const $ = (id) => document.getElementById(id);
  let D = null, trocando = false;

  async function chamar(corpo) {
    const r = await fetch("/api/celular", corpo ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) } : { cache: "no-store" });
    return r.json();
  }

  function render() {
    const pedeSenha = !D.tem_senha || trocando;
    $("cel-estado").textContent = D.ligado ? `Ligado. No celular, abra ${D.endereco}` : "Desligado.";
    $("cel-qr").hidden = !D.qr;
    $("cel-qr").innerHTML = D.qr || "";   // SVG gerado pelo próprio app (src/qr.py)
    // pelo celular só se vê; com CARTEIRADA_REDE quem manda é quem abriu o app
    $("cel-form").hidden = !D.local || D.fixo;
    $("cel-senha").hidden = !pedeSenha;
    $("cel-senha").required = pedeSenha;
    $("cel-senha").placeholder = D.tem_senha ? "Nova senha" : "Crie uma senha (8 ou mais)";
    $("cel-chave").textContent = trocando ? "Salvar senha" : D.ligado ? "Desligar" : "Ligar";
    $("cel-trocar").hidden = !D.tem_senha;
    $("cel-trocar").textContent = trocando ? "Cancelar" : "Trocar a senha";
  }

  async function carregar() {
    try { D = await chamar(); render(); } catch (e) { $("cel-erro").textContent = "Não deu para ler o estado da rede."; }
  }

  $("cel-form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const ligar = trocando ? D.ligado : !D.ligado;
    const r = await chamar({ ligar, senha: $("cel-senha").hidden ? "" : $("cel-senha").value });
    $("cel-erro").textContent = r.ok ? "" : r.erro;
    if (r.ok) { trocando = false; $("cel-senha").value = ""; }
    if ("ligado" in r) { D = r; render(); }
  });
  $("cel-trocar").addEventListener("click", () => { trocando = !trocando; $("cel-senha").value = ""; $("cel-erro").textContent = ""; render(); });

  window.ganchoAba("config", carregar);
  if ($("tab-config").classList.contains("active")) carregar();
})();
