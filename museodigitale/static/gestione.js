import { euro, formatoData, mostraEsito, portaAlCampo, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const API = "/api/admin";

/** Riusa la sessione amministrativa per le anagrafiche e il registro delle prenotazioni. */
export function collegaGestione({ scrivi, gestisciErrore, aggiornaGuide, aggiornaVisite }) {
  const configurazioni = [
    { nome: "guida", rotta: "guide", titolo: "nome", aggiorna: aggiornaGuide },
    { nome: "mostra", rotta: "mostre", titolo: "titolo", aggiorna: aggiornaVisite },
  ];
  const caricatori = configurazioni.map(({ nome, rotta, titolo, aggiorna }) => {
    const form = el("form-" + nome);
    const esito = el("esito-" + nome);
    const intestazioneEditor = el("titolo-editor-" + nome);
    const titoloNuovo = intestazioneEditor?.textContent;
    const invia = form?.querySelector('button[type="submit"]');
    const ripristina = el("ripristina-" + nome);
    const dettaglio = nome === "guida" ? el("guida-dettaglio") : null;
    let id = null;

    function imposta(record) {
      id = record?.id ?? null;
      if (dettaglio) {
        // Il pannello dell'operatore presenta gli stessi dati senza campi modificabili.
        dettaglio.hidden = !record;
        el("guida-invito").hidden = Boolean(record);
        el("guida-nominativo").textContent = record?.nome ?? "";
        el("guida-stato-lettura").textContent = record ? statoGuida(record) : "";
        return;
      }
      form.reset();
      intestazioneEditor.textContent = record ? "Modifica " + nome : titoloNuovo;
      if (record) {
        for (const campo of form.elements) {
          if (campo.name && record[campo.name] !== undefined) campo.value = String(record[campo.name]);
        }
        portaAlCampo(form.elements[titolo]);
      }
      invia.textContent = record ? "Salva " + nome : "Crea " + nome;
      ripristina.hidden = !record;
      mostraEsito(esito, "");
    }

    async function carica() {
      const stato = el("stato-" + rotta);
      try {
        const dati = await richiesta(API + "/" + rotta);
        const lista = el("lista-" + rotta);
        lista.replaceChildren();
        if (dettaglio && id !== null) imposta(dati.find((record) => record.id === id));
        for (const record of dati) {
          const voce = document.createElement("li");
          const testo = document.createElement("div");
          const intestazione = document.createElement("h3");
          intestazione.textContent = record[titolo];
          const dettagli = document.createElement("p");
          dettagli.textContent = nome === "guida" ? statoGuida(record)
            : record.data_inizio + " → " + record.data_fine + " · " + record.capienza_predefinita + " posti";
          testo.append(intestazione, dettagli);
          voce.append(testo);
          const azione = document.createElement("button");
          azione.type = "button";
          azione.className = "bordo";
          azione.textContent = form ? "Modifica" : "Dettagli";
          if (dettaglio) {
            azione.setAttribute("aria-label", "Dettagli di " + record.nome);
            azione.setAttribute("aria-controls", dettaglio.id);
          }
          azione.addEventListener("click", () => {
            imposta(record);
            if (dettaglio) portaAlCampo(intestazioneEditor);
          });
          voce.append(azione);
          lista.append(voce);
        }
        mostraEsito(stato, dati.length ? "" : "Nessun elemento registrato.");
      } catch (errore) {
        gestisciErrore(errore, stato);
      }
    }

    form?.addEventListener("submit", async (evento) => {
      evento.preventDefault();
      if (invia.disabled) return;
      invia.disabled = true;
      const dati = Object.fromEntries(new FormData(form));
      if (nome === "guida") dati.attiva = dati.attiva === "true";
      else dati.capienza_predefinita = Number(dati.capienza_predefinita);
      try {
        await scrivi("/" + rotta + (id ? "/" + id : ""), id ? "PATCH" : "POST", dati);
        imposta();
        mostraEsito(esito, nome === "guida" ? "Guida salvata." : "Mostra salvata.");
        await Promise.all([carica(), aggiorna()]);
      } catch (errore) {
        gestisciErrore(errore, esito);
      } finally {
        invia.disabled = false;
      }
    });
    ripristina?.addEventListener("click", () => imposta());
    return carica;
  });

  collegaAudioguide(gestisciErrore);
  const caricaPrenotazioni = collegaRegistro(gestisciErrore);
  return { caricaGuide: caricatori[0], caricaMostre: caricatori[1], caricaPrenotazioni };
}

function statoGuida(guida) {
  return guida.attiva ? "Attiva" : "Inattiva";
}

function collegaRegistro(gestisciErrore) {
  const filtri = el("filtri-prenotazioni");
  const esito = el("stato-elenco-prenotazioni");
  const pagine = el("pagine-prenotazioni");
  let pagina = 1;
  let progressivo = 0;
  let attesa;
  richiesta("/api/listino").then(({ formule }) => {
    for (const formula of formule) filtri.elements.formula.add(new Option(formula.etichetta, formula.id));
    filtri.elements.formula.add(new Option("Storica", "storica"));
  }).catch((errore) => gestisciErrore(errore, esito));

  async function carica(numero = 1) {
    clearTimeout(attesa);
    const versione = ++progressivo;
    const parametri = new URLSearchParams(new FormData(filtri));
    parametri.set("pagina", numero);
    try {
      const risposta = await richiesta(API + "/prenotazioni?" + parametri);
      if (versione !== progressivo) return;
      pagina = numero;
      el("lista-prenotazioni").replaceChildren(...risposta.elementi.map(vocePrenotazione));
      pagine.hidden = pagina === 1 && !risposta.ha_altre;
      pagine.querySelector(".numero-pagina").textContent = "Pagina " + pagina;
      pagine.querySelector(".indietro").disabled = pagina <= 1;
      pagine.querySelector(".avanti").disabled = !risposta.ha_altre;
      mostraEsito(esito, risposta.elementi.length ? "" : "Nessuna prenotazione per i filtri selezionati.");
    } catch (errore) {
      if (versione === progressivo) gestisciErrore(errore, esito);
    }
  }

  filtri.elements.q.addEventListener("input", () => {
    // Invalida subito le risposte delle ricerche precedenti, anche durante il debounce.
    ++progressivo;
    clearTimeout(attesa);
    attesa = setTimeout(() => carica(), 300);
  });
  el("azzera-ricerca-prenotazioni").addEventListener("click", () => {
    filtri.elements.q.value = "";
    filtri.elements.q.focus();
    carica();
  });
  filtri.addEventListener("submit", (evento) => { evento.preventDefault(); carica(); });
  pagine.querySelector(".indietro").addEventListener("click", () => carica(pagina - 1));
  pagine.querySelector(".avanti").addEventListener("click", () => carica(pagina + 1));
  return carica;
}

function vocePrenotazione(record) {
  const li = document.createElement("li");
  const testo = document.createElement("div");
  const titolo = document.createElement("h3");
  titolo.textContent = record.nome + " · " + record.etichetta_formula;
  testo.append(titolo);
  for (const riga of [
    record.email + " · " + record.posti + " partecipanti · " + record.audioguide + " audioguide",
    ...record.accessi.map((accesso) => accesso.titolo + " · " + formatoData.format(new Date(accesso.inizio_utc)) + " · #" + accesso.id),
    "totale_cent" in record ? "Importo previsto " + euro(record.totale_cent) + " · " + record.stato : record.stato,
  ]) {
    const dettaglio = document.createElement("p");
    dettaglio.textContent = riga;
    testo.append(dettaglio);
  }
  if (record.tariffe_legacy) {
    const nota = document.createElement("p");
    nota.textContent = "Prenotazione precedente alla biglietteria differenziata.";
    if ("prezzo_persona_cent" in record && record.prezzo_persona_cent !== null) nota.textContent += " Prezzo unitario registrato " + euro(record.prezzo_persona_cent) + ".";
    testo.append(nota);
  } else {
    const dettaglio = document.createElement("details");
    const titoloTariffe = document.createElement("summary");
    titoloTariffe.textContent = record.biglietti ? "Dettaglio biglietti" : "Dettaglio tariffe";
    dettaglio.append(titoloTariffe);
    for (const riga of record.biglietti ?? record.dettaglio_tariffe) {
      const voce = document.createElement("p");
      voce.textContent = riga.etichetta + " · " + riga.quantita;
      if ("prezzo_unitario_cent" in riga) voce.textContent += " × " + euro(riga.prezzo_unitario_cent);
      dettaglio.append(voce);
    }
    testo.append(dettaglio);
  }
  li.append(testo);
  return li;
}

function collegaAudioguide(gestisciErrore) {
  const form = el("form-audio-giorno");
  const esito = el("totale-audio-giorno");
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    try {
      const dati = await richiesta(API + "/audioguide?" + new URLSearchParams(new FormData(form)));
      el("lista-audio-giorno").replaceChildren(...dati.sessioni.map((sessione) => {
        const voce = document.createElement("li");
        voce.textContent = formatoData.format(new Date(sessione.inizio_utc)) + " · " + sessione.titolo + " · " + sessione.audioguide;
        return voce;
      }));
      mostraEsito(esito, "Audioguide richieste per la giornata: " + dati.totale);
    } catch (errore) {
      gestisciErrore(errore, esito);
    }
  });
}
