"""Collaudo Chromium dei feedback con server e database temporanei."""

import argparse
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select
from werkzeug.serving import make_server

from museodigitale import create_app, servizi
from museodigitale.modelli import Prenotazione, Sessione, db


def prepara(app, password):
    """Genera il demo e due prenotazioni di collaudo con codici conosciuti."""
    runner = app.test_cli_runner()
    for comando, input_utente in (
        (["init-db"], None),
        (["reset-demo", "--seed", "42"], "y\n"),
        (["crea-admin", "admin"], (password + "\n") * 2),
        (["crea-utenti-demo"], (password + "\n") * 4),
    ):
        esito = runner.invoke(args=comando, input=input_utente)
        assert esito.exit_code == 0, (comando, esito.exception)

    with app.app_context():
        adesso = servizi.ora_utc()
        sessione = db.session.scalar(
            select(Sessione).where(Sessione.inizio_utc < adesso - timedelta(hours=2))
            .order_by(Sessione.inizio_utc.desc())
        )
        codici = [token_urlsafe(16), token_urlsafe(16)]
        for codice in codici:
            db.session.add(Prenotazione(
                sessione_id=sessione.id, nome="Referente di collaudo", email="collaudo@example.org",
                formula="storica", posti=1, codice_hash=servizi.hash_codice(codice),
                creata_il=sessione.inizio_utc - timedelta(days=1),
            ))
        db.session.commit()
    return codici


def identifica(pagina, codice):
    pagina.get_by_label("Email della prenotazione").fill("collaudo@example.org")
    pagina.get_by_label("Codice di prenotazione").fill(codice)
    pagina.get_by_role("button", name="Verifica prenotazione").click()


def accedi(pagina, base, utente, password, percorso="/admin"):
    pagina.goto(base + "/admin/login")
    pagina.locator("#username").fill(utente)
    pagina.locator("#password").fill(password)
    pagina.locator("#form-login button").click()
    expect(pagina).to_have_url(base + percorso)


