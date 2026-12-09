# PW22 – MuseoDigitale | Diario tecnico storico

> Per la versione finale fare riferimento a [Architettura, modello ER, diagrammi e API consolidati](docs/ARCHITETTURA.md). Le milestone seguenti sono testimonianze cronologiche: schemi, prezzi, permessi, istruzioni e conteggi intermedi non descrivono necessariamente il rilascio finale.

Il progetto del corso di laurea L-31 simula il flusso di un piccolo museo che pubblica visite con capienza limitata. Il diario registra il lavoro svolto per milestone e raccoglie il materiale utilizzabile nella relazione universitaria.

## Milestone 1 – Struttura Flask e schema SQLite

### Attività e componenti

- Il checkout iniziale conteneva il README. Lo sviluppo è proseguito su un branch dedicato, attualmente denominato `develop/museodigitale`.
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

Le due immagini WebP locali, `modello-navale.webp` e `carta-nautica.webp`, sono illustrazioni fotografiche create per il museo immaginario mediante uno strumento di generazione di immagini basato su intelligenza artificiale. Fraunces e DM Sans sono distribuiti localmente come WOFF2 con i testi della SIL Open Font License nella stessa cartella. L’icona SVG della bussola è originale del progetto. I colori di fondo e i font di sistema offrono una resa di riserva mentre si caricano gli asset locali.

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

## Evoluzione finale – Servizi museali e prenotazione combinata

### Processo aziendale e scelte

Museo Atlante offre accesso autonomo alla collezione permanente, percorsi guidati e una sala temporanea. La biglietteria accoglie il referente, consegna eventuali dispositivi audio e riscuote l’importo previsto il giorno della visita. Il personale consulta le prenotazioni del giorno e il numero di dispositivi da preparare per ciascuna fascia.

Il visitatore può partire dalla data, con disponibilità e tariffe degli ingressi, o dalle esperienze. La formula tariffaria determina quali accessi selezionare. La prenotazione conserva un referente per il gruppo da una a dieci persone. Gli importi e la conferma arrivano dal backend. Il sito usa lo stile già approvato. Le aggiunte all’interfaccia sono controlli di catalogo, riepilogo, filtri gestionali e sezioni per guide, mostre e prenotazioni.

L’architettura resta Flask con Flask-SQLAlchemy, SQLite, template Jinja e JavaScript vanilla. Il modulo `museo.py` gestisce le regole della sala e delle guide, `pianificazione.py` riusa calendario e ricorrenze, `servizi.py` calcola il listino e conferma i posti. L’avvio usa un container Compose con volume persistente o l’ambiente virtuale Python.

### Relazioni e invarianti

```mermaid
erDiagram
    VISITE ||--o{ SESSIONI : offre
    VISITE ||--o{ PROGRAMMAZIONI : pianifica
    VISITE ||--o| MOSTRE_TEMPORANEE : descrive
    PROGRAMMAZIONI o|--o{ SESSIONI : genera
    GUIDE o|--o{ SESSIONI : conduce
    GUIDE o|--o{ PROGRAMMAZIONI : prevista
    SESSIONI ||--o{ PRENOTAZIONI : accesso_principale
    SESSIONI o|--o{ PRENOTAZIONI : accesso_abbinato
    VISITE {
        int id PK
        string modalita
        string titolo
        string descrizione
        int durata_minuti
        int capienza_predefinita
        string codice_demo UK
    }
    MOSTRE_TEMPORANEE {
        int id PK
        int visita_id FK
        date data_inizio
        date data_fine
    }
    GUIDE {
        int id PK
        string nome
        bool attiva
    }
    PROGRAMMAZIONI {
        int id PK
        int visita_id FK
        int guida_id FK
        int durata_minuti
        int capienza
        string frequenza
    }
    SESSIONI {
        int id PK
        int visita_id FK
        int programmazione_id FK
        int guida_id FK
        datetime inizio_utc
        int durata_minuti
        int capienza
        bool ereditata
    }
    PRENOTAZIONI {
        int id PK
        int sessione_id FK
        int sessione_mostra_id FK
        string formula
        int posti
        int audioguide
        int prezzo_persona_cent
        int prezzo_audioguida_cent
        int totale_cent
        string codice_hash UK
        datetime annullata_il
    }
```

- La collezione permanente usa la modalità autonoma. Le fasce rappresentano l’orario di ingresso e la durata da 60 a 90 minuti è indicativa. Il valore iniziale è 75 minuti con 40 posti.
- Una visita guidata ha una guida attiva, durata propria e capienza predefinita 15, configurabile fino a 20. Si verifica `inizio_A < fine_B AND fine_A > inizio_B` sugli istanti UTC. Due visite consecutive possono usare la stessa guida. Prima di disattivarla, si riassegnano le sessioni future.
- La mostra riusa la tipologia per titolo, descrizione e calendario. Il periodo di occupazione della sala comprende apertura e chiusura. La mostra successiva può aprire il giorno dopo. Le sessioni devono appartenere al periodo e offrono 20 posti di default. Lo spostamento del periodo deve conservare tutte le fasce già programmate.
- La generazione delle ricorrenze controlla sotto lock sia le sessioni già confermate sia quelle aggiunte nella stessa operazione. Un conflitto annulla tutte le scritture del lotto. Le sessioni materializzate mantengono le proprie caratteristiche quando cambia la regola.
- L’audioguida è un dispositivo fisico con cuffie, consegnato alla biglietteria. Si può richiedere da zero al numero di partecipanti per le formule con museo autonomo. La disponibilità dei dispositivi non è gestita come inventario.

### Transazione di prenotazione

```mermaid
sequenceDiagram
    actor V as Visitatore
    participant A as API Flask
    participant D as SQLite
    V->>A: Formula, partecipanti e orari
    A-->>V: Riepilogo e totale previsto
    V->>A: Conferma con referente e totale
    A->>D: BEGIN IMMEDIATE
    A->>D: Verifica accesso principale e accesso abbinato
    A->>A: Verifica formula, intervalli e importi
    alt Entrambi gli accessi disponibili
        A->>D: Un inserimento con una o due chiavi di sessione
        A->>D: COMMIT
        A-->>V: Codice e pagamento in loco
    else Accesso completo o dati non validi
        A->>D: ROLLBACK
        A-->>V: Esito senza prenotazione parziale
    end
```

Un pacchetto contiene una sola prenotazione. La sessione principale è l’accesso al museo, seguito da una mostra nello stesso giorno di Roma. Per una guida, la prima fascia compatibile della mostra inizia dopo l’intera durata effettiva più 15 minuti. Per l’ingresso autonomo si usa la permanenza indicativa. Il preventivo non riserva i posti. La conferma rilegge disponibilità e prezzo nella stessa scrittura SQLite. L’annullamento, prima del primo accesso, libera entrambe le sessioni aggiornando il solo stato della prenotazione. La dashboard conta una volta i partecipanti e l’importo, mentre il tasso di occupazione usa tutti i posti impegnati nelle sessioni, incluse entrambe le componenti del pacchetto.

### Tariffe e pagamento

| Formula | Prezzo a persona |
| --- | ---: |
| Museo autonomo | 12 € |
| Museo guidato | 18 € |
| Solo mostra | 10 € |
| Museo autonomo + mostra | 19 € |
| Museo guidato + mostra | 24 € |

L’audioguida costa 2 € per dispositivo per le formule compatibili. Il server salva prezzo unitario della formula, prezzo dell’accessorio e totale in centesimi. La dashboard indica l’**importo previsto** per le prenotazioni future attive con prezzo registrato. La conferma espone codice, formula, accessi, persone, dispositivi e importo da pagare in loco. La riserva online e il pagamento alla biglietteria sono due attività distinte.

### API aggiunte e variazioni

| Metodo e percorso | Contratto |
| --- | --- |
| `GET /api/listino` | Formule, prezzi unitari, modalità e compatibilità audioguida. |
| `GET /api/sessioni` | Sessioni future del giorno obbligatorio `data`, con filtri `modalita` e `pagina`. |
| `GET /api/sessioni/{id}/abbinamenti` | Fasce della mostra compatibili per l’accesso indicato. |
| `POST /api/preventivo` | Calcola il riepilogo per `formula`, `sessione_id`, eventuale `sessione_mostra_id`, `posti` e `audioguide`. |
| `GET /api/mostre` | Mostre e periodi espositivi, filtrabili per `data`. |
| `GET /api/admin/guide` | Anagrafica delle guide. |
| `POST /api/admin/guide` | Crea una guida da nome e stato. |
| `PATCH /api/admin/guide/{id}` | Modifica l’anagrafica o disattiva la guida. |
| `GET /api/admin/mostre` | Elenca le mostre della sala temporanea. |
| `POST /api/admin/mostre` | Crea una mostra e la relativa voce di catalogo. |
| `PATCH /api/admin/mostre/{id}` | Modifica titolo, descrizione, periodo o capienza predefinita. |
| `GET /api/admin/prenotazioni` | Registro paginato con filtri `da`, `a`, `formula`, `sessione_id` e `stato`. Il periodo si riferisce all’accesso principale. |
| `GET /api/admin/audioguide` | Totale e dettaglio per fascia per il giorno locale `data`. |

`POST /api/prenotazioni` riceve i campi del preventivo più `nome`, `email` ed eventualmente `totale_cent` del preventivo. Il server ricalcola l’importo e restituisce codice, accessi e avviso di pagamento in loco. Il vecchio identificativo `visita_id` resta un alias dell’accesso singolo. Le API di sessioni e programmazioni ricevono `durata_minuti` e `guida_id` e applicano i controlli in base alla modalità. L’elenco amministrativo delle sessioni filtra anche per modalità, guida e disponibilità. Il registro e il dettaglio di sessione mostrano importo e audioguide. Le scritture amministrative richiedono sessione e CSRF.

### Migrazione e seed

`migrate-db` riconosce le due strutture precedenti e apre un backup SQLite prima di modificare lo schema. Per lo schema a sessioni aggiunge tabelle e colonne senza ricreare i record. Mantiene account, password hash, ID, programmazioni, capienze, date e codici. Le esperienze precedenti sono trattate come tematiche e le loro sessioni sono importate nello storico, anche se datate nel futuro. Una sessione futura importata può essere riaperta dal calendario completando l’assegnazione della guida e la capienza, nel rispetto delle prenotazioni già registrate. Le formule storiche usano `storica`, zero audioguide e importi nulli, quindi non incrementano l’importo previsto. La seconda esecuzione riconosce lo schema aggiornato.

Il seed v2 usa una sigla propria e riusa i 14 tipi tematici con marcatore v1 se presenti. Le nuove regole materializzano ingressi validi e le prenotazioni v2 vengono aggiunte alle nuove sessioni. Il marcatore della collezione evita doppi caricamenti. Le date partono dalla prima finestra disponibile di 42 giorni per la sala, considerando le mostre già inserite. Il seme fisso genera i gruppi, le audioguide e i codici fittizi. Il comando non elimina prenotazioni manuali e il database demo si può caricare esplicitamente con `docker compose exec app flask --app museodigitale seed-demo`.

### Limiti e sviluppi futuri

SQLite serializza le scritture e il prototipo usa una sola istanza applicativa. I limiti riproducibili sono un anno per regola, 12 fasce per regola e 180 orari materializzabili. La sala temporanea e le guide hanno controlli di compatibilità dedicati. Il pagamento online, l’audioguida su smartphone e il monitoraggio dei dispositivi fisici sono sviluppi futuri da valutare nel contesto della relazione L-31.

