"""Dataset fittizio di Museo Atlante, caricato solo con un comando esplicito."""

from secrets import token_urlsafe
from collections import defaultdict
from datetime import time, timedelta
from random import Random

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from . import museo, orari, pianificazione, servizi, tariffe
from .feedback import termine_accessi
from .modelli import (
    CAMPI_PUNTEGGIO, Feedback, Guida, MostraTemporanea, Prenotazione, Programmazione,
    RichiestaInformazioni, Sessione, Visita, db,
)

PREFISSO_DEMO = "atlante-demo-v2-"
PREFISSO_PRECEDENTE = "atlante-demo-v1-"
MARCATORE = PREFISSO_DEMO + "collezione"
SEME = 22032
ARCHIVIO_DEMO = "atlante-demo-v3-archivio"
MARCA_RESET = "reset-v1-"

# Titolo, tema, durata indicativa e capienza predefinita.
ESPERIENZE = (
    ("Le grandi esplorazioni oceaniche", "Esplorazioni", 75, 36,
     "Dai portolani alle rotte oceaniche, esploriamo come carte, venti e scali hanno orientato i viaggi tra Atlantico e Indiano."),
    ("Genova e le repubbliche marinare", "Storia marittima", 75, 40,
     "La Genova portuale si confronta con Venezia, Pisa e Amalfi, tra reti di mercanti, scambi e rivalità nel Mediterraneo medievale."),
    ("La scienza della navigazione", "Scienza", 65, 24,
     "Dal punto stimato alla determinazione della longitudine, una lettura guidata degli strumenti e dei problemi di chi si orientava in mare."),
    ("Le mappe che hanno cambiato il mondo", "Cartografia", 60, 30,
     "Portolani, globi e proiezioni aiutano a capire che cosa una carta rende visibile e quali informazioni lascia fuori dal foglio."),
    ("Navi e tecnologie del futuro", "Cantieristica", 70, 38,
     "Dalla propulsione elettrica ai materiali leggeri, un percorso sui compromessi tra autonomia, consumi, sicurezza e sostenibilità."),
    ("Il Mediterraneo attraverso i secoli", "Storia marittima", 80, 48,
     "Anfore, merci e carte collegano porti diversi nel tempo. La visita segue gli scambi mediterranei dall’antichità all’età moderna."),
    ("L’arte di costruire una nave", "Cantieristica", 65, 22,
     "Chiglia, ordinate, fasciame e cantiere. I modelli spiegano come nasce uno scafo di legno e che cosa cambia nelle costruzioni in acciaio."),
    ("Strumenti nautici e astronomia", "Scienza", 55, 18,
     "Come si usa l’orizzonte per trovare la propria posizione? Confrontiamo bussola, sestante e osservazione delle stelle."),
    ("Le rotte commerciali della storia", "Storia marittima", 70, 32,
     "Seguiamo il viaggio delle merci tra scali, magazzini e grandi empori, osservando il ruolo dei porti genovesi e mediterranei."),
    ("Il futuro degli oceani", "Scienza", 60, 50,
     "Una visita dedicata agli strumenti con cui studiamo gli oceani e alle scelte che riguardano il loro uso e la loro tutela."),
    ("Tra fari e approdi", "Navigazione", 50, 20,
     "Lanterne, segnali costieri e carte d’approccio mostrano come i naviganti riconoscono la costa e pianificano l’ingresso in porto."),
    ("Atlanti, confini e potere", "Cartografia", 75, 28,
     "Confrontiamo carte di epoche diverse per leggere nomi, confini, rotte e le ragioni di chi decideva come rappresentarli."),
    ("Diari di bordo e vita in navigazione", "Esplorazioni", 55, 26,
     "Ritmi, turni, provviste e strumenti emergono dalla lettura di esempi di giornali di bordo e dalla visita ai modelli navali."),
    ("Venti, correnti e traversate", "Navigazione", 60, 34,
     "Alisei, correnti e stagioni cambiano il modo di pianificare una traversata. La visita segue le decisioni prese in mare e a terra."),
)

MOSTRE = (
    ("Tracce sull’acqua", "Rotte e approdi raccontati attraverso carte, incisioni e modelli."),
    ("Il mare in bottiglia", "Modelli in miniatura e materiali attraverso cui si conserva la memoria delle navi."),
    ("Una città, molti porti", "Trasformazioni del fronte marittimo, dai moli storici alla logistica contemporanea."),
)


def _orario(giorno, fascia):
    return servizi.interpreta_orario({"inizio_locale": f"{giorno}T{fascia}"})


