import { formatoData, mostraEsito, richiesta } from "./api.js";

const API = "/api/admin";
const elemento = (id) => document.getElementById(id);
const viste = ["sessioni", "esperienze", "programmazioni"];
const formSessione = elemento("form-sessione");
const formEsperienza = elemento("form-esperienza");
const formRegola = elemento("form-regola");
const filtri = elemento("filtri-sessioni");
const pagine = { sessioni: 1, esperienze: 1, programmazioni: 1 };
const richieste = { sessioni: 0, esperienze: 0, programmazioni: 0 };
const modifica = { sessione: null, esperienza: null, regola: null };
const nomiFrequenze = { singola: "Data singola", settimanale: "Settimanale", mensile: "Mensile" };
const giorniBrevi = ["", "Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"];
const orarioRoma = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome", hourCycle: "h23",
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
});

let csrf;
let sessioneConsultata = null;

function scrivi(percorso, metodo, dati) {
  return richiesta(API + percorso, { metodo, dati, csrf });
}

function gestisciErrore(errore, destinazione) {
  if (errore.stato === 401) window.location.assign("/admin/login");
  else mostraEsito(destinazione, errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.", true);
}

function valoreOrario(iso) {
  const parti = Object.fromEntries(orarioRoma.formatToParts(new Date(iso)).map(({ type, value }) => [type, value]));
  return parti.year + "-" + parti.month + "-" + parti.day + "T" + parti.hour + ":" + parti.minute;
}

function datiForm(form) {
  return Object.fromEntries(new FormData(form));
}

function attivaVista(tipo) {
  for (const vista of viste) {
    elemento("vista-" + vista).hidden = vista !== tipo;
    document.querySelector('[data-vista="' + vista + '"]').setAttribute("aria-pressed", vista === tipo);
  }
  caricaLista(tipo);
}

function impostaStatoEditor(tipo, record, titolo, azione) {
  modifica[tipo] = record?.id ?? null;
  elemento("titolo-editor-" + tipo).textContent = titolo;
  elemento("ripristina-" + tipo).hidden = !record;
  elemento("form-" + tipo).querySelector('button[type="submit"]').textContent = azione;
  mostraEsito(elemento("esito-" + tipo), "");
}

function impostaEsperienza(record) {
  formEsperienza.reset();
  impostaStatoEditor("esperienza", record, record ? "Modifica tipo di visita" : "Nuovo tipo di visita",
    record ? "Salva tipo di visita" : "Crea tipo di visita");
  if (record) {
    for (const campo of ["titolo", "descrizione", "categoria", "durata_minuti", "capienza_predefinita"]) {
      formEsperienza.elements[campo].value = record[campo];
    }
    formEsperienza.elements.titolo.focus();
  }
}

function impostaSessione(record) {
  formSessione.reset();
  impostaStatoEditor("sessione", record, record ? "Modifica sessione" : "Nuova sessione",
    record ? "Salva sessione" : "Crea sessione");
  formSessione.elements.visita_id.disabled = Boolean(record);
  if (record) {
    formSessione.elements.visita_id.value = record.visita_id;
    formSessione.elements.inizio_locale.value = valoreOrario(record.inizio_utc);
    formSessione.elements.capienza.value = record.capienza;
    formSessione.elements.inizio_locale.focus();
  }
}

function mostraCampiFrequenza() {
  const frequenza = formRegola.elements.frequenza.value;
  elemento("campo-data-finale").hidden = frequenza === "singola";
  formRegola.elements.data_finale.required = frequenza !== "singola";
  elemento("campo-settimana").hidden = frequenza !== "settimanale";
  elemento("campo-mese").hidden = frequenza !== "mensile";
  formRegola.elements.giorno_mese.required = frequenza === "mensile";
}

function impostaRegola(record) {
  formRegola.reset();
  impostaStatoEditor("regola", record, record ? "Modifica programmazione" : "Nuova programmazione",
    record ? "Salva regola" : "Programma e genera");
  formRegola.elements.visita_id.disabled = Boolean(record);
  if (record) {
    for (const campo of ["visita_id", "frequenza", "data_iniziale", "data_finale", "giorno_mese", "capienza"]) {
      formRegola.elements[campo].value = record[campo] ?? "";
    }
    formRegola.elements.fasce_orarie.value = record.fasce_orarie.join(", ");
    for (const casella of formRegola.querySelectorAll('[name="giorni_settimana"]')) {
      casella.checked = record.giorni_settimana.includes(Number(casella.value));
    }
    formRegola.elements.frequenza.focus();
  }
  mostraCampiFrequenza();
}

/** I selettori riportano i tipi di visita anche quando il catalogo è su più pagine. */
async function caricaOpzioniVisite() {
  const visite = [];
  let pagina = 1;
  let haAltre = true;
  while (haAltre) {
    const risultato = await richiesta(API + "/esperienze?pagina=" + pagina);
    visite.push(...risultato.elementi);
    haAltre = risultato.ha_altre;
    pagina += 1;
  }
  for (const [select, etichetta] of [
    [filtri.elements.visita_id, "Tutti i tipi di visita"],
    [formSessione.elements.visita_id, "Seleziona un tipo di visita"],
    [formRegola.elements.visita_id, "Seleziona un tipo di visita"],
  ]) {
    const selezionata = select.value;
    select.replaceChildren(new Option(etichetta, ""));
    for (const visita of visite) select.add(new Option(visita.titolo, visita.id));
    if ([...select.options].some((opzione) => opzione.value === selezionata)) select.value = selezionata;
  }
}

function voceLista(titolo, dettagli) {
  const voce = document.createElement("li");
  const contenuto = document.createElement("div");
  const intestazione = document.createElement("h3");
  const descrizione = document.createElement("p");
  const azioni = document.createElement("div");
  intestazione.textContent = titolo;
  descrizione.textContent = dettagli;
  azioni.className = "azioni";
  contenuto.append(intestazione, descrizione);
  voce.append(contenuto, azioni);
  return { voce, azioni };
}

function pulsante(testo, azione) {
  const bottone = document.createElement("button");
  bottone.type = "button";
  bottone.className = "bordo";
  bottone.textContent = testo;
  bottone.addEventListener("click", () => azione(bottone));
  return bottone;
}

function voceEsperienza(visita) {
  const { voce, azioni } = voceLista(visita.titolo,
    visita.categoria + " · " + visita.durata_minuti + " min · " + visita.capienza_predefinita + " posti predefiniti");
  azioni.append(pulsante("Modifica", () => impostaEsperienza(visita)), pulsante("Programma", () => {
    impostaRegola();
    formRegola.elements.visita_id.value = visita.id;
    attivaVista("programmazioni");
    formRegola.elements.frequenza.focus();
  }));
  return voce;
}

function voceSessione(sessione) {
  const occupati = sessione.capienza - sessione.disponibilita;
  const { voce, azioni } = voceLista(sessione.titolo,
    formatoData.format(new Date(sessione.inizio_utc)) + " · " + occupati + " / " + sessione.capienza + " posti prenotati");
  if (sessione.modificabile) azioni.append(pulsante("Modifica", () => impostaSessione(sessione)));
  azioni.append(pulsante("Prenotazioni", () => caricaPrenotazioni(sessione)));
  return voce;
}

function voceRegola(regola) {
  const frequenza = nomiFrequenze[regola.frequenza];
  const giorni = regola.giorni_settimana.map((giorno) => giorniBrevi[giorno]).join(", ");
  const ricorrenza = giorni || (regola.giorno_mese ? "Giorno " + regola.giorno_mese : "");
  const periodo = regola.data_iniziale === regola.data_finale ? regola.data_iniziale : regola.data_iniziale + " → " + regola.data_finale;
  const dettagli = [frequenza, periodo, ricorrenza, regola.fasce_orarie.join(", ")].filter(Boolean).join(" · ");
  const { voce, azioni } = voceLista(regola.titolo, dettagli);
  azioni.append(pulsante("Modifica", () => impostaRegola(regola)), pulsante("Genera sessioni", async (bottone) => {
    bottone.disabled = true;
    try {
      const risultato = await scrivi("/programmazioni/" + regola.id + "/genera", "POST");
      mostraEsito(elemento("stato-programmazioni"), esitoGenerazione(risultato));
      caricaDashboard();
    } catch (errore) {
      gestisciErrore(errore, elemento("stato-programmazioni"));
    } finally {
      bottone.disabled = false;
    }
  }));
  return voce;
}

const voci = { sessioni: voceSessione, esperienze: voceEsperienza, programmazioni: voceRegola };
const statiVuoti = {
  sessioni: "Nessuna sessione per i filtri selezionati.",
  esperienze: "Nessun tipo di visita. Crea la prima esperienza dal modulo.",
  programmazioni: "Nessuna programmazione registrata.",
};

async function caricaLista(tipo, pagina = 1) {
  const progressivo = ++richieste[tipo];
  const esito = elemento("stato-" + tipo);
  const lista = elemento("lista-" + tipo);
  mostraEsito(esito, "Caricamento…");
  try {
    const parametri = tipo === "sessioni" ? new URLSearchParams(new FormData(filtri)) : new URLSearchParams();
    if (!parametri.get("visita_id")) parametri.delete("visita_id");
    parametri.set("pagina", pagina);
    const risultato = await richiesta(API + "/" + tipo + "?" + parametri);
    if (progressivo !== richieste[tipo]) return;
    pagine[tipo] = pagina;
    lista.replaceChildren(...risultato.elementi.map(voci[tipo]));
    mostraEsito(esito, risultato.elementi.length ? "" : statiVuoti[tipo]);
    const navigazione = elemento("pagine-" + tipo);
    navigazione.hidden = pagina === 1 && !risultato.ha_altre;
    navigazione.querySelector(".numero-pagina").textContent = "Pagina " + pagina;
    navigazione.querySelector(".indietro").disabled = pagina === 1;
    navigazione.querySelector(".avanti").disabled = !risultato.ha_altre;
  } catch (errore) {
    if (progressivo === richieste[tipo]) gestisciErrore(errore, esito);
  }
}

async function caricaPrenotazioni(sessione) {
  sessioneConsultata = sessione.id;
  const titolo = elemento("titolo-prenotazioni");
  const stato = elemento("stato-prenotazioni");
  const tabella = elemento("tabella-prenotazioni");
  elemento("sezione-prenotazioni").hidden = false;
  titolo.textContent = "Prenotazioni · " + sessione.titolo;
  titolo.focus();
  tabella.hidden = true;
  mostraEsito(stato, "Caricamento delle prenotazioni…");
  try {
    const prenotazioni = await richiesta(API + "/sessioni/" + sessione.id + "/prenotazioni");
    if (sessioneConsultata !== sessione.id) return;
    const corpo = elemento("prenotazioni");
    corpo.replaceChildren();
    for (const prenotazione of prenotazioni) {
      const riga = corpo.insertRow();
      const celle = [
        ["Nome", prenotazione.nome], ["Email", prenotazione.email], ["Posti", prenotazione.posti],
        ["Stato", prenotazione.stato === "attiva" ? "Attiva" : "Annullata"],
        ["Ricevuta il", formatoData.format(new Date(prenotazione.creata_il))],
      ];
      for (const [etichetta, valore] of celle) {
        const cella = riga.insertCell();
        // La tabella impilata ripete l'etichetta solo a livello visivo.
        const etichettaMobile = document.createElement("span");
        etichettaMobile.className = "etichetta-mobile";
        etichettaMobile.setAttribute("aria-hidden", "true");
        etichettaMobile.textContent = etichetta;
        cella.append(etichettaMobile, document.createTextNode(valore));
      }
    }
    tabella.hidden = !prenotazioni.length;
    mostraEsito(stato, prenotazioni.length ? "" : "Nessuna prenotazione per questa sessione.");
  } catch (errore) {
    if (sessioneConsultata === sessione.id) gestisciErrore(errore, stato);
  }
}

async function caricaDashboard() {
  try {
    const dati = await richiesta(API + "/dashboard");
    for (const chiave of ["visite_future", "prenotazioni_attive", "posti_prenotati", "posti_totali"]) {
      elemento(chiave).textContent = dati[chiave].toLocaleString("it-IT");
    }
    const tasso = dati.tasso_occupazione;
    elemento("tasso_occupazione").textContent = tasso === null ? "—"
      : (tasso / 100).toLocaleString("it-IT", { style: "percent", maximumFractionDigits: 1 });
  } catch (errore) {
    gestisciErrore(errore, elemento("stato-admin"));
  }
}

function esitoGenerazione(dati) {
  return "Sessioni create: " + dati.create + " · già presenti: " + dati.gia_presenti + " · trascorse: " + dati.trascorse + ".";
}

/** Blocca il doppio invio e mantiene gli errori accanto al modulo interessato. */
function collegaModulo(tipo, inviaDati) {
  const form = elemento("form-" + tipo);
  const invia = form.querySelector('button[type="submit"]');
  const esito = elemento("esito-" + tipo);
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (invia.disabled || !csrf) return;
    invia.disabled = true;
    mostraEsito(esito, "");
    try {
      const messaggio = await inviaDati(datiForm(form), modifica[tipo]);
      mostraEsito(esito, messaggio);
    } catch (errore) {
      gestisciErrore(errore, esito);
    } finally {
      invia.disabled = false;
    }
  });
}