### Collaudo eseguito sull’evoluzione finale

| Verifica | Esito |
| --- | --- |
| Suite automatica | **75 test superati, 0 falliti, 0 saltati** con Python 3.12.14 e pytest 9.2.0. Il risultato include prove di sovrapposizione e concorrenza per le guide, concorrenza su due componenti, atomicità, annullamento, prezzi storici, migrazione e seed. |
| Chromium | Flusso con ricerca per giorno, pacchetto museo autonomo + mostra, gruppo da tre persone, due audioguide, preventivo di 61 €, copia del codice e annullamento. Verificati anche gestione guide e mostre, programmazione guidata settimanale, registro, importi e audioguide per giorno. |
| Viewport Chromium | 1536×864 a fattore di scala del dispositivo 1,25, 1920×1080, 1366×768, 1280×720, 768×1024 e 390×844. I controlli verificati erano visibili e non producevano overflow orizzontale. I primi tentativi del registro hanno richiesto di specificare meglio due selettori nel collaudo; il flusso aggiornato è stato rieseguito per intero. |
| Docker Compose | Schema nuovo e seed manuale idempotente. Migrazione e seconda esecuzione su un volume alimentato da un database del commit `1d74686`, con dati demo precedenti e due prenotazioni aggiunte tramite le vecchie API. Verificati backup, conservazione delle sessioni e degli importi ignoti, riuso delle tipologie, chiavi esterne, accesso con l’account precedente e annullamento con un codice precedente. |
| Dataset di prova | 14 esperienze guidate, 5 guide, 3 mostre, 124 sessioni future, 6 passate e 181 prenotazioni. Le verifiche coprono i cinque tipi di formula, saturazione, gruppi fino a dieci, quantità diverse di audioguide e assenza di conflitti. |
| Controlli complementari | `node --check` e `pip check` superati. Verificate 38 coppie metodo–percorso contro la mappa Flask e resi in Chromium tutti e sette i diagrammi della documentazione. |

Il collaudo Docker è stato eseguito su Linux Cloud. Compose ha confermato il solo container applicativo, il volume SQLite e la porta predefinita 8080. Per la prova in Cloud sono state usate la porta host 18083 e una CA temporanea del proxy, fornita alla build come segreto. Le procedure PowerShell per Docker Desktop, il backup e il seed sono nel README. Le catture del collaudo sono in [docs/screenshot](docs/screenshot).

## Rifinitura – Calendario di apertura e operatività del museo

### Percorsi pubblici e amministrativi

Il catalogo presenta la collezione permanente, le visite guidate e le mostre in tre sezioni. La prossima fascia mostrata sulle card proviene dal calendario e privilegia una fascia ancora acquistabile. Il carosello delle guidate usa griglia CSS, scorrimento nativo e snapping. Su desktop dispone le card su due righe. Le pagine API vengono lette tutte prima di calcolare frecce e indicatori, così ogni risultato filtrato è raggiungibile. Il percorso per giorno conserva una griglia paginata in ordine d’orario. Il pulsante Prenota seleziona la sessione scelta nel relativo modulo.

La panoramica è distinta dalle altre otto sezioni operative. Il personale può consultare gli appuntamenti, il registro, le programmazioni, le esperienze, le guide, le mostre, gli orari e le richieste informazioni. I filtri della panoramica basano il periodo sul giorno di erogazione nel fuso Europe/Rome. Oggi, 7 giorni e 30 giorni includono il giorno corrente. L’intervallo personalizzato comprende entrambe le date. Il filtro del registro per nome o email usa la conversione Unicode in minuscolo e la ricerca parziale sul database prima della paginazione. Il frontend aspetta 300 ms e ignora le risposte che appartengono a ricerche superate.

### Conteggi della panoramica

Il backend seleziona le sessioni che corrispondono a periodo, tipologia e categoria. Una prenotazione attiva rientra nei KPI se almeno uno dei suoi accessi è tra queste sessioni. Per un pacchetto, prenotazione, persone e importo intero sono contati una volta anche se entrambi gli accessi corrispondono. Occupazione e disponibilità contano soltanto i posti impegnati nelle sessioni selezionate. Per esempio, tre persone in un pacchetto impegnano tre posti nel museo e tre nella mostra, ma sono sempre tre partecipanti. Filtrando solo mostra, l’importo del pacchetto è incluso una volta e si contano solo i tre posti della mostra.

Le audioguide sono attribuite alla sessione principale del museo. Il filtro mostra da sola non attribuisce dispositivi alla sala. Il grafico descrittivo aggrega le prenotazioni attive per orario locale. Un pacchetto può comparire in due fasce nel grafico, mentre nei KPI resta un’unica prenotazione. Indicatori e grafico leggono la stessa fotografia SQLite. Gli importi economici sono presentati come previsioni di pagamento in loco.

### Orari, anteprima e conservazione dei dati

```mermaid
erDiagram
    ORARI_MUSEO {
        int giorno PK
        string apertura "Nulla se chiuso"
        string chiusura "Nulla se chiuso"
        string ultimo_ingresso "Facoltativo"
    }
    RICHIESTE_INFORMAZIONI {
        int id PK
        string nome
        string email
        string categoria
        string messaggio
        datetime creata_il
        datetime gestita_il "Facoltativa"
        string codice_demo UK
    }
```

La settimana ha sette righe, indicizzate da 1 lunedì a 7 domenica. Gli orari sono locali e non attraversano la mezzanotte. La chiusura non è un’ora di ingresso valida. Per una guida, l’inizio è dentro l’apertura e la fine può coincidere con la chiusura. Per autonome e mostre si controlla anche l’ultimo ingresso, se presente. Se un giorno viene chiuso o ridotto, le sessioni future incompatibili compaiono nell’elenco amministrativo. Il salvataggio degli orari non riscrive disponibilità, appuntamenti o prenotazioni. Evita quindi modifiche implicite a un servizio già prenotato. Le date del calendario continuano a essere archiviate in UTC.

```mermaid
sequenceDiagram
    actor A as Amministratore
    participant F as Flask
    participant D as SQLite
    A->>F: Anteprima della regola con CSRF
    F->>D: Legge calendario, orari e assegnazioni delle guide
    F-->>A: Restituisce date e conflitti per fascia
    A->>F: Conferma la programmazione
    F->>D: BEGIN IMMEDIATE
    F->>D: Ripete i controlli sulla situazione corrente
    alt Tutte le nuove fasce sono valide
        F->>D: Inserisce la regola e le nuove sessioni
        F->>D: COMMIT
    else Esiste almeno un conflitto
        F->>D: ROLLBACK
        F-->>A: Indica la fascia incompatibile
    end
```

L’anteprima e la generazione condividono i controlli sulle fasce candidate. Le nuove sessioni vengono inserite dopo la verifica dell’intero lotto. L’anteprima indica anche quante fasce esistono già o sono trascorse. Le ricorrenze mensili saltano i mesi che non contengono il giorno scelto. Un periodo privo di sessioni future produce un messaggio esplicito. La conferma ripete i controlli sotto lock perché il calendario può cambiare dopo l’anteprima. Restano operativi i controlli sulle guide, sulle mostre e sulla capienza.

### Richieste informazioni

Il modulo pubblico registra nome, indirizzo email, categoria e messaggio. Usa gli stessi limiti dei campi testuali del progetto, controlla il formato email e limita il messaggio a 2.000 caratteri. Un campo esca invisibile e un limite di tre messaggi in dieci minuti per email riducono gli invii automatici senza dipendenze esterne. Si tratta di una misura dimostrativa, aggirabile cambiando indirizzo. I messaggi sono consultabili solo dall’area amministrativa. Il rendering usa testo, così gli elementi HTML inseriti nel messaggio non vengono interpretati. Il personale può filtrare per categoria e stato e conservare la data di gestione. Il modulo non avvia invii email.

### Contratti API aggiunti

| Metodo e percorso | Contratto |
| --- | --- |
| `GET /api/orari` | Settimana di apertura, inclusi i giorni chiusi e l’eventuale ultimo ingresso. |
| `POST /api/richieste-informazioni` | Registra `nome`, `email`, `categoria` e `messaggio`. Risponde `201` senza restituire dati personali. `400` per input invalido e `429` per limite invii. |
| `GET /api/admin/orari` | Settimana e sessioni future incompatibili. |
| `PUT /api/admin/orari` | Salva sette giorni distinti con `giorno`, `aperto`, `apertura`, `chiusura` e `ultimo_ingresso`; restituisce le sessioni da verificare. |
| `POST /api/admin/programmazioni/anteprima` | Dati della regola ed eventuale `regola_id`. Restituisce `sessioni` UTC, `gia_presenti`, `trascorse` e `problemi`. |
| `GET /api/admin/richieste-informazioni` | Registro paginato con `categoria`, `stato` (`nuova` o `gestita`) e `pagina`. |
| `PATCH /api/admin/richieste-informazioni/{id}` | Accetta `{"gestita": true}`, registrando la prima data di gestione. |

`GET /api/admin/dashboard` accetta `periodo` (`oggi`, `7`, `30` o `personalizzato`), `da` e `a` per l’intervallo, `modalita` e `categoria`. Restituisce anche `posti_disponibili` e `per_fascia`. In assenza di periodo continua a usare le sessioni future. `GET /api/admin/prenotazioni` accetta `q`, combinabile con i filtri già disponibili. `GET /api/esperienze?dettagli=1` aggiunge `prossima` con una fascia reale e i posti rimasti o `null`. Le rotte amministrative continuano a richiedere autenticazione e CSRF sulle scritture.

### Aggiornamento SQLite e seed

Dallo schema del commit `417d5c0` la migrazione aggiunge le due tabelle e inizializza la settimana. Il backup precede le scritture. Le righe di amministratori, sessioni, prenotazioni e programmazioni restano identiche alla copia precedente. La seconda esecuzione riconosce lo schema aggiornato. In un database nuovo `init-db` crea la struttura e la settimana predefinita. Il README descrive l’aggiornamento Docker Desktop con conservazione del volume, la copia del backup e l’avvio locale.

Il seed usa i giorni e le fasce compatibili con gli orari configurati. Conserva le sessioni dei dataset già caricati, incluse quelle fuori dall’orario corrente, che vengono segnalate al personale. Su un database demo precedente aggiunge le sole richieste di esempio che mancano. I quattro messaggi fittizi hanno marcatori univoci e comprendono stati nuovi e gestiti. Nessuna prenotazione manuale viene sovrascritta.

### Collaudo della rifinitura

| Verifica | Esito |
| --- | --- |
| Suite Python | **83 test superati, 0 falliti, 0 saltati** con Python 3.12.14 e pytest 9.2.0. |
| Chromium | Verificati 1536×864 a fattore di scala del dispositivo 1,25, 1920×1080, 1366×768, 1280×720, 768×1024 e 390×844. Il test copre frecce, indicatori, tastiera e gesto touch, oltre a ricerca, anteprime settimanale e mensile, pacchetto, filtri, orari e gestione di un messaggio di prova. Nei viewport finali i controlli verificati erano visibili e la pagina non produceva overflow orizzontale. |
| Correzione responsive | A 390×844 la fila di indicatori poteva spingere le frecce fuori schermo. Gli indicatori si dispongono ora su più righe e il controllo completo è stato ripetuto. |
| Docker Compose | Verificati avvio con schema nuovo, seed ripetuto, rifiuto dello schema precedente da parte di `init-db`, migrazione con backup e seconda esecuzione. Sul volume derivato da `417d5c0` le tabelle precedenti coincidevano con la copia; account e codice già emesso funzionavano. Il seed ha aggiunto quattro richieste e ha riportato zero aggiunte al secondo passaggio. |
| Dataset di collaudo | 14 visite guidate, 3 mostre, 120 sessioni future, 5 storiche, 174 prenotazioni e 4 richieste di informazioni. Le quantità variano in base al giorno di caricamento e alle aperture configurate. |
| Controlli complementari | Sintassi JavaScript e dipendenze verificate. Le 45 coppie metodo–percorso delle tabelle corrispondono alla mappa Flask e i nove diagrammi Mermaid sono stati resi in Chromium. |

