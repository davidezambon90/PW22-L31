"""Rigenerazione protetta su database SQLite temporanei."""

import sqlite3
from collections import Counter
from contextlib import closing
from datetime import timedelta

from sqlalchemy import select

from museodigitale.modelli import Amministratore, Feedback, OrarioMuseo, Prenotazione, Sessione, VoceListino, db
from museodigitale import feedback, reset_demo, servizi
from museodigitale.pianificazione import limiti_giorno

RIFERIMENTO = "2035-06-08"


def rigenera(app, *opzioni, risposta="y\n"):
    return app.test_cli_runner().invoke(
        args=["reset-demo", "--seed", "42", "--data-riferimento", RIFERIMENTO, *opzioni], input=risposta,
    )


def fotografia(percorso):
    """Confronta tutti i dati e ignora soltanto i codici casuali e la firma che li copre."""
    dati = {}
    with closing(sqlite3.connect(percorso)) as connessione:
        for modello in reset_demo.OPERATIVE:
            nome = modello.__tablename__
            righe = connessione.execute(f"SELECT * FROM {nome} ORDER BY rowid")
            colonne = [colonna[0] for colonna in righe.description]
            esclusi = {"codice_hash"} if nome == "prenotazioni" else set()
            if nome == "richieste_informazioni":
                esclusi.add("codice_demo")
            dati[nome] = [tuple(valore for colonna, valore in zip(colonne, riga) if colonna not in esclusi)
                          for riga in righe]
    return dati


def test_reset_riproducibile_e_con_orari_personalizzati(app, account_admin, monkeypatch):
    with app.app_context():
        for orario in db.session.scalars(select(OrarioMuseo)):
            orario.apertura = "10:20" if orario.giorno != 3 else None
            orario.chiusura = "15:40" if orario.apertura else None
            orario.ultimo_ingresso = "14:30" if orario.apertura else None
        db.session.get(VoceListino, "famiglia").prezzo_cent = 3300
        db.session.commit()
        password = db.session.scalar(select(Amministratore)).password_hash
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    percorso = app.config["DATABASE_PATH"]
    primo = rigenera(app)
    assert primo.exit_code == 0, (primo.output, primo.exception)
    dati = fotografia(percorso)
    assert len(dati["mostre_temporanee"]) == 8
    assert len(dati["richieste_informazioni"]) == 30
    assert 850 < len(dati["prenotazioni"]) < 1500
    with app.app_context():
        ordini = list(db.session.scalars(select(Prenotazione)))
        assert len(Counter(p.formula for p in ordini)) == 5
        assert .05 < sum(p.annullata_il is not None for p in ordini) / len(ordini) < .10
        assert any(r.codice == "famiglia" and r.prezzo_unitario_cent == 3300
                   for p in ordini for r in p.righe_tariffarie)
        codici = {p.codice_hash for p in ordini}
        assert db.session.scalar(select(Amministratore)).password_hash == password
        assert db.session.get(OrarioMuseo, 3).apertura is None
        assert db.session.get(OrarioMuseo, 2).ultimo_ingresso == "14:30"
        assert db.session.get(VoceListino, "famiglia").prezzo_cent == 3300
    inizio, fine = limiti_giorno(RIFERIMENTO)
    with app.app_context():
        statistiche = feedback.panoramica(inizio, storico_intero=True)
        assert 25 <= statistiche["tasso_risposta"] <= 35
        assert statistiche["feedback_ricevuti"] == len(dati["feedback"])
        campione = list(db.session.scalars(select(Feedback)))
        assert {risposta.punteggio_complessivo for risposta in campione} == {1, 2, 3, 4, 5}
        assert any(risposta.note for risposta in campione)
        for risposta in campione:
            ordine = db.session.get(Prenotazione, risposta.prenotazione_id)
            accessi = [db.session.get(Sessione, ident) for ident in (ordine.sessione_id, ordine.sessione_mostra_id) if ident]
            assert ordine.annullata_il is None
            assert feedback.termine_accessi(*accessi) <= risposta.creato_il <= inizio
    monkeypatch.setattr(servizi, "ora_utc", lambda: inizio + timedelta(hours=12))
    with app.app_context():
        sessioni = db.session.execute(select(Sessione, servizi.posti_attivi_sessione())).all()
        orari = {o.giorno: o for o in db.session.scalars(select(OrarioMuseo))}
        for accesso, _ in sessioni:
            data = accesso.inizio_utc.replace(tzinfo=servizi.UTC).astimezone(servizi.FUSO_MUSEO)
            orario = orari[data.isoweekday()]
            assert orario.apertura <= data.strftime("%H:%M")
            assert (data + timedelta(minutes=accesso.durata_minuti)).strftime("%H:%M") <= orario.chiusura
            if accesso.visita.modalita != "guidata":
                assert data.strftime("%H:%M") <= orario.ultimo_ingresso
        vicine = [(s, n) for s, n in sessioni if fine <= s.inizio_utc < fine + timedelta(days=7)]
        for modalita in ("autonoma", "guidata"):
            primo, secondo = next((s, m) for s, n in vicine if s.visita.modalita == modalita and s.capienza - n >= 8
                                   for m, k in vicine if m.capienza - k >= 8 and servizi.abbinabili(s, m))
            formula = "autonomo_mostra" if modalita == "autonoma" else "guidato_mostra"
            esito = app.test_client().post("/api/preventivo", json={
                "sessione_id": primo.id, "sessione_mostra_id": secondo.id,
                "formula": formula, "quantita_tariffe": {"famiglia": 2},
            })
            assert esito.status_code == 200 and esito.json["posti"] == 8
        dashboard = servizi.indicatori_dashboard("oggi")
        assert dashboard["visite_future"] > 0 and dashboard["prenotazioni_attive"] > 0
    secondo = rigenera(app)
    assert secondo.exit_code == 0, (secondo.output, secondo.exception)
    assert dati == fotografia(percorso)
    with app.app_context():
        assert not codici.intersection(db.session.scalars(select(Prenotazione.codice_hash)))
    assert app.test_cli_runner().invoke(args=["seed-demo"]).exit_code == 0
    assert dati == fotografia(percorso)


