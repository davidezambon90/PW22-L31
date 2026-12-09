"""Collaudo Chromium facoltativo su un’istanza demo già inizializzata."""

import argparse
import os
import re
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
    pagina.mouse.move(0, 0)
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
    pagina.get_by_role("button", name="Guide", exact=True).click()
    expect(pagina.locator("#lista-guide li").first).to_be_visible()
    _screenshot(pagina, cartella, "guide")
    guida = "Guida dimostrativa " + sigla
    mostra = "Atlanti di prova " + sigla
    titolo = "Esplorazioni guidate " + sigla
    pagina.get_by_label("Nome e cognome", exact=True).fill(guida)
    pagina.get_by_role("button", name="Crea guida").click()
    expect(pagina.get_by_text("Guida salvata.")).to_be_visible()
    pagina.get_by_role("button", name="Mostre temporanee", exact=True).click()
    expect(pagina.locator("#lista-mostre li").first).to_be_visible()
    _screenshot(pagina, cartella, "mostre-admin")
    pagina.get_by_label("Titolo mostra").fill(mostra)
    pagina.get_by_label("Descrizione mostra").fill("Mostra fittizia creata durante il collaudo.")
    pagina.locator("#form-mostra").get_by_label("Apertura").fill(giorno.isoformat())
    pagina.locator("#form-mostra").get_by_label("Chiusura").fill((giorno + timedelta(days=14)).isoformat())
    pagina.get_by_role("button", name="Crea mostra").click()
    expect(pagina.get_by_text("Mostra salvata.")).to_be_visible()

    pagina.get_by_role("button", name="Esperienze", exact=True).click()
    expect(pagina.locator("#lista-esperienze li").first).to_be_visible()
    _screenshot(pagina, cartella, "esperienze-admin")
    pagina.get_by_label("Titolo", exact=True).fill(titolo)
    pagina.get_by_label("Descrizione", exact=True).fill("Visita fittizia del progetto universitario.")
    pagina.locator("#form-esperienza").get_by_label("Categoria", exact=True).fill("Collaudo")
    pagina.get_by_role("button", name="Crea tipo di visita").click()
    expect(pagina.get_by_text("Tipo di visita creato.")).to_be_visible()
    pagina.get_by_role("button", name="Programmazione", exact=True).click()
    form = pagina.locator("#form-regola")
    form.get_by_label("Tipo di visita").select_option(label=titolo)
    form.get_by_label("Frequenza").select_option("settimanale")
    form.get_by_label("Data iniziale").fill(giorno.isoformat())
    form.get_by_label("Data finale").fill((giorno + timedelta(days=14)).isoformat())
    settimana = ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"]
    form.get_by_role("checkbox", name=settimana[giorno.weekday()]).check()
    form.get_by_label("Fasce orarie (Roma)").fill("10:00, 11:30")
    form.get_by_label("Durata delle sessioni (minuti)").fill("75")
    form.get_by_label("Guida della programmazione").select_option(label=guida)
    form.get_by_label("Frequenza").select_option("mensile")
    form.get_by_label("Ripeti ogni mese il giorno").select_option(str(giorno.day))
    form.get_by_role("button", name="Mostra anteprima").click()
    expect(pagina.locator("#frase-anteprima")).to_contain_text("di ogni mese")
    expect(pagina.locator("#date-anteprima li")).to_have_count(2)
    _screenshot(pagina, cartella, "pianificazione", pagina_intera=True)
    form.get_by_label("Frequenza").select_option("settimanale")
    expect(form.get_by_role("button", name="Programma e genera")).to_be_disabled()
    form.get_by_role("button", name="Mostra anteprima").click()
    expect(pagina.locator("#date-anteprima li")).to_have_count(6)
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


def _calendario(pagina, giorno, cartella):
    """Verifica il giorno preselezionato e la navigazione da tastiera tra i mesi."""
    calendario = pagina.locator("#calendario-prenota")
    selezionato = calendario.locator(f'[data-data="{giorno.isoformat()}"]')
    expect(selezionato).to_have_attribute("aria-pressed", "true")
    expect(pagina.locator("#fasce input:checked")).to_have_count(1)
    chiuso = giorno - timedelta(days=giorno.weekday())
    if chiuso.month == giorno.month:
        expect(calendario.locator(f'[data-data="{chiuso.isoformat()}"]')).to_be_disabled()
    expect(calendario.locator(".giorno-calendario:disabled").first).to_be_disabled()
    prima = pagina.locator("#mese-prenota").inner_text()
    calendario.get_by_role("button", name="Mese precedente").press("Enter")
    expect(pagina.locator("#mese-prenota")).not_to_have_text(prima)
    calendario.get_by_role("button", name="Mese successivo").press("Enter")
    expect(selezionato).to_have_attribute("aria-pressed", "true")
    selezionato.press("Enter")
    expect(pagina.locator("#fasce input:checked")).to_have_count(1)
    _screenshot(pagina, cartella, "calendario-prenotazione", "#calendario-prenota")


def _sticky(pagina, cartella=None):
    """Misura il riepilogo durante lo scroll naturale, sotto la testata."""
    riepilogo = pagina.locator("#preventivo")
    if pagina.viewport_size["width"] <= 850:
        expect(riepilogo).to_have_css("position", "static")
        return
    expect(riepilogo).to_have_css("position", "sticky")
    pagina.locator("#biglietti-prenota").evaluate("(el) => el.scrollIntoView({block: 'start'})")
    pagina.evaluate("scrollBy(0, -180)")
    y_prima = pagina.evaluate("scrollY")
    y_riepilogo = riepilogo.bounding_box()["y"]
    pagina.evaluate("scrollBy(0, 100)")
    assert pagina.evaluate("scrollY") > y_prima
    assert abs(riepilogo.bounding_box()["y"] - y_riepilogo) <= 1
    assert y_riepilogo >= pagina.locator(".testata").bounding_box()["height"]
    _screenshot(pagina, cartella, "riepilogo-sticky")


