"""Collaudo Chromium facoltativo su un'istanza demo già avviata."""

import argparse
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

VIEWPORT = [(1536, 864), (1920, 1080), (1366, 768), (1280, 720), (768, 1024), (390, 844)]


def _screenshot(pagina, cartella, nome, *, pagina_intera=False):
    if cartella is not None:
        pagina.evaluate("document.fonts.ready")
        pagina.screenshot(path=cartella / f"{nome}.png", animations="disabled", scale="css", full_page=pagina_intera)


def _layout(pagina, selettori):
    """Controlla i bordi della pagina e dei controlli, in pixel CSS."""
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


def _crea_visita(pagina, titolo):
    pagina.get_by_role("button", name="Tipi di visita", exact=True).click()
    pagina.get_by_label("Titolo", exact=True).fill(titolo)
    pagina.get_by_label("Descrizione").fill("Visita fittizia creata durante il collaudo con Chromium.")
    pagina.get_by_label("Categoria").fill("Collaudo")
    pagina.get_by_label("Capienza predefinita").fill("5")
    pagina.get_by_role("button", name="Crea tipo di visita").click()
    expect(pagina.get_by_text("Tipo di visita creato.")).to_be_visible()


def _pianifica(pagina, titolo, giorno, cartella):
    pagina.get_by_role("button", name="Programmazione", exact=True).click()
    form = pagina.locator("#form-regola")
    form.get_by_label("Tipo di visita").select_option(label=titolo)
    form.get_by_label("Data iniziale").fill(giorno.isoformat())
    form.get_by_label("Fasce orarie (Roma)").fill("10:00, 14:30, 16:00")
    form.get_by_role("button", name="Programma e genera").click()
    expect(pagina.locator("#esito-regola")).to_contain_text("Sessioni create: 3")

    inizio = giorno + timedelta(days=7)
    fine = inizio + timedelta(days=14)
    form.get_by_label("Tipo di visita").select_option(label=titolo)
    form.get_by_label("Frequenza").select_option("settimanale")
    form.get_by_label("Data iniziale").fill(inizio.isoformat())
    form.get_by_label("Data finale").fill(fine.isoformat())
    giorno_breve = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"][inizio.weekday()]
    form.get_by_role("checkbox", name=giorno_breve).check()
    form.get_by_label("Fasce orarie (Roma)").fill("11:00, 15:00")
    _screenshot(pagina, cartella, "pianificazione", pagina_intera=True)
    form.get_by_role("button", name="Programma e genera").click()
    expect(pagina.locator("#esito-regola")).to_contain_text("Sessioni create: 6")
    nuova_regola = pagina.locator("#lista-programmazioni li").filter(has_text=titolo).first
    nuova_regola.get_by_role("button", name="Genera sessioni").click()
    expect(pagina.locator("#stato-programmazioni")).to_contain_text("Sessioni create: 0 · già presenti: 6")


def _catalogo(pagina, base, cartella):
    pagina.goto(base)
    expect(pagina.locator(".visita").first).to_be_visible()
    assert pagina.locator(".eroe-foto").evaluate("(immagine) => immagine.complete && immagine.naturalWidth > 0")
    _screenshot(pagina, cartella, "homepage")
    pagina.locator("#visite").scroll_into_view_if_needed()
    if cartella is not None:
        pagina.evaluate("document.querySelector('#visite').scrollIntoView()")
    _screenshot(pagina, cartella, "catalogo")
    expect(pagina.locator(".visita")).to_have_count(6)
    pagina.get_by_role("button", name="Mostra altre visite").click()
    expect(pagina.locator(".visita")).to_have_count(12)


def _prenota(pagina, titolo, giorno):
    pagina.get_by_role("searchbox", name="Titolo").fill(titolo)
    pagina.locator("#filtri-catalogo").get_by_role("button", name="Cerca", exact=True).click()
    visita = pagina.locator(".visita").filter(has_text=titolo)
    expect(visita).to_have_count(1)
    visita.get_by_role("button", name="Vedi date", exact=False).click()
    pagina.get_by_label("Giorno della visita").select_option(giorno.isoformat())
    expect(pagina.locator("#fasce .fascia")).to_have_count(3)
    pagina.get_by_role("radio", name="10:00 5 posti disponibili").check()
    pagina.get_by_label("Nome e cognome").fill("Ada Demo")
    pagina.locator("#email-prenota").fill("collaudo@example.com")
    pagina.get_by_label("Posti", exact=True).fill("2")
    pagina.get_by_role("button", name="Conferma prenotazione").click()
    expect(pagina.get_by_text("Prenotazione confermata.")).to_be_visible()
    expect(pagina.get_by_role("radio", name="10:00 3 posti disponibili")).to_be_visible()
    codice = pagina.locator("#codice-confermato").input_value()
    assert len(codice) == 22
    pagina.get_by_role("button", name="Copia codice").click()
    expect(pagina.get_by_text("Codice copiato.")).to_be_visible()
    assert pagina.evaluate("navigator.clipboard.readText()") == codice
    return codice


