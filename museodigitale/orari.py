"""Apertura settimanale e verifica degli appuntamenti nel fuso di Roma."""

from datetime import UTC, time, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from . import servizi
from .modelli import OrarioMuseo, Sessione, db
from .servizi import ErroreApplicativo

GIORNI = ("Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica")
ORARI_INIZIALI = [
    {"giorno": giorno, "apertura": apertura, "chiusura": chiusura, "ultimo_ingresso": None}
    for giorno, (apertura, chiusura) in enumerate(
        [(None, None), *[("09:30", "18:00")] * 4, *[("10:00", "19:00")] * 2], 1
    )
]


def inizializza_orari(connessione):
    """Completa i giorni mancanti preservando le configurazioni salvate."""
    istruzione = insert(OrarioMuseo).values(ORARI_INIZIALI).on_conflict_do_nothing(index_elements=["giorno"])
    connessione.execute(istruzione)


def settimana():
    return {riga.giorno: riga for riga in db.session.scalars(select(OrarioMuseo).order_by(OrarioMuseo.giorno))}


def leggi_orari():
    return [
        {"giorno": giorno, "nome": GIORNI[giorno - 1], "aperto": orario.apertura is not None,
         "apertura": orario.apertura, "chiusura": orario.chiusura, "ultimo_ingresso": orario.ultimo_ingresso}
        for giorno, orario in settimana().items()
    ]


def leggi_ora(valore):
    try:
        if not isinstance(valore, str) or len(valore) != 5 or time.fromisoformat(valore).isoformat(timespec="minutes") != valore:
            raise ValueError
        return valore
    except (ValueError, TypeError) as errore:
        raise ErroreApplicativo(400, "orario_non_valido", "Usa orari nel formato HH:MM.") from errore


def etichetta_istante(istante):
    locale = istante.replace(tzinfo=UTC).astimezone(servizi.FUSO_MUSEO)
    return locale.strftime("%d/%m/%Y alle %H:%M")


def _errore_apertura(istante, durata, modalita, orario):
    if orario.apertura is None:
        return "museo_chiuso", "il museo è chiuso"
    locale = istante.replace(tzinfo=UTC).astimezone(servizi.FUSO_MUSEO)
    fascia = locale.strftime("%H:%M")
    if not orario.apertura <= fascia < orario.chiusura:
        return "fuori_orario", f"l’ingresso è fuori dall’apertura {orario.apertura}–{orario.chiusura}"
    if modalita != "guidata" and orario.ultimo_ingresso and fascia > orario.ultimo_ingresso:
        return "ultimo_ingresso", f"l’ultimo ingresso è alle {orario.ultimo_ingresso}"
    if modalita == "guidata":
        # La fine è calcolata in UTC, poi confrontata con la chiusura dello stesso giorno a Roma.
        try:
            fine = (istante + timedelta(minutes=durata)).replace(tzinfo=UTC).astimezone(servizi.FUSO_MUSEO)
        except OverflowError:
            return "fuori_orario", "la fine della visita è fuori intervallo"
        if fine.date() != locale.date() or fine.strftime("%H:%M") > orario.chiusura:
            return "fine_fuori_orario", f"la visita termina dopo la chiusura delle {orario.chiusura}"
    return None


def verifica_apertura(istante, durata, modalita):
    """Valida un nuovo appuntamento all’interno della scrittura che lo crea."""
    orario = db.session.get(OrarioMuseo, servizi.data_locale(istante).isoweekday())
    errore = _errore_apertura(istante, durata, modalita, orario)
    if errore:
        codice, motivo = errore
        raise ErroreApplicativo(400, codice, f"{etichetta_istante(istante)}: {motivo}.")


def sessioni_da_verificare():
    """Segnala gli appuntamenti futuri incompatibili senza modificarli."""
    orari = settimana()
    query = select(Sessione).where(Sessione.inizio_utc > servizi.ora_utc()).order_by(Sessione.inizio_utc, Sessione.id)
    risultati = []
    for sessione in db.session.scalars(query):
        giorno = servizi.data_locale(sessione.inizio_utc).isoweekday()
        errore = _errore_apertura(sessione.inizio_utc, sessione.durata_minuti, sessione.visita.modalita, orari[giorno])
        if errore:
            risultati.append({
                "id": sessione.id, "titolo": sessione.visita.titolo,
                "inizio_utc": servizi.data_iso(sessione.inizio_utc), "motivo": errore[1],
            })
    return risultati


def _valida_giorno(dati):
    if not isinstance(dati, dict) or type(dati.get("giorno")) is not int or type(dati.get("aperto")) is not bool:
        raise ErroreApplicativo(400, "giorno_non_valido", "Indica giorno e stato di apertura.")
    giorno = dati["giorno"]
    if not 1 <= giorno <= 7:
        raise ErroreApplicativo(400, "giorno_non_valido", "Indica un giorno da 1 a 7.")
    if not dati["aperto"]:
        return giorno, None, None, None
    apertura = leggi_ora(dati.get("apertura"))
    chiusura = leggi_ora(dati.get("chiusura"))
    ultimo = dati.get("ultimo_ingresso")
    if ultimo not in ("", None):
        ultimo = leggi_ora(ultimo)
    else:
        ultimo = None
    if apertura >= chiusura or (ultimo and not apertura <= ultimo < chiusura):
        raise ErroreApplicativo(400, "intervallo_non_valido", f"Controlla apertura, chiusura e ultimo ingresso di {GIORNI[giorno - 1]}.")
    return giorno, apertura, chiusura, ultimo


def stato_amministrativo():
    return {"giorni": leggi_orari(), "sessioni_da_verificare": sessioni_da_verificare()}


def salva_orari(dati):
    """Aggiorna l’intera settimana, preservando appuntamenti e prenotazioni."""
    righe = dati.get("giorni")
    if not isinstance(righe, list) or len(righe) != 7:
        raise ErroreApplicativo(400, "giorni_non_validi", "Compila tutti e sette i giorni della settimana.")
    valori = [_valida_giorno(riga) for riga in righe]
    if len({giorno for giorno, *_ in valori}) != 7:
        raise ErroreApplicativo(400, "giorni_non_validi", "Ogni giorno va indicato una sola volta.")
    with servizi.transazione_scrittura():
        esistenti = settimana()
        for giorno, apertura, chiusura, ultimo in valori:
            orario = esistenti[giorno]
            orario.apertura, orario.chiusura, orario.ultimo_ingresso = apertura, chiusura, ultimo
        db.session.flush()
        return stato_amministrativo()