def test_reset_protegge_feedback_manual(app):
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    assert rigenera(app).exit_code == 0
    with app.app_context():
        risposta = db.session.scalar(select(Feedback))
        risposta.note = "Osservazione aggiunta manualmente"
        db.session.commit()
    prima = fotografia(app.config["DATABASE_PATH"])
    assert "origine incerta" in rigenera(app).output
    assert fotografia(app.config["DATABASE_PATH"]) == prima


def test_reset_protegge_dati_manual_e_richiede_due_conferme(app, crea_visita):
    crea_visita()
    percorso = app.config["DATABASE_PATH"]
    prima = fotografia(percorso)
    assert "MUSEO_AMBIENTE_DEMO" in rigenera(app).output
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    assert "origine incerta" in rigenera(app).output
    assert rigenera(app, "--tutti-dati-operativi", risposta="y\nNO\n").exit_code != 0
    assert fotografia(percorso) == prima
    assert not list(percorso.parent.glob("*.backup-*.sqlite3"))
    esito = rigenera(app, "--tutti-dati-operativi", risposta="y\nELIMINA TUTTI I DATI OPERATIVI\n")
    assert esito.exit_code == 0, (esito.output, esito.exception)
    backup, = percorso.parent.glob("*.backup-*.sqlite3")
    assert str(backup) in esito.output
    assert fotografia(backup) == prima


def test_reset_rollback_se_museo_chiuso(app, crea_visita):
    crea_visita()
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    with app.app_context():
        for orario in db.session.scalars(select(OrarioMuseo)):
            orario.apertura = orario.chiusura = orario.ultimo_ingresso = None
        db.session.commit()
    percorso = app.config["DATABASE_PATH"]
    prima = fotografia(percorso)
    esito = rigenera(app, "--tutti-dati-operativi", risposta="y\nELIMINA TUTTI I DATI OPERATIVI\n")
    assert esito.exit_code != 0 and "chiuso tutta la settimana" in esito.output
    backup, = percorso.parent.glob("*.backup-*.sqlite3")
    assert fotografia(backup) == prima == fotografia(percorso)


def test_verifica_segnala_id_e_non_scrive(app):
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    esito = rigenera(app)
    assert esito.exit_code == 0, (esito.output, esito.exception)
    runner = app.test_cli_runner()
    assert "0 incongruenze" in runner.invoke(args=["verifica-dati"]).output
    with app.app_context():
        ordine = db.session.scalar(select(Prenotazione))
        ordine.totale_cent += 1
        db.session.get(Sessione, ordine.sessione_id).capienza = 1
        id_ordine, id_sessione = ordine.id, ordine.sessione_id
        db.session.commit()
    percorso = app.config["DATABASE_PATH"]
    prima = fotografia(percorso)
    esito = runner.invoke(args=["verifica-dati"])
    assert esito.exit_code != 0
    assert f"Prenotazione {id_ordine}: totale" in esito.output
    assert f"Sessione {id_sessione}: capienza superata" in esito.output
    assert fotografia(percorso) == prima
    assert "origine incerta" in rigenera(app).output


def test_verifica_tariffa_precedente_indipendente_dall_email(app):
    app.config["MUSEO_AMBIENTE_DEMO"] = True
    assert rigenera(app).exit_code == 0
    with app.app_context():
        ordine = db.session.scalar(select(Prenotazione).where(
            Prenotazione.formula == "museo_guidato", Prenotazione.posti >= 3))
        guida = next(r for r in ordine.righe_tariffarie if r.codice == "guida")
        ordine.totale_cent += (ordine.posti - guida.quantita) * guida.prezzo_unitario_cent
        guida.quantita = ordine.posti
        db.session.commit()
        identificativo = ordine.id
    runner = app.test_cli_runner()
    assert runner.invoke(args=["verifica-dati"]).exit_code == 0
    with app.app_context():
        ordine = db.session.get(Prenotazione, identificativo)
        guida = next(r for r in ordine.righe_tariffarie if r.codice == "guida")
        guida.quantita -= 1
        ordine.totale_cent -= guida.prezzo_unitario_cent
        db.session.commit()
    esito = runner.invoke(args=["verifica-dati"])
    assert esito.exit_code != 0 and "quantità incoerente per guida" in esito.output