def _scegli_pacchetto(pagina, giorno, titolo_mostra):
    """Parte dal giorno e sceglie i due accessi usando i dati effettivi dell’API."""
    _apri_giorno(pagina, giorno)
    card = pagina.locator("#elenco-giorno .visita").filter(has_text="Collezione permanente")
    card.get_by_role("button", name="Prenota Collezione permanente").click()
    pagina.get_by_label("Formula di visita").select_option("autonomo_mostra")
    fascia = pagina.get_by_label("Secondo accesso · mostra")
    opzione = fascia.locator("option").filter(has_text=titolo_mostra)
    expect(opzione).to_have_count(1)
    fascia.select_option(opzione.get_attribute("value"))
    expect(pagina.locator("#audioguide")).to_be_visible()


def _combinazioni(pagina, giorno, titolo_mostra, cartella):
    """Una stessa fascia della mostra rimane selezionata cambiando il tipo di primo accesso."""
    _apri_giorno(pagina, giorno)
    card = pagina.locator("#elenco-giorno .visita-mostra").filter(has=pagina.get_by_role("heading", name=titolo_mostra))
    card.get_by_role("button", name=re.compile("Prenota")).click()
    formule = pagina.get_by_label("Formula di visita")
    expect(formule.locator("option")).to_have_count(5)
    expect(formule).to_have_value("solo_mostra")
    for formula in ("autonomo_mostra", "guidato_mostra"):
        formule.select_option(formula)
        if formula == "guidato_mostra":
            esperienza = pagina.locator("#esperienza-prenota")
            opzione = esperienza.get_by_role("option", name=re.compile("Esplorazioni guidate"))
            expect(opzione).to_have_count(1)
            esperienza.select_option(opzione.get_attribute("value"))
        expect(pagina.locator("#mostra-abbinata-iniziale")).to_contain_text(titolo_mostra)
        expect(pagina.locator("#scelta-sessione")).to_be_visible()
        pagina.locator('#fasce input:enabled').first.check()
        expect(pagina.locator("#fascia-mostra")).to_be_enabled()
        secondo = pagina.locator("#fascia-mostra option:checked")
        expect(secondo).to_contain_text(titolo_mostra)
    pagina.locator("#qty-intero").fill("0")
    famiglia = pagina.get_by_role("button", name="Aumenta Famiglia 2+2", exact=True)
    famiglia.press("Enter")
    famiglia.click()
    expect(famiglia).to_be_disabled()
    expect(pagina.locator("#visita-preventivo")).to_contain_text("8 partecipanti")
    expect(pagina.locator("#righe-preventivo")).to_contain_text("Famiglia 2+2")
    expect(pagina.locator("#totale-preventivo")).to_contain_text("118,00")
    expect(pagina.locator("#righe-preventivo")).to_contain_text("1 × 6,00")
    expect(pagina.locator("#righe-preventivo")).not_to_contain_text("Sconto")
    _sticky(pagina, cartella)
    if cartella is not None:
        pagina.locator("#prenotazione").screenshot(path=cartella / "combinata-guidata.png", scale="css")
        pagina.locator("#preventivo").screenshot(path=cartella / "due-famiglie.png", scale="css")
    formule.select_option("museo_guidato")
    expect(pagina.locator("#totale-preventivo")).to_contain_text("62,00")
    formule.select_option("guidato_mostra")
    expect(pagina.locator("#totale-preventivo")).to_contain_text("118,00")
    pagina.locator("#qty-intero").fill("1")
    pagina.locator("#qty-famiglia").fill("0")
    _apri_giorno(pagina, giorno)
    visita = pagina.locator("#elenco-giorno .visita-guidata").filter(has_text="Esplorazioni guidate").first
    visita.get_by_role("button", name=re.compile("Prenota")).click()
    expect(formule).to_have_value("museo_guidato")
    formule.select_option("guidato_mostra")
    expect(pagina.locator("#fasce input:checked")).to_have_count(1)
    fascia = pagina.locator("#fascia-mostra")
    mostra = fascia.locator("option").filter(has_text=titolo_mostra)
    expect(mostra).to_have_count(1)
    fascia.select_option(mostra.get_attribute("value"))
    expect(pagina.locator("#totale-preventivo")).to_contain_text("25,00")



def _modifica_tariffa(pagina, nome, valore, atteso, cartella=None):
    pagina.get_by_role("button", name="Tariffe", exact=True).click()
    riga = pagina.locator("#lista-tariffe li").filter(has=pagina.get_by_role("heading", name=nome, exact=True))
    riga.get_by_role("button", name="Modifica", exact=True).click()
    importo = pagina.get_by_label("Importo in euro")
    expect(importo).to_be_focused()
    importo.fill(valore)
    if cartella is not None:
        _screenshot(pagina, cartella, "tariffe-admin", "#vista-tariffe")
    pagina.get_by_role("button", name="Salva importo").click()
    expect(pagina.locator("#esito-tariffa")).to_contain_text("Importo aggiornato")
    expect(riga).to_contain_text(atteso)


