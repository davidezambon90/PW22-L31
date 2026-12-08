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

## Milestone 3 – Area amministrativa

### Attività e componenti

- Il comando `crea-admin` acquisisce la password con conferma e input nascosto e salva un hash `scrypt` tramite Werkzeug. `autenticazione.py` verifica le credenziali, apre la sessione Flask e controlla i token CSRF. La variabile `SECRET_KEY` è richiesta all'avvio.
- Le pagine e le API amministrative richiedono una sessione valida. Il cookie è firmato, ha durata di due ore e usa `HttpOnly` e `SameSite=Lax`. L'opzione `SESSION_COOKIE_SECURE=1` abilita `Secure` in HTTPS. Il login crea un nuovo token CSRF, richiesto per le successive richieste amministrative di scrittura.
- L'amministratore può creare una visita, aggiornare visite future, consultare le prenotazioni attive o annullate e leggere gli indicatori delle visite future. Le visite già iniziate sono consultabili nello storico.
- Il servizio rilegge i posti occupati dentro la transazione anche durante una modifica amministrativa. Con prenotazioni attive conserva data e ora. La capienza può diminuire fino al numero di posti occupati.

### Scelte, soluzioni e limiti

Le date inserite dall'amministratore sono orari locali di Roma. `zoneinfo` e il pacchetto di dati `tzdata` permettono la conversione verso UTC anche sulle installazioni prive di un database dei fusi di sistema. In corrispondenza del cambio dell'ora, il backend respinge gli orari locali inesistenti o che rappresentano due istanti diversi.

Il tasso di occupazione è la percentuale dei posti delle visite future occupata da prenotazioni attive. I cinque valori della dashboard derivano dalla stessa lettura SQLite. L'area amministrativa ricarica gli indicatori all'apertura e dopo una modifica. Le prenotazioni ricevute da altri utenti diventano visibili al successivo caricamento. Gli account si creano da terminale.

### Architettura

```mermaid
flowchart LR
    V[Visitatore] --> B[Browser]
    A[Amministratore] --> B
    B -->|Richieste HTTP e JSON| R[Rotte Flask]
    R -->|Pagine Jinja, CSS, JavaScript e risposte JSON| B
    R --> S[Servizi Python]
    R --> C[Sessioni Flask e CSRF]
    C --> O[Flask-SQLAlchemy]
    S --> O
    O --> D[(File SQLite)]
```

### Verifiche eseguite

- `python -m pytest -q` ha completato **44 test superati**. Le prove aggiunte comprendono hash e vincolo dello username, accesso, logout, CSRF, creazione e modifica delle visite, cambio dell'ora, storico, dashboard e contesa tra modifica della capienza e prenotazione.
- Nel test di contesa, una prenotazione da due posti e la riduzione della capienza a un posto agiscono sulla stessa visita mediante client indipendenti. La prova verifica che solo una delle due operazioni riesca e che la disponibilità finale sia coerente.
- `node --check` ha verificato il modulo amministrativo e `python -m pip check` la compatibilità delle dipendenze installate. Playwright e Chromium hanno verificato il percorso di accesso con credenziali errate e corrette, la creazione, il rifiuto di una capienza insufficiente, la modifica valida, gli indicatori, lo storico e il logout. Il collaudo ha usato due contesti del browser e ha verificato il layout amministrativo a 390 pixel.

## Milestone 4 – Esecuzione riproducibile e persistenza

### Attività e componenti

- Il `Dockerfile` parte dall'immagine Python 3.12.14 slim, installa le dipendenze applicative e avvia Flask come utente `museo`. Il container esegue `init-db` prima di avviare il server.
- `compose.yaml` definisce un servizio `app`, il binding locale di default `127.0.0.1:8080` e un volume nominato montato in `/data`. Il file del container è `/data/museo.sqlite3`.
- Il README descrive installazione e avvio locale, creazione dell'amministratore, avvio con Compose, persistenza e test. L'installazione applicativa usa `requirements.txt`. Per ripetere i test si usa `requirements-dev.txt` nello stesso ambiente virtuale.

### Scelte, soluzioni e limiti

Le modalità condividono la stessa applicazione Flask, i modelli Code First e i comandi amministrativi. La persistenza locale usa il file in `instance/`; in Compose la vita del database è indipendente dalla ricreazione del container. Entrambe le modalità sono pensate per la dimostrazione su un indirizzo locale.

La prima build nel Cloud ha raggiunto il registry Docker, ma pip ha rifiutato il certificato del proxy nell'immagine base. Il collaudo ha usato una copia temporanea del Dockerfile e un segreto BuildKit con la CA dell'ambiente per mantenere la verifica TLS. I file temporanei del collaudo sono esterni al repository. L'avvio ha inoltre evidenziato che i sorgenti della copia pulita avevano permessi restrittivi. Il Dockerfile assegna i file a `museo` durante la copia per consentire a Flask di leggerli con l'utente previsto.

### Verifiche eseguite

- Da una copia pulita dei file tracciati, la creazione del virtualenv e l'installazione delle dipendenze sono riuscite. `pip check` non ha rilevato incompatibilità e pytest ha completato **44 test superati**.
- Con avvio locale da terminale, un collaudo HTTP ha verificato inizializzazione, login, creazione di una visita e prenotazione. Dopo il riavvio di Flask sullo stesso file sono stati verificati account, visita e prenotazione. L'annullamento ha ripristinato i due posti.
- `docker compose config` ha confermato il servizio unico, il volume SQLite e il binding predefinito su `127.0.0.1:8080`. L'avvio nel Cloud usa porte alternative poiché la porta 8080 è riservata ai servizi dell'ambiente.
- Con Docker 29.9.2 e Compose v2.40.3 la build è riuscita usando la CA temporanea e la copia dei sorgenti con il proprietario corretto. In esecuzione è risultato attivo un solo container. Il collaudo ha verificato che Flask gira come utente `museo` e che il database è nel volume `/data`.
- Dopo `docker compose down` e `up` l'identificativo del container era cambiato. Il login, la visita e la prenotazione sono rimasti disponibili. Lo stesso codice ha consentito di annullare la prenotazione e ripristinare i posti. Il collaudo Docker ha usato la porta host temporanea 18081.
