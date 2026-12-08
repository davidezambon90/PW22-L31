"""Verifica quantità, integrità, ripetibilità e separazione dei dati dimostrativi."""

from sqlalchemy import func, select

from museodigitale import create_app
from museodigitale.modelli import Prenotazione, Programmazione, Sessione, Visita, db
from museodigitale.servizi import posti_attivi_sessione


def _fotografia(app):
    """Confronta tutte le prenotazioni demo, incluse date e codici derivati."""
    with app.app_context():
        query = select(
            Visita.codice_demo, Sessione.inizio_utc, Prenotazione.email, Prenotazione.posti,
            Prenotazione.creata_il, Prenotazione.annullata_il, Prenotazione.codice_hash,
        ).join_from(Visita, Sessione).join(Prenotazione).where(Visita.codice_demo.is_not(None))
        return list(db.session.execute(query.order_by(Prenotazione.email)))


def test_seed_demo_ripetibile_e_non_distruttivo(app, tmp_path, crea_visita, ora_fissa):
    preesistente = crea_visita(titolo="Le grandi esplorazioni oceaniche")
    runner = app.test_cli_runner()
    prima = runner.invoke(args=["seed-demo"])
    assert prima.exit_code == 0, (prima.output, prima.exception)
    dati = _fotografia(app)
    assert 135 <= len(dati) <= 165
    assert all(riga.email.endswith("@example.com") for riga in dati)
    assert any(riga.annullata_il for riga in dati)
    assert any(riga.annullata_il is None for riga in dati)
    seconda = runner.invoke(args=["seed-demo"])
    assert seconda.exit_code == 0 and "già presente" in seconda.output
    assert _fotografia(app) == dati

    with app.app_context():
        assert db.session.get(Sessione, preesistente).visita.codice_demo is None
        assert db.session.scalar(select(func.count()).select_from(Visita)) == 15
        query = select(Sessione, posti_attivi_sessione()).join(Visita).where(Visita.codice_demo.is_not(None))
        righe = db.session.execute(query).all()
        future = [(s, occupati) for s, occupati in righe if s.inizio_utc > ora_fissa]
        assert len(future) == 84 and len(righe) == 92
        assert all(15 <= s.capienza <= 60 and 0 <= occupati <= s.capienza for s, occupati in righe)
        assert any(occupati == 0 for _, occupati in future)
        assert any(occupati == s.capienza for s, occupati in future)
        assert any(occupati == s.capienza - 1 for s, occupati in future)
        assert any(0 < occupati < s.capienza - 1 for s, occupati in future)
        assert set(db.session.scalars(select(Programmazione.frequenza).distinct())) == {
            "singola", "settimanale", "mensile",
        }

    copia = create_app({"DATABASE_PATH": tmp_path / "copia.sqlite3", "SECRET_KEY": "chiave-riservata-ai-test"})
    assert copia.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    assert copia.test_cli_runner().invoke(args=["seed-demo"]).exit_code == 0
    assert _fotografia(copia) == dati
