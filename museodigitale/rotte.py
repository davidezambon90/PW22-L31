"""Pagine HTML e API JSON di MuseoDigitale."""

from flask import Blueprint, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException

from . import autenticazione, autorizzazioni, feedback, informazioni, museo, orari, pianificazione, servizi, tariffe
from . import utenti as gestione_utenti

pagine = Blueprint("pagine", __name__)
api = Blueprint("api", __name__, url_prefix="/api")
admin = Blueprint("admin", __name__, url_prefix="/admin")
api.register_blueprint(admin)


def corpo_json():
    """Accetta richieste JSON con un oggetto come corpo."""
    if not request.is_json:
        raise servizi.ErroreApplicativo(415, "formato_non_valido", "Invia un oggetto JSON.")
    dati = request.get_json(silent=True)
    if not isinstance(dati, dict):
        raise servizi.ErroreApplicativo(400, "dati_non_validi", "Il corpo deve essere un oggetto JSON valido.")
    return dati


@api.errorhandler(servizi.ErroreApplicativo)
def errore_applicativo(errore):
    risposta = jsonify(errore={"codice": errore.codice, "messaggio": str(errore)})
    if errore.stato == 503:
        risposta.headers["Retry-After"] = "1"
    return risposta, errore.stato


@api.app_errorhandler(HTTPException)
def errore_http(errore):
    """Conserva lo stato HTTP e gli header anche per gli errori di instradamento."""
    if not request.path.startswith("/api/"):
        return errore
    messaggi = {
        404: "Endpoint non trovato.",
        405: "Metodo HTTP non consentito.",
        413: "La richiesta supera la dimensione consentita.",
    }
    risposta = errore.get_response()
    risposta.set_data(jsonify(errore={
        "codice": f"http_{errore.code}",
        "messaggio": messaggi.get(errore.code, "Impossibile completare la richiesta."),
    }).get_data())
    risposta.content_type = "application/json"
    return risposta


@pagine.get("/")
def catalogo():
    """Mostra la pagina pubblica del museo."""
    return render_template("catalogo.html", listino=tariffe.listino(per_pagina=True))


@pagine.get("/feedback")
def pagina_feedback():
    return render_template("feedback.html", domande=feedback.DOMANDE, scala=feedback.SCALA)


@api.after_request
def cache_feedback(risposta):
    if request.endpoint in {"api.verifica_feedback", "api.invia_feedback"}:
        risposta.headers["Cache-Control"] = "no-store"
    return risposta


@api.post("/feedback/verifica")
def verifica_feedback():
    return jsonify(feedback.verifica(corpo_json()))


@api.post("/feedback")
def invia_feedback():
    feedback.registra(corpo_json())
    return jsonify(registrato=True), 201


@api.get("/visite")
def visite_pubbliche():
    return jsonify(servizi.elenco_appuntamenti_legacy(solo_future=True))


@api.post("/prenotazioni")
def crea_prenotazione():
    risposta = jsonify(servizi.prenota(corpo_json()))
    risposta.headers["Cache-Control"] = "no-store"
    return risposta, 201


@api.post("/prenotazioni/annullamento")
def annulla_prenotazione():
    servizi.annulla(corpo_json())
    return jsonify(annullata=True)


def _destinazione(utente):
    return url_for("pagine.agenda" if utente.ruolo == "guida" else "pagine.amministrazione")


@pagine.get("/admin/login")
def pagina_login():
    utente = autenticazione.utente_corrente()
    if utente:
        return redirect(_destinazione(utente))
    return render_template("login.html")


@pagine.get("/admin")
def amministrazione():
    utente = autenticazione.utente_corrente()
    if not utente:
        return redirect(url_for("pagine.pagina_login"))
    if utente.ruolo == "guida":
        return redirect(_destinazione(utente))
    completo = utente.ruolo == "amministratore"
    return render_template(
        "amministrazione.html", utente=gestione_utenti.rappresenta(utente), ruoli=autorizzazioni.RUOLI,
        completo=completo, formule_feedback=feedback.FORMULE, domande_feedback=feedback.DOMANDE,
    )


