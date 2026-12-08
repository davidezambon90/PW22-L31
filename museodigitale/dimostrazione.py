"""Dataset fittizio di Museo Atlante, caricato solo con un comando esplicito."""

from base64 import urlsafe_b64encode
from collections import defaultdict
from datetime import timedelta
from random import Random

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from . import museo, pianificazione, servizi
from .modelli import Guida, MostraTemporanea, Prenotazione, Programmazione, Sessione, Visita, db

PREFISSO_DEMO = "atlante-demo-v2-"
PREFISSO_PRECEDENTE = "atlante-demo-v1-"
MARCATORE = PREFISSO_DEMO + "collezione"
SEME = 22032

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


def _crea_calendario(oggi, giorno_storico):
    guide = [Guida(nome=nome) for nome in ("Ada Riva", "Elio Marino", "Lea Vento", "Neri Costa", "Iris Velieri")]
    collezione = Visita(
        titolo="Collezione permanente", descrizione="Esplora in autonomia carte nautiche, modelli navali e strumenti di bordo.",
        categoria="Collezione permanente", modalita="autonoma", capienza_predefinita=40,
        durata_minuti=75, codice_demo=MARCATORE,
    )
    db.session.add_all([collezione, *guide])
    db.session.flush()
    for scarto in range(1, 13):
        giorno = oggi + timedelta(days=scarto)
        _programma(collezione, {"data_iniziale": giorno.isoformat(), "fasce_orarie": ["09:30", "11:00", "14:00", "16:00"]}, 40, 75)
    for scarto in (2, 5, 9):
        for fascia in ("09:30", "14:00"):
            db.session.add(Sessione(visita=collezione, inizio_utc=_orario(giorno_storico - timedelta(days=scarto), fascia),
                                   capienza=40, durata_minuti=75))

    for indice, contenuto in enumerate(ESPERIENZE):
        visita = _tipo_guidato(indice, contenuto)
        guida = guide[indice % len(guide)]
        fascia = ["09:45", "11:35", "13:25"][indice // len(guide)]
        capienza = 15 + indice % 6
        durata = 50 + 10 * (indice % 4)
        giorno = oggi + timedelta(days=1 + indice % 4)
        dati = {"data_iniziale": giorno.isoformat(), "fasce_orarie": [fascia]}
        if indice < 5:
            for scarto in (0, 4, 8):
                _programma(visita, {**dati, "data_iniziale": (giorno + timedelta(days=scarto)).isoformat()}, capienza, durata, guida)
        elif indice < 10:
            _programma(visita, {
                **dati, "frequenza": "settimanale", "data_finale": (giorno + timedelta(days=14)).isoformat(),
                "giorni_settimana": [giorno.isoweekday()],
            }, capienza, durata, guida)
        else:
            if giorno.day > 27:
                giorno = (giorno + timedelta(days=8)).replace(day=2)
            _programma(visita, {
                **dati, "data_iniziale": giorno.isoformat(), "frequenza": "mensile",
                "data_finale": (giorno + timedelta(days=91)).isoformat(), "giorno_mese": giorno.day,
            }, capienza, durata, guida)


def _inizio_ciclo_demo(oggi):
    """Trova una finestra di 42 giorni libera nella sala, anche con dati inseriti a mano."""
    libero = oggi + timedelta(days=1)
    query = select(MostraTemporanea).order_by(MostraTemporanea.data_inizio)
    for mostra in db.session.scalars(query):
        if mostra.data_fine < libero:
            continue
        if mostra.data_inizio >= libero + timedelta(days=42):
            break
        libero = mostra.data_fine + timedelta(days=1)
    return libero - timedelta(days=1)


def _crea_mostre(inizio_ciclo):
    """Riserva tre periodi consecutivi nella finestra trovata."""
    for indice, (titolo, descrizione) in enumerate(MOSTRE):
        inizio = inizio_ciclo + timedelta(days=1 + indice * 14)
        fine = inizio + timedelta(days=13)
        museo.verifica_periodo_mostra(inizio, fine)
        visita = Visita(
            titolo=titolo, descrizione=descrizione, categoria="Mostre temporanee", modalita="mostra",
            capienza_predefinita=20, durata_minuti=60, codice_demo=f"{PREFISSO_DEMO}mostra-{indice}",
        )
        db.session.add(MostraTemporanea(visita=visita, data_inizio=inizio, data_fine=fine))
        db.session.flush()
        for scarto in (0, 1, 4, 7, 11):
            giorno = inizio + timedelta(days=scarto)
            _programma(visita, {"data_iniziale": giorno.isoformat(), "fasce_orarie": ["11:30", "17:45"]}, 20, 60)


def _inserisci_prenotazioni(sessioni, adesso, casuale):
    """Distribuisce gruppi, pacchetti e annullamenti rispettando entrambe le capienze."""
    occupati = defaultdict(int)
    prenotazioni = []
    mostre = [s for s in sessioni if s.visita.modalita == "mostra"]
    abbinate = {"autonoma": 0, "guidata": 0}

    def residui(sessione):
        return sessione.capienza - occupati[sessione.id]

    def aggiungi(sessione, posti, *, mostra=None, annullata=False):
        numero = len(prenotazioni) + 1
        modalita = sessione.visita.modalita
        formula = servizi.FORMULA_BASE[modalita]
        if mostra:
            formula = "autonomo_mostra" if modalita == "autonoma" else "guidato_mostra"
        audio = casuale.randint(0, posti) if modalita == "autonoma" else 0
        riferimento = min(sessione.inizio_utc, adesso) - timedelta(days=casuale.randint(2, 12))
        codice = urlsafe_b64encode(casuale.randbytes(16)).decode("ascii").rstrip("=")
        prenotazioni.append(Prenotazione(
            sessione_id=sessione.id, sessione_mostra_id=mostra.id if mostra else None,
            nome=f"Visitatore demo {numero:03d}", email=f"visitatore{numero:03d}@example.com",
            posti=posti, formula=formula, audioguide=audio, **servizi.importi(formula, posti, audio),
            codice_hash=servizi.hash_codice(codice), creata_il=riferimento,
            annullata_il=riferimento + timedelta(days=1) if annullata else None,
        ))
        if not annullata:
            occupati[sessione.id] += posti
            if mostra:
                occupati[mostra.id] += posti

    for sessione in sessioni:
        modalita = sessione.visita.modalita
        if sessione.inizio_utc <= adesso or modalita not in abbinate or abbinate[modalita] >= 10:
            continue
        mostra = next((s for s in mostre if residui(s) >= 3 and servizi.abbinabili(sessione, s)), None)
        if mostra:
            aggiungi(sessione, min(5, residui(mostra)), mostra=mostra)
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

    db.session.add_all(prenotazioni)
    return len(prenotazioni)


@click.command("seed-demo")
@with_appcontext
def carica_demo():
    """Inserisce manualmente una simulazione ripetibile, senza sovrascrivere record."""
    try:
        with servizi.transazione_scrittura():
            if db.session.scalar(select(Visita.id).where(Visita.codice_demo == MARCATORE)) is not None:
                click.echo("Dataset Museo Atlante già presente. Nessun dato aggiunto.")
                return
            adesso = servizi.ora_utc()
            oggi = servizi.data_locale(adesso)
            prima_sessione = db.session.scalar(select(db.func.coalesce(db.func.max(Sessione.id), 0)))
            inizio = _inizio_ciclo_demo(oggi)
            _crea_calendario(inizio, oggi)
            _crea_mostre(inizio)
            sessioni = list(db.session.scalars(
                select(Sessione).where(Sessione.id > prima_sessione).order_by(Sessione.inizio_utc, Sessione.id)
            ))
            totale = _inserisci_prenotazioni(sessioni, adesso, Random(SEME))
            future = sum(sessione.inizio_utc > adesso for sessione in sessioni)
    except servizi.ErroreApplicativo as errore:
        raise click.ClickException(str(errore)) from errore
    click.echo(f"Demo caricata: 14 visite guidate, 3 mostre, {future} sessioni future, "
               f"{len(sessioni) - future} storiche e {totale} prenotazioni.")
