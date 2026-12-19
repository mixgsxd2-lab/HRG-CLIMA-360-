// Interações simples da interface (sem dependências).
document.addEventListener("DOMContentLoaded", () => {
  // Menu no celular
  const botaoMenu = document.querySelector("[data-menu-toggle]");
  const menu = document.querySelector("[data-menu]");
  if (botaoMenu && menu) botaoMenu.addEventListener("click", () => menu.classList.toggle("aberto"));

  // Confirmação antes de ações destrutivas
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (ev) => {
      if (!confirm(form.dataset.confirm)) ev.preventDefault();
    });
  });

  // Troca de estado direto na lista
  document.querySelectorAll("select[data-auto-submit]").forEach((sel) => {
    sel.addEventListener("change", () => sel.form.submit());
  });

  // Seleção de etiquetas
  const barra = document.querySelector("[data-etiquetas]");
  if (barra) {
    const itens = [...document.querySelectorAll("[data-item]")];
    const todos = barra.querySelector("[data-marcar-todos]");
    const contador = barra.querySelector("[data-contador]");
    const atualizar = () => {
      const ids = itens.filter((i) => i.checked).map((i) => i.value);
      const qs = ids.length ? "?ids=" + ids.join(",") : "";
      barra.querySelector('[data-acao="pdf"]').href = barra.dataset.pdf + qs;
      barra.querySelector('[data-acao="zip"]').href = barra.dataset.zip + qs;
      barra.querySelector('[data-acao="imprimir"]').href = barra.dataset.imprimir + qs;
      contador.textContent = ids.length
        ? `${ids.length} selecionado(s)`
        : `Todos os ${itens.length} aparelhos`;
      todos.checked = ids.length === itens.length && itens.length > 0;
    };
    itens.forEach((i) => i.addEventListener("change", atualizar));
    todos.addEventListener("change", () => {
      itens.forEach((i) => (i.checked = todos.checked));
      atualizar();
    });
    // Links dentro do cartão não devem marcar o checkbox
    document.querySelectorAll(".etq a").forEach((a) => a.addEventListener("click", (e) => e.stopPropagation()));
  }
});
