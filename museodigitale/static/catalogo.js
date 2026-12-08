import { mostraEsito, richiesta } from "./api.js";

const elemento = (id) => document.getElementById(id);
const filtri = elemento("filtri-catalogo");
const elenco = elemento("elenco-visite");
const altreVisite = elemento("altre-visite");
const altreSessioni = elemento("altre-sessioni");
const selettoreGiorno = elemento("giorno-visita");
const formPrenota = elemento("form-prenota");
const formAnnulla = elemento("form-annulla");
const campoPosti = formPrenota.elements.posti;
const codiceConfermato = elemento("codice-confermato");
const dataItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", weekday: "long", day: "numeric", month: "long", year: "numeric",
});
const oraItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", hour: "2-digit", minute: "2-digit",
});

let paginaCatalogo = 1;
let paginaSessioni = 1;
let ricercaAttiva = new URLSearchParams();
let visitaScelta = null;
let sessioneScelta = null;
let richiestaCatalogo = 0;
let richiestaSessioni = 0;

function dataLeggibile(giorno) {
  return dataItaliana.format(new Date(giorno + "T12:00:00Z"));
}

function messaggio(errore) {
  return errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.";
}

function aggiungiVisita(visita) {
  const frammento = elemento("modello-visita").content.cloneNode(true);
  frammento.querySelector("h3").textContent = visita.titolo;
  frammento.querySelector(".descrizione").textContent = visita.descrizione;
  frammento.querySelector(".categoria-visita").textContent = visita.categoria;
  frammento.querySelector(".durata-visita").textContent = visita.durata_minuti + " min";
  const pulsante = frammento.querySelector(".scegli");
  pulsante.setAttribute("aria-label", "Vedi date per " + visita.titolo);
  pulsante.addEventListener("click", () => scegliVisita(visita));
  elenco.append(frammento);
}

/** Una risposta superata da nuovi filtri non deve sostituire i risultati correnti. */
async function caricaVisite(pagina = 1) {
  const richiestaCorrente = ++richiestaCatalogo;
  altreVisite.disabled = true;
  if (pagina === 1) {
    elenco.replaceChildren();
    altreVisite.hidden = true;
    mostraEsito(elemento("stato-visite"), "Caricamento delle visite…");
  }
  try {
    const parametri = new URLSearchParams(ricercaAttiva);
    parametri.set("pagina", pagina);
    const risultato = await richiesta("/api/esperienze?" + parametri);
    if (richiestaCorrente !== richiestaCatalogo) return;
    paginaCatalogo = risultato.pagina;
    risultato.elementi.forEach(aggiungiVisita);
    altreVisite.hidden = !risultato.ha_altre;
    const categoria = filtri.elements.categoria;
    const selezionata = categoria.value;
    categoria.replaceChildren(new Option("Tutte le categorie", ""));
    for (const nome of risultato.categorie) categoria.add(new Option(nome, nome));
    categoria.value = selezionata;
    const usaFiltri = [...ricercaAttiva.values()].some(Boolean);
    const statoVuoto = usaFiltri ? "Nessuna visita corrisponde alla ricerca." : "Il catalogo delle visite è ancora vuoto.";
    mostraEsito(elemento("stato-visite"), elenco.childElementCount ? "" : statoVuoto);
  } catch (errore) {
    if (richiestaCorrente === richiestaCatalogo) mostraEsito(elemento("stato-visite"), messaggio(errore), true);
  } finally {
    if (richiestaCorrente === richiestaCatalogo) altreVisite.disabled = false;
  }
}

async function scegliVisita(visita) {
  visitaScelta = visita;
  sessioneScelta = null;
  const richiestaCorrente = ++richiestaSessioni;
  const pannello = elemento("prenotazione");
  const titolo = elemento("titolo-prenota");
  titolo.textContent = visita.titolo;
  pannello.hidden = false;
  titolo.focus({ preventScroll: true });
  pannello.scrollIntoView({ block: "start" });
  selettoreGiorno.replaceChildren(new Option("Caricamento dei giorni…", ""));
  selettoreGiorno.disabled = true;
  elemento("scelta-sessione").hidden = true;
  altreSessioni.hidden = true;
  formPrenota.hidden = true;
  mostraEsito(elemento("stato-sessioni"), "");
  mostraEsito(elemento("stato-prenota"), "");

  try {
    const giorni = await richiesta("/api/esperienze/" + visita.id + "/date");
    if (richiestaCorrente !== richiestaSessioni) return;
    selettoreGiorno.replaceChildren(new Option(giorni.length ? "Seleziona un giorno" : "Nessun giorno disponibile", ""));
    for (const giorno of giorni) selettoreGiorno.add(new Option(dataLeggibile(giorno), giorno));
    selettoreGiorno.disabled = !giorni.length;
    const giornoFiltrato = ricercaAttiva.get("data");
    if (giorni.includes(giornoFiltrato)) selettoreGiorno.value = giornoFiltrato;
    if (selettoreGiorno.value) await caricaSessioni();
    else if (!giorni.length) mostraEsito(elemento("stato-sessioni"), "Le prossime date non sono ancora in programma.");
  } catch (errore) {
    if (richiestaCorrente === richiestaSessioni) {
      selettoreGiorno.replaceChildren(new Option("Giorni non disponibili", ""));
      mostraEsito(elemento("stato-sessioni"), messaggio(errore), true);
    }
  }
}

