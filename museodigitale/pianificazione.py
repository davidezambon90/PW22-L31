"""Catalogo delle esperienze, sessioni e regole ricorrenti del museo."""

from collections import defaultdict
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from . import museo, orari, servizi
from .modelli import Guida, Prenotazione, Programmazione, Sessione, Visita, db
from .servizi import ErroreApplicativo, FUSO_MUSEO, data_locale, intero_positivo, leggi_data, testo_obbligatorio

PAGINA_ESPERIENZE = 6
PAGINA_SESSIONI = 12
PAGINA_PROGRAMMAZIONI = 10
MASSIMO_SESSIONI = 180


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


def _metadati(pagina, limite, totale):
    pagine = (totale + limite - 1) // limite
    return {"pagina": pagina, "ha_altre": pagina < pagine,
            "totale": totale, "pagine": pagine, "per_pagina": limite}


def pagina_query(query, pagina, limite, rappresenta):
    """Conta gli stessi risultati filtrati letti dalla pagina, prima del limite."""
    righe = db.session.execute(
        query.add_columns(func.count().over()).offset((pagina - 1) * limite).limit(limite)
    ).all()
    # Una pagina oltre il limite resta vuota per i client precedenti.
    totale = righe[0][-1] if righe else (
        db.session.scalar(select(func.count()).select_from(query.order_by(None).subquery())) if pagina > 1 else 0
    )
    return {"elementi": [rappresenta(*riga[:-1]) for riga in righe], **_metadati(pagina, limite, totale)}


def _pagina_fasce(fasce, pagina):
    inizio = (pagina - 1) * PAGINA_SESSIONI
    return {"elementi": [_sessione(*riga) for riga in fasce[inizio:inizio + PAGINA_SESSIONI]],
            **_metadati(pagina, PAGINA_SESSIONI, len(fasce))}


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
        "modalita": visita.modalita,
        "durata_minuti": visita.durata_minuti,
        "capienza_predefinita": visita.capienza_predefinita,
    }


def categorie():
    query = select(Visita.categoria).distinct().order_by(Visita.categoria)
    return list(db.session.scalars(query))


def elenco_esperienze(*, pagina=1, ricerca="", categoria="", data=None, modalita="", dettagli=False):
    """Filtra il catalogo prima della paginazione."""
    query = select(Visita).order_by(func.lower(Visita.titolo), Visita.id)
    if ricerca:
        query = query.where(Visita.titolo.icontains(ricerca[:120], autoescape=True))
    if categoria:
        query = query.where(Visita.categoria == categoria)
    if modalita:
        query = query.where(Visita.modalita == _modalita(modalita))
    if data:
        inizio, fine = limiti_giorno(data)
        sessioni_del_giorno = select(Sessione.id).where(
            Sessione.visita_id == Visita.id,
            Sessione.ereditata.is_(False),
            Sessione.inizio_utc > servizi.ora_utc(),
            Sessione.inizio_utc >= inizio,
            Sessione.inizio_utc < fine,
        )
        query = query.where(sessioni_del_giorno.exists())
    risultato = pagina_query(query, pagina, PAGINA_ESPERIENZE, _esperienza)
    risultato["categorie"] = categorie()
    if dettagli:
        _aggiungi_prossimi_accessi(risultato["elementi"], data)
    return risultato


def _aggiungi_prossimi_accessi(esperienze, data):
    """Fornisce una fascia reale per card, privilegiando quelle ancora disponibili."""
    query = select(Sessione, servizi.posti_attivi_sessione()).options(joinedload(Sessione.visita)).where(
        Sessione.visita_id.in_([riga["id"] for riga in esperienze]),
        Sessione.ereditata.is_(False), Sessione.inizio_utc > servizi.ora_utc(),
    ).order_by(Sessione.inizio_utc, Sessione.id)
    if data:
        inizio, fine = limiti_giorno(data)
        query = query.where(Sessione.inizio_utc >= inizio, Sessione.inizio_utc < fine)
    prossime = {}
    for sessione, occupati in db.session.execute(query):
        attuale = prossime.get(sessione.visita_id)
        if attuale is None or (not attuale["disponibilita"] and occupati < sessione.capienza):
            prossime[sessione.visita_id] = _sessione(sessione, occupati)
    for esperienza in esperienze:
        esperienza["prossima"] = prossime.get(esperienza["id"])


