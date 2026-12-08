"""Prove di integrità, ripetibilità e aggiornamento del dataset fittizio."""

from datetime import timedelta

from sqlalchemy import func, select

from museodigitale import create_app, museo, orari, servizi
from museodigitale.dimostrazione import MARCATORE, PREFISSO_PRECEDENTE
from museodigitale.modelli import Guida, MostraTemporanea, OrarioMuseo, Prenotazione, Programmazione, RichiestaInformazioni, Sessione, Visita, db


def _fotografia(app):
    """Confronta due caricamenti sulla stessa data, anche con ID locali diversi."""
    with app.app_context():
        query = select(
            Visita.titolo, Sessione.inizio_utc, Prenotazione.email, Prenotazione.posti,
            Prenotazione.creata_il, Prenotazione.annullata_il, Prenotazione.codice_hash,
            Prenotazione.formula, Prenotazione.audioguide, Prenotazione.totale_cent,
        ).join_from(Visita, Sessione).join(Prenotazione, Prenotazione.sessione_id == Sessione.id)
        return list(db.session.execute(query.where(Prenotazione.formula != "storica").order_by(Prenotazione.email)))


def test_seed_demo_ripetibile_e_non_distruttivo(app, tmp_path, crea_visita, ora_fissa):
    preesistente = crea_visita(titolo="Le grandi esplorazioni oceaniche")
    with app.app_context():
        for valori in orari.ORARI_INIZIALI:
            giorno = db.session.get(OrarioMuseo, valori["giorno"])
            giorno.apertura, giorno.chiusura = valori["apertura"], valori["chiusura"]
        db.session.commit()
    runner = app.test_cli_runner()
    prima = runner.invoke(args=["seed-demo"])
    assert prima.exit_code == 0, (prima.output, prima.exception)
    dati = _fotografia(app)
    assert 150 <= len(dati) <= 200
    assert all(riga.email.endswith("@example.com") for riga in dati)
    assert any(riga.annullata_il for riga in dati)
    assert set(r.formula for r in dati) == servizi.FORMULE.keys()
    assert {1, 10} <= {r.posti for r in dati}
    assert len({r.audioguide for r in dati}) >= 4
    seconda = runner.invoke(args=["seed-demo"])
    assert seconda.exit_code == 0 and "già presente" in seconda.output
    assert _fotografia(app) == dati

    with app.app_context():
        assert db.session.get(Sessione, preesistente).visita.codice_demo is None
        assert db.session.scalar(select(func.count()).select_from(Visita)) == 19
        assert db.session.scalar(select(func.count()).select_from(Guida)) == 5
        assert db.session.scalar(select(func.count()).select_from(RichiestaInformazioni)) == 4
        assert orari.sessioni_da_verificare() == []
        mostre = list(db.session.scalars(select(MostraTemporanea).order_by(MostraTemporanea.data_inizio)))
        assert len(mostre) == 3 and all(a.data_fine < b.data_inizio for a, b in zip(mostre, mostre[1:]))
        assert {museo.stato_mostra(m, servizi.data_locale(ora_fissa)) for m in mostre} == {"archivio", "in_corso", "prossima"}
        ordini = list(db.session.scalars(select(Prenotazione)))
        codici = {r.codice for ordine in ordini for r in ordine.righe_tariffarie}
        assert {"famiglia", "bambini", "gratuito", "over65", "studente", "junior", "audioguida", "guida", "mostra_abbinata"} <= codici
        assert any(p.formula == "museo_autonomo" and p.totale_cent == 0 for p in ordini)
        esempi = [p for p in ordini if "-combinati-" in p.email]
        assert {p.formula for p in esempi} == {"autonomo_mostra", "guidato_mostra"}
        assert {r.quantita for p in esempi for r in p.righe_tariffarie if r.codice == "famiglia"} == {1, 2}
        assert any(
            {"famiglia", "intero", "bambini", "gratuito"} <= {r.codice for r in p.righe_tariffarie}
            for p in esempi
        )
        for ordine in ordini:
            assert ordine.totale_cent == sum(r.quantita * r.prezzo_unitario_cent for r in ordine.righe_tariffarie)
        query = select(Sessione, servizi.posti_attivi_sessione()).join(Visita).where(Visita.codice_demo.is_not(None))
        righe = db.session.execute(query).all()
        future = [(s, occupati) for s, occupati in righe if s.inizio_utc > ora_fissa]
        assert 100 <= len(future) <= 140 and len(righe) > len(future)
        assert all(0 <= occupati <= s.capienza for s, occupati in righe)
        assert any(occupati == 0 for _, occupati in future)
        assert any(occupati == s.capienza for s, occupati in future)
        assert any(occupati == s.capienza - 1 for s, occupati in future)
        assert set(db.session.scalars(select(Programmazione.frequenza).distinct())) == {
            "singola", "settimanale", "mensile",
        }
        for persona in db.session.scalars(select(Guida)):
            assegnate = list(db.session.scalars(select(Sessione).where(Sessione.guida_id == persona.id).order_by(Sessione.inizio_utc)))
            assert all(a.capienza <= 20 for a in assegnate)
            assert all(a.inizio_utc + timedelta(minutes=a.durata_minuti) <= b.inizio_utc for a, b in zip(assegnate, assegnate[1:]))
        for pacchetto in db.session.scalars(select(Prenotazione).where(Prenotazione.sessione_mostra_id.is_not(None))):
            assert servizi.abbinabili(db.session.get(Sessione, pacchetto.sessione_id),
                                      db.session.get(Sessione, pacchetto.sessione_mostra_id))

    copia = create_app({"DATABASE_PATH": tmp_path / "copia.sqlite3", "SECRET_KEY": "chiave-riservata-ai-test"})
    assert copia.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    assert copia.test_cli_runner().invoke(args=["seed-demo"]).exit_code == 0
    ripetuti = _fotografia(copia)
    assert [riga[:6] + riga[7:] for riga in ripetuti] == [riga[:6] + riga[7:] for riga in dati]
    assert not {riga.codice_hash for riga in ripetuti} & {riga.codice_hash for riga in dati}


