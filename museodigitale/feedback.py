"""Raccolta e indicatori del questionario di soddisfazione."""

from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from . import pianificazione, servizi, tariffe
from .modelli import CAMPI_PUNTEGGIO, Feedback, Prenotazione, Sessione, Visita, db

DOMANDE = dict(zip(CAMPI_PUNTEGGIO, (
    "Facilità di prenotazione online", "Chiarezza delle informazioni ricevute",
    "Accoglienza del personale", "Organizzazione della visita", "Qualità dei contenuti culturali",
    "Rispetto degli orari", "Rapporto qualità-prezzo", "Soddisfazione complessiva",
), strict=True))
SCALA = ("Molto insoddisfatto", "Insoddisfatto", "Né soddisfatto né insoddisfatto",
         "Soddisfatto", "Molto soddisfatto")
FORMULE = {codice: formula[0] for codice, formula in tariffe.FORMULE.items()}
FORMULE["storica"] = "Prenotazione storica"
PERIODI = {"7": 7, "30": 30, "90": 90}


def termine_accessi(*sessioni):
    """Una formula combinata termina quando si conclude l'ultimo accesso."""
    return max(sessione.inizio_utc + timedelta(minutes=sessione.durata_minuti)
               for sessione in sessioni if sessione is not None)


def _credenziali(dati):
    try:
        return servizi.credenziali_prenotazione(dati)
    except servizi.ErroreApplicativo as errore:
        raise servizi.ErroreApplicativo(
            404, "prenotazione_inesistente", "Codice o email non corrispondenti.",
        ) from errore


def _verifica_idoneita(credenziali, adesso):
    """Applica gli stessi controlli alla verifica preliminare e alla registrazione."""
    ordine = servizi.identifica_prenotazione(credenziali)
    if ordine.annullata_il is not None:
        raise servizi.ErroreApplicativo(409, "prenotazione_annullata", "La prenotazione è stata annullata.")
    sessioni = [db.session.get(Sessione, ordine.sessione_id)]
    if ordine.sessione_mostra_id is not None:
        sessioni.append(db.session.get(Sessione, ordine.sessione_mostra_id))
    if termine_accessi(*sessioni) > adesso:
        raise servizi.ErroreApplicativo(
            409, "attivita_non_concluse", "Potrai compilare il questionario al termine di tutte le attività.",
        )
    if db.session.scalar(select(Feedback.id).where(Feedback.prenotazione_id == ordine.id)) is not None:
        raise servizi.ErroreApplicativo(
            409, "feedback_gia_inviato", "Per questa prenotazione è già stato inviato un feedback.",
        )
    return ordine, sessioni


def verifica(dati):
    """Restituisce solo i dati della visita necessari al riepilogo pubblico."""
    ordine, sessioni = _verifica_idoneita(_credenziali(dati), servizi.ora_utc())
    return {
        "esperienze": [sessione.visita.titolo for sessione in sessioni],
        "formula": FORMULE[ordine.formula],
        "data_visita": servizi.data_locale(termine_accessi(*sessioni)).isoformat(),
    }


def registra(dati):
    """Valida il questionario e ripete l'identificazione sotto BEGIN IMMEDIATE."""
    credenziali = _credenziali(dati)
    punteggi = {campo: dati.get(campo) for campo in CAMPI_PUNTEGGIO}
    if any(type(valore) is not int or not 1 <= valore <= 5 for valore in punteggi.values()):
        raise servizi.ErroreApplicativo(400, "punteggi_non_validi", "Rispondi a tutte le domande con un intero da 1 a 5.")
    note = dati.get("note")
    if note is not None and (not isinstance(note, str) or len(note) > 1000 or "\0" in note):
        raise servizi.ErroreApplicativo(400, "note_non_valide", "Inserisci osservazioni di massimo 1.000 caratteri.")
    with servizi.transazione_scrittura():
        adesso = servizi.ora_utc()
        ordine, _ = _verifica_idoneita(credenziali, adesso)
        db.session.add(Feedback(prenotazione_id=ordine.id, creato_il=adesso,
                                note=(note or "").strip() or None, **punteggi))


def _limiti(periodo, da, a, adesso):
    """Delimita giornate intere a Roma, includendo il giorno corrente."""
    oggi = servizi.data_locale(adesso)
    if periodo in PERIODI:
        da = (oggi - timedelta(days=PERIODI[periodo] - 1)).isoformat()
        a = oggi.isoformat()
    elif periodo != "personalizzato" or not da or not a:
        raise servizi.ErroreApplicativo(400, "periodo_non_valido", "Scegli un periodo o indica entrambe le date.")
    inizio, _ = pianificazione.limiti_giorno(da)
    _, fine = pianificazione.limiti_giorno(a)
    if inizio >= fine:
        raise servizi.ErroreApplicativo(400, "periodo_non_valido", "La data finale deve seguire quella iniziale.")
    return inizio, fine


