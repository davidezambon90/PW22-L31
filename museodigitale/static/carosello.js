/** Allinea i comandi alla posizione reale, anche dopo uno scorrimento touch o da tastiera. */
export function collegaCarosello(elenco, controlli, indicatori, precedente, successiva) {
  let posizioni = [0];
  let etichetta = "";
  const riduciMoto = matchMedia("(prefers-reduced-motion: reduce)");

  function vai(indice) {
    elenco.scrollTo({ left: posizioni[indice], behavior: riduciMoto.matches ? "instant" : "smooth" });
  }

  function corrente() {
    return posizioni.reduce((migliore, posizione, indice) =>
      Math.abs(posizione - elenco.scrollLeft) < Math.abs(posizioni[migliore] - elenco.scrollLeft) ? indice : migliore, 0);
  }

  function segnaPagina() {
    const indice = corrente();
    precedente.disabled = indice === 0;
    successiva.disabled = indice === posizioni.length - 1;
    [...indicatori.children].forEach((pulsante, i) => {
      pulsante.setAttribute("aria-current", i === indice ? "true" : "false");
    });
  }

  function aggiorna() {
    const prima = elenco.firstElementChild;
    const massimo = Math.max(0, elenco.scrollWidth - elenco.clientWidth);
    const stile = getComputedStyle(elenco);
    const passo = prima ? (prima.getBoundingClientRect().width + parseFloat(stile.columnGap))
      * Number(stile.getPropertyValue("--colonne")) : 1;
    posizioni = massimo && passo ? Array.from({ length: Math.ceil((massimo - 1) / passo) + 1 },
      (_, i) => Math.min(i * passo, massimo)) : [0];
    const paginaUnica = posizioni.length <= 1;
    controlli.hidden = paginaUnica;
    precedente.hidden = paginaUnica;
    successiva.hidden = paginaUnica;
    if (!paginaUnica && indicatori.childElementCount !== posizioni.length) {
      indicatori.replaceChildren(...posizioni.map((_, i) => {
        const pulsante = document.createElement("button");
        pulsante.type = "button";
        pulsante.addEventListener("click", () => vai(i));
        return pulsante;
      }));
    }
    for (const [indice, pulsante] of [...indicatori.children].entries()) {
      pulsante.setAttribute("aria-label", "Pagina " + (indice + 1) + " · " + etichetta);
    }
    segnaPagina();
  }

  precedente.addEventListener("click", () => vai(Math.max(0, corrente() - 1)));
  successiva.addEventListener("click", () => vai(Math.min(posizioni.length - 1, corrente() + 1)));
  elenco.addEventListener("scroll", segnaPagina, { passive: true });
  elenco.addEventListener("keydown", (evento) => {
    if (evento.target !== elenco) return;
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(evento.key)) return;
    evento.preventDefault();
    let indice = corrente();
    if (evento.key === "Home") indice = 0;
    if (evento.key === "End") indice = posizioni.length - 1;
    if (evento.key === "ArrowLeft") indice = Math.max(0, indice - 1);
    if (evento.key === "ArrowRight") indice = Math.min(posizioni.length - 1, indice + 1);
    vai(indice);
  });
  new ResizeObserver(aggiorna).observe(elenco);
  return (nome) => {
    etichetta = nome;
    precedente.setAttribute("aria-label", "Pagina precedente · " + nome);
    successiva.setAttribute("aria-label", "Pagina successiva · " + nome);
    indicatori.setAttribute("aria-label", "Pagine · " + nome);
    elenco.setAttribute("aria-label", "Carosello · " + nome);
    aggiorna();
  };
}
