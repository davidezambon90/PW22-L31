# PW22-L31 – MuseoDigitale

MuseoDigitale è il prototipo del Museo Atlante, istituzione immaginaria di Genova dedicata alla navigazione, alla cartografia e alla scienza del mare. Il sito pubblico distingue collezione permanente, visite guidate e mostre e permette di consultare gli appuntamenti per giorno, prenotare accessi combinati con tariffe miste e inviare richieste di informazioni. Il personale gestisce orari, programmazione, guide, mostre, tariffe e registro delle prenotazioni nell’area amministrativa.

## Windows 11 con Docker Desktop

Apri PowerShell nella cartella del repository e aggiorna il branch di sviluppo.

    git fetch origin
    git switch develop/museodigitale
    git pull --ff-only origin develop/museodigitale

Avvia Docker Desktop. Mantieni la tua chiave `SECRET_KEY`, ad esempio in un file locale `.env` escluso da Git. Per generare una chiave in una prima installazione con PowerShell:

    $bytes = New-Object byte[] 32
    $generatore = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $generatore.GetBytes($bytes)
    $generatore.Dispose()
    $env:SECRET_KEY = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()

### Prima installazione

    docker compose up --build -d
    docker compose exec app flask --app museodigitale crea-admin admin
    docker compose exec app flask --app museodigitale seed-demo

`crea-admin` si esegue una volta e chiede una password di almeno 12 caratteri. `seed-demo` è facoltativo e va eseguito manualmente sull’istanza dimostrativa. Il catalogo nuovo parte vuoto.

### Aggiornamento da `d05032f`

Per la rifinitura del modulo, dopo aver aggiornato il branch esegui `docker compose up -d --build` con lo stesso progetto Compose, volume e `SECRET_KEY`. Lo schema da `d05032f` supporta già questa versione.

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

Senza Docker, esegui `flask --app museodigitale seed-demo` dopo `migrate-db`. Il seed è facoltativo. Su un dataset già aggiornato, come quello generato da `f51c8a2`, non aggiunge ordini o mostre.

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

- Nel catalogo puoi esplorare le tre sezioni o cercare le fasce di un giorno. La mostra in corso precede le future. In sua assenza viene messa in evidenza la prossima. Nell’archivio restano visibili descrizione e periodo.
- In **Biglietti e tariffe** trovi condizioni e prezzi dimostrativi. Nel modulo indichi le quantità per categoria e, quando applicabile, il biglietto famiglia. I contatori mostrano i prezzi e i requisiti del listino. Il preventivo si aggiorna automaticamente e la conferma si abilita quando il nuovo importo è disponibile. Si paga in loco.
- In **Tariffe**, scegli una voce da modificare e salva l’importo in euro. La gratuità resta a zero e lo sconto di pacchetto può compensare al massimo i suoi supplementi. Un prezzo applicato a un ordine confermato resta nello storico. Se un preventivo aperto cambia, il sito presenta il nuovo calcolo e chiede una nuova conferma.
- In **Panoramica**, seleziona il periodo delle sessioni, la tipologia o la categoria. Nel registro **Prenotazioni**, cerca un referente per nome o email. I pacchetti sono conteggiati una volta per persone e importo.
- In **Programmazione**, controlla prima l’anteprima di date, orari e conflitti, poi conferma. In **Orari del museo**, imposta i sette giorni e controlla le sessioni già programmate da verificare.
- La configurazione iniziale prevede lunedì chiuso, martedì–venerdì 09:30–18:00 e fine settimana 10:00–19:00. La homepage legge gli orari salvati e il modulo informazioni registra i messaggi nel gestionale. Usa dati fittizi.
- `seed-demo` usa dati fittizi e rispetta gli orari configurati. Se il calendario è troppo ristretto per creare gli esempi, l’operazione viene annullata per intero.

## Test e materiale per la relazione

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

Il collaudo facoltativo in Chromium usa `tests/collaudo_browser.py` su un’istanza demo già avviata. Installa Playwright in un ambiente di test, esegui `python -m playwright install chromium`, imposta `COLLAUDO_PASSWORD` con la password dell’account di prova e avvia:

    python tests/collaudo_browser.py --screenshot docs/screenshot

Il collaudo genera nuovi record fittizi.

- Biglietteria e servizi. [Listino](docs/screenshot/biglietti-tariffe.png) · [Modulo desktop](docs/screenshot/prenotazione.png) · [Modulo mobile](docs/screenshot/prenotazione-mobile.png) · [Preventivo](docs/screenshot/riepilogo-tariffe.png) · [Archivio](docs/screenshot/archivio-mostre.png) · [Indicazioni e servizi](docs/screenshot/servizi-visitatori.png)
- Catture del sito pubblico. [Homepage](docs/screenshot/homepage.png) · [Visite guidate](docs/screenshot/esperienze.png) · [Mostre temporanee](docs/screenshot/mostre-temporanee.png) · [Catalogo per giorno](docs/screenshot/catalogo.png) · [Orari e contatti](docs/screenshot/orari-contatti.png)
- Catture dell’amministrazione. [Panoramica](docs/screenshot/dashboard.png) · [Tariffe](docs/screenshot/tariffe-admin.png) · [Esperienze](docs/screenshot/esperienze-admin.png) · [Guide](docs/screenshot/guide.png) · [Mostre](docs/screenshot/mostre-admin.png) · [Programmazione](docs/screenshot/pianificazione.png)
- API, diagrammi e risultati del collaudo. [DOCUMENTAZIONE.md](DOCUMENTAZIONE.md)
