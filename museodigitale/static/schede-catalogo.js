import { euro, formatoData } from "./api.js";

const dataItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", weekday: "long", day: "numeric", month: "long", year: "numeric",
});
const oraItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", hour: "2-digit", minute: "2-digit",
});
const etichette = { autonoma: "Visita autonoma", guidata: "Visita guidata", mostra: "Mostra temporanea" };

export function dataLeggibile(valore) {
  return dataItaliana.format(new Date(valore + "T12:00:00Z"));
}

export function ora(sessione) {
  return oraItaliana.format(new Date(sessione.inizio_utc));
}

export function disponibilita(sessione) {
  if (!sessione.disponibilita) return "Esaurita";
  return sessione.disponibilita + (sessione.disponibilita === 1 ? " posto disponibile" : " posti disponibili");
}

/** Costruisce la stessa card per le esperienze e per gli orari di un giorno. */
export function creaScheda(elemento, { tariffe, prenota, perGiorno = false, periodo, dataSelezionata }) {
  const frammento = document.getElementById("modello-visita").content.cloneNode(true);
  const { modalita, titolo, categoria } = elemento;
  const mostra = modalita === "mostra";
  const durata = elemento.durata_minuti + " min" + (modalita === "autonoma" ? " indicativi" : "");
  const etichetta = etichette[modalita];
  frammento.querySelector("article").classList.add("visita-" + modalita);
  frammento.querySelector('[data-icona="' + modalita + '"]').removeAttribute("hidden");
  frammento.querySelector("h3").textContent = titolo;
  frammento.querySelector(".categoria-visita").textContent =
    perGiorno || mostra || categoria === etichetta ? etichetta : etichetta + " · " + categoria;
  frammento.querySelector(".descrizione").textContent = perGiorno
    ? [ora(elemento), mostra ? "" : durata, disponibilita(elemento)].filter(Boolean).join(" · ")
    : elemento.descrizione;
  if (!perGiorno) indicaPeriodo(frammento, periodo);
  if (periodo?.stato === "archivio") {
    frammento.querySelector(".azioni").remove();
    return frammento;
  }
  const unita = mostra ? " a persona" : " tariffa intera";
  frammento.querySelector(".durata-visita").textContent = perGiorno
    ? tariffe.filter((voce) => elemento.formule_applicabili.includes(voce.id))
      .map((voce) => voce.etichetta + " " + euro(voce.prezzo_persona_cent) + unita).join(" · ")
    : [mostra ? "" : durata, euro(tariffe[0].prezzo_persona_cent) + unita].filter(Boolean).join(" · ");
  if (!perGiorno) indicaProssimaFascia(frammento, elemento.prossima, dataSelezionata);

  const pulsante = frammento.querySelector(".scegli");
  if (perGiorno) {
    pulsante.textContent = "Prenota";
    pulsante.disabled = !elemento.disponibilita;
  }
  pulsante.setAttribute("aria-label", (perGiorno ? "Prenota " : "Scopri gli orari per ") + titolo);
  pulsante.addEventListener("click", () => prenota(elemento, perGiorno ? elemento : null));
  return frammento;
}

function indicaPeriodo(scheda, periodo) {
  if (!periodo) return;
  const date = scheda.querySelector(".periodo-mostra");
  date.textContent = "Dal " + dataLeggibile(periodo.data_inizio) + " al " + dataLeggibile(periodo.data_fine);
  date.hidden = false;
}

/** Usa la fascia individuata dal server, che privilegia gli orari con posti liberi. */
function indicaProssimaFascia(scheda, prossima, dataSelezionata) {
  const nota = scheda.querySelector(".prossima-visita");
  if (prossima) {
    const prefisso = dataSelezionata ? "Fascia del giorno · " : prossima.disponibilita ? "Prossima disponibilità · " : "Prossima fascia · ";
    nota.textContent = prefisso + formatoData.format(new Date(prossima.inizio_utc)) + " · " + disponibilita(prossima);
  } else {
    nota.textContent = dataSelezionata ? "Nessuna fascia per il giorno selezionato." : "Nessuna fascia futura in programma.";
  }
  nota.hidden = false;
}
