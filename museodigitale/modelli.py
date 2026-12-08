"""Modelli Code First e vincoli di integrità applicati da SQLite."""

from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

db = SQLAlchemy()


class Visita(db.Model):
    """Esperienza culturale condivisa da più appuntamenti."""

    __tablename__ = "visite"
    __table_args__ = (
        CheckConstraint("durata_minuti > 0", name="durata_positiva"),
        CheckConstraint("capienza_predefinita > 0", name="capienza_predefinita_positiva"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    titolo: Mapped[str] = mapped_column(db.String(120))
    descrizione: Mapped[str] = mapped_column(db.String(2000))
    categoria: Mapped[str] = mapped_column(db.String(60), default="Patrimonio marittimo")
    durata_minuti: Mapped[int] = mapped_column(default=60)
    capienza_predefinita: Mapped[int] = mapped_column(default=25)
    codice_demo: Mapped[str | None] = mapped_column(db.String(48), unique=True)


class Programmazione(db.Model):
    """Regola finita dalla quale si materializzano le sessioni prenotabili."""

    __tablename__ = "programmazioni"
    __table_args__ = (
        CheckConstraint("frequenza IN ('singola', 'settimanale', 'mensile')", name="frequenza_valida"),
        CheckConstraint("data_finale >= data_iniziale", name="periodo_valido"),
        CheckConstraint("capienza > 0", name="capienza_programmazione_positiva"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int] = mapped_column(ForeignKey("visite.id", ondelete="RESTRICT"), index=True)
    data_iniziale: Mapped[date]
    data_finale: Mapped[date]
    frequenza: Mapped[str] = mapped_column(db.String(12))
    giorni_settimana: Mapped[list[int]] = mapped_column(db.JSON, default=list)
    giorno_mese: Mapped[int | None]
    fasce_orarie: Mapped[list[str]] = mapped_column(db.JSON)
    capienza: Mapped[int]
    visita: Mapped[Visita] = relationship()


class Sessione(db.Model):
    """Appuntamento con orario e disponibilità propri."""

    __tablename__ = "sessioni"
    __table_args__ = (
        UniqueConstraint("visita_id", "inizio_utc", name="sessione_univoca"),
        CheckConstraint("typeof(capienza) = 'integer' AND capienza > 0", name="capienza_positiva"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int] = mapped_column(ForeignKey("visite.id", ondelete="RESTRICT"))
    programmazione_id: Mapped[int | None] = mapped_column(
        ForeignKey("programmazioni.id", ondelete="RESTRICT"), index=True
    )
    inizio_utc: Mapped[datetime] = mapped_column(index=True)
    capienza: Mapped[int]
    visita: Mapped[Visita] = relationship()


class Prenotazione(db.Model):
    """Posti per una sessione precisa. L'annullamento conserva lo storico."""

    __tablename__ = "prenotazioni"
    __table_args__ = (
        CheckConstraint("typeof(posti) = 'integer' AND posti > 0", name="posti_positivi"),
        Index("ix_prenotazioni_sessione_annullamento", "sessione_id", "annullata_il"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sessione_id: Mapped[int] = mapped_column(ForeignKey("sessioni.id", ondelete="RESTRICT"))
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
