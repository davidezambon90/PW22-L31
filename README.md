# PW22-L31 – MuseoDigitale

Project Work 22 del corso di laurea L-31. Il prototipo digitalizza il catalogo delle visite e la gestione delle prenotazioni di un piccolo museo simulato.

## Avvio con Python

Dalla radice del repository, con Python 3.12:

    python3.12 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
    flask --app museodigitale init-db
    flask --app museodigitale crea-admin admin
    flask --app museodigitale run --port 8080

Su PowerShell usa `py -3.12 -m venv .venv` per creare l'ambiente, `.\.venv\Scripts\Activate.ps1` per attivarlo e `$env:SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"` per impostare la chiave.

`init-db` può essere ripetuto. `crea-admin admin` va eseguito una volta e chiede una password di almeno 12 caratteri. Il database locale è in `instance/museo.sqlite3`. La variabile `DATABASE_PATH` permette di usare un altro file. Tieni `SECRET_KEY` fuori da Git e conserva la stessa chiave tra riavvii se vuoi mantenere valide le sessioni già emesse.

## Avvio con Docker Compose

Dalla radice del repository, imposta una chiave e avvia il servizio:

    export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
    docker compose up --build -d
    docker compose exec app flask --app museodigitale crea-admin admin

Puoi impostare `SECRET_KEY` anche in un file locale `.env`. Compose inizializza automaticamente il database e avvia un solo container applicativo. Il volume nominato `dati_museo` contiene SQLite. `docker compose down` arresta il servizio conservando i dati. Un successivo `docker compose up -d` riutilizza il volume. L'opzione `-v` di `down` elimina anche il volume.

## Uso e verifiche

- Apri [il catalogo](http://localhost:8080/) e accedi all'[amministrazione](http://localhost:8080/admin) con l'account creato da terminale. Le due modalità usano la stessa porta e si avviano una alla volta. In Compose, `MUSEO_PORT` permette di scegliere una porta alternativa per il collaudo.
- Crea una visita futura dall'amministrazione, poi prenota e annulla dal catalogo usando dati simulati. Il catalogo iniziale è vuoto.
- Installa `requirements-dev.txt` nell'ambiente virtuale ed esegui `python -m pytest -q`. I test usano file SQLite temporanei.
- I diagrammi, le scelte e i risultati delle milestone sono in [DOCUMENTAZIONE.md](DOCUMENTAZIONE.md).

L'avvio usa il server di sviluppo Flask ed espone il prototipo su un indirizzo locale. La configurazione è destinata alla dimostrazione universitaria.