Il collaudo Docker è stato eseguito su Linux Cloud. Compose ha confermato il volume persistente e il binding locale predefinito su 8080. Per la prova in Cloud sono state utilizzate la porta 18083 e una CA temporanea del proxy, passata alla build come segreto. Gli screenshot sono in [docs/screenshot](docs/screenshot).

## Rifinitura del catalogo e del gestionale

Il catalogo usa il template `modello-visita` e la funzione `creaScheda` di `schede-catalogo.js` sia per le esperienze sia per «Cerca per giorno». La ricerca giornaliera conserva l’orario selezionato e il pulsante «Prenota». Le mostre hanno un’icona propria e uno sfondo avorio. Le schede mostrano il periodo, la prossima fascia ricavata dall’API, il prezzo e il pulsante «Scopri gli orari». Le visite guidate hanno frecce laterali e indicatori sotto il carosello. Lo scorrimento touch e i comandi da tastiera agiscono sullo stesso elenco. I collegamenti interni al catalogo seguono le sezioni disponibili dopo l’applicazione dei filtri.

Nel gestionale scorre l’area sotto le schede. I filtri di panoramica, sessioni, prenotazioni e richieste restano in alto quando il viewport è largo almeno 1081 px e alto almeno 700 px. Su schermi più compatti i filtri scorrono con la sezione per lasciare spazio ai risultati. Esperienze, Guide e Mostre temporanee condividono la griglia `gestione`, con elenco e modulo affiancati su desktop e impilati fino a 850 px. Aprendo una modifica, il focus passa al campo del titolo o del nome.

Il primo collaudo ha rilevato che il nuovo collegamento «Informazioni» faceva debordare la testata pubblica a 768 px. Fino a 900 px la navigazione occupa ora una riga dedicata. L’intervento riguarda i template Jinja, CSS e JavaScript vanilla.

### Verifiche eseguite

- **83 test superati** con Python 3.12.14 e pytest 9.2.0. La verifica della sintassi dei moduli JavaScript è passata.
- Il collaudo Playwright con Chromium su Linux ha superato i viewport CSS 1536×864 con fattore di scala 1,25, 1920×1080, 1366×768, 1280×720, 768×1024 e 390×844. Verifica frecce, indicatori, tastiera, gesto touch, ancore pubbliche, filtro del catalogo, schede per giorno, scorrimento interno e posizione dei filtri, disposizione delle anagrafiche e focus durante la modifica.
- Sul database dimostrativo temporaneo il collaudo ha esercitato anche la creazione di guide, mostre ed esperienze, la programmazione, la prenotazione combinata, l’annullamento, gli orari, il registro e le richieste di informazioni. Le catture desktop mostrano il percorso pubblico e le viste gestionali. [Screenshot del collaudo](docs/screenshot)

## Biglietteria differenziata e servizi ai visitatori

### Regole e implementazione

`tariffe.py` centralizza il listino in centesimi. L’ingresso intero è di 12 €, l’over 65 di 9 €, lo studente di 7 €, il junior di 4 € e il gratuito di 0 €. La gratuità riguarda la collezione permanente e ogni partecipante conta per la capienza. I requisiti si controllano alla biglietteria. Il sistema registra le quantità per tariffa, senza chiedere il motivo della gratuità o raccogliere documenti.

In questa fase storica il pacchetto famiglia si applicava al massimo una volta. Si veda il capitolo sulla semplificazione definitiva per le regole attuali. Copre due interi e due junior per 28 €. Le quantità degli stessi quattro partecipanti vengono sottratte alle categorie prima di calcolare gli ingressi aggiuntivi. Guida e mostra abbinata costano rispettivamente 6 € e 7 € a partecipante. La formula con guida e mostra applica uno sconto di 1 € a partecipante. L’ingresso alla sola mostra ha una tariffa unica di 10 €. L’audioguida costa 2 € per dispositivo per le formule con visita autonoma.

Il preventivo non impegna posti. La conferma rilegge capienza, compatibilità, quantità e listino sotto il lock `BEGIN IMMEDIATE`. Una sola transazione salva il codice hash, il totale e le righe storiche, con l’eventuale accesso abbinato. L’annullamento conserva il dettaglio economico e libera i posti in entrambe le sessioni. Per una prenotazione mista o familiare `prezzo_persona_cent` è nullo perché non esiste un unico prezzo applicato a tutti.

### Modello relazionale e migrazione

```mermaid
erDiagram
    SESSIONI ||--o{ PRENOTAZIONI : accesso_principale
    SESSIONI o|--o{ PRENOTAZIONI : accesso_abbinato
    PRENOTAZIONI ||--o{ RIGHE_TARIFFARIE : registra
    RIGHE_TARIFFARIE {
        int prenotazione_id PK, FK
        int posizione PK
        string codice
        string etichetta
        int quantita
        int prezzo_unitario_cent
    }
```