def _preventivo_obsoleto(pagina):
    """Una risposta trattenuta arriva dopo quella del gruppo aggiornato."""
    trattenute = []

    def intercetta(route):
        if route.request.post_data_json["quantita_tariffe"]["gratuito"] == 2:
            trattenute.append((route, route.fetch()))
        else:
            route.continue_()

    url = "**/api/preventivo"
    pagina.route(url, intercetta)
    try:
        with pagina.expect_request(lambda richiesta: "/api/preventivo" in richiesta.url):
            pagina.locator("#qty-gratuito").fill("2")
        expect(pagina.locator("#stato-preventivo")).to_have_text("Aggiornamento…")
        expect(pagina.locator("#totale-preventivo")).to_contain_text("81,00")
        expect(pagina.locator("#conferma-prenota")).to_be_disabled()
        pagina.locator("#qty-gratuito").fill("3")
        expect(pagina.locator("#totale-preventivo")).to_contain_text("95,00")
        route, risposta = trattenute.pop()
        with pagina.expect_response(lambda r: "/api/preventivo" in r.url):
            route.fulfill(response=risposta)
        pagina.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        expect(pagina.locator("#totale-preventivo")).to_contain_text("95,00")
    finally:
        pagina.unroute(url, intercetta)
    pagina.locator("#qty-gratuito").fill("1")
    expect(pagina.locator("#totale-preventivo")).to_contain_text("81,00")



def _conferma_in_attesa(pagina):
    """Trattiene la conferma e verifica lo sblocco dopo una risposta HTTP non JSON."""
    trattenute = []
    url = "**/api/prenotazioni"
    pagina.route(url, lambda route: trattenute.append(route))
    conferma = pagina.get_by_role("button", name="Conferma prenotazione")
    scelte = pagina.locator(".scelte-prenota")
    try:
        with pagina.expect_request(lambda richiesta: richiesta.url.endswith("/api/prenotazioni")) as richiesta:
            conferma.click()
        dati = richiesta.value.post_data_json
        assert type(dati["totale_cent"]) is int and dati["riferimento_preventivo"]
        assert scelte.evaluate("(elemento) => elemento.inert")
        expect(conferma).to_be_disabled()
        for selettore in ("#formula", "#fasce input:checked", "#qty-famiglia"):
            assert pagina.locator(selettore).count() == 1
            assert not pagina.locator(selettore).evaluate(
                "(elemento) => { elemento.focus(); return document.activeElement === elemento; }"
            )
        expect(pagina.locator("#formula")).to_have_value("autonomo_mostra")
        expect(pagina.locator("#qty-famiglia")).to_have_value("1")
        expect(pagina.locator("#totale-preventivo")).to_contain_text("81,00")
        trattenute.pop().fulfill(status=502, content_type="text/html", body="<h1>Proxy</h1>")
        expect(pagina.locator("#stato-prenota")).to_contain_text("risposta non leggibile")
        expect(conferma).to_be_enabled()
        assert not scelte.evaluate("(elemento) => elemento.inert")
    finally:
        pagina.unroute(url)

    pagina.route("**/api/prova-http", lambda route: route.fulfill(status=503, content_type="text/plain", body="Errore"))
    assert pagina.evaluate("""async () => {
        const { richiesta } = await import("/static/api.js");
        try { await richiesta("/api/prova-http"); }
        catch (errore) { return errore.stato; }
    }""") == 503


def _prenota(pagina, admin, cartella):
    expect(pagina.get_by_role("button", name="Diminuisci Junior", exact=True)).to_be_disabled()
    pagina.get_by_role("button", name="Aumenta Bambini", exact=True).press("Enter")
    accompagnamento = pagina.get_by_label(re.compile("Confermo che un adulto"))
    expect(accompagnamento).to_be_visible()
    expect(pagina.locator("#stato-prenota")).to_contain_text("Conferma la presenza di un adulto")
    accompagnamento.check()
    expect(pagina.locator("#totale-preventivo")).to_contain_text("26,00")
    pagina.get_by_role("button", name="Diminuisci Bambini", exact=True).click()
    pagina.locator("#qty-intero").fill("0")
    pagina.get_by_role("button", name="Aumenta Famiglia 2+2", exact=True).press("Enter")
    pagina.locator("#qty-studente").fill("1")
    pagina.locator("#qty-gratuito").fill("1")
    pagina.locator("#audioguide").fill("2")
    nome = pagina.locator("#referente-prenota").get_by_label("Nome e cognome", exact=True)
    nome.fill("Ada Demo Clin")
    pagina.locator("#email-prenota").fill("collaudo@example.com")
    expect(pagina.locator("#totale-preventivo")).to_contain_text("81,00")
    expect(pagina.locator("#righe-preventivo")).to_contain_text("Famiglia 2+2")
    expect(pagina.locator("#righe-preventivo")).to_contain_text("Ingresso gratuito")
    expect(pagina.locator("#righe-preventivo")).to_contain_text("Supplemento mostra abbinata")
    pagina.locator("#qty-intero").fill("10")
    expect(pagina.get_by_role("button", name="Conferma prenotazione")).to_be_disabled()
    expect(pagina.locator("#stato-prenota")).to_contain_text("da 1 a 10 partecipanti")
    expect(nome).to_have_value("Ada Demo Clin")
    pagina.locator("#qty-intero").fill("0")
    expect(pagina.locator("#totale-preventivo")).to_contain_text("81,00")
    _preventivo_obsoleto(pagina)
    _conferma_in_attesa(pagina)
    _modifica_tariffa(admin, "Studente", "9", "9,00", cartella)
    try:
        conferma = pagina.get_by_role("button", name="Conferma prenotazione")
        conferma.click()
        expect(pagina.locator("#stato-prenota")).to_contain_text("conferma di nuovo")
        expect(pagina.locator("#totale-preventivo")).to_contain_text("83,00")
        expect(pagina.locator("#conferma")).to_be_hidden()
        if cartella is not None:
            pagina.locator("#preventivo").screenshot(path=cartella / "riepilogo-tariffe.png", scale="css")
        conferma.click()
        expect(pagina.locator("#messaggio-conferma")).to_contain_text("Prenotazione confermata")
        expect(pagina.locator("#dettaglio-conferma")).to_contain_text("83,00")
        expect(pagina.locator("#codice-confermato")).to_be_focused()
        assert not pagina.locator(".scelte-prenota").evaluate("(elemento) => elemento.inert")
    finally:
        _modifica_tariffa(admin, "Studente", "7", "7,00")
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
    expect(record).to_contain_text("6 partecipanti · 2 audioguide")
    expect(record).to_contain_text("83,00")
    expect(record).to_contain_text(stato)
    record.get_by_text("Dettaglio tariffe", exact=True).click()
    expect(record.get_by_text("Famiglia 2+2", exact=False)).to_be_visible()
    ricerca = filtri.get_by_label("Nome o email del referente")
    ricerca.fill("ASSENTE")
    expect(pagina.locator("#stato-elenco-prenotazioni")).to_contain_text("Nessuna prenotazione")
    ricerca.fill("COLLAUDO@EXAMPLE")
    expect(record).to_be_visible()
    filtri.get_by_role("button", name="Azzera ricerca").click()
    expect(ricerca).to_have_value("")
    pagina.get_by_label("Giorno di ritiro").fill(giorno.isoformat())
    pagina.get_by_role("button", name="Conta audioguide").click()
    expect(pagina.locator("#totale-audio-giorno")).to_contain_text("2" if stato == "attiva" else "0")


