import { collegaPaginazione } from "./paginazione.js";
import { euro, formatoData, mostraEsito, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const API = "/api/admin";

export function collegaPanoramica(gestisciErrore) {
  const filtri = el("filtri-dashboard");
  const esito = el("stato-dashboard");
  const periodoSoddisfazione = el("panorama-soddisfazione");
  const esitoSoddisfazione = el("stato-soddisfazione");
  const interi = ["visite_future", "prenotazioni_attive", "posti_prenotati", "posti_totali", "posti_disponibili"];
  let progressivo = 0;

  async function carica() {
    const versione = ++progressivo;
    const intervallo = filtri.elements.periodo.value === "personalizzato";
    const { da, a } = filtri.elements;
    for (const campo of [da, a]) {
      campo.parentElement.hidden = !intervallo;
      campo.disabled = !intervallo;
    }
    const problema = intervallo && (!da.value || !a.value
      ? "Seleziona inizio e fine dell’intervallo."
      : a.value < da.value ? "La data finale deve seguire quella iniziale." : "");
    const parametri = new URLSearchParams(new FormData(filtri));
    parametri.set("periodo_soddisfazione", periodoSoddisfazione.value);
    if (problema) {
      // La soddisfazione resta disponibile durante la compilazione dei filtri operativi.
      mostraEsito(esito, problema);
      parametri.set("periodo", "oggi");
    }
    try {
      const dati = await richiesta(API + "/dashboard?" + parametri);
      if (versione !== progressivo) return;
      el("feedback_ricevuti").textContent = dati.feedback_ricevuti.toLocaleString("it-IT");
      el("soddisfazione_media").textContent = dati.soddisfazione_media === null
        ? "—" : dati.soddisfazione_media.toLocaleString("it-IT") + " / 5";
      mostraEsito(esitoSoddisfazione, "");
      if (problema) return;
      for (const chiave of interi) el(chiave).textContent = dati[chiave].toLocaleString("it-IT");
      const totale = el("totale_previsto_cent");
      if (totale && "totale_previsto_cent" in dati) {
        totale.textContent = euro(dati.totale_previsto_cent);
        totale.style.setProperty("--caratteri-importo", totale.textContent.length);
        totale.parentElement.classList.toggle("importo-lungo", totale.textContent.length > 16);
      }
      const annullate = el("prenotazioni_annullate");
      if (annullate) annullate.textContent = dati.prenotazioni_annullate.toLocaleString("it-IT");
      el("audioguide_totali").textContent = dati.audioguide.toLocaleString("it-IT");
      el("tasso_occupazione").textContent = dati.tasso_occupazione === null ? "—"
        : (dati.tasso_occupazione / 100).toLocaleString("it-IT", { style: "percent", maximumFractionDigits: 1 });
      mostraDistribuzione(dati.per_fascia);
      mostraEsito(esito, dati.visite_future ? "" : "Nessuna sessione per i filtri selezionati.");
    } catch (errore) {
      if (versione === progressivo) gestisciErrore(errore, problema ? esitoSoddisfazione : esito);
    }
  }

  filtri.addEventListener("change", carica);
  periodoSoddisfazione.addEventListener("change", carica);
  filtri.addEventListener("submit", (evento) => evento.preventDefault());
  return carica;
}

function mostraDistribuzione(fasce) {
  const massimo = Math.max(1, ...fasce.map((fascia) => fascia.prenotazioni));
  el("stato-distribuzione").textContent = fasce.length ? "" : "Nessuna prenotazione attiva nel periodo.";
  el("distribuzione-orari").replaceChildren(...fasce.map((fascia) => {
    const riga = document.createElement("li");
    const ora = document.createElement("span");
    ora.textContent = fascia.ora;
    const barra = document.createElement("meter");
    barra.max = massimo;
    barra.value = fascia.prenotazioni;
    barra.setAttribute("aria-label", "Prenotazioni delle " + fascia.ora);
    const valore = document.createElement("strong");
    valore.textContent = fascia.prenotazioni;
    riga.append(ora, barra, valore);
    return riga;
  }));
}

export function collegaOrari(scrivi, gestisciErrore) {
  const form = el("form-orari");
  const righe = [...form.querySelectorAll("fieldset")];
  const invia = form.querySelector('button[type="submit"]');
  const esito = el("esito-orari");

  function campi(riga, aperto) {
    for (const input of riga.querySelectorAll('input[type="time"]')) {
      input.disabled = !aperto;
      input.required = aperto && input.name !== "ultimo_ingresso";
    }
  }

  function mostra(dati) {
    for (const giorno of dati.giorni) {
      const riga = righe[giorno.giorno - 1];
      riga.querySelector('[name="aperto"]').checked = giorno.aperto;
      for (const campo of ["apertura", "chiusura", "ultimo_ingresso"]) {
        riga.querySelector('[name="' + campo + '"]').value = giorno[campo] || "";
      }
      campi(riga, giorno.aperto);
    }
    const lista = el("lista-orari-avvisi");
    lista.replaceChildren(...dati.sessioni_da_verificare.map((sessione) => {
      const voce = document.createElement("li");
      voce.textContent = "#" + sessione.id + " · " + sessione.titolo + " · "
        + formatoData.format(new Date(sessione.inizio_utc)) + " · " + sessione.motivo;
      return voce;
    }));
    mostraEsito(el("stato-orari-avvisi"), lista.childElementCount
      ? lista.childElementCount + " appuntamenti già programmati richiedono una verifica." : "Nessuna sessione da verificare.");
  }

  async function carica() {
    if (invia) invia.disabled = true;
    try {
      mostra(await richiesta(API + "/orari"));
      if (invia) invia.disabled = false;
    } catch (errore) {
      gestisciErrore(errore, esito);
    }
  }

  for (const riga of righe) {
    const aperto = riga.querySelector('[name="aperto"]');
    aperto.addEventListener("change", () => campi(riga, aperto.checked));
  }

  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (!invia) return;
    invia.disabled = true;
    const giorni = righe.map((riga) => ({
      giorno: Number(riga.dataset.giorno),
      aperto: riga.querySelector('[name="aperto"]').checked,
      apertura: riga.querySelector('[name="apertura"]').value,
      chiusura: riga.querySelector('[name="chiusura"]').value,
      ultimo_ingresso: riga.querySelector('[name="ultimo_ingresso"]').value,
    }));
    try {
      mostra(await scrivi("/orari", "PUT", { giorni }));
      mostraEsito(esito, "Orari di apertura aggiornati.");
    } catch (errore) {
      gestisciErrore(errore, esito);
    } finally {
      invia.disabled = false;
    }
  });
  return carica;
}

