"""Collaudo mirato RBAC su un’istanza demo già inizializzata."""

import argparse
import os
from datetime import datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

from collaudo_browser import _layout, _screenshot


def accedi(pagina, base, utente, password, percorso):
    pagina.goto(base + "/admin/login")
    pagina.locator("#username").fill(utente)
    pagina.locator("#password").fill(password)
    pagina.locator("#form-login button").click()
    expect(pagina).to_have_url(base + percorso)


def crea_account(pagina, nome, ruolo, password, guida=None):
    form = pagina.locator("#form-utente")
    form.locator("#utente-username").fill(nome)
    form.locator("#utente-ruolo").select_option(ruolo)
    if guida:
        form.locator("#utente-guida").select_option(str(guida))
    else:
        expect(form.locator("#utente-guida")).to_be_hidden()
        form.locator("#utente-nome").fill("Operatore di collaudo")
    form.locator("#utente-password").fill(password)
    form.get_by_role("button", name="Crea utente").click()
    expect(pagina.locator("#esito-utente")).to_have_text("Account salvato.")
    expect(pagina.locator("#lista-utenti")).to_contain_text(nome)


def pianifica(pagina, giorno):
    pagina.get_by_role("button", name="Programmazione", exact=True).click()
    form = pagina.locator("#form-regola")
    form.get_by_label("Tipo di visita").select_option(label="Collezione permanente")
    form.get_by_label("Data iniziale").fill(giorno.isoformat())
    form.get_by_label("Fasce orarie (Roma)").fill("12:09")
    form.get_by_role("button", name="Mostra anteprima").click()
    form.get_by_role("button", name="Programma e genera").click()
    expect(pagina.locator("#esito-regola")).to_contain_text("Sessioni create: 1")


def collauda(base, admin, password_admin, chromium, cartella):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium)
        for larghezza, altezza in ((1536, 864), (390, 844)):
            opzioni = dict(viewport={"width": larghezza, "height": altezza}, reduced_motion="reduce")
            amministratore, operatore, guida = (browser.new_page(**opzioni) for _ in range(3))
            errori = []
            for pagina in (amministratore, operatore, guida):
                pagina.on("pageerror", lambda errore: errori.append(str(errore)))
            accedi(amministratore, base, admin, password_admin, "/admin")
            expect(amministratore.locator("#totale_previsto_cent")).to_contain_text("€")
            _layout(amministratore, ["#dashboard"])
            catture = cartella if larghezza == 1536 else None
            _screenshot(amministratore, catture, "dashboard")

            guide = amministratore.request.get(base + "/api/admin/guide").json()
            account = amministratore.request.get(base + "/api/admin/utenti").json()
            assegnate = {u["guida_id"] for u in account}
            sessioni = amministratore.request.get(base + "/api/admin/sessioni?modalita=guidata").json()["elementi"]
            appuntamento = next(s for s in sessioni if s["guida_id"] not in assegnate)
            id_guida = appuntamento["guida_id"]
            nome_guida = next(g["nome"] for g in guide if g["id"] == id_guida)

            amministratore.get_by_role("button", name="Utenti", exact=True).click()
            nome_operatore, nome_account_guida = f"collaudo-operatore-{larghezza}", f"collaudo-guida-{larghezza}"
            password, nuova = token_urlsafe(18), token_urlsafe(18)
            crea_account(amministratore, nome_operatore, "operatore", password)
            crea_account(amministratore, nome_account_guida, "guida", password, guida=id_guida)
            _layout(amministratore, ["#lista-utenti", "#form-utente"])
            _screenshot(amministratore, catture, "utenti-admin", "#vista-utenti")

            accedi(operatore, base, nome_operatore, password, "/admin")
            expect(operatore.locator("#prenotazioni_annullate")).not_to_have_text("—")
            expect(operatore.locator("#totale_previsto_cent")).to_have_count(0)
            for nome in ("Utenti", "Tariffe", "Richieste informazioni"):
                expect(operatore.get_by_role("button", name=nome, exact=True)).to_have_count(0)
            _layout(operatore, ["#dashboard"])
            _screenshot(operatore, catture, "dashboard-operatore")
            assert operatore.request.get(base + "/api/admin/tariffe").status == 403
            oggi = datetime.now(ZoneInfo("Europe/Rome")).date()
            giorno = oggi + timedelta(days=35 + (0 if larghezza == 1536 else 7))
            while giorno.weekday() not in (1, 2, 3, 4):
                giorno += timedelta(days=1)
            pianifica(operatore, giorno)
            assert operatore.goto(base + "/admin/appuntamenti").status == 403
            expect(operatore.get_by_role("heading", name="Accesso negato")).to_be_visible()

            accedi(guida, base, nome_account_guida, password, "/admin/appuntamenti")
            expect(guida.get_by_role("heading", name="I miei appuntamenti")).to_be_visible()
            expect(guida.locator(".titolo-admin")).to_contain_text(nome_guida)
            expect(guida.locator("#lista-agenda")).to_contain_text(appuntamento["titolo"])
            _layout(guida, ["#filtri-agenda", "#lista-agenda"])
            _screenshot(guida, catture, "agenda-guida")
            assert guida.request.get(base + "/api/admin/prenotazioni").status == 403
            assert guida.request.get(base + "/admin", max_redirects=0).headers["location"] == "/admin/appuntamenti"
            guida.get_by_role("link", name="Profilo", exact=True).click()
            guida.locator("#password-attuale").fill(password)
            guida.locator("#nuova-password").fill(nuova)
            guida.locator("#conferma-password").fill(nuova)
            guida.get_by_role("button", name="Cambia password").click()
            expect(guida.locator("#stato-account")).to_have_text("Password aggiornata.")
            guida.get_by_role("button", name="Esci").click()
            expect(guida).to_have_url(base + "/admin/login")
            accedi(guida, base, nome_account_guida, nuova, "/admin/appuntamenti")

            riga = amministratore.locator("#lista-utenti li").filter(has_text=nome_operatore)
            riga.get_by_role("button", name="Modifica").click()
            amministratore.locator("#utente-attivo").select_option("false")
            amministratore.get_by_role("button", name="Salva utente").click()
            expect(riga).to_contain_text("Disattivato")
            assert operatore.request.get(base + "/api/admin/dashboard").status == 401
            assert not errori, errori
            for pagina in (amministratore, operatore, guida):
                pagina.close()
            print(f"Chromium {larghezza}×{altezza}: tre ruoli e flussi verificati.")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--username", default="admin")
    parser.add_argument("--chromium")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    if args.screenshot:
        args.screenshot.mkdir(parents=True, exist_ok=True)
    collauda(args.url.rstrip("/"), args.username, os.environ["COLLAUDO_PASSWORD"], args.chromium, args.screenshot)
