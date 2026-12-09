import { mostraEsito, portaAlCampo, richiesta } from "./api.js";

const el = (id) => document.getElementById(id);

export function collegaUtenti(scrivi, gestisciErrore, idCorrente) {
  const form = el("form-utente");
  const campi = form.elements;
  const invia = form.querySelector('button[type="submit"]');
  const esito = el("esito-utente");
  let scelto;
  let utenti = [];
  let guide = [];

  function campiRuolo() {
    const guida = campi.ruolo.value === "guida";
    campi.guida_id.parentElement.hidden = !guida;
    campi.guida_id.disabled = !guida;
    campi.guida_id.required = guida;
    campi.nome_visualizzato.parentElement.hidden = guida;
    campi.nome_visualizzato.disabled = guida;
    campi.nome_visualizzato.required = !guida;
  }

  function imposta(utente) {
    scelto = utente;
    form.reset();
    const proprio = utente?.id === idCorrente();
    campi.username.disabled = Boolean(utente);
    campi.attivo.disabled = campi.ruolo.disabled = campi.password.disabled = proprio;
    campi.password.required = !utente;
    campi.guida_id.replaceChildren(new Option("Scegli una guida", ""), ...guide.filter((guida) =>
      guida.id === utente?.guida_id || (guida.attiva && !utenti.some((account) => account.guida_id === guida.id)),
    ).map((guida) => new Option(guida.nome, guida.id)));
    if (utente) {
      for (const nome of ["username", "nome_visualizzato", "ruolo", "attivo", "guida_id"]) {
        campi[nome].value = utente[nome] ?? "";
      }
    }
    campiRuolo();
    invia.textContent = utente ? "Salva utente" : "Crea utente";
    el("titolo-editor-utente").textContent = utente ? "Modifica utente" : "Nuovo utente";
    el("ripristina-utente").hidden = !utente;
    mostraEsito(esito, "");
    if (utente) portaAlCampo(utente.ruolo === "guida" ? campi.guida_id : campi.nome_visualizzato);
  }

  async function carica() {
    const stato = el("stato-utenti");
    try {
      [utenti, guide] = await Promise.all([richiesta("/api/admin/utenti"), richiesta("/api/admin/guide")]);
      imposta();
      el("lista-utenti").replaceChildren(...utenti.map((utente) => {
        const voce = document.createElement("li");
        const descrizione = document.createElement("div");
        const nome = document.createElement("h3");
        nome.textContent = utente.nome_visualizzato;
        const dettagli = document.createElement("p");
        const ruolo = [...campi.ruolo.options].find((opzione) => opzione.value === utente.ruolo);
        dettagli.textContent = [utente.username, ruolo.textContent, utente.attivo ? "Attivo" : "Disattivato",
          utente.guida && "Guida associata: " + utente.guida].filter(Boolean).join(" · ");
        const modifica = document.createElement("button");
        modifica.type = "button";
        modifica.className = "bordo";
        modifica.textContent = "Modifica";
        modifica.addEventListener("click", () => { if (!invia.disabled) imposta(utente); });
        descrizione.append(nome, dettagli);
        voce.append(descrizione, modifica);
        return voce;
      }));
      mostraEsito(stato, "");
    } catch (errore) {
      gestisciErrore(errore, stato);
    }
  }

  campi.ruolo.addEventListener("change", campiRuolo);
  el("ripristina-utente").addEventListener("click", () => imposta());
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (invia.disabled) return;
    invia.disabled = true;
    const dati = Object.fromEntries(new FormData(form));
    if ("attivo" in dati) dati.attivo = dati.attivo === "true";
    if ("guida_id" in dati) dati.guida_id = Number(dati.guida_id);
    if (!dati.password) delete dati.password;
    try {
      await scrivi(scelto ? "/utenti/" + scelto.id : "/utenti", scelto ? "PATCH" : "POST", dati);
      await carica();
      mostraEsito(esito, "Account salvato.");
    } catch (errore) {
      gestisciErrore(errore, esito);
    } finally {
      invia.disabled = false;
    }
  });
  return carica;
}