export function collegaInformazioni(scrivi, gestisciErrore) {
  const form = el("filtri-informazioni");
  const esito = el("stato-elenco-informazioni");
  const categorie = new Map([...form.elements.categoria.options].map((opzione) => [opzione.value, opzione.textContent]));

  function voce(record) {
    const li = document.createElement("li");
    const dettaglio = document.createElement("details");
    const titolo = document.createElement("summary");
    titolo.textContent = record.nome + " · " + categorie.get(record.categoria) + " · " + (record.gestita ? "Gestita" : "Nuova");
    const email = document.createElement("p");
    email.textContent = record.email + " · " + formatoData.format(new Date(record.creata_il));
    const messaggio = document.createElement("p");
    messaggio.className = "messaggio-informazioni";
    messaggio.textContent = record.messaggio;
    dettaglio.append(titolo, email, messaggio);
    li.append(dettaglio);
    if (!record.gestita) {
      const pulsante = document.createElement("button");
      pulsante.type = "button";
      pulsante.className = "bordo";
      pulsante.textContent = "Segna come gestita";
      pulsante.addEventListener("click", async () => {
        pulsante.disabled = true;
        try {
          await scrivi("/richieste-informazioni/" + record.id, "PATCH", { gestita: true });
          await paginazione.aggiorna();
          mostraEsito(esito, "Richiesta contrassegnata come gestita.");
        } catch (errore) {
          gestisciErrore(errore, esito);
          pulsante.disabled = false;
        }
      });
      li.append(pulsante);
    }
    return li;
  }

  const paginazione = collegaPaginazione(el("pagine-informazioni"), {
    leggi(pagina, filtriApplicati) {
      const parametri = new URLSearchParams(filtriApplicati);
      parametri.set("pagina", pagina);
      return richiesta(API + "/richieste-informazioni?" + parametri);
    },
    mostra(dati) {
      el("lista-informazioni").replaceChildren(...dati.elementi.map(voce));
      mostraEsito(esito, dati.elementi.length ? "" : "Nessuna richiesta per i filtri selezionati.");
    },
    errore: (errore) => gestisciErrore(errore, esito),
  });

  const carica = () => paginazione.carica(new FormData(form));
  form.addEventListener("submit", (evento) => { evento.preventDefault(); carica(); });
  return carica;
}
