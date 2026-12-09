import { formatoData, mostraEsito, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const stato = el("stato-account");
const oraRoma = new Intl.DateTimeFormat("it-IT", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Rome" });
let csrf;

function erroreAccount(errore) {
  if (errore.stato === 401) window.location.assign("/admin/login");
  else mostraEsito(stato, errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.", true);
}

function collegaAgenda(form) {
  let versione = 0;
  async function carica() {
    const corrente = ++versione;
    try {
      const dati = await richiesta("/api/admin/appuntamenti?" + new URLSearchParams(new FormData(form)));
      if (corrente !== versione) return;
      el("visite-agenda").textContent = dati.visite;
      el("partecipanti-agenda").textContent = dati.partecipanti;
      el("lista-agenda").replaceChildren(...dati.appuntamenti.map((visita) => {
        const voce = document.createElement("li");
        const testo = document.createElement("div");
        const titolo = document.createElement("h3");
        titolo.textContent = visita.titolo;
        const orario = document.createElement("p");
        orario.textContent = formatoData.format(new Date(visita.inizio_utc)) + " → "
          + oraRoma.format(new Date(visita.fine_utc)) + " · " + visita.durata_minuti + " minuti";
        const posti = document.createElement("p");
        posti.textContent = visita.partecipanti + " partecipanti previsti · " + visita.capienza
          + " posti di capienza · " + visita.disponibilita + " disponibili";
        testo.append(titolo, orario, posti);
        voce.append(testo);
        return voce;
      }));
      mostraEsito(stato, dati.visite ? "" : "Nessun appuntamento nel periodo selezionato.");
    } catch (errore) {
      if (corrente === versione) erroreAccount(errore);
    }
  }
  form.addEventListener("change", carica);
  form.addEventListener("submit", (evento) => evento.preventDefault());
  carica();
}

function collegaPassword(form) {
  const invia = form.querySelector("button");
  invia.disabled = false;
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    invia.disabled = true;
    try {
      const risposta = await richiesta("/api/admin/profilo/password", {
        metodo: "POST", dati: Object.fromEntries(new FormData(form)), csrf,
      });
      csrf = risposta.csrf;
      form.reset();
      mostraEsito(stato, "Password aggiornata.");
    } catch (errore) {
      erroreAccount(errore);
    } finally {
      invia.disabled = false;
    }
  });
}

async function inizializza() {
  try {
    const sessione = await richiesta("/api/admin/sessione");
    if (!sessione.autenticato) {
      window.location.assign("/admin/login");
      return;
    }
    csrf = sessione.csrf;
    el("esci").disabled = false;
    el("esci").addEventListener("click", async () => {
      el("esci").disabled = true;
      try {
        await richiesta("/api/admin/logout", { metodo: "POST", csrf });
        window.location.assign("/admin/login");
      } catch (errore) {
        erroreAccount(errore);
        el("esci").disabled = false;
      }
    });
    if (el("filtri-agenda")) collegaAgenda(el("filtri-agenda"));
    if (el("form-password")) collegaPassword(el("form-password"));
  } catch (errore) {
    erroreAccount(errore);
  }
}

inizializza();
