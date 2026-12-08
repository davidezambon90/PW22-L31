"""Collaudo Chromium facoltativo su un’istanza demo già inizializzata."""

import argparse
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

VIEWPORT = [(1536, 864), (1920, 1080), (1366, 768), (1280, 720), (768, 1024), (390, 844)]


def _screenshot(pagina, cartella, nome, selettore=None, *, pagina_intera=False):
    if cartella is None:
        return
    pagina.evaluate("document.fonts.ready")
    if selettore:
        pagina.locator(selettore).evaluate("(elemento) => elemento.scrollIntoView()")
    pagina.screenshot(
        path=cartella / f"{nome}.png", animations="disabled", scale="css", full_page=pagina_intera,
    )


def _layout(pagina, selettori):
    """Controlla bordi della pagina e ingombro dei controlli in pixel CSS."""
    assert pagina.evaluate("document.documentElement.scrollWidth <= innerWidth"), pagina.url
    for selettore in selettori:
        elemento = pagina.locator(selettore).first
        expect(elemento).to_be_visible()
        riquadro = elemento.bounding_box()
        assert riquadro["x"] >= -1 and riquadro["x"] + riquadro["width"] <= pagina.viewport_size["width"] + 1, selettore


def _accesso(pagina, base, utente, password, cartella):
    pagina.goto(base + "/admin")
    expect(pagina).to_have_url(base + "/admin/login")
    expect(pagina.get_by_role("button", name="Accedi")).to_be_enabled()
    _screenshot(pagina, cartella, "login")
    pagina.get_by_label("Username").fill(utente)
    pagina.get_by_label("Password").fill("credenziale-fittizia-errata")
    pagina.get_by_role("button", name="Accedi").click()
    expect(pagina.get_by_text("Username o password errati.")).to_be_visible()
    pagina.get_by_label("Password").fill(password)
    pagina.get_by_role("button", name="Accedi").click()
    expect(pagina).to_have_url(base + "/admin")
    expect(pagina.locator("#visite_future")).not_to_have_text("—")


def _gestione(pagina, sigla, giorno, cartella):
    """Crea un’extra mostra, una guida e un percorso guidato dal gestionale."""
    pagina.get_by_role("button", name="Guide e mostre").click()
    guida = "Guida dimostrativa " + sigla
    mostra = "Atlanti di prova " + sigla
    titolo = "Esplorazioni guidate " + sigla
    pagina.get_by_label("Nome e cognome", exact=True).fill(guida)
    pagina.get_by_role("button", name="Crea guida").click()
    expect(pagina.get_by_text("Guida salvata.")).to_be_visible()
    pagina.get_by_label("Titolo mostra").fill(mostra)
    pagina.get_by_label("Descrizione mostra").fill("Mostra fittizia creata durante il collaudo.")
    pagina.get_by_label("Apertura").fill(giorno.isoformat())
    pagina.get_by_label("Chiusura").fill((giorno + timedelta(days=14)).isoformat())
    pagina.get_by_role("button", name="Crea mostra").click()
    expect(pagina.get_by_text("Mostra salvata.")).to_be_visible()

    pagina.get_by_role("button", name="Tipi di visita", exact=True).click()
    pagina.get_by_label("Titolo", exact=True).fill(titolo)
    pagina.get_by_label("Descrizione", exact=True).fill("Visita fittizia del progetto universitario.")
    pagina.get_by_label("Categoria").fill("Collaudo")
    pagina.get_by_role("button", name="Crea tipo di visita").click()
    expect(pagina.get_by_text("Tipo di visita creato.")).to_be_visible()
    pagina.get_by_role("button", name="Programmazione", exact=True).click()
    form = pagina.locator("#form-regola")
    form.get_by_label("Tipo di visita").select_option(label=titolo)
    form.get_by_label("Frequenza").select_option("settimanale")
    form.get_by_label("Data iniziale").fill(giorno.isoformat())
    form.get_by_label("Data finale").fill((giorno + timedelta(days=14)).isoformat())
    giorno_breve = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"][giorno.weekday()]
    form.get_by_role("checkbox", name=giorno_breve).check()
    form.get_by_label("Fasce orarie (Roma)").fill("10:00, 11:30")
    form.get_by_label("Durata delle sessioni (minuti)").fill("75")
    form.get_by_label("Guida della programmazione").select_option(label=guida)
    _screenshot(pagina, cartella, "pianificazione", pagina_intera=True)
    form.get_by_role("button", name="Programma e genera").click()
    expect(pagina.locator("#esito-regola")).to_contain_text("Sessioni create: 6")

    pagina.get_by_role("button", name="Sessioni", exact=True).click()
    form = pagina.locator("#form-sessione")
    for tipo, fascia in [("Collezione permanente", "09:30"), (mostra, "13:15")]:
        form.get_by_label("Tipo di visita").select_option(label=tipo)
        form.get_by_label("Data e ora (Roma)").fill(f"{giorno}T{fascia}")
        form.get_by_role("button", name="Crea sessione").click()
        expect(pagina.get_by_text("Sessione creata.")).to_be_visible()
    return mostra