def collauda(base, password, codici, chromium, cartella):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium)
        desktop = browser.new_page(viewport={"width": 1536, "height": 1050}, reduced_motion="reduce")
        mobile = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True,
                                  device_scale_factor=1, reduced_motion="reduce")
        operatore, guida = browser.new_page(), browser.new_page()
        errori = []
        for pagina in (desktop, mobile, operatore, guida):
            pagina.on("pageerror", lambda errore: errori.append(str(errore)))

        desktop.goto(base)
        expect(desktop.get_by_role("contentinfo").get_by_role("link", name="La tua opinione")).to_have_attribute("href", "/feedback")
        desktop.get_by_role("navigation", name="Navigazione principale").get_by_role("link", name="La tua opinione").click()
        expect(desktop).to_have_url(base + "/feedback")
        desktop.locator("main").screenshot(path=cartella / "feedback-identificazione.png")
        identifica(desktop, codici[0])
        expect(desktop.locator("#titolo-compilazione-feedback")).to_be_focused()
        titolo_esperienza = desktop.locator("#feedback-esperienze").inner_text()
        expect(desktop.locator("input[type=radio]")).to_have_count(40)
        expect(desktop.locator("input:checked")).to_have_count(0)
        domanda = desktop.locator(".domanda-feedback").first
        prima = domanda.get_by_role("radio", name="1 — Molto insoddisfatto")
        prima.focus()
        prima.press("Space")
        prima.press("ArrowRight")
        expect(domanda.get_by_role("radio", name="2 — Insoddisfatto")).to_be_checked()
        expect(desktop.locator("#avanzamento-feedback")).to_have_text("1 di 8 domande completate")
        desktop.locator("main").screenshot(path=cartella / "feedback-questionario.png")
        invia = desktop.get_by_role("button", name="Invia feedback")
        invia.click()
        expect(desktop.locator("#conferma-feedback")).to_be_hidden()

        for domanda in desktop.locator(".domanda-feedback").all():
            domanda.get_by_role("radio", name="4 — Soddisfatto").check()
        osservazione = "Mi è piaciuta la sala delle carte nautiche. Aggiungerei qualche seduta."
        desktop.locator("#feedback-note").fill(osservazione)
        expect(desktop.locator("#avanzamento-feedback")).to_have_text("8 di 8 domande completate")
        richieste = []
        desktop.route(base + "/api/feedback", lambda richiesta: richieste.append(richiesta))
        with desktop.expect_request(lambda richiesta: richiesta.url == base + "/api/feedback"):
            invia.click()
        expect(invia).to_be_disabled()
        desktop.locator("#form-invia-feedback").evaluate("(form) => form.requestSubmit()")
        assert len(richieste) == 1
        with desktop.expect_response(lambda risposta: risposta.url == base + "/api/feedback") as invio:
            richieste[0].continue_()
        assert invio.value.status == 201
        expect(desktop.get_by_role("heading", name="Grazie per la tua opinione")).to_be_focused()
        desktop.locator("main").screenshot(path=cartella / "feedback-conferma.png")
        desktop.reload()
        with desktop.expect_response(lambda risposta: risposta.url.endswith("/api/feedback/verifica")) as verifica:
            identifica(desktop, codici[0])
        assert verifica.value.status == 409
        expect(desktop.locator("#esito-verifica-feedback")).to_contain_text("già stato inviato")

        mobile.goto(base)
        mobile.get_by_role("button", name="Menu", exact=True).click()
        mobile.get_by_role("navigation", name="Navigazione principale").get_by_role("link", name="La tua opinione").click()
        identifica(mobile, codici[1])
        expect(mobile.get_by_role("heading", name="Questionario di soddisfazione")).to_be_visible()
        mobile.locator(".domanda-feedback").first.get_by_role("radio", name="5 — Molto soddisfatto").tap()
        expect(mobile.locator("input:checked")).to_have_count(1)
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        mobile.locator("main").screenshot(path=cartella / "feedback-mobile.png")

        accedi(desktop, base, "admin", password)
        expect(desktop.locator("#feedback_ricevuti")).not_to_have_text("—")
        desktop.get_by_role("button", name="Feedback", exact=True).click()
        expect(desktop.locator("#medie-feedback meter:visible")).to_have_count(8)
        expect(desktop.locator("#distribuzione-feedback meter")).to_have_count(5)
        expect(desktop.locator("#stat-feedback-risposta")).to_contain_text("%")
        desktop.evaluate("scrollTo(0, 0)")
        desktop.screenshot(path=cartella / "feedback-dashboard.png")
        desktop.select_option("#feedback-periodo", "7")
        desktop.select_option("#feedback-formula", "storica")
        desktop.select_option("#feedback-esperienza", label=titolo_esperienza)
        desktop.select_option("#feedback-punteggio", "4")
        desktop.get_by_role("button", name="Applica filtri").click()
        expect(desktop.locator("#stat-feedback-ricevuti")).to_have_text("1")
        desktop.get_by_label("Solo feedback con osservazioni").check()
        note = desktop.get_by_role("region", name="Suggerimenti ricevuti")
        expect(note.locator("#elenco-feedback li")).to_have_count(1)
        expect(note.get_by_text(osservazione)).to_be_visible()
        note.get_by_text("Dettaglio delle otto valutazioni").click()
        expect(note.locator("details dd")).to_have_count(8)
        note.screenshot(path=cartella / "feedback-osservazioni.png")

        accedi(mobile, base, "admin", password)
        mobile.get_by_role("button", name="Feedback", exact=True).tap()
        expect(mobile.locator("#medie-feedback meter:visible")).to_have_count(8)
        assert mobile.evaluate("document.documentElement.scrollWidth <= innerWidth")
        accedi(operatore, base, "operatore-demo", password)
        expect(operatore.locator("#feedback_ricevuti")).not_to_have_text("—")
        expect(operatore.locator("#soddisfazione_media")).to_contain_text("/ 5")
        expect(operatore.get_by_role("button", name="Feedback", exact=True)).to_have_count(0)
        assert operatore.request.get(base + "/api/admin/feedback").status == 403
        assert osservazione not in operatore.request.get(base + "/api/admin/dashboard").text()
        accedi(guida, base, "guida-demo", password, "/admin/appuntamenti")
        assert guida.request.get(base + "/api/admin/feedback").status == 403
        assert guida.request.get(base + "/api/admin/dashboard").status == 403
        assert not errori, errori
        browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", help="Percorso a Chromium, se diverso da quello di Playwright")
    parser.add_argument("--screenshot", type=Path, required=True)
    argomenti = parser.parse_args()
    argomenti.screenshot.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="atlante-feedback-") as cartella:
        app = create_app({
            "DATABASE_PATH": Path(cartella) / "collaudo.sqlite3",
            "SECRET_KEY": token_urlsafe(32),
            "MUSEO_AMBIENTE_DEMO": True,
        })
        password = token_urlsafe(18)
        codici = prepara(app, password)
        server = make_server("127.0.0.1", 0, app, threaded=True)
        processo = Thread(target=server.serve_forever, daemon=True)
        processo.start()
        try:
            collauda(f"http://127.0.0.1:{server.server_port}", password, codici, argomenti.chromium, argomenti.screenshot)
        finally:
            server.shutdown()
            server.server_close()
            processo.join()
    print("Collaudo Chromium di feedback, filtri e ruoli completato su desktop e mobile.")


if __name__ == "__main__":
    main()