def _annulla(pagina, codice):
    pagina.locator("#codice-annulla").fill(codice)
    pagina.locator("#email-annulla").fill("collaudo@example.com")
    pagina.locator("#form-annulla").get_by_role("button", name="Annulla prenotazione").click()
    expect(pagina.get_by_text("Prenotazione annullata.")).to_be_visible()


def _carosello(pagina, cartella=None, attese=14):
    """Verifica pagine, frecce e tastiera sul catalogo completo."""
    pagina.get_by_role("tab", name="Visita libera").click()
    expect(pagina.locator("#elenco-catalogo .visita-autonoma")).to_be_visible()
    expect(pagina.locator("#catalogo-avanti")).to_be_hidden()
    _screenshot(pagina, cartella, "visita-libera", "#visite")
    pagina.get_by_role("tab", name="Visita libera").press("ArrowRight")
    expect(pagina.get_by_role("tab", name="Visite guidate")).to_be_focused()
    elenco = pagina.locator("#elenco-catalogo")
    expect(elenco.locator(".visita")).to_have_count(attese)
    expect(pagina.locator("#controlli-catalogo")).to_be_visible()
    _layout(pagina, ["#catalogo-indietro", "#elenco-catalogo", "#catalogo-avanti"])
    fascia = elenco.bounding_box()
    for freccia in ("#catalogo-indietro", "#catalogo-avanti"):
        riquadro = pagina.locator(freccia).bounding_box()
        assert abs(riquadro["y"] + riquadro["height"] / 2 - fascia["y"] - fascia["height"] / 2) <= 1
        if freccia == "#catalogo-indietro":
            assert riquadro["x"] + riquadro["width"] <= fascia["x"]
        else:
            assert riquadro["x"] >= fascia["x"] + fascia["width"]
    assert pagina.locator("#controlli-catalogo").bounding_box()["y"] >= fascia["y"] + fascia["height"]
    if pagina.viewport_size["width"] >= 1000:
        assert elenco.evaluate("(elenco) => getComputedStyle(elenco).gridTemplateRows.split(' ').length") == 2
    pagina.get_by_role("button", name="Pagina successiva · Visite guidate").click()
    expect(pagina.get_by_role("button", name="Pagina 2 · Visite guidate", exact=True)).to_have_attribute("aria-current", "true")
    pagina.get_by_role("button", name="Pagina precedente · Visite guidate").click()
    expect(pagina.get_by_role("button", name="Pagina 1 · Visite guidate", exact=True)).to_have_attribute("aria-current", "true")
    ultimo = pagina.locator("#controlli-catalogo button").last
    ultimo.click()
    expect(ultimo).to_have_attribute("aria-current", "true")
    elenco.press("Home")
    expect(pagina.get_by_role("button", name="Pagina 1 · Visite guidate", exact=True)).to_have_attribute("aria-current", "true")
    elenco.evaluate("(elenco) => elenco.blur()")
    _screenshot(pagina, cartella, "esperienze", "#visite")


def _filtro_catalogo(pagina):
    """Verifica che una ricerca con una sola card nasconda comandi e ancore superflui."""
    pagina.get_by_role("tab", name="Visite guidate").click()
    visite = pagina.locator("#elenco-catalogo .visita")
    titolo = visite.first.locator("h3").text_content()
    filtri = pagina.locator("#filtri-catalogo")
    filtri.get_by_label("Titolo").fill(titolo)
    filtri.get_by_role("button", name="Cerca", exact=True).click()
    expect(visite).to_have_count(1)
    expect(pagina.locator("#catalogo-avanti")).to_be_hidden()
    expect(pagina.locator("#controlli-catalogo")).to_be_hidden()
    filtri.get_by_role("button", name="Azzera").click()
    expect(pagina.locator("#catalogo-avanti")).to_be_visible()