def _apri_giorno(pagina, giorno):
    pagina.get_by_role("button", name="Cerca per giorno").click()
    ricerca = pagina.locator("#ricerca-giorno")
    ricerca.get_by_label("Giorno della visita").fill(giorno.isoformat())
    ricerca.get_by_role("button", name="Mostra gli orari").click()
    expect(pagina.locator("#elenco-giorno .visita").first).to_be_visible()


def _scegli_pacchetto(pagina, giorno, titolo_mostra):
    """Parte dal giorno e sceglie i due accessi usando i dati effettivi dell’API."""
    _apri_giorno(pagina, giorno)
    card = pagina.locator("#elenco-giorno .visita").filter(has_text="Collezione permanente")
    card.get_by_role("button", name="Prenota Collezione permanente").click()
    pagina.get_by_label("Formula di visita").select_option("autonomo_mostra")
    fascia = pagina.get_by_label("Fascia per la mostra")
    opzione = fascia.locator("option").filter(has_text=titolo_mostra)
    expect(opzione).to_have_count(1)
    fascia.select_option(opzione.get_attribute("value"))
    expect(pagina.get_by_label("Audioguide", exact=True)).to_be_visible()


def _prenota(pagina, cartella):
    pagina.get_by_label("Partecipanti").fill("3")
    pagina.get_by_label("Audioguide", exact=True).fill("2")
    pagina.get_by_label("Nome e cognome del referente").fill("Ada Demo Clin")
    pagina.locator("#email-prenota").fill("collaudo@example.com")
    pagina.get_by_role("button", name="Calcola riepilogo").click()
    expect(pagina.locator("#totale-preventivo")).to_contain_text("61,00")
    pagina.get_by_label("Partecipanti").fill("2")
    expect(pagina.get_by_role("button", name="Conferma prenotazione")).to_be_disabled()
    expect(pagina.get_by_label("Nome e cognome del referente")).to_have_value("Ada Demo Clin")
    pagina.get_by_label("Partecipanti").fill("3")
    pagina.get_by_role("button", name="Calcola riepilogo").click()
    expect(pagina.locator("#totale-preventivo")).to_contain_text("61,00")
    _screenshot(pagina, cartella, "prenotazione", "#prenotazione")
    pagina.get_by_role("button", name="Conferma prenotazione").click()
    expect(pagina.get_by_text("Prenotazione confermata. Il pagamento verrà effettuato direttamente alla biglietteria del museo il giorno della visita.")).to_be_visible()
    expect(pagina.locator("#dettaglio-conferma")).to_contain_text("61,00")
    codice = pagina.locator("#codice-confermato").input_value()
    assert len(codice) == 22
    pagina.get_by_role("button", name="Copia codice").click()
    expect(pagina.get_by_text("Codice copiato.")).to_be_visible()
    assert pagina.evaluate("navigator.clipboard.readText()") == codice
    return codice


def _registro(pagina, giorno, stato):
    nav = pagina.get_by_role("navigation", name="Sezioni amministrative")
    nav.get_by_role("button", name="Prenotazioni", exact=True).click()
    filtri = pagina.locator("#filtri-prenotazioni")
    filtri.get_by_label("Dal giorno", exact=True).fill(giorno.isoformat())
    filtri.get_by_label("Al giorno", exact=True).fill(giorno.isoformat())
    filtri.get_by_label("Formula", exact=True).select_option("autonomo_mostra")
    filtri.get_by_label("Stato", exact=True).select_option(stato)
    filtri.get_by_role("button", name="Filtra prenotazioni").click()
    record = pagina.locator("#lista-prenotazioni li").filter(has_text="collaudo@example.com")
    expect(record).to_contain_text("3 partecipanti · 2 audioguide")
    expect(record).to_contain_text("61,00")
    expect(record).to_contain_text(stato)
    pagina.get_by_label("Giorno di ritiro").fill(giorno.isoformat())
    pagina.get_by_role("button", name="Conta audioguide").click()
    expect(pagina.locator("#totale-audio-giorno")).to_contain_text("2" if stato == "attiva" else "0")


