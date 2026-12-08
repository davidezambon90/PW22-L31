import { collegaCarosello } from "./carosello.js";
import { euro, formatoData, mostraEsito, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const filtri = el("filtri-catalogo");
const formGiorno = el("ricerca-giorno");
const form = el("form-prenota");
const giorno = el("giorno-visita");
const formula = el("formula");
const mostra = el("fascia-mostra");
const posti = form.elements.posti;
const audioguide = form.elements.audioguide;
const dataItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", weekday: "long", day: "numeric", month: "long", year: "numeric",
});
const oraItaliana = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", hour: "2-digit", minute: "2-digit",
});
const aggiornaCarosello = collegaCarosello(
  el("elenco-guidata"), el("controlli-guidate"), el("pagine-guidate"), el("guidate-indietro"), el("guidate-avanti"),
);
const modalitaCatalogo = ["autonoma", "guidata", "mostra"];
const etichette = { autonoma: "Visita autonoma", guidata: "Visita guidata", mostra: "Mostra temporanea" };

let listino = [];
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

function dataLeggibile(valore) {
  return dataItaliana.format(new Date(valore + "T12:00:00Z"));
}

function ora(sessione) {
  return oraItaliana.format(new Date(sessione.inizio_utc));
}

function disponibilita(sessione) {
  if (!sessione.disponibilita) return "Esaurita";
  return sessione.disponibilita + (sessione.disponibilita === 1 ? " posto disponibile" : " posti disponibili");
}

function messaggio(errore) {
  return errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.";
}

function listinoModalita(modalita) {
  return listino.filter((voce) => voce.modalita === modalita);
}

/** Presenta tariffe e disponibilità prodotte dal server, anche nel percorso per giorno. */
function aggiungiScheda(elemento, perGiorno, periodoMostra) {
  const frammento = el("modello-visita").content.cloneNode(true);
  frammento.querySelector("article").classList.add("visita-" + elemento.modalita);
  frammento.querySelector("h3").textContent = elemento.titolo;
  const durata = elemento.durata_minuti + " min" + (elemento.modalita === "autonoma" ? " indicativi" : "");
  frammento.querySelector(".descrizione").textContent = perGiorno
    ? [ora(elemento), elemento.modalita === "mostra" ? "" : durata, disponibilita(elemento)].filter(Boolean).join(" · ")
    : elemento.descrizione;
  frammento.querySelector(".categoria-visita").textContent = perGiorno ? etichette[elemento.modalita]
    : etichette[elemento.modalita] + (elemento.categoria === etichette[elemento.modalita] ? "" : " · " + elemento.categoria);
  const tariffe = listinoModalita(elemento.modalita);
  frammento.querySelector(".durata-visita").textContent = perGiorno
    ? tariffe.filter((voce) => elemento.formule_applicabili.includes(voce.id))
      .map((voce) => voce.etichetta + " " + euro(voce.prezzo_persona_cent)).join(" · ")
    : [elemento.modalita === "mostra" ? "" : durata, euro(tariffe[0].prezzo_persona_cent) + " a persona"].filter(Boolean).join(" · ");
  if (!perGiorno) indicazioniEsperienza(frammento, elemento, periodoMostra);
  const pulsante = frammento.querySelector(".scegli");
  if (perGiorno) {
    pulsante.textContent = "Prenota";
    pulsante.disabled = !elemento.disponibilita;
  }
  pulsante.setAttribute("aria-label", (perGiorno ? "Prenota " : "Scopri gli orari per ") + elemento.titolo);
  pulsante.addEventListener("click", () => scegliVisita(elemento, perGiorno ? elemento : null));
  el(perGiorno ? "elenco-giorno" : "elenco-" + elemento.modalita).append(frammento);
}

function indicazioniEsperienza(frammento, elemento, periodo) {
  const nota = frammento.querySelector(".prossima-visita");
  const prossima = elemento.prossima;
  const dettagli = [];
  if (periodo) {
    frammento.querySelector(".immagine-mostra").hidden = false;
    dettagli.push("Dal " + dataLeggibile(periodo.data_inizio) + " al " + dataLeggibile(periodo.data_fine));
  }
  if (prossima) {
    if (ricerca.get("data") && prossima.disponibilita) dettagli.push("Disponibile il giorno selezionato");
    dettagli.push(formatoData.format(new Date(prossima.inizio_utc)) + " · " + disponibilita(prossima));
  } else dettagli.push("Nessuna fascia futura in programma.");
  nota.textContent = dettagli.join(" · ");
  nota.hidden = false;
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

async function caricaEsperienze(versione) {
  const [risultato, mostre] = await Promise.all([tutteLeEsperienze(), richiesta("/api/mostre")]);
  if (versione !== versioneCatalogo) return;
  const categoria = filtri.elements.categoria;
  const precedente = categoria.value;
  categoria.replaceChildren(new Option("Tutte le categorie", ""));
  for (const nome of risultato.categorie) categoria.add(new Option(nome, nome));
  categoria.value = precedente;
  const periodi = new Map(mostre.map((mostra) => [mostra.visita_id, mostra]));
  for (const modalita of modalitaCatalogo) el("elenco-" + modalita).replaceChildren();
  for (const elemento of risultato.elementi) aggiungiScheda(elemento, false, periodi.get(elemento.id));
  for (const modalita of modalitaCatalogo) el("catalogo-" + modalita).hidden = !el("elenco-" + modalita).childElementCount;
  el("elenco-guidata").scrollLeft = 0;
  aggiornaCarosello();
  mostraEsito(el("stato-visite"), risultato.elementi.length ? "" : "Nessuna esperienza corrisponde alla ricerca.");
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
    if (mostre) mostraEsito(el("mostre-del-giorno"), mostre.length ? "Mostra aperta: " + mostre[0].titolo : "");
    paginaGiorno = pagina;
    risultato.elementi.forEach((elemento) => aggiungiScheda(elemento, true));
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
    new Option(voce.etichetta + " · " + euro(voce.prezzo_persona_cent) + " a persona", voce.id)));
  giorno.replaceChildren(new Option("Caricamento dei giorni…", ""));
  giorno.disabled = true;
  el("scelta-sessione").hidden = true;
  el("altre-sessioni").hidden = true;
  el("campo-mostra").hidden = true;
  form.hidden = true;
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
    form.hidden = true;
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

