"""Matrice statica delle operazioni riservate, con accesso negato per impostazione iniziale."""

from .servizi import ErroreApplicativo

RUOLI = {"amministratore": "Amministratore", "operatore": "Operatore", "guida": "Guida"}
COMUNI = {"logout", "cambia_password"}
OPERATIVE = {
    # Le rotte legacy delle visite restano soggette agli stessi permessi e alla stessa proiezione.
    "visite_admin", "nuova_visita", "aggiorna_visita", "prenotazioni_admin", "dashboard",
    "esperienze_admin", "nuova_esperienza", "aggiorna_esperienza",
    "sessioni_admin", "nuova_sessione", "aggiorna_sessione", "prenotazioni_sessione",
    "programmazioni_admin", "nuova_programmazione", "aggiorna_programmazione",
    "genera_programmazione", "anteprima_programmazione", "guide_admin",
    "mostre_admin", "nuova_mostra", "aggiorna_mostra", "prenotazioni_filtrate",
    "audioguide_del_giorno", "orari_amministrativi",
}
RISERVATE_AMMINISTRATORE = {
    "listino_amministrativo", "modifica_tariffa", "nuova_guida", "aggiorna_guida",
    "aggiorna_orari", "richieste_amministrative", "gestisci_richiesta",
    "utenti", "nuovo_utente", "aggiorna_utente", "feedback_admin",
}
PERMESSI = {
    "amministratore": COMUNI | OPERATIVE | RISERVATE_AMMINISTRATORE,
    "operatore": COMUNI | OPERATIVE,
    "guida": COMUNI | {"appuntamenti_guida"},
}


def verifica(utente, operazione):
    if utente is None:
        raise ErroreApplicativo(401, "accesso_richiesto", "Accedi per continuare.")
    if operazione not in PERMESSI.get(utente.ruolo, ()):
        raise ErroreApplicativo(403, "accesso_negato", "Il tuo ruolo non consente questa operazione.")
