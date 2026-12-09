import { collegaPaginazione } from "./paginazione.js";
import { formatoData, mostraEsito, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const numero = new Intl.NumberFormat("it-IT", { maximumFractionDigits: 2 });
const dataVisita = new Intl.DateTimeFormat("it-IT", { dateStyle: "long", timeZone: "Europe/Rome" });

function mostraIndicatori({ indicatori, medie, distribuzione }) {
  const { feedback_ricevuti, soddisfazione_media, percentuale_positive, tasso_risposta,
    prenotazioni_con_feedback, prenotazioni_idonee } = indicatori;
  el("stat-feedback-ricevuti").textContent = numero.format(feedback_ricevuti);
  el("stat-feedback-media").textContent = soddisfazione_media === null ? "—" : numero.format(soddisfazione_media) + " / 5";
  el("stat-feedback-positive").textContent = percentuale_positive === null ? "—" : numero.format(percentuale_positive) + "%";
  el("stat-feedback-risposta").textContent = tasso_risposta === null ? "—" : numero.format(tasso_risposta) + "%";
  el("coorte-feedback").textContent = numero.format(prenotazioni_con_feedback) + " su "
    + numero.format(prenotazioni_idonee) + " prenotazioni idonee con feedback.";
  for (const riga of el("medie-feedback").children) {
    const valore = medie[riga.dataset.campo];
    const barra = riga.querySelector("meter");
    barra.hidden = valore === null;
    barra.value = valore ?? 0;
    riga.querySelector("strong").textContent = valore === null ? "—" : numero.format(valore) + " / 5";
  }
  const massimo = Math.max(1, ...Object.values(distribuzione));
  for (const riga of el("distribuzione-feedback").children) {
    const barra = riga.querySelector("meter");
    barra.max = massimo;
    barra.value = distribuzione[riga.dataset.voto];
    riga.querySelector("strong").textContent = numero.format(barra.value);
  }
}

/** Il testo libero viene inserito come testo, anche se contiene markup. */
function voceFeedback(risposta) {
  const riga = el("modello-riga-feedback").content.cloneNode(true);
  riga.querySelector("[data-titolo]").textContent = risposta.esperienze.join(" + ");
  riga.querySelector("[data-meta]").textContent = risposta.formula + " · Visita del "
    + dataVisita.format(new Date(risposta.data_visita)) + " · Inviato il "
    + formatoData.format(new Date(risposta.creato_il)) + " · " + risposta.punteggi.punteggio_complessivo + " / 5";
  riga.querySelector("[data-note]").textContent = risposta.note || "Nessuna osservazione.";
  for (const [campo, valore] of Object.entries(risposta.punteggi)) {
    riga.querySelector('[data-punteggio="' + campo + '"]').textContent = valore + " / 5";
  }
  return riga;
}

export function collegaFeedback(gestisciErrore) {
  const filtri = el("filtri-feedback");
  const esito = el("stato-feedback-admin");
  let filtriApplicati = new URLSearchParams(new FormData(filtri));
  const paginazione = collegaPaginazione(el("pagine-feedback"), {
    metadati: (dati) => dati.elenco,
    leggi(pagina, filtriCorrenti) {
      const parametri = new URLSearchParams(filtriCorrenti);
      parametri.set("pagina", pagina);
      mostraEsito(esito, "Caricamento…");
      return richiesta("/api/admin/feedback?" + parametri);
    },
    mostra(risultato) {
      mostraIndicatori(risultato);
      const { elementi } = risultato.elenco;
      el("elenco-feedback").replaceChildren(...elementi.map(voceFeedback));
      el("elenco-feedback-vuoto").hidden = elementi.length > 0;
      el("dati-feedback-admin").hidden = false;
      mostraEsito(esito, "");
    },
    errore(errore) {
      el("dati-feedback-admin").hidden = true;
      gestisciErrore(errore, esito);
    },
  });
  function carica() {
    const parametri = new URLSearchParams(filtriApplicati);
    parametri.set("solo_note", el("feedback-solo-note").checked ? "1" : "");
    return paginazione.carica(parametri);
  }

  filtri.elements.periodo.addEventListener("change", () => {
    const personalizzato = filtri.elements.periodo.value === "personalizzato";
    for (const nome of ["da", "a"]) {
      const campo = filtri.elements[nome];
      campo.parentElement.hidden = !personalizzato;
      campo.disabled = !personalizzato;
    }
  });
  filtri.addEventListener("submit", (evento) => {
    evento.preventDefault();
    filtriApplicati = new URLSearchParams(new FormData(filtri));
    carica();
  });
  el("feedback-solo-note").addEventListener("change", () => carica());
  return carica;
}
