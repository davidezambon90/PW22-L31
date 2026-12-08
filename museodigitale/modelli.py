"""Modelli Code First e vincoli di integrità applicati da SQLite."""

from datetime import datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

db = SQLAlchemy()


class Visita(db.Model):
    """Un appuntamento del museo con capienza e orario propri."""

    __tablename__ = "visite"
    __table_args__ = (
        CheckConstraint(
            "typeof(capienza) = 'integer' AND capienza > 0",
            name="capienza_positiva",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    titolo: Mapped[str] = mapped_column(db.String(120))
    descrizione: Mapped[str] = mapped_column(db.String(2000))
    inizio_utc: Mapped[datetime] = mapped_column(index=True)
    capienza: Mapped[int]


class Prenotazione(db.Model):
    """Posti richiesti per una visita. L'annullamento conserva lo storico."""

    __tablename__ = "prenotazioni"
    __table_args__ = (
        CheckConstraint("typeof(posti) = 'integer' AND posti > 0", name="posti_positivi"),
        Index("ix_prenotazioni_visita_annullamento", "visita_id", "annullata_il"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int] = mapped_column(ForeignKey("visite.id", ondelete="RESTRICT"))
    nome: Mapped[str] = mapped_column(db.String(120))
    email: Mapped[str] = mapped_column(db.String(254))
    posti: Mapped[int]
    codice_hash: Mapped[str] = mapped_column(db.String(64), unique=True)
    creata_il: Mapped[datetime]
    annullata_il: Mapped[datetime | None]


class Amministratore(db.Model):
    """Credenziali amministrative con password rappresentata da un hash."""

    __tablename__ = "amministratori"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(db.String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(db.String(255))
