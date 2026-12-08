"""Pagine HTML e API JSON di MuseoDigitale."""

from flask import Blueprint, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

from . import servizi

pagine = Blueprint("pagine", __name__)
api = Blueprint("api", __name__, url_prefix="/api")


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
    return render_template("catalogo.html")


@api.get("/visite")
def visite_pubbliche():
    return jsonify(servizi.elenco_visite(solo_future=True))


@api.post("/prenotazioni")
def crea_prenotazione():
    risposta = jsonify(servizi.prenota(corpo_json()))
    risposta.headers["Cache-Control"] = "no-store"
    return risposta, 201


@api.post("/prenotazioni/annullamento")
def annulla_prenotazione():
    servizi.annulla(corpo_json())
    return jsonify(annullata=True)