def _coorte(adesso, limiti=None, formula=None, esperienza=None, *, modalita="", categoria=""):
    """Seleziona una riga per prenotazione idonea, anche con due accessi."""
    mostra = aliased(Sessione)
    fine_museo = func.julianday(Sessione.inizio_utc, func.printf("+%d minutes", Sessione.durata_minuti))
    fine_mostra = func.julianday(mostra.inizio_utc, func.printf("+%d minutes", mostra.durata_minuti))
    termine = func.max(fine_museo, func.coalesce(fine_mostra, fine_museo))
    query = (
        select(Prenotazione.id.label("prenotazione_id"), termine.label("termine"),
               Prenotazione.formula, Sessione.visita_id.label("esperienza_id"),
               mostra.visita_id.label("mostra_id"))
        .join(Sessione, Sessione.id == Prenotazione.sessione_id)
        .outerjoin(mostra, mostra.id == Prenotazione.sessione_mostra_id)
        .where(Prenotazione.annullata_il.is_(None), termine <= func.julianday(adesso))
    )
    if limiti:
        inizio, fine = limiti
        query = query.where(termine >= func.julianday(inizio), termine < func.julianday(fine))
    if formula:
        query = query.where(Prenotazione.formula == formula)
    if esperienza:
        query = query.where(or_(Sessione.visita_id == esperienza, mostra.visita_id == esperienza))
    if modalita or categoria:
        visite = select(Visita.id)
        visite = servizi._filtra_tipo(visite, modalita, categoria)
        query = query.where(or_(Sessione.visita_id.in_(visite), mostra.visita_id.in_(visite)))
    return query.subquery()


def _media(valore):
    return round(valore, 2) if valore is not None else None


def panoramica(adesso=None, *, storico_intero=False, periodo="30", modalita="", categoria=""):
    """Espone soltanto conteggio e media complessiva, senza risposte individuali."""
    adesso = adesso if adesso is not None else servizi.ora_utc()
    limiti = None if storico_intero or periodo == "storico" else _limiti(periodo, None, None, adesso)
    coorte = _coorte(adesso, limiti, modalita=modalita, categoria=categoria)
    idonee, ricevuti, media = db.session.execute(
        select(func.count(), func.count(Feedback.id), func.avg(Feedback.punteggio_complessivo))
        .select_from(coorte).outerjoin(Feedback, Feedback.prenotazione_id == coorte.c.prenotazione_id)
    ).one()
    dati = {"feedback_ricevuti": ricevuti, "soddisfazione_media": _media(media)}
    if storico_intero:
        dati["prenotazioni_idonee"] = idonee
        dati["tasso_risposta"] = round(100 * ricevuti / idonee, 2) if idonee else None
    return dati


def _riga(risposta, termine, formula, titolo, mostra):
    return {
        "data_visita": servizi.data_locale(datetime.fromisoformat(termine)).isoformat(),
        "creato_il": servizi.data_iso(risposta.creato_il),
        "formula": FORMULE[formula],
        "esperienze": [titolo, mostra] if mostra else [titolo],
        "punteggi": {campo: getattr(risposta, campo) for campo in CAMPI_PUNTEGGIO},
        "note": risposta.note,
    }


def riepilogo(filtri):
    """Calcola statistiche e pagina di dettaglio sullo stesso snapshot SQLite."""
    adesso = servizi.ora_utc()
    limiti = _limiti(filtri.get("periodo", "30"), filtri.get("da"), filtri.get("a"), adesso)
    formula = filtri.get("formula")
    if formula and formula not in FORMULE:
        raise servizi.ErroreApplicativo(400, "formula_non_valida", "Scegli una formula valida.")
    esperienza = filtri.get("esperienza")
    esperienza = pianificazione.id_query(esperienza) if esperienza else None
    voto = filtri.get("punteggio", "")
    if voto and voto not in {"1", "2", "3", "4", "5"}:
        raise servizi.ErroreApplicativo(400, "punteggio_non_valido", "Scegli un punteggio da 1 a 5.")
    pagina = pianificazione.numero_pagina(filtri.get("pagina", "1"))

    db.session.connection().exec_driver_sql("BEGIN")
    coorte = _coorte(adesso, limiti, formula, esperienza)
    # Il tasso confronta tutti gli idonei della coorte con chi ha risposto.
    idonee, risposte = db.session.execute(
        select(func.count(), func.count(Feedback.id)).select_from(coorte)
        .outerjoin(Feedback, Feedback.prenotazione_id == coorte.c.prenotazione_id)
    ).one()
    query = select(Feedback).join(coorte, Feedback.prenotazione_id == coorte.c.prenotazione_id)
    if voto:
        query = query.where(Feedback.punteggio_complessivo == int(voto))
    medie = db.session.execute(query.with_only_columns(
        *(func.avg(getattr(Feedback, campo)) for campo in CAMPI_PUNTEGGIO)
    )).one()
    distribuzione = dict(db.session.execute(
        query.with_only_columns(Feedback.punteggio_complessivo, func.count()).group_by(Feedback.punteggio_complessivo)
    ).all())
    ricevuti = sum(distribuzione.values())
    positive = sum(distribuzione.get(i, 0) for i in (4, 5))

    mostra = aliased(Visita)
    elenco = (query.add_columns(func.datetime(coorte.c.termine), coorte.c.formula, Visita.titolo, mostra.titolo)
              .join(Visita, Visita.id == coorte.c.esperienza_id).outerjoin(mostra, mostra.id == coorte.c.mostra_id)
              .order_by(Feedback.creato_il.desc(), Feedback.id.desc()))
    if filtri.get("solo_note") == "1":
        elenco = elenco.where(Feedback.note.is_not(None))
    return {
        "indicatori": {
            "feedback_ricevuti": ricevuti,
            "soddisfazione_media": _media(medie[-1]),
            "percentuale_positive": round(100 * positive / ricevuti, 2) if ricevuti else None,
            "prenotazioni_idonee": idonee,
            "prenotazioni_con_feedback": risposte,
            "tasso_risposta": round(100 * risposte / idonee, 2) if idonee else None,
        },
        "medie": dict(zip(CAMPI_PUNTEGGIO, map(_media, medie), strict=True)),
        "distribuzione": {i: distribuzione.get(i, 0) for i in range(1, 6)},
        "elenco": pianificazione.pagina_query(elenco, pagina, 10, _riga),
    }
