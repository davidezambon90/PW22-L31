import { mostraEsito, richiesta } from "./api.js";

const orari = document.querySelector("#orari-pubblici");
const orariCaffe = document.querySelector("#settimana-caffe");
const form = document.querySelector("#form-informazioni");

richiesta("/api/orari").then((giorni) => {
  for (const giorno of giorni) {
    const nome = document.createElement("dt");
    const fascia = document.createElement("dd");
    nome.textContent = giorno.nome;
    fascia.textContent = giorno.aperto ? giorno.apertura + "–" + giorno.chiusura : "Chiuso";
    if (giorno.ultimo_ingresso) fascia.textContent += " · ultimo ingresso " + giorno.ultimo_ingresso;
    orari.append(nome, fascia);

    // L’orario dimostrativo del caffè è l’intersezione con l’apertura del museo.
    const apertura = giorno.apertura > "10:00" ? giorno.apertura : "10:00";
    const chiusura = giorno.chiusura < "17:30" ? giorno.chiusura : "17:30";
    const fasciaCaffe = document.createElement("dd");
    fasciaCaffe.textContent = giorno.aperto && apertura < chiusura ? apertura + "–" + chiusura : "Chiuso";
    orariCaffe.append(nome.cloneNode(true), fasciaCaffe);
  }
  document.querySelector("#orari-caffe").hidden = false;
}).catch(() => mostraEsito(document.querySelector("#stato-orari-pubblici"), "Orari temporaneamente non disponibili.", true));

form.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const invia = form.querySelector('button[type="submit"]');
  const esito = document.querySelector("#esito-informazioni");
  invia.disabled = true;
  try {
    const dati = await richiesta("/api/richieste-informazioni", {
      metodo: "POST", dati: Object.fromEntries(new FormData(form)),
    });
    form.reset();
    mostraEsito(esito, dati.messaggio);
  } catch (errore) {
    mostraEsito(esito, errore.stato ? errore.message : "Impossibile inviare il messaggio. Riprova.", true);
  } finally {
    invia.disabled = false;
  }
});
