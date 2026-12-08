"""Catalogo delle esperienze, sessioni e regole ricorrenti del museo."""

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from . import servizi
from .modelli import Programmazione, Sessione, Visita, db
from .servizi import ErroreApplicativo, FUSO_MUSEO, intero_positivo, testo_obbligatorio

PAGINA_ESPERIENZE = 6
PAGINA_SESSIONI = 12
PAGINA_PROGRAMMAZIONI = 10
MASSIMO_SESSIONI = 180


def data_locale(istante):
    """Ottiene il giorno di calendario a Roma da una data UTC SQLite."""
    return istante.replace(tzinfo=UTC).astimezone(FUSO_MUSEO).date()


def leggi_data(valore):
    """Accetta una data di calendario nel formato usato dai campi HTML."""
    try:
        giorno = date.fromisoformat(valore)
        if giorno.isoformat() != valore:
            raise ValueError
        return giorno
    except (ValueError, TypeError) as errore:
        raise ErroreApplicativo(400, "dati_non_validi", "Usa una data nel formato AAAA-MM-GG.") from errore


def limiti_giorno(valore):
    """Converte entrambe le mezzanotti locali, anche nelle giornate di 23 o 25 ore."""
    giorno = leggi_data(valore)
    try:
        prossima = giorno + timedelta(days=1)
        return tuple(
            datetime.combine(data, time(), tzinfo=FUSO_MUSEO).astimezone(UTC).replace(tzinfo=None)
            for data in (giorno, prossima)
        )
    except OverflowError as errore:
        raise ErroreApplicativo(400, "dati_non_validi", "Data fuori intervallo.") from errore


def id_query(valore):
    """Converte un identificativo proveniente dai parametri dell'URL."""
    try:
        identificativo = int(valore)
    except (TypeError, ValueError) as errore:
        raise ErroreApplicativo(400, "dati_non_validi", "Identificativo non valido.") from errore
    return intero_positivo(identificativo, "visita_id")


def numero_pagina(valore):
    try:
        pagina = int(valore)
    except (TypeError, ValueError) as errore:
        raise ErroreApplicativo(400, "dati_non_validi", "Numero di pagina non valido.") from errore
    if not 1 <= pagina <= 1_000_000:
        raise ErroreApplicativo(400, "dati_non_validi", "Numero di pagina fuori intervallo.")
    return pagina


def _pagina(query, pagina, limite, rappresenta):
    """Legge una riga in più per sapere se è disponibile la pagina successiva."""
    righe = db.session.execute(query.offset((pagina - 1) * limite).limit(limite + 1)).all()
    return {
        "elementi": [rappresenta(*riga) for riga in righe[:limite]],
        "pagina": pagina,
        "ha_altre": len(righe) > limite,
    }


def _carica(modello, identificativo, nome):
    elemento = db.session.get(modello, intero_positivo(identificativo, "id"))
    if elemento is None:
        raise ErroreApplicativo(404, "risorsa_inesistente", f"{nome} non trovata.")
    return elemento


def _esperienza(visita):
    return {
        "id": visita.id,
        "titolo": visita.titolo,
        "descrizione": visita.descrizione,
        "categoria": visita.categoria,
        "durata_minuti": visita.durata_minuti,
        "capienza_predefinita": visita.capienza_predefinita,
    }


def categorie():
    query = select(Visita.categoria).distinct().order_by(Visita.categoria)
    return list(db.session.scalars(query))


def elenco_esperienze(*, pagina=1, ricerca="", categoria="", data=None):
    """Filtra il catalogo prima della paginazione."""
    query = select(Visita).order_by(func.lower(Visita.titolo), Visita.id)
    if ricerca:
        query = query.where(Visita.titolo.icontains(ricerca[:120], autoescape=True))
    if categoria:
        query = query.where(Visita.categoria == categoria)
    if data:
        inizio, fine = limiti_giorno(data)
        sessioni_del_giorno = select(Sessione.id).where(
            Sessione.visita_id == Visita.id,
            Sessione.inizio_utc > servizi.ora_utc(),
            Sessione.inizio_utc >= inizio,
            Sessione.inizio_utc < fine,
        )
        query = query.where(sessioni_del_giorno.exists())
    risultato = _pagina(query, pagina, PAGINA_ESPERIENZE, _esperienza)
    risultato["categorie"] = categorie()
    return risultato


def salva_esperienza(dati, visita_id=None):
    """Crea o modifica i campi condivisi dalle sessioni di una visita."""
    campi_testo = {"titolo": 120, "descrizione": 2000, "categoria": 60}
    campi_numerici = {"durata_minuti", "capienza_predefinita"}
    if not dati or dati.keys() - campi_testo.keys() - campi_numerici:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per l'esperienza.")
    valori = {
        campo: testo_obbligatorio(dati, campo, lunghezza)
        for campo, lunghezza in campi_testo.items() if campo in dati
    }
    for campo in campi_numerici & dati.keys():
        valori[campo] = intero_positivo(dati[campo], campo)
    if visita_id is None:
        for campo in ("titolo", "descrizione"):
            valori[campo] = testo_obbligatorio(dati, campo, campi_testo[campo])
    with servizi.transazione_scrittura():
        if visita_id is None:
            visita = Visita(**valori)
            db.session.add(visita)
            db.session.flush()
        else:
            visita = _carica(Visita, visita_id, "Visita")
            for campo, valore in valori.items():
                setattr(visita, campo, valore)
        return _esperienza(visita)