def _modalita(valore):
    if valore not in ("autonoma", "guidata", "mostra"):
        raise ErroreApplicativo(400, "dati_non_validi", "Modalità di visita non valida.")
    return valore


def salva_esperienza(dati, visita_id=None):
    """Crea o modifica i campi condivisi dalle sessioni di una visita."""
    campi_testo = {"titolo": 120, "descrizione": 2000, "categoria": 60}
    campi_numerici = {"durata_minuti", "capienza_predefinita"}
    campi_creazione = {"modalita"} if visita_id is None else set()
    if not dati or dati.keys() - campi_testo.keys() - campi_numerici - campi_creazione:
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
            modalita = _modalita(dati.get("modalita", "autonoma"))
            if modalita == "mostra":
                raise ErroreApplicativo(400, "mostra_richiesta", "Crea la mostra dalla gestione della sala temporanea.")
            valori.setdefault("capienza_predefinita", 15 if modalita == "guidata" else 40)
            valori.setdefault("durata_minuti", 60 if modalita == "guidata" else 75)
            visita = Visita(modalita=modalita, **valori)
            db.session.add(visita)
            db.session.flush()
        else:
            visita = _carica(Visita, visita_id, "Visita")
            for campo, valore in valori.items():
                setattr(visita, campo, valore)
        if visita.modalita == "guidata" and visita.capienza_predefinita > 20:
            raise ErroreApplicativo(400, "capienza_guidata", "La capienza guidata massima è di 20 persone.")
        if visita.durata_minuti > museo.DURATA_MASSIMA or (visita.modalita == "autonoma" and not 60 <= visita.durata_minuti <= 90):
            raise ErroreApplicativo(400, "durata_non_valida", "Durata non valida per il tipo di visita.")
        return _esperienza(visita)


def _sessione(sessione, occupati, audioguide=0):
    guida = db.session.get(Guida, sessione.guida_id) if sessione.guida_id is not None else None
    return {
        **servizi.rappresenta_appuntamento_legacy(sessione, occupati),
        "visita_id": sessione.visita_id,
        "programmazione_id": sessione.programmazione_id,
        "modalita": sessione.visita.modalita,
        "durata_minuti": sessione.durata_minuti,
        "guida_id": sessione.guida_id,
        "guida": guida.nome if guida else None,
        "ereditata": sessione.ereditata,
        "audioguide": audioguide,
        "data_locale": data_locale(sessione.inizio_utc).isoformat(),
        "modificabile": sessione.inizio_utc > servizi.ora_utc(),
    }


def date_sessioni(visita_id):
    """Restituisce tutti i giorni futuri, compresi quelli con sessioni esaurite."""
    _carica(Visita, visita_id, "Visita")
    query = select(Sessione.inizio_utc).where(
        Sessione.visita_id == visita_id, Sessione.inizio_utc > servizi.ora_utc(), Sessione.ereditata.is_(False)
    )
    return sorted({data_locale(istante).isoformat() for istante in db.session.scalars(query)})



def _accessi_prenotabili(query, data):
    """Filtra la capienza nel database e verifica periodo e orari con le regole del museo."""
    occupati = servizi.posti_attivi_sessione()
    query = query.where(
        Sessione.inizio_utc > servizi.ora_utc(), Sessione.ereditata.is_(False),
        occupati < Sessione.capienza,
    )
    if data:
        inizio, fine = limiti_giorno(data)
        query = query.where(Sessione.inizio_utc >= inizio, Sessione.inizio_utc < fine)
    query = query.order_by(Sessione.inizio_utc, Sessione.id)
    risultati = []
    for sessione, riservati in db.session.execute(query):
        try:
            servizi.verifica_accesso_prenotabile(sessione, riservati, 1)
        except ErroreApplicativo:
            continue
        risultati.append((sessione, riservati))
    return risultati