def _annulla(pagina, codice):
    pagina.locator("#codice-annulla").fill(codice)
    pagina.locator("#email-annulla").fill("collaudo@example.com")
    pagina.locator("#form-annulla").get_by_role("button", name="Annulla prenotazione").click()
    expect(pagina.get_by_text("Prenotazione annullata.")).to_be_visible()


def _viewports(browser, storage, base, giorno, mostra):
    """Verifica il modulo combinato, il login e le sezioni admin sui sei viewport."""
    for larghezza, altezza in VIEWPORT:
        opzioni = dict(viewport={"width": larghezza, "height": altezza}, locale="it-IT", reduced_motion="reduce")
        with browser.new_context(**opzioni, device_scale_factor=1.25 if larghezza == 1536 else 1) as contesto:
            pagina = contesto.new_page()
            pagina.goto(base)
            _scegli_pacchetto(pagina, giorno, mostra)
            expect(pagina.locator("#fascia-mostra option").filter(has_text=mostra)).to_contain_text("20 posti disponibili")
            _layout(pagina, [".barra", "#ricerca-giorno", "#form-prenota", "#fascia-mostra", "#form-annulla"])
            pagina.goto(base + "/admin/login")
            _layout(pagina, ["#form-login", "#password"])
        with browser.new_context(**opzioni, storage_state=storage) as contesto:
            pagina = contesto.new_page()
            pagina.goto(base + "/admin")
            _layout(pagina, ["#dashboard", "#form-sessione", "#filtri-sessioni"])
            pagina.get_by_role("button", name="Programmazione", exact=True).click()
            pagina.get_by_label("Frequenza").select_option("settimanale")
            _layout(pagina, [".nav-gestione", "#form-regola", "#campo-settimana"])
            _registro(pagina, giorno, "annullata")
            _layout(pagina, ["#filtri-prenotazioni", "#lista-prenotazioni", "#form-audio-giorno"])
        print(f"Viewport CSS {larghezza}×{altezza}: controlli e assenza di overflow verificati.")


def collauda(base, utente, password, chromium, cartella):
    """Esegue il percorso pubblico e quello amministrativo in contesti distinti."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium)
        opzioni = {"viewport": {"width": 1536, "height": 864}, "reduced_motion": "reduce", "locale": "it-IT"}
        admin = browser.new_page(**opzioni)
        pubblico = browser.new_page(**opzioni, permissions=["clipboard-read", "clipboard-write"])
        errori = []
        for pagina in (admin, pubblico):
            pagina.on("pageerror", lambda errore: errori.append(str(errore)))

        _accesso(admin, base, utente, password, cartella)
        totale_iniziale = admin.locator("#totale_previsto_cent").inner_text()
        oggi = datetime.now(ZoneInfo("Europe/Rome")).date()
        pubblico.goto(base)
        expect(pubblico.locator(".visita").first).to_be_visible()
        _screenshot(pubblico, cartella, "homepage")
        _apri_giorno(pubblico, oggi + timedelta(days=1))
        _screenshot(pubblico, cartella, "catalogo", "#visite")
        giorno = oggi + timedelta(days=55)
        mostra = _gestione(admin, uuid4().hex[:6], giorno, cartella)
        _scegli_pacchetto(pubblico, giorno, mostra)
        codice = _prenota(pubblico, cartella)

        admin.reload()
        expect(admin.locator("#totale_previsto_cent")).not_to_have_text(totale_iniziale)
        expect(admin.locator("#totale_previsto_cent")).not_to_have_text("—")
        _registro(admin, giorno, "attiva")
        _annulla(pubblico, codice)
        admin.reload()
        expect(admin.locator("#totale_previsto_cent")).to_have_text(totale_iniziale)
        _registro(admin, giorno, "annullata")
        _viewports(browser, admin.context.storage_state(), base, giorno, mostra)
        admin.get_by_role("button", name="Esci", exact=True).click()
        expect(admin).to_have_url(base + "/admin/login")
        assert not errori, errori
        browser.close()
        print("Chromium: pacchetto di gruppo, audioguide, importo in loco, annullamento e gestione verificati.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--chromium")
    parser.add_argument("--screenshot", type=Path)
    argomenti = parser.parse_args()
    password = os.environ.get("COLLAUDO_PASSWORD")
    if not password:
        parser.error("Imposta COLLAUDO_PASSWORD con la password dell’account di prova.")
    if argomenti.screenshot is not None:
        argomenti.screenshot.mkdir(parents=True, exist_ok=True)
    collauda(argomenti.url.rstrip("/"), argomenti.username, password, argomenti.chromium, argomenti.screenshot)


if __name__ == "__main__":
    main()
