// Dash Brasil — formulários de envio nativo (Entrar e cadastros): um envio só, e nada se perde sem internet.
//
// protegerEnvio(form, { enviando, semRede, voltou }, janela = globalThis)
// - enviando: o rótulo do botão enquanto o envio sai ("Entrando…", "Criando conta…"). O segundo toque não envia de
//   novo: com rede lenta, dois envios do cadastro criam a conta no primeiro e mostram o "e-mail já existe" do segundo.
// - semRede: o aviso quando o aparelho está sem conexão. O envio não sai, e os campos continuam como estão (o POST
//   sem rede levaria à página de erro do navegador, e o que foi digitado se perderia).
// - voltou: o aviso quando a internet volta, para a pessoa tocar de novo. Nada é enviado sozinho.
// Nada fica guardado no aparelho (ADR 0017) e nenhum botão é desligado pelo sinal de rede, que às vezes erra.
// Voltar para a página (bfcache) destrava o formulário.
export function protegerEnvio(form, { enviando, semRede, voltou }, janela = globalThis) {
  if (!form) return;
  const botao = form.querySelector('button[type="submit"]');
  const rotulo = botao?.textContent;
  let esperandoRede = false;

  const avisar = (texto) => {
    let aviso = form.querySelector(".aviso");
    if (!aviso) {
      aviso = janela.document.createElement("p");
      aviso.className = "aviso";
      aviso.setAttribute("role", "alert");
      form.prepend(aviso);
    }
    aviso.hidden = false;
    aviso.textContent = texto;
    aviso.scrollIntoView?.({ block: "nearest" });  // no celular, o botão fica embaixo e o aviso, no topo do formulário
  };
  const destravar = () => {
    delete form.dataset.enviando;
    if (botao) { botao.disabled = false; botao.textContent = rotulo; }
  };

  form.addEventListener("submit", (e) => {
    if (form.dataset.enviando) { e.preventDefault(); return; }
    if (janela.navigator?.onLine === false) {
      e.preventDefault();
      esperandoRede = true;
      avisar(semRede);
      return;
    }
    esperandoRede = false;
    form.dataset.enviando = "1";
    if (botao) { botao.disabled = true; botao.textContent = enviando; }
  });
  janela.addEventListener("online", () => { if (esperandoRede) avisar(voltou); });
  janela.addEventListener("pageshow", (e) => { if (e.persisted) destravar(); });
}
