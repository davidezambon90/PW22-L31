import { formatoData, mostraEsito, richiesta } from "./api.js";

const API_ADMIN = "/api/admin";
const LOGIN = "/admin/login";
const formLogin = document.querySelector("#form-login");

function messaggio(errore) {
  return errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.";
}

async function preparaLogin(form) {
  const stato = document.querySelector("#stato-login");
  const invia = form.querySelector("button");
  let sessione;
  try {
    sessione = await richiesta(API_ADMIN + "/sessione");
    invia.disabled = false;
  } catch (errore) {
    mostraEsito(stato, messaggio(errore), true);
    return;
  }
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (invia.disabled) return;
    invia.disabled = true;
    mostraEsito(stato, "");
    const dati = Object.fromEntries(new FormData(form));
    try {
      await richiesta(API_ADMIN + "/login", { metodo: "POST", dati, csrf: sessione.csrf });
      window.location.assign("/admin");
    } catch (errore) {
      mostraEsito(stato, messaggio(errore), true);
      form.elements.password.select();
      invia.disabled = false;
    }
  });
}

const partiOrario = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome",
  hourCycle: "h23",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

function valoreOrario(iso) {
  const parti = Object.fromEntries(partiOrario.formatToParts(new Date(iso)).map(({ type, value }) => [type, value]));
  return parti.year + "-" + parti.month + "-" + parti.day + "T" + parti.hour + ":" + parti.minute;
}