@pagine.get("/admin/appuntamenti")
def agenda():
    utente = autenticazione.utente_corrente()
    if not utente:
        return redirect(url_for("pagine.pagina_login"))
    if utente.ruolo != "guida":
        return render_template("accesso_negato.html", destinazione=_destinazione(utente)), 403
    return render_template("agenda.html", utente=gestione_utenti.rappresenta(utente), ruoli=autorizzazioni.RUOLI,
                           destinazione=_destinazione(utente))


@pagine.get("/admin/profilo")
def profilo():
    utente = autenticazione.utente_corrente()
    if not utente:
        return redirect(url_for("pagine.pagina_login"))
    return render_template("profilo.html", utente=gestione_utenti.rappresenta(utente), ruoli=autorizzazioni.RUOLI,
                           destinazione=_destinazione(utente))


@pagine.after_request
def cache_pagine(risposta):
    if request.path == "/admin" or request.path.startswith("/admin/"):
        risposta.headers["Cache-Control"] = "no-store"
    return risposta


@admin.before_request
def verifica_accesso_admin():
    """Separa il controllo dei permessi dalla verifica del token di scrittura."""
    operazione = request.endpoint.rsplit(".", 1)[-1]
    if operazione not in {"sessione", "login"}:
        g.utente = autenticazione.utente_corrente()
        autorizzazioni.verifica(g.utente, operazione)
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        autenticazione.verifica_csrf()


def _accesso_economico():
    return g.utente.ruolo == "amministratore"


@admin.after_request
def cache_admin(risposta):
    risposta.headers["Cache-Control"] = "no-store"
    return risposta


@admin.get("/sessione")
def sessione():
    utente = autenticazione.utente_corrente()
    return jsonify(autenticato=utente is not None, csrf=autenticazione.token_csrf(),
                   utente=gestione_utenti.rappresenta(utente) if utente else None)


@admin.post("/login")
def login():
    utente = autenticazione.accedi(corpo_json())
    return jsonify(autenticato=True, csrf=autenticazione.token_csrf(), destinazione=_destinazione(utente))


@admin.post("/logout")
def logout():
    session.clear()
    return jsonify(autenticato=False)


@admin.get("/visite")
def visite_admin():
    return jsonify(servizi.elenco_appuntamenti_legacy(solo_future=False))


@admin.post("/visite")
def nuova_visita():
    return jsonify(servizi.crea_appuntamento_legacy(corpo_json())), 201


@admin.patch("/visite/<int:visita_id>")
def aggiorna_visita(visita_id):
    servizi.intero_positivo(visita_id, "visita_id")
    return jsonify(servizi.modifica_appuntamento_legacy(visita_id, corpo_json()))


@admin.get("/visite/<int:visita_id>/prenotazioni")
def prenotazioni_admin(visita_id):
    servizi.intero_positivo(visita_id, "visita_id")
    return jsonify(servizi.elenco_prenotazioni(visita_id, economica=_accesso_economico()))


@admin.get("/dashboard")
def dashboard():
    modalita, categoria = request.args.get("modalita", ""), request.args.get("categoria", "")
    indicatori = servizi.indicatori_dashboard(
        request.args.get("periodo", "futuro"), request.args.get("da"), request.args.get("a"),
        modalita, categoria, economica=_accesso_economico(),
    )
    soddisfazione = feedback.panoramica(
        periodo=request.args.get("periodo_soddisfazione", "30"), modalita=modalita, categoria=categoria,
    )
    return jsonify({**indicatori, **soddisfazione})


@admin.get("/feedback")
def feedback_admin():
    return jsonify(feedback.riepilogo(request.args))


def _pagina_richiesta():
    return pianificazione.numero_pagina(request.args.get("pagina", "1"))


def _elenco_esperienze():
    return pianificazione.elenco_esperienze(
        pagina=_pagina_richiesta(), ricerca=request.args.get("q", "").strip(),
        categoria=request.args.get("categoria", ""), data=request.args.get("data"),
        modalita=request.args.get("modalita", ""), dettagli=request.args.get("dettagli") == "1",
    )


