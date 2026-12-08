import { euro, mostraEsito, portaAlCampo, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);

export function collegaTariffe(scrivi, gestisciErrore) {
  const lista = el("lista-tariffe");
  const form = el("form-tariffa");
  const importo = form.elements.importo;
  const invia = form.querySelector('button[type="submit"]');
  const annulla = el("annulla-tariffa");
  const esito = el("esito-tariffa");
  let voceScelta;
  let ultimoPulsante;
  let salvataggio = false;

  function imposta(voce, pulsante) {
    voceScelta = voce;
    ultimoPulsante = pulsante;
    form.hidden = !voce;
    el("titolo-editor-tariffa").textContent = voce ? "Modifica " + voce.etichetta : "Modifica tariffa";
    el("descrizione-tariffa").textContent = voce ? voce.descrizione + " · Per " + voce.unita : "Scegli una voce dall’elenco.";
    mostraEsito(esito, "");
    if (!voce) return;
    const sconto = voce.codice === "sconto_pacchetto";
    importo.min = sconto ? "" : "0";
    importo.max = sconto ? "0" : "";
    importo.value = (voce.prezzo_cent / 100).toFixed(2);
    el("istruzioni-importo").textContent = sconto ? "Indica lo sconto con segno meno." : "Puoi indicare fino a due decimali.";
    portaAlCampo(importo);
  }

  async function carica() {
    try {
      const voci = await richiesta("/api/admin/tariffe");
      lista.replaceChildren(...voci.map((voce) => {
        const riga = el("modello-tariffa").content.cloneNode(true);
        const pulsante = riga.querySelector("button");
        riga.querySelector("h3").textContent = voce.etichetta;
        riga.querySelector("p").textContent = voce.descrizione;
        riga.querySelector(".importo-voce").textContent = euro(voce.prezzo_cent) + " / " + voce.unita;
        pulsante.hidden = ["bambini", "gratuito"].includes(voce.codice);
        pulsante.addEventListener("click", () => {
          if (!salvataggio) imposta(voce, pulsante);
        });
        return riga;
      }));
      mostraEsito(el("stato-tariffe"), "");
    } catch (errore) {
      gestisciErrore(errore, el("stato-tariffe"));
    }
  }

  annulla.addEventListener("click", () => {
    const pulsante = ultimoPulsante;
    imposta();
    if (pulsante?.isConnected) portaAlCampo(pulsante);
    else portaAlCampo(el("titolo-editor-tariffa"));
  });
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (!voceScelta || salvataggio) return;
    const { codice, etichetta } = voceScelta;
    const prezzo = Math.round(importo.valueAsNumber * 100);
    salvataggio = true;
    invia.disabled = annulla.disabled = true;
    try {
      await scrivi("/tariffe/" + codice, "PATCH", { prezzo_cent: prezzo });
      await carica();
      imposta();
      mostraEsito(esito, "Importo aggiornato per " + etichetta + ".");
      portaAlCampo(el("titolo-editor-tariffa"));
    } catch (errore) {
      gestisciErrore(errore, esito);
    } finally {
      salvataggio = false;
      invia.disabled = annulla.disabled = false;
    }
  });
  return carica;
}
