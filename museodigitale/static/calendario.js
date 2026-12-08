const meseItaliano = new Intl.DateTimeFormat("it-IT", { month: "long", year: "numeric", timeZone: "UTC" });
const giornoItaliano = new Intl.DateTimeFormat("it-IT", { dateStyle: "full", timeZone: "UTC" });
const dataRoma = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Rome", dateStyle: "short" });

/** Disegna i mesi e abilita soltanto le date ricevute dal servizio prenotazioni. */
export function collegaCalendario(contenitore, seleziona) {
  const intestazione = contenitore.querySelector("#mese-prenota");
  const griglia = contenitore.querySelector("#giorni-prenota");
  const precedente = contenitore.querySelector('[data-mese="-1"]');
  const successivo = contenitore.querySelector('[data-mese="1"]');
  const oggi = dataRoma.format(new Date());
  let date = new Set();
  let scelta = "";
  let mese = oggi.slice(0, 7);
  let ultimoMese = mese;

  function mostraMese() {
    const primoGiorno = new Date(mese + "-01T00:00:00Z");
    const numeroGiorni = new Date(Date.UTC(primoGiorno.getUTCFullYear(), primoGiorno.getUTCMonth() + 1, 0)).getUTCDate();
    intestazione.textContent = meseItaliano.format(primoGiorno);
    precedente.disabled = mese <= oggi.slice(0, 7);
    successivo.disabled = mese >= ultimoMese;
    griglia.replaceChildren();
    for (let vuote = (primoGiorno.getUTCDay() + 6) % 7; vuote > 0; vuote--) {
      griglia.append(document.createElement("span"));
    }
    for (let giorno = 1; giorno <= numeroGiorni; giorno++) {
      const data = mese + "-" + String(giorno).padStart(2, "0");
      const pulsante = document.createElement("button");
      pulsante.type = "button";
      pulsante.className = "bordo giorno-calendario";
      pulsante.dataset.data = data;
      pulsante.textContent = giorno;
      pulsante.disabled = !date.has(data);
      pulsante.setAttribute("aria-label", giornoItaliano.format(new Date(data + "T00:00:00Z")));
      pulsante.setAttribute("aria-pressed", String(data === scelta));
      if (data === oggi) pulsante.setAttribute("aria-current", "date");
      griglia.append(pulsante);
    }
  }

  for (const pulsante of [precedente, successivo]) {
    pulsante.addEventListener("click", () => {
      const inizio = new Date(mese + "-01T00:00:00Z");
      inizio.setUTCMonth(inizio.getUTCMonth() + Number(pulsante.dataset.mese));
      mese = inizio.toISOString().slice(0, 7);
      mostraMese();
      if (pulsante.disabled) (griglia.querySelector("button:enabled") || intestazione).focus();
    });
  }
  griglia.addEventListener("click", (evento) => {
    const pulsante = evento.target.closest("button:enabled");
    if (!pulsante) return;
    scelta = pulsante.dataset.data;
    mostraMese();
    griglia.querySelector('[aria-pressed="true"]').focus({ preventScroll: true });
    seleziona(scelta);
  });
  return (disponibili, selezionata = "") => {
    date = new Set(disponibili);
    scelta = date.has(selezionata) ? selezionata : "";
    const primoMese = oggi.slice(0, 7);
    mese = scelta ? scelta.slice(0, 7) : primoMese;
    ultimoMese = disponibili.at(-1)?.slice(0, 7) || primoMese;
    mostraMese();
  };
}