def _programma(visita, dati, capienza, durata, guida=None, *, include_storico=False):
    """Genera sessioni demo con lo stesso controllo usato dal gestionale."""
    valori = pianificazione.valori_programmazione(dati, capienza)
    regola = Programmazione(visita=visita, durata_minuti=durata, guida_id=guida.id if guida else None, **valori)
    db.session.add(regola)
    db.session.flush()
    istanti = pianificazione.orari_programmati(valori)
    if not include_storico:
        pianificazione.materializza(regola, istanti)
        return
    # Anche le fasce passate devono rispettare apertura, periodo espositivo e turni.
    for istante in istanti:
        museo.verifica_orario(visita, istante, durata, regola.guida_id)
        db.session.add(Sessione(visita=visita, programmazione_id=regola.id, inizio_utc=istante,
                               capienza=capienza, durata_minuti=durata, guida_id=regola.guida_id))


def _tipo_guidato(indice, contenuto):
    """Riusa i tipi tematici del seed precedente senza sovrascriverne il contenuto."""
    codice = f"{PREFISSO_PRECEDENTE}{indice:02d}"
    visita = db.session.scalar(select(Visita).where(Visita.codice_demo == codice))
    if visita:
        return visita
    titolo, categoria, durata, _, descrizione = contenuto
    visita = Visita(
        titolo=titolo, descrizione=descrizione, categoria=categoria, modalita="guidata",
        durata_minuti=durata, capienza_predefinita=15, codice_demo=f"{PREFISSO_DEMO}{indice:02d}",
    )
    db.session.add(visita)
    db.session.flush()
    return visita


def _compatibile(giorno, fascia, durata, modalita):
    try:
        orari.verifica_apertura(_orario(giorno, fascia), durata, modalita)
        return True
    except servizi.ErroreApplicativo:
        return False


def _giorni_compatibili(inizio, giorni, fasce, durata, modalita):
    for scarto in range(giorni):
        giorno = inizio + timedelta(days=scarto)
        disponibili = [fascia for fascia in fasce if _compatibile(giorno, fascia, durata, modalita)]
        if disponibili:
            yield giorno, disponibili


def _demo_mensile(inizio, fascia, durata):
    """Sceglie un giorno del mese compatibile in tre mesi consecutivi."""
    for scarto in range(45):
        giorno = inizio + timedelta(days=scarto)
        if giorno.day > 28:
            continue
        mesi = [divmod(giorno.year * 12 + giorno.month - 1 + offset, 12) for offset in range(3)]
        date = [giorno.replace(year=anno, month=mese + 1) for anno, mese in mesi]
        if all(_compatibile(data, fascia, durata, "guidata") for data in date):
            return {"frequenza": "mensile", "data_iniziale": date[0].isoformat(),
                    "data_finale": date[-1].isoformat(), "giorno_mese": giorno.day, "fasce_orarie": [fascia]}
    raise servizi.ErroreApplicativo(400, "demo_orari", "Gli orari configurati non permettono la ricorrenza mensile demo.")


def _crea_collezione_e_guide(guide_conservate=()):
    guide = [guida for guida in guide_conservate if guida.attiva]
    nomi_in_uso = {guida.nome for guida in guide_conservate}
    for nome in ("Ada Riva", "Elio Marino", "Lea Vento", "Neri Costa", "Iris Velieri",
                 "Marta Rada", "Rita Selva", "Leo Piana", "Gaia Fonti", "Milo Riva"):
        if len(guide) >= 5:
            break
        if nome not in nomi_in_uso:
            guide.append(Guida(nome=nome))
    # I nomi servono solo a evitare omonimie, mai ad assegnare un account.
    indice = 1
    while len(guide) < 5:
        nome = f"Guida dimostrativa {indice}"
        if nome not in nomi_in_uso:
            guide.append(Guida(nome=nome))
        indice += 1
    collezione = Visita(
        titolo="Collezione permanente", descrizione="Esplora in autonomia carte nautiche, modelli navali e strumenti di bordo.",
        categoria="Collezione permanente", modalita="autonoma", capienza_predefinita=40,
        durata_minuti=75, codice_demo=MARCATORE,
    )
    db.session.add_all([collezione, *guide])
    db.session.flush()
    return collezione, guide


