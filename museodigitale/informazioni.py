"""Ricezione e consultazione amministrativa delle richieste di informazioni."""

from datetime import timedelta

from sqlalchemy import func, select

from . import servizi
from .modelli import RichiestaInformazioni, db
from .servizi import ErroreApplicativo, intero_positivo, testo_obbligatorio

CATEGORIE = {"generali": "Informazioni generali", "gruppi": "Visite di gruppo", "privati": "Eventi privati", "altro": "Altre richieste"}
LIMITE_PAGINA = 12


def _categoria(valore):
    if not isinstance(valore, str) or valore not in CATEGORIE:
        raise ErroreApplicativo(400, "categoria_non_valida", "Scegli una categoria della richiesta.")
    return valore


def registra(dati):
    """Valida il messaggio e limita gli invii ravvicinati dallo stesso indirizzo."""
    if dati.get("sito_web"):
        raise ErroreApplicativo(400, "richiesta_non_valida", "Non è stato possibile registrare la richiesta.")
    nome = testo_obbligatorio(dati, "nome", 120)
    email = servizi.email_normalizzata(dati)
    categoria = _categoria(dati.get("categoria"))
    messaggio = testo_obbligatorio(dati, "messaggio", 2000)
    with servizi.transazione_scrittura():
        adesso = servizi.ora_utc()
        recenti = db.session.scalar(select(func.count()).select_from(RichiestaInformazioni).where(
            RichiestaInformazioni.email == email, RichiestaInformazioni.creata_il >= adesso - timedelta(minutes=10),
        ))
        if recenti >= 3:
            raise ErroreApplicativo(429, "troppe_richieste", "Attendi qualche minuto prima di inviare un’altra richiesta.")
        db.session.add(RichiestaInformazioni(
            nome=nome, email=email, categoria=categoria, messaggio=messaggio, creata_il=adesso,
        ))
    return {"messaggio": "La richiesta è stata registrata correttamente."}


def _rappresenta(richiesta):
    return {
        "id": richiesta.id, "nome": richiesta.nome, "email": richiesta.email, "categoria": richiesta.categoria,
        "messaggio": richiesta.messaggio, "creata_il": servizi.data_iso(richiesta.creata_il),
        "gestita": richiesta.gestita_il is not None,
    }


def elenco(pagina, categoria, stato):
    query = select(RichiestaInformazioni)
    if categoria:
        query = query.where(RichiestaInformazioni.categoria == _categoria(categoria))
    if stato == "gestita":
        query = query.where(RichiestaInformazioni.gestita_il.is_not(None))
    elif stato == "nuova":
        query = query.where(RichiestaInformazioni.gestita_il.is_(None))
    elif stato:
        raise ErroreApplicativo(400, "stato_non_valido", "Scegli uno stato valido.")
    query = query.order_by(RichiestaInformazioni.creata_il.desc(), RichiestaInformazioni.id.desc())
    righe = list(db.session.scalars(query.offset((pagina - 1) * LIMITE_PAGINA).limit(LIMITE_PAGINA + 1)))
    return {"elementi": [_rappresenta(riga) for riga in righe[:LIMITE_PAGINA]], "pagina": pagina,
            "ha_altre": len(righe) > LIMITE_PAGINA}


def contrassegna(richiesta_id, dati):
    """Conserva il primo istante in cui il personale ha gestito il messaggio."""
    if dati != {"gestita": True} or type(dati.get("gestita")) is not bool:
        raise ErroreApplicativo(400, "stato_non_valido", "Indica che la richiesta è stata gestita.")
    with servizi.transazione_scrittura():
        richiesta = db.session.get(RichiestaInformazioni, intero_positivo(richiesta_id, "richiesta_id"))
        if richiesta is None:
            raise ErroreApplicativo(404, "richiesta_inesistente", "Richiesta non trovata.")
        if richiesta.gestita_il is None:
            richiesta.gestita_il = servizi.ora_utc()
        return _rappresenta(richiesta)
