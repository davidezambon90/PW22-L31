import { collegaPaginazione } from "./paginazione.js";
import { collegaCalendario } from "./calendario.js";
import { collegaCarosello } from "./carosello.js";
import { aggiungiDisponibilita, creaScheda, dataLeggibile, disponibilita, indicaDisponibilita, ora } from "./schede-catalogo.js";
import { euro, formatoData, mostraEsito, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const filtri = el("filtri-catalogo");
const formGiorno = el("ricerca-giorno");
const form = el("form-prenota");
const giorno = el("giorno-visita");
const aggiornaCalendario = collegaCalendario(el("calendario-prenota"), (data) => {
  giorno.value = data;
  dataPrenotazione = data;
  const prima = sessioniScelte.get(visitaScelta.id);
  caricaFasce(prima?.data_locale === data ? prima.id : undefined);
});
const accompagnamento = el("accompagnamento");
const formula = el("formula");
const mostra = el("fascia-mostra");
const biglietti = el("biglietti-prenota");
const campiTariffa = [...form.querySelectorAll("[data-categoria] input")];
const esperienza = el("esperienza-prenota");
const elencoCatalogo = el("elenco-catalogo");
const audioguide = form.elements.audioguide;
const aggiornaCarosello = collegaCarosello(
  elencoCatalogo, el("controlli-catalogo"), el("controlli-catalogo"), el("catalogo-indietro"), el("catalogo-avanti"),
);
const descrizioniTab = {
  autonoma: "Esplora la collezione permanente al tuo ritmo, anche con un’audioguida.",
  guidata: "Percorsi tematici con una guida del museo.",
  mostra: "Prenota un ingresso alla mostra oppure abbinalo al museo.",
};
const tab = [...document.querySelectorAll(".tab-catalogo [role=tab]")];
const ancoreCatalogo = new Set(["#visite", "#percorso-giorno", "#mostre-archivio", ...tab.map((p) => "#" + p.id)]);
let modalitaAttiva = "autonoma";
let risultati;
let catalogoCompleto;
let mostraOrigine;
let fasciaMostraFissata;
let ultimoAbbinamento;
let dataPrenotazione = "";
const esperienzeScelte = new Map();
const sessioniScelte = new Map();
const listino = JSON.parse(el("listino-iniziale").textContent);
const personePerBiglietto = new Map(listino.categorie.map((voce) => [voce.id, voce.persone]));
let ricerca = new URLSearchParams();
let percorso = "esperienze";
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

async function tutteLeEsperienze(filtri = ricerca) {
  const elementi = [];
  const parametri = new URLSearchParams(filtri);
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
  const archivio = el("elenco-mostra-archivio");
  const periodi = mostre.filter((voce) => esperienze.has(voce.visita_id));
  const attive = periodi.filter((voce) => voce.stato !== "archivio");
  attive.sort((a, b) => Number(b.stato === "in_corso") - Number(a.stato === "in_corso")
    || a.data_inizio.localeCompare(b.data_inizio) || a.id - b.id);

  function aggiungi(periodo, destinazione) {
    destinazione.append(creaScheda(esperienze.get(periodo.visita_id), {
      tariffe: listinoModalita("mostra"), prenota: scegliVisita, periodo,
      inEvidenza: destinazione === principale, dataSelezionata: ricerca.get("data"),
    }));
  }

  attive.forEach((voce, indice) => aggiungi(voce, indice === 0 ? principale : elencoCatalogo));
  periodi.reverse().filter((voce) => voce.stato === "archivio").forEach((voce) => aggiungi(voce, archivio));
  principale.hidden = !principale.childElementCount;
  el("mostre-archivio").hidden = !archivio.childElementCount;
}

function presentaTab() {
  const id = "catalogo-" + modalitaAttiva;
  for (const pulsante of tab) {
    const attiva = pulsante.id === id;
    pulsante.setAttribute("aria-selected", attiva);
    pulsante.tabIndex = attiva ? 0 : -1;
  }
  el("pannello-catalogo").setAttribute("aria-labelledby", id);
  el("descrizione-catalogo").textContent = descrizioniTab[modalitaAttiva];
  elencoCatalogo.dataset.modalita = modalitaAttiva;
  elencoCatalogo.replaceChildren();
  el("mostra-principale").replaceChildren();
  el("elenco-mostra-archivio").replaceChildren();
  el("mostra-principale").hidden = el("mostre-archivio").hidden = true;
  if (!risultati) return;

  const elementi = risultati.elementi.filter((voce) => voce.modalita === modalitaAttiva);
  if (modalitaAttiva === "mostra") {
    presentaMostre(risultati.mostre, new Map(elementi.map((voce) => [voce.id, voce])));
  } else {
    for (const elemento of elementi) elencoCatalogo.append(creaScheda(elemento, {
      tariffe: listinoModalita(modalitaAttiva), prenota: scegliVisita, dataSelezionata: ricerca.get("data"),
    }));
  }

  el("cornice-catalogo").hidden = !elencoCatalogo.childElementCount;
  elencoCatalogo.scrollLeft = 0;
  aggiornaCarosello(el(id).textContent.trim());
  mostraEsito(el("stato-visite"), el("pannello-catalogo").querySelector(".visita")
    ? "" : "Nessuna esperienza di questo tipo corrisponde alla ricerca.");
}

async function caricaEsperienze(versione) {
  const [risultato, mostre] = await Promise.all([tutteLeEsperienze(), richiesta("/api/mostre")]);
  if (versione !== versioneCatalogo) return;
  const categoria = filtri.elements.categoria;
  const precedente = categoria.value;
  categoria.replaceChildren(new Option("Tutte le categorie", ""));
  for (const nome of risultato.categorie) categoria.add(new Option(nome, nome));
  categoria.value = precedente;
  risultati = { ...risultato, mostre };
  presentaTab();
}

const paginazioneGiorno = collegaPaginazione(el("altre-del-giorno"), {
  metadati: (dati) => dati.risultato,
  async leggi(pagina, filtriApplicati, { iniziale }) {
    const parametri = new URLSearchParams(filtriApplicati);
    parametri.set("pagina", pagina);
    const [risultato, mostre] = await Promise.all([
      richiesta("/api/sessioni?" + parametri),
      iniziale ? richiesta("/api/mostre?data=" + parametri.get("data")) : null,
    ]);
    return { risultato, mostre };
  },
  mostra({ risultato, mostre }) {
    if (mostre) {
      const inProgramma = mostre.find((voce) => voce.stato !== "archivio");
      mostraEsito(el("mostre-del-giorno"), inProgramma ? "Mostra in programma: " + inProgramma.titolo : "");
    }
    el("elenco-giorno").replaceChildren(...risultato.elementi.map((elemento) => creaScheda(elemento, {
      tariffe: listinoModalita(elemento.modalita), prenota: scegliVisita, perGiorno: true,
    })));
    mostraEsito(el("stato-visite"), risultato.elementi.length ? "" : "Nessun orario per il giorno selezionato.");
  },
  errore: (errore) => mostraEsito(el("stato-visite"), messaggio(errore), true),
});

async function caricaCatalogo() {
  const versione = ++versioneCatalogo;
  mostraEsito(el("stato-visite"), "Caricamento…");
  if (percorso === "giorno") {
    el("elenco-giorno").replaceChildren();
    mostraEsito(el("mostre-del-giorno"), "");
    return paginazioneGiorno.carica(new FormData(formGiorno));
  }
  try {
    await caricaEsperienze(versione);
  } catch (errore) {
    if (versione === versioneCatalogo) mostraEsito(el("stato-visite"), messaggio(errore), true);
  }
}

async function cambiaPercorso(nuovo) {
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
  paginazioneGiorno.nascondi();
  if (!perGiorno && risultati) presentaTab();
  else if (!perGiorno || formGiorno.elements.data.value) await caricaCatalogo();
  else mostraEsito(el("stato-visite"), "Seleziona un giorno per vedere gli ingressi, le visite guidate e le mostre.");
}

function formulaScelta() {
  return listino.formule.find((voce) => voce.id === formula.value);
}

async function scegliVisita(elemento, accesso = null) {
  if (prenotazioneInCorso) return;
  const visita = { id: accesso?.visita_id ?? elemento.id, modalita: elemento.modalita, titolo: elemento.titolo };
  esperienzeScelte.set(visita.modalita, visita.id);
  if (accesso) sessioniScelte.set(visita.id, accesso);
  mostraOrigine = visita.modalita === "mostra" ? visita.id : null;
  fasciaMostraFissata = mostraOrigine ? accesso : null;
  ultimoAbbinamento = null;
  el("prenotazione").hidden = false;
  el("titolo-prenota").textContent = visita.titolo;
  el("conferma").hidden = true;
  el("titolo-prenota").focus({ preventScroll: true });
  el("prenotazione").scrollIntoView({ block: "start" });
  formula.replaceChildren(...listino.formule.map((voce) => new Option(voce.etichetta, voce.id)));
  formula.value = listinoModalita(visita.modalita)[0].id;
  dataPrenotazione = accesso?.data_locale || ricerca.get("data") || giorno.value || dataPrenotazione;
  await caricaEsperienzePrenotabili(visita);
}

async function caricaEsperienzePrenotabili(preferita, dataPreferita = giorno.value || dataPrenotazione) {
  const versione = ++versioneFasce;
  ++versioneMostra;
  sessioneScelta = null;
  mostraDatiPrenotazione(false);
  el("scelta-sessione").hidden = el("campo-mostra").hidden = true;
  paginazioneFasce.nascondi();
  el("fasce").replaceChildren();
  mostra.replaceChildren();
  esperienza.disabled = true;
  aggiornaCalendario([]);
  azzeraPreventivo();
  invalidaQuote();
  mostraEsito(el("stato-sessioni"), "Caricamento delle esperienze…");
  try {
    catalogoCompleto ??= tutteLeEsperienze(new URLSearchParams()).catch((errore) => {
      catalogoCompleto = null;
      throw errore;
    });
    const dati = await catalogoCompleto;
    if (versione !== versioneFasce) return;
    const modalita = formulaScelta().modalita;
    const aperte = modalita === "mostra"
      ? new Set((await richiesta("/api/mostre")).filter((voce) => voce.stato !== "archivio").map((voce) => voce.visita_id))
      : null;
    if (versione !== versioneFasce) return;
    const opzioni = dati.elementi.filter((voce) => voce.modalita === modalita && (!aperte || aperte.has(voce.id)));
    esperienza.replaceChildren(...opzioni.map((voce) => new Option(voce.titolo, voce.id)));
    const id = preferita?.id || esperienzeScelte.get(modalita);
    if (opzioni.some((voce) => voce.id === id)) esperienza.value = id;
    el("campo-esperienza").hidden = opzioni.length <= 1;
    esperienza.disabled = !opzioni.length;
    if (!opzioni.length) {
      mostraEsito(el("stato-sessioni"), "Nessuna esperienza disponibile per questa formula. Scegli un’altra formula.");
      return;
    }
    await impostaEsperienza(dataPreferita);
  } catch (errore) {
    if (versione === versioneFasce) mostraEsito(el("stato-sessioni"), messaggio(errore), true);
  }
}

async function impostaEsperienza(dataPreferita = giorno.value || dataPrenotazione) {
  const id = Number(esperienza.value);
  const modalita = formulaScelta().modalita;
  visitaScelta = { id, modalita };
  if (modalita === "mostra") {
    mostraOrigine = id;
    if (fasciaMostraFissata?.visita_id !== id) fasciaMostraFissata = null;
  }
  esperienzeScelte.set(modalita, id);
  sessioneScelta = null;
  const versione = ++versioneFasce;
  ++versioneMostra;
  el("titolo-prenota").textContent = esperienza.selectedOptions[0].textContent;
  giorno.value = "";
  aggiornaCalendario([]);
  el("scelta-sessione").hidden = el("campo-mostra").hidden = true;
  paginazioneFasce.nascondi();
  el("fasce").replaceChildren();
  mostra.replaceChildren();
  mostraDatiPrenotazione(false);
  azzeraPreventivo();
  invalidaQuote();
  mostraEsito(el("stato-sessioni"), "Caricamento del calendario…");
  mostraEsito(el("stato-prenota"), "");
  mostraFasciaFissata();
  try {
    const giorni = await richiesta("/api/esperienze/" + id + "/date?" + parametriDisponibilita());
    if (versione !== versioneFasce) return;
    aggiornaCalendario(giorni, dataPreferita);
    mostraEsito(el("stato-sessioni"), giorni.length ? "" : "Nessuna data con fasce compatibili e posti liberi. Prova un’altra formula o esperienza.");
    if (giorni.includes(dataPreferita)) {
      giorno.value = dataPreferita;
      const prima = sessioniScelte.get(id);
      await caricaFasce(prima?.data_locale === dataPreferita ? prima.id : undefined);
    }
  } catch (errore) {
    if (versione === versioneFasce) mostraEsito(el("stato-sessioni"), messaggio(errore), true);
  }
}

/** Condivide i filtri tra calendario e fasce, inclusa la mostra da cui si arriva. */
function parametriDisponibilita() {
  const parametri = new URLSearchParams({ prenotabili: "1", formula: formula.value });
  if (formulaScelta().combinata && mostraOrigine) parametri.set("mostra_id", mostraOrigine);
  if (formulaScelta().combinata && fasciaMostraFissata) {
    parametri.set("sessione_mostra_id", fasciaMostraFissata.id);
  }
  return parametri;
}

function mostraFasciaFissata() {
  const fissata = fasciaMostraFissata && formulaScelta().combinata
    && (!giorno.value || fasciaMostraFissata.data_locale === giorno.value);
  el("mostra-abbinata-iniziale").hidden = !fissata;
  el("cambia-abbinamento").hidden = !formulaScelta().combinata || !mostraOrigine;
  if (fissata) {
    const fascia = fasciaMostraFissata;
    el("mostra-abbinata-iniziale").textContent = "Secondo accesso · " + fascia.titolo
      + " · " + formatoData.format(new Date(fascia.inizio_utc));
    aggiungiDisponibilita(el("mostra-abbinata-iniziale"), fascia);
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
  indicaDisponibilita(residui, sessione);
  radio.addEventListener("change", () => selezionaSessione(sessione));
  label.append(radio, orario, residui);
  el("fasce").append(label);
  if (prescelta === sessione.id && !radio.disabled) radio.checked = true;
  return radio.checked;
}

const paginazioneFasce = collegaPaginazione(el("altre-sessioni"), {
  async leggi(pagina, { indirizzo, parametri, prescelta }, { attiva, iniziale }) {
    const leggiPagina = (numero) => {
      const query = new URLSearchParams(parametri);
      query.set("pagina", numero);
      return richiesta(indirizzo + query);
    };
    const prima = await leggiPagina(pagina);
    if (!iniziale || !prescelta) return prima;
    // Un accesso scelto dal catalogo può trovarsi oltre la prima pagina.
    let dati = prima;
    while (attiva()) {
      if (dati.elementi.some((accesso) => accesso.id === prescelta)) return dati;
      if (!dati.ha_altre) break;
      dati = await leggiPagina(dati.pagina + 1);
    }
    return prima;
  },
  mostra(dati, { prescelta }) {
    el("fasce").replaceChildren();
    let scelta;
    const selezionata = sessioneScelta?.id ?? prescelta;
    for (const accesso of dati.elementi) if (aggiungiFascia(accesso, selezionata)) scelta = accesso;
    el("scelta-sessione").hidden = !dati.elementi.length;
    mostraEsito(el("stato-sessioni"), dati.elementi.length ? "" :
      "Nessuna fascia compatibile con posti liberi. Scegli un altro giorno o un’altra formula.");
    if (scelta && !sessioneScelta) selezionaSessione(scelta);
  },
  errore: (errore) => mostraEsito(el("stato-sessioni"), messaggio(errore), true),
});

function caricaFasce(prescelta) {
  ++versioneFasce;
  sessioneScelta = null;
  el("fasce").replaceChildren();
  el("scelta-sessione").hidden = el("campo-mostra").hidden = true;
  paginazioneFasce.nascondi();
  mostra.replaceChildren();
  mostraDatiPrenotazione(false);
  azzeraPreventivo();
  invalidaQuote();
  mostraFasciaFissata();
  el("titolo-fasce").textContent = formulaScelta().combinata
    ? "Primo accesso · museo · ora di Roma" : "Fasce orarie · ora di Roma";
  if (!giorno.value) {
    mostraEsito(el("stato-sessioni"), "");
    return;
  }
  mostraEsito(el("stato-sessioni"), "Caricamento delle fasce orarie…");
  const parametri = parametriDisponibilita();
  parametri.set("data", giorno.value);
  const indirizzo = "/api/esperienze/" + visitaScelta.id + "/sessioni?";
  return paginazioneFasce.carica({ indirizzo, parametri, prescelta });
}

function selezionaSessione(sessione) {
  sessioneScelta = sessione;
  sessioniScelte.set(sessione.visita_id, sessione);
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

/** Conta i posti effettivi usando il peso di ciascun biglietto pubblicato dal listino. */
function contaPartecipanti(quantita) {
  return Object.entries(quantita).reduce(
    (somma, [categoria, numero]) => somma + (numero || 0) * personePerBiglietto.get(categoria), 0,
  );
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
  const posti = contaPartecipanti(quantita);
  const disponibilita = postiDisponibili();
  for (const campo of campiTariffa) {
    const peso = personePerBiglietto.get(categoriaCampo(campo));
    const altri = posti - (campo.disabled ? 0 : (campo.valueAsNumber || 0) * peso);
    aggiornaContatore(campo, Math.max(0, Math.floor((disponibilita - altri) / peso)));
  }
  el("nota-supplementi").hidden = soloMostra;
  const serveAdulto = Boolean((quantita.bambini || quantita.junior) && !quantita.famiglia);
  el("campo-accompagnamento").hidden = !serveAdulto;
  accompagnamento.disabled = !serveAdulto;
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
  mostraDatiRiepilogo();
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
  mostraDatiRiepilogo();
  statoPreventivo("Aggiornamento…", true);
  attesaPreventivo = setTimeout(calcola, 300);
}

async function aggiornaFormula() {
  const versione = ++versioneMostra;
  invalidaQuote();
  if (!sessioneScelta) return;
  const policy = listino.formule.find((voce) => voce.id === formula.value);
  const fissataOggi = fasciaMostraFissata?.data_locale === giorno.value ? fasciaMostraFissata.id : "";
  const sceltaPrima = String(fissataOggi || ultimoAbbinamento?.id || "");
  mostraDatiRiepilogo();
  mostra.replaceChildren(new Option("Seleziona una fascia", ""));
  el("stato-fascia-mostra").replaceChildren();
  el("campo-mostra").hidden = !policy.combinata;
  mostraFasciaFissata();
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
    let fasce = await richiesta("/api/sessioni/" + sessioneScelta.id + "/abbinamenti");
    if (versione !== versioneMostra || !sessioneScelta) return;
    if (mostraOrigine) fasce = fasce.filter((fascia) => fascia.visita_id === mostraOrigine);
    for (const fascia of fasce) {
      const opzione = new Option(ora(fascia) + " · " + fascia.titolo + " · " + disponibilita(fascia), fascia.id);
      opzione.accesso = fascia;
      opzione.disabled = !fascia.disponibilita;
      opzione.dataset.posti = fascia.disponibilita;
      mostra.add(opzione);
    }
    if (!fasce.some((fascia) => fascia.disponibilita)) {
      mostra.options[0].textContent = "Nessuna fascia compatibile disponibile";
      el("nota-mostra").textContent = "Non ci sono fasce compatibili con posti liberi. Scegli un’altra fascia del museo o un altro giorno.";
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
  const selezionata = mostra.selectedOptions[0]?.accesso;
  const stato = el("stato-fascia-mostra");
  stato.replaceChildren();
  // Le opzioni native mostrano il testo. La fascia selezionata può mostrare anche il badge.
  if (selezionata && selezionata.disponibilita <= 5 && selezionata.id !== fasciaMostraFissata?.id) {
    const badge = document.createElement("span");
    indicaDisponibilita(badge, selezionata);
    stato.append(badge);
  }
  ultimoAbbinamento = selezionata;
  if (selezionata) {
    esperienzeScelte.set("mostra", selezionata.visita_id);
    sessioniScelte.set(selezionata.visita_id, selezionata);
  }
  mostraFasciaFissata();
  invalidaQuote();
  mostraDatiPrenotazione(Boolean(mostra.value));
  aggiornaPreventivo();
}

function datiPreventivo() {
  const policy = listino.formule.find((voce) => voce.id === formula.value);
  const dati = {
    sessione_id: sessioneScelta.id, formula: formula.value,
    quantita_tariffe: quantitaTariffe(),
    audioguide: policy.audioguide ? Number(audioguide.value) : 0,
    accompagnamento: !accompagnamento.disabled && accompagnamento.checked,
  };
  if (policy.combinata) dati.sessione_mostra_id = Number(mostra.value);
  return dati;
}

function descriviRiepilogo(dati) {
  const accessi = dati.accessi.map((accesso) => accesso.titolo + " · " + formatoData.format(new Date(accesso.inizio_utc)));
  return [dati.etichetta_formula, ...accessi, dati.posti + " partecipanti · " + dati.audioguide + " audioguide"];
}

/** Mantiene visibili le scelte correnti anche durante il calcolo del prezzo. */
function mostraDatiRiepilogo(risposta) {
  const secondo = sessioneScelta && formulaScelta()?.combinata ? mostra.selectedOptions[0]?.accesso : null;
  const accessi = risposta?.accessi ?? [sessioneScelta, secondo].filter(Boolean);
  const posti = risposta?.posti ?? (biglietti.hidden ? 0 : contaPartecipanti(quantitaTariffe()));
  const righe = [formulaScelta()?.etichetta, giorno.value && dataLeggibile(giorno.value)];
  for (const accesso of accessi) righe.push(accesso.titolo + " · " + ora(accesso));
  if (posti) righe.push(posti === 1 ? "1 partecipante" : posti + " partecipanti");
  el("visita-preventivo").replaceChildren(...righe.filter(Boolean).map((testo) => {
    const riga = document.createElement("p");
    riga.textContent = testo;
    return riga;
  }));
}

/** Presenta le quantità e i prezzi unitari ricevuti, inclusi sconti e supplementi. */
function mostraTariffe(destinazione, righe) {
  destinazione.replaceChildren(...righe.map((riga) => {
    const elemento = document.createElement("li");
    const nome = document.createElement("span");
    const unita = { guida: "prenotazione",
      mostra_abbinata: "persona", audioguida: "dispositivo", famiglia: "pacchetto" }[riga.codice];
    nome.textContent = riga.etichetta + (unita ? " · per " + unita : "");
    const prezzo = document.createElement("span");
    prezzo.textContent = riga.quantita + " × " + euro(riga.prezzo_unitario_cent);
    if (riga.quantita > 1) prezzo.textContent += " = " + euro(riga.quantita * riga.prezzo_unitario_cent);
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
  const posti = contaPartecipanti(dati.quantita_tariffe);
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
    if (!Number.isInteger(risposta?.totale_cent) || typeof risposta.riferimento_preventivo !== "string"
        || !risposta.riferimento_preventivo) {
      throw new Error("Il preventivo ricevuto è incompleto.");
    }
    quote = { ...dati, totale_cent: risposta.totale_cent, riferimento_preventivo: risposta.riferimento_preventivo };
    mostraTariffe(el("righe-preventivo"), risposta.dettaglio_tariffe);
    mostraDatiRiepilogo(risposta);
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
  // Sospende mouse e tastiera sulle scelte senza alterare i singoli stati disabled.
  const scelte = form.querySelector(".scelte-prenota");
  scelte.inert = true;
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
    sessioniScelte.delete(visitaScelta.id);
    await impostaEsperienza(giornoConfermato);
    el("codice-confermato").focus();
  } catch (errore) {
    mostraEsito(el("stato-prenota"), messaggio(errore), true);
    if (errore.codice === "totale_modificato") {
      await calcola();
      if (quote) mostraEsito(el("stato-prenota"), "Il listino è cambiato. Controlla il riepilogo aggiornato e conferma di nuovo.");
    } else if (errore.stato === 409) {
      await impostaEsperienza();
      mostraEsito(el("stato-prenota"), messaggio(errore), true);
    }
  } finally {
    scelte.inert = false;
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
    if (visitaScelta && !prenotazioneInCorso) await caricaFasce();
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
  risultati = null;
  caricaCatalogo();
});
formGiorno.addEventListener("submit", (evento) => {
  evento.preventDefault();
  caricaCatalogo();
});
el("azzera-filtri").addEventListener("click", () => {
  filtri.reset();
  ricerca = new URLSearchParams();
  risultati = null;
  caricaCatalogo();
});
el("percorso-esperienze").addEventListener("click", () => cambiaPercorso("esperienze"));
el("percorso-giorno").addEventListener("click", () => cambiaPercorso("giorno"));
formula.addEventListener("change", () => {
  if (formulaScelta().combinata && sessioneScelta?.modalita === "mostra") fasciaMostraFissata = sessioneScelta;
  if (visitaScelta?.modalita !== formulaScelta().modalita || !esperienza.value) caricaEsperienzePrenotabili();
  else impostaEsperienza();
});
esperienza.addEventListener("change", () => impostaEsperienza());
el("cambia-abbinamento").addEventListener("click", () => {
  fasciaMostraFissata = null;
  mostraOrigine = null;
  ultimoAbbinamento = null;
  mostra.value = "";
  impostaEsperienza();
});
accompagnamento.addEventListener("change", aggiornaPreventivo);
mostra.addEventListener("change", selezionaMostra);
for (const campo of campiTariffa) campo.addEventListener("input", aggiornaPreventivo);
audioguide.addEventListener("input", aggiornaPreventivo);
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
// Il riepilogo torna nel flusso se la sua altezza non permette di tenerlo interamente visibile.
const riepilogo = el("preventivo");
function adattaRiepilogo() {
  const altezzaHeader = document.querySelector(".testata").offsetHeight;
  riepilogo.style.setProperty("--spazio-testata", altezzaHeader + 12 + "px");
  riepilogo.classList.toggle("riepilogo-alto", riepilogo.offsetHeight + altezzaHeader + 24 > window.innerHeight);
}
new ResizeObserver(adattaRiepilogo).observe(riepilogo);
window.addEventListener("resize", adattaRiepilogo);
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

for (const pulsante of tab) {
  pulsante.addEventListener("click", () => {
    modalitaAttiva = pulsante.id.slice("catalogo-".length);
    presentaTab();
  });
  pulsante.addEventListener("keydown", (evento) => {
    const indice = tab.indexOf(pulsante);
    const spostamenti = { ArrowLeft: (indice + tab.length - 1) % tab.length,
      ArrowRight: (indice + 1) % tab.length, Home: 0, End: tab.length - 1 };
    if (!(evento.key in spostamenti)) return;
    evento.preventDefault();
    const prossima = tab[spostamenti[evento.key]];
    prossima.click();
    prossima.focus();
  });
}

async function raggiungiCatalogo(hash) {
  if (!ancoreCatalogo.has(hash)) return;
  if (hash === "#mostre-archivio") {
    modalitaAttiva = "mostra";
    if (ricerca.size) {
      filtri.reset();
      ricerca = new URLSearchParams();
      risultati = null;
    }
  } else if (hash.startsWith("#catalogo-")) {
    modalitaAttiva = hash.slice("#catalogo-".length);
  }
  await cambiaPercorso(hash === "#percorso-giorno" ? "giorno" : "esperienze");
  if (hash === "#mostre-archivio") el("mostre-archivio").open = true;
  const destinazione = el(hash.slice(1));
  (destinazione.hidden ? el("visite") : destinazione).scrollIntoView();
}
document.addEventListener("click", (evento) => {
  const link = evento.target.closest("a[href]");
  if (!link || link.origin !== location.origin || link.pathname !== location.pathname
      || evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) return;
  if (!ancoreCatalogo.has(link.hash)) return;
  evento.preventDefault();
  if (location.hash !== link.hash) history.pushState(null, "", link.hash);
  raggiungiCatalogo(link.hash);
});
window.addEventListener("hashchange", () => raggiungiCatalogo(location.hash));
el("prezzo-audioguida").textContent = euro(listino.prezzo_audioguida_cent).replace(",00", "");
if (["#percorso-giorno", "#mostre-archivio", ...tab.map((p) => "#" + p.id)].includes(location.hash)) {
  raggiungiCatalogo(location.hash);
} else caricaCatalogo();
