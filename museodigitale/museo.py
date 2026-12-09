"""Regole per guide, collezione permanente e sala temporanea."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from . import orari, servizi
from .modelli import Guida, MostraTemporanea, Sessione, Utente, Visita, db
from .servizi import ErroreApplicativo, data_locale, intero_positivo, leggi_data, testo_obbligatorio

DURATA_MASSIMA = 480


def guide():
    query = select(Guida).order_by(Guida.nome, Guida.id)
    return [_guida(guida) for guida in db.session.scalars(query)]


def _guida(guida):
    return {"id": guida.id, "nome": guida.nome, "attiva": guida.attiva}


def salva_guida(dati, guida_id=None):
    """Disattiva dopo la riassegnazione delle sessioni future."""
    if not dati or dati.keys() - {"nome", "attiva"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia nome e stato della guida.")
    with servizi.transazione_scrittura():
        guida = db.session.get(Guida, intero_positivo(guida_id, "guida_id")) if guida_id is not None else Guida()
        if guida is None:
            raise ErroreApplicativo(404, "guida_inesistente", "Guida non trovata.")
        if "nome" in dati or guida_id is None:
            guida.nome = testo_obbligatorio(dati, "nome", 120)
        attiva = dati.get("attiva", True if guida_id is None else guida.attiva)
        if type(attiva) is not bool:
            raise ErroreApplicativo(400, "dati_non_validi", "Lo stato della guida deve essere attivo o inattivo.")
        if not attiva and guida_id is not None:
            futura = db.session.scalar(select(Sessione.id).where(
                Sessione.guida_id == guida_id, Sessione.inizio_utc > servizi.ora_utc()
            ).limit(1))
            if futura:
                raise ErroreApplicativo(409, "guida_assegnata", "Riassegna le sessioni future prima di disattivare la guida.")
        if guida.attiva and not attiva and guida_id is not None:
            account = db.session.scalar(select(Utente).where(Utente.guida_id == guida_id))
            if account is not None:
                account.attivo = False
                account.versione_sessione += 1
        guida.attiva = attiva
        db.session.add(guida)
        db.session.flush()
        return _guida(guida)


def stato_mostra(mostra, oggi):
    """I giorni di apertura e chiusura sono inclusi nel periodo espositivo."""
    if mostra.data_fine < oggi:
        return "archivio"
    if mostra.data_inizio > oggi:
        return "prossima"
    return "in_corso"


def _mostra(mostra, oggi=None):
    if oggi is None:
        oggi = data_locale(servizi.ora_utc())
    return {
        "stato": stato_mostra(mostra, oggi),
        # La carta nautica locale accompagna soltanto il percorso dimostrativo sulle rotte.
        "illustrazione": "carta" if mostra.visita.codice_demo in {"atlante-demo-v3-corso", "atlante-demo-v2-mostra-0"} else None,
        "id": mostra.id, "visita_id": mostra.visita_id, "titolo": mostra.visita.titolo,
        "descrizione": mostra.visita.descrizione, "capienza_predefinita": mostra.visita.capienza_predefinita,
        "data_inizio": mostra.data_inizio.isoformat(), "data_fine": mostra.data_fine.isoformat(),
    }


def mostre():
    query = select(MostraTemporanea).options(joinedload(MostraTemporanea.visita))
    oggi = data_locale(servizi.ora_utc())
    return [_mostra(mostra, oggi) for mostra in db.session.scalars(query.order_by(MostraTemporanea.data_inizio))]


def verifica_periodo_mostra(inizio, fine, mostra_id=None):
    """Le due date sono comprese nel periodo di apertura della sala."""
    if fine < inizio:
        raise ErroreApplicativo(400, "periodo_mostra", "La chiusura deve seguire o coincidere con l’apertura.")
    query = select(MostraTemporanea.id).where(
        MostraTemporanea.data_inizio <= fine, MostraTemporanea.data_fine >= inizio,
    )
    if mostra_id is not None:
        query = query.where(MostraTemporanea.id != mostra_id)
    if db.session.scalar(query.limit(1)):
        raise ErroreApplicativo(409, "mostra_sovrapposta", "La sala temporanea è già occupata nel periodo scelto.")


def salva_mostra(dati, mostra_id=None):
    """Crea o modifica il periodo espositivo e i contenuti del catalogo."""
    ammessi = {"titolo", "descrizione", "data_inizio", "data_fine", "capienza_predefinita"}
    if not dati or dati.keys() - ammessi:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per la mostra.")
    with servizi.transazione_scrittura():
        mostra = db.session.get(MostraTemporanea, intero_positivo(mostra_id, "mostra_id")) if mostra_id is not None else None
        if mostra_id is not None and mostra is None:
            raise ErroreApplicativo(404, "mostra_inesistente", "Mostra non trovata.")
        visita = mostra.visita if mostra else Visita(modalita="mostra", categoria="Mostre temporanee", durata_minuti=60)
        inizio = leggi_data(dati.get("data_inizio", mostra.data_inizio.isoformat() if mostra else None))
        fine = leggi_data(dati.get("data_fine", mostra.data_fine.isoformat() if mostra else None))
        verifica_periodo_mostra(inizio, fine, mostra_id)
        if mostra:
            istanti = db.session.scalars(select(Sessione.inizio_utc).where(Sessione.visita_id == visita.id))
            if any(not inizio <= data_locale(istante) <= fine for istante in istanti):
                raise ErroreApplicativo(409, "sessioni_fuori_periodo", "Il periodo deve comprendere le fasce già programmate.")
        for campo, limite in (("titolo", 120), ("descrizione", 2000)):
            if campo in dati or mostra is None:
                setattr(visita, campo, testo_obbligatorio(dati, campo, limite))
        visita.capienza_predefinita = intero_positivo(
            dati.get("capienza_predefinita", visita.capienza_predefinita if mostra else 20), "capienza_predefinita"
        )
        if mostra is None:
            mostra = MostraTemporanea(visita=visita)
            db.session.add(mostra)
        mostra.data_inizio, mostra.data_fine = inizio, fine
        db.session.flush()
        return _mostra(mostra)


def verifica_programmabile(visita, capienza, durata, guida_id):
    """Applica i requisiti comuni a una sessione e alle sue ricorrenze."""
    if visita.modalita == "autonoma" and not 60 <= durata <= 90:
        raise ErroreApplicativo(400, "durata_non_valida", "La visita autonoma prevede da 60 a 90 minuti indicativi.")
    if durata > DURATA_MASSIMA:
        raise ErroreApplicativo(400, "durata_non_valida", "La durata massima è di 480 minuti.")
    if visita.modalita == "guidata":
        if capienza > 20:
            raise ErroreApplicativo(400, "capienza_guidata", "Una visita guidata accoglie al massimo 20 partecipanti.")
        if guida_id is None:
            raise ErroreApplicativo(400, "guida_richiesta", "Assegna una guida alla sessione.")
        guida = db.session.get(Guida, guida_id)
        if guida is None or not guida.attiva:
            raise ErroreApplicativo(400, "guida_non_disponibile", "Seleziona una guida attiva.")
    elif guida_id is not None:
        raise ErroreApplicativo(400, "guida_non_prevista", "L’accesso selezionato non richiede una guida.")


def verifica_orario(visita, inizio, durata, guida_id, sessione_id=None, *, verifica_apertura=True):
    """Controlla sala e occupazione della guida durante la transazione di scrittura."""
    if verifica_apertura:
        orari.verifica_apertura(inizio, durata, visita.modalita)
    if visita.modalita == "mostra":
        mostra = db.session.scalar(select(MostraTemporanea).where(MostraTemporanea.visita_id == visita.id))
        if mostra is None or not mostra.data_inizio <= data_locale(inizio) <= mostra.data_fine:
            raise ErroreApplicativo(400, "fuori_periodo_mostra", "Scegli una data compresa nel periodo espositivo.")
    if guida_id is None:
        return
    try:
        fine = inizio + timedelta(minutes=durata)
        prima = inizio - timedelta(minutes=DURATA_MASSIMA)
    except OverflowError as errore:
        raise ErroreApplicativo(400, "durata_non_valida", "Orario fuori intervallo.") from errore
    query = select(Sessione).where(Sessione.guida_id == guida_id, Sessione.inizio_utc < fine, Sessione.inizio_utc >= prima)
    if sessione_id is not None:
        query = query.where(Sessione.id != sessione_id)
    for altra in db.session.scalars(query):
        if inizio - altra.inizio_utc < timedelta(minutes=altra.durata_minuti):
            raise ErroreApplicativo(409, "guida_occupata", "La guida è già assegnata a una sessione sovrapposta.")
