"""Pagine HTML di MuseoDigitale."""

from flask import Blueprint, render_template

pagine = Blueprint("pagine", __name__)


@pagine.get("/")
def catalogo():
    """Mostra la pagina pubblica del museo."""
    return render_template("catalogo.html")