Dalla versione `cdca7e5`, `migrate-db` riserva la scrittura, salva una copia consistente del file SQLite con l’API di backup e crea esplicitamente la tabella figlia. Le tabelle precedenti conservano righe, credenziali, codici, importi e stati. L’assenza di dettaglio identifica le prenotazioni anteriori alla biglietteria differenziata. La migrazione è idempotente. Il README descrive l’aggiornamento PowerShell con Docker Desktop e il caricamento facoltativo degli esempi. [Procedura di aggiornamento](README.md#aggiornamento-di-un-volume-sqlite-della-versione-precedente)

### Contratti API aggiornati

| Metodo e percorso | Contratto |
| --- | --- |
| `GET /api/listino` | Aggiunge `categorie`, `famiglia` e `supplementi`. Il prezzo sulle formule indica il riferimento intero. |
| `POST /api/preventivo` e `POST /api/prenotazioni` | Accettano `quantita_tariffe` come oggetto con chiavi `intero`, `over65`, `studente`, `junior`, `gratuito` e valori interi da 0 a 10. Il totale dei posti deve essere da 1 a 10. `famiglia` è un booleano facoltativo. Con il solo campo `posti` vale la tariffa intera. Per la sola mostra si usa `intero` per il biglietto unico. |
| Riepilogo del preventivo, della conferma e del registro | `dettaglio_tariffe` contiene `codice`, `etichetta`, `quantita` e `prezzo_unitario_cent`. L’amministrazione riceve anche `tariffe_legacy` e gli importi storici disponibili. |
| `GET /api/mostre` e `GET /api/admin/mostre` | Aggiungono `stato` con valori `in_corso`, `prossima` e `archivio`, calcolato sul giorno corrente di Roma. Per l’API pubblica l’eventuale parametro `data` filtra il periodo espositivo. |

### Catalogo pubblico e dataset

Le date di apertura e chiusura sono incluse nel periodo. Le mostre archiviate riusano la scheda del catalogo per titolo, descrizione e periodo. Il backend respinge accessi già iniziati e sessioni fuori periodo. La testata pubblica usa una soglia di scorrimento per riapparire in forma compatta e rimane accessibile quando un controllo ha il focus o il menu è aperto.

«Prima di salpare», il Caffè Atlante, la rete ospiti dimostrativa e le condizioni del listino sono contenuti originali richiesti per il museo immaginario. Per questi testi e per le tariffe non sono state consultate fonti museali esterne. Gli orari del caffè derivano dall’intersezione tra la fascia 10:00–17:30 e l’apertura già restituita da `GET /api/orari`.

Il dataset nuovo distribuisce categorie, gratuità, famiglie, supplementi e audioguide nelle prenotazioni fittizie, comprese quelle annullate. Per un dataset precedente, `seed-demo` aggiunge una mostra d’archivio, completa gli stati espositivi mancanti secondo il calendario e crea tre ordini dimostrativi su una nuova fascia della collezione. Il marcatore dell’archivio evita di ripetere l’aggiornamento. Le date sono relative al primo caricamento. Se gli orari configurati impediscono di creare gli esempi, la transazione viene annullata.

### Collaudo eseguito

- La suite Python ha completato **99 test superati, 0 falliti, 0 saltati**. La traccia SQL verifica che lettura, inserimento della prenotazione e inserimento delle righe tariffarie avvengano sulla connessione riservata da `BEGIN IMMEDIATE`. Le prove coprono anche capienza dei gratuiti, sconti, pacchetti, aggiornamento del listino, migrazione e annullamento.
- Il collaudo Docker Compose su Linux Cloud è partito da un database creato e popolato con `cdca7e5`. `init-db` ha rilevato la versione precedente. Dopo `migrate-db`, le tabelle confrontate coincidevano con la copia e con il backup. La seconda migrazione non ha creato un altro backup. Il seed ha aggiunto tre ordini tariffari. Alla seconda esecuzione non ha aggiunto duplicati. Il controllo delle chiavi esterne è passato. La build Cloud ha richiesto la CA del proxy come segreto BuildKit in una copia temporanea del Dockerfile.
- La sintassi JavaScript e le dipendenze Python sono state verificate. Tutti i 10 diagrammi Mermaid del documento sono stati resi in Chromium.
- Il collaudo Playwright con Chromium ha superato i viewport CSS 1536×864 a scala 1,25, 1920×1080, 1366×768, 1280×720, 768×1024 e 390×844. Ha verificato il menu da tastiera, la testata in scorrimento, il carosello touch, gli stati delle mostre, il preventivo misto, l’annullamento e l’orario anticipato del caffè. Durante il collaudo il ridimensionamento della testata poteva innescare uno scorrimento compensativo di Chromium. La pagina pubblica ora disabilita quella compensazione. Dopo la correzione, la prova mirata sulla testata è passata cinque volte per ciascun viewport. [Catture del collaudo](docs/screenshot)

## Listino configurabile e nuova navigazione del gestionale

### Listino corrente e prezzi storici

La tabella `voci_listino` contiene le undici voci correnti, identificate dal codice tariffario. Gli importi sono centesimi interi e la descrizione spiega la voce nel gestionale. I valori iniziali sono usati da `init-db` e `migrate-db` per inserire le voci assenti. Il sito pubblico, il preventivo, il seed e la conferma leggono gli importi da SQLite. Le regole dei pacchetti e le quantità ammesse restano nel codice.

Quando l’amministratore salva una modifica, il servizio riserva la scrittura con `BEGIN IMMEDIATE` e aggiorna la sola voce corrente. La gratuità ha importo zero. L’importo corrente di ogni voce è non negativo. La validazione rifiuta importi non interi, segni incompatibili e codici sconosciuti.

Il preventivo e la conferma leggono le voci una volta per operazione. La conferma usa la stessa transazione che verifica la capienza dei due accessi. Il browser invia il totale e un riferimento calcolato sulle quantità e sui prezzi unitari applicati. Se il listino è cambiato, il server risponde con `409` e la pagina chiede di controllare il nuovo riepilogo prima di confermare. Il riferimento rileva anche due variazioni che si compensano e lasciano lo stesso totale. Importi e righe già confermati restano nelle tabelle storiche e vengono letti dal registro, dalla dashboard e dalle viste amministrative.

```mermaid
erDiagram
    PRENOTAZIONI ||--o{ RIGHE_TARIFFARIE : conserva
    PRENOTAZIONI {
        int id PK
        int totale_cent
    }
    RIGHE_TARIFFARIE {
        int prenotazione_id PK, FK
        int posizione PK
        string codice
        int quantita
        int prezzo_unitario_cent
    }
    VOCI_LISTINO {
        string codice PK
        string descrizione
        int prezzo_cent
    }
```

Il codice della riga storica identifica la voce applicata. Il suo prezzo è un valore registrato alla conferma e resta indipendente dalla voce corrente.

### Contratti API

| Metodo e percorso | Contratto |
| --- | --- |
| `GET /api/listino` | Restituisce la stessa struttura pubblica della versione precedente con valori letti da SQLite. L’HTML include la stessa fotografia per evitare una richiesta extra al caricamento. |
| `GET /api/admin/tariffe` | Elenca le undici voci ordinate con `codice`, `etichetta`, `descrizione` e `prezzo_cent`. Richiede la sessione amministrativa. |
| `PATCH /api/admin/tariffe/{codice}` | Aggiorna `prezzo_cent` intero e restituisce la voce aggiornata. Richiede sessione e CSRF. Restituisce `400` per una modifica non valida e `404` per un codice sconosciuto. |
| `POST /api/preventivo` | Restituisce anche `riferimento_preventivo`, relativo alle righe applicate. |
| `POST /api/prenotazioni` | Accetta il riferimento insieme a `totale_cent`. Se uno dei due è fornito e non coincide, risponde con `409 totale_modificato` e non crea una prenotazione. I client precedenti possono ancora confermare direttamente ai valori correnti. |
| `GET /api/mostre` | Aggiunge `illustrazione` per la sola esposizione dimostrativa associata alla carta nautica esistente. |

### Interfaccia e aggiornamento

Il gestionale scorre come documento. La testata e i filtri seguono il contenuto. Solo la barra delle sezioni è sticky, con scorrimento orizzontale quando le schede non entrano nella larghezza disponibile. La nuova scheda Tariffe riusa la disposizione elenco e modulo delle altre anagrafiche. Quando si modifica una voce, il campo riceve il focus sotto la barra.

Nel sito pubblico, «Esplora» riporta al catalogo delle esperienze e «Prenota» apre la ricerca per giorno. «Organizza la visita» raccoglie i collegamenti ai prezzi, agli orari, ai servizi e ai contatti. L’annullamento e l’accesso amministrativo sono raggiungibili dal footer. La mostra in corso ha precedenza nella composizione. In sua assenza viene evidenziata la prima per data di apertura tra le future. Le restanti rimangono consultabili e l’archivio conserva le mostre concluse.

L’impaginazione non riprende siti museali esterni. Per il percorso dimostrativo sulle rotte è stata riutilizzata la carta nautica originale, già introdotta nel progetto con `e92d9d8`. Per le esposizioni prive di un’immagine associata, il riquadro usa uno sfondo grafico del progetto. [Asset locale](museodigitale/static/media/carta-nautica.webp)

La procedura PowerShell conserva volume e chiave. Dallo schema `f51c8a2`, la migrazione salva il backup SQLite e crea soltanto `voci_listino` in una transazione. Una seconda esecuzione riconosce lo schema aggiornato. [Procedura e copia del backup](README.md#aggiornamento-di-un-volume-sqlite-della-versione-precedente)

### Verifiche eseguite

- **114 test pytest superati, 0 falliti, 0 saltati.** La suite copre autenticazione e CSRF, validazione, cambio dei prezzi, preventivi già aperti, letture concorrenti, storico, capienza, gruppi misti, famiglia, pacchetti e rollback della migrazione.
- Chromium con Playwright ha superato i viewport 1536×864 a scala 1,25, 1920×1080, 1366×768, 1280×720, 768×1024 e 390×844. Il test misura lo scorrimento del documento, l’assenza di uno scroll verticale nel contenuto amministrativo e la permanenza della barra. Verifica inoltre la disposizione delle quattro anagrafiche, la mostra in evidenza anche dopo un filtro e il menu pubblico. Nel percorso completo ha portato il prezzo studente da 7 a 9 €, verificato il passaggio del preventivo da 81 a 83 € con una seconda conferma e riletto 83 € nel registro dopo avere ripristinato il prezzo a 7 €. [Catture del collaudo](docs/screenshot)
- In Docker Compose su Linux Cloud è stata usata una copia popolata con `f51c8a2`. `init-db` ha chiesto la migrazione. `migrate-db` ha creato il backup e caricato le undici voci iniziali. Le tabelle precedenti confrontate, incluse prenotazioni, righe storico-tariffarie e account, coincidevano con la copia e con il backup. Ripetendo migrazione e seed non sono stati aggiunti duplicati. La build Cloud ha usato la CA del proxy come segreto BuildKit in una copia temporanea del Dockerfile.
- La sintassi JavaScript e le dipendenze Python sono state verificate. Tutti gli 11 diagrammi Mermaid sono stati resi in Chromium.

## Rifinitura del modulo di prenotazione

Il modulo dispone in due colonne le scelte della visita e i dati del referente, a sinistra, e i biglietti con il preventivo, a destra. Sullo schermo stretto segue lo stesso ordine in una colonna. I prezzi e i requisiti delle categorie provengono dal listino SQLite caricato all’apertura. La sezione famiglia confronta il pacchetto con il costo di due interi e due junior. Per la sola mostra si usa un unico contatore, con la tariffa prevista per l’esposizione.

I pulsanti dei contatori aggiornano gli stessi campi numerici usati dalla tastiera. Il limite complessivo deriva dalla capienza residua e scende alla disponibilità più bassa se si abbinano due accessi. Gli ingressi gratuiti concorrono alla capienza. Le quantità determinano anche l’idoneità al pacchetto famiglia e il numero massimo di audioguide.

Il preventivo conserva il debounce di 300 ms, la verifica delle risposte obsolete e l’endpoint `POST /api/preventivo`. Durante la richiesta il riepilogo rimane in vista con un’indicazione di attesa e la conferma disabilitata. Le righe allineano quantità e prezzi unitari ricevuti dal server. Se il listino cambia fra preventivo e conferma, il nuovo importo va confermato esplicitamente. L’aggiornamento riguarda il frontend e si applica al volume SQLite esistente senza migrazione.

### Verifiche eseguite

- **114 test pytest superati, 0 falliti, 0 saltati.**
- Playwright con Chromium ha superato i sei viewport CSS da 1536×864 a 390×844, incluso 1536×864 con scala 1,25. Ha verificato tastiera e contatori, gruppo misto con gratuità, famiglia, limite dei partecipanti, audioguide, sola mostra, preventivo automatico, una risposta ritardata rispetto al preventivo più recente, variazione del listino, conferma e annullamento.
- Le catture mostrano il modulo completo, a larghezza desktop e mobile. [Desktop](docs/screenshot/prenotazione.png) · [Mobile](docs/screenshot/prenotazione-mobile.png) · [Preventivo aggiornato](docs/screenshot/riepilogo-tariffe.png)

## Catalogo unificato, disponibilità e biglietteria

### Catalogo pubblico

La sezione **Visite e mostre** usa una sola area per le tre tab. `collegaCarosello` riceve l’etichetta della vista, riusa lo stesso osservatore e ricalcola i comandi al cambio del contenuto. `creaScheda` rimane il renderer condiviso dal carosello, dall’archivio e dalla ricerca cronologica per giorno. La mostra in corso precede le future e può usare l’illustrazione originale del progetto. Le altre esposizioni attive usano schede più compatte. La navigazione per frammento attiva il percorso e la tab di destinazione e apre l’archivio quando richiesto. La testata mantiene l’accesso ad Amministrazione anche nel menu compatto.

I cinque simboli social sono tracciati SVG locali disegnati per il prototipo e privi di link. Il file non incorpora risorse o librerie di terze parti. I nomi e i marchi appartengono ai rispettivi titolari. Il Museo Egizio, indicato dal committente come riferimento funzionale, ha fornito lo spunto generale per la presentazione delle tariffe, il calendario e il riepilogo persistente. Testi, composizione grafica, codice e risorse visive di Museo Atlante sono propri del progetto. [Museo Egizio](https://www.museoegizio.it/) · [Simboli social](museodigitale/static/media/social.svg)

### Prenotazione e capienza

`calendario.js` visualizza una settimana da lunedì a domenica e abilita le date fornite dall’API. Il backend filtra le fasce future per capienza, orari di apertura e periodo espositivo. Per le formule combinate raggruppa le fasce delle mostre per giorno a Roma e controlla che almeno una coppia rispetti l’ordine, la durata e l’eventuale margine di 15 minuti dopo la visita guidata. Il calendario richiede l’elenco delle date in una chiamata per selezione. Le fasce orarie si caricano soltanto quando il visitatore sceglie un giorno. Le sessioni restano salvate in UTC.

Il selettore offre cinque formule. Partendo da una mostra, il modulo conserva la fascia iniziale nel giorno corrispondente quando è disponibile e cerca il primo accesso compatibile. Quando cambia la formula, il modulo riutilizza le selezioni ancora compatibili. Il visitatore può scegliere un altro giorno o togliere il vincolo sulla mostra. Le date e le fasce trattano la disponibilità per almeno un posto per accesso. Il preventivo e la conferma verificano entrambe le capienze per il gruppo effettivo.

La colonna delle scelte contiene il calendario, gli orari, l’elenco verticale dei biglietti e il referente. `position: sticky` mantiene visibile **La tua visita** entro i confini della prenotazione. Il riepilogo torna nel flusso su schermi stretti o se l’altezza supera lo spazio disponibile. `aggiornaPreventivo` e `calcola` mantengono il debounce di 300 ms, invalidano le risposte obsolete e disabilitano la conferma durante il ricalcolo.

```mermaid
flowchart LR
    P["Browser: catalogo, calendario e riepilogo"] -->|HTTP JSON| F["Flask: API pubbliche e amministrative"]
    F --> D["Python: disponibilità, abbinamenti e tariffe"]
    D --> S["SQLAlchemy e SQLite: listino, sessioni e storico"]
```

```mermaid
flowchart TD
    A["Scegli formula ed esperienza"] --> B["API date e fasce prenotabili"]
    B --> C["Seleziona gli accessi compatibili"]
    C --> D["Scegli biglietti e servizi"]
    D --> E["API preventivo: verifica posti e calcola prezzi"]
    E --> F["Conferma con referente e riferimento preventivo"]
    F --> G["BEGIN IMMEDIATE: ricontrolla capienza e listino"]
    G -->|Dati invariati| H["Registra un ordine e le righe storiche, poi restituisce il codice"]
    G -->|Disponibilità o prezzi cambiati| I["Aggiorna le scelte o presenta il nuovo totale"]
```

### Tariffe e modello dati

`tariffe.py` calcola i partecipanti come somma di quantità per posti rappresentati. Ogni biglietto individuale vale un posto, Famiglia 2+2 ne vale quattro. La famiglia si seleziona direttamente e conserva il prezzo di listino anche quando i quattro ingressi individuali costerebbero meno. Bambini e Gratuità sono due voci a zero. Per bambini e junior, se il gruppo è senza famiglie, occorrono un biglietto per l’accompagnatore e la conferma esplicita che un adulto partecipa. I requisiti si verificano in biglietteria.

La guida ha quantità uno per prenotazione. La mostra abbinata usa il numero delle persone e l’audioguida il numero dei dispositivi. Con il listino iniziale, due famiglie costano 62 € con guida e 118 € con guida e mostra.

```mermaid
erDiagram
    SESSIONI ||--o{ PRENOTAZIONI : "primo accesso"
    SESSIONI |o--o{ PRENOTAZIONI : "secondo accesso"
    PRENOTAZIONI ||--o{ RIGHE_TARIFFARIE : "righe applicate"
    PRENOTAZIONI {
        int id PK
        int sessione_id FK
        int sessione_mostra_id FK
        int posti "partecipanti effettivi"
        int totale_cent "importo confermato"
    }
    RIGHE_TARIFFARIE {
        int prenotazione_id PK, FK
        int posizione PK
        string codice "ad esempio famiglia"
        int quantita "pacchetti, ingressi o servizi"
        int prezzo_unitario_cent "importo alla conferma"
    }
    VOCI_LISTINO {
        string codice PK
        string descrizione
        int prezzo_cent "importo corrente"
    }
```

SQLite riusa le strutture esistenti. `init-db` aggiunge `bambini` in modo idempotente e aggiorna le precedenti descrizioni iniziali di famiglia e gratuità. I prezzi personalizzati rimangono nel listino corrente e gli ordini storici mantengono importi, etichette, quantità, sessioni e codice. La conferma conserva un solo ordine in una transazione. L’annullamento libera i posti in entrambi gli accessi. Gli esempi aggiunti dal seed usano marcatori stabili e dipendono dalle fasce dimostrative future compatibili. [Aggiornamento Docker](README.md#aggiornamento-da-f9fb50a)

### Contratti API attuali

| Contratto | Comportamento |
| --- | --- |
| `GET /api/listino` | `categorie` include `bambini` e `famiglia`. Ogni voce indica `persone` e `unita`. `prezzo_persona_cent` è il riferimento intero e `quota_prenotazione_cent` la quota fissa della formula. |
| `GET /api/esperienze/{id}/date?prenotabili=1` | Restituisce una lista ordinata di date ISO locali con almeno una fascia prenotabile. Accetta `formula`, `mostra_id` (esperienza) e `sessione_mostra_id` (fascia fissata nel giorno selezionato). Senza `prenotabili=1` conserva la risposta precedente, comprese le date esaurite. |
| `GET /api/esperienze/{id}/sessioni?prenotabili=1` | Usa gli stessi filtri e restituisce le fasce prenotabili con la paginazione esistente e il filtro `data`. |
| `GET /api/sessioni/{id}/abbinamenti` | Dal museo cerca fasce della mostra successive. Dalla mostra cerca fasce museo precedenti e compatibili. |
| `POST /api/preventivo` e `POST /api/prenotazioni` | `quantita_tariffe.famiglia` indica il numero di pacchetti. `posti` rappresenta le persone effettive e, quando inviato insieme alle quantità, deve coincidere con il totale. `accompagnamento` è booleano. Il flag storico `famiglia: false` è accettato, mentre `true` e valori diversi da `false` producono `400`. Le famiglie compaiono in `dettaglio_tariffe`. |
| `GET /api/admin/tariffe` e `PATCH /api/admin/tariffe/{codice}` | Il listino presenta undici voci e le relative unità. Le modifiche richiedono sessione e CSRF. Bambini e Gratuità mantengono importo zero. |

### Collaudo e limiti

- **pytest: 138 superati, 0 falliti, 0 saltati.** La suite copre quantità famiglia e individuali, minori, listino, disponibilità del calendario per giorno di Roma, capienza di entrambe le sessioni e conferma atomica. Il test di `BEGIN IMMEDIATE` controlla la connessione effettiva usata anche per leggere orari, capienza e listino e scrivere l’ordine con le relative righe.
- **Chromium 156 con Playwright: 6 viewport superati, 0 falliti, 0 saltati.** Dimensioni CSS 1920×1080, 1536×864 a scala 1,25, 1366×768, 1280×720, 768×1024 e 390×844. Il collaudo ha verificato catalogo, testata e footer, tastiera e touch, mese selezionato, preselezione da Cerca per giorno, scorrimento naturale, riepilogo persistente, contatori, formule combinate in entrambe le direzioni, preventivi obsoleti, variazione del listino e annullamento. [Catture del collaudo](docs/screenshot)
- Durante il collaudo, il passaggio rapido tra le formule poteva lasciare nel DOM le fasce precedenti durante il caricamento. Il modulo le rimuove subito e conserva in memoria soltanto le scelte da ripristinare se compatibili. Il collaudo aspetta le opzioni effettivamente visibili e abilitate della nuova formula.
- Un aggiornamento con Docker Compose su Linux ha riletto una copia SQLite prodotta da `f9fb50a`. La verifica ha conservato account e righe storiche, incluso un prezzo famiglia personalizzato a 32,50 €. Sono stati aggiunti tre esempi dopo l’aggiornamento e zero dopo il riavvio. La prima build nel Cloud ha incontrato un errore TLS del proxy verso PyPI. Per eseguire il collaudo è stato montato il certificato del proxy in una copia temporanea del Dockerfile, lasciando la configurazione del repository invariata.
- La disponibilità del calendario è una fotografia al momento della richiesta. Il preventivo e la conferma la ricontrollano. Un calendario demo senza fasce future compatibili può mostrare meno esempi di prenotazione.

### Rifinitura della testata e del listino pubblico

La testata centra i collegamenti di navigazione. Prenota è l’azione principale anche nella copertina, mentre Amministrazione è all’estrema destra. Sui telefoni stretti l’accesso è rappresentato dall’icona utente con nome accessibile. [Desktop](docs/screenshot/homepage.png) · [Mobile](docs/screenshot/homepage-mobile.png)

Biglietti principali, supplementi e note occupano aree distinte. La pagina prende importi e unità dal listino SQLite e mantiene gli stessi nomi delle categorie della prenotazione. Il collaudo ha modificato gli importi di audioguida e sola mostra in una copia SQLite e ha verificato la visualizzazione dei nuovi prezzi e la risposta di `GET /api/listino`. [Listino desktop](docs/screenshot/biglietti-tariffe.png) · [Listino mobile](docs/screenshot/biglietti-tariffe-mobile.png)

La suite pytest ha superato 138 test. Chromium ha superato i sei viewport del collaudo completo, compresi 1920×1080, 1536×864 a scala 1,25 e 390×844. Il controllo verifica che l’accesso amministrativo resti a destra, che le unità dei supplementi siano leggibili insieme agli importi e che il listino mobile disponga le sezioni in una sola colonna.

## Dataset dimostrativo definitivo

Il comando `reset-demo` usa il generatore esistente per creare esperienze, mostre, programmazioni, sessioni e prenotazioni. Le ricorrenze rispettano gli orari del giorno della settimana. Per le sessioni storiche viene usato lo stesso controllo su apertura, periodo espositivo e turni, con un percorso esplicito che ammette appuntamenti passati. Le combinazioni richiedono due accessi compatibili nello stesso giorno e capienza residua su entrambi. Nel calendario dei primi sette giorni si riservano fasce compatibili con almeno otto persone. La distribuzione pesa maggiormente il fine settimana e comprende sessioni libere, parzialmente occupate, quasi esaurite ed esaurite.

`Random(seed)` controlla la distribuzione dei gruppi, le quantità e gli annullamenti. Seed, data locale a Roma e configurazione determinano la distribuzione logica. I codici sono generati separatamente con il modulo standard `secrets`. Le righe tariffarie vengono calcolate dal listino SQLite in vigore e restano salvate nello storico.

Il reset richiede `MUSEO_AMBIENTE_DEMO=1` e conferma esplicita. Una firma del dataset operativo, conservata sul primo contatto dimostrativo, riconosce le righe generate ancora intatte. Qualunque modifica rende il dataset di origine incerta ai fini del reset ordinario. L’opzione `--tutti-dati-operativi` consente di rigenerare anche un ambiente misto con una seconda conferma testuale. Sotto il lock SQLite, il comando verifica che le righe operative siano ancora quelle mostrate prima della conferma, salva un backup consistente, rigenera i dati e controlla l’integrità prima del commit. Account, orari, listino e configurazione restano disponibili. [Comandi e ripristino](README.md#dataset-dimostrativo-definitivo)

`verifica-dati` controlla riferimenti, orari, turni, periodi espositivi, capienze, compatibilità, quantità, date e totali utilizzando una fotografia in sola lettura. Segnala gli identificativi delle violazioni e distingue gli ordini senza composizione tariffaria e le sessioni esplicitamente marcate come ereditate.

Nella prova della versione `41a6500` su una copia di `c480505`, seed 42 e data locale 8 dicembre 2026, il reset ha prodotto 23 esperienze, 5 guide, 8 mostre, 300 programmazioni, 596 sessioni (296 storiche e 300 future), 1.106 prenotazioni, 3.010 righe tariffarie e 30 richieste. Le 96 prenotazioni annullate rappresentano l’8,7%. Le prenotazioni comprendevano 547 visite autonome, 243 guidate, 206 sole mostre e 55 per ognuna delle due formule combinate. Restavano 536 posti su 24 fasce disponibili a sette giorni e 2.133 su 92 fasce a trenta giorni. La verifica ha riportato zero incongruenze e zero osservazioni legacy.

Nelle sessioni future c’erano 41 fasce vuote, 12 con un solo posto residuo e 24 esaurite. La suite finale ha superato 142 test, compresi i casi su orari personalizzati, ripetibilità, copia precedente, rollback e verifica di sola lettura. Su Docker Compose in Linux sono stati collaudati homepage, calendario, conferma di una prenotazione e dashboard. Il backup coincideva con il database precedente e il ripristino è stato verificato su un’altra copia temporanea. La build nel Cloud ha usato il certificato del proxy in una copia temporanea del Dockerfile.


### Verifiche conclusive del dataset e della prenotazione

Il generatore dimostrativo fa terminare anche le visite autonome e le mostre entro la chiusura e limita la fascia finale all’eventuale ultimo ingresso. Le regole generali degli ingressi restano le stesse. La generazione include la giornata di riferimento quando il museo è aperto e le coppie per otto persone sono riservate fra il giorno successivo e il settimo giorno.

Con seed 42, data 8 dicembre 2026 e orari iniziali, la prova conclusiva ha prodotto 600 sessioni, di cui 4 nella giornata di riferimento, e 1.103 prenotazioni. Nella giornata la dashboard contava 7 prenotazioni attive e la verifica rilevava 0 incongruenze. Con orari e listino personalizzati sono stati verificati ripetibilità, orari di chiusura, cinque formule e preventivi combinati per due famiglie entro sette giorni.

Le righe storiche memorizzano importi e quantità, senza una versione delle regole. Per la guida e per l’eventuale sconto storico, la verifica accetta una quota per prenotazione oppure una quantità pari ai partecipanti secondo la vecchia regola. Gli indirizzi email non entrano nella verifica. Una riga con quantità pari ai partecipanti può quindi risultare compatibile con lo storico anche quando la versione effettiva non è ricostruibile. I totali sono confrontati con le righe originali e non con il listino corrente.

`POST /api/prenotazioni` accetta ancora i client legacy che omettono `totale_cent`, `riferimento_preventivo` o entrambi. Ogni campo mancante assume il valore calcolato nella transazione di conferma. Ogni campo presente viene verificato e, se diverso dal valore corrente, la risposta è HTTP 409 `totale_modificato`. Il sito pubblico invia entrambi i campi dal preventivo aggiornato. In caso di modifica mostra il nuovo totale e richiede una nuova conferma. Durante l’invio blocca le scelte del modulo e le sblocca al termine. Il client conserva lo stato HTTP anche quando la risposta non è JSON e mostra un messaggio in italiano.

Il prototipo è eseguito in locale tramite il server di sviluppo Flask. Il login è privo di rate limiting. La pubblicazione su Internet richiederebbe HTTPS, un server di produzione e ulteriori protezioni per l’autenticazione e l’esposizione del servizio.


## Semplificazione definitiva del listino

La formula museo guidato + mostra somma ingressi, supplemento guida e supplemento mostra. Gli importi iniziali sono 6 € per prenotazione, 7 € per partecipante alla mostra abbinata e 2 € per dispositivo per l’audioguida nelle formule autonome. I valori sono letti dal listino corrente. La formula guidata con mostra costa inizialmente 25 € per un adulto, 62 € per una famiglia e 118 € per due famiglie.

`init-db` ritira `sconto_pacchetto` da `voci_listino` in modo idempotente. Il codice resta riconosciuto quando è già salvato nelle righe storiche della formula guidata + mostra. `verifica-dati` controlla sia gli ordini senza sconto sia quelli con lo sconto storico, usando gli importi salvati. L’aggiornamento non richiede modifiche allo schema e mantiene il vincolo SQLite che consente le righe storiche negative.

Su una copia del dataset di `38e8d14`, due esecuzioni di `init-db` hanno preservato tutte le prenotazioni, comprese 55 righe negative, e il prezzo guida personalizzato a 8,20 €. Il dataset rigenerato con seed 42 e riferimento 8 dicembre 2026 contiene 600 sessioni, 1.103 prenotazioni e 2.957 righe tariffarie. La verifica ha riportato zero incongruenze su entrambi i database. [Aggiornamento Docker](README.md#aggiornamento-del-listino)

La suite finale ha superato 148 test. Il collaudo Chromium mirato ha verificato il listino pubblico desktop e mobile, il riepilogo della formula combinata, la modifica di una tariffa nel gestionale e il flusso di conferma. [Catture aggiornate](docs/screenshot)

## Gestione utenti e separazione delle responsabilità

Il visitatore continua a consultare il sito pubblico e a prenotare. Nell’area riservata l’operatore organizza il calendario e prepara i gruppi, la guida consulta il proprio turno e l’amministratore governa utenti, configurazione e informazioni economiche. Questa separazione rappresenta responsabilità distinte di un’impresa culturale. Il principio del minimo privilegio riduce la circolazione di dati che una persona non usa nel proprio lavoro.

### Matrice dei permessi

| Operazione riservata | Amministratore | Operatore | Guida |
| --- | --- | --- | --- |
| Dashboard operativa e registro delle prenotazioni | Sì | Sì, con categorie e quantità dei biglietti | Solo conteggi dei propri appuntamenti |
| Importi storici, totali e indicatori economici | Sì | No | No |
| Creazione e modifica di sessioni, programmazioni, esperienze e mostre | Sì | Sì | No |
| Consultazione delle guide e degli orari | Sì | Sì | Solo orari dei propri appuntamenti |
| Modifica delle anagrafiche guide e degli orari | Sì | No | No |
| Listino amministrativo | Sì | No | No |
| Consultazione e gestione delle richieste di informazioni | Sì | Sì | No |
| Gestione account e reset password altrui | Sì | No | No |
| Cambio della propria password e logout | Sì | Sì | Sì |

Amministratore e operatore usano la stessa scheda per leggere messaggi e recapiti, filtrare e paginare il registro e segnare le richieste come gestite. Il backend applica la matrice a `GET /api/admin/richieste-informazioni` e `PATCH /api/admin/richieste-informazioni/{id}`. La modifica richiede il consueto token CSRF. Il flusso operatore è stato collaudato in Chromium a 1536×864 e 390×844. [Desktop](docs/screenshot/richieste-operatore.png) · [Mobile](docs/screenshot/richieste-operatore-mobile.png)

### Modello ER e migrazione

`Utente` usa la tabella fisica preesistente `amministratori`. Le colonne RBAC sono ruolo, stato, nome visualizzato, versione della sessione e identificativo guida. La chiave univoca su `guida_id` ammette più valori nulli e al massimo un account per guida. Il vincolo di coerenza richiede il riferimento per il ruolo guida e lo esclude per gli altri ruoli. Il nome di una guida proviene sempre dalla relazione. Per gli account amministrativi precedenti il nome visualizzato può essere ricavato dallo username.

```mermaid
erDiagram
    GUIDA |o--o| UTENTE : "profilo associato"
    GUIDA |o--o{ SESSIONE : "svolge"
    SESSIONE ||--o{ PRENOTAZIONE : "primo accesso"
    SESSIONE |o--o{ PRENOTAZIONE : "secondo accesso"
    PRENOTAZIONE ||--o{ RIGA_TARIFFARIA : "conserva importi"
    UTENTE {
        int id PK
        string username UK
        string nome_visualizzato
        string password_hash
        string ruolo
        bool attivo
        int versione_sessione
        int guida_id FK, UK
    }
    GUIDA {
        int id PK
        string nome
        bool attiva
    }
```

`migrate-db` crea un backup consistente e applica le modifiche in una transazione. Mantiene ID, username, hash e tutte le tabelle museali. Una seconda esecuzione riconosce lo schema aggiornato. `init-db` crea lo schema completo nelle nuove installazioni e riconosce un volume da migrare. `crea-admin` resta il bootstrap. La CLI protetta `crea-utenti-demo` richiede le password e associa l’account guida a una guida attiva libera con appuntamenti futuri. Il reset demo conserva per ID le guide collegate agli account. Le guide attive così conservate partecipano alla nuova programmazione. Se una guida museale viene disattivata dopo avere riassegnato gli impegni futuri, il suo account viene disattivato nella stessa transazione e le assegnazioni passate restano consultabili dal gestionale. La riattivazione dell’account richiede una guida attiva e un intervento esplicito dell’amministratore. [Aggiornamento e comandi CLI](README.md#aggiornamento-alla-gestione-utenti)

### Casi d’uso UML

```mermaid
flowchart LR
    V[Visitatore pubblico]
    A[Amministratore]
    O[Operatore]
    G[Guida]
    subgraph Museo Atlante
        P([Consulta il catalogo e prenota])
        B([Accede e cambia la propria password])
        L([Consulta dashboard e prenotazioni operative])
        C([Pianifica attività e assegna guide])
        D([Gestisce account e configurazione])
        E([Consulta importi e indicatori economici])
        F([Consulta la propria agenda])
    end
    V --- P
    A --- B & L & C & D & E
    O --- B & L & C
    G --- B & F
```

### Autenticazione, autorizzazione e dati

Il login verifica l’hash scrypt e lo stato dell’account. Il cookie Flask firmato contiene l’identità e la versione della sessione. Per ogni richiesta protetta il server legge l’account corrente, applica una matrice statica di permessi e controlla il token CSRF per le scritture. Un cambio ruolo si applica alla richiesta successiva anche per una sessione già aperta. Cambio password, reset della password e disattivazione incrementano la versione e revocano i cookie precedenti. Dopo il cambio della propria password il browser riceve un nuovo cookie e un nuovo token. Gli username e le associazioni univoche, l’ultimo amministratore attivo e i vincoli sul proprio account sono controllati sotto `BEGIN IMMEDIATE`.

Le API del registro e delle singole sessioni, inclusa la rotta legacy `/api/admin/visite/{id}/prenotazioni`, proiettano per l’operatore soltanto i dati necessari alla gestione dei gruppi. Le categorie sono accompagnate dalle quantità, mentre le righe economiche, i prezzi e i supplementi economici rimangono riservati. Anche la query della dashboard operatore omette la somma degli importi. La guida riceve orari e conteggi aggregati sulle sessioni associate al suo account. L’API dell’agenda usa la relazione lato server e non espone nominativi, email o codici dei visitatori.

```mermaid
sequenceDiagram
    actor Persona
    participant Browser
    participant Flask
    participant SQLite
    Persona->>Browser: Inserisce username e password
    Browser->>Flask: POST login con token CSRF
    Flask->>SQLite: Legge account, stato e hash
    Flask->>Flask: Verifica le credenziali
    Flask-->>Browser: Cookie firmato e destinazione del ruolo
    Browser->>Flask: Richiesta a una rotta riservata
    Flask->>SQLite: Rilegge stato, ruolo e versione
    Flask->>Flask: Controlla matrice dei permessi e CSRF sulle scritture
    alt Autorizzata
        Flask-->>Browser: Dati consentiti al ruolo
    else Identità assente o sessione revocata
        Flask-->>Browser: HTTP 401
    else Permesso assente o token CSRF errato
        Flask-->>Browser: HTTP 403
    end
```

| API o pagina | Contratto |
| --- | --- |
| `GET /api/admin/sessione`, `POST /api/admin/login` | Stato della sessione, token e profilo essenziale. Il login restituisce la destinazione autorizzata. |
| `GET /api/admin/utenti`, `POST /api/admin/utenti`, `PATCH /api/admin/utenti/{id}` | Gestione account per amministratori con CSRF sulle scritture. |
| `POST /api/admin/profilo/password` e `/admin/profilo` | Cambio password per il proprio account con verifica della password attuale e nuova conferma. |
| `GET /api/admin/appuntamenti` e `/admin/appuntamenti` | Agenda della guida autenticata. Il parametro `periodo` accetta `oggi`, `7`, `30` o `storico`. |
| Dashboard, registro e prenotazioni per singola sessione | Le risposte amministrative sono complete. Quelle dell’operatore sono operative. |

Il prototipo mantiene ruoli fissi, cookie di sessione firmati e credenziali locali gestite dall’amministratore. Un impiego su Internet richiederebbe HTTPS, un server di produzione, protezioni aggiuntive per il login e, secondo le esigenze, audit degli accessi e delle modifiche amministrative.

### Esito delle verifiche RBAC

La suite completa contiene 155 test. I casi positivi coprono login, pianificazione operatore, agenda personale, cambio password, migrazione e reset demo. I casi negativi verificano CSRF, accessi diretti, dati economici assenti nelle risposte operative e legacy, isolamento delle guide, associazioni duplicate e revoca delle sessioni. Due amministratori che tentano di disattivarsi a vicenda lasciano un amministratore attivo. Un errore simulato dopo le modifiche RBAC verifica la conservazione dello schema precedente e del backup.

Su una copia Docker del database di `0dad8c5`, il backup coincideva con il database precedente. La migrazione ha conservato l’account e tutti i dati museali, incluse 1.125 prenotazioni. La seconda esecuzione ha riconosciuto lo schema aggiornato e `verifica-dati` ha riportato 0 incongruenze e 0 osservazioni legacy. Un reset di prova separato ha conservato l’account guida e lo stesso profilo associato. Per la build nell’ambiente Cloud è stato necessario montare il certificato del proxy come segreto di build.

Il collaudo RBAC in Chromium ha superato i viewport 1536×864 e 390×844 su Docker Compose. Il collaudo di regressione del sito pubblico e del gestionale amministrativo ha superato i sei viewport esistenti. [Utenti](docs/screenshot/utenti-admin.png) · [Dashboard amministratore](docs/screenshot/dashboard.png) · [Dashboard operatore](docs/screenshot/dashboard-operatore.png) · [Agenda guida](docs/screenshot/agenda-guida.png)

## Soddisfazione dei visitatori e miglioramento del servizio

### Processo e interfaccia

Il ciclo gestionale collega pianificazione del calendario, prenotazione, erogazione delle visite e raccolta delle valutazioni. La direzione può confrontare i dati dei diversi periodi o delle diverse esperienze per individuare problemi ricorrenti. Per esempio, un punteggio basso sugli orari può motivare una revisione delle fasce di accesso. Lo stesso indicatore può poi essere osservato dopo la modifica del servizio.

Nel sito pubblico, **La tua opinione** è raggiungibile dalla navigazione e dal footer. Il visitatore inserisce codice pubblico ed email della prenotazione. Il backend mostra i titoli, la formula e il giorno della visita dopo avere verificato che la prenotazione sia attiva, che tutte le attività siano concluse e che il questionario non sia già stato inviato. Per le formule combinate si attende il termine più tardo tra i due accessi. Ogni termine è calcolato dall’inizio della sessione più la durata registrata.

Le otto domande fisse riguardano prenotazione online, informazioni ricevute, accoglienza, organizzazione, contenuti culturali, orari, rapporto qualità-prezzo e soddisfazione complessiva. La scala Likert usa i valori da 1 (molto insoddisfatto) a 5 (molto soddisfatto), con 3 come valore neutro. I gruppi radio HTML hanno etichette numeriche e testuali, supportano la tastiera e partono senza selezioni. Il modulo mostra il numero di risposte completate e accetta fino a 1.000 caratteri facoltativi per le osservazioni, con un invito a evitare dati personali o sensibili. Dopo l’invio si mostra una conferma.

### Modello ER e migrazione

```mermaid
erDiagram
    VISITE ||--o{ SESSIONI : programma
    SESSIONI ||--o{ PRENOTAZIONI : accesso_principale
    SESSIONI |o--o{ PRENOTAZIONI : mostra_abbinata
    PRENOTAZIONI ||--o| FEEDBACK : riceve

    PRENOTAZIONI {
        int id PK
        int sessione_id FK
        int sessione_mostra_id FK
        string formula
    }
    FEEDBACK {
        int id PK
        int prenotazione_id FK, UK
        int punteggio_prenotazione
        int punteggio_informazioni
        int punteggio_accoglienza
        int punteggio_organizzazione
        int punteggio_contenuti
        int punteggio_orari
        int punteggio_qualita_prezzo
        int punteggio_complessivo
        text note
        datetime creato_il
    }
```

Il modello Code First in `modelli.py` aggiunge una sola tabella. I vincoli `CHECK` verificano il tipo intero e l’intervallo di ogni punteggio, oltre alla lunghezza della nota. La chiave esterna, obbligatoria e univoca, collega la risposta a un solo ordine. Formula, esperienze e sessioni sono ricavate tramite la prenotazione. Il timestamp è memorizzato in UTC.

`init-db` comprende la tabella nelle nuove installazioni. Su un database RBAC precedente, `migrate-db` crea un backup SQLite e aggiunge la tabella in un’unica transazione, con verifica delle chiavi esterne. La seconda esecuzione riconosce lo schema aggiornato. Il comando conserva il volume Compose, gli account con gli hash, le associazioni account-guida, gli storici, gli orari e i prezzi. Le istruzioni PowerShell sono nel [README](README.md#aggiornamento-a-feedback-e-gestione-utenti).

### API, validazione e invii concorrenti

| API | Accesso e contratto |
| --- | --- |
| `POST /api/feedback/verifica` | Pubblico. Riceve `email` e `codice` nel corpo JSON. Restituisce `200` con `esperienze`, `formula` e `data_visita` (data locale ISO). |
| `POST /api/feedback` | Pubblico. Riceve `email`, `codice`, gli otto campi `punteggio_*` del modello e l’eventuale `note`. Se valido, risponde `201` con `{"registrato": true}`. |
| `GET /api/admin/feedback` | Amministratore. Risponde `200` con `indicatori`, `medie`, `distribuzione` ed `elenco` paginato (dieci righe). |
| `GET /api/admin/dashboard` | Amministratore e operatore. Aggiunge `feedback_ricevuti` e `soddisfazione_media` riferiti alle visite concluse negli ultimi 30 giorni locali. |

Le due API pubbliche usano la stessa identificazione per hash del codice ed email normalizzata dell’annullamento. I dati di verifica viaggiano nel corpo delle richieste. Le risposte usano `Cache-Control: no-store`. Un codice o un’email errati restituiscono lo stesso `404`. Una prenotazione annullata, un’attività in corso o futura e un invio duplicato restituiscono `409` con il motivo. Punteggi mancanti, non interi, fuori scala e osservazioni troppo lunghe restituiscono `400`. Gli errori conservano la struttura JSON `errore.codice` e `errore.messaggio`.

La verifica preliminare serve a presentare il modulo. Al momento dell’invio il servizio ripete tutti i controlli sulla stessa connessione che esegue `BEGIN IMMEDIATE` e inserisce il record. La riserva di scrittura serializza i due tentativi concorrenti e il vincolo `UNIQUE` protegge il dato anche da altri percorsi di scrittura. Il JavaScript disabilita temporaneamente il pulsante di invio.

### Indicatori, filtri e autorizzazioni

La coorte comprende le prenotazioni attive con tutti gli accessi conclusi, filtrate per periodo, formula ed esperienza. La data è quella locale a Roma del termine dell’ultimo accesso. Gli intervalli di 7, 30 e 90 giorni includono oggi. La ricerca per esperienza può corrispondere a uno dei due accessi combinati, mantenendo una sola riga per prenotazione.

| Indicatore | Calcolo |
| --- | --- |
| Feedback ricevuti | Conteggio delle risposte filtrate. |
| Soddisfazione complessiva | Media dell’ottava domanda su 5. |
| Valutazioni positive | Risposte con punteggio complessivo 4 o 5 divise per le risposte filtrate, moltiplicate per 100. |
| Tasso di risposta | Prenotazioni idonee con feedback divise per tutte le prenotazioni idonee della stessa coorte, moltiplicate per 100. |
| Medie e distribuzione | Media di ogni domanda e numero di risposte per ciascun punteggio complessivo. |

Le medie e la percentuale positiva sono indisponibili quando mancano le risposte. Il tasso è indisponibile quando mancano le prenotazioni idonee. Il filtro del punteggio agisce su conteggio delle risposte, medie, distribuzione ed elenco. Il tasso resta riferito alla coorte di prenotazioni, perché il punteggio esiste soltanto per chi ha già risposto. Il filtro **Solo feedback con osservazioni** agisce esclusivamente sull’elenco. Le statistiche della Panoramica usano il proprio periodo di 30 giorni, indipendente dai filtri delle sessioni future.

`GET /api/admin/feedback` accetta `periodo` (`7`, `30` predefinito, `90` o `personalizzato` con `da` e `a` come date inclusive), `formula`, `esperienza` (ID del tipo di visita), `punteggio` (1–5), `solo_note=1` e `pagina`. L’elenco ordina le risposte dalla compilazione più recente. Ogni voce espone date, titoli, formula, otto punteggi e l’eventuale nota. I valori testuali sono inseriti nell’interfaccia come testo.

| Funzionalità feedback | Amministratore | Operatore | Guida |
| --- | --- | --- | --- |
| Media complessiva e conteggio in Panoramica | Sì | Sì | No |
| Scheda Feedback, altri indicatori e grafici | Sì | No | No |
| Dettaglio delle domande, incluso rapporto qualità-prezzo | Sì | No | No |
| Osservazioni | Sì | No | No |

Il backend applica la matrice RBAC alla richiesta API. Il registro del questionario non include nome, email, codice o importi. Le risposte dell’operatore contengono esclusivamente i due aggregati del questionario.

### Dataset e limiti

Il comando `reset-demo` campiona circa il 30% delle prenotazioni idonee con un generatore casuale dedicato. Le risposte includono tutte le valutazioni, con prevalenza di 4 e 5 e osservazioni originali facoltative. I timestamp sono compresi tra il termine dell’ultimo accesso e la mezzanotte locale della data di riferimento. Data e seed riproducono il campione lasciando invariato il flusso casuale del calendario e delle prenotazioni. Le chiavi pubbliche di prenotazione continuano a essere generate con casualità sicura. I feedback partecipano alla firma del dataset, sono cancellati prima degli ordini e sono rigenerati nella stessa transazione con backup e rollback.

`verifica-dati` controlla chiavi esterne, risposte multiple, intervalli dei punteggi, lunghezza delle note, stato della prenotazione e sequenza temporale rispetto agli accessi. Il reset controlla anche il limite superiore con l’istante di riferimento dello scenario, che può essere impostato a una data diversa da quella reale.

Le statistiche riguardano le prenotazioni, anche quando ciascuna copre più partecipanti. Il prototipo verifica l’idoneità temporale senza accertare la presenza fisica. Le statistiche demo derivano da dati sintetici. Le osservazioni sono valutate dal personale senza analisi automatica del sentiment.

### Verifiche eseguite

- `python -m pytest -q`: 189 test superati, inclusi i 155 casi precedenti. Le nuove prove coprono identificazione, idoneità, otto risposte, limiti delle note, transazioni concorrenti, vincoli SQLite, filtri, conteggi, paginazione, permessi, migrazione, integrità e riproducibilità.
- Chromium a 1536×1050 e 390×844: accesso da homepage, selezione tramite tastiera o touch, invio, rifiuto del duplicato, grafici, filtri, osservazioni e accessi per ruolo. [Identificazione](docs/screenshot/feedback-identificazione.png) · [Questionario](docs/screenshot/feedback-questionario.png) · [Conferma](docs/screenshot/feedback-conferma.png) · [Dashboard](docs/screenshot/feedback-dashboard.png) · [Osservazioni](docs/screenshot/feedback-osservazioni.png) · [Mobile](docs/screenshot/feedback-mobile.png)
- Docker Compose su volume temporaneo: inizializzazione da zero e aggiornamento dal database di `90bef1f` con backup confrontato riga per riga. Verificati idempotenza, 1.125 prenotazioni preservate e conservazione di ruoli, password, collegamento account-guida e configurazione. Il secondo avvio ha riletto i feedback dal volume. Per la build nell’ambiente Cloud è stato necessario montare il certificato del proxy come segreto di build.
- Reset con seed 42 e riferimento 9 dicembre 2026: 170 feedback per 567 prenotazioni idonee, 29,98% di risposta e 3,85/5 di soddisfazione media complessiva. Il controllo di integrità ha riportato 0 incongruenze e 0 osservazioni legacy.

## Coerenza delle aree riservate e del listino

L’icona utente già presente apre la pagina di login e usa **Area riservata** come etichetta accessibile e tooltip. Lo spazio assegnato all’icona conserva la posizione di **Prenota**. La pagina di login adotta lo stesso titolo e conserva immagine, modulo e reindirizzamento. Le intestazioni del gestionale identificano **Amministrazione**, **Area operativa** e **Area guida**, con nome e ruolo nel menu dell’account.

La sezione **Guide** condivide griglia, schede, elenco e caricamento JavaScript. L’amministratore usa il modulo esistente per creare, modificare e cambiare lo stato di una guida. L’operatore seleziona una guida e consulta nominativo e stato nel medesimo pannello. Su mobile i pannelli si dispongono in colonna. **Orari del museo** usa già lo stesso modulo per i due ruoli, con campi disabilitati per l’operatore. Le scritture sulle guide e sugli orari restano riservate all’amministratore anche nelle API.

Il codice `gratuito` ora appare come **Ingresso gratuito** a € 0 per persona. Listino pubblico, contatori, preventivo, nuove conferme e listino amministrativo leggono l’etichetta dalla stessa definizione. All’avvio, `init-db` aggiorna idempotentemente le due descrizioni iniziali precedenti con la nuova dicitura «Persone con disabilità, un accompagnatore avente diritto e membri ICOM.». Le righe tariffarie storiche conservano etichette e importi. Docker avvia già `init-db` sul volume persistente prima di Flask.

### Verifiche eseguite

- `python -m pytest -q` ha superato 191 test, inclusi i 189 preesistenti. I due nuovi casi esercitano l’aggiornamento ripetuto a partire dalle due vecchie descrizioni, la conferma a € 0, la conservazione del prezzo personalizzato e della riga storica. Le prove RBAC verificano anche le risposte HTTP 403 per le scritture dirette dell’operatore su Guide e Orari.
- Chromium a 1536×864 e 390×844 ha verificato posizione e larghezza di **Prenota**, accesso con la sola icona, login e destinazione per ruolo, schede Guide, Orari in sola lettura e preventivo a € 0. Eseguita una conferma di prenotazione a prezzo zero sul database dimostrativo temporaneo. [Homepage desktop](docs/screenshot/homepage.png) · [Homepage mobile](docs/screenshot/homepage-mobile.png) · [Login](docs/screenshot/login.png) · [Guide amministratore](docs/screenshot/guide.png) · [Guide operatore](docs/screenshot/guide-operatore.png) · [Guide operatore mobile](docs/screenshot/guide-operatore-mobile.png) · [Orari operatore](docs/screenshot/orari-operatore.png) · [Listino pubblico](docs/screenshot/biglietti-tariffe.png) · [Preventivo](docs/screenshot/preventivo-ingresso-gratuito.png)
- Sul database dimostrativo aggiornato e utilizzato per il collaudo, `verifica-dati` ha restituito 0 incongruenze e 0 osservazioni legacy.

## Panoramica e paginazione uniforme

La Panoramica dei due ruoli gestionali segue l’ordine filtri, indicatori autorizzati, prenotazioni per fascia oraria e soddisfazione. Le due schede della soddisfazione occupano tutta la larghezza della sezione. Il nuovo selettore offre 7, 30, 90 giorni e tutto lo storico. Le statistiche seguono la conclusione locale dell’ultimo accesso della prenotazione. Tipologia e Categoria si applicano allo stesso accesso, principale o abbinato. Una prenotazione combinata compare una volta anche quando entrambi gli accessi corrispondono. Il filtro del periodo operativo continua a pilotare gli indicatori delle sessioni.

`GET /api/admin/dashboard` accetta il parametro facoltativo `periodo_soddisfazione` con valori `7`, `30` (predefinito), `90` e `storico`. La forma della risposta e i permessi restano quelli della Panoramica. Il backend riutilizza la coorte dei feedback e la selezione per tipologia e categoria già presente.

Il template `_paginazione.html` riutilizza le classi dei pulsanti e introduce un solo insieme di controlli, collegato da `paginazione.js`. Il componente coordina le richieste, ignora risposte obsolete, disabilita i pulsanti ai limiti e torna all’ultima pagina disponibile se il totale diminuisce. Il riepilogo riporta la posizione, l’intervallo e il totale filtrato. Il cambio dei filtri riparte dalla prima pagina. Il controllo si dispone su più righe quando lo spazio si riduce.

| Liste interessate | Risultati per pagina |
| --- | ---: |
| Sessioni e registro Prenotazioni | 12 |
| Programmazioni | 10 |
| Esperienze nel gestionale | 6 |
| Richieste informazioni | 12 |
| Risposte Feedback | 10 |
| Ricerca pubblica per giorno e fasce del modulo di prenotazione | 12 |

Le API paginate aggiungono `totale`, `pagine` e `per_pagina` ai campi preesistenti `elementi`, `pagina` e `ha_altre`. Per Feedback i campi appartengono a `elenco`. Una pagina richiesta oltre il limite restituisce un elenco vuoto e il totale effettivo. Il conteggio SQL usa gli stessi filtri della lista e le liste di fasce già elaborate calcolano il totale prima della suddivisione. Guide, Mostre, Utenti e Agenda personale continuano a usare elenchi diretti. Il catalogo per esperienze conserva i caroselli e le relative frecce.

La testata riutilizza l’icona SVG dell’Area riservata in un pulsante circolare da circa 45 px. L’icona è a destra di Prenota, conserva etichetta e tooltip e usa la palette istituzionale.

### Verifiche

- `python -m pytest -q` ha superato 194 test. Le nuove prove coprono i metadati con filtri, pagine vuote e compatibilità di quelle fuori intervallo, i periodi della soddisfazione, i filtri condivisi e i conteggi delle prenotazioni combinate per entrambi i ruoli.
- Chromium ha verificato la gestione di due risposte fuori ordine e il ritorno alla prima pagina quando l’ultima richiesta di informazioni filtrata è stata contrassegnata come gestita.
- Chromium a 1536×864 e 390×844 ha verificato l’ordine della dashboard per amministratore e operatore, i filtri condivisi, tutti i controlli delle otto liste, l’assenza di overflow, la selezione della fascia e il pulsante Area riservata. Verificati anche Agenda per il ruolo guida e il collaudo di regressione del questionario pubblico. [Dashboard amministratore](docs/screenshot/dashboard.png) · [Dashboard operatore mobile](docs/screenshot/dashboard-operatore-mobile.png) · [Sessioni](docs/screenshot/paginazione-sessioni.png) · [Prenotazioni mobile](docs/screenshot/paginazione-prenotazioni-mobile.png) · [Ricerca pubblica](docs/screenshot/paginazione-pubblica.png) · [Fasce mobile](docs/screenshot/paginazione-fasce-mobile.png) · [Testata](docs/screenshot/homepage.png)
- `verifica-dati` sul database temporaneo di collaudo ha riportato 0 incongruenze e 0 osservazioni legacy.

## Stati di disponibilità nel sito pubblico

Le schede del catalogo, la ricerca per giorno e le fasce orarie usano i posti disponibili restituiti dall’API. Il rendering è condiviso in `schede-catalogo.js`.

| Posti | Indicazione |
| --- | --- |
| 0 | Badge rosso tenue **Esaurita** e pulsante **Posti esauriti** disabilitato sulla scheda. |
| 1 | Badge ambra **Ultimo posto disponibile**. |
| 2–5 | Badge ambra **Ultimi N posti**. |
| Da 6 | Indicazione ordinaria dei posti disponibili. |

Il menu nativo della mostra abbinata usa le stesse diciture nelle opzioni e mostra il badge sull’accesso selezionato con disponibilità limitata. Le fasce esaurite già escluse dal modulo restano fuori dalle opzioni. Il contrasto testo-sfondo misurato sui badge è **6,36:1** per il rosso e **7,37:1** per l’ambra.

`python -m pytest -q` ha superato **194 test**. Chromium a **1536×864** e **390×844** ha verificato i valori 0, 1, 2, 5 e 6, il pulsante disabilitato nelle schede esaurite e il preventivo combinato con due posti residui. Quel collaudo aveva riprodotto un blocco del preventivo a capienza raggiunta. La correzione limita il controllo ai contatori abilitati per la formula selezionata. Il successivo collaudo Chromium ha verificato l’ultimo posto, dieci partecipanti, due famiglie e due interi, il rifiuto delle quantità oltre i limiti e il cambio tra le cinque formule. [Catalogo desktop](docs/screenshot/disponibilita-catalogo.png) · [Catalogo mobile](docs/screenshot/disponibilita-catalogo-mobile.png) · [Fasce orarie mobile](docs/screenshot/disponibilita-fasce-mobile.png) · [Mostra abbinata](docs/screenshot/disponibilita-abbinamento.png)


## Chiusura del prototipo

I commit successivi alla rifinitura degli stati di disponibilità hanno rimosso gli importi dalle schede pubbliche, mantenendoli nel listino e nel percorso di prenotazione; il componente di paginazione nasconde i controlli quando la lista ha al massimo una pagina, e il modulo recupera tutte le fasce prenotabili del giorno, mantenendo la preselezione anche oltre la prima pagina dell'API. Il riferimento applicativo della v1.0.0 è [d75b31e](https://github.com/davidezambon90/PW22-L31/commit/d75b31e3c1edb6c00c661003b9abc9619eb4bdec). Il collaudo di sviluppo riporta 194 test pytest superati e Chromium a 1536×864 e 390×844, incluso un caso con 16 fasce. Le verifiche non sono state rieseguite durante il consolidamento documentale. Il caso limite del preventivo con un posto residuo è stato corretto nella successiva versione v1.0.1.

Il documento [ARCHITETTURA.md](docs/ARCHITETTURA.md) costituisce il riferimento unitario per il report universitario; il presente diario conserva la storia del progetto e dei collaudi.

## Correzione v1.0.1 — Validazione del preventivo a capienza raggiunta

Durante il collaudo manuale della v1.0.0 sono emersi due casi bloccanti: un solo posto residuo ed esattamente dieci partecipanti. In entrambi i casi un contatore disabilitato della formula non selezionata manteneva un valore superiore al massimo calcolato. Il controllo JavaScript leggeva anche la validità dei campi disabilitati e interrompeva il preventivo prima della chiamata API.

Il commit [c398e47](https://github.com/davidezambon90/PW22-L31/commit/c398e47fcbb7965951d62cad02aa55ee47a12815) limita la validazione ai contatori abilitati. I vincoli lato server, il limite di dieci partecipanti, le tariffe, le transazioni e lo schema SQLite restano invariati. Non è richiesta una migrazione.

Il collaudo di sviluppo ha riportato preventivi corretti per l'ultimo posto e dieci partecipanti nelle cinque formule, due famiglie e due interi, rifiuto delle quantità oltre i limiti e cambio formula. Il collaudo manuale locale della correzione è stato confermato dall'autore del progetto. Durante il consolidamento sono state inoltre eseguite dieci prove isolate con Chromium e campi numerici HTML reali: ultimo posto, dieci interi, due famiglie e due interi, cinque posti residui, undici persone, oltre capienza, quantità negativa, decimale, mancante e zero partecipanti. Tutte le dieci prove del controllo di validità sono riuscite; non si tratta di test end-to-end con backend e database. Il precedente controllo è risultato bloccante nei quattro casi validi a capienza raggiunta.

Il commit [f78afc3](https://github.com/davidezambon90/PW22-L31/commit/f78afc333f09d19aed202869e8aacdf5ed1825c4) aggiunge al collaudo browser esistente le asserzioni di regressione per dieci partecipanti con categorie miste, due famiglie e due interi, rifiuto di undici partecipanti e ripristino di un preventivo valido. Queste nuove asserzioni devono ancora essere eseguite nel collaudo integrato. I 194 test pytest costituiscono l'ultimo risultato documentato della v1.0.0; la sessione di sviluppo della bugfix si è interrotta prima di fornire un nuovo esito conclusivo della suite completa. Il rilascio della correzione conserva il tag precedente.