def test_seed_v1_riusa_tipo_e_conserva_prenotazioni(app, ora_fissa):
    codice = PREFISSO_PRECEDENTE + "00"
    with app.app_context():
        visita = Visita(titolo="Titolo personalizzato", descrizione="Dato precedente", modalita="guidata", codice_demo=codice)
        sessione = Sessione(visita=visita, inizio_utc=ora_fissa + timedelta(days=1), capienza=30, ereditata=True)
        db.session.add(sessione)
        db.session.flush()
        db.session.add(Prenotazione(sessione_id=sessione.id, nome="Ada", email="manuale@example.com",
                                   posti=2, codice_hash="a" * 64, creata_il=ora_fissa))
        db.session.commit()
        sessione_id = sessione.id
        tipo_id = visita.id
    runner = app.test_cli_runner()
    esito = runner.invoke(args=["seed-demo"])
    assert esito.exit_code == 0, (esito.output, esito.exception)
    assert "già presente" in runner.invoke(args=["seed-demo"]).output
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Visita)) == 18
        assert db.session.get(Visita, tipo_id).titolo == "Titolo personalizzato"
        assert db.session.get(Sessione, sessione_id).ereditata
        assert db.session.get(Sessione, sessione_id).capienza == 30
        assert db.session.scalar(select(Prenotazione).where(Prenotazione.email == "manuale@example.com")).posti == 2


def test_aggiornamento_demo_inserisce_nuovi_esempi_e_conserva_ordine(app, ora_fissa):
    with app.app_context():
        visita = Visita(titolo="Collezione demo già presente", descrizione="Test", codice_demo=MARCATORE)
        accesso = Sessione(visita=visita, inizio_utc=ora_fissa + timedelta(days=2), capienza=30)
        ordine = Prenotazione(
            nome="Ada", email="manuale@example.com", posti=2, codice_hash="a" * 64,
            creata_il=ora_fissa, totale_cent=1950, formula="museo_autonomo",
        )
        db.session.add(accesso)
        db.session.flush()
        ordine.sessione_id = accesso.id
        db.session.add(ordine)
        db.session.commit()
        identificativo = ordine.id

    runner = app.test_cli_runner()
    esito = runner.invoke(args=["seed-demo"])
    assert esito.exit_code == 0 and "Prenotazioni tariffarie aggiunte: 3" in esito.output
    assert "già presente" in runner.invoke(args=["seed-demo"]).output
    with app.app_context():
        originale = db.session.get(Prenotazione, identificativo)
        assert originale.totale_cent == 1950 and originale.codice_hash == "a" * 64 and not originale.righe_tariffarie
        aggiunte = db.session.scalars(select(Prenotazione).where(Prenotazione.id != identificativo)).all()
        assert {ordine.posti for ordine in aggiunte} == {1, 6, 7, 9, 10}
        assert {r.codice for ordine in aggiunte for r in ordine.righe_tariffarie} >= {"famiglia", "bambini", "gratuito"}
