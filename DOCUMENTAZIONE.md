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
    R --> C[Autenticazione e CSRF]
    C -->|Cookie di sessione firmato| B
    C -->|Verifica credenziali| O[Flask-SQLAlchemy]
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

## Milestone 5 – Materiale per la relazione universitaria

### Processo analizzato e obiettivi

Il caso di studio è un museo simulato. Il processo di partenza ipotizza un calendario curato dal personale e prenotazioni annotate manualmente. Il personale registra ogni richiesta, verifica i posti a disposizione e aggiorna il registro dopo conferme e annullamenti. Il controllo si complica se due richieste per gli stessi posti vengono trattate nello stesso momento o se la capienza cambia mentre sono in corso prenotazioni.

| Fase | Processo manuale simulato | Processo nel prototipo |
| --- | --- | --- |
| Programmazione | Il personale registra data, orario e capienza. | L'amministratore pubblica una visita futura dall'area riservata. |
| Consultazione | Il visitatore chiede informazioni al personale. | Il catalogo web mostra le visite future e la disponibilità rilevata. |
| Conferma | Il personale controlla il registro e annota i posti. | Il backend legge e conferma i posti dentro una transazione e consegna un codice al visitatore. |
| Annullamento | Il personale identifica la prenotazione e aggiorna la disponibilità. | Il backend riconosce codice ed email, libera i posti e conserva lo storico. |
| Controllo | Il personale conta prenotazioni e posti dal registro. | La dashboard calcola i conteggi e l'occupazione dalle prenotazioni attive. |

L'obiettivo verificabile è mantenere ogni decisione sulla disponibilità coerente con i dati persistiti. Il risultato si può mostrare con due richieste per l'ultimo posto, con una riduzione di capienza concorrente e con la consultazione di una prenotazione dopo il riavvio del servizio. Il caso è simulato e i risultati riguardano il comportamento del software. I tempi di lavoro del museo e il risparmio di tempo del personale non sono stati misurati.

### Riferimento API

Le richieste con un corpo usano `Content-Type: application/json`. Le date nelle risposte API sono ISO 8601 in UTC, con suffisso `Z`. In creazione e modifica della visita il campo `inizio_locale` usa il formato `YYYY-MM-DDTHH:MM` nel fuso di Roma. I campi identificativi, la capienza e i posti sono interi positivi.

| Metodo e percorso | Input o autorizzazione | Risposta in caso di successo |
| --- | --- | --- |
| `GET /api/visite` | Pubblico | `200`, array di visite future con `id`, `titolo`, `descrizione`, `inizio_utc`, `capienza` e `disponibilita`. |
| `POST /api/prenotazioni` | `visita_id`, `nome`, `email`, `posti` | `201`, oggetto con `codice`, `visita_id` e `posti`. |
| `POST /api/prenotazioni/annullamento` | `codice` ed `email` | `200` con `{"annullata": true}`, anche per una prenotazione già annullata. |
| `GET /api/admin/sessione` | Cookie se presente | `200`, oggetto con `autenticato` e `csrf`. |
| `POST /api/admin/login` | `username`, `password` e CSRF | `200`, cookie di sessione e oggetto con `autenticato` e nuovo `csrf`. |
| `POST /api/admin/logout` | Sessione e CSRF | `200`, chiusura del cookie e `{"autenticato": false}`. |
| `GET /api/admin/visite` | Sessione | `200`, visite future e passate con gli stessi campi del catalogo più `modificabile`. |
| `POST /api/admin/visite` | Sessione, CSRF, `titolo`, `descrizione`, `inizio_locale`, `capienza` | `201`, visita creata con disponibilità iniziale. |
| `PATCH /api/admin/visite/{id}` | Sessione, CSRF e almeno un campo ammesso in creazione | `200`, visita aggiornata con la disponibilità risultante. |
| `GET /api/admin/visite/{id}/prenotazioni` | Sessione | `200`, array con `id`, `nome`, `email`, `posti`, `stato` e `creata_il`. Lo stato è `attiva` o `annullata`. |
| `GET /api/admin/dashboard` | Sessione | `200`, oggetto con `visite_future`, `prenotazioni_attive`, `posti_prenotati`, `posti_totali` e `tasso_occupazione`. |

