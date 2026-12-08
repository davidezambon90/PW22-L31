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

## Milestone 2 – Catalogo, prenotazione e annullamento

### Attività e componenti

- Il catalogo pubblico mostra in ordine cronologico le visite future, comprese quelle esaurite. Una query calcola i posti disponibili a partire dalla capienza e dalle prenotazioni attive.
- `servizi.py` valida i dati, conferma le prenotazioni e registra gli annullamenti. Il codice viene generato con 128 bit casuali, presentato nella conferma e conservato nel database come hash SHA-256. L'annullamento confronta codice ed email. L'email viene normalizzata rimuovendo gli spazi esterni e convertendo in minuscolo.
- Le pagine usano template Jinja, CSS3 e moduli JavaScript con `fetch`. Il visitatore può scegliere una visita, copiare il codice e annullare la prenotazione. Il catalogo si aggiorna in seguito a una prenotazione, a un annullamento o a un conflitto sui posti.

### Flusso di prenotazione

```mermaid
sequenceDiagram
    actor V as Visitatore
    participant B as Browser
    participant F as Flask
    participant D as SQLite
    V->>B: Seleziona visita e posti
    B->>F: POST /api/prenotazioni
    F->>F: Valida i dati
    F->>D: BEGIN IMMEDIATE
    F->>D: Legge la visita e i posti attivi
    alt Visita futura e posti disponibili
        F->>D: Inserisce la prenotazione
        F->>D: COMMIT
        F-->>B: 201 e codice di prenotazione
        B-->>V: Mostra la conferma
    else Visita inesistente o richiesta in conflitto
        F->>D: ROLLBACK
        F-->>B: 404 o 409 con messaggio
        B-->>V: Mostra l'errore
    end
```

### Scelte, soluzioni e limiti

La connessione è ottenuta da `db.session.connection()`. Il comando `BEGIN IMMEDIATE` riserva la scrittura prima della lettura della capienza. La sessione usa la stessa connessione per la lettura, l'inserimento e il commit. Le richieste concorrenti ricontrollano i posti dopo aver ottenuto il lock. Se l'attesa scade, il backend esegue il rollback e risponde con `503`. Il vincolo univoco protegge da una collisione del codice, che produce lo stesso stato HTTP con un codice di errore distinto. L'interfaccia lascia al visitatore la scelta di riprovare.

L'annullamento libera i posti e conserva lo storico. Una richiesta ripetuta con codice ed email corretti resta idempotente. Il prototipo mostra il codice nella pagina di conferma durante la visita alla pagina. L'indirizzo email non è verificato tramite una casella di posta e il modulo richiede JavaScript.

### Verifiche eseguite

- `python -m pytest -q` ha completato **28 test superati**. I casi aggiunti coprono catalogo, prenotazioni, validazione, annullamento, collisione del codice e concorrenza.
- `tests/test_concorrenza.py` ha completato **3 test superati in ciascuna di 5 ripetizioni**. La traccia SQL verifica che `BEGIN IMMEDIATE`, la lettura e l'inserimento condividano la stessa connessione SQLite e che la transazione sia chiusa dopo il commit. Due richieste per l'ultimo posto hanno prodotto una conferma e un conflitto. Un lock oltre il timeout ha prodotto `503`; la richiesta successiva è riuscita dopo il rilascio del lock.
- `node --check` ha verificato i due moduli JavaScript. Un collaudo con Playwright e Chromium ha esercitato il flusso reale su Flask, inclusi copia negli appunti, conflitto da una seconda pagina e aggiornamento della disponibilità dopo l'annullamento. La prova a 390 pixel di larghezza ha verificato l'assenza di scorrimento orizzontale.