def _sessione(sessione, occupati):
    return {
        **servizi.rappresenta_appuntamento_legacy(sessione, occupati),
        "visita_id": sessione.visita_id,
        "programmazione_id": sessione.programmazione_id,
        "data_locale": data_locale(sessione.inizio_utc).isoformat(),
        "modificabile": sessione.inizio_utc > servizi.ora_utc(),
    }


def date_sessioni(visita_id):
    """Restituisce tutti i giorni futuri, compresi quelli con sessioni esaurite."""
    _carica(Visita, visita_id, "Visita")
    query = select(Sessione.inizio_utc).where(
        Sessione.visita_id == visita_id, Sessione.inizio_utc > servizi.ora_utc()
    )
    return sorted({data_locale(istante).isoformat() for istante in db.session.scalars(query)})


def elenco_sessioni(*, pagina=1, visita_id=None, data=None, periodo="future"):
    """Restituisce sessioni ordinate, con disponibilità calcolata per appuntamento."""
    if periodo not in {"future", "passate", "tutte"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Periodo non valido.")
    query = select(Sessione, servizi.posti_attivi_sessione()).options(joinedload(Sessione.visita))
    if visita_id is not None:
        _carica(Visita, visita_id, "Visita")
        query = query.where(Sessione.visita_id == visita_id)
    if data:
        inizio, fine = limiti_giorno(data)
        query = query.where(Sessione.inizio_utc >= inizio, Sessione.inizio_utc < fine)
    if periodo == "future":
        query = query.where(Sessione.inizio_utc > servizi.ora_utc())
    if periodo == "passate":
        query = query.where(Sessione.inizio_utc <= servizi.ora_utc())
        query = query.order_by(Sessione.inizio_utc.desc(), Sessione.id.desc())
    else:
        query = query.order_by(Sessione.inizio_utc, Sessione.id)
    return _pagina(query, pagina, PAGINA_SESSIONI, _sessione)


def crea_sessione(dati):
    """Crea un singolo orario applicando la capienza predefinita quando omessa."""
    if dati.keys() - {"visita_id", "inizio_locale", "capienza"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per la sessione.")
    visita_id = intero_positivo(dati.get("visita_id"), "visita_id")
    inizio = servizi.interpreta_orario(dati)
    with servizi.transazione_scrittura():
        visita = _carica(Visita, visita_id, "Visita")
        capienza = intero_positivo(dati.get("capienza", visita.capienza_predefinita), "capienza")
        if inizio <= servizi.ora_utc():
            raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una data futura.")
        if db.session.scalar(select(Sessione.id).where(Sessione.visita_id == visita_id, Sessione.inizio_utc == inizio)):
            raise ErroreApplicativo(409, "sessione_duplicata", "Una sessione esiste già a questo orario.")
        sessione = Sessione(visita=visita, inizio_utc=inizio, capienza=capienza)
        db.session.add(sessione)
        db.session.flush()
        return _sessione(sessione, 0)


def modifica_sessione(sessione_id, dati):
    """Aggiorna un appuntamento esistente entro i vincoli delle prenotazioni."""
    if not dati or dati.keys() - {"inizio_locale", "capienza"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia orario o capienza della sessione.")
    valori = {}
    if "inizio_locale" in dati:
        valori["inizio_utc"] = servizi.interpreta_orario(dati)
    if "capienza" in dati:
        valori["capienza"] = intero_positivo(dati["capienza"], "capienza")
    with servizi.transazione_scrittura():
        sessione, occupati = servizi.sessione_con_disponibilita(sessione_id)
        servizi.verifica_modifica_sessione(sessione, occupati, valori)
        servizi.aggiorna_sessione(sessione, valori)
        return _sessione(sessione, occupati)


def _regola(regola):
    return {
        "id": regola.id,
        "visita_id": regola.visita_id,
        "titolo": regola.visita.titolo,
        "frequenza": regola.frequenza,
        "data_iniziale": regola.data_iniziale.isoformat(),
        "data_finale": regola.data_finale.isoformat(),
        "giorni_settimana": regola.giorni_settimana,
        "giorno_mese": regola.giorno_mese,
        "fasce_orarie": regola.fasce_orarie,
        "capienza": regola.capienza,
    }


def elenco_programmazioni(pagina):
    query = select(Programmazione).options(joinedload(Programmazione.visita)).order_by(Programmazione.id.desc())
    return _pagina(query, pagina, PAGINA_PROGRAMMAZIONI, _regola)


def _leggi_fasce(valori):
    if not isinstance(valori, list) or not 1 <= len(valori) <= 12:
        raise ErroreApplicativo(400, "dati_non_validi", "Indica da 1 a 12 fasce orarie.")
    for valore in valori:
        try:
            if not isinstance(valore, str) or len(valore) != 5 or time.fromisoformat(valore).isoformat(timespec="minutes") != valore:
                raise ValueError
        except (ValueError, TypeError) as errore:
            raise ErroreApplicativo(400, "dati_non_validi", "Usa orari nel formato HH:MM.") from errore
    return sorted(set(valori))


def valori_programmazione(dati, capienza):
    frequenza = dati.get("frequenza", "singola")
    if frequenza not in ("singola", "settimanale", "mensile"):
        raise ErroreApplicativo(400, "dati_non_validi", "Frequenza non valida.")
    inizio = leggi_data(dati.get("data_iniziale"))
    fine = inizio if frequenza == "singola" else leggi_data(dati.get("data_finale"))
    if not 0 <= (fine - inizio).days <= 365:
        raise ErroreApplicativo(400, "dati_non_validi", "Il periodo può durare al massimo 366 giorni.")
    giorni = []
    giorno_mese = None
    if frequenza == "settimanale":
        giorni = dati.get("giorni_settimana")
        if not isinstance(giorni, list) or not giorni or any(type(giorno) is not int or not 1 <= giorno <= 7 for giorno in giorni):
            raise ErroreApplicativo(400, "dati_non_validi", "Seleziona almeno un giorno della settimana.")
    if frequenza == "mensile":
        giorno_mese = intero_positivo(dati.get("giorno_mese"), "giorno_mese")
        if giorno_mese > 31:
            raise ErroreApplicativo(400, "dati_non_validi", "Il giorno del mese va da 1 a 31.")
    return {
        "frequenza": frequenza, "data_iniziale": inizio, "data_finale": fine,
        "giorni_settimana": sorted(set(giorni)), "giorno_mese": giorno_mese,
        "fasce_orarie": _leggi_fasce(dati.get("fasce_orarie")),
        "capienza": intero_positivo(dati.get("capienza", capienza), "capienza"),
    }


def orari_programmati(valori):
    """Espande la regola finita e converte ciascuna fascia locale in UTC."""
    istanti = []
    inizio, fine = valori["data_iniziale"], valori["data_finale"]
    for scarto in range((fine - inizio).days + 1):
        giorno = inizio + timedelta(days=scarto)
        if valori["frequenza"] == "settimanale" and giorno.isoweekday() not in valori["giorni_settimana"]:
            continue
        if valori["frequenza"] == "mensile" and giorno.day != valori["giorno_mese"]:
            continue
        for fascia in valori["fasce_orarie"]:
            if len(istanti) == MASSIMO_SESSIONI:
                raise ErroreApplicativo(400, "limite_sessioni", f"Il limite è di {MASSIMO_SESSIONI} sessioni per regola.")
            istanti.append(servizi.interpreta_orario({"inizio_locale": f"{giorno.isoformat()}T{fascia}"}))
    return istanti


def materializza(regola, istanti):
    """Crea solo gli orari futuri mancanti, conservando quelli già materializzati."""
    adesso = servizi.ora_utc()
    futuri = [istante for istante in istanti if istante > adesso]
    esistenti = set(db.session.scalars(select(Sessione.inizio_utc).where(
        Sessione.visita_id == regola.visita_id, Sessione.inizio_utc.in_(futuri)
    )))
    nuove = [
        Sessione(visita_id=regola.visita_id, programmazione_id=regola.id, inizio_utc=istante, capienza=regola.capienza)
        for istante in futuri if istante not in esistenti
    ]
    db.session.add_all(nuove)
    return {"create": len(nuove), "gia_presenti": len(esistenti), "trascorse": len(istanti) - len(futuri)}


def salva_programmazione(dati, regola_id=None):
    """Una regola nuova genera le sessioni. Modificare la regola richiede poi una generazione esplicita."""
    ammessi = {
        "visita_id", "frequenza", "data_iniziale", "data_finale", "giorni_settimana",
        "giorno_mese", "fasce_orarie", "capienza",
    }
    if regola_id is not None:
        ammessi.remove("visita_id")
    if not dati or dati.keys() - ammessi:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per la programmazione.")
    with servizi.transazione_scrittura():
        if regola_id is None:
            visita = _carica(Visita, dati.get("visita_id"), "Visita")
            valori = valori_programmazione(dati, visita.capienza_predefinita)
            regola = Programmazione(visita=visita, **valori)
            db.session.add(regola)
            db.session.flush()
            conteggi = materializza(regola, orari_programmati(valori))
            return {**_regola(regola), **conteggi}
        regola = _carica(Programmazione, regola_id, "Programmazione")
        valori = valori_programmazione({**_regola(regola), **dati}, regola.capienza)
        orari_programmati(valori)
        for campo, valore in valori.items():
            setattr(regola, campo, valore)
        return _regola(regola)


def rigenera_programmazione(regola_id):
    """Usa la regola corrente per aggiungere orari futuri mancanti."""
    with servizi.transazione_scrittura():
        regola = _carica(Programmazione, regola_id, "Programmazione")
        valori = valori_programmazione(_regola(regola), regola.capienza)
        return materializza(regola, orari_programmati(valori))
