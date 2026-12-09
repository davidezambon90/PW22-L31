import { mostraEsito, portaAlCampo, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);
const verifica = el("form-verifica-feedback");
const questionario = el("form-invia-feedback");
const dataVisita = new Intl.DateTimeFormat("it-IT", { dateStyle: "long", timeZone: "Europe/Rome" });
let credenziali;

/** Gestisce l'invio senza lasciare le credenziali negli URL o nella pagina di riepilogo. */
function collegaInvio(form, esito, azione) {
  const pulsante = form.querySelector('button[type="submit"]');
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (pulsante.disabled) return;
    pulsante.disabled = true;
    mostraEsito(esito, "");
    try {
      await azione(Object.fromEntries(new FormData(form)));
    } catch (errore) {
      mostraEsito(esito, errore.stato ? errore.message : "Impossibile completare la richiesta. Riprova.", true);
    } finally {
      pulsante.disabled = false;
    }
  });
}

collegaInvio(verifica, el("esito-verifica-feedback"), async (dati) => {
  const visita = await richiesta("/api/feedback/verifica", { metodo: "POST", dati });
  credenziali = dati;
  el("feedback-esperienze").textContent = visita.esperienze.join(" + ");
  el("feedback-visita").textContent = visita.formula + " · " + dataVisita.format(new Date(visita.data_visita));
  verifica.reset();
  el("accesso-feedback").hidden = true;
  el("compilazione-feedback").hidden = false;
  portaAlCampo(el("titolo-compilazione-feedback"));
});

questionario.addEventListener("change", (evento) => {
  if (evento.target.type !== "radio") return;
  const completate = questionario.querySelectorAll("input:checked").length;
  const totale = questionario.querySelectorAll(".domanda-feedback").length;
  el("avanzamento-feedback").textContent = completate + " di " + totale + " domande completate";
});

collegaInvio(questionario, el("esito-invia-feedback"), async (risposte) => {
  const { note, ...punteggi } = risposte;
  for (const campo of Object.keys(punteggi)) punteggi[campo] = Number(punteggi[campo]);
  await richiesta("/api/feedback", { metodo: "POST", dati: { ...credenziali, ...punteggi, note } });
  credenziali = undefined;
  questionario.reset();
  el("compilazione-feedback").hidden = true;
  el("conferma-feedback").hidden = false;
  portaAlCampo(el("titolo-conferma-feedback"));
});