async function salvaEsperienza(dati, id) {
  dati.durata_minuti = Number(dati.durata_minuti);
  dati.capienza_predefinita = Number(dati.capienza_predefinita);
  await scrivi("/esperienze" + (id ? "/" + id : ""), id ? "PATCH" : "POST", dati);
  impostaEsperienza();
  await Promise.all([caricaLista("esperienze"), caricaOpzioniVisite()]);
  return id ? "Tipo di visita aggiornato." : "Tipo di visita creato.";
}

async function salvaSessione(dati, id) {
  if (!id) dati.visita_id = Number(dati.visita_id);
  if (dati.capienza) dati.capienza = Number(dati.capienza);
  else delete dati.capienza;
  await scrivi("/sessioni" + (id ? "/" + id : ""), id ? "PATCH" : "POST", dati);
  impostaSessione();
  await Promise.all([caricaLista("sessioni"), caricaDashboard()]);
  return id ? "Sessione aggiornata." : "Sessione creata.";
}

async function salvaRegola(dati, id) {
  if (!id) dati.visita_id = Number(dati.visita_id);
  dati.fasce_orarie = dati.fasce_orarie.split(",").map((ora) => ora.trim()).filter(Boolean);
  dati.giorni_settimana = [...formRegola.querySelectorAll('[name="giorni_settimana"]:checked')]
    .map((casella) => Number(casella.value));
  dati.giorno_mese = dati.giorno_mese ? Number(dati.giorno_mese) : null;
  if (dati.capienza) dati.capienza = Number(dati.capienza);
  else delete dati.capienza;
  const risposta = await scrivi("/programmazioni" + (id ? "/" + id : ""), id ? "PATCH" : "POST", dati);
  impostaRegola();
  await Promise.all([caricaLista("programmazioni"), caricaDashboard()]);
  return id ? "Regola aggiornata. Usa Genera sessioni per aggiungere le nuove fasce." : esitoGenerazione(risposta);
}