async function preparaAmministrazione() {
  const stato = document.querySelector("#stato-admin");
  const calendario = document.querySelector("#calendario");
  const statoCalendario = document.querySelector("#stato-calendario");
  const sezionePrenotazioni = document.querySelector("#sezione-prenotazioni");
  const titoloPrenotazioni = document.querySelector("#titolo-prenotazioni");
  const statoPrenotazioni = document.querySelector("#stato-prenotazioni");
  const tabellaPrenotazioni = document.querySelector("#tabella-prenotazioni");
  const corpoTabella = document.querySelector("#prenotazioni");
  const form = document.querySelector("#form-visita");
  const titoloEditor = document.querySelector("#titolo-editor");
  const statoEditor = document.querySelector("#stato-editor");
  const salva = document.querySelector("#salva-visita");
  const annullaModifica = document.querySelector("#annulla-modifica");
  const esci = document.querySelector("#esci");
  let visitaInModifica = null;
  let visitaConsultata = null;
  let sessione;

  function gestisciErrore(errore, elemento) {
    if (errore.stato === 401) {
      window.location.assign(LOGIN);
      return;
    }
    mostraEsito(elemento, messaggio(errore), true);
  }

  function impostaEditor(visita) {
    visitaInModifica = visita?.id ?? null;
    form.reset();
    titoloEditor.textContent = visita ? "Modifica visita" : "Nuova visita";
    salva.textContent = visita ? "Salva modifiche" : "Crea visita";
    annullaModifica.hidden = !visita;
    if (visita) {
      form.elements.titolo.value = visita.titolo;
      form.elements.descrizione.value = visita.descrizione;
      form.elements.inizio_locale.value = valoreOrario(visita.inizio_utc);
      form.elements.capienza.value = visita.capienza;
      form.elements.titolo.focus();
    }
  }

  async function caricaPrenotazioni(visita, spostaFocus = true) {
    visitaConsultata = visita.id;
    titoloPrenotazioni.textContent = "Prenotazioni · " + visita.titolo;
    sezionePrenotazioni.hidden = false;
    tabellaPrenotazioni.hidden = true;
    mostraEsito(statoPrenotazioni, "Caricamento delle prenotazioni…");
    if (spostaFocus) titoloPrenotazioni.focus();

    try {
      const prenotazioni = await richiesta(API_ADMIN + "/visite/" + visita.id + "/prenotazioni");
      if (visitaConsultata !== visita.id) return;
      corpoTabella.replaceChildren();
      for (const prenotazione of prenotazioni) {
        const riga = corpoTabella.insertRow();
        for (const valore of [
          prenotazione.nome,
          prenotazione.email,
          prenotazione.posti,
          prenotazione.stato === "attiva" ? "Attiva" : "Annullata",
          formatoData.format(new Date(prenotazione.creata_il)),
        ]) {
          riga.insertCell().textContent = valore;
        }
      }
      tabellaPrenotazioni.hidden = !prenotazioni.length;
      mostraEsito(statoPrenotazioni, prenotazioni.length ? "" : "Nessuna prenotazione per questa visita.");
    } catch (errore) {
      if (visitaConsultata === visita.id) gestisciErrore(errore, statoPrenotazioni);
    }
  }

  function aggiungiVoce(visita) {
    const voce = document.createElement("li");
    const titolo = document.createElement("h3");
    titolo.textContent = visita.titolo;
    const dettagli = document.createElement("p");
    dettagli.textContent = formatoData.format(new Date(visita.inizio_utc)) + " · "
      + (visita.capienza - visita.disponibilita) + " posti prenotati su " + visita.capienza;
    const azioni = document.createElement("div");
    azioni.className = "azioni calendario-azioni";

    if (visita.modificabile) {
      const modifica = document.createElement("button");
      modifica.type = "button";
      modifica.className = "secondario";
      modifica.textContent = "Modifica";
      modifica.addEventListener("click", () => {
        if (salva.disabled) return;
        mostraEsito(statoEditor, "");
        impostaEditor(visita);
      });
      azioni.append(modifica);
    }

    const prenotazioni = document.createElement("button");
    prenotazioni.type = "button";
    prenotazioni.className = "secondario";
    prenotazioni.textContent = "Prenotazioni";
    prenotazioni.addEventListener("click", () => caricaPrenotazioni(visita));
    azioni.append(prenotazioni);
    voce.append(titolo, dettagli, azioni);
    calendario.append(voce);
  }

  async function caricaVisite() {
    try {
      const visite = await richiesta(API_ADMIN + "/visite");
      calendario.replaceChildren();
      visite.forEach(aggiungiVoce);
      mostraEsito(statoCalendario, visite.length ? "" : "Nessuna visita registrata.");
    } catch (errore) {
      gestisciErrore(errore, statoCalendario);
    }
  }

  async function caricaDashboard() {
    try {
      const dati = await richiesta(API_ADMIN + "/dashboard");
      for (const campo of ["visite_future", "prenotazioni_attive", "posti_prenotati", "posti_totali"]) {
        document.getElementById(campo).textContent = dati[campo].toLocaleString("it-IT");
      }
      const tasso = dati.tasso_occupazione;
      document.querySelector("#tasso_occupazione").textContent = tasso === null
        ? "—"
        : (tasso / 100).toLocaleString("it-IT", { style: "percent", maximumFractionDigits: 1 });
    } catch (errore) {
      gestisciErrore(errore, stato);
    }
  }

  try {
    sessione = await richiesta(API_ADMIN + "/sessione");
    if (!sessione.autenticato) {
      window.location.assign(LOGIN);
      return;
    }
    salva.disabled = false;
    esci.disabled = false;
  } catch (errore) {
    gestisciErrore(errore, stato);
    return;
  }

  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (salva.disabled) return;
    salva.disabled = true;
    annullaModifica.disabled = true;
    mostraEsito(statoEditor, "");
    const dati = Object.fromEntries(new FormData(form));
    dati.capienza = Number(dati.capienza);
    const modifica = visitaInModifica !== null;
    const rotta = API_ADMIN + "/visite" + (modifica ? "/" + visitaInModifica : "");
    try {
      const visita = await richiesta(rotta, {
        metodo: modifica ? "PATCH" : "POST", dati, csrf: sessione.csrf,
      });
      impostaEditor(null);
      mostraEsito(statoEditor, modifica ? "Visita aggiornata." : "Visita creata.");
      await Promise.all([caricaVisite(), caricaDashboard()]);
      if (visitaConsultata === visita.id) await caricaPrenotazioni(visita, false);
    } catch (errore) {
      gestisciErrore(errore, statoEditor);
    } finally {
      salva.disabled = false;
      annullaModifica.disabled = false;
    }
  });

  annullaModifica.addEventListener("click", () => {
    impostaEditor(null);
    mostraEsito(statoEditor, "");
  });

  esci.addEventListener("click", async () => {
    esci.disabled = true;
    try {
      await richiesta(API_ADMIN + "/logout", { metodo: "POST", csrf: sessione.csrf });
      window.location.assign(LOGIN);
    } catch (errore) {
      gestisciErrore(errore, stato);
      esci.disabled = false;
    }
  });

  await Promise.all([caricaVisite(), caricaDashboard()]);
}

if (formLogin) preparaLogin(formLogin);
else preparaAmministrazione();
