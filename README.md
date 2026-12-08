# PW22-L31 – MuseoDigitale

MuseoDigitale è il prototipo del Museo Atlante, istituzione immaginaria di Genova dedicata alla navigazione, alla cartografia e alla scienza del mare. Il sito pubblico consente di prenotare la collezione permanente, una visita guidata o una mostra e di combinare due accessi in un’unica prenotazione. Il pagamento è previsto alla biglietteria. Il personale gestisce guide, mostre, esperienze, sessioni e prenotazioni nell’area amministrativa.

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

### Aggiornamento di un volume SQLite della versione precedente

Dalla stessa directory Compose usata in precedenza, conserva il volume `dati_museo`. Usa lo stesso nome di progetto Compose se ne avevi impostato uno esplicitamente.

    docker compose stop app
    docker compose build app
    docker compose run --rm --no-deps app flask --app museodigitale migrate-db
    docker compose up -d

Il comando crea prima un backup in `/data/museo.backup-*.sqlite3`, poi aggiorna lo schema in una transazione. Le sessioni già presenti sono conservate come importate. Per riaprire una sessione futura in catalogo, completane i requisiti dal calendario, assegnando una guida attiva e una capienza entro 20 posti. I codici precedenti continuano a funzionare per l’annullamento. Le prenotazioni importate hanno formula storica, zero audioguide e importi non valorizzati. Leggi il nome esatto nella sua risposta. Dopo l’avvio puoi conservarne una copia fuori dal volume con `docker compose cp app:/data/NOME_DEL_BACKUP.sqlite3 .`. L’account amministrativo esistente resta valido. Un secondo `migrate-db` riconosce lo schema aggiornato.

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

- Nel catalogo usa Cerca per giorno per vedere subito gli ingressi, le visite guidate, le mostre e i posti rimasti. In alternativa esplora le esperienze e apri le date di quella che ti interessa.
- Scegli una formula, un orario ed eventualmente un secondo ingresso alla mostra. Indica da una a dieci persone e le eventuali audioguide, quindi calcola il riepilogo e conferma. Conserva il codice per annullare.
- In amministrazione crea guide e mostre nella sezione dedicata. Usa il calendario per una sessione singola o crea una programmazione ricorrente. Per la collezione permanente la capienza predefinita è 40, per la mostra 20 e per la visita guidata 15, con limite di 20 per le guidate.
- `seed-demo` carica la collezione permanente, 14 esperienze guidate, cinque guide e tre mostre consecutive. Nel collaudo ha generato 124 sessioni future, 6 passate e 181 prenotazioni. Le date dipendono dal giorno del primo caricamento. Il comando riusa le tipologie tematiche del dataset precedente, preserva i record esistenti e salta i caricamenti successivi.
- Per verificare il dataset, controlla il calendario per modalità, il registro per formula e stato e il conteggio giornaliero delle audioguide. Usa la demo su una copia dedicata, con un volume Compose separato se mantieni anche dati di lavoro.

## Test e materiale per la relazione

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

Il collaudo facoltativo in Chromium usa `tests/collaudo_browser.py` su un’istanza demo già avviata. Installa Playwright in un ambiente di test, esegui `python -m playwright install chromium`, imposta `COLLAUDO_PASSWORD` con la password dell’account di prova e avvia:

    python tests/collaudo_browser.py --screenshot docs/screenshot

Il collaudo genera nuovi record fittizi. Gli screenshot di [homepage](docs/screenshot/homepage.png), [catalogo per giorno](docs/screenshot/catalogo.png), [prenotazione combinata](docs/screenshot/prenotazione.png), [pianificazione](docs/screenshot/pianificazione.png) e [login](docs/screenshot/login.png) sono ripresi da Chromium. Il diario tecnico, i diagrammi, il contratto API e i risultati del collaudo sono in [DOCUMENTAZIONE.md](DOCUMENTAZIONE.md).
