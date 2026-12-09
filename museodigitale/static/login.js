import { mostraEsito, richiesta } from "./api.js";

const form = document.querySelector("#form-login");
const stato = document.querySelector("#stato-login");
const invia = form.querySelector("button");

/** Il token del modulo va richiesto anche prima dell'accesso. */
async function preparaAccesso() {
  let sessione;
  try {
    sessione = await richiesta("/api/admin/sessione");
    invia.disabled = false;
  } catch {
    mostraEsito(stato, "Impossibile inizializzare l’accesso. Ricarica la pagina.", true);
    return;
  }
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (invia.disabled) return;
    invia.disabled = true;
    mostraEsito(stato, "");
    const dati = Object.fromEntries(new FormData(form));
    try {
      const accesso = await richiesta("/api/admin/login", { metodo: "POST", dati, csrf: sessione.csrf });
      window.location.assign(accesso.destinazione);
    } catch (errore) {
      mostraEsito(stato, errore.stato ? errore.message : "Impossibile completare l’accesso.", true);
      form.elements.password.select();
      invia.disabled = false;
    }
  });
}

preparaAccesso();