function aggiornaLimiti() {
  const opzione = mostra.selectedOptions[0];
  const limite = Math.min(10, sessioneScelta.disponibilita, Number(opzione?.dataset.posti || 10));
  posti.max = limite;
  if (Number(posti.value) > limite) posti.value = limite;
  audioguide.max = posti.value || 0;
  if (Number(audioguide.value) > Number(posti.value)) audioguide.value = posti.value;
}

function invalidaQuote() {
  ++versioneQuote;
  quote = null;
  el("preventivo").hidden = true;
  el("conferma-prenota").disabled = true;
}

async function aggiornaFormula() {
  const versione = ++versioneMostra;
  invalidaQuote();
  if (!sessioneScelta) return;
  const policy = listino.find((voce) => voce.id === formula.value);
  const sceltaPrima = mostra.value;
  mostra.replaceChildren(new Option("Seleziona una fascia", ""));
  el("campo-mostra").hidden = !policy.combinata;
  el("campo-audioguide").hidden = !policy.audioguide;
  form.hidden = policy.combinata;
  el("riepilogo").textContent = formatoData.format(new Date(sessioneScelta.inizio_utc));
  aggiornaLimiti();
  if (!policy.combinata) return;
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
  form.hidden = !mostra.value;
  aggiornaLimiti();
}

function datiPreventivo() {
  const policy = listino.find((voce) => voce.id === formula.value);
  const dati = {
    sessione_id: sessioneScelta.id, formula: formula.value, posti: Number(posti.value),
    audioguide: policy.audioguide ? Number(audioguide.value) : 0,
  };
  if (policy.combinata) dati.sessione_mostra_id = Number(mostra.value);
  return dati;
}

function descriviRiepilogo(dati) {
  const accessi = dati.accessi.map((accesso) => accesso.titolo + " · " + formatoData.format(new Date(accesso.inizio_utc)));
  return [dati.etichetta_formula, ...accessi, dati.posti + " partecipanti · " + dati.audioguide + " audioguide"];
}

async function calcola() {
  if (!sessioneScelta || !posti.reportValidity() || (!el("campo-audioguide").hidden && !audioguide.reportValidity())) return;
  invalidaQuote();
  const versione = versioneQuote;
  mostraEsito(el("stato-prenota"), "");
  try {
    const dati = datiPreventivo();
    const risposta = await richiesta("/api/preventivo", { metodo: "POST", dati });
    if (versione !== versioneQuote) return;
    quote = { ...dati, totale_cent: risposta.totale_cent };
    el("servizi-preventivo").textContent = descriviRiepilogo(risposta).join(" · ");
    el("totale-preventivo").textContent = "Totale da pagare in loco " + euro(risposta.totale_cent);
    el("preventivo").hidden = false;
    el("conferma-prenota").disabled = false;
  } catch (errore) {
    if (versione === versioneQuote) mostraEsito(el("stato-prenota"), messaggio(errore), true);
  }
}

async function prenota(evento) {
  evento.preventDefault();
  if (!quote || el("conferma-prenota").disabled) return;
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
    el("conferma").hidden = false;
    mostraEsito(el("stato-prenota"), risposta.messaggio_pagamento);
    form.reset();
    await caricaFasce();
  } catch (errore) {
    mostraEsito(el("stato-prenota"), messaggio(errore), true);
    if (errore.stato === 409) await caricaFasce();
    else el("conferma-prenota").disabled = false;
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
posti.addEventListener("input", () => {
  aggiornaLimiti();
  invalidaQuote();
});
audioguide.addEventListener("input", invalidaQuote);
el("altre-sessioni").addEventListener("click", () => caricaFasce(paginaFasce + 1));
el("calcola-preventivo").addEventListener("click", calcola);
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

richiesta("/api/listino").then((dati) => {
  listino = dati.formule;
  el("prezzo-audioguida").textContent = euro(dati.prezzo_audioguida_cent).replace(",00", "");
  caricaCatalogo();
}).catch((errore) => mostraEsito(el("stato-visite"), messaggio(errore), true));
