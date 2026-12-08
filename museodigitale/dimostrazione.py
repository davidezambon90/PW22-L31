"""Dataset fittizio di Museo Atlante, caricato solo con un comando esplicito."""

from base64 import urlsafe_b64encode
from datetime import timedelta
from random import Random

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from . import pianificazione, servizi
from .modelli import Prenotazione, Programmazione, Sessione, Visita, db

PREFISSO_DEMO = "atlante-demo-v1-"
SEME = 22031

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


def _sposta_mese(giorno, mesi):
    """Sposta una data dimostrativa il cui giorno è sempre minore di 29."""
    anno, mese = divmod(giorno.year * 12 + giorno.month - 1 + mesi, 12)
    return giorno.replace(year=anno, month=mese + 1)


def _regole_demo(indice, oggi):
    """Alterna date singole, settimane e mesi per tutte le esperienze."""
    inizio = oggi + timedelta(days=2 + indice % 7)
    fasce = ["10:00", "15:00"] if indice % 2 else ["11:00", "16:00"]
    if indice < 5:
        return [
            {"data_iniziale": (inizio + timedelta(days=scarto)).isoformat(), "fasce_orarie": fasce}
            for scarto in (0, 7, 14)
        ]
    if indice < 10:
        return [{
            "frequenza": "settimanale", "data_iniziale": inizio.isoformat(),
            "data_finale": (inizio + timedelta(days=14)).isoformat(),
            "giorni_settimana": [inizio.isoweekday()], "fasce_orarie": fasce,
        }]
    if inizio.day > 24:
        inizio = (inizio + timedelta(days=8)).replace(day=15)
    return [{
        "frequenza": "mensile", "data_iniziale": inizio.isoformat(),
        "data_finale": _sposta_mese(inizio, 2).isoformat(),
        "giorno_mese": inizio.day, "fasce_orarie": fasce,
    }]


def _inserisci_visite(oggi):
    for indice, (titolo, categoria, durata, capienza, descrizione) in enumerate(ESPERIENZE):
        visita = Visita(
            titolo=titolo, descrizione=descrizione, categoria=categoria, durata_minuti=durata,
            capienza_predefinita=capienza, codice_demo=f"{PREFISSO_DEMO}{indice:02d}",
        )
        db.session.add(visita)
        for dati in _regole_demo(indice, oggi):
            valori = pianificazione.valori_programmazione(dati, capienza)
            regola = Programmazione(visita=visita, **valori)
            db.session.add(regola)
            db.session.flush()
            pianificazione.materializza(regola, pianificazione.orari_programmati(valori))
        if indice < 8:
            giorno_passato = oggi - timedelta(days=2 + indice * 3)
            inizio = servizi.interpreta_orario({"inizio_locale": f"{giorno_passato}T11:00"})
            db.session.add(Sessione(visita=visita, inizio_utc=inizio, capienza=capienza))
    db.session.flush()


def _occupazione(indice, capienza, casuale):
    """Distribuisce gruppi e disponibilità senza superare i posti della sessione."""
    stato = indice % 7
    if stato == 0:
        return []
    if stato in (1, 2):
        totale = capienza if stato == 1 else capienza - 1
        primo_gruppo = totale // 3
        return [primo_gruppo, primo_gruppo, totale - 2 * primo_gruppo]
    return [casuale.randint(1, capienza // 2)]


def _inserisci_prenotazioni(sessioni, adesso, casuale):
    totale = 0
    for indice, sessione in enumerate(sessioni):
        gruppi = [(posti, False) for posti in _occupazione(indice, sessione.capienza, casuale)]
        if indice % 5 == 3:
            gruppi.append((casuale.randint(1, 4), True))
        for posti, annullata in gruppi:
            totale += 1
            riferimento = min(sessione.inizio_utc, adesso)
            ricevuta = riferimento - timedelta(days=casuale.randint(3, 12), hours=casuale.randint(1, 12))
            codice = urlsafe_b64encode(casuale.randbytes(16)).decode("ascii").rstrip("=")
            db.session.add(Prenotazione(
                sessione_id=sessione.id, nome=f"Visitatore demo {totale:03d}",
                email=f"visitatore{totale:03d}@example.com", posti=posti,
                codice_hash=servizi.hash_codice(codice), creata_il=ricevuta,
                annullata_il=ricevuta + timedelta(days=1) if annullata else None,
            ))
    return totale


@click.command("seed-demo")
@with_appcontext
def carica_demo():
    """Inserisce visite, sessioni e prenotazioni fittizie nel database inizializzato."""
    with servizi.transazione_scrittura():
        gia_caricato = db.session.scalar(select(Visita.id).where(Visita.codice_demo.startswith(PREFISSO_DEMO)).limit(1))
        if gia_caricato is not None:
            click.echo("Dataset Museo Atlante già presente. Nessun dato aggiunto.")
            return
        adesso = servizi.ora_utc()
        _inserisci_visite(pianificazione.data_locale(adesso))
        sessioni = list(db.session.scalars(
            select(Sessione).join(Visita).where(Visita.codice_demo.startswith(PREFISSO_DEMO)).order_by(Sessione.id)
        ))
        totale = _inserisci_prenotazioni(sessioni, adesso, Random(SEME))
    click.echo(f"Demo caricata: {len(ESPERIENZE)} tipi di visita, {len(sessioni)} sessioni, {totale} prenotazioni.")
