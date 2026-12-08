# PW22-L31 – MuseoDigitale

Project Work 22 del corso di laurea L-31. Il progetto digitalizza il catalogo delle visite e la gestione delle prenotazioni di un piccolo museo simulato.

Per inizializzare lo schema e avviare Flask con Python 3.12:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
flask --app museodigitale init-db
flask --app museodigitale run --port 8080
```

Per eseguire le verifiche automatiche, usa `python -m pytest`.

Lo sviluppo e le verifiche sono descritti in [DOCUMENTAZIONE.md](DOCUMENTAZIONE.md).
