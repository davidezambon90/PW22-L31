"""Dataset fittizio di Museo Atlante, caricato solo con un comando esplicito."""

from base64 import urlsafe_b64encode
from collections import defaultdict
from datetime import timedelta
from random import Random

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from . import museo, orari, pianificazione, servizi, tariffe
from .modelli import Guida, MostraTemporanea, Prenotazione, Programmazione, RichiestaInformazioni, Sessione, Visita, db

PREFISSO_DEMO = "atlante-demo-v2-"
PREFISSO_PRECEDENTE = "atlante-demo-v1-"
MARCATORE = PREFISSO_DEMO + "collezione"
SEME = 22032
ARCHIVIO_DEMO = "atlante-demo-v3-archivio"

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


def _programma(visita, dati, capienza, durata, guida=None):
    """Genera sessioni demo con lo stesso controllo usato dal gestionale."""
    valori = pianificazione.valori_programmazione(dati, capienza)
    regola = Programmazione(visita=visita, durata_minuti=durata, guida_id=guida.id if guida else None, **valori)
    db.session.add(regola)
    db.session.flush()
    pianificazione.materializza(regola, pianificazione.orari_programmati(valori))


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


def _crea_calendario(oggi, giorno_storico):
    guide = [Guida(nome=nome) for nome in ("Ada Riva", "Elio Marino", "Lea Vento", "Neri Costa", "Iris Velieri")]
    collezione = Visita(
        titolo="Collezione permanente", descrizione="Esplora in autonomia carte nautiche, modelli navali e strumenti di bordo.",
        categoria="Collezione permanente", modalita="autonoma", capienza_predefinita=40,
        durata_minuti=75, codice_demo=MARCATORE,
    )
    db.session.add_all([collezione, *guide])
    db.session.flush()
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


def _crea_mostra(contenuto, codice, inizio, fine, adesso):
    """Crea un esemplare demo nel periodo libero e rispetta gli orari del museo."""
    museo.verifica_periodo_mostra(inizio, fine)
    titolo, descrizione = contenuto
    visita = Visita(
        titolo=titolo, descrizione=descrizione, categoria="Mostre temporanee", modalita="mostra",
        capienza_predefinita=20, durata_minuti=60, codice_demo=codice,
    )
    db.session.add(MostraTemporanea(visita=visita, data_inizio=inizio, data_fine=fine))
    db.session.flush()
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
    codice = urlsafe_b64encode(casuale.randbytes(16)).decode("ascii").rstrip("=")
    if quantita is None:
        quantita = {"gratuito": posti} if gratuito else _tariffe_demo(posti, modalita, numero)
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


def _inserisci_prenotazioni(sessioni, adesso, casuale):
    """Distribuisce gruppi, pacchetti e annullamenti rispettando entrambe le capienze."""
    voci = tariffe.voci_correnti()
    ids = [sessione.id for sessione in sessioni]
    occupati = defaultdict(int, db.session.execute(
        select(Sessione.id, servizi.posti_attivi_sessione()).where(Sessione.id.in_(ids))
    ).all())
    prenotazioni = []
    mostre = [s for s in sessioni if s.visita.modalita == "mostra"]
    abbinate = {"autonoma": 0, "guidata": 0}

    def residui(sessione):
        return sessione.capienza - occupati[sessione.id]

    def aggiungi(sessione, posti, *, mostra=None, annullata=False, gratuito=False):
        prenotazioni.append(_prenotazione_demo(
            sessione, posti, len(prenotazioni) + 1, adesso, casuale, voci, mostra=mostra, annullata=annullata, gratuito=gratuito,
        ))
        if not annullata:
            occupati[sessione.id] += posti
            if mostra:
                occupati[mostra.id] += posti

    for sessione in sessioni:
        modalita = sessione.visita.modalita
        if sessione.inizio_utc <= adesso or modalita not in abbinate or abbinate[modalita] >= 10 or residui(sessione) <= 0:
            continue
        mostra = next((s for s in mostre if residui(s) >= 3 and servizi.abbinabili(sessione, s)), None)
        if mostra:
            aggiungi(sessione, min(5, residui(mostra), residui(sessione)), mostra=mostra)
            abbinate[modalita] += 1

    for indice, sessione in enumerate(sessioni):
        if indice % 17 in (1, 2):
            rimanenti = residui(sessione) - (indice % 17 == 2)
            while rimanenti > 0:
                posti = min(10, rimanenti)
                aggiungi(sessione, posti)
                rimanenti -= posti
        elif indice % 7 and residui(sessione) > 0:
            aggiungi(sessione, casuale.randint(1, min(8, residui(sessione))))
        if indice % 7 == 3:
            aggiungi(sessione, 2, annullata=True)

    # Un ingresso gratuito senza audioguida è sempre riconoscibile nelle prove.
    libera = next((s for s in sessioni if s.visita.modalita == "autonoma"
                   and s.inizio_utc > adesso and residui(s) > 0), None)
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


def _richieste_demo(adesso):
    """Completa anche i vecchi dataset senza riscrivere richieste già gestite."""
    esempi = (
        ("generali", "È possibile ritirare l’audioguida in biglietteria?"),
        ("gruppi", "Vorremmo organizzare una visita per la nostra classe."),
        ("privati", "Vorrei informazioni sulla disponibilità per un evento privato."),
        ("altro", "Vorrei sapere come consultare il programma delle mostre."),
    )
    inserite = 0
    for indice, (categoria, messaggio) in enumerate(esempi, 1):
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