def _fasce_prenotabili(visita_id, formula, mostra_id, sessione_mostra_id, data=None):
    """Restituisce le fasce valide, raggruppando le eventuali mostre per giorno a Roma."""
    visita = _carica(Visita, visita_id, "Visita")
    formula = formula or servizi.FORMULA_BASE[visita.modalita]
    if formula not in servizi.FORMULE or servizi.FORMULE[formula][1] != visita.modalita:
        raise ErroreApplicativo(400, "formula_non_valida", "La formula non corrisponde all’esperienza.")
    query = select(Sessione, servizi.posti_attivi_sessione()).join(Visita).options(joinedload(Sessione.visita))
    principali = _accessi_prenotabili(query.where(Sessione.visita_id == visita_id), data)
    if not servizi.FORMULE[formula][2]:
        return principali

    fissata = _carica(Sessione, sessione_mostra_id, "Sessione") if sessione_mostra_id else None
    if fissata:
        mostra_id = fissata.visita_id
    mostre = query.where(Visita.modalita == "mostra")
    if mostra_id:
        mostre = mostre.where(Sessione.visita_id == mostra_id)
    secondo_accesso = defaultdict(list)
    for mostra, _ in _accessi_prenotabili(mostre, data):
        giorno = data_locale(mostra.inizio_utc)
        if not fissata or giorno != data_locale(fissata.inizio_utc) or mostra.id == fissata.id:
            secondo_accesso[giorno].append(mostra)
    return [(accesso, occupati) for accesso, occupati in principali if any(
        servizi.abbinabili(accesso, mostra) for mostra in secondo_accesso[data_locale(accesso.inizio_utc)]
    )]


def date_prenotabili(visita_id, formula, mostra_id, sessione_mostra_id):
    """Fornisce in una sola risposta tutti i giorni da abilitare nel calendario."""
    return sorted({
        data_locale(sessione.inizio_utc).isoformat()
        for sessione, _ in _fasce_prenotabili(visita_id, formula, mostra_id, sessione_mostra_id)
    })


def sessioni_prenotabili(visita_id, formula, mostra_id, sessione_mostra_id, data, pagina):
    """Mostra le sole fasce valide per il giorno selezionato, con la paginazione esistente."""
    fasce = _fasce_prenotabili(visita_id, formula, mostra_id, sessione_mostra_id, data)
    return _pagina_fasce(fasce, pagina)


