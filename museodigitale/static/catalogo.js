import { collegaCarosello } from "./carosello.js";
import { creaScheda, dataLeggibile, disponibilita, ora } from "./schede-catalogo.js";
import { euro, formatoData, mostraEsito, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const filtri = el("filtri-catalogo");
const formGiorno = el("ricerca-giorno");
const form = el("form-prenota");
const giorno = el("giorno-visita");
const formula = el("formula");
const mostra = el("fascia-mostra");
const biglietti = el("biglietti-prenota");
const campiTariffa = [...form.querySelectorAll("[data-categoria] input")];
const famiglia = form.elements.famiglia;
const audioguide = form.elements.audioguide;
const aggiornaCarosello = collegaCarosello(
  el("elenco-guidata"), el("controlli-guidate"), el("pagine-guidate"), el("guidate-indietro"), el("guidate-avanti"),
);
const modalitaCatalogo = ["autonoma", "guidata", "mostra"];
const listino = JSON.parse(el("listino-iniziale").textContent);
let ricerca = new URLSearchParams();
let percorso = "esperienze";
let paginaGiorno = 1;
let paginaFasce = 1;
let visitaScelta;
let sessioneScelta;
let quote;
let versioneCatalogo = 0;
let versioneFasce = 0;
let versioneMostra = 0;
let versioneQuote = 0;
let attesaPreventivo;
let prenotazioneInCorso = false;

function messaggio(errore) {
  return errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.";
}

function listinoModalita(modalita) {
  return listino.formule.filter((voce) => voce.modalita === modalita);
}

async function tutteLeEsperienze() {
  const elementi = [];
  const parametri = new URLSearchParams(ricerca);
  parametri.set("dettagli", "1");
  let pagina = 1;
  let risultato;
  do {
    parametri.set("pagina", pagina++);
    risultato = await richiesta("/api/esperienze?" + parametri);
    elementi.push(...risultato.elementi);
  } while (risultato.ha_altre);
  return { elementi, categorie: risultato.categorie };
}

function presentaMostre(mostre, esperienze) {
  const principale = el("mostra-principale");
  const secondarie = el("mostre-secondarie");
  const archivio = el("elenco-mostra-archivio");
  for (const gruppo of [principale, secondarie, archivio]) gruppo.replaceChildren();

  // Le date ISO permettono di ordinare senza dipendere dall’ordine del catalogo filtrato.
  const attive = mostre.filter((voce) => voce.stato !== "archivio" && esperienze.has(voce.visita_id));
  attive.sort((a, b) => Number(b.stato === "in_corso") - Number(a.stato === "in_corso")
    || a.data_inizio.localeCompare(b.data_inizio) || a.id - b.id);

  function aggiungi(periodo, destinazione) {
    destinazione.append(creaScheda(esperienze.get(periodo.visita_id), {
      tariffe: listinoModalita("mostra"), prenota: scegliVisita, periodo,
      inEvidenza: destinazione === principale, dataSelezionata: ricerca.get("data"),
    }));
  }

  attive.forEach((voce, indice) => aggiungi(voce, indice === 0 ? principale : secondarie));
  [...mostre].reverse().filter((voce) => voce.stato === "archivio" && esperienze.has(voce.visita_id))
    .forEach((voce) => aggiungi(voce, archivio));
  principale.hidden = !principale.childElementCount;
  secondarie.hidden = !secondarie.childElementCount;
  el("mostre-archivio").hidden = !archivio.childElementCount;
  el("link-archivio").hidden = el("mostre-archivio").hidden;
  if (location.hash === "#mostre-archivio") el("mostre-archivio").open = true;
}

async function caricaEsperienze(versione) {
  const [risultato, mostre] = await Promise.all([tutteLeEsperienze(), richiesta("/api/mostre")]);
  if (versione !== versioneCatalogo) return;
  const categoria = filtri.elements.categoria;
  const precedente = categoria.value;
  categoria.replaceChildren(new Option("Tutte le categorie", ""));
  for (const nome of risultato.categorie) categoria.add(new Option(nome, nome));
  categoria.value = precedente;
  const esposizioni = new Map();
  for (const modalita of ["autonoma", "guidata"]) el("elenco-" + modalita).replaceChildren();
  for (const elemento of risultato.elementi) {
    if (elemento.modalita === "mostra") {
      esposizioni.set(elemento.id, elemento);
    } else {
      el("elenco-" + elemento.modalita).append(creaScheda(elemento, {
        tariffe: listinoModalita(elemento.modalita), prenota: scegliVisita, dataSelezionata: ricerca.get("data"),
      }));
    }
  }
  presentaMostre(mostre, esposizioni);
  for (const modalita of modalitaCatalogo) {
    const vuota = !el("elenco-" + modalita).querySelector(".visita");
    el("catalogo-" + modalita).hidden = vuota;
    el("link-" + modalita).hidden = vuota;
  }
  const haRisultati = Boolean(el("elenco-visite").querySelector(".visita"));
  el("elenco-visite").hidden = !haRisultati;
  el("elenco-guidata").scrollLeft = 0;
  aggiornaCarosello();
  mostraEsito(el("stato-visite"), haRisultati ? "" : "Nessuna esperienza corrisponde alla ricerca.");
}

async function caricaGiorno(versione, pagina) {
  const elenco = el("elenco-giorno");
  const altre = el("altre-del-giorno");
  if (pagina === 1) elenco.replaceChildren();
  altre.disabled = true;
  const parametri = new URLSearchParams(new FormData(formGiorno));
  parametri.set("pagina", pagina);
  try {
    const [risultato, mostre] = await Promise.all([
      richiesta("/api/sessioni?" + parametri),
      pagina === 1 ? richiesta("/api/mostre?data=" + parametri.get("data")) : null,
    ]);
    if (versione !== versioneCatalogo) return;
    if (mostre) {
      const inProgramma = mostre.find((voce) => voce.stato !== "archivio");
      mostraEsito(el("mostre-del-giorno"), inProgramma ? "Mostra in programma: " + inProgramma.titolo : "");
    }
    paginaGiorno = pagina;
    for (const elemento of risultato.elementi) {
      elenco.append(creaScheda(elemento, {
        tariffe: listinoModalita(elemento.modalita), prenota: scegliVisita, perGiorno: true,
      }));
    }
    altre.hidden = !risultato.ha_altre;
    mostraEsito(el("stato-visite"), elenco.childElementCount ? "" : "Nessun orario per il giorno selezionato.");
  } finally {
    if (versione === versioneCatalogo) altre.disabled = false;
  }
}

async function caricaCatalogo(pagina = 1) {
  const versione = ++versioneCatalogo;
  mostraEsito(el("stato-visite"), "Caricamento…");
  try {
    if (percorso === "giorno") await caricaGiorno(versione, pagina);
    else await caricaEsperienze(versione);
  } catch (errore) {
    if (versione === versioneCatalogo) mostraEsito(el("stato-visite"), messaggio(errore), true);
  }
}

function cambiaPercorso(nuovo) {
  percorso = nuovo;
  ++versioneCatalogo;
  const perGiorno = nuovo === "giorno";
  el("percorso-esperienze").setAttribute("aria-pressed", !perGiorno);
  el("percorso-giorno").setAttribute("aria-pressed", perGiorno);
  formGiorno.hidden = !perGiorno;
  filtri.hidden = perGiorno;
  el("elenco-giorno").hidden = !perGiorno;
  el("elenco-visite").hidden = perGiorno;
  mostraEsito(el("mostre-del-giorno"), "");
  el("altre-del-giorno").hidden = true;
  if (!perGiorno || formGiorno.elements.data.value) caricaCatalogo();
  else mostraEsito(el("stato-visite"), "Seleziona un giorno per vedere gli ingressi, le visite guidate e le mostre.");
}

async function scegliVisita(elemento, accesso = null) {
  const id = accesso ? accesso.visita_id : elemento.id;
  const giornoPrima = giorno.value;
  visitaScelta = { id, modalita: elemento.modalita };
  sessioneScelta = null;
  const versione = ++versioneFasce;
  el("prenotazione").hidden = false;
  el("titolo-prenota").textContent = elemento.titolo;
  el("titolo-prenota").focus({ preventScroll: true });
  el("prenotazione").scrollIntoView({ block: "start" });
  formula.replaceChildren(...listinoModalita(elemento.modalita).map((voce) =>
    new Option(voce.etichetta, voce.id)));
  giorno.replaceChildren(new Option("Caricamento dei giorni…", ""));
  giorno.disabled = true;
  el("scelta-sessione").hidden = true;
  el("altre-sessioni").hidden = true;
  el("campo-mostra").hidden = true;
  mostraDatiPrenotazione(false);
  azzeraPreventivo();
  invalidaQuote();
  mostraEsito(el("stato-sessioni"), "");
  mostraEsito(el("stato-prenota"), "");
  try {
    const giorni = await richiesta("/api/esperienze/" + id + "/date");
    if (versione !== versioneFasce) return;
    giorno.replaceChildren(new Option(giorni.length ? "Seleziona un giorno" : "Nessun giorno disponibile", ""));
    for (const data of giorni) giorno.add(new Option(dataLeggibile(data), data));
    giorno.disabled = !giorni.length;
    const suggerito = accesso?.data_locale || ricerca.get("data") || giornoPrima;
    if (giorni.includes(suggerito)) {
      giorno.value = suggerito;
      await caricaFasce(1, accesso?.id);
    } else if (!giorni.length) mostraEsito(el("stato-sessioni"), "Le prossime date non sono ancora in programma.");
  } catch (errore) {
    if (versione === versioneFasce) mostraEsito(el("stato-sessioni"), messaggio(errore), true);
  }
}

function aggiungiFascia(sessione, prescelta) {
  const label = document.createElement("label");
  label.className = "fascia";
  const radio = document.createElement("input");
  radio.type = "radio";
  radio.name = "fascia";
  radio.value = sessione.id;
  radio.disabled = !sessione.disponibilita;
  const orario = document.createElement("strong");
  orario.textContent = ora(sessione);
  const residui = document.createElement("span");
  residui.textContent = disponibilita(sessione);
  radio.addEventListener("change", () => selezionaSessione(sessione));
  label.append(radio, orario, residui);
  el("fasce").append(label);
  if (prescelta === sessione.id && !radio.disabled) radio.checked = true;
  return radio.checked;
}

async function caricaFasce(pagina = 1, prescelta) {
  const versione = ++versioneFasce;
  if (pagina === 1) {
    sessioneScelta = null;
    el("fasce").replaceChildren();
    el("scelta-sessione").hidden = true;
    el("altre-sessioni").hidden = true;
    el("campo-mostra").hidden = true;
    mostraDatiPrenotazione(false);
    azzeraPreventivo();
    invalidaQuote();
  }
  if (!giorno.value) {
    mostraEsito(el("stato-sessioni"), "");
    return;
  }
  mostraEsito(el("stato-sessioni"), "Caricamento delle fasce orarie…");
  try {
    const parametri = new URLSearchParams({ data: giorno.value, pagina });
    const dati = await richiesta("/api/esperienze/" + visitaScelta.id + "/sessioni?" + parametri);
    if (versione !== versioneFasce) return;
    paginaFasce = pagina;
    let scelta;
    for (const accesso of dati.elementi) if (aggiungiFascia(accesso, prescelta)) scelta = accesso;
    el("scelta-sessione").hidden = !el("fasce").childElementCount;
    el("altre-sessioni").hidden = !dati.ha_altre;
    let stato = "";
    if (!el("fasce").childElementCount) stato = "Nessuna sessione per questo giorno.";
    else if (!dati.ha_altre && !el("fasce").querySelector("input:enabled")) stato = "Tutte le fasce di questo giorno sono esaurite.";
    mostraEsito(el("stato-sessioni"), stato);
    if (scelta) selezionaSessione(scelta);
    else if (prescelta && dati.ha_altre) await caricaFasce(pagina + 1, prescelta);
  } catch (errore) {
    if (versione === versioneFasce) mostraEsito(el("stato-sessioni"), messaggio(errore), true);
  }
}

function selezionaSessione(sessione) {
  sessioneScelta = sessione;
  mostraEsito(el("stato-prenota"), "");
  aggiornaFormula();
}

function categoriaCampo(campo) {
  const categoria = campo.closest("[data-categoria]").dataset.categoria;
  return categoria === "solo_mostra" ? "intero" : categoria;
}

function quantitaTariffe() {
  return Object.fromEntries(campiTariffa.filter((campo) => !campo.disabled)
    .map((campo) => [categoriaCampo(campo), campo.valueAsNumber]));
}

function postiDisponibili() {
  const fasciaAbbinata = mostra.selectedOptions[0];
  return Math.min(10, sessioneScelta.disponibilita, Number(fasciaAbbinata?.dataset.posti || 10));
}

function mostraDatiPrenotazione(visibili) {
  biglietti.hidden = !visibili;
  el("referente-prenota").hidden = !visibili;
  form.elements.nome.disabled = !visibili;
  form.elements.email.disabled = !visibili;
}

function aggiornaContatore(campo, massimo) {
  const valore = campo.valueAsNumber || 0;
  campo.max = massimo;
  campo.parentElement.querySelector('[data-passo="-1"]').disabled = campo.disabled || valore <= 0;
  campo.parentElement.querySelector('[data-passo="1"]').disabled = campo.disabled || valore >= massimo;
}

function aggiornaPartecipanti() {
  const soloMostra = visitaScelta.modalita === "mostra";
  for (const campo of campiTariffa) {
    const riga = campo.closest("[data-categoria]");
    campo.disabled = soloMostra !== (riga.dataset.categoria === "solo_mostra");
    riga.hidden = campo.disabled;
  }
  const quantita = quantitaTariffe();
  const posti = Object.values(quantita).reduce((somma, numero) => somma + (numero || 0), 0);
  const disponibilita = postiDisponibili();
  for (const campo of campiTariffa) {
    const altri = posti - (campo.valueAsNumber || 0);
    aggiornaContatore(campo, Math.max(0, disponibilita - altri));
  }
  famiglia.disabled = soloMostra || posti > disponibilita
    || !(quantita.intero >= listino.famiglia.intero && quantita.junior >= listino.famiglia.junior);
  if (famiglia.disabled) famiglia.checked = false;
  el("campo-famiglia").hidden = soloMostra;
  el("nota-supplementi").hidden = soloMostra;
  el("limite-partecipanti").textContent = posti + " partecipanti · fino a " + disponibilita + " posti";
  const massimoAudio = Math.max(0, Math.min(posti, disponibilita));
  if (audioguide.valueAsNumber > massimoAudio) audioguide.value = massimoAudio;
  aggiornaContatore(audioguide, massimoAudio);
}

function invalidaQuote() {
  ++versioneQuote;
  clearTimeout(attesaPreventivo);
  quote = null;
  el("conferma-prenota").disabled = true;
}

function azzeraPreventivo() {
  el("righe-preventivo").replaceChildren();
  el("totale-preventivo").textContent = "—";
  statoPreventivo("");
}

function statoPreventivo(testo, inAttesa = false) {
  el("stato-preventivo").textContent = testo;
  el("preventivo").classList.toggle("in-attesa", inAttesa);
}

/** Conserva lo spazio del riepilogo durante l’attesa. Solo il nuovo preventivo abilita la conferma. */
function aggiornaPreventivo() {
  invalidaQuote();
  if (biglietti.hidden || !sessioneScelta) return;
  aggiornaPartecipanti();
  statoPreventivo("Aggiornamento…", true);
  attesaPreventivo = setTimeout(calcola, 300);
}

async function aggiornaFormula() {
  const versione = ++versioneMostra;
  invalidaQuote();
  if (!sessioneScelta) return;
  const policy = listino.formule.find((voce) => voce.id === formula.value);
  const sceltaPrima = mostra.value;
  mostra.replaceChildren(new Option("Seleziona una fascia", ""));
  el("campo-mostra").hidden = !policy.combinata;
  el("campo-audioguide").hidden = !policy.audioguide;
  audioguide.disabled = !policy.audioguide;
  mostraDatiPrenotazione(!policy.combinata);
  if (!policy.combinata) {
    aggiornaPreventivo();
    return;
  }
  el("nota-mostra").textContent = policy.modalita === "autonoma"
    ? "Gli orari sono suggeriti per completare il percorso autonomo prima della mostra."
    : "Le fasce tengono conto della durata della visita guidata e di 15 minuti per raggiungere la mostra.";
  mostra.disabled = true;
  try {
    const fasce = await richiesta("/api/sessioni/" + sessioneScelta.id + "/abbinamenti");
    if (versione !== versioneMostra || !sessioneScelta) return;
    for (const fascia of fasce) {
      const opzione = new Option(ora(fascia) + " · " + fascia.titolo + " · " + disponibilita(fascia), fascia.id);
      opzione.disabled = !fascia.disponibilita;
      opzione.dataset.posti = fascia.disponibilita;
      mostra.add(opzione);
    }
    if (!fasce.some((fascia) => fascia.disponibilita)) {
      mostra.options[0].textContent = "Nessuna fascia compatibile disponibile";
    } else {
      mostra.disabled = false;
      if (fasce.some((fascia) => String(fascia.id) === sceltaPrima && fascia.disponibilita)) {
        mostra.value = sceltaPrima;
        selezionaMostra();
      }
    }
  } catch (errore) {
    if (versione === versioneMostra) mostraEsito(el("stato-prenota"), messaggio(errore), true);
  }
}

function selezionaMostra() {
  invalidaQuote();
  mostraDatiPrenotazione(Boolean(mostra.value));
  aggiornaPreventivo();
}

function datiPreventivo() {
  const policy = listino.formule.find((voce) => voce.id === formula.value);
  const dati = {
    sessione_id: sessioneScelta.id, formula: formula.value,
    quantita_tariffe: quantitaTariffe(), famiglia: famiglia.checked,
    audioguide: policy.audioguide ? Number(audioguide.value) : 0,
  };
  if (policy.combinata) dati.sessione_mostra_id = Number(mostra.value);
  return dati;
}

function descriviRiepilogo(dati) {
  const accessi = dati.accessi.map((accesso) => accesso.titolo + " · " + formatoData.format(new Date(accesso.inizio_utc)));
  return [dati.etichetta_formula, ...accessi, dati.posti + " partecipanti · " + dati.audioguide + " audioguide"];
}

/** Presenta le quantità e i prezzi unitari ricevuti, inclusi sconti e supplementi. */
function mostraTariffe(destinazione, righe) {
  destinazione.replaceChildren(...righe.map((riga) => {
    const elemento = document.createElement("li");
    const nome = document.createElement("span");
    nome.textContent = riga.etichetta;
    const prezzo = document.createElement("span");
    prezzo.textContent = riga.quantita + " × " + euro(riga.prezzo_unitario_cent);
    elemento.append(nome, prezzo);
    return elemento;
  }));
}

async function calcola() {
  if (!sessioneScelta || biglietti.hidden) return;
  invalidaQuote();
  const versione = versioneQuote;
  statoPreventivo("Aggiornamento…", true);
  const dati = datiPreventivo();
  const posti = Object.values(dati.quantita_tariffe).reduce((somma, numero) => somma + numero, 0);
  if (!Number.isInteger(posti) || posti < 1 || posti > postiDisponibili()
      || campiTariffa.some((campo) => !campo.validity.valid)
      || (!el("campo-audioguide").hidden && !audioguide.validity.valid)) {
    azzeraPreventivo();
    mostraEsito(el("stato-prenota"), "Indica quantità intere da 1 a " + postiDisponibili() + " partecipanti e verifica le audioguide.", true);
    return;
  }
  mostraEsito(el("stato-prenota"), "");
  try {
    const risposta = await richiesta("/api/preventivo", { metodo: "POST", dati });
    if (versione !== versioneQuote) return;
    quote = { ...dati, totale_cent: risposta.totale_cent, riferimento_preventivo: risposta.riferimento_preventivo };
    mostraTariffe(el("righe-preventivo"), risposta.dettaglio_tariffe);
    el("totale-preventivo").textContent = euro(risposta.totale_cent);
    statoPreventivo("");
    el("conferma-prenota").disabled = prenotazioneInCorso;
  } catch (errore) {
    if (versione === versioneQuote) {
      azzeraPreventivo();
      mostraEsito(el("stato-prenota"), messaggio(errore), true);
    }
  }
}

async function prenota(evento) {
  evento.preventDefault();
  if (!quote || prenotazioneInCorso || el("conferma-prenota").disabled) return;
  prenotazioneInCorso = true;
  el("conferma-prenota").disabled = true;
  const dati = { ...quote, nome: form.elements.nome.value, email: form.elements.email.value };
  try {
    const risposta = await richiesta("/api/prenotazioni", { metodo: "POST", dati });
    el("codice-confermato").value = risposta.codice;
    mostraEsito(el("esito-copia"), "");
    const righe = [...descriviRiepilogo(risposta), "Totale da pagare in loco " + euro(risposta.totale_cent)];
    el("dettaglio-conferma").replaceChildren(...righe.map((testo) => {
      const riga = document.createElement("p");
      riga.textContent = testo;
      return riga;
    }));
    mostraTariffe(el("righe-conferma"), risposta.dettaglio_tariffe);
    el("conferma").hidden = false;
    el("messaggio-conferma").textContent = risposta.messaggio_pagamento;
    const giornoConfermato = giorno.value;
    const formulaConfermata = formula.value;
    form.reset();
    giorno.value = giornoConfermato;
    formula.value = formulaConfermata;
    await caricaFasce();
    el("codice-confermato").focus();
  } catch (errore) {
    mostraEsito(el("stato-prenota"), messaggio(errore), true);
    if (errore.codice === "totale_modificato") {
      await calcola();
      if (quote) mostraEsito(el("stato-prenota"), "Il listino è cambiato. Controlla il riepilogo aggiornato e conferma di nuovo.");
    } else if (errore.stato === 409) await caricaFasce();
  } finally {
    prenotazioneInCorso = false;
    el("conferma-prenota").disabled = !quote;
  }
}

async function annulla(evento) {
  evento.preventDefault();
  const annullamento = evento.currentTarget;
  const invia = annullamento.querySelector("button");
  if (invia.disabled) return;
  invia.disabled = true;
  const dati = Object.fromEntries(new FormData(annullamento));
  try {
    await richiesta("/api/prenotazioni/annullamento", { metodo: "POST", dati });
    mostraEsito(el("stato-annulla"), "Prenotazione annullata.");
    annullamento.reset();
    if (dati.codice === el("codice-confermato").value) {
      el("conferma").hidden = true;
      mostraEsito(el("stato-prenota"), "");
    }
    if (visitaScelta) await caricaFasce();
    if (percorso === "giorno" && formGiorno.elements.data.value) caricaCatalogo();
  } catch (errore) {
    mostraEsito(el("stato-annulla"), messaggio(errore), true);
  } finally {
    invia.disabled = false;
  }
}

filtri.addEventListener("submit", (evento) => {
  evento.preventDefault();
  ricerca = new URLSearchParams(new FormData(filtri));
  caricaCatalogo();
});
formGiorno.addEventListener("submit", (evento) => {
  evento.preventDefault();
  caricaCatalogo();
});
el("azzera-filtri").addEventListener("click", () => {
  filtri.reset();
  ricerca = new URLSearchParams();
  caricaCatalogo();
});
el("percorso-esperienze").addEventListener("click", () => cambiaPercorso("esperienze"));
el("percorso-giorno").addEventListener("click", () => cambiaPercorso("giorno"));
el("altre-del-giorno").addEventListener("click", () => caricaCatalogo(paginaGiorno + 1));
giorno.addEventListener("change", () => caricaFasce());
formula.addEventListener("change", aggiornaFormula);
mostra.addEventListener("change", selezionaMostra);
for (const campo of campiTariffa) campo.addEventListener("input", aggiornaPreventivo);
famiglia.addEventListener("change", aggiornaPreventivo);
audioguide.addEventListener("input", aggiornaPreventivo);
el("altre-sessioni").addEventListener("click", () => caricaFasce(paginaFasce + 1));
for (const pulsante of form.querySelectorAll("[data-passo]")) {
  pulsante.addEventListener("click", () => {
    const campo = pulsante.parentElement.querySelector("input");
    const prossimo = (campo.valueAsNumber || 0) + Number(pulsante.dataset.passo);
    if (prossimo < 0 || prossimo > Number(campo.max) || campo.disabled) return;
    campo.value = prossimo;
    if (prossimo === 0 || prossimo === Number(campo.max)) campo.focus();
    aggiornaPreventivo();
  });
}
form.addEventListener("submit", prenota);
el("form-annulla").addEventListener("submit", annulla);
el("copia-codice").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(el("codice-confermato").value);
    mostraEsito(el("esito-copia"), "Codice copiato.");
  } catch {
    el("codice-confermato").select();
    mostraEsito(el("esito-copia"), "Codice selezionato. Usa il comando Copia del dispositivo.");
  }
});

el("link-archivio").addEventListener("click", () => { el("mostre-archivio").open = true; });
el("esplora-dal-menu").addEventListener("click", () => {
  if (percorso !== "esperienze") cambiaPercorso("esperienze");
});
el("prenota-dal-menu").addEventListener("click", () => {
  if (percorso !== "giorno") cambiaPercorso("giorno");
});
el("prezzo-audioguida").textContent = euro(listino.prezzo_audioguida_cent).replace(",00", "");
caricaCatalogo();
