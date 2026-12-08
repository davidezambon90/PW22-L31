# PW22-L31 – MuseoDigitale

MuseoDigitale è il prototipo del Museo Atlante, istituzione immaginaria di Genova dedicata alla navigazione, alla cartografia e alla scienza del mare. Il sito pubblico consente di scegliere un’esperienza, un giorno e una fascia oraria, prenotare posti e annullare una prenotazione. Il personale gestisce tipi di visita, programmazioni, sessioni e prenotazioni nell’area amministrativa.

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

Il comando crea prima un backup in `/data/museo.backup-*.sqlite3`, poi migra visite e prenotazioni in una transazione. Leggi il nome esatto nella sua risposta. Dopo l’avvio puoi conservarne una copia fuori dal volume con `docker compose cp app:/data/NOME_DEL_BACKUP.sqlite3 .`. L’account amministrativo esistente resta valido. Un secondo `migrate-db` riconosce lo schema aggiornato.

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

- Apri il catalogo, cerca per titolo o categoria e seleziona un giorno e un orario. Prenota con un’email fittizia e conserva il codice per annullare.
- Nell’area amministrativa crea un tipo di visita, poi aggiungi una sessione dal calendario oppure più orari dalla programmazione. Le regole possono essere singole, settimanali o mensili.
- Il seed prepara 14 esperienze, 84 sessioni future e 8 passate alla prima esecuzione, con 148 prenotazioni fittizie. Il calendario è relativo al giorno del caricamento. Le prove e i dati demo sono destinati a un’istanza dimostrativa.

## Test e materiale per la relazione

    python -m pip install -r requirements-dev.txt
    python -m pytest -q

Il collaudo facoltativo in Chromium usa `tests/collaudo_browser.py` su un’istanza demo già avviata. Installa Playwright in un ambiente di test, esegui `python -m playwright install chromium`, imposta `COLLAUDO_PASSWORD` con la password dell’account di prova e avvia:

    python tests/collaudo_browser.py --screenshot docs/screenshot

Il collaudo genera nuovi record fittizi. Gli screenshot di [homepage](docs/screenshot/homepage.png), [catalogo](docs/screenshot/catalogo.png), [pianificazione](docs/screenshot/pianificazione.png) e [login](docs/screenshot/login.png) sono ripresi da Chromium. Il diario tecnico, i diagrammi, il contratto API e i risultati del collaudo sono in [DOCUMENTAZIONE.md](DOCUMENTAZIONE.md).