def elenco_sessioni(*, pagina=1, visita_id=None, data=None, periodo="future",
                    modalita="", guida_id=None, stato="", pubbliche=False):
    """Restituisce sessioni ordinate, con disponibilità calcolata per appuntamento."""
    if periodo not in {"future", "passate", "tutte"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Periodo non valido.")
    occupati = servizi.posti_attivi_sessione()
    audio = select(func.coalesce(func.sum(Prenotazione.audioguide), 0)).where(
        Prenotazione.sessione_id == Sessione.id, Prenotazione.annullata_il.is_(None)
    ).correlate(Sessione).scalar_subquery()
    query = select(Sessione, occupati, audio).join(Visita).options(joinedload(Sessione.visita))
    if pubbliche:
        query = query.where(Sessione.ereditata.is_(False), Sessione.inizio_utc > servizi.ora_utc())
    if modalita:
        query = query.where(Visita.modalita == _modalita(modalita))
    if guida_id is not None:
        query = query.where(Sessione.guida_id == guida_id)
    if stato == "disponibile":
        query = query.where(Sessione.ereditata.is_(False), occupati < Sessione.capienza,
                            Sessione.inizio_utc > servizi.ora_utc())
    elif stato == "esaurita":
        query = query.where(occupati >= Sessione.capienza)
    elif stato == "storica":
        query = query.where(Sessione.ereditata.is_(True))
    elif stato:
        raise ErroreApplicativo(400, "dati_non_validi", "Stato della sessione non valido.")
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
    return pagina_query(query, pagina, PAGINA_SESSIONI, _sessione)


def _dati_accesso(visita, dati, esistente=None):
    """Eredita i valori del tipo di visita quando l’amministratore li omette."""
    capienza = intero_positivo(
        dati.get("capienza", esistente.capienza if esistente else visita.capienza_predefinita), "capienza"
    )
    durata = intero_positivo(
        dati.get("durata_minuti", esistente.durata_minuti if esistente else visita.durata_minuti), "durata_minuti"
    )
    guida_id = dati.get("guida_id", esistente.guida_id if esistente else None)
    if guida_id is not None:
        guida_id = intero_positivo(guida_id, "guida_id")
    museo.verifica_programmabile(visita, capienza, durata, guida_id)
    return {"capienza": capienza, "durata_minuti": durata, "guida_id": guida_id}


def crea_sessione(dati):
    """Crea un singolo orario controllando sala e guida sotto lo stesso lock."""
    if dati.keys() - {"visita_id", "inizio_locale", "capienza", "durata_minuti", "guida_id"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per la sessione.")
    visita_id = intero_positivo(dati.get("visita_id"), "visita_id")
    inizio = servizi.interpreta_orario(dati)
    with servizi.transazione_scrittura():
        visita = _carica(Visita, visita_id, "Visita")
        valori = _dati_accesso(visita, dati)
        if inizio <= servizi.ora_utc():
            raise ErroreApplicativo(400, "dati_non_validi", "Inserisci una data futura.")
        if db.session.scalar(select(Sessione.id).where(Sessione.visita_id == visita_id, Sessione.inizio_utc == inizio)):
            raise ErroreApplicativo(409, "sessione_duplicata", "Una sessione esiste già a questo orario.")
        museo.verifica_orario(visita, inizio, valori["durata_minuti"], valori["guida_id"])
        sessione = Sessione(visita=visita, inizio_utc=inizio, **valori)
        db.session.add(sessione)
        db.session.flush()
        return _sessione(sessione, 0)


def modifica_sessione(sessione_id, dati):
    """Tutela gli accessi già venduti e verifica la nuova assegnazione."""
    if not dati or dati.keys() - {"inizio_locale", "capienza", "durata_minuti", "guida_id"}:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia orario, capienza, durata o guida.")
    with servizi.transazione_scrittura():
        sessione, occupati = servizi.sessione_con_disponibilita(sessione_id)
        valori = _dati_accesso(sessione.visita, dati, sessione)
        inizio = servizi.interpreta_orario(dati) if "inizio_locale" in dati else sessione.inizio_utc
        valori["inizio_utc"] = inizio
        servizi.verifica_modifica_sessione(sessione, occupati, valori)
        if occupati and valori["durata_minuti"] != sessione.durata_minuti:
            raise ErroreApplicativo(409, "visita_prenotata", "La durata di una sessione prenotata resta invariata.")
        verifica_apertura = (sessione.ereditata or inizio != sessione.inizio_utc
                             or valori["durata_minuti"] != sessione.durata_minuti)
        museo.verifica_orario(sessione.visita, inizio, valori["durata_minuti"], valori["guida_id"],
                              sessione_id, verifica_apertura=verifica_apertura)
        servizi.aggiorna_sessione(sessione, valori)
        sessione.ereditata = False
        return _sessione(sessione, occupati, audio_sessione(sessione_id))


def audio_sessione(sessione_id):
    """Conta i dispositivi richiesti per gli accessi attivi della sessione."""
    return db.session.scalar(select(func.coalesce(func.sum(Prenotazione.audioguide), 0)).where(
        Prenotazione.sessione_id == sessione_id, Prenotazione.annullata_il.is_(None)
    ))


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
        "durata_minuti": regola.durata_minuti,
        "guida_id": regola.guida_id,
        "modalita": regola.visita.modalita,
    }


def elenco_programmazioni(pagina):
    query = select(Programmazione).options(joinedload(Programmazione.visita)).order_by(Programmazione.id.desc())
    return pagina_query(query, pagina, PAGINA_PROGRAMMAZIONI, _regola)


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


def _valida_fasce(visita, accesso, istanti):
    """Condivide i controlli tra anteprima e generazione sotto lock."""
    futuri = [istante for istante in istanti if istante > servizi.ora_utc()]
    esistenti = set(db.session.scalars(select(Sessione.inizio_utc).where(
        Sessione.visita_id == visita.id, Sessione.inizio_utc.in_(futuri)
    )))
    durata, guida_id = accesso["durata_minuti"], accesso["guida_id"]
    nuove, problemi = [], []
    for istante in sorted(futuri):
        if istante in esistenti:
            continue
        try:
            museo.verifica_orario(visita, istante, durata, guida_id)
            if guida_id and nuove and istante - nuove[-1] < timedelta(minutes=durata):
                raise ErroreApplicativo(409, "guida_occupata", "Due fasce di questa regola si sovrappongono.")
        except ErroreApplicativo as errore:
            problemi.append((istante, errore))
        else:
            nuove.append(istante)
    return nuove, len(esistenti), len(istanti) - len(futuri), problemi


def materializza(regola, istanti):
    """Conferma tutte le fasce del lotto oppure conserva il calendario precedente."""
    accesso = _dati_accesso(regola.visita, {}, regola)
    nuove, presenti, trascorse, problemi = _valida_fasce(regola.visita, accesso, istanti)
    if problemi:
        istante, errore = problemi[0]
        raise ErroreApplicativo(errore.stato, errore.codice, _messaggio_fascia(istante, errore))
    if not nuove and not presenti:
        raise ErroreApplicativo(400, "nessuna_sessione", "Il periodo non produce sessioni future.")
    db.session.add_all(Sessione(
        visita_id=regola.visita_id, programmazione_id=regola.id, inizio_utc=istante, **accesso,
    ) for istante in nuove)
    return {"create": len(nuove), "gia_presenti": presenti, "trascorse": trascorse}


def _messaggio_fascia(istante, errore):
    etichetta = orari.etichetta_istante(istante)
    return str(errore) if str(errore).startswith(etichetta) else f"{etichetta}: {errore}"


def anteprima_programmazione(dati):
    """Simula la regola sul calendario corrente senza scrivere nuove sessioni."""
    regola_id = dati.pop("regola_id", None)
    if regola_id is None:
        esistente = None
        visita = _carica(Visita, dati.get("visita_id"), "Visita")
    else:
        esistente = _carica(Programmazione, regola_id, "Programmazione")
        visita = esistente.visita
    accesso = _dati_accesso(visita, dati, esistente)
    valori = valori_programmazione({**(_regola(esistente) if esistente else {}), **dati}, accesso["capienza"])
    istanti = orari_programmati(valori)
    nuove, presenti, trascorse, problemi = _valida_fasce(visita, accesso, istanti)
    return {
        "sessioni": [servizi.data_iso(istante) for istante in nuove],
        "gia_presenti": presenti, "trascorse": trascorse,
        "problemi": [_messaggio_fascia(istante, errore) for istante, errore in problemi],
    }


def salva_programmazione(dati, regola_id=None):
    """Una regola nuova genera le sessioni. Modificare la regola richiede poi una generazione esplicita."""
    ammessi = {
        "visita_id", "frequenza", "data_iniziale", "data_finale", "giorni_settimana",
        "giorno_mese", "fasce_orarie", "capienza", "durata_minuti", "guida_id",
    }
    if regola_id is not None:
        ammessi.remove("visita_id")
    if not dati or dati.keys() - ammessi:
        raise ErroreApplicativo(400, "dati_non_validi", "Invia i campi previsti per la programmazione.")
    with servizi.transazione_scrittura():
        if regola_id is None:
            visita = _carica(Visita, dati.get("visita_id"), "Visita")
            valori = valori_programmazione(dati, visita.capienza_predefinita)
            valori.update(_dati_accesso(visita, dati))
            regola = Programmazione(visita=visita, **valori)
            db.session.add(regola)
            db.session.flush()
            conteggi = materializza(regola, orari_programmati(valori))
            return {**_regola(regola), **conteggi}
        regola = _carica(Programmazione, regola_id, "Programmazione")
        valori = valori_programmazione({**_regola(regola), **dati}, regola.capienza)
        valori.update(_dati_accesso(regola.visita, dati, regola))
        nuove, presenti, _, problemi = _valida_fasce(regola.visita, valori, orari_programmati(valori))
        if problemi:
            istante, errore = problemi[0]
            raise ErroreApplicativo(errore.stato, errore.codice, _messaggio_fascia(istante, errore))
        if not nuove and not presenti:
            raise ErroreApplicativo(400, "nessuna_sessione", "Il periodo non produce sessioni future.")
        for campo, valore in valori.items():
            setattr(regola, campo, valore)
        return _regola(regola)


def rigenera_programmazione(regola_id):
    """Usa la regola corrente per aggiungere orari futuri mancanti."""
    with servizi.transazione_scrittura():
        regola = _carica(Programmazione, regola_id, "Programmazione")
        valori = valori_programmazione(_regola(regola), regola.capienza)
        return materializza(regola, orari_programmati(valori))


def _accessi_del_giorno(data, *modalita):
    inizio, fine = limiti_giorno(data)
    query = (
        select(Sessione, servizi.posti_attivi_sessione())
        .join(Visita).options(joinedload(Sessione.visita))
        .where(Visita.modalita.in_(modalita), Sessione.inizio_utc >= inizio,
               Sessione.inizio_utc < fine, Sessione.ereditata.is_(False))
        .order_by(Sessione.inizio_utc, Sessione.id)
    )
    return list(db.session.execute(query))


def abbinamenti(sessione_id):
    """Dal museo cerca le mostre successive, da una mostra gli accessi precedenti."""
    origine, occupati_origine = servizi.sessione_con_disponibilita(sessione_id)
    inverso = origine.visita.modalita == "mostra"
    modalita = ("autonoma", "guidata") if inverso else ("mostra",)
    righe = _accessi_del_giorno(data_locale(origine.inizio_utc).isoformat(), *modalita)
    compatibili = []
    for candidata, occupati in righe:
        coppia = (candidata, origine, occupati, occupati_origine) if inverso else (
            origine, candidata, occupati_origine, occupati,
        )
        if servizi.coppia_prenotabile(*coppia):
            compatibili.append(_sessione(candidata, occupati))
    return compatibili


def sessioni_per_mostra(visita_id, mostra_id, data, pagina):
    """Filtra le fasce del museo per la mostra scelta senza fissare il secondo orario."""
    visita = _carica(Visita, visita_id, "Visita")
    esposizione = _carica(Visita, mostra_id, "Mostra")
    if visita.modalita == "mostra" or esposizione.modalita != "mostra":
        raise ErroreApplicativo(400, "formula_non_valida", "Scegli una visita al museo e una mostra.")
    mostre = [(s, occupati) for s, occupati in _accessi_del_giorno(data, "mostra") if s.visita_id == mostra_id]
    compatibili = [
        (s, occupati) for s, occupati in _accessi_del_giorno(data, visita.modalita)
        if s.visita_id == visita_id and any(servizi.coppia_prenotabile(s, m, occupati, om) for m, om in mostre)
    ]
    return _pagina_fasce(compatibili, pagina)


def catalogo_del_giorno(data, pagina, modalita):
    """Espone le tariffe applicabili agli orari del giorno senza aprire una card."""
    risultato = elenco_sessioni(pagina=pagina, data=data, modalita=modalita, pubbliche=True)
    mostre = _accessi_del_giorno(data, "mostra")
    identificativi = [riga["id"] for riga in risultato["elementi"]]
    accessi = db.session.scalars(
        select(Sessione).options(joinedload(Sessione.visita)).where(Sessione.id.in_(identificativi))
    )
    per_id = {sessione.id: sessione for sessione in accessi}
    for dati in risultato["elementi"]:
        accesso = per_id[dati["id"]]
        abbinabile = dati["disponibilita"] > 0 and any(
            servizi.coppia_prenotabile(accesso, mostra, accesso.capienza - dati["disponibilita"], occupati)
            for mostra, occupati in mostre
        )
        dati["formule_applicabili"] = [
            codice for codice, (_, tipo, combinata, _) in servizi.FORMULE.items()
            if tipo == accesso.visita.modalita and (abbinabile or not combinata)
        ]
    return risultato


def prenotazioni_filtrate(*, pagina, da=None, a=None, formula=None, sessione_id=None, stato=None, ricerca="", economica=True):
    """Filtra per data dell’accesso principale e per tutte le componenti del pacchetto."""
    query = select(Prenotazione).options(selectinload(Prenotazione.righe_tariffarie))
    query = query.join(Sessione, Sessione.id == Prenotazione.sessione_id)
    ricerca = ricerca.strip()[:254].casefold()
    if ricerca:
        query = query.where(
            func.casefold(Prenotazione.nome).contains(ricerca, autoescape=True)
            | func.casefold(Prenotazione.email).contains(ricerca, autoescape=True)
        )
    if da:
        query = query.where(Sessione.inizio_utc >= limiti_giorno(da)[0])
    if a:
        query = query.where(Sessione.inizio_utc < limiti_giorno(a)[1])
    if formula:
        if formula not in servizi.FORMULE and formula != "storica":
            raise ErroreApplicativo(400, "formula_non_valida", "Formula non valida.")
        query = query.where(Prenotazione.formula == formula)
    if sessione_id is not None:
        query = query.where(servizi.prenotazioni_della_sessione(sessione_id))
    if stato == "attiva":
        query = query.where(Prenotazione.annullata_il.is_(None))
    elif stato == "annullata":
        query = query.where(Prenotazione.annullata_il.is_not(None))
    elif stato:
        raise ErroreApplicativo(400, "dati_non_validi", "Stato della prenotazione non valido.")
    query = query.order_by(Sessione.inizio_utc.desc(), Prenotazione.id.desc())
    return pagina_query(query, pagina, PAGINA_SESSIONI, lambda p: servizi.rappresenta_prenotazione(p, economica=economica))


def audioguide_giorno(data):
    """Indica i dispositivi da preparare per ciascun ingresso della giornata."""
    inizio, fine = limiti_giorno(data)
    query = (
        select(Sessione.id, Sessione.inizio_utc, Visita.titolo, func.sum(Prenotazione.audioguide))
        .join(Visita).join(Prenotazione, Prenotazione.sessione_id == Sessione.id)
        .where(Sessione.inizio_utc >= inizio, Sessione.inizio_utc < fine,
               Prenotazione.annullata_il.is_(None), Prenotazione.audioguide > 0)
        .group_by(Sessione.id, Sessione.inizio_utc, Visita.titolo).order_by(Sessione.inizio_utc)
    )
    righe = [
        {"sessione_id": identificativo, "inizio_utc": servizi.data_iso(istante), "titolo": titolo, "audioguide": totale}
        for identificativo, istante, titolo, totale in db.session.execute(query)
    ]
    return {"data": data, "totale": sum(riga["audioguide"] for riga in righe), "sessioni": righe}

def appuntamenti_personali(guida_id, periodo):
    """Proietta solo gli impegni della guida autenticata e i conteggi aggregati."""
    adesso = servizi.ora_utc()
    oggi = data_locale(adesso)
    query = select(Sessione, servizi.posti_attivi_sessione()).options(joinedload(Sessione.visita))
    query = query.where(Sessione.guida_id == guida_id)
    if periodo == "storico":
        query = query.where(Sessione.inizio_utc <= adesso).order_by(Sessione.inizio_utc.desc(), Sessione.id)
    elif periodo in {"oggi", "7", "30"}:
        inizio, fine = limiti_giorno(oggi.isoformat())
        if periodo != "oggi":
            _, fine = limiti_giorno((oggi + timedelta(days=int(periodo) - 1)).isoformat())
            inizio = adesso
        query = query.where(Sessione.inizio_utc >= inizio, Sessione.inizio_utc < fine)
        query = query.order_by(Sessione.inizio_utc, Sessione.id)
    else:
        raise ErroreApplicativo(400, "periodo_non_valido", "Scegli un periodo previsto.")
    appuntamenti = [
        {**servizi.dettaglio_accesso(s), "fine_utc": servizi.data_iso(s.inizio_utc + timedelta(minutes=s.durata_minuti)),
         "capienza": s.capienza, "partecipanti": posti, "disponibilita": s.capienza - posti}
        for s, posti in db.session.execute(query)
    ]
    return {"appuntamenti": appuntamenti, "visite": len(appuntamenti),
            "partecipanti": sum(voce["partecipanti"] for voce in appuntamenti)}
