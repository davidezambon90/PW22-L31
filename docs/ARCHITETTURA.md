# Museo Atlante — riferimento tecnico della versione finale

**Project Work 22, L-31 — La digitalizzazione dell'impresa.**  
**Versione applicativa di riferimento: v1.0.1**, correzione [c398e47](https://github.com/davidezambon90/PW22-L31/commit/c398e47fcbb7965951d62cad02aa55ee47a12815), 9 dicembre 2026, sulla base della v1.0.0 ([d75b31e](https://github.com/davidezambon90/PW22-L31/commit/d75b31e3c1edb6c00c661003b9abc9619eb4bdec)). Questo documento consolida la configurazione finale; [DOCUMENTAZIONE.md](../DOCUMENTAZIONE.md) conserva il diario delle versioni precedenti, comprese le scelte poi superate. I diagrammi Mermaid sono sorgenti testuali versionabili. Le figure descrivono il software, non un'infrastruttura museale realmente in esercizio.

## 1. Contesto, perimetro e processo

Museo Atlante è un museo marittimo immaginario a Genova. Il processo AS-IS è uno scenario ipotetico, non un'osservazione sul campo. Il prototipo digitalizza la pubblicazione delle esperienze, la disponibilità e la prenotazione delle visite, la pianificazione di sessioni e guide, le richieste di informazioni, il monitoraggio operativo e la raccolta dei feedback. Non gestisce pagamenti, check-in, contabilità o un budget aziendale.

### Figura 1 — Processo AS-IS (scenario ipotetico)

```mermaid
flowchart TD
    A["Definizione di visite e orari"] --> B["Calendario manuale / foglio di lavoro"]
    B --> C["Richiesta telefonica o email"]
    C --> D["Verifica manuale di posti e guida"]
    D --> E{"Disponibilità?"}
    E -->|No| F["Proposta alternativa"]
    F --> C
    E -->|Sì| G["Registrazione e conferma manuale"]
    G --> H["Erogazione della visita"]
    H --> I["Rendicontazione e suggerimenti non centralizzati"]
```

### Figura 2 — Processo TO-BE

```mermaid
flowchart TD
    A["Amministratore / operatore: definizione esperienze e regole"] --> B["Programmazione e sessioni in SQLite"]
    B --> C["Visitatore: catalogo e scelta degli accessi"]
    C --> D["Preventivo e verifica disponibilità"]
    D --> E{"Conferma valida?"}
    E -->|No| C
    E -->|Sì| F["Prenotazione atomica e codice"]
    F --> G{"Annullamento prima dell'inizio?"}
    G -->|Sì| H["Storico annullamento e posti liberati"]
    G -->|No| I["Visita prevista; pagamento in loco"]
    I --> J["Conclusione temporale degli accessi"]
    J --> K["Feedback facoltativo, uno per ordine"]
    B --> L["Agenda personale della guida"]
    F --> M["Indicatori operativi"]
    H --> M
    K --> N["Indicatori di soddisfazione"]
    M --> O["Valutazione del servizio e ripianificazione"]
    N --> O
    O --> A
```

Le richieste di informazioni costituiscono un processo parallelo: messaggio del visitatore, registrazione, consultazione e marcatura come gestita da amministratore o operatore. Il sistema non invia email automaticamente.

## 2. Architettura e distribuzione

### Figura 3 — Componenti applicativi

```mermaid
flowchart LR
    V["Visitatore"] --> B["Browser: HTML5 / CSS3 / JavaScript"]
    P["Personale del museo"] --> B
    B -->|"HTTP: pagine e JSON"| R["Flask: rotte.py"]
    R --> T["Template Jinja e file statici"]
    T -->|"HTML / CSS / JS"| B
    R --> A["autenticazione.py / autorizzazioni.py"]
    R --> S["servizi.py: prenotazioni e KPI"]
    R --> G["pianificazione.py / museo.py / orari.py"]
    R --> U["utenti.py / informazioni.py / feedback.py"]
    S --> L["tariffe.py: regole e prezzi"]
    A --> O["Flask-SQLAlchemy / modelli.py"]
    S --> O
    G --> O
    U --> O
    L --> O
    O --> D[("SQLite")]
    C["CLI: init-db, migrate-db, reset-demo, verifica-dati"] --> O
    R -->|"Risposte JSON"| B
```

Il frontend non accede direttamente al database. Il backend è l'autorità per i permessi, le tariffe, l'idoneità e la disponibilità. Il preventivo nel browser non è una prenotazione. L'applicazione è un monolite modulare, non un sistema di microservizi.

### Figura 4 — Deployment Docker Compose locale

```mermaid
flowchart TB
    subgraph HOST["Host (Windows 11 + Docker Desktop oppure Linux)"]
        B["Browser su localhost"]
        E["Configurazione locale .env / SECRET_KEY"]
        subgraph C["Container app — Python 3.12.14 slim-bookworm"]
            F["Flask, porta 8080, utente non root museo"]
            P["Python / ORM / driver sqlite3"]
            F --> P
        end
        V[("Volume nominato dati_museo")]
        E --> F
        B -->|"127.0.0.1:8080 → 8080 (porta host configurabile)"| F
        P -->|"/data/museo.sqlite3"| V
    end
```

La porta pubblicata è vincolata al loopback dell'host; non c'è un server database di rete. Il volume separa i dati dal ciclo di vita del container. Le versioni dirette sono fissate in [requirements.txt](../requirements.txt): Flask 3.1.3, Flask-SQLAlchemy 3.1.1, SQLAlchemy 2.1.10, Werkzeug 3.1.9 e tzdata 2026.6. I file [Dockerfile](../Dockerfile) e [compose.yaml](../compose.yaml) definiscono la distribuzione. L'avvio diretto Python è descritto nel README.

**Collegamento all'architettura dei calcolatori (INF/01).** Il browser e il server sono processi che comunicano mediante HTTP su TCP/IP. La CPU esegue interpretazione Python, validazione, aggregazioni e calcolo delle tariffe; la RAM ospita lo stato transitorio delle richieste; il filesystem e il volume conservano il file relazionale. Il driver SQLite usa lock e transazioni per coordinare scritture concorrenti; gli indici agevolano le ricerche. Il container isola il processo e ne rende riproducibili dipendenze e configurazione. Non sono state eseguite misure di prestazioni hardware.

## 3. Modello relazionale definitivo (12 tabelle)

### Figura 5 — Diagramma ER fisico-logico

I nomi corrispondono a [modelli.py](../museodigitale/modelli.py). PK = chiave primaria; FK = chiave esterna; UK = univocità. Le annotazioni "nullable" individuano i riferimenti o campi facoltativi. Gli attributi JSON della programmazione contengono piccoli insiemi di valori della regola; non rappresentano tabelle o relazioni nascoste.

```mermaid
erDiagram
    VISITE ||--o| MOSTRE_TEMPORANEE : "periodo espositivo"
    VISITE ||--o{ PROGRAMMAZIONI : "regola"
    VISITE ||--o{ SESSIONI : "appuntamento"
    GUIDE |o--o{ PROGRAMMAZIONI : "assegnazione"
    GUIDE |o--o{ SESSIONI : "assegnazione"
    PROGRAMMAZIONI |o--o{ SESSIONI : "origine"
    GUIDE |o--o| AMMINISTRATORI : "account guida"
    SESSIONI ||--o{ PRENOTAZIONI : "accesso principale"
    SESSIONI |o--o{ PRENOTAZIONI : "mostra abbinata"
    PRENOTAZIONI ||--o{ RIGHE_TARIFFARIE : "snapshot"
    PRENOTAZIONI ||--o| FEEDBACK : "questionario"

    VISITE {
        int id PK
        string titolo
        string descrizione
        string categoria
        int durata_minuti
        int capienza_predefinita
        string modalita
        string codice_demo UK "nullable"
    }
    GUIDE {
        int id PK
        string nome
        boolean attiva
    }
    MOSTRE_TEMPORANEE {
        int id PK
        int visita_id FK, UK
        date data_inizio
        date data_fine
    }
    PROGRAMMAZIONI {
        int id PK
        int visita_id FK
        date data_iniziale
        date data_finale
        string frequenza
        json giorni_settimana
        int giorno_mese "nullable"
        json fasce_orarie
        int capienza
        int durata_minuti
        int guida_id FK "nullable"
    }
    SESSIONI {
        int id PK
        int visita_id FK
        int programmazione_id FK "nullable"
        datetime inizio_utc
        boolean ereditata
        int capienza
        int durata_minuti
        int guida_id FK "nullable"
    }
    PRENOTAZIONI {
        int id PK
        int sessione_id FK
        int sessione_mostra_id FK "nullable"
        string formula
        int audioguide
        int prezzo_persona_cent "nullable"
        int prezzo_audioguida_cent "nullable"
        int totale_cent "nullable"
        string nome
        string email
        int posti
        string codice_hash UK
        datetime creata_il
        datetime annullata_il "nullable"
    }
    RIGHE_TARIFFARIE {
        int prenotazione_id PK, FK
        int posizione PK
        string codice
        string etichetta
        int quantita
        int prezzo_unitario_cent
    }
    VOCI_LISTINO {
        string codice PK
        string descrizione
        int prezzo_cent
    }
    AMMINISTRATORI {
        int id PK
        string username UK
        string password_hash
        string nome_visualizzato "nullable"
        string ruolo
        boolean attivo
        int versione_sessione
        int guida_id FK, UK "nullable"
    }
    ORARI_MUSEO {
        int giorno PK
        string apertura "nullable"
        string chiusura "nullable"
        string ultimo_ingresso "nullable"
    }
    RICHIESTE_INFORMAZIONI {
        int id PK
        string nome
        string email
        string categoria
        string messaggio
        datetime creata_il
        datetime gestita_il "nullable"
        string codice_demo UK "nullable"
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
        text note "nullable"
        datetime creato_il
    }
```

- L'account applicativo è il modello Python `Utente`, fisicamente nella tabella `amministratori` per compatibilità. Una guida può avere al massimo un account; solo il ruolo guida deve avere un riferimento a una guida.
- Una sessione appartiene a un'esperienza e può provenire da una programmazione. Il vincolo composto (visita_id, inizio_utc) impedisce duplicati. Una prenotazione ha un accesso principale e, se combinata, un secondo accesso alla mostra.
- Una prenotazione ha zero o un feedback. Le righe tariffarie hanno PK composta (prenotazione_id, posizione); gli ordini storici precedenti possono non avere dettaglio completo.
- Il listino corrente non ha una FK verso le righe storiche: il codice, l'etichetta e l'importo sono copiati alla conferma per preservare lo storico. Le tre tabelle VOCI_LISTINO, ORARI_MUSEO e RICHIESTE_INFORMAZIONI non hanno FK verso altre tabelle.
- Le date operative sono memorizzate in UTC e presentate in Europe/Rome. Gli orari ricorrenti sono orari locali; un giorno chiuso ha apertura, chiusura e ultimo ingresso nulli.
- I vincoli SQL (PK, FK, UNIQUE, CHECK e indici) sono integrati dalle regole applicative: capienza, massimo 10 partecipanti, sovrapposizioni delle guide, idoneità del feedback, listino e protezione dell'ultimo amministratore. Non tutte le invarianti sono replicate da CHECK SQLite; le scritture devono passare dai servizi.

## 4. Attori e autorizzazioni

### Figura 6 — Casi d'uso (rappresentazione funzionale in Mermaid)

```mermaid
flowchart LR
    V["Visitatore pubblico"]
    A["Amministratore"]
    O["Operatore"]
    G["Guida"]
    subgraph M["Sistema Museo Atlante"]
        C(["Consultare catalogo, orari e listino pubblico"])
        B(["Calcolare preventivo / prenotare / annullare"])
        I(["Inviare richiesta informazioni"])
        F(["Inviare feedback su ordine idoneo"])
        L(["Autenticarsi / cambiare password / logout"])
        P(["Pianificare esperienze, sessioni e mostre"])
        R(["Consultare registro e KPI operativi"])
        Q(["Gestire richieste informazioni"])
        D(["Consultare guide e orari"])
        H(["Gestire guide, orari, listino e utenti"])
        E(["Consultare importi e feedback dettagliati"])
        N(["Consultare agenda personale"])
    end
    V --> C & B & I & F
    A --> L & P & R & Q & D & H & E
    O --> L & P & R & Q & D
    G --> L & N
```

| Funzione riservata | Amministratore | Operatore | Guida |
|---|---|---|---|
| Dashboard, sessioni e prenotazioni | Completa | Operativa, senza importi | Solo agenda personale |
| Esperienze, programmazioni, mostre | Lettura/scrittura | Lettura/scrittura | — |
| Guide e orari | Lettura/scrittura | Sola lettura; assegnazione in pianificazione | Solo orari propri |
| Richieste informazioni | Lettura e marcatura | Lettura e marcatura | — |
| Utenti e listino amministrativo | Gestione | — | — |
| Feedback | Aggregati e dettaglio | Solo media complessiva e conteggio | — |
| Cambio password e logout | Proprio account | Proprio account | Proprio account |

Fonte: [autorizzazioni.py](../museodigitale/autorizzazioni.py), [autenticazione.py](../museodigitale/autenticazione.py), [rotte.py](../museodigitale/rotte.py). Il listino pubblico è consultabile da tutti: il controllo riguarda gli importi degli ordini e gli indicatori economici interni. I ruoli sono fissi, non ereditano automaticamente privilegi tra loro. Le guide non possono vedere nomi, email o codici dei visitatori.

### Figura 7 — Sequenza UML di autenticazione e autorizzazione

```mermaid
sequenceDiagram
    actor P as Personale
    participant B as Browser
    participant R as Flask / API admin
    participant D as SQLite
    P->>B: Inserisce username e password
    B->>R: GET /api/admin/sessione
    R-->>B: Token CSRF
    B->>R: POST /api/admin/login + CSRF
    R->>D: Cerca utente e stato guida
    D-->>R: Account, hash, ruolo, versione
    alt Credenziali e account validi
        R->>R: Verifica scrypt, rinnova sessione e CSRF
        R-->>B: Cookie firmato e destinazione per ruolo
        B->>R: Richiesta riservata (+ CSRF per scritture)
        R->>D: Rileggi utente, stato e versione
        D-->>R: Identità corrente
        alt Sessione non valida o revocata
            R-->>B: 401
        else Permesso assente o CSRF non valido
            R-->>B: 403
        else Richiesta autorizzata
            R->>D: Lettura/scrittura consentita
            R-->>B: Risposta con soli dati autorizzati
        end
    else Accesso non valido
        R-->>B: 401
    end
```

Cookie firmato (non cifrato), HttpOnly, SameSite=Lax, Secure configurabile per HTTPS, durata due ore. La versione della sessione permette la revoca dopo cambio/reset password o disattivazione; il ruolo è riletto dal DB. La password è hash scrypt, 12–256 caratteri. Gli endpoint riservati applicano una matrice statica con diniego predefinito; CSRF anche sul login. Le risposte riservate hanno Cache-Control: no-store.

## 5. Prenotazione, concorrenza e qualità

### Figura 8 — Sequenza UML del preventivo e della conferma

```mermaid
sequenceDiagram
    actor V as Visitatore
    participant B as Browser
    participant S as API / servizi.py
    participant D as SQLite
    V->>B: Sceglie formula, data, accessi e quantità
    B->>S: POST /api/preventivo
    S->>D: Legge capienze, ordini attivi e listino
    D-->>S: Dati correnti
    S-->>B: Dettaglio, totale e riferimento preventivo
    V->>B: Conferma con nome ed email
    B->>S: POST /api/prenotazioni
    S->>D: BEGIN IMMEDIATE
    S->>D: Ricontrolla disponibilità di tutti gli accessi e prezzi
    alt Dati coerenti e capienza sufficiente
        S->>D: INSERT ordine e righe tariffarie
        S->>D: COMMIT
        S-->>B: 201 + codice pubblico e riepilogo
    else Conflitto di capienza o prezzo
        S->>D: ROLLBACK
        S-->>B: 409, aggiornare scelta o preventivo
    end
```

La scrittura atomica salva il codice come hash SHA-256, non come testo in chiaro; il codice pubblico casuale è mostrato al visitatore. Il riferimento del preventivo è un hash delle voci, quantità e importi. Il frontend invia totale e riferimento e richiede nuova conferma se cambiano; i campi restano opzionali nelle richieste API legacy. Nessun pagamento è eseguito. L'annullamento usa codice ed email, libera entrambi gli accessi se presenti, conserva lo storico ed è idempotente per una prenotazione già annullata.

### Figura 9 — Sequenza UML della contesa sull'ultimo posto

```mermaid
sequenceDiagram
    participant A as Richiesta A
    participant B as Richiesta B
    participant D as SQLite
    A->>D: BEGIN IMMEDIATE (riserva scrittura)
    B->>D: BEGIN IMMEDIATE (attesa)
    A->>D: Legge disponibilità = 1
    A->>D: Inserisce un posto e COMMIT
    D-->>A: Conferma
    alt B ottiene il lock entro il timeout
        D-->>B: Accesso in scrittura
        B->>D: Rilegge disponibilità = 0
        B->>D: ROLLBACK
        Note over B: HTTP 409
    else Timeout di contesa
        D-->>B: Database occupato
        Note over B: HTTP 503 / Retry-After
    end
```

SQLite serializza le scritture; il timeout configurato è 3 secondi. Il controllo dell'overbooking non dipende dal numero visualizzato nel browser.

### Regole tariffarie correnti (valori iniziali configurabili)

| Voce | Euro | Unità |
|---|---:|---|
| Intero | 12 | Persona |
| Ridotto senior | 9 | Persona |
| Studente | 7 | Persona |
| Junior | 4 | Persona |
| Bambini / ingresso gratuito | 0 | Persona |
| Famiglia 2+2 | 28 | Pacchetto di quattro posti |
| Solo mostra | 10 | Persona |
| Guida | 6 | Prenotazione |
| Mostra abbinata | 7 | Persona |
| Audioguida | 2 | Dispositivo |

Cinque formule: museo autonomo, museo guidato, solo mostra, autonomo + mostra, guidato + mostra. Le formule combinate richiedono due sessioni compatibili; per le guidate si considera anche il margine di 15 minuti. La mostra abbinata si paga per partecipante, anche gratuito. L'audioguida è facoltativa nelle formule autonome. Il supplemento guida è applicato una sola volta, senza sconto corrente. Il listino può essere modificato dall'amministratore, non dai ruoli operativi. Gli importi sono centesimi interi e le vecchie righe tariffarie, compresi eventuali sconti storici, restano inalterate.

### Figura 10 — Sequenza UML di raccolta feedback

```mermaid
sequenceDiagram
    actor V as Visitatore
    participant B as Browser
    participant S as API / feedback.py
    participant D as SQLite
    V->>B: Inserisce codice ed email
    B->>S: POST /api/feedback/verifica
    S->>D: Identifica ordine, accessi e feedback
    alt Ordine attivo, accessi conclusi, nessuna risposta
        S-->>B: Riepilogo esperienza e data
        V->>B: Otto punteggi e nota facoltativa
        B->>S: POST /api/feedback
        S->>D: BEGIN IMMEDIATE e nuova verifica
        alt Idoneità e dati validi
            S->>D: INSERT feedback (prenotazione_id UNIQUE)
            S->>D: COMMIT
            S-->>B: 201, ringraziamento
        else Duplicato o altro conflitto
            S->>D: ROLLBACK
            S-->>B: 409
        end
    else Non idoneo
        S-->>B: Errore 404 o 409
    end
```

Il questionario fisso usa otto valori interi 1–5 e una nota facoltativa fino a 1000 caratteri. La presenza reale non è verificata; l'ordine deve essere non annullato e tutte le attività concluse. Il registro non espone automaticamente l'identità del visitatore.

## 6. Contratti API consolidati

I percorsi seguenti sono quelli di [rotte.py](../museodigitale/rotte.py); i placeholder in parentesi graffe rappresentano identificatori. Il prefisso delle API riservate è /api/admin. Per dettagli di validazione si rimanda alle funzioni applicative e ai test; non si tratta di una specifica OpenAPI.

### Pubbliche

| Metodo | Percorso | Dati / risultato |
|---|---|---|
| GET | /api/visite | Appuntamenti futuri (compatibilità legacy) |
| GET | /api/esperienze | Catalogo, ricerca, categoria, modalità, data, dettagli e paginazione |
| GET | /api/esperienze/{id}/date | Date disponibili; prenotabili=1 applica i filtri di formula/abbinamento |
| GET | /api/esperienze/{id}/sessioni | Fasce; data, pagina, prenotabili, formula, mostra_id, sessione_mostra_id secondo il percorso |
| GET | /api/sessioni | Ricerca per giorno, data richiesta, modalità, pagina |
| GET | /api/sessioni/{id}/abbinamenti | Mostre compatibili |
| GET | /api/mostre | Mostre, eventuale filtro data |
| GET | /api/orari | Orari settimanali |
| GET | /api/listino | Categorie, requisiti, formule, supplementi e importi correnti |
| POST | /api/preventivo | sessione_id, eventuale sessione_mostra_id, formula, quantita_tariffe, audioguide, accompagnamento; totale e riferimento |
| POST | /api/prenotazioni | Dati preventivo + nome, email, totale e riferimento; 201 con codice |
| POST | /api/prenotazioni/annullamento | codice, email; conferma annullamento |
| POST | /api/richieste-informazioni | nome, email, categoria, messaggio; 201 |
| POST | /api/feedback/verifica | codice, email; riepilogo visita idonea |
| POST | /api/feedback | codice, email, otto punteggio_* e note facoltative; 201 |

### Riservate

A = amministratore; O = operatore; G = guida. Sessione e login sono accessibili senza autenticazione preventiva per consentire l'accesso, con CSRF sul login.

| Metodo | Percorso (prefisso /api/admin) | Ruoli | Funzione |
|---|---|---|---|
| GET | /sessione | Pubblico | Stato autenticazione, token CSRF |
| POST | /login | Pubblico | Autenticazione |
| POST | /logout | A/O/G | Chiusura sessione |
| POST | /profilo/password | A/O/G | Cambio password propria |
| GET | /dashboard | A/O | KPI operativi, soddisfazione aggregata; importi solo A |
| GET | /visite | A/O | Appuntamenti legacy |
| POST | /visite | A/O | Creazione legacy |
| PATCH | /visite/{id} | A/O | Modifica legacy |
| GET | /visite/{id}/prenotazioni | A/O | Registro legacy, importi solo A |
| GET, POST | /esperienze | A/O | Elenco e creazione |
| PATCH | /esperienze/{id} | A/O | Aggiornamento |
| GET, POST | /sessioni | A/O | Calendario e creazione |
| PATCH | /sessioni/{id} | A/O | Aggiornamento |
| GET | /sessioni/{id}/prenotazioni | A/O | Registro sessione, importi solo A |
| GET | /prenotazioni | A/O | Registro filtrato, importi solo A |
| GET | /audioguide | A/O | Conteggi per giorno |
| GET, POST | /programmazioni | A/O | Elenco e creazione |
| PATCH | /programmazioni/{id} | A/O | Aggiornamento |
| POST | /programmazioni/anteprima | A/O | Anteprima fasce e conflitti |
| POST | /programmazioni/{id}/genera | A/O | Materializzazione |
| GET | /guide | A/O | Elenco guide |
| POST, PATCH | /guide; /guide/{id} | A | Creazione / modifica guida |
| GET, POST | /mostre | A/O | Elenco e creazione |
| PATCH | /mostre/{id} | A/O | Aggiornamento |
| GET | /orari | A/O | Orari e avvisi |
| PUT | /orari | A | Aggiornamento orari |
| GET | /tariffe | A | Listino amministrativo |
| PATCH | /tariffe/{codice} | A | Aggiornamento prezzo |
| GET | /richieste-informazioni | A/O | Registro filtrato |
| PATCH | /richieste-informazioni/{id} | A/O | Stato gestita |
| GET, POST | /utenti | A | Elenco e creazione account |
| PATCH | /utenti/{id} | A | Modifica, reset password, disattivazione |
| GET | /appuntamenti | G | Agenda personale dall'identità autenticata |
| GET | /feedback | A | Statistiche, distribuzione, note e registro |

Formato errori: JSON con errore.codice e errore.messaggio. Stati tipici: 400 input, 401 autenticazione, 403 autorizzazione/CSRF, 404 risorsa o credenziali prenotazione, 409 conflitto, 413 dimensione, 415 formato, 503 contesa. POST di creazione usa 201 quando previsto.

Le API paginate espongono elementi, pagina, ha_altre, totale, pagine e per_pagina (nel campo elenco per il feedback). Sessioni/prenotazioni/richieste/ricerca per giorno: 12 elementi; programmazioni e feedback: 10; esperienze: 6 nel percorso gestionale. Le fasce prenotabili del giorno vengono lette da tutte le pagine API e mostrate insieme nel modulo. I controlli di navigazione sono visibili solo con più pagine; le liste brevi di guide, mostre, utenti e agenda sono dirette. I caroselli hanno navigazione separata.

## 7. Indicatori e dati

| Indicatore | Definizione |
|---|---|
| Sessioni programmate | Numero di sessioni selezionate dai filtri |
| Prenotazioni attive | Ordini non annullati, ciascuno contato una volta |
| Partecipanti previsti | Somma posti degli ordini selezionati una sola volta |
| Posti totali | Somma capienze delle sessioni selezionate |
| Posti disponibili | Capienza totale meno posti occupati per accesso |
| Occupazione | Posti occupati per accesso / capienza totale × 100 |
| Importo previsto | Somma degli importi storici degli ordini attivi, una volta; solo A |
| Prenotazioni per fascia | Conteggio degli ordini per sessione e ora locale; una combinata può contribuire a due fasce |
| Soddisfazione complessiva | Media dell'ottava domanda (scala 1–5) |
| Feedback ricevuti | Conteggio risposte |
| Valutazioni positive | Percentuale di risposte con punteggio complessivo 4–5 |
| Tasso di risposta | Prenotazioni idonee con feedback / prenotazioni idonee × 100 |

I posti occupati per accesso possono essere diversi dai partecipanti unici per le formule combinate. Gli importi non sono incassi effettivi. L'operatore vede il conteggio degli annullamenti al posto del KPI economico. La soddisfazione in Panoramica usa il proprio periodo (7/30/90 giorni o storico), con parametro periodo_soddisfazione, e condivide tipologia/categoria; non usa l'intervallo operativo delle sessioni. La tab Feedback completa ha filtri propri; il tasso di risposta riguarda la coorte idonea, non i soli voti filtrati. Le medie senza risposte e i rapporti senza denominatore sono indisponibili. La data di coorte è la conclusione dell'ultimo accesso.

Dati persistenti: anagrafiche, regole, sessioni, ordini, listino, account, orari, richieste e feedback. Dati derivati: disponibilità, riepiloghi e KPI. Contenuti editoriali, domande fisse, formule e matrice RBAC sono nel codice; orari fissi del caffè (intersecati con quelli museali) e nome Wi-Fi dimostrativo non sono configurabili. Le immagini sono asset locali; nessun CMS.

## 8. Esecuzione, collaudo e limiti

Per il rilascio seguire il [README](../README.md). Il database non è versionato. La chiave SECRET_KEY resta locale. Per una nuova installazione: init-db (automatico in Compose), crea-admin e, solo per ambiente dimostrativo, reset-demo con seed 42 e conferma; crea-utenti-demo per operatore e guida. Per un volume precedente: stop, build, migrate-db con backup, up, verifica-dati. Non eliminare il volume per aggiornare. Il reset è distruttivo per i dati operativi espressamente autorizzati, conserva utenti, associazioni guida, orari e prezzi; backup e verifica di integrità precedono/convalidano le operazioni. I codici usano casualità sicura indipendente dal seed.

### Matrice di collaudo ed evidenze

| Requisito | Verifica prevista / documentata | Evidenza |
|---|---|---|
| Catalogo, disponibilità e paginazione | Filtri, assenza di risultati, stati 0/1/2–5/6+, tutte le fasce di un giorno | [Catalogo](screenshot/catalogo.png), [visite](screenshot/visita-libera.png) |
| Prenotazione e annullamento | Formule combinate, famiglie, prezzi, contesa, annullamento e rilascio posti | [Preventivo gratuito](screenshot/preventivo-ingresso-gratuito.png), test in tests/ |
| Pianificazione | Ricorrenze, sovrapposizioni, orari, assegnazioni | [Guide](screenshot/guide.png), [sessioni](screenshot/paginazione-sessioni.png) |
| RBAC | Ruoli, revoca, CSRF, isolamento agenda, importi riservati, richieste operative | [Utenti](screenshot/utenti-admin.png), [operatore](screenshot/dashboard-operatore.png), [agenda](screenshot/agenda-guida.png), [richieste](screenshot/richieste-operatore.png) |
| Feedback | Idoneità, otto punteggi, duplicati, medie, filtri, segregazione | [Questionario](screenshot/feedback-questionario.png), [dashboard](screenshot/feedback-dashboard.png) |
| Persistenza e integrità | Migrazioni, backup, reset, FK, capienza, prezzi storici | README e diario tecnico |
| Accessibilità e responsive | Desktop e mobile, tastiera, feedback visuale, pulsanti disabilitati | [Homepage](screenshot/homepage.png), [mobile](screenshot/homepage-mobile.png) |

**Risultati dichiarati per la v1.0.0:** 194 test pytest superati a d75b31e; collaudo Chromium riportato a 1536×864 e 390×844, incluso caricamento di 16 fasce e stati zero/una/più pagine. Le verifiche Docker Linux e migrazioni sono documentate nelle milestone precedenti; Windows Desktop non è stato collaudato dal runner di sviluppo. L'ultimo dataset di feedback documentato (seed 42, data 9 dicembre 2026) ha 170 risposte su 567 ordini idonei, 29,98% di risposta e 3,85/5 di media, zero incongruenze dichiarate. Non sono dati di visitatori reali e non rappresentano necessariamente il volume locale attuale. Il consolidamento documentale non ha rieseguito i test né ispezionato il file SQLite dell'utente; gli screenshot possono provenire da collaudi differenti.

**Correzione v1.0.1.** Il preventivo valida i soli contatori abilitati per la formula corrente. La verifica di sviluppo in Chromium ha riportato preventivi corretti per l’ultimo posto disponibile, dieci partecipanti, due biglietti Famiglia 2+2 e due interi, rifiuto di quantità oltre i limiti e cambio tra le cinque formule. La prova manuale locale della correzione è stata confermata dall'autore. Dieci prove isolate con Chromium e campi numerici reali hanno confermato il comportamento del controllo corretto e il rifiuto di quantità invalide. Queste prove non equivalgono a un collaudo integrato. Sono state aggiunte asserzioni di regressione al collaudo browser desktop/mobile, da rieseguire sull'istanza di prova. Il limite di dieci persone e le verifiche di capienza sul server restano invariati. Nessuna modifica alle API, ai diagrammi strutturali o allo schema SQLite. L'esecuzione conclusiva di pytest per v1.0.1 non è documentata: i 194 test si riferiscono alla versione precedente. Per l'evidenza dettagliata, consultare il [diario tecnico](../DOCUMENTAZIONE.md#correzione-v101--validazione-del-preventivo-a-capienza-raggiunta).

### Limiti noti e sviluppi futuri

- Server Flask di sviluppo, esposizione locale, assenza di rate limiting del login; per produzione occorrono server WSGI, HTTPS, ulteriori controlli di sicurezza, backup e monitoraggio.
- SQLite con scritture serializzate è proporzionato a un prototipo; un database client-server (es. MySQL) è un'evoluzione da valutare e testare, non una sostituzione automatica.
- Il prototipo non verifica la presenza effettiva, non invia email, non incassa pagamenti, non gestisce rimborsi né turni dettagliati del personale. Non conserva separatamente il consenso di accompagnamento e non storicizza i titoli delle esperienze.
- Possibili evoluzioni: analytics avanzati, internazionalizzazione, cloud, pagamenti, controlli di cybersecurity e analisi assistita dei feedback. Nessuna di queste integrazioni è dichiarata implementata.

## 9. Riferimenti per la relazione

Fonti primarie: [modelli](../museodigitale/modelli.py), [servizi](../museodigitale/servizi.py), [pianificazione](../museodigitale/pianificazione.py), [tariffe](../museodigitale/tariffe.py), [feedback](../museodigitale/feedback.py), [autenticazione](../museodigitale/autenticazione.py), [autorizzazioni](../museodigitale/autorizzazioni.py), [integrità](../museodigitale/integrita.py), [migrazione](../museodigitale/migrazione.py), [reset demo](../museodigitale/reset_demo.py), [test](../tests/), [diario tecnico](../DOCUMENTAZIONE.md). I diagrammi e le tabelle vanno esportati o adattati al template universitario, citando la versione effettivamente consegnata. Il report deve distinguere benefici attesi da risultati verificati, dati simulati da dati reali, artefatti originali e risorse/strumenti effettivamente utilizzati.