Per una chiamata amministrativa, conservare il cookie restituito da `GET /api/admin/sessione` e inviare il valore `csrf` nell'header `X-CSRF-Token` durante il login. Per le scritture successive, usare il cookie autenticato e il token rinnovato dalla risposta al login. Il tasso di occupazione è una percentuale con al massimo una cifra decimale. Con capienza totale zero vale `null`.

Esempio illustrativo del corpo di una prenotazione:

```json
{
  "visita_id": 1,
  "nome": "Ada Rossi",
  "email": "ada@example.org",
  "posti": 2
}
```

Esempio del formato di risposta a un conflitto di capienza con HTTP `409`:

```json
{
  "errore": {
    "codice": "posti_insufficienti",
    "messaggio": "I posti richiesti non sono più disponibili."
  }
}
```

| Stato HTTP | Significato nel prototipo |
| --- | --- |
| `400` | Corpo JSON malformato, input privo dei campi previsti, data di programmazione non valida o identificativo fuori intervallo. |
| `401`, `403` | Credenziali errate, sessione richiesta o verifica CSRF fallita. |
| `404` | Endpoint, visita o coppia codice–email non trovati. |
| `405`, `413`, `415` | Metodo non consentito, richiesta troppo grande o corpo di tipo diverso da JSON. |
| `409` | Capienza insufficiente, visita già iniziata o richiesta di spostamento con prenotazioni attive. |
| `503` | Attesa sul database scaduta o collisione del codice di prenotazione. Il backend invia `Retry-After`. |

### Materiale per il template Word

| Sezione della relazione | Evidenza già disponibile |
| --- | --- |
| Contesto aziendale, obiettivi e requisiti | Processo manuale simulato, confronto con il processo digitalizzato e flussi per i due ruoli. |
| Progettazione e scelte tecnologiche | Motivazioni nelle milestone 1–4, diagramma dei componenti, diagramma ER e diagramma di sequenza della prenotazione. |
| Implementazione e documentazione API | Componenti descritti nel diario, contratto HTTP e codice nel repository. |
| Validazione e riproducibilità | Risultati pytest, verifica concorrente su connessioni distinte, collaudi Chromium e prova di persistenza con ricreazione del container. |
| Uso, limiti ed evoluzioni | README, vincoli del prototipo e note finali sotto. |

Il prototipo opera con un database SQLite e un solo processo applicativo. Il lock di scrittura riguarda l'intero file. Le prove verificano casi funzionali e concorrenza mirata. Per un museo reale, la relazione può discutere come sviluppi futuri la misurazione del carico, la gestione del ciclo di vita dei dati personali e una procedura di backup e ripristino. Questi sviluppi non fanno parte del prototipo collaudato.

### Verifiche finali eseguite

- `python -m pytest -q` ha completato **44 test superati**. `pip check` e la verifica sintattica con `node --check` hanno avuto esito positivo.
- Le **11 coppie metodo–percorso** della tabella API coincidono con quelle registrate nella mappa delle rotte Flask.
- Con Mermaid 11.12.3 e Chromium sono stati analizzati e resi in formato SVG tutti e tre i diagrammi presenti nel documento. Mermaid è servito alla verifica della documentazione.
- `git diff --check` ha verificato la formattazione della modifica finale.

## Evoluzione – Museo Atlante, sessioni e programmazione

Le sezioni precedenti documentano l’implementazione iniziale. Il contratto attuale e il collaudo dell’evoluzione sono riportati qui.

### Processo e redesign

Museo Atlante è un’istituzione immaginaria ambientata a Genova. I temi delle visite sono navigazione, esplorazioni, cartografia, storia marittima, scienza e costruzioni navali. I testi del catalogo propongono percorsi plausibili per questo contesto simulato.