@api.get("/esperienze")
def esperienze_pubbliche():
    return jsonify(_elenco_esperienze())


@api.get("/esperienze/<int:visita_id>/date")
def date_pubbliche(visita_id):
    if request.args.get("prenotabili") == "1":
        return jsonify(pianificazione.date_prenotabili(visita_id, *_filtri_prenotabili()))
    return jsonify(pianificazione.date_sessioni(visita_id))


@api.get("/esperienze/<int:visita_id>/sessioni")
def sessioni_pubbliche(visita_id):
    if request.args.get("prenotabili") == "1":
        return jsonify(pianificazione.sessioni_prenotabili(
            visita_id, *_filtri_prenotabili(), request.args.get("data"), _pagina_richiesta()
        ))
    mostra_id = request.args.get("mostra_id")
    if mostra_id:
        return jsonify(pianificazione.sessioni_per_mostra(
            visita_id, pianificazione.id_query(mostra_id), request.args.get("data"), _pagina_richiesta()
        ))
    return jsonify(pianificazione.elenco_sessioni(
        pagina=_pagina_richiesta(), visita_id=visita_id, data=request.args.get("data"), pubbliche=True
    ))


@admin.get("/esperienze")
def esperienze_admin():
    return jsonify(_elenco_esperienze())


@admin.post("/esperienze")
def nuova_esperienza():
    return jsonify(pianificazione.salva_esperienza(corpo_json())), 201


@admin.patch("/esperienze/<int:visita_id>")
def aggiorna_esperienza(visita_id):
    return jsonify(pianificazione.salva_esperienza(corpo_json(), visita_id))


@admin.get("/sessioni")
def sessioni_admin():
    visita_id = _id_filtro("visita_id")
    return jsonify(pianificazione.elenco_sessioni(
        pagina=_pagina_richiesta(), visita_id=visita_id,
        data=request.args.get("data"), periodo=request.args.get("periodo", "future"),
        modalita=request.args.get("modalita", ""), guida_id=_id_filtro("guida_id"),
        stato=request.args.get("stato", ""),
    ))


@admin.post("/sessioni")
def nuova_sessione():
    return jsonify(pianificazione.crea_sessione(corpo_json())), 201


@admin.patch("/sessioni/<int:sessione_id>")
def aggiorna_sessione(sessione_id):
    servizi.intero_positivo(sessione_id, "sessione_id")
    return jsonify(pianificazione.modifica_sessione(sessione_id, corpo_json()))


@admin.get("/sessioni/<int:sessione_id>/prenotazioni")
def prenotazioni_sessione(sessione_id):
    servizi.intero_positivo(sessione_id, "sessione_id")
    return jsonify(servizi.elenco_prenotazioni(sessione_id, economica=_accesso_economico()))


@admin.get("/programmazioni")
def programmazioni_admin():
    return jsonify(pianificazione.elenco_programmazioni(_pagina_richiesta()))


@admin.post("/programmazioni")
def nuova_programmazione():
    return jsonify(pianificazione.salva_programmazione(corpo_json())), 201


@admin.patch("/programmazioni/<int:regola_id>")
def aggiorna_programmazione(regola_id):
    return jsonify(pianificazione.salva_programmazione(corpo_json(), regola_id))


@admin.post("/programmazioni/<int:regola_id>/genera")
def genera_programmazione(regola_id):
    return jsonify(pianificazione.rigenera_programmazione(regola_id))


def _id_filtro(campo):
    valore = request.args.get(campo)
    return pianificazione.id_query(valore) if valore else None


def _filtri_prenotabili():
    return request.args.get("formula"), _id_filtro("mostra_id"), _id_filtro("sessione_mostra_id")


@api.get("/listino")
def listino_pubblico():
    return jsonify(tariffe.listino())


@admin.get("/tariffe")
def listino_amministrativo():
    return jsonify([tariffe.voce_amministrativa(voce) for voce in tariffe.voci_correnti().values()])


@admin.patch("/tariffe/<codice>")
def modifica_tariffa(codice):
    return jsonify(servizi.aggiorna_prezzo(codice, corpo_json()))