def _annulla(pagina, codice):
    pagina.locator("#codice-annulla").fill(codice)
    pagina.locator("#email-annulla").fill("collaudo@example.com")
    pagina.locator("#form-annulla").get_by_role("button", name="Annulla prenotazione").click()
    expect(pagina.get_by_text("Prenotazione annullata.")).to_be_visible()
    expect(pagina.get_by_role("radio", name="10:00 5 posti disponibili")).to_be_visible()


def _storico(pagina, titolo, giorno):
    filtri = pagina.locator("#filtri-sessioni")
    filtri.get_by_label("Tipo di visita").select_option(label=titolo)
    filtri.get_by_label("Data", exact=True).fill(giorno.isoformat())
    filtri.get_by_role("button", name="Filtra").click()
    expect(pagina.locator("#lista-sessioni li")).to_have_count(3)
    pagina.locator("#lista-sessioni li").first.get_by_role("button", name="Prenotazioni").click()
    expect(pagina.get_by_role("cell", name="collaudo@example.com")).to_be_visible()
    expect(pagina.get_by_role("cell", name="Annullata", exact=True)).to_be_visible()


def _viewports(browser, storage, base, titolo, giorno):
    """Ripete le verifiche di larghezza su pagine e moduli nei sei viewport."""
    for larghezza, altezza in VIEWPORT:
        contesto = browser.new_context(
            viewport={"width": larghezza, "height": altezza}, reduced_motion="reduce", locale="it-IT",
            device_scale_factor=1.25 if larghezza == 1536 else 1,
        )
        pagina = contesto.new_page()
        pagina.goto(base)
        pagina.get_by_role("searchbox", name="Titolo").fill(titolo)
        pagina.locator("#filtri-catalogo").get_by_role("button", name="Cerca", exact=True).click()
        pagina.locator(".visita").filter(has_text=titolo).get_by_role("button", name="Vedi date", exact=False).click()
        pagina.get_by_label("Giorno della visita").select_option(giorno.isoformat())
        pagina.get_by_role("radio", name="10:00 5 posti disponibili").check()
        _layout(pagina, [".barra", "#filtri-catalogo", "#form-prenota", "#form-annulla"])
        pagina.goto(base + "/admin/login")
        _layout(pagina, ["#form-login", "#password"])
        contesto.close()

        contesto = browser.new_context(viewport={"width": larghezza, "height": altezza}, storage_state=storage, locale="it-IT")
        pagina = contesto.new_page()
        pagina.goto(base + "/admin")
        _storico(pagina, titolo, giorno)
        _layout(pagina, ["#dashboard", "#form-sessione", "#tabella-prenotazioni"])
        pagina.get_by_role("button", name="Tipi di visita", exact=True).click()
        _layout(pagina, ["#form-esperienza"])
        pagina.get_by_role("button", name="Programmazione", exact=True).click()
        pagina.get_by_label("Frequenza").select_option("settimanale")
        _layout(pagina, [".nav-gestione", "#form-regola", "#campo-settimana"])
        contesto.close()
        print(f"Viewport CSS {larghezza}×{altezza}: controlli e assenza di overflow verificati.")


def collauda(base, utente, password, chromium, cartella):
    """Completa il flusso amministratore e visitatore usando contesti distinti."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium)
        opzioni = {"viewport": {"width": 1536, "height": 864}, "reduced_motion": "reduce", "locale": "it-IT"}
        admin = browser.new_page(**opzioni)
        pubblico = browser.new_page(**opzioni, permissions=["clipboard-read", "clipboard-write"])
        errori = []
        for pagina in (admin, pubblico):
            pagina.on("pageerror", lambda errore: errori.append(str(errore)))

        _accesso(admin, base, utente, password, cartella)
        posti_iniziali = admin.locator("#posti_prenotati").inner_text()
        _catalogo(pubblico, base, cartella)
        titolo = "Percorso di collaudo " + uuid4().hex[:8]
        giorno = datetime.now(ZoneInfo("Europe/Rome")).date() + timedelta(days=5)
        _crea_visita(admin, titolo)
        _pianifica(admin, titolo, giorno, cartella)
        codice = _prenota(pubblico, titolo, giorno)
        admin.reload()
        expect(admin.locator("#posti_prenotati")).not_to_have_text(posti_iniziali)
        expect(admin.locator("#posti_prenotati")).not_to_have_text("—")
        _annulla(pubblico, codice)
        admin.reload()
        expect(admin.locator("#posti_prenotati")).to_have_text(posti_iniziali)
        _storico(admin, titolo, giorno)
        _viewports(browser, admin.context.storage_state(), base, titolo, giorno)
        admin.get_by_role("button", name="Esci", exact=True).click()
        expect(admin).to_have_url(base + "/admin/login")
        assert not errori, errori
        browser.close()
        print("Flusso Chromium verificato: login, esperienza, orari, ricorrenza, prenotazione, annullamento e dashboard.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--chromium")
    parser.add_argument("--screenshot", type=Path)
    argomenti = parser.parse_args()
    password = os.environ.get("COLLAUDO_PASSWORD")
    if not password:
        parser.error("Imposta COLLAUDO_PASSWORD con la password dell'account di prova.")
    if argomenti.screenshot is not None:
        argomenti.screenshot.mkdir(parents=True, exist_ok=True)
    collauda(argomenti.url.rstrip("/"), argomenti.username, password, argomenti.chromium, argomenti.screenshot)


if __name__ == "__main__":
    main()