Nella prima versione il personale ripeteva titolo e descrizione per ogni appuntamento. Nel processo aggiornato crea una tipologia culturale, inserisce una sessione singola o una programmazione e consulta le prenotazioni della sessione selezionata. Il visitatore filtra le esperienze per titolo, categoria e giorno. Dopo aver scelto l’esperienza, seleziona un giorno e un orario. Il server conferma i posti sulla sessione specifica e rilascia il codice per l’annullamento. La dashboard conta sessioni future, prenotazioni attive e posti.

Il sito usa Jinja, CSS e JavaScript vanilla. Le date/orari e lo stato dei posti sono separati visivamente dal modulo di contatto. L’area amministrativa offre viste dedicate a calendario, tipi di visita e programmazioni. Il calendario è paginato e filtra per tipo, giorno e periodo. Le tabelle si dispongono in schede su schermi piccoli e le etichette visive supplementari sono escluse dal nome accessibile delle celle.

Le due immagini WebP locali, `modello-navale.webp` e `carta-nautica.webp`, sono illustrazioni fotografiche generate per il museo immaginario con OpenAI ImageGen. Fraunces e DM Sans sono distribuiti localmente come WOFF2 con i testi della SIL Open Font License nella stessa cartella. L’icona SVG della bussola è originale del progetto. I colori di fondo e i font di sistema offrono una resa di riserva mentre si caricano gli asset locali.

### Modello relazionale corrente

```mermaid
erDiagram
    VISITE ||--o{ SESSIONI : offre
    VISITE ||--o{ PROGRAMMAZIONI : pianifica
    PROGRAMMAZIONI o|--o{ SESSIONI : genera
    SESSIONI ||--o{ PRENOTAZIONI : riceve
    VISITE {
        int id PK
        string titolo
        string descrizione
        string categoria
        int durata_minuti
        int capienza_predefinita
        string codice_demo UK "Facoltativo"
    }
    PROGRAMMAZIONI {
        int id PK
        int visita_id FK
        date data_iniziale
        date data_finale
        string frequenza
        json giorni_settimana
        int giorno_mese "Facoltativo"
        json fasce_orarie
        int capienza
    }
    SESSIONI {
        int id PK
        int visita_id FK
        int programmazione_id FK "Facoltativo"
        datetime inizio_utc
        int capienza
    }
    PRENOTAZIONI {
        int id PK
        int sessione_id FK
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

Il vincolo univoco su `(sessioni.visita_id, sessioni.inizio_utc)` impedisce due appuntamenti identici per lo stesso tipo. Le chiavi esterne hanno cancellazione restrittiva. La capienza predefinita viene copiata nella sessione o nella regola al momento della creazione. Le capienze delle sessioni già create sono indipendenti. La disponibilità è la capienza meno la somma dei posti attivi della stessa sessione. L’amministratore può cambiare capienza fino ai posti già prenotati. L’orario resta stabile in presenza di prenotazioni attive e le sessioni già iniziate sono consultabili nello storico.

### Prenotazione e transazioni

```mermaid
sequenceDiagram
    actor V as Visitatore
    participant B as Browser
    participant F as Flask
    participant D as SQLite
    V->>B: Sceglie esperienza, giorno e fascia
    B->>F: POST /api/prenotazioni con sessione_id
    F->>D: BEGIN IMMEDIATE
    F->>D: Legge capienza e posti attivi della sessione
    alt Sessione futura e capienza sufficiente
        F->>D: Inserisce prenotazione e hash del codice
        F->>D: COMMIT
        F-->>B: 201 e codice copiabile
    else Sessione iniziata o posti insufficienti
        F->>D: ROLLBACK
        F-->>B: 409 con messaggio
    end