function aggiungiFascia(sessione) {
  const label = document.createElement("label");
  label.className = "fascia";
  const radio = document.createElement("input");
  radio.type = "radio";
  radio.name = "fascia";
  radio.disabled = !sessione.disponibilita;
  const ora = oraItaliana.format(new Date(sessione.inizio_utc));
  const orario = document.createElement("strong");
  orario.textContent = ora;
  const posti = document.createElement("span");
  posti.textContent = sessione.disponibilita
    ? sessione.disponibilita + (sessione.disponibilita === 1 ? " posto disponibile" : " posti disponibili")
    : "Esaurita";
  radio.addEventListener("change", () => {
    sessioneScelta = sessione;
    campoPosti.max = sessione.disponibilita;
    if (Number(campoPosti.value) > sessione.disponibilita) campoPosti.value = sessione.disponibilita;
    elemento("riepilogo").textContent = dataLeggibile(sessione.data_locale) + " · " + ora;
    formPrenota.hidden = false;
    mostraEsito(elemento("stato-prenota"), "");
  });
  label.append(radio, orario, posti);
  elemento("fasce").append(label);
}

/** Le fasce appartengono sempre al giorno selezionato e alla visita corrente. */
async function caricaSessioni(pagina = 1) {
  const richiestaCorrente = ++richiestaSessioni;
  if (pagina === 1) {
    elemento("fasce").replaceChildren();
    elemento("scelta-sessione").hidden = true;
    altreSessioni.hidden = true;
    sessioneScelta = null;
    formPrenota.hidden = true;
  }
  if (!selettoreGiorno.value) {
    mostraEsito(elemento("stato-sessioni"), "");
    return;
  }
  altreSessioni.disabled = true;
  mostraEsito(elemento("stato-sessioni"), "Caricamento delle fasce orarie…");
  try {
    const parametri = new URLSearchParams({ data: selettoreGiorno.value, pagina });
    const dati = await richiesta("/api/esperienze/" + visitaScelta.id + "/sessioni?" + parametri);
    if (richiestaCorrente !== richiestaSessioni) return;
    paginaSessioni = dati.pagina;
    dati.elementi.forEach(aggiungiFascia);
    const fasce = elemento("fasce");
    elemento("scelta-sessione").hidden = !fasce.childElementCount;
    altreSessioni.hidden = !dati.ha_altre;
    let stato = "";
    if (!fasce.childElementCount) stato = "Nessuna sessione per questo giorno.";
    else if (!dati.ha_altre && !fasce.querySelector("input:enabled")) stato = "Tutte le sessioni di questo giorno sono esaurite.";
    mostraEsito(elemento("stato-sessioni"), stato);
  } catch (errore) {
    if (richiestaCorrente === richiestaSessioni) mostraEsito(elemento("stato-sessioni"), messaggio(errore), true);
  } finally {
    if (richiestaCorrente === richiestaSessioni) altreSessioni.disabled = false;
  }
}

async function inviaPrenotazione(evento) {
  evento.preventDefault();
  const invia = formPrenota.querySelector("button");
  if (invia.disabled || !sessioneScelta) return;
  invia.disabled = true;
  const dati = Object.fromEntries(new FormData(formPrenota));
  dati.sessione_id = sessioneScelta.id;
  dati.posti = Number(dati.posti);
  mostraEsito(elemento("stato-prenota"), "");
  try {
    const risposta = await richiesta("/api/prenotazioni", { metodo: "POST", dati });
    codiceConfermato.value = risposta.codice;
    elemento("conferma").hidden = false;
    mostraEsito(elemento("stato-prenota"), "Prenotazione confermata.");
    formPrenota.reset();
    await caricaSessioni();
  } catch (errore) {
    mostraEsito(elemento("stato-prenota"), messaggio(errore), true);
    if (errore.stato === 409) await caricaSessioni();
  } finally {
    invia.disabled = false;
  }
}

async function inviaAnnullamento(evento) {
  evento.preventDefault();
  const invia = formAnnulla.querySelector("button");
  if (invia.disabled) return;
  invia.disabled = true;
  const dati = Object.fromEntries(new FormData(formAnnulla));
  try {
    await richiesta("/api/prenotazioni/annullamento", { metodo: "POST", dati });
    mostraEsito(elemento("stato-annulla"), "Prenotazione annullata.");
    formAnnulla.reset();
    if (dati.codice === codiceConfermato.value) {
      elemento("conferma").hidden = true;
      mostraEsito(elemento("stato-prenota"), "");
    }
    if (visitaScelta) await caricaSessioni();
  } catch (errore) {
    mostraEsito(elemento("stato-annulla"), messaggio(errore), true);
  } finally {
    invia.disabled = false;
  }
}

filtri.addEventListener("submit", (evento) => {
  evento.preventDefault();
  ricercaAttiva = new URLSearchParams(new FormData(filtri));
  caricaVisite();
});
elemento("azzera-filtri").addEventListener("click", () => {
  filtri.reset();
  ricercaAttiva = new URLSearchParams();
  caricaVisite();
});
altreVisite.addEventListener("click", () => caricaVisite(paginaCatalogo + 1));
selettoreGiorno.addEventListener("change", () => caricaSessioni());
altreSessioni.addEventListener("click", () => caricaSessioni(paginaSessioni + 1));
formPrenota.addEventListener("submit", inviaPrenotazione);
formAnnulla.addEventListener("submit", inviaAnnullamento);
elemento("copia-codice").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(codiceConfermato.value);
    mostraEsito(elemento("stato-prenota"), "Codice copiato.");
  } catch {
    codiceConfermato.focus();
    codiceConfermato.select();
    mostraEsito(elemento("stato-prenota"), "Codice selezionato. Usa il comando Copia del dispositivo.");
  }
});

caricaVisite();