def _mostre_pubbliche(pagina, cartella=None):
    """Verifica l’ancora, i contenuti essenziali della mostra e la sua identità visiva."""
    pagina.get_by_role("link", name="Mostre temporanee", exact=True).click()
    assert pagina.url.endswith("#catalogo-mostra")
    principale = pagina.locator("#mostra-principale .visita-mostra")
    expect(principale).to_have_count(1)
    expect(principale.locator(".categoria-visita")).to_contain_text("In corso")
    expect(principale.locator("img")).to_have_count(1)
    scheda = pagina.locator("#elenco-catalogo .visita-mostra").first
    expect(scheda.locator(".categoria-visita")).to_contain_text("Prossimamente")
    expect(scheda.locator("img")).to_have_count(0)
    expect(scheda.locator('[data-icona="mostra"]')).to_be_visible()
    expect(scheda.locator(".descrizione")).not_to_be_empty()
    expect(scheda.locator(".periodo-mostra")).not_to_be_empty()
    expect(scheda.locator(".prossima-visita")).to_contain_text("Prossima disponibilità")
    expect(scheda).not_to_contain_text(re.compile(r"€|tariffa intera|a persona"))
    expect(scheda.locator(".scegli")).to_have_text("Scopri gli orari")
    colore_mostra = scheda.evaluate("(el) => getComputedStyle(el).backgroundColor")
    assert colore_mostra != "rgba(0, 0, 0, 0)"
    _screenshot(pagina, cartella, "mostre-temporanee", "#visite")
    archivio = pagina.locator("#mostre-archivio")
    pagina.get_by_role("link", name="Archivio mostre", exact=True).click()
    assert pagina.url.endswith("#mostre-archivio")
    archiviata = archivio.locator(".visita").first
    expect(archiviata.locator(".periodo-mostra")).to_be_visible()
    expect(archiviata.locator(".descrizione")).not_to_be_empty()
    expect(archiviata.locator(".scegli")).to_have_count(0)
    _screenshot(pagina, cartella, "archivio-mostre", "#mostre-archivio")
    archivio.locator("summary").click()


def _mostra_principale_da_filtri(pagina):
    """Con una sola mostra prossima il catalogo la mette in evidenza."""
    titolo = pagina.locator("#elenco-catalogo h3").first.text_content()
    filtri = pagina.locator("#filtri-catalogo")
    filtri.get_by_label("Titolo").fill(titolo)
    filtri.get_by_role("button", name="Cerca", exact=True).click()
    principale = pagina.locator("#mostra-principale")
    expect(principale.locator("h3")).to_have_text(titolo)
    expect(principale.locator("img")).to_have_count(0)
    expect(pagina.locator("#elenco-catalogo")).to_be_hidden()
    filtri.get_by_role("button", name="Azzera").click()
    expect(principale.locator(".categoria-visita")).to_contain_text("In corso")


def _testata_pubblica(pagina):
    """Esercita direzione di scroll, focus e menu mobile senza animazioni."""
    testata = pagina.locator(".testata")
    nascosta = re.compile("testata-nascosta")
    compatta = re.compile("testata-compatta")
    expect(testata).to_be_in_viewport()
    pagina.evaluate("scrollTo(0, 350)")
    expect(testata).to_have_class(nascosta)
    pagina.evaluate("scrollTo(0, 347)")
    expect(testata).to_have_class(nascosta)
    pagina.evaluate("scrollTo(0, 260)")
    expect(testata).not_to_have_class(nascosta)
    expect(testata).to_have_class(compatta)

    comando = pagina.get_by_role("button", name="Menu", exact=True)
    if comando.is_visible():
        comando.click()
        expect(comando).to_have_attribute("aria-expanded", "true")
        expect(testata.get_by_role("link", name="Organizza la visita")).to_be_visible()
        pagina.evaluate("scrollTo(0, 480)")
        expect(testata).to_be_in_viewport()
        comando.press("Escape")
        expect(comando).to_have_attribute("aria-expanded", "false")
        expect(comando).to_be_focused()
        comando.blur()
    else:
        biglietti = testata.get_by_role("link", name="Organizza la visita")
        biglietti.focus()
        pagina.evaluate("scrollTo(0, 480)")
        expect(testata).to_be_in_viewport()
        biglietti.blur()
    pagina.evaluate("scrollTo(0, 0)")
    expect(testata).not_to_have_class(compatta)
    expect(testata.locator("#nav-pubblica a")).to_have_count(4)
    expect(testata.locator('#nav-pubblica a[href="/feedback"]')).to_have_text("La tua opinione")
    prenota = testata.get_by_role("link", name="Prenota", exact=True)
    accesso = testata.get_by_role("link", name="Area riservata", exact=True)
    expect(accesso).to_have_attribute("href", "/admin/login")
    expect(accesso).to_have_text("")
    barra, azione, admin = [
        elemento.bounding_box() for elemento in (testata.locator(".barra"), prenota, accesso)
    ]
    assert azione["x"] + azione["width"] <= admin["x"]
    assert abs(admin["x"] + admin["width"] - barra["x"] - barra["width"]) <= 1
    assert abs(admin["y"] - azione["y"]) <= 1
    prenota.click()
    expect(pagina.locator("#ricerca-giorno")).to_be_visible()
    _collegamento_pubblico(pagina, "Visite e mostre")
    expect(pagina.locator("#ricerca-giorno")).to_be_hidden()


def _collegamento_pubblico(pagina, nome):
    pagina.evaluate("scrollTo(0, 0)")
    menu = pagina.get_by_role("button", name="Menu", exact=True)
    if menu.is_visible():
        menu.click()
    pagina.get_by_role("navigation", name="Navigazione principale").get_by_role("link", name=nome, exact=True).click()