def _crea_calendario(oggi, giorno_storico):
    collezione, guide = _crea_collezione_e_guide()
    settimana = orari.settimana()
    fasce_base = ["11:00", "14:00", "16:00"]
    ingressi = 0
    for scarto in range(1, 15):
        giorno = oggi + timedelta(days=scarto)
        apertura = settimana[giorno.isoweekday()].apertura
        fasce = sorted({fascia for fascia in [apertura, *fasce_base] if fascia and _compatibile(giorno, fascia, 75, "autonoma")})
        if fasce:
            _programma(collezione, {"data_iniziale": giorno.isoformat(), "fasce_orarie": fasce}, 40, 75)
            ingressi += 1
        if ingressi == 12:
            break
    for scarto in range(1, 10):
        giorno = giorno_storico - timedelta(days=scarto)
        apertura = settimana[giorno.isoweekday()].apertura
        if apertura and scarto in (2, 3, 5, 6, 8, 9):
            db.session.add(Sessione(visita=collezione, inizio_utc=_orario(giorno, apertura), capienza=40, durata_minuti=75))

    for indice, contenuto in enumerate(ESPERIENZE):
        visita = _tipo_guidato(indice, contenuto)
        guida = guide[indice % len(guide)]
        fascia = ["10:05", "11:55", "13:45"][indice // len(guide)]
        capienza = 15 + indice % 6
        durata = 50 + 10 * (indice % 4)
        inizio = oggi + timedelta(days=1 + indice % 4)
        compatibili = list(_giorni_compatibili(inizio, 14, [fascia], durata, "guidata"))
        if not compatibili:
            raise servizi.ErroreApplicativo(400, "demo_orari", "Gli orari configurati non permettono le visite guidate demo.")
        giorno, _ = compatibili[0]
        dati = {"data_iniziale": giorno.isoformat(), "fasce_orarie": [fascia]}
        if indice < 5:
            for giorno, _ in compatibili[:9:4]:
                _programma(visita, {**dati, "data_iniziale": giorno.isoformat()}, capienza, durata, guida)
        elif indice < 10:
            _programma(visita, {
                **dati, "frequenza": "settimanale", "data_finale": (giorno + timedelta(days=14)).isoformat(),
                "giorni_settimana": [giorno.isoweekday()],
            }, capienza, durata, guida)
        else:
            _programma(visita, _demo_mensile(inizio, fascia, durata), capienza, durata, guida)


def _crea_mostra(contenuto, codice, inizio, fine, adesso, *, programma_vecchio=True):
    """Crea un esemplare demo nel periodo libero e rispetta gli orari del museo."""
    museo.verifica_periodo_mostra(inizio, fine)
    titolo, descrizione = contenuto
    visita = Visita(
        titolo=titolo, descrizione=descrizione, categoria="Mostre temporanee", modalita="mostra",
        capienza_predefinita=20, durata_minuti=60, codice_demo=codice,
    )
    db.session.add(MostraTemporanea(visita=visita, data_inizio=inizio, data_fine=fine))
    db.session.flush()
    if not programma_vecchio:
        return visita
    giorni = list(_giorni_compatibili(inizio, (fine - inizio).days + 1, ["11:30", "17:45"], 60, "mostra"))
    for giorno, fasce in giorni[:10:2]:
        prossime = [fascia for fascia in fasce if _orario(giorno, fascia) > adesso]
        passate = [fascia for fascia in fasce if fascia not in prossime]
        if prossime:
            _programma(visita, {"data_iniziale": giorno.isoformat(), "fasce_orarie": prossime}, 20, 60)
        for fascia in passate:
            db.session.add(Sessione(visita=visita, inizio_utc=_orario(giorno, fascia), capienza=20, durata_minuti=60))


def _completa_mostre(oggi, adesso):
    """Trova spazio nel calendario senza cambiare i periodi già registrati."""
    esistenti = list(db.session.scalars(select(MostraTemporanea).order_by(MostraTemporanea.data_inizio)))
    stati = {museo.stato_mostra(mostra, oggi) for mostra in esistenti}
    fine = oggi - timedelta(days=1)
    for mostra in reversed(esistenti):
        if mostra.data_inizio <= fine and mostra.data_fine >= fine - timedelta(days=13):
            fine = mostra.data_inizio - timedelta(days=1)
    _crea_mostra(MOSTRE[1], ARCHIVIO_DEMO, fine - timedelta(days=13), fine, adesso)

    fine_attuale = oggi
    if "in_corso" not in stati:
        fine_attuale = oggi + timedelta(days=13)
        futura = next((m for m in esistenti if m.data_inizio > oggi), None)
        if futura:
            fine_attuale = min(fine_attuale, futura.data_inizio - timedelta(days=1))
        _crea_mostra(MOSTRE[0], "atlante-demo-v3-corso", oggi, fine_attuale, adesso)

    if "prossima" not in stati:
        ultima = max((mostra.data_fine for mostra in esistenti), default=oggi)
        inizio = max(fine_attuale, ultima) + timedelta(days=1)
        _crea_mostra(MOSTRE[2], "atlante-demo-v3-prossima", inizio, inizio + timedelta(days=13), adesso)


def _tariffe_demo(posti, modalita, indice):
    """Alterna biglietti singoli, famiglie e gruppi misti senza dati di idoneità personali."""
    if modalita == "mostra":
        return {"intero": posti}
    if posti >= 8:
        return {"famiglia": 2, "studente": posti - 8}
    if posti >= 4 and indice % 4 == 0:
        return {"famiglia": 1, "studente": posti - 4}
    if posti >= 3 and indice % 2:
        minore = "bambini" if indice % 4 == 1 else "junior"
        return {"intero": posti - 3, "over65": 1, minore: 1, "gratuito": 1}
    categoria = ("gratuito", "studente", "over65")[indice % 3]
    return {categoria: posti}


def _prenotazione_demo(sessione, posti, numero, adesso, casuale, voci, *, mostra=None,
                       annullata=False, prefisso="", gratuito=False, quantita=None):
    modalita = sessione.visita.modalita
    formula = servizi.FORMULA_BASE[modalita]
    if mostra:
        formula = "autonomo_mostra" if modalita == "autonoma" else "guidato_mostra"
    audio = casuale.randint(0, posti) if modalita == "autonoma" and not gratuito else 0
    riferimento = min(sessione.inizio_utc, adesso) - timedelta(days=casuale.randint(2, 12))
    if prefisso != "-definitivo-":
        # Mantiene la distribuzione del seed preesistente, separata dal codice sicuro.
        casuale.randbytes(16)
    codice = token_urlsafe(16)
    if quantita is None:
        quantita = {"gratuito": posti} if gratuito else _tariffe_demo(posti, modalita, numero)
    dati = {"posti": posti, "quantita_tariffe": quantita, "accompagnamento": True}
    servizi.verifica_accompagnamento(quantita, posti, dati["accompagnamento"])
    servizi._partecipanti(dati)
    if mostra and not servizi.abbinabili(sessione, mostra):
        raise servizi.ErroreApplicativo(400, "fasce_incompatibili", "Abbinamento dimostrativo incompatibile.")
    riepilogo = tariffe.importi(voci, formula, posti, audio, quantita)
    righe = servizi.righe_da_riepilogo(riepilogo)
    del riepilogo["dettaglio_tariffe"]
    return Prenotazione(
        sessione_id=sessione.id, sessione_mostra_id=mostra.id if mostra else None,
        nome=f"Visitatore demo {numero:03d}", email=f"visitatore{prefisso}{numero:03d}@example.com",
        posti=posti, formula=formula, audioguide=audio, righe_tariffarie=righe, **riepilogo,
        codice_hash=servizi.hash_codice(codice), creata_il=riferimento,
        annullata_il=riferimento + timedelta(days=1) if annullata else None,
    )


def _aggiunte_biglietteria(collezione, adesso):
    """Crea pochi esempi su un dataset precedente, con gli ordini originali intatti."""
    oggi = servizi.data_locale(adesso)
    esistenti = set(db.session.scalars(select(Sessione.inizio_utc).where(Sessione.visita_id == collezione.id)))
    settimana = orari.settimana()
    voci = tariffe.voci_correnti()
    for scarto in range(1, 15):
        giorno = oggi + timedelta(days=scarto)
        apertura = settimana[giorno.isoweekday()].apertura
        for fascia in (apertura, "11:20", "14:20", "16:20"):
            if not fascia or not _compatibile(giorno, fascia, 75, "autonoma"):
                continue
            inizio = _orario(giorno, fascia)
            if inizio in esistenti:
                continue
            accesso = Sessione(visita=collezione, inizio_utc=inizio, capienza=40, durata_minuti=75)
            db.session.add(accesso)
            db.session.flush()
            casuale = Random(SEME + 1)
            for numero, posti, annullata in ((3, 10, False), (4, 6, False), (6, 1, True)):
                db.session.add(_prenotazione_demo(
                    accesso, posti, numero, adesso, casuale, voci, annullata=annullata, prefisso="-tariffe-",
                ))
            return 3
    raise servizi.ErroreApplicativo(400, "demo_orari", "Gli orari configurati non permettono la biglietteria demo.")


def _inserisci_prenotazioni(sessioni, adesso, casuale, *, definitive=False):
    """Distribuisce gruppi, pacchetti e annullamenti rispettando entrambe le capienze."""
    voci = tariffe.voci_correnti()
    ids = [sessione.id for sessione in sessioni]
    occupati = defaultdict(int, db.session.execute(
        select(Sessione.id, servizi.posti_attivi_sessione()).where(Sessione.id.in_(ids))
    ).all())
    prenotazioni = []
    mostre = defaultdict(list)
    for accesso in sessioni:
        if accesso.visita.modalita == "mostra":
            mostre[servizi.data_locale(accesso.inizio_utc)].append(accesso)
    riservate = _fasce_da_lasciare_libere(sessioni, mostre, adesso) if definitive else set()
    abbinate = {"autonoma": 0, "guidata": 0}

    def residui(sessione):
        return sessione.capienza - occupati[sessione.id]

    def aggiungi(sessione, posti, *, mostra=None, annullata=False, gratuito=False):
        prenotazioni.append(_prenotazione_demo(
            sessione, posti, len(prenotazioni) + 1, adesso, casuale, voci, mostra=mostra, annullata=annullata, gratuito=gratuito,
            prefisso="-definitivo-" if definitive else "",
        ))
        if not annullata:
            occupati[sessione.id] += posti
            if mostra:
                occupati[mostra.id] += posti

    for sessione in sessioni:
        modalita = sessione.visita.modalita
        if ((not definitive and sessione.inizio_utc <= adesso) or sessione.id in riservate
                or modalita not in abbinate or abbinate[modalita] >= (55 if definitive else 10) or residui(sessione) <= 0):
            continue
        giorno = servizi.data_locale(sessione.inizio_utc)
        mostra = next((s for s in mostre[giorno] if s.id not in riservate and residui(s) >= 3
                       and servizi.abbinabili(sessione, s)), None)
        if mostra:
            aggiungi(sessione, min(5, residui(mostra), residui(sessione)), mostra=mostra)
            abbinate[modalita] += 1

    for indice, sessione in enumerate(sessioni):
        if sessione.id in riservate:
            continue
        if indice % 17 in (1, 2):
            rimanenti = residui(sessione) - (indice % 17 == 2)
            while rimanenti > 0:
                posti = min(10, rimanenti)
                aggiungi(sessione, posti)
                rimanenti -= posti
        elif indice % 7 and residui(sessione) > 0:
            aggiungi(sessione, casuale.randint(1, min(8, residui(sessione))))
        fine_settimana = servizi.data_locale(sessione.inizio_utc).isoweekday() >= 6
        if definitive and indice % 7 and residui(sessione) > 0 and (fine_settimana or casuale.random() < .25):
            aggiungi(sessione, casuale.randint(1, min(10 if fine_settimana else 6, residui(sessione))))
        if (casuale.random() < .14 if definitive else indice % 7 == 3):
            aggiungi(sessione, min(sessione.capienza, casuale.randint(1, 6)) if definitive else 2, annullata=True)

    if definitive:
        oggi = servizi.data_locale(adesso)
        giornata = [s for s in sessioni if servizi.data_locale(s.inizio_utc) == oggi]
        if giornata and not any(occupati[s.id] for s in giornata):
            aggiungi(giornata[0], 1)

    # Un ingresso gratuito senza audioguida è sempre riconoscibile nelle prove.
    libera = next((s for s in sessioni if s.visita.modalita == "autonoma"
                   and s.inizio_utc > adesso and s.id not in riservate and residui(s) > 0), None)
    if libera:
        aggiungi(libera, 1, gratuito=True)
    db.session.add_all(prenotazioni)
    return len(prenotazioni)


def _esempi_combinati_demo(adesso):
    """Completa anche un dataset esistente prima che scadano le fasce compatibili."""
    query = select(Sessione, servizi.posti_attivi_sessione()).join(Visita).where(
        Visita.codice_demo.is_not(None), Sessione.ereditata.is_(False), Sessione.inizio_utc > adesso,
    ).order_by(Sessione.inizio_utc, Sessione.id)
    righe = list(db.session.execute(query))
    occupati = {s.id: n for s, n in righe}
    mostre = [s for s, _ in righe if s.visita.modalita == "mostra"]
    voci = tariffe.voci_correnti()
    totale = 0
    esempi = (
        ("autonoma", {"famiglia": 2, "studente": 1}),
        ("guidata", {"famiglia": 2}),
        ("autonoma", {"famiglia": 1, "intero": 1, "bambini": 1, "gratuito": 1}),
    )
    for indice, (modalita, quantita) in enumerate(esempi, start=1):
        posti = tariffe.persone_totali(quantita)
        if db.session.scalar(select(Prenotazione.id).where(
            Prenotazione.email == f"visitatore-combinati-{indice:03d}@example.com",
        ).limit(1)) is not None:
            continue
        coppia = next((
            (museo, mostra) for museo, _ in righe if museo.visita.modalita == modalita
            and museo.capienza - occupati[museo.id] >= posti
            for mostra in mostre if mostra.capienza - occupati[mostra.id] >= posti
            and servizi.coppia_prenotabile(museo, mostra, occupati[museo.id], occupati[mostra.id])
        ), None)
        if coppia:
            museo, mostra = coppia
            db.session.add(_prenotazione_demo(
                museo, posti, indice, adesso, Random(SEME + 10 + indice), voci,
                mostra=mostra, prefisso="-combinati-", quantita=quantita,
            ))
            occupati[museo.id] += posti
            occupati[mostra.id] += posti
            totale += 1
    return totale


def _richieste_demo(adesso, numero=4):
    """Completa anche i vecchi dataset senza riscrivere richieste già gestite."""
    esempi = (
        ("generali", "È possibile ritirare l’audioguida in biglietteria?"),
        ("gruppi", "Vorremmo organizzare una visita per la nostra classe."),
        ("privati", "Vorrei informazioni sulla disponibilità per un evento privato."),
        ("altro", "Vorrei sapere come consultare il programma delle mostre."),
    )
    inserite = 0
    for indice in range(1, numero + 1):
        categoria, messaggio = esempi[(indice - 1) % len(esempi)]
        codice = f"atlante-contatto-{indice}"
        if db.session.scalar(select(RichiestaInformazioni.id).where(RichiestaInformazioni.codice_demo == codice)):
            continue
        ricevuta = adesso - timedelta(days=indice)
        db.session.add(RichiestaInformazioni(
            nome=f"Referente demo {indice}", email=f"richiesta{indice}@example.com",
            categoria=categoria, messaggio=messaggio, creata_il=ricevuta,
            gestita_il=ricevuta + timedelta(hours=2) if indice % 2 == 0 else None,
            codice_demo=codice,
        ))
        inserite += 1
    return inserite


@click.command("seed-demo")
@with_appcontext
def carica_demo():
    """Inserisce manualmente una simulazione ripetibile, senza sovrascrivere record."""
    try:
        with servizi.transazione_scrittura():
            adesso = servizi.ora_utc()
            definitivo = db.session.scalar(select(RichiestaInformazioni.id).where(
                RichiestaInformazioni.codice_demo.startswith(MARCA_RESET),
            ).limit(1))
            if definitivo is not None:
                click.echo("Dataset definitivo già presente. Usa reset-demo per rigenerarlo.")
                return
            aggiunte = _richieste_demo(adesso)
            oggi = servizi.data_locale(adesso)
            collezione = db.session.scalar(select(Visita).where(Visita.codice_demo == MARCATORE))
            if collezione is not None:
                if db.session.scalar(select(Visita.id).where(Visita.codice_demo == ARCHIVIO_DEMO)) is not None:
                    totale = _esempi_combinati_demo(adesso)
                    click.echo(f"Dataset Museo Atlante già presente. Esempi combinati aggiunti: {totale}. "
                               f"Richieste informazioni aggiunte: {aggiunte}.")
                    return
                _completa_mostre(oggi, adesso)
                totale = _aggiunte_biglietteria(collezione, adesso)
                click.echo(f"Dataset Museo Atlante aggiornato. Prenotazioni tariffarie aggiunte: {totale}. "
                           f"Richieste informazioni aggiunte: {aggiunte}.")
                return

            prima_sessione = db.session.scalar(select(db.func.coalesce(db.func.max(Sessione.id), 0)))
            _crea_calendario(oggi, oggi)
            _completa_mostre(oggi, adesso)
            sessioni = list(db.session.scalars(
                select(Sessione).where(Sessione.id > prima_sessione).order_by(Sessione.inizio_utc, Sessione.id)
            ))
            totale = _esempi_combinati_demo(adesso)
            db.session.flush()
            totale += _inserisci_prenotazioni(sessioni, adesso, Random(SEME))
            future = sum(sessione.inizio_utc > adesso for sessione in sessioni)
    except servizi.ErroreApplicativo as errore:
        raise click.ClickException(str(errore)) from errore
    click.echo(f"Demo caricata: 14 visite guidate, calendario mostre, {future} sessioni future, "
               f"{len(sessioni) - future} storiche, {totale} prenotazioni e {aggiunte} richieste informazioni.")


def _fasce_da_lasciare_libere(sessioni, mostre, adesso):
    """Riserva una coppia con almeno otto posti per ogni formula combinata."""
    oggi = servizi.data_locale(adesso)
    termine = oggi + timedelta(days=7)
    libere = set()
    for modalita in ("autonoma", "guidata"):
        coppia = next((
            (accesso, mostra) for accesso in sessioni
            if accesso.visita.modalita == modalita and accesso.inizio_utc > adesso and accesso.capienza >= 8
            and oggi < servizi.data_locale(accesso.inizio_utc) <= termine
            for mostra in mostre[servizi.data_locale(accesso.inizio_utc)]
            if mostra.capienza >= 8 and servizi.abbinabili(accesso, mostra)
        ), None)
        if coppia is None:
            raise servizi.ErroreApplicativo(400, "demo_orari", "Servono fasce compatibili da otto posti nei prossimi sette giorni.")
        libere.update(accesso.id for accesso in coppia)
    return libere


def _fascia_finale(orario, durata):
    """Ultimo ingresso demo che lascia tempo per completare la visita."""
    chiusura = time.fromisoformat(orario.chiusura)
    ultimo_minuto = chiusura.hour * 60 + chiusura.minute - durata
    if ultimo_minuto < 0:
        return None
    ore, minuti = divmod(ultimo_minuto, 60)
    fascia = time(ore, minuti).isoformat(timespec="minutes")
    fascia = min(fascia, orario.ultimo_ingresso or fascia)
    return fascia if fascia >= orario.apertura else None


def _mostre_definitive(oggi, adesso):
    periodi = ((-87, -70), (-67, -50), (-47, -30), (-26, -8),
               (-4, 15), (19, 38), (42, 62), (66, 88))
    altri_titoli = (
        ("Rotte del sale", "Carte e registri dei commerci del sale."),
        ("Voci dal porto", "Testimonianze fittizie di lavoro sulle banchine."),
        ("Orizzonti di carta", "Strumenti e carte della navigazione costiera."),
        ("Marinai e stelle", "Percorsi e strumenti dell’orientamento astronomico."),
        ("Oggetti in traversata", "Una raccolta di oggetti di bordo e delle loro storie."),
    )
    contenuti = (*altri_titoli[:4], MOSTRE[0], MOSTRE[1], MOSTRE[2], altri_titoli[4])
    mostre = {}
    for indice, (contenuto, (prima, ultima)) in enumerate(zip(contenuti, periodi)):
        inizio, fine = oggi + timedelta(days=prima), oggi + timedelta(days=ultima)
        codice = ARCHIVIO_DEMO if indice == 0 else f"atlante-demo-v4-mostra-{indice}"
        visita = _crea_mostra(contenuto, codice, inizio, fine, adesso, programma_vecchio=False)
        for scarto in range(prima, ultima + 1):
            mostre[oggi + timedelta(days=scarto)] = visita
    return mostre


def genera_definitivo(oggi, casuale, casuale_feedback, *, guide_conservate=()):
    """Rigenera il calendario e le prenotazioni usando i componenti del seed esistente."""
    adesso = _orario(oggi, "00:00")
    collezione, guide = _crea_collezione_e_guide(guide_conservate)
    visite = [_tipo_guidato(i, contenuto) for i, contenuto in enumerate(ESPERIENZE)]
    mostre = _mostre_definitive(oggi, adesso)
    settimana = orari.settimana()
    aperti = {g: orario for g, orario in settimana.items() if orario.apertura}
    if not aperti:
        raise servizi.ErroreApplicativo(400, "demo_orari", "Il museo risulta chiuso tutta la settimana.")
    for inizio, fine in ((oggi - timedelta(days=90), oggi - timedelta(days=1)),
                        (oggi, oggi + timedelta(days=90))):
        for giorno, orario in sorted(aperti.items()):
            ultima = _fascia_finale(orario, collezione.durata_minuti)
            if ultima is None:
                continue
            # Le date espanse dalla ricorrenza mantengono lo stesso orario di apertura.
            dati = {"frequenza": "settimanale", "data_iniziale": inizio.isoformat(), "data_finale": fine.isoformat(),
                    "giorni_settimana": [giorno], "fasce_orarie": sorted({orario.apertura, ultima})}
            _programma(collezione, dati, 40, 75, include_storico=True)
    for scarto in range(-90, 91):
        giorno = oggi + timedelta(days=scarto)
        orario = aperti.get(giorno.isoweekday())
        if not orario:
            continue
        visita = visite[scarto % len(visite)]
        dati = {"data_iniziale": giorno.isoformat(), "fasce_orarie": [orario.apertura]}
        if _compatibile(giorno, orario.apertura, visita.durata_minuti, "guidata"):
            _programma(visita, dati, 15 + scarto % 6, visita.durata_minuti,
                       guide[scarto % len(guide)], include_storico=True)
        mostra = mostre.get(giorno)
        if mostra:
            ultima = _fascia_finale(orario, mostra.durata_minuti)
            if ultima is not None:
                _programma(mostra, {**dati, "fasce_orarie": [ultima]}, 20, mostra.durata_minuti,
                           include_storico=True)
    _programma_mensile_definitivo(oggi, visite, guide, aperti)
    db.session.flush()
    sessioni = list(db.session.scalars(select(Sessione).order_by(Sessione.inizio_utc, Sessione.id)))
    _inserisci_prenotazioni(sessioni, adesso, casuale, definitive=True)
    _richieste_demo(adesso, numero=30)
    db.session.flush()
    _inserisci_feedback(sessioni, adesso, casuale_feedback)
    return adesso


def _inserisci_feedback(sessioni, adesso, casuale):
    """Campiona il 30% degli idonei usando un flusso casuale dedicato."""
    per_id = {sessione.id: sessione for sessione in sessioni}
    idonee = []
    for ordine in db.session.scalars(select(Prenotazione).where(
        Prenotazione.annullata_il.is_(None)
    ).order_by(Prenotazione.id)):
        fine = termine_accessi(per_id[ordine.sessione_id], per_id.get(ordine.sessione_mostra_id))
        if fine <= adesso:
            idonee.append((ordine.id, fine))
    osservazioni = (
        "Il confronto tra le carte nautiche di epoche diverse mi è piaciuto.",
        "Aggiungerei una freccia per indicare il passaggio alla sala successiva.",
        "Il personale ci ha dato indicazioni chiare già all’ingresso.",
        "Mi sarebbe piaciuto fermarmi di più davanti ai modelli delle navi.",
        "La spiegazione sugli strumenti di bordo era facile da seguire.",
        "Metterei qualche seduta in più lungo il percorso.",
    )
    for ordine_id, fine in casuale.sample(idonee, round(len(idonee) * 0.30)):
        complessivo = casuale.choices(range(1, 6), weights=(3, 8, 17, 40, 32))[0]
        punteggi = {
            campo: min(5, max(1, complessivo + casuale.choice((-1, 0, 0, 0, 1))))
            for campo in CAMPI_PUNTEGGIO[:-1]
        }
        attesa = casuale.randint(0, min(int((adesso - fine).total_seconds()), 4 * 86400))
        db.session.add(Feedback(
            prenotazione_id=ordine_id, creato_il=fine + timedelta(seconds=attesa),
            punteggio_complessivo=complessivo, **punteggi,
            note=casuale.choice(osservazioni) if casuale.random() < 0.40 else None,
        ))


def _programma_mensile_definitivo(oggi, visite, guide, aperti):
    """Aggiunge una regola mensile su giorni con apertura e durata compatibili."""
    for scarto in range(1, 46):
        giorno = oggi + timedelta(days=scarto)
        orario = aperti.get(giorno.isoweekday())
        if orario is None or giorno.day > 28:
            continue
        visita = visite[(scarto + 1) % len(visite)]
        fascia = orario.apertura
        if not _compatibile(giorno, fascia, visita.durata_minuti, "guidata"):
            continue
        fine = giorno
        for offset in (1, 2):
            anno, mese = divmod(giorno.year * 12 + giorno.month - 1 + offset, 12)
            candidata = giorno.replace(year=anno, month=mese + 1)
            if candidata > oggi + timedelta(days=90) or not _compatibile(candidata, fascia, visita.durata_minuti, "guidata"):
                break
            if (candidata - oggi).days % len(visite) == (scarto + 1) % len(visite):
                break
            fine = candidata
        # La guida selezionata resta libera in tutte le date della regola.
        date = [giorno + timedelta(days=i) for i in range((fine - giorno).days + 1)
                if (giorno + timedelta(days=i)).day == giorno.day]
        occupate = {(data - oggi).days % len(guide) for data in date}
        guida = next(g for i, g in enumerate(guide) if i not in occupate)
        _programma(visita, {"frequenza": "mensile", "data_iniziale": giorno.isoformat(),
                            "data_finale": fine.isoformat(), "giorno_mese": giorno.day, "fasce_orarie": [fascia]},
                   20, visita.durata_minuti, guida, include_storico=True)
        return
    raise servizi.ErroreApplicativo(400, "demo_orari", "Nessuna fascia valida per una regola mensile.")
