const testata = document.querySelector(".pagina-pubblica .testata");
const menu = testata.querySelector(".menu-pubblico");
const nav = testata.querySelector(".nav-pubblica");
const mobile = matchMedia("(max-width: 1100px)");
let riferimento = scrollY;

function menuAperto() {
  return menu.getAttribute("aria-expanded") === "true";
}

function impostaMenu(aperto) {
  menu.setAttribute("aria-expanded", String(aperto));
  if (aperto) testata.classList.remove("testata-nascosta");
}

function adattaMenu() {
  menu.hidden = !mobile.matches;
  impostaMenu(false);
}

// La soglia accumula i piccoli movimenti prima di cambiare direzione visibile.
function aggiornaTestata() {
  const posizione = Math.max(0, scrollY);
  if (posizione <= 100) {
    testata.classList.remove("testata-compatta", "testata-nascosta");
    riferimento = posizione;
    return;
  }
  testata.classList.add("testata-compatta");
  if (menuAperto() || testata.contains(document.activeElement)) {
    testata.classList.remove("testata-nascosta");
    riferimento = posizione;
    return;
  }
  if (Math.abs(posizione - riferimento) < 14) return;
  testata.classList.toggle("testata-nascosta", posizione > riferimento);
  riferimento = posizione;
}

testata.classList.add("menu-attivo");
adattaMenu();
mobile.addEventListener("change", adattaMenu);
window.addEventListener("scroll", aggiornaTestata, { passive: true });
menu.addEventListener("click", () => impostaMenu(!menuAperto()));
testata.addEventListener("focusin", () => testata.classList.remove("testata-nascosta"));
testata.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape" && menuAperto()) {
    impostaMenu(false);
    menu.focus();
  }
});
nav.addEventListener("click", (evento) => {
  if (evento.target.closest("a")) impostaMenu(false);
});
aggiornaTestata();
