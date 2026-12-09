/** Coordina caricamento, filtri applicati e navigazione di una lista paginata. */
export function collegaPaginazione(nodo, { leggi, mostra, errore, metadati = (dati) => dati }) {
  const riepilogo = nodo.querySelector(".riepilogo-paginazione");
  const conteggio = nodo.querySelector(".conteggio-pagina");
  const numero = nodo.querySelector(".numero-pagina");
  const azioni = nodo.querySelector(".azioni");
  const pulsanti = [...azioni.querySelectorAll("[data-destinazione]")];
  const formatta = new Intl.NumberFormat("it-IT");
  let versione = 0;
  let pagina = 1;
  let pagine = 0;
  let contesto;

  function abilita(caricamento) {
    for (const [indice, pulsante] of pulsanti.entries()) {
      pulsante.disabled = caricamento || (indice < 2 ? pagina <= 1 : pagina >= pagine);
    }
  }

  function invalida() {
    ++versione;
    abilita(true);
  }

  async function vai(destinazione, daPulsante = false, iniziale = false) {
    const corrente = ++versione;
    const attiva = () => corrente === versione;
    abilita(true);
    try {
      let dati = await leggi(destinazione, contesto, { iniziale });
      // Dopo una modifica, carica l'ultima pagina ancora disponibile.
      while (attiva() && metadati(dati).pagina > Math.max(1, metadati(dati).pagine)) {
        dati = await leggi(Math.max(1, metadati(dati).pagine), contesto, {});
      }
      if (!attiva()) return;
      const meta = metadati(dati);
      pagina = meta.pagina;
      pagine = meta.pagine;
      const primo = (pagina - 1) * meta.per_pagina + 1;
      const ultimo = primo + meta.elementi.length - 1;
      conteggio.textContent = meta.totale
        ? `${nodo.dataset.nome} ${formatta.format(primo)}–${formatta.format(ultimo)} di ${formatta.format(meta.totale)}`
        : nodo.dataset.vuoto;
      const navigabile = pagine > 1;
      numero.hidden = azioni.hidden = !navigabile;
      numero.textContent = navigabile ? `Pagina ${formatta.format(pagina)} di ${formatta.format(pagine)}` : "";
      mostra(dati, contesto);
      nodo.hidden = false;
      if (daPulsante) riepilogo.focus({ preventScroll: true });
    } catch (problema) {
      if (attiva()) {
        nodo.hidden = true;
        errore(problema);
      }
    } finally {
      if (attiva()) abilita(false);
    }
  }

  for (const pulsante of pulsanti) {
    pulsante.addEventListener("click", () => {
      const destinazioni = { prima: 1, precedente: pagina - 1, successiva: pagina + 1, ultima: pagine };
      vai(destinazioni[pulsante.dataset.destinazione], true);
    });
  }
  return {
    carica(nuovoContesto) {
      contesto = nuovoContesto;
      return vai(1, false, true);
    },
    aggiorna: () => vai(pagina),
    invalida,
    nascondi() {
      invalida();
      nodo.hidden = true;
    },
  };
}