```

La prenotazione e la modifica della capienza usano la stessa disciplina di scrittura SQLite. Una scrittura concorrente attende al massimo il timeout configurato e poi rilegge i dati sotto lock. La traccia SQL verifica che la transazione, la lettura e l’inserimento condividano la stessa connessione SQLAlchemy. L’annullamento conserva il record e riapre i posti di quella sessione. Un codice legacy continua a funzionare.

### Algoritmo delle ricorrenze

Il servizio scorre un periodo inclusivo di massimo 366 giorni. Per una data singola seleziona il giorno iniziale. Per una ricorrenza settimanale seleziona i giorni ISO indicati, da 1 lunedì a 7 domenica. Per una mensile confronta il giorno del mese e salta i mesi che ne sono privi. Aggiunge ogni fascia locale distinta, fino a 12 per regola, e converte da Europe/Rome a UTC. Le conversioni ambigue o inesistenti causano il rifiuto dell’operazione intera. Il limite complessivo è 180 orari per regola.

La creazione di una regola salva e genera le sessioni mancanti in un’unica transazione. Gli orari trascorsi vengono contati e saltati. Modificare una regola aggiorna la definizione. L’azione esplicita Genera sessioni la rilegge e crea gli orari futuri presenti nella nuova definizione e ancora assenti. Le sessioni esistenti, le loro capienze, lo storico e le prenotazioni restano disponibili. Il vincolo univoco e `BEGIN IMMEDIATE` proteggono la materializzazione anche con richieste concorrenti.

### Migrazione SQLite

`migrate-db` riconosce il vecchio schema dalla colonna `visite.inizio_utc`. Riserva la scrittura, crea una copia consistente tramite l’API di backup SQLite, rinomina le tabelle precedenti e genera quelle nuove con i modelli Code First. Per ciascun vecchio appuntamento crea una tipologia con lo stesso ID e una sessione con lo stesso ID, capienza e istante UTC. Copia ciascuna prenotazione con il proprio ID, hash, dati e stato e usa il precedente ID dell’appuntamento come `sessione_id`. Gli amministratori restano nella tabella originale. Il comando verifica le chiavi esterne prima di rimuovere le tabelle temporanee e fare commit.

`init-db` riconosce la struttura legacy e indirizza al comando di migrazione. Un errore durante la conversione lascia la struttura precedente tramite rollback e il backup resta disponibile. Il backup può essere conservato fuori dal volume seguendo il README. Riunire vecchi appuntamenti simili sotto un unico tipo richiederebbe una decisione sul contenuto e viene lasciato a un’eventuale revisione del catalogo.

### Endpoint aggiunti e compatibilità

| Metodo e percorso | Contratto |
| --- | --- |
| `GET /api/esperienze` | Catalogo paginato, filtri `q`, `categoria`, `data` e `pagina`. Restituisce `elementi`, `pagina`, `ha_altre` e `categorie`. |
| `GET /api/esperienze/{id}/date` | Giorni locali futuri che hanno sessioni, anche esaurite. |
| `GET /api/esperienze/{id}/sessioni` | Sessioni future e disponibilità. Filtri `data` e `pagina`. |
| `GET /api/admin/esperienze` | Catalogo dei tipi di visita riservato. |
| `POST /api/admin/esperienze` | Crea una tipologia da titolo, descrizione, categoria, durata e capienza predefinita. |
| `PATCH /api/admin/esperienze/{id}` | Modifica i campi condivisi dalle sessioni. |
| `GET /api/admin/sessioni` | Sessioni con filtri `visita_id`, `data`, `periodo` e `pagina`. |
| `POST /api/admin/sessioni` | Crea un appuntamento da `visita_id`, `inizio_locale` e capienza facoltativa. |
| `PATCH /api/admin/sessioni/{id}` | Modifica capienza o data/orario nei limiti consentiti. |
| `GET /api/admin/sessioni/{id}/prenotazioni` | Storico della sessione, con prenotazioni attive e annullate. |
| `GET /api/admin/programmazioni` | Regole di programmazione con paginazione. |
| `POST /api/admin/programmazioni` | Crea e materializza una regola; restituisce regola e conteggi. |
| `PATCH /api/admin/programmazioni/{id}` | Aggiorna i campi della regola con tipologia invariata. |
| `POST /api/admin/programmazioni/{id}/genera` | Genera gli orari mancanti. Restituisce `create`, `gia_presenti` e `trascorse`. |

Le API amministrative conservano sessione, CSRF sulle scritture e risposte JSON di errore. `POST /api/prenotazioni` accetta oggi `sessione_id` e continua ad accettare `visita_id` come alias del vecchio identificativo di appuntamento. Invia un solo identificativo. `GET /api/visite` mantiene il formato precedente degli appuntamenti, così come le rotte `/api/admin/visite`. Una modifica legacy di titolo o descrizione riceve `409` quando il tipo è condiviso da più sessioni. La creazione legacy crea una tipologia e una singola sessione. Le API di annullamento, autenticazione e dashboard mantengono lo stesso contratto.

### Dati dimostrativi e Docker

`seed-demo` usa seme fisso 22031 e date relative al giorno della prima esecuzione nel fuso di Roma. Genera 14 tipologie, 24 regole, 84 sessioni future e 8 storiche, con 148 prenotazioni attive o annullate. Le capienze variano con il tipo di esperienza. Il marcatore univoco `codice_demo` identifica le tipologie demo e rende il comando idempotente. Il dataset è inserito in una transazione e non sovrascrive i record esistenti. Nomi ed email sono fittizi e usano `example.com`. Per mantenere operativamente distinti i dati, usa il seed su un’istanza dedicata alla dimostrazione.

Compose espone un solo servizio con SQLite su volume nominato. Il comando manuale è `docker compose exec app flask --app museodigitale seed-demo`. L’aggiornamento Windows conserva il volume e usa una singola invocazione di `migrate-db` prima di riavviare il servizio. I passaggi sono nel README.

### Limiti ed evoluzioni

Le regole generano sessioni entro una finestra finita. Gli appuntamenti sono modificabili singolarmente. SQLite serializza le scritture dell’applicazione e la dashboard fotografa lo stato all’apertura o al ricaricamento della vista. Un’evoluzione del prototipo può studiare l’uso in rete da parte di più operatori, i tempi di coda, l’archiviazione periodica e una procedura operativa di backup.

### Collaudo eseguito

| Verifica | Esito |
| --- | --- |
| Suite pytest, Python 3.12.14 | **57 superati, 0 falliti, 0 saltati**. La suite iniziale contava 44 test. I casi aggiunti verificano il nuovo calendario, le regole, i vincoli, il database precedente e il seed. |
| Chromium, flusso pubblico e amministrativo | Login errato e corretto, creazione di un tipo di visita, tre orari nello stesso giorno, sei appuntamenti settimanali, rigenerazione senza duplicati, ricerca, prenotazione, copia del codice, annullamento, storico e dashboard verificati. |
| Chromium, responsive | Controlli visibili e nessun overflow orizzontale nei viewport CSS 1536×864, 1920×1080, 1366×768, 1280×720, 768×1024 e 390×844. Il viewport prioritario è stato verificato anche con fattore di scala del dispositivo 1,25. |
| Docker Compose, installazione nuova | Avvio con schema nuovo e catalogo vuoto, caricamento manuale di 92 sessioni, secondo seed senza inserimenti. |
| Docker Compose, aggiornamento | Un database temporaneo generato con il codice precedente, contenente una prenotazione attiva e una annullata, è stato copiato nel volume di prova. Il comando ha creato il backup, conservato i dati e reso nuovamente annullabile la prenotazione attiva con lo stesso codice. Il seed è riuscito dopo la migrazione. |
| Documentazione | Le 25 coppie metodo–percorso delle tabelle coincidono con le rotte Flask. I cinque blocchi Mermaid storici e correnti sono stati analizzati e resi in Chromium con Mermaid 11.12.3. |
| Verifiche complementari | `node --check` per i moduli JavaScript, `pip check` per le dipendenze e `git diff --check` hanno completato senza errori. |

Il primo controllo Chromium a 390×844 ha rilevato che le etichette visuali della tabella impilata entravano nel nome accessibile delle celle. La correzione usa etichette supplementari con `aria-hidden` e il collaudo è stato ripetuto. Le quattro catture sono in [docs/screenshot](docs/screenshot).

Il collaudo è stato eseguito su Linux Cloud. La configurazione Compose è stata verificata per la porta 8080. Per l’esecuzione di prova è stata usata la porta host 18083 e per la build è stata fornita la CA del proxy tramite un segreto temporaneo BuildKit. Le istruzioni Windows descrivono l’aggiornamento Docker Desktop con conservazione del volume.