def _servizi_visitatori(pagina, cartella=None):
    _collegamento_pubblico(pagina, "Organizza la visita")
    expect(pagina.locator("#titolo-biglietti")).to_be_in_viewport()
    expect(pagina.locator("#biglietti")).to_contain_text("28,00 €")
    expect(pagina.locator("#biglietti")).to_contain_text("Pagamento in loco")
    ingressi = pagina.get_by_role("region", name="Biglietti principali")
    supplementi = pagina.get_by_role("region", name="Supplementi", exact=True)
    expect(ingressi.locator("dt")).to_have_count(8)
    expect(supplementi.locator("dt")).to_have_count(3)
    for nome, unita in (("Audioguida", "dispositivo"), ("visita guidata", "prenotazione"),
                       ("mostra abbinata", "persona")):
        riga = supplementi.locator(".listino-pubblico > div").filter(has_text=nome)
        expect(riga.locator("dd small")).to_have_text("per " + unita)
    for pannello in (ingressi, supplementi):
        bordi = pannello.locator("dd strong").evaluate_all(
            "(importi) => importi.map((importo) => importo.getBoundingClientRect().right)"
        )
        assert max(bordi) - min(bordi) <= 1
    _layout(pagina, [".griglia-biglietteria", "#titolo-ingressi", "#titolo-supplementi"])
    if pagina.viewport_size["width"] <= 720:
        primo, secondo = ingressi.bounding_box(), supplementi.bounding_box()
        assert abs(primo["x"] - secondo["x"]) <= 1
        assert primo["y"] + primo["height"] <= secondo["y"]
    _screenshot(pagina, cartella, "biglietti-tariffe", "#biglietti")
    expect(pagina.locator("#prima-di-salpare")).to_contain_text("senza flash")
    expect(pagina.locator("#servizi-museo")).to_contain_text("ATLANTE-GUEST")
    pagina.locator("#orari-caffe summary").click()
    expect(pagina.locator("#settimana-caffe")).to_contain_text("10:00–17:30")
    _screenshot(pagina, cartella, "servizi-visitatori", "#prima-di-salpare")



def _schede_per_giorno(pagina):
    """Controlla che la ricerca mantenga le identità del catalogo e parta dalla fascia scelta."""
    expect(pagina.locator("#elenco-visite")).to_be_hidden()
    for modalita in ("autonoma", "guidata", "mostra"):
        scheda = pagina.locator(f"#elenco-giorno .visita-{modalita}").first
        expect(scheda.locator(f'[data-icona="{modalita}"]')).to_be_visible()
        expect(scheda.locator(".scegli")).to_have_text("Prenota")


def _scorrimento_admin(pagina):
    """La barra resta in vista mentre scorrono testata, filtri e contenuto del documento."""
    area = pagina.locator("#contenuto-admin")
    testata = pagina.locator(".testata")
    schede = pagina.get_by_role("navigation", name="Sezioni amministrative")
    filtri = pagina.locator("#vista-sessioni .pannello-filtri")
    pagina.evaluate("scrollTo(0, 0)")
    prima = [elemento.bounding_box()["y"] for elemento in (testata, schede, filtri)]
    pagina.evaluate("scrollTo(0, 450)")
    expect(schede).to_be_in_viewport()
    assert pagina.evaluate("window.scrollY") > 100
    assert area.evaluate("(el) => el.scrollTop === 0 && el.scrollHeight - el.clientHeight <= 1")
    dopo = [elemento.bounding_box()["y"] for elemento in (testata, schede, filtri)]
    assert dopo[0] < prima[0] and abs(dopo[1]) <= 1 and dopo[2] < prima[2]


def _pannelli_gestionali(pagina, *, affiancati):
    """Le anagrafiche condividono la griglia e portano il campo in vista."""
    nav = pagina.get_by_role("navigation", name="Sezioni amministrative")
    for vista, tab, modulo, campo in (
        ("esperienze", "Esperienze", "esperienza", "titolo"),
        ("guide", "Guide", "guida", "nome"),
        ("mostre", "Mostre temporanee", "mostra", "titolo"),
        ("tariffe", "Tariffe", "tariffa", "importo"),
    ):
        nav.get_by_role("button", name=tab, exact=True).click()
        pannelli = pagina.locator(f"#vista-{vista} .gestione > .scheda")
        lista, editor = pannelli.first, pannelli.last
        expect(pannelli).to_have_count(2)
        _layout(pagina, [f"#lista-{vista}", f"#titolo-editor-{modulo}"])
        sinistra, destra = lista.bounding_box(), editor.bounding_box()
        if affiancati:
            assert destra["x"] >= sinistra["x"] + sinistra["width"] and abs(destra["y"] - sinistra["y"]) <= 1
        else:
            assert destra["y"] >= sinistra["y"] + sinistra["height"] and abs(destra["x"] - sinistra["x"]) <= 1

        lista.get_by_role("button", name="Modifica", exact=True).first.click()
        expect(editor.locator("h2")).to_contain_text("Modifica")
        attivo = editor.locator(f'[name="{campo}"]')
        expect(attivo).to_be_focused()
        barra = nav.bounding_box()
        assert attivo.bounding_box()["y"] >= barra["y"] + barra["height"] - 1
        editor.get_by_role("button", name="Annulla" if modulo == "tariffa" else "Annulla modifica", exact=True).click()
        if modulo == "tariffa":
            expect(editor.locator("form")).to_be_hidden()
        else:
            expect(editor.locator("h2")).to_have_text("Nuovo tipo di visita" if modulo == "esperienza" else "Nuova " + modulo)


def _panorama(pagina, giorno):
    nav = pagina.get_by_role("navigation", name="Sezioni amministrative")
    nav.get_by_role("button", name="Panoramica").click()
    filtro = pagina.locator("#filtri-dashboard")
    filtro.get_by_label("Periodo delle sessioni").select_option("personalizzato")
    filtro.get_by_label("Dal giorno", exact=True).fill(giorno.isoformat())
    filtro.get_by_label("Al giorno", exact=True).fill(giorno.isoformat())
    return filtro