async function inizializza() {
  try {
    const sessione = await richiesta(API + "/sessione");
    if (!sessione.autenticato) {
      window.location.assign("/admin/login");
      return;
    }
    csrf = sessione.csrf;
    elemento("esci").disabled = false;
    await Promise.all([caricaOpzioniVisite(), caricaDashboard(), caricaLista("sessioni")]);
  } catch (errore) {
    gestisciErrore(errore, elemento("stato-admin"));
  }
}

for (const tipo of viste) {
  document.querySelector('[data-vista="' + tipo + '"]').addEventListener("click", () => attivaVista(tipo));
  const navigazione = elemento("pagine-" + tipo);
  navigazione.querySelector(".indietro").addEventListener("click", () => caricaLista(tipo, pagine[tipo] - 1));
  navigazione.querySelector(".avanti").addEventListener("click", () => caricaLista(tipo, pagine[tipo] + 1));
}
filtri.addEventListener("submit", (evento) => {
  evento.preventDefault();
  caricaLista("sessioni");
});
collegaModulo("esperienza", salvaEsperienza);
collegaModulo("sessione", salvaSessione);
collegaModulo("regola", salvaRegola);
elemento("ripristina-esperienza").addEventListener("click", () => impostaEsperienza());
elemento("ripristina-sessione").addEventListener("click", () => impostaSessione());
elemento("ripristina-regola").addEventListener("click", () => impostaRegola());
formRegola.elements.frequenza.addEventListener("change", mostraCampiFrequenza);
elemento("esci").addEventListener("click", async () => {
  elemento("esci").disabled = true;
  try {
    await scrivi("/logout", "POST");
    window.location.assign("/admin/login");
  } catch (errore) {
    gestisciErrore(errore, elemento("stato-admin"));
    elemento("esci").disabled = false;
  }
});
inizializza();
