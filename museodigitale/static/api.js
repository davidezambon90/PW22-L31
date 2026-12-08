/** Invia richieste alla API della stessa origine e restituisce il JSON. */
export async function richiesta(url, { metodo = "GET", dati, csrf } = {}) {
  const headers = { Accept: "application/json" };
  if (dati !== undefined) headers["Content-Type"] = "application/json";
  if (csrf) headers["X-CSRF-Token"] = csrf;

  const risposta = await fetch(url, {
    method: metodo,
    headers,
    body: dati === undefined ? undefined : JSON.stringify(dati),
  });
  let corpo;
  try {
    corpo = await risposta.json();
  } catch {
    const errore = new Error("Il server ha restituito una risposta non leggibile. Riprova tra poco.");
    errore.stato = risposta.status;
    throw errore;
  }
  if (!risposta.ok) {
    const errore = new Error(corpo?.errore?.messaggio || "La richiesta non è riuscita.");
    errore.stato = risposta.status;
    errore.codice = corpo?.errore?.codice;
    throw errore;
  }
  return corpo;
}

export const formatoData = new Intl.DateTimeFormat("it-IT", {
  timeZone: "Europe/Rome",
  dateStyle: "long",
  timeStyle: "short",
});

/** Aggiorna il messaggio letto dalle tecnologie assistive. */
export function mostraEsito(elemento, testo, errore = false) {
  elemento.textContent = testo;
  elemento.hidden = !testo;
  elemento.classList.toggle("errore", errore);
}

/** Formatta senza ricalcolare gli importi già forniti dal backend. */
const valuta = new Intl.NumberFormat("it-IT", { style: "currency", currency: "EUR" });
export function euro(centesimi) {
  return centesimi === null ? "—" : valuta.format(centesimi / 100);
}


/** Porta il campo modificabile in vista, rispettando la barra sticky del gestionale. */
export function portaAlCampo(campo) {
  campo.focus({ preventScroll: true });
  campo.scrollIntoView({ block: "nearest", behavior: "instant" });
}