def _informazioni(pubblico, admin, cartella):
    form = pubblico.locator("#form-informazioni")
    form.get_by_label("Nome e cognome", exact=True).fill("Visitatrice collaudo")
    form.get_by_label("Email").fill("informazioni@example.com")
    form.get_by_label("Categoria della richiesta").select_option("gruppi")
    form.get_by_label("Messaggio").fill("Possiamo prenotare una visita di gruppo? <b>Collaudo</b>")
    form.get_by_role("button", name="Invia richiesta").click()
    expect(pubblico.locator("#esito-informazioni")).to_have_text("La richiesta è stata registrata correttamente.")
    _screenshot(pubblico, cartella, "orari-contatti", "#orari-contatti")
    admin.get_by_role("button", name="Richieste informazioni", exact=True).click()
    filtri = admin.locator("#filtri-informazioni")
    filtri.get_by_label("Categoria").select_option("gruppi")
    filtri.get_by_label("Stato").select_option("nuova")
    filtri.get_by_role("button", name="Filtra richieste").click()
    voce = admin.locator("#lista-informazioni li").filter(has_text="Visitatrice collaudo")
    voce.locator("summary").click()
    expect(voce.get_by_text("<b>Collaudo</b>", exact=False)).to_be_visible()
    voce.get_by_role("button", name="Segna come gestita").click()
    expect(admin.locator("#stato-elenco-informazioni")).to_contain_text("contrassegnata come gestita")
    filtri.get_by_label("Stato").select_option("gestita")
    filtri.get_by_role("button", name="Filtra richieste").click()
    expect(voce).to_contain_text("Gestita")


def _modifica_orario(browser, admin, giorno, mostra, cartella, base):
    admin.get_by_role("button", name="Orari del museo", exact=True).click()
    form = admin.locator("#form-orari")
    riga = form.locator(f'[data-giorno="{giorno.isoweekday()}"]')
    salva = form.get_by_role("button", name="Salva orari")
    expect(salva).to_be_enabled()
    riga.get_by_label("Chiusura").fill("12:45")
    salva.click()
    expect(admin.locator("#lista-orari-avvisi")).to_contain_text(mostra)
    _screenshot(admin, cartella, "orari-admin", "#vista-orari")
    verifica = browser.new_page(reduced_motion="reduce")
    verifica.goto(base)
    verifica.locator("#orari-caffe summary").click()
    expect(verifica.locator("#settimana-caffe dd").nth(giorno.weekday())).to_have_text("10:00–12:45")
    verifica.close()
    riga.get_by_label("Chiusura").fill("18:00")
    salva.click()
    expect(admin.locator("#lista-orari-avvisi")).not_to_contain_text(mostra)


def _scorri_touch(contesto, pagina):
    """Esegue un gesto orizzontale reale nel viewport con touch abilitato."""
    elenco = pagina.locator("#elenco-catalogo")
    elenco.evaluate("(nodo) => nodo.scrollIntoView({block: 'center'})")
    riquadro = elenco.bounding_box()
    y = int(riquadro["y"] + min(60, riquadro["height"] / 2))
    destra = int(riquadro["x"] + riquadro["width"] - 26)
    cdp = contesto.new_cdp_session(pagina)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": destra, "y": y}]})
    for scarto in (45, 105, 175, 240, 280):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": destra - scarto, "y": y}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    pagina.wait_for_function("document.querySelector('#elenco-catalogo').scrollLeft > 50")
    cdp.detach()