@api.get("/sessioni")
def sessioni_del_giorno():
    giorno = pianificazione.leggi_data(request.args.get("data")).isoformat()
    return jsonify(pianificazione.catalogo_del_giorno(giorno, _pagina_richiesta(), request.args.get("modalita", "")))


@api.get("/sessioni/<int:sessione_id>/abbinamenti")
def mostre_abbinabili(sessione_id):
    return jsonify(pianificazione.abbinamenti(sessione_id))


@api.post("/preventivo")
def preventivo_pubblico():
    return jsonify(servizi.preventivo(corpo_json()))


@api.get("/mostre")
def mostre_pubbliche():
    giorno = request.args.get("data")
    mostre = museo.mostre()
    if giorno:
        giorno = pianificazione.leggi_data(giorno).isoformat()
        mostre = [mostra for mostra in mostre if mostra["data_inizio"] <= giorno <= mostra["data_fine"]]
    return jsonify(mostre)


@admin.get("/guide")
def guide_admin():
    return jsonify(museo.guide())


@admin.post("/guide")
def nuova_guida():
    return jsonify(museo.salva_guida(corpo_json())), 201


@admin.patch("/guide/<int:guida_id>")
def aggiorna_guida(guida_id):
    return jsonify(museo.salva_guida(corpo_json(), guida_id))


@admin.get("/mostre")
def mostre_admin():
    return jsonify(museo.mostre())


@admin.post("/mostre")
def nuova_mostra():
    return jsonify(museo.salva_mostra(corpo_json())), 201


@admin.patch("/mostre/<int:mostra_id>")
def aggiorna_mostra(mostra_id):
    return jsonify(museo.salva_mostra(corpo_json(), mostra_id))


@admin.get("/prenotazioni")
def prenotazioni_filtrate():
    return jsonify(pianificazione.prenotazioni_filtrate(
        pagina=_pagina_richiesta(), da=request.args.get("da"), a=request.args.get("a"),
        formula=request.args.get("formula"), sessione_id=_id_filtro("sessione_id"),
        stato=request.args.get("stato"), ricerca=request.args.get("q", ""), economica=_accesso_economico(),
    ))


@admin.get("/audioguide")
def audioguide_del_giorno():
    return jsonify(pianificazione.audioguide_giorno(request.args.get("data")))


@api.get("/orari")
def orari_pubblici():
    return jsonify(orari.leggi_orari())


@api.post("/richieste-informazioni")
def nuova_richiesta_informazioni():
    return jsonify(informazioni.registra(corpo_json())), 201


@admin.get("/orari")
def orari_amministrativi():
    return jsonify(orari.stato_amministrativo())


@admin.put("/orari")
def aggiorna_orari():
    return jsonify(orari.salva_orari(corpo_json()))


@admin.get("/richieste-informazioni")
def richieste_amministrative():
    return jsonify(informazioni.elenco(_pagina_richiesta(), request.args.get("categoria"), request.args.get("stato")))


@admin.patch("/richieste-informazioni/<int:richiesta_id>")
def gestisci_richiesta(richiesta_id):
    return jsonify(informazioni.contrassegna(richiesta_id, corpo_json()))


@admin.post("/programmazioni/anteprima")
def anteprima_programmazione():
    return jsonify(pianificazione.anteprima_programmazione(corpo_json()))

@admin.get("/utenti")
def utenti():
    return jsonify(gestione_utenti.elenco())


@admin.post("/utenti")
def nuovo_utente():
    return jsonify(gestione_utenti.salva(corpo_json())), 201


@admin.patch("/utenti/<int:utente_id>")
def aggiorna_utente(utente_id):
    return jsonify(gestione_utenti.salva(corpo_json(), utente_id))


@admin.post("/profilo/password")
def cambia_password():
    return jsonify(csrf=gestione_utenti.cambia_password(corpo_json()))


@admin.get("/appuntamenti")
def appuntamenti_guida():
    return jsonify(pianificazione.appuntamenti_personali(g.utente.guida_id, request.args.get("periodo", "7")))
