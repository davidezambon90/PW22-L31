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
    durata_minuti: Mapped[int] = mapped_column(default=75)
    capienza_predefinita: Mapped[int] = mapped_column(default=40)
    modalita: Mapped[str] = mapped_column(db.String(12), default="autonoma", server_default="autonoma")
    codice_demo: Mapped[str | None] = mapped_column(db.String(48), unique=True)


class Guida(db.Model):
    """Persona assegnabile a una sessione guidata."""

    __tablename__ = "guide"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(db.String(120))
    attiva: Mapped[bool] = mapped_column(default=True)


class MostraTemporanea(db.Model):
    """Periodo espositivo nella sala temporanea. Titolo e descrizione sono nella visita."""

    __tablename__ = "mostre_temporanee"
    __table_args__ = (
        CheckConstraint("data_fine >= data_inizio", name="periodo_mostra_valido"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int] = mapped_column(ForeignKey("visite.id", ondelete="RESTRICT"), unique=True)
    data_inizio: Mapped[date]
    data_fine: Mapped[date]
    visita: Mapped[Visita] = relationship()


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
    durata_minuti: Mapped[int] = mapped_column(default=75, server_default="75")
    guida_id: Mapped[int | None] = mapped_column(ForeignKey("guide.id", ondelete="RESTRICT"))
    visita: Mapped[Visita] = relationship()


class Sessione(db.Model):
    """Appuntamento con orario e disponibilità propri."""

    __tablename__ = "sessioni"
    __table_args__ = (
        UniqueConstraint("visita_id", "inizio_utc", name="sessione_univoca"),
        Index("ix_sessioni_guida_inizio", "guida_id", "inizio_utc"),
        CheckConstraint("typeof(capienza) = 'integer' AND capienza > 0", name="capienza_positiva"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    visita_id: Mapped[int] = mapped_column(ForeignKey("visite.id", ondelete="RESTRICT"))
    programmazione_id: Mapped[int | None] = mapped_column(
        ForeignKey("programmazioni.id", ondelete="RESTRICT"), index=True
    )
    inizio_utc: Mapped[datetime] = mapped_column(index=True)
    ereditata: Mapped[bool] = mapped_column(default=False, server_default="0")
    capienza: Mapped[int]
    durata_minuti: Mapped[int] = mapped_column(default=75, server_default="75")
    guida_id: Mapped[int | None] = mapped_column(ForeignKey("guide.id", ondelete="RESTRICT"))
    visita: Mapped[Visita] = relationship()


class Prenotazione(db.Model):
    """Posti per una sessione e per l’eventuale accesso abbinato. L'annullamento conserva lo storico."""

    __tablename__ = "prenotazioni"
    __table_args__ = (
        CheckConstraint("typeof(posti) = 'integer' AND posti > 0", name="posti_positivi"),
        Index("ix_prenotazioni_sessione_annullamento", "sessione_id", "annullata_il"),
        Index("ix_prenotazioni_mostra_annullamento", "sessione_mostra_id", "annullata_il"),
        CheckConstraint("audioguide >= 0 AND audioguide <= posti", name="audioguide_valide"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sessione_id: Mapped[int] = mapped_column(ForeignKey("sessioni.id", ondelete="RESTRICT"))
    sessione_mostra_id: Mapped[int | None] = mapped_column(ForeignKey("sessioni.id", ondelete="RESTRICT"))
    formula: Mapped[str] = mapped_column(db.String(28), default="storica", server_default="storica")
    audioguide: Mapped[int] = mapped_column(default=0, server_default="0")
    prezzo_persona_cent: Mapped[int | None]
    prezzo_audioguida_cent: Mapped[int | None]
    totale_cent: Mapped[int | None]
    nome: Mapped[str] = mapped_column(db.String(120))
    email: Mapped[str] = mapped_column(db.String(254))
    posti: Mapped[int]
    codice_hash: Mapped[str] = mapped_column(db.String(64), unique=True)
    creata_il: Mapped[datetime]
    annullata_il: Mapped[datetime | None]

    righe_tariffarie: Mapped[list["RigaTariffaria"]] = relationship(
        order_by="RigaTariffaria.posizione", cascade="all, delete-orphan",
    )


CAMPI_PUNTEGGIO = (
    "punteggio_prenotazione", "punteggio_informazioni", "punteggio_accoglienza",
    "punteggio_organizzazione", "punteggio_contenuti", "punteggio_orari",
    "punteggio_qualita_prezzo", "punteggio_complessivo",
)


class Feedback(db.Model):
    """Un questionario per prenotazione, con risposte obbligatorie e nota facoltativa."""

    __tablename__ = "feedback"
    __table_args__ = (
        *(CheckConstraint(f"typeof({campo}) = 'integer' AND {campo} BETWEEN 1 AND 5",
                          name=f"{campo}_valido") for campo in CAMPI_PUNTEGGIO),
        CheckConstraint("note IS NULL OR (length(note) <= 1000 AND instr(note, char(0)) = 0)",
                        name="feedback_note_valide"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    prenotazione_id: Mapped[int] = mapped_column(ForeignKey("prenotazioni.id", ondelete="RESTRICT"), unique=True)
    punteggio_prenotazione: Mapped[int]
    punteggio_informazioni: Mapped[int]
    punteggio_accoglienza: Mapped[int]
    punteggio_organizzazione: Mapped[int]
    punteggio_contenuti: Mapped[int]
    punteggio_orari: Mapped[int]
    punteggio_qualita_prezzo: Mapped[int]
    punteggio_complessivo: Mapped[int]
    note: Mapped[str | None] = mapped_column(db.Text)
    creato_il: Mapped[datetime]


class VoceListino(db.Model):
    """Importo corrente, indipendente dalle righe storiche delle prenotazioni."""

    __tablename__ = "voci_listino"
    __table_args__ = (
        CheckConstraint(
            "typeof(prezzo_cent) = 'integer' AND "
            "((codice = 'sconto_pacchetto' AND prezzo_cent <= 0) OR "
            "(codice <> 'sconto_pacchetto' AND prezzo_cent >= 0))",
            name="importo_listino_valido",
        ),
        CheckConstraint("codice <> 'gratuito' OR prezzo_cent = 0", name="gratuita_listino"),
    )

    codice: Mapped[str] = mapped_column(db.String(30), primary_key=True)
    descrizione: Mapped[str] = mapped_column(db.String(160))
    prezzo_cent: Mapped[int]


class RigaTariffaria(db.Model):
    """Quantità e prezzo unitario applicati al momento della conferma."""

    __tablename__ = "righe_tariffarie"
    __table_args__ = (
        CheckConstraint("typeof(quantita) = 'integer' AND quantita BETWEEN 1 AND 10", name="quantita_tariffaria_valida"),
        CheckConstraint(
            "typeof(prezzo_unitario_cent) = 'integer' AND (prezzo_unitario_cent >= 0 OR codice = 'sconto_pacchetto')",
            name="prezzo_unitario_valido",
        ),
    )

    prenotazione_id: Mapped[int] = mapped_column(ForeignKey("prenotazioni.id", ondelete="CASCADE"), primary_key=True)
    posizione: Mapped[int] = mapped_column(primary_key=True)
    codice: Mapped[str] = mapped_column(db.String(30))
    etichetta: Mapped[str] = mapped_column(db.String(100))
    quantita: Mapped[int]
    prezzo_unitario_cent: Mapped[int]

    def rappresenta(self):
        return {
            "codice": self.codice, "etichetta": self.etichetta, "quantita": self.quantita,
            "prezzo_unitario_cent": self.prezzo_unitario_cent,
        }


class Utente(db.Model):
    """Account del gestionale, separato dal profilo organizzativo della guida."""

    # Conserva il nome fisico usato dai database precedenti.
    __tablename__ = "amministratori"
    __table_args__ = (
        CheckConstraint("ruolo IN ('amministratore', 'operatore', 'guida')", name="ruolo_utente_valido"),
        CheckConstraint("(ruolo = 'guida' AND guida_id IS NOT NULL) OR "
                        "(ruolo <> 'guida' AND guida_id IS NULL)", name="guida_utente_coerente"),
        Index("ux_utenti_guida", "guida_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(db.String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(db.String(255))
    nome_visualizzato: Mapped[str | None] = mapped_column(db.String(120))
    ruolo: Mapped[str] = mapped_column(db.String(16), default="amministratore", server_default="amministratore")
    attivo: Mapped[bool] = mapped_column(default=True, server_default="1")
    versione_sessione: Mapped[int] = mapped_column(default=0, server_default="0")
    guida_id: Mapped[int | None] = mapped_column(ForeignKey("guide.id", ondelete="RESTRICT"))
    guida: Mapped[Guida | None] = relationship()


# Nome usato dal modello precedente e dai relativi test di compatibilità.
Amministratore = Utente


class OrarioMuseo(db.Model):
    """Orario locale ricorrente di un giorno della settimana, da lunedì a domenica."""

    __tablename__ = "orari_museo"
    __table_args__ = (
        CheckConstraint("giorno BETWEEN 1 AND 7", name="giorno_iso_valido"),
        CheckConstraint(
            "(apertura IS NULL AND chiusura IS NULL AND ultimo_ingresso IS NULL) OR "
            "(apertura IS NOT NULL AND chiusura IS NOT NULL AND apertura < chiusura AND "
            "(ultimo_ingresso IS NULL OR (ultimo_ingresso >= apertura AND ultimo_ingresso < chiusura)))",
            name="orario_museo_valido",
        ),
    )
    giorno: Mapped[int] = mapped_column(primary_key=True)
    apertura: Mapped[str | None] = mapped_column(db.String(5))
    chiusura: Mapped[str | None] = mapped_column(db.String(5))
    ultimo_ingresso: Mapped[str | None] = mapped_column(db.String(5))


class RichiestaInformazioni(db.Model):
    """Messaggio ricevuto dal modulo pubblico e consultabile dal personale."""

    __tablename__ = "richieste_informazioni"
    __table_args__ = (
        Index("ix_richieste_email_ora", "email", "creata_il"),
        CheckConstraint("categoria IN ('generali', 'gruppi', 'privati', 'altro')", name="categoria_richiesta_valida"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(db.String(120))
    email: Mapped[str] = mapped_column(db.String(254))
    categoria: Mapped[str] = mapped_column(db.String(20))
    messaggio: Mapped[str] = mapped_column(db.String(2000))
    creata_il: Mapped[datetime]
    gestita_il: Mapped[datetime | None]
    codice_demo: Mapped[str | None] = mapped_column(db.String(32), unique=True)
