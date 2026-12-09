import { euro, formatoData } from "./api.js";

const dataItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", weekday: "long", day: "numeric", month: "long", year: "numeric",
});
const oraItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", hour: "2-digit", minute: "2-digit",
});
const dataBreve = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", day: "numeric", month: "short", year: "numeric",
});
const fasciaBreve = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", dateStyle: "medium", timeStyle: "short",
});
const stati = { in_corso: "In corso", prossima: "Prossimamente", archivio: "Archivio" };
const etichette = { autonoma: "Visita autonoma", guidata: "Visita guidata", mostra: "Mostra temporanea" };

export function dataLeggibile(valore) {
  return dataItaliana.format(new Date(valore + "T12:00:00Z"));
}

export function ora(sessione) {
  return oraItaliana.format(new Date(sessione.inizio_utc));
}

export function disponibilita(sessione) {
  const posti = sessione.disponibilita;
  if (posti === 0) return "Esaurita";
  if (posti === 1) return "Ultimo posto disponibile";
  return posti <= 5 ? "Ultimi " + posti + " posti" : posti + " posti disponibili";
}

/** Applica lo stesso stato visivo alle schede e alle fasce del modulo. */
export function indicaDisponibilita(elemento, sessione) {
  const posti = sessione.disponibilita;
  elemento.textContent = disponibilita(sessione);
  if (posti <= 5) {
    elemento.classList.add("stato-disponibilita", posti === 0 ? "stato-esaurita" : "stato-limitata");
  }
}

export function aggiungiDisponibilita(contenitore, sessione) {
  const stato = document.createElement("span");
  indicaDisponibilita(stato, sessione);
  contenitore.append(" · ", stato);
}

/** Costruisce la stessa card per le esperienze e per gli orari di un giorno. */
export function creaScheda(elemento, { tariffe, prenota, perGiorno = false, periodo, dataSelezionata, inEvidenza = false }) {
  const frammento = document.getElementById("modello-visita").content.cloneNode(true);
  const { modalita, titolo, categoria } = elemento;
  const mostra = modalita === "mostra";
  const durata = elemento.durata_minuti + " min" + (modalita === "autonoma" ? " indicativi" : "");
  const etichetta = etichette[modalita];
  const scheda = frammento.querySelector("article");
  scheda.classList.add("visita-" + modalita);
  frammento.querySelector('[data-icona="' + modalita + '"]').removeAttribute("hidden");
  frammento.querySelector("h3").textContent = titolo;
  frammento.querySelector(".categoria-visita").textContent =
    etichetta + (periodo ? " · " + stati[periodo.stato] : perGiorno || mostra || categoria === etichetta ? "" : " · " + categoria);
  const descrizione = frammento.querySelector(".descrizione");
  descrizione.textContent = perGiorno
    ? [ora(elemento), mostra ? "" : durata].filter(Boolean).join(" · ")
    : elemento.descrizione;
  if (perGiorno) aggiungiDisponibilita(descrizione, elemento);
  if (!perGiorno) indicaPeriodo(frammento, periodo);
  if (periodo?.stato === "archivio") {
    frammento.querySelector(".azioni").remove();
    return frammento;
  }
  function prezzo(voce) {
    const quota = voce.quota_prenotazione_cent;
    return euro(voce.prezzo_persona_cent) + (mostra ? " a persona" : " tariffa intera")
      + (quota ? " + " + euro(quota) + " per prenotazione" : "");
  }
  frammento.querySelector(".durata-visita").textContent = perGiorno
    ? tariffe.filter((voce) => elemento.formule_applicabili.includes(voce.id))
      .map((voce) => voce.etichetta + " · " + prezzo(voce)).join(" · ")
    : [mostra ? "" : durata, prezzo(tariffe[0]), modalita === "autonoma" ? "Audioguida facoltativa" : ""]
      .filter(Boolean).join(" · ");
  if (!perGiorno) indicaProssimaFascia(frammento, elemento.prossima, dataSelezionata, mostra);

  const pulsante = frammento.querySelector(".scegli");
  const fascia = perGiorno ? elemento : elemento.prossima;
  const esaurita = fascia?.disponibilita === 0;
  if (esaurita || perGiorno) {
    pulsante.textContent = esaurita ? "Posti esauriti" : "Prenota";
    pulsante.disabled = esaurita;
  }
  pulsante.setAttribute("aria-label", (esaurita ? "Posti esauriti per " : perGiorno ? "Prenota " : "Scopri gli orari per ") + titolo);
  pulsante.addEventListener("click", () => prenota(elemento, perGiorno ? elemento : null));
  if (inEvidenza) presentaInEvidenza(scheda, periodo);
  return frammento;
}

function indicaPeriodo(scheda, periodo) {
  if (!periodo) return;
  const date = scheda.querySelector(".periodo-mostra");
  const inizio = new Date(periodo.data_inizio + "T12:00:00Z");
  const fine = new Date(periodo.data_fine + "T12:00:00Z");
  date.textContent = dataBreve.formatRange(inizio, fine);
  date.hidden = false;
}

/** Usa la fascia individuata dal server, che privilegia gli orari con posti liberi. */
function indicaProssimaFascia(scheda, prossima, dataSelezionata, mostra) {
  const nota = scheda.querySelector(".prossima-visita");
  if (prossima) {
    const prefisso = dataSelezionata ? "Fascia del giorno · " : prossima.disponibilita ? "Prossima disponibilità · " : "Prossima fascia · ";
    const data = (mostra ? fasciaBreve : formatoData).format(new Date(prossima.inizio_utc));
    nota.textContent = prefisso + data;
    aggiungiDisponibilita(nota, prossima);
  } else {
    nota.textContent = dataSelezionata ? "Nessuna fascia per il giorno selezionato." : "Nessuna fascia futura in programma.";
  }
  nota.hidden = false;
}


/** La mostra principale riusa la card e accosta il testo a una sola illustrazione. */
function presentaInEvidenza(scheda, periodo) {
  scheda.classList.add("mostra-principale");
  const corpo = document.createElement("div");
  corpo.className = "corpo-mostra";
  corpo.append(...scheda.childNodes);
  const figura = document.createElement("div");
  figura.className = "mostra-figura";
  if (periodo.illustrazione === "carta") {
    figura.append(document.getElementById("illustrazione-mostra").content.cloneNode(true));
  } else {
    figura.setAttribute("aria-hidden", "true");
  }
  scheda.append(corpo, figura);
}
