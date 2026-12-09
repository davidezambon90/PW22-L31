-- Schema SQLite generato dalla versione 417d5c0 per le prove di migrazione.

CREATE TABLE visite (
	id INTEGER NOT NULL,
	titolo VARCHAR(120) NOT NULL,
	descrizione VARCHAR(2000) NOT NULL,
	categoria VARCHAR(60) NOT NULL,
	durata_minuti INTEGER NOT NULL,
	capienza_predefinita INTEGER NOT NULL,
	modalita VARCHAR(12) DEFAULT 'autonoma' NOT NULL,
	codice_demo VARCHAR(48),
	PRIMARY KEY (id),
	CONSTRAINT durata_positiva CHECK (durata_minuti > 0),
	CONSTRAINT capienza_predefinita_positiva CHECK (capienza_predefinita > 0),
	UNIQUE (codice_demo)
);

CREATE TABLE guide (
	id INTEGER NOT NULL,
	nome VARCHAR(120) NOT NULL,
	attiva BOOLEAN NOT NULL,
	PRIMARY KEY (id)
);

CREATE TABLE amministratori (
	id INTEGER NOT NULL,
	username VARCHAR(80) NOT NULL,
	password_hash VARCHAR(255) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (username)
);

CREATE TABLE mostre_temporanee (
	id INTEGER NOT NULL,
	visita_id INTEGER NOT NULL,
	data_inizio DATE NOT NULL,
	data_fine DATE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT periodo_mostra_valido CHECK (data_fine >= data_inizio),
	UNIQUE (visita_id),
	FOREIGN KEY(visita_id) REFERENCES visite (id) ON DELETE RESTRICT
);

CREATE TABLE programmazioni (
	id INTEGER NOT NULL,
	visita_id INTEGER NOT NULL,
	data_iniziale DATE NOT NULL,
	data_finale DATE NOT NULL,
	frequenza VARCHAR(12) NOT NULL,
	giorni_settimana JSON NOT NULL,
	giorno_mese INTEGER,
	fasce_orarie JSON NOT NULL,
	capienza INTEGER NOT NULL,
	durata_minuti INTEGER DEFAULT '75' NOT NULL,
	guida_id INTEGER,
	PRIMARY KEY (id),
	CONSTRAINT frequenza_valida CHECK (frequenza IN ('singola', 'settimanale', 'mensile')),
	CONSTRAINT periodo_valido CHECK (data_finale >= data_iniziale),
	CONSTRAINT capienza_programmazione_positiva CHECK (capienza > 0),
	FOREIGN KEY(visita_id) REFERENCES visite (id) ON DELETE RESTRICT,
	FOREIGN KEY(guida_id) REFERENCES guide (id) ON DELETE RESTRICT
);

CREATE TABLE sessioni (
	id INTEGER NOT NULL,
	visita_id INTEGER NOT NULL,
	programmazione_id INTEGER,
	inizio_utc DATETIME NOT NULL,
	ereditata BOOLEAN DEFAULT '0' NOT NULL,
	capienza INTEGER NOT NULL,
	durata_minuti INTEGER DEFAULT '75' NOT NULL,
	guida_id INTEGER,
	PRIMARY KEY (id),
	CONSTRAINT sessione_univoca UNIQUE (visita_id, inizio_utc),
	CONSTRAINT capienza_positiva CHECK (typeof(capienza) = 'integer' AND capienza > 0),
	FOREIGN KEY(visita_id) REFERENCES visite (id) ON DELETE RESTRICT,
	FOREIGN KEY(programmazione_id) REFERENCES programmazioni (id) ON DELETE RESTRICT,
	FOREIGN KEY(guida_id) REFERENCES guide (id) ON DELETE RESTRICT
);

CREATE TABLE prenotazioni (
	id INTEGER NOT NULL,
	sessione_id INTEGER NOT NULL,
	sessione_mostra_id INTEGER,
	formula VARCHAR(28) DEFAULT 'storica' NOT NULL,
	audioguide INTEGER DEFAULT '0' NOT NULL,
	prezzo_persona_cent INTEGER,
	prezzo_audioguida_cent INTEGER,
	totale_cent INTEGER,
	nome VARCHAR(120) NOT NULL,
	email VARCHAR(254) NOT NULL,
	posti INTEGER NOT NULL,
	codice_hash VARCHAR(64) NOT NULL,
	creata_il DATETIME NOT NULL,
	annullata_il DATETIME,
	PRIMARY KEY (id),
	CONSTRAINT posti_positivi CHECK (typeof(posti) = 'integer' AND posti > 0),
	CONSTRAINT audioguide_valide CHECK (audioguide >= 0 AND audioguide <= posti),
	FOREIGN KEY(sessione_id) REFERENCES sessioni (id) ON DELETE RESTRICT,
	FOREIGN KEY(sessione_mostra_id) REFERENCES sessioni (id) ON DELETE RESTRICT,
	UNIQUE (codice_hash)
);

CREATE INDEX ix_programmazioni_visita_id ON programmazioni (visita_id);

CREATE INDEX ix_sessioni_programmazione_id ON sessioni (programmazione_id);

CREATE INDEX ix_sessioni_guida_inizio ON sessioni (guida_id, inizio_utc);

CREATE INDEX ix_sessioni_inizio_utc ON sessioni (inizio_utc);

CREATE INDEX ix_prenotazioni_sessione_annullamento ON prenotazioni (sessione_id, annullata_il);

CREATE INDEX ix_prenotazioni_mostra_annullamento ON prenotazioni (sessione_mostra_id, annullata_il);
