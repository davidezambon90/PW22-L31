# PW22-L31 – Museo Atlante (MuseoDigitale)

**Versione 1.0.1 del prototipo — correzione applicativa [`c398e47`](https://github.com/davidezambon90/PW22-L31/commit/c398e47fcbb7965951d62cad02aa55ee47a12815).** Per architettura, modello ER delle 12 tabelle, diagrammi, API, ruoli e collaudo consultare [ARCHITETTURA.md](docs/ARCHITETTURA.md). Il [diario tecnico](DOCUMENTAZIONE.md) conserva le milestone storiche.

MuseoDigitale è il prototipo del Museo Atlante, istituzione immaginaria di Genova dedicata alla navigazione, alla cartografia e alla scienza del mare. Il sito pubblico distingue collezione permanente, visite guidate e mostre e permette di consultare gli appuntamenti per giorno, prenotare accessi combinati con tariffe miste e inviare richieste di informazioni. Il personale gestisce orari, programmazione, guide, mostre, tariffe e registro delle prenotazioni nell’area amministrativa.

Da **La tua opinione** i visitatori possono compilare un questionario privato dopo la visita. Il gestionale mostra gli indicatori di soddisfazione al personale autorizzato.

## Aggiornamento dalla v1.0.0 alla v1.0.1

La correzione permette di calcolare il preventivo anche quando si prenota l'ultimo posto disponibile oppure esattamente dieci partecipanti. Restano validi il limite massimo di dieci persone e le verifiche di capienza lato server. Nessuna modifica alle API o al database.

```powershell
git fetch origin
git switch main
git pull --ff-only origin main
docker compose up -d --build app
docker compose exec app flask --app museodigitale verifica-dati
```

Conserva lo stesso volume e la stessa SECRET_KEY; non sono necessarie migrazioni da v1.0.0 né rigenerazioni del dataset. Per i risultati del collaudo, incluso ciò che resta da rieseguire, consultare il [diario tecnico](DOCUMENTAZIONE.md#correzione-v101--validazione-del-preventivo-a-capienza-raggiunta).

## Windows 11 con Docker Desktop

Apri PowerShell nella cartella del repository e aggiorna il branch principale della versione finale.

    git fetch origin
    git switch main
    git pull --ff-only origin main

Avvia Docker Desktop. Mantieni la tua chiave `SECRET_KEY`, ad esempio in un file locale `.env` escluso da Git. Per generare una chiave in una prima installazione con PowerShell:

    $bytes = New-Object byte[] 32
    $generatore = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $generatore.GetBytes($bytes)
    $generatore.Dispose()
    $env:SECRET_KEY = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()

### Prima installazione

    docker compose up --build -d
    docker compose exec app flask --app museodigitale crea-admin admin
    docker compose exec -e MUSEO_AMBIENTE_DEMO=1 app flask --app museodigitale reset-demo --seed 42
    docker compose exec app flask --app museodigitale verifica-dati

`crea-admin` si esegue una volta e chiede una password di almeno 12 caratteri. Il catalogo nuovo parte vuoto. Il reset è facoltativo, riservato a un database dimostrativo e richiede conferma esplicita; non eseguirlo su dati da conservare. `seed-demo` resta il caricamento dimostrativo precedente.

### Aggiornamento a feedback e gestione utenti

Dalla stessa cartella Compose, con Docker Desktop avviato, conserva il volume `dati_museo` e la stessa `SECRET_KEY`.

```powershell
git switch main
git pull --ff-only origin main
docker compose stop app
docker compose build app
docker compose run --rm --no-deps app flask --app museodigitale migrate-db
docker compose up -d
docker compose exec app flask --app museodigitale verifica-dati
```

Dopo `migrate-db`, verifica il messaggio di riuscita prima di avviare il container. Il comando stampa il percorso del backup nel volume. L’aggiornamento da una versione con ruoli aggiunge la tabella `feedback` e conserva account, ruoli, associazioni alle guide, calendario, prenotazioni, prezzi e orari. Gli account delle versioni anteriori ai ruoli diventano amministratori attivi, con username e password invariati. Accedi di nuovo se richiesto. Per l’esecuzione locale usa `flask --app museodigitale migrate-db` a server fermo e poi `init-db`.

### Accesso e utenti dimostrativi

Tutti i ruoli accedono da [Area riservata](http://localhost:8080/admin/login). L’amministratore gestisce gli account dalla scheda **Utenti**. L’operatore cura la pianificazione, consulta i dati operativi delle prenotazioni, le guide e gli orari e gestisce le richieste di informazioni, senza accesso agli importi interni. La guida vede **I miei appuntamenti** con visite e conteggi a lei assegnati. **Profilo** permette il cambio password.

Per creare `operatore-demo` e `guida-demo`, usa un database dimostrativo contenente almeno una guida attiva libera con appuntamenti futuri. Se mancano dati dimostrativi, caricali su un volume demo vuoto con `seed-demo` o usa la procedura esplicita di rigenerazione del dataset.

```powershell
docker compose exec -e MUSEO_AMBIENTE_DEMO=1 app flask --app museodigitale crea-utenti-demo
```

Il comando chiede due password con conferma tramite prompt protetto. Se uno dei nomi utente esiste già, il comando si ferma. Il reset del dataset conserva gli account e le righe delle guide a cui sono associati.

### Aggiornamento del listino

Esegui prima la migrazione della gestione utenti se il volume proviene da una versione precedente. Dalla stessa cartella Compose, con Docker Desktop avviato, mantieni il volume esistente e la stessa `SECRET_KEY`.

```powershell
git switch main
git pull --ff-only origin main
docker compose up -d --build
docker compose exec app flask --app museodigitale verifica-dati
```

All’avvio `init-db` elimina dal listino corrente lo sconto guidata + mostra. Gli altri prezzi personalizzati e le prenotazioni già registrate, comprese le righe storiche negative, vengono conservati. Puoi rieseguire l’aggiornamento sullo stesso volume. Nell’avvio diretto con Flask esegui `flask --app museodigitale init-db` prima di riavviare.

### Aggiornamento da `f9fb50a`

Dopo aver aggiornato il branch, segui la procedura di migrazione della gestione utenti e mantieni lo stesso progetto Compose, volume e `SECRET_KEY`.

    docker compose up -d --build
    docker compose ps

All’avvio `init-db` inserisce la voce `bambini` a zero se manca. La struttura di SQLite e gli importi già configurati restano gli stessi. Se usi Flask direttamente, esegui `flask --app museodigitale init-db` prima di riavviare. Per aggiungere gli esempi alle fasce dimostrative future, esegui facoltativamente:

    docker compose exec app flask --app museodigitale seed-demo

### Aggiornamento da `d05032f`

Lo schema delle sessioni di `d05032f` è ancora supportato. Segui la procedura di migrazione della gestione utenti con lo stesso progetto Compose, volume e `SECRET_KEY`.

### Aggiornamento di un volume SQLite della versione precedente

Dalla stessa directory Compose usata in precedenza, conserva il volume `dati_museo`. Usa lo stesso nome di progetto Compose se ne avevi impostato uno esplicitamente.

    docker compose stop app
    docker compose build app
    docker compose run --rm --no-deps app flask --app museodigitale migrate-db
    docker compose up -d

Il comando crea prima un backup in `/data/museo.backup-*.sqlite3`, poi aggiorna lo schema in una transazione. Leggi il nome esatto nella sua risposta. Dopo l’avvio conserva una copia fuori dal volume con `docker compose cp app:/data/NOME_DEL_BACKUP.sqlite3 .`. L’account amministrativo e i codici esistenti sono preservati. La seconda esecuzione riconosce lo schema aggiornato.

Dalla versione `f51c8a2` la migrazione aggiunge `voci_listino` e inserisce gli importi iniziali. Conserva prenotazioni, righe tariffarie storiche, account, codici e dataset. Ripetendo il comando non si sovrascrivono i prezzi già configurati. Le migrazioni da versioni più vecchie aggiungono anche le strutture mancanti per sessioni, orari, richieste e storico tariffario.

Attendi che `migrate-db` confermi la riuscita prima di riavviare il container. Se il comando interrompe l’aggiornamento, conserva il messaggio e il backup indicato.

Per aggiornare un dataset dimostrativo già caricato, esegui il seed dopo l’avvio della nuova versione.

    docker compose exec app flask --app museodigitale seed-demo

Senza Docker, esegui `flask --app museodigitale seed-demo` dopo `migrate-db`. Il seed è facoltativo. Su un dataset già aggiornato, il seed verifica gli esempi già presenti prima di aggiungerne altri.

Apri [Museo Atlante](http://localhost:8080/) e l’[area amministrativa](http://localhost:8080/admin). Compose pubblica la porta 8080 solo sull’indirizzo locale. `docker compose down` conserva il volume. L’opzione `-v` rimuove il volume e i dati. Per fermare e riaprire il prototipo puoi usare `docker compose stop` e `docker compose up -d`.

## Avvio con Python 3.12

    python3.12 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
    flask --app museodigitale init-db
    flask --app museodigitale crea-admin admin
    flask --app museodigitale seed-demo
    flask --app museodigitale run --port 8080

Su PowerShell usa `py -3.12 -m venv .venv`, `.\.venv\Scripts\Activate.ps1` e `$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"`. Se hai un database della versione precedente, arresta Flask ed esegui `flask --app museodigitale migrate-db` prima di avviare. Il percorso predefinito è `instance/museo.sqlite3` e si può cambiare con `DATABASE_PATH`.

## Dimostrazione

- In **Visite e mostre** trovi le tab Visita libera, Visite guidate e Mostre temporanee. **Cerca per giorno** mostra gli appuntamenti in ordine cronologico. La mostra in corso precede le future. In sua assenza viene messa in evidenza la prossima. Nell’archivio restano visibili descrizione e periodo.
- In **Biglietti e tariffe** trovi condizioni e prezzi dimostrativi. Nel modulo indichi le quantità per categoria. Seleziona direttamente uno o due biglietti Famiglia 2+2. Ognuno occupa quattro posti. Bambini da 0 a 5 anni e altre gratuità hanno voci distinte. Per bambini e junior il modulo chiede di confermare l’accompagnamento quando il gruppo non include un pacchetto famiglia. La guida si aggiunge una volta per prenotazione, la mostra abbinata per partecipante e l’audioguida per dispositivo. Con il listino iniziale, museo guidato + mostra costa 25 € per un adulto, 62 € per una famiglia e 118 € per due famiglie. I contatori mostrano i prezzi e i requisiti del listino. Il calendario usa il fuso Europe/Rome e abilita i giorni con fasce compatibili e posti liberi. Il preventivo si aggiorna automaticamente nel riepilogo La tua visita, a lato su desktop e sotto i dati del referente su mobile. Si paga in loco.
- Il selettore del modulo propone tutte e cinque le formule. Partendo da una mostra puoi trovare le visite al museo che la precedono e conservare la fascia della mostra scelta quando è compatibile.
- In **Tariffe**, scegli una voce da modificare e salva l’importo in euro. Bambini e Ingresso gratuito restano a zero. Un prezzo applicato a un ordine confermato resta nello storico. Se un preventivo aperto cambia, il sito presenta il nuovo calcolo e chiede una nuova conferma.
- In **Panoramica**, seleziona il periodo delle sessioni, la tipologia o la categoria. Nel registro **Prenotazioni**, cerca un referente per nome o email. I pacchetti sono conteggiati una volta per persone e importo.
- In **La tua opinione**, usa il codice pubblico e l’email della prenotazione. Il questionario richiede otto risposte su scala da 1 a 5 e accetta un’osservazione facoltativa fino a 1.000 caratteri. Si può rispondere una volta per prenotazione attiva dopo la conclusione di tutti gli accessi.
- In fondo alla **Panoramica**, amministratori e operatori possono consultare media e numero di feedback per gli ultimi 7, 30 o 90 giorni oppure per tutto lo storico. Tipologia e Categoria valgono anche per la soddisfazione. Il periodo delle sessioni e quello delle visite concluse si impostano separatamente. La scheda **Feedback** è riservata all’amministratore e mostra anche tasso di risposta, valutazioni positive, grafici e suggerimenti. Il periodo segue la data locale di conclusione dell’ultimo accesso della prenotazione.
- Le liste paginate mostrano il totale filtrato, l’intervallo visualizzato e i controlli per spostarsi tra le pagine. Applicando nuovi filtri si torna alla prima pagina.
- In **Programmazione**, controlla prima l’anteprima di date, orari e conflitti, poi conferma. In **Orari del museo**, imposta i sette giorni e controlla le sessioni già programmate da verificare.
- La configurazione iniziale prevede lunedì chiuso, martedì–venerdì 09:30–18:00 e fine settimana 10:00–19:00. La homepage legge gli orari salvati e il modulo informazioni registra i messaggi nel gestionale. Usa dati fittizi.
- `seed-demo` usa dati fittizi e rispetta gli orari configurati. Se il calendario è troppo ristretto per creare gli esempi, l’operazione viene annullata per intero.

## Dataset dimostrativo definitivo

`reset-demo` rigenera la giornata di riferimento se il museo è aperto e 90 giorni di calendario su ciascun lato. Le fasce dimostrative lasciano tempo per la durata della visita entro la chiusura e rispettano l’eventuale ultimo ingresso. Gli importi provengono dal listino corrente. Il seed riproduce le composizioni e le quantità. I codici delle prenotazioni usano invece casualità sicura. In assenza di `--data-riferimento` lo scenario parte da oggi nel fuso Europe/Rome. `seed-demo` resta disponibile per il caricamento dimostrativo precedente.

Il reset genera feedback sintetici per circa il 30% delle prenotazioni idonee alla mezzanotte locale della data di riferimento. Il comando riepiloga feedback, prenotazioni idonee, tasso di risposta e soddisfazione media dell’intero scenario.

### Rigenerare un volume dimostrativo esistente da PowerShell

Apri Docker Desktop. Dalla stessa cartella usata per il progetto Compose, conserva il volume e la `SECRET_KEY` già configurati.

```powershell
git switch main
git pull --ff-only origin main
docker compose stop app
docker compose build app
docker compose run --rm --no-deps app flask --app museodigitale migrate-db
docker compose up -d
docker compose exec -e MUSEO_AMBIENTE_DEMO=1 app flask --app museodigitale reset-demo --seed 42
docker compose exec app flask --app museodigitale verifica-dati
```

Controlla il percorso e i conteggi mostrati dal comando. Il reset accetta un database operativo vuoto oppure il risultato intatto di un reset precedente. Per svuotare intenzionalmente tutti i dati operativi di un volume dimostrativo modificato usa `--tutti-dati-operativi`, rispondi `y` e digita `ELIMINA TUTTI I DATI OPERATIVI`. Conserva il percorso del backup indicato dal comando. Un feedback aggiunto dopo il reset, come una prenotazione aggiunta o annullata, richiede il consenso aggiuntivo.

Senza Docker, abilita `MUSEO_AMBIENTE_DEMO=1` nella sessione del terminale ed esegui `flask --app museodigitale reset-demo --seed 42`. Puoi aggiungere `--data-riferimento AAAA-MM-GG` in entrambe le modalità. `verifica-dati` funziona anche senza l’abilitazione demo e restituisce un codice diverso da zero se trova violazioni di integrità.

### Copia e ripristino del backup da PowerShell

Inserisci il percorso completo del backup SQLite stampato dal reset. Salva una copia fuori dal volume prima del ripristino.

```powershell
$BackupMuseo = Read-Host "Percorso del backup nel container"
docker compose cp "app:${BackupMuseo}" ./
docker compose stop app
docker compose run --rm --no-deps -e "MUSEO_BACKUP=$BackupMuseo" app python -c "import os, sqlite3; from pathlib import Path; sorgente = sqlite3.connect(Path(os.environ['MUSEO_BACKUP']).as_uri() + '?mode=ro', uri=True); destinazione = sqlite3.connect(os.environ['DATABASE_PATH']); sorgente.backup(destinazione); destinazione.close(); sorgente.close()"
docker compose up -d
docker compose exec app flask --app museodigitale verifica-dati
```

Il ripristino riporta il database allo stato precedente al reset. La verifica può quindi segnalare incongruenze già presenti in quello stato.

## Limiti del prototipo

Flask usa il proprio server di sviluppo per l’esecuzione locale. Il login amministrativo è privo di rate limiting. Un’eventuale pubblicazione su Internet richiederebbe un server adatto alla produzione, HTTPS e ulteriori protezioni per autenticazione ed esposizione del servizio.

Il questionario misura la soddisfazione per prenotazione. L’idoneità deriva dallo stato della prenotazione e dal termine degli accessi, senza verifica della presenza fisica. Le statistiche demo provengono da dati sintetici. Il personale legge e interpreta manualmente le osservazioni nel gestionale.

## Test e materiale per la relazione

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

Il collaudo facoltativo in Chromium usa `tests/collaudo_browser.py` su un’istanza demo già avviata. Installa Playwright in un ambiente di test, esegui `python -m playwright install chromium`, imposta `COLLAUDO_PASSWORD` con la password dell’account di prova e avvia:

    python tests/collaudo_browser.py --screenshot docs/screenshot

Il collaudo mirato dei ruoli usa lo stesso ambiente e genera account e sessioni dimostrative. Eseguilo su una copia di prova con un amministratore, il catalogo demo e guide libere con sessioni future.

    python tests/collaudo_ruoli.py --url http://localhost:8080 --screenshot docs/screenshot

Il collaudo dei feedback avvia un server locale su una porta libera e crea un database temporaneo con dati sintetici. Con Playwright e Chromium installati, dalla radice del repository esegui:

    python -m tests.collaudo_feedback --screenshot docs/screenshot

- Biglietteria e servizi. [Calendario](docs/screenshot/calendario-prenotazione.png) · [Riepilogo durante lo scorrimento](docs/screenshot/riepilogo-sticky.png) · [Due famiglie](docs/screenshot/due-famiglie.png) · [Prenotazione combinata](docs/screenshot/combinata-guidata.png) · [Listino](docs/screenshot/biglietti-tariffe.png) · [Modulo desktop](docs/screenshot/prenotazione.png) · [Modulo mobile](docs/screenshot/prenotazione-mobile.png) · [Preventivo](docs/screenshot/riepilogo-tariffe.png) · [Archivio](docs/screenshot/archivio-mostre.png) · [Indicazioni e servizi](docs/screenshot/servizi-visitatori.png)
- Catture del sito pubblico. [Homepage e header](docs/screenshot/homepage.png) · [Footer](docs/screenshot/footer.png) · [Visita libera](docs/screenshot/visita-libera.png) · [Visite guidate](docs/screenshot/esperienze.png) · [Mostre temporanee](docs/screenshot/mostre-temporanee.png) · [Catalogo per giorno](docs/screenshot/catalogo.png) · [Orari e contatti](docs/screenshot/orari-contatti.png)
- Catture dei ruoli. [Utenti](docs/screenshot/utenti-admin.png) · [Dashboard amministratore](docs/screenshot/dashboard.png) · [Dashboard operatore](docs/screenshot/dashboard-operatore.png) · [Agenda guida](docs/screenshot/agenda-guida.png)
- Catture dei feedback. [Identificazione](docs/screenshot/feedback-identificazione.png) · [Questionario](docs/screenshot/feedback-questionario.png) · [Conferma](docs/screenshot/feedback-conferma.png) · [Dashboard Feedback](docs/screenshot/feedback-dashboard.png) · [Osservazioni](docs/screenshot/feedback-osservazioni.png) · [Questionario mobile](docs/screenshot/feedback-mobile.png)
- Catture dell’amministrazione. [Tariffe](docs/screenshot/tariffe-admin.png) · [Esperienze](docs/screenshot/esperienze-admin.png) · [Guide](docs/screenshot/guide.png) · [Mostre](docs/screenshot/mostre-admin.png) · [Programmazione](docs/screenshot/pianificazione.png)
- API, diagrammi e risultati del collaudo. [DOCUMENTAZIONE.md](DOCUMENTAZIONE.md)
