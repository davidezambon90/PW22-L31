import { formatoData, mostraEsito, richiesta } from "./api.js";

const elenco = document.querySelector("#elenco-visite");
const statoVisite = document.querySelector("#stato-visite");
const modello = document.querySelector("#modello-visita");
const formPrenota = document.querySelector("#form-prenota");
const formAnnulla = document.querySelector("#form-annulla");
const selettore = formPrenota.elements.visita_id;
const campoPosti = formPrenota.elements.posti;
const conferma = document.querySelector("#conferma");
const codiceConfermato = document.querySelector("#codice-confermato");
const statoPrenota = document.querySelector("#stato-prenota");
const statoAnnulla = document.querySelector("#stato-annulla");
const inviaPrenotazione = formPrenota.querySelector("button");
let prenotazioneInCorso = false;

/** Il limite nel modulo aiuta il visitatore. Il server ricontrolla i posti. */
function aggiornaModulo() {
  const massimo = selettore.selectedOptions[0]?.dataset.posti;
  campoPosti.max = massimo || "";
  if (massimo && Number(campoPosti.value) > Number(massimo)) campoPosti.value = massimo;
  inviaPrenotazione.disabled = prenotazioneInCorso || !selettore.value;
}

function aggiungiVisita(visita) {
  const scheda = modello.content.cloneNode(true);
  const data = scheda.querySelector("time");
  data.dateTime = visita.inizio_utc;
  data.textContent = formatoData.format(new Date(visita.inizio_utc));
  scheda.querySelector("h3").textContent = visita.titolo;
  scheda.querySelector(".descrizione").textContent = visita.descrizione;

  const disponibili = visita.disponibilita;
  scheda.querySelector(".disponibilita").textContent = disponibili
    ? disponibili + " posti disponibili su " + visita.capienza
    : "Esaurita · " + visita.capienza + " posti";
  const scegli = scheda.querySelector(".scegli");
  scegli.disabled = !disponibili;
  scegli.addEventListener("click", () => {
    selettore.value = visita.id;
    aggiornaModulo();
    formPrenota.elements.nome.focus();
  });
  elenco.append(scheda);

  if (disponibili) {
    const opzione = new Option(visita.titolo + " — " + data.textContent, visita.id);
    opzione.dataset.posti = disponibili;
    selettore.add(opzione);
  }
}

async function caricaVisite() {
  try {
    const visite = await richiesta("/api/visite");
    const prima = selettore.value;
    elenco.replaceChildren();
    selettore.replaceChildren(new Option("Seleziona una visita", ""));
    visite.forEach(aggiungiVisita);
    if ([...selettore.options].some((opzione) => opzione.value === prima)) selettore.value = prima;
    selettore.disabled = selettore.options.length === 1;
    aggiornaModulo();
    mostraEsito(statoVisite, visite.length ? "" : "Al momento non ci sono visite in programma.");
  } catch {
    mostraEsito(statoVisite, "Impossibile caricare le visite. Aggiorna la pagina per riprovare.", true);
  }
}

selettore.addEventListener("change", aggiornaModulo);

formPrenota.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  if (prenotazioneInCorso) return;
  prenotazioneInCorso = true;
  aggiornaModulo();
  const dati = Object.fromEntries(new FormData(formPrenota));
  dati.visita_id = Number(dati.visita_id);
  dati.posti = Number(dati.posti);
  mostraEsito(statoPrenota, "");

  try {
    const risposta = await richiesta("/api/prenotazioni", { metodo: "POST", dati });
    codiceConfermato.value = risposta.codice;
    conferma.hidden = false;
    mostraEsito(statoPrenota, "Prenotazione confermata.");
    formPrenota.reset();
    await caricaVisite();
  } catch (errore) {
    mostraEsito(statoPrenota, errore.stato ? errore.message : "Impossibile verificare l’esito della richiesta.", true);
    if (errore.stato === 409) await caricaVisite();
  } finally {
    prenotazioneInCorso = false;
    aggiornaModulo();
  }
});

document.querySelector("#copia-codice").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(codiceConfermato.value);
    mostraEsito(statoPrenota, "Codice copiato.");
  } catch {
    codiceConfermato.focus();
    codiceConfermato.select();
    mostraEsito(statoPrenota, "Codice selezionato. Usa il comando Copia del dispositivo.");
  }
});

formAnnulla.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const invia = formAnnulla.querySelector("button");
  if (invia.disabled) return;
  invia.disabled = true;
  mostraEsito(statoAnnulla, "");
  const dati = Object.fromEntries(new FormData(formAnnulla));

  try {
    await richiesta("/api/prenotazioni/annullamento", { metodo: "POST", dati });
    mostraEsito(statoAnnulla, "Prenotazione annullata.");
    formAnnulla.reset();
    await caricaVisite();
  } catch (errore) {
    mostraEsito(statoAnnulla, errore.stato ? errore.message : "Impossibile verificare l’esito della richiesta.", true);
  } finally {
    invia.disabled = false;
  }
});

caricaVisite();
