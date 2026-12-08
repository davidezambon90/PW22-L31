# PW22 – MuseoDigitale | Diario tecnico

Il progetto del corso di laurea L-31 simula il flusso di un piccolo museo che pubblica visite con capienza limitata. Il diario registra il lavoro svolto per milestone e raccoglie il materiale utilizzabile nella relazione universitaria.

## Milestone 1 – Struttura Flask e schema SQLite

### Attività e componenti

- Il checkout iniziale conteneva il README. Lo sviluppo è stato avviato sul branch `codex/museodigitale`.
- La funzione `create_app` configura Flask, Flask-SQLAlchemy e il percorso del database. Il comando `flask --app museodigitale init-db` crea le tabelle mancanti a partire dai modelli. La rotta `/` rende il template HTML iniziale.
- `modelli.py` definisce le tabelle delle visite, delle prenotazioni e degli amministratori. SQLite applica i vincoli sulla capienza e sui posti, l'unicità del codice e dello username e la chiave esterna tra prenotazione e visita.
- `requirements.txt` fissa le versioni delle librerie applicative dirette. `requirements-dev.txt` aggiunge pytest. Il database locale e l'ambiente virtuale sono esclusi da Git.

### Scelte e limiti

Python 3.12 e Flask consentono di avviare un'applicazione modulare da terminale. Flask-SQLAlchemy traduce i modelli Python in uno schema relazionale. SQLite mantiene il prototipo riproducibile con un file locale. L'attivazione di `PRAGMA foreign_keys` è affidata all'evento di apertura della connessione, così il vincolo vale per ogni connessione del pool. Il driver è configurato per permettere al servizio di prenotazione di aprire esplicitamente le transazioni di scrittura nella milestone 2.

I campi temporali SQLite rappresentano istanti UTC. Il backend renderà esplicita la conversione all'ingresso e all'uscita. `create_all()` crea le tabelle mancanti e lascia intatte quelle già presenti. Un'evoluzione dello schema richiederà una migrazione dedicata.

### Modello dati

```mermaid
erDiagram
    VISITE ||--o{ PRENOTAZIONI : riceve
    VISITE {
        int id PK
        string titolo
        string descrizione
        datetime inizio_utc
        int capienza
    }
    PRENOTAZIONI {
        int id PK
        int visita_id FK
        string nome
        string email
        int posti
        string codice_hash UK
        datetime creata_il
        datetime annullata_il "Facoltativo"
    }
    AMMINISTRATORI {
        int id PK
        string username UK
        string password_hash
    }
```

### Verifiche eseguite

Con Python 3.12.14, Flask 3.1.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.1.10 e pytest 9.2.0, `python -m pytest -q` ha completato **8 test superati**. Le verifiche coprono inizializzazione ripetibile, pagina iniziale, capienza, posti, unicità di codice e username, chiave esterna su connessioni distinte e restrizione alla cancellazione di una visita associata.

Il comando di inizializzazione è stato eseguito due volte anche da terminale su uno stesso file temporaneo. Dopo l'avvio di Flask, una richiesta HTTP a `/` ha ricevuto la pagina iniziale. La prima richiesta, effettuata mentre il processo si avviava, è stata ritentata con successo. La porta 18080 è stata usata per il collaudo Cloud perché la 8080 è riservata nell'ambiente condiviso.