def _viewports(browser, storage, base, giorno, mostra, cartella):
    """Verifica il modulo combinato, il login e le sezioni admin sui sei viewport."""
    for larghezza, altezza in VIEWPORT:
        opzioni = dict(viewport={"width": larghezza, "height": altezza}, locale="it-IT", reduced_motion="reduce")
        with browser.new_context(**opzioni, has_touch=larghezza == 390, device_scale_factor=1.25 if larghezza == 1536 else 1) as contesto:
            pagina = contesto.new_page()
            pagina.goto(base)
            _testata_pubblica(pagina)
            _servizi_visitatori(pagina)
            _carosello(pagina, attese=15)
            if larghezza == 390:
                _scorri_touch(contesto, pagina)
            _mostre_pubbliche(pagina)
            _collegamento_pubblico(pagina, "Organizza la visita")
            pagina.get_by_role("navigation", name="Organizza la visita", exact=True).get_by_role("link", name="Richiedi informazioni").click()
            assert pagina.url.endswith("#richiedi-informazioni")
            expect(pagina.locator("#titolo-richiesta")).to_be_in_viewport()
            _scegli_pacchetto(pagina, giorno, mostra)
            _schede_per_giorno(pagina)
            expect(pagina.locator("#fascia-mostra option").filter(has_text=mostra)).to_contain_text("20 posti disponibili")
            _layout(pagina, [".barra", "#ricerca-giorno", "#form-prenota", "#fascia-mostra", "#form-annulla", "#form-informazioni"])
            _sticky(pagina)
            if larghezza in (1536, 390):
                pagina.locator("#qty-intero").fill("0")
                pagina.locator("#qty-famiglia").fill("1")
                pagina.locator("#qty-gratuito").fill("1")
                expect(pagina.locator("#totale-preventivo")).to_contain_text("63,00")
                if cartella is not None:
                    nome = "prenotazione" if larghezza == 1536 else "prenotazione-mobile"
                    modulo = pagina.locator("#prenotazione")
                    altezza_cattura = max(altezza, int(modulo.bounding_box()["height"]) + 140)
                    pagina.set_viewport_size({"width": larghezza, "height": altezza_cattura})
                    modulo.screenshot(path=cartella / f"{nome}.png", scale="css")
                    pagina.set_viewport_size({"width": larghezza, "height": altezza})
                pagina.locator("#qty-gratuito").fill("6")
                expect(pagina.get_by_role("button", name="Aumenta Intero", exact=True)).to_be_disabled()
                expect(pagina.locator("#audioguide")).to_have_attribute("max", "10")
                # Regressione v1.0.1: i campi disabilitati non invalidano il preventivo a capienza raggiunta.
                expect(pagina.locator("#totale-preventivo")).to_contain_text("98,00")
                pagina.locator("#qty-gratuito").fill("0")
                pagina.locator("#qty-famiglia").fill("2")
                pagina.locator("#qty-intero").fill("2")
                expect(pagina.locator("#visita-preventivo")).to_contain_text("10 partecipanti")
                expect(pagina.locator("#totale-preventivo")).to_contain_text("150,00")
                expect(pagina.locator("#conferma-prenota")).to_be_enabled()
                pagina.locator("#qty-intero").fill("3")
                expect(pagina.locator("#conferma-prenota")).to_be_disabled()
                expect(pagina.locator("#stato-prenota")).to_contain_text("da 1 a 10 partecipanti")
                pagina.locator("#qty-intero").fill("2")
                expect(pagina.locator("#totale-preventivo")).to_contain_text("150,00")
            if larghezza == 390:
                pagina.locator("#elenco-giorno .visita-mostra").get_by_role("button", name=re.compile("Prenota")).first.click()
                expect(pagina.locator('#biglietti-prenota [data-categoria]:visible')).to_have_count(1)
                expect(pagina.locator('#biglietti-prenota [data-categoria]:visible')).to_contain_text("10,00")
                expect(pagina.locator('[data-categoria="famiglia"]')).to_be_hidden()
                expect(pagina.locator("#campo-audioguide")).to_be_hidden()
                expect(pagina.locator("#totale-preventivo")).to_contain_text("10,00")
            if larghezza == 390:
                pagina.goto(base + "/#mostre-archivio")
                expect(pagina.get_by_role("tab", name="Mostre temporanee")).to_have_attribute("aria-selected", "true")
                expect(pagina.locator("#mostre-archivio .visita").first).to_be_in_viewport()
            pagina.goto(base + "/admin/login")
            _layout(pagina, ["#form-login", "#password"])
        with browser.new_context(**opzioni, storage_state=storage) as contesto:
            pagina = contesto.new_page()
            pagina.goto(base + "/admin")
            _layout(pagina, ["#dashboard", "#filtri-dashboard"])
            assert pagina.locator("#totale_previsto_cent").evaluate("""(el) => {
                const range = document.createRange();
                range.selectNodeContents(el);
                return range.getClientRects().length === 1;
            }""")
            pagina.get_by_role("button", name="Sessioni", exact=True).click()
            _layout(pagina, ["#form-sessione", "#filtri-sessioni"])
            expect(pagina.locator("#lista-sessioni li").first).to_be_visible()
            _scorrimento_admin(pagina)
            _pannelli_gestionali(pagina, affiancati=larghezza > 850)
            pagina.get_by_role("button", name="Programmazione", exact=True).click()
            pagina.get_by_label("Frequenza").select_option("settimanale")
            _layout(pagina, [".nav-gestione", "#form-regola", "#campo-settimana"])
            _registro(pagina, giorno, "annullata")
            _layout(pagina, ["#filtri-prenotazioni", "#lista-prenotazioni", "#form-audio-giorno"])
            pagina.get_by_role("button", name="Orari del museo", exact=True).click()
            _layout(pagina, ["#form-orari", "#stato-orari-avvisi"])
            pagina.get_by_role("button", name="Richieste informazioni", exact=True).click()
            _layout(pagina, ["#filtri-informazioni", "#lista-informazioni"])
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
        _screenshot(admin, cartella, "dashboard")
        oggi = datetime.now(ZoneInfo("Europe/Rome")).date()
        pubblico.goto(base)
        expect(pubblico.locator(".visita").first).to_be_visible()
        _screenshot(pubblico, cartella, "homepage")
        _screenshot(pubblico, cartella, "footer", ".piè-pagina")
        _carosello(pubblico, cartella)
        _mostre_pubbliche(pubblico, cartella)
        _mostra_principale_da_filtri(pubblico)
        _filtro_catalogo(pubblico)
        _servizi_visitatori(pubblico, cartella)
        prossimo = oggi + timedelta(days=1)
        if prossimo.weekday() == 0:
            prossimo += timedelta(days=1)
        _apri_giorno(pubblico, prossimo)
        _screenshot(pubblico, cartella, "catalogo", "#visite")
        giorno = oggi + timedelta(days=55)
        while giorno.weekday() not in (1, 2, 3, 4):
            giorno += timedelta(days=1)
        mostra = _gestione(admin, uuid4().hex[:6], giorno, cartella)
        _combinazioni(pubblico, giorno, mostra, cartella)
        _scegli_pacchetto(pubblico, giorno, mostra)
        _calendario(pubblico, giorno, cartella)
        codice = _prenota(pubblico, admin, cartella)

        filtro = _panorama(admin, giorno)
        expect(admin.locator("#totale_previsto_cent")).to_contain_text("83,00")
        filtro.get_by_label("Tipologia").select_option("mostra")
        expect(admin.locator("#visite_future")).to_have_text("1")
        expect(admin.locator("#totale_previsto_cent")).to_contain_text("83,00")
        expect(admin.locator("#audioguide_totali")).to_have_text("0")
        _registro(admin, giorno, "attiva")
        _modifica_orario(browser, admin, giorno, mostra, cartella, base)
        _informazioni(pubblico, admin, cartella)
        _annulla(pubblico, codice)
        _panorama(admin, giorno)
        expect(admin.locator("#totale_previsto_cent")).to_contain_text("0,00")
        _registro(admin, giorno, "annullata")
        _viewports(browser, admin.context.storage_state(), base, giorno, mostra, cartella)
        admin.get_by_role("button", name="Esci", exact=True).click()
        expect(admin).to_have_url(base + "/admin/login")
        assert not errori, errori
        browser.close()
        print("Chromium: biglietteria, pacchetto famiglia, archivio, servizi, annullamento e gestione verificati.")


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
