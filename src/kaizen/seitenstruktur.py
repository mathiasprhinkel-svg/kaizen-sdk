# SPDX-License-Identifier: Apache-2.0
"""Seitenstruktur als KIZ-Ausgabe (Owner 01.11.2026 14:59:46, C794: 'zenith muss in der Lage sein die seitenstruktur direkt
selbst zu entwerfen in kiz und nurt noch nach html zu konvertieren. auch html/javascript kombinationen sind logisch und
sinnvoll, ggf sogar bei html previewmöglichkeit, ...').

Ein KAIZEN-Programm beschreibt eine Seite über die vorhandene Ausgabe `OUT`, ohne neuen Befehl: es gibt einen
**Strukturstrom** aus -- feste Codes für Titel, Stil, Abschnitt, Absatz, Liste, Link, Feld und Knopf, Texte als Zeichencodes
mit 0 am Ende. Die Ziele machen daraus nur noch HTML:

* `seite` -- statisches HTML, beim Bau aus dem Strom der VM konvertiert (`html`);
* `seite_js` -- dieselbe Seite, die das Programm selbst im Browser ausführt und das DOM aus dem Strom baut
  (`createElement`/`textContent`, nie `innerHTML`); ein Knopf ruft das Programm mit seiner Aktionsnummer als Eingabe auf,
  so kommen Klicks und Zustände aus demselben KIZ-Programm.

Beide Ziele erzeugen im Element `main#seite` dieselbe Struktur; die Rundreise vergleicht sie (`zenith.kaizen.programmierjob`).

Format, Version 1 (alle Werte ganze Zahlen):
  KOPF 23123 1 ('ZS', Version) -- dann Einträge:
  1 TITEL text·0      2 STIL n (1 hell, 2 dunkel)      12 NAV (Verweise auf die Abschnitte mit Überschrift)
  3 ABSCHNITT text·0 (Überschrift, darf leer sein) ... 11 ABSCHNITT_ENDE
  4 ABSATZ text·0     5 LISTE  6 PUNKT text·0 ...  7 LISTE_ENDE
  8 LINK text·0 adresse·0 (nur https, http, mailto, #abschnitt-n)
  9 FELD name·0 typ (1 Text, 2 E-Mail, 3 Zahl) beschriftung·0     10 KNOPF text·0 aktion (1..999)
  13 ZUSTAND n (0..2^31-1): der Zustand für den nächsten Aufruf (nur `seite_js`, nicht im DOM)

Aufruf bei `seite_js`: das Programm bekommt immer zwei Eingaben, Aktion und Zustand (Start 0 und 0); ein Knopf ruft es mit
seiner Aktion und dem zuletzt ausgegebenen Zustand auf. `IN` ohne Eingabe bricht ab, deshalb gibt es immer beide.
"""
from __future__ import annotations

import html as _html
import re
from typing import Any

KOPF = (23123, 1)
TITEL, STIL, ABSCHNITT, ABSATZ, LISTE, PUNKT, LISTE_ENDE, LINK, FELD, KNOPF, ABSCHNITT_ENDE, NAV, ZUSTAND = range(1, 14)
#: die Eingaben beim Start von `seite_js`: Aktion 0, Zustand 0
START = (0, 0)
STILE = {1: "hell", 2: "dunkel"}
FELDTYPEN = {1: "text", 2: "email", 3: "number"}
#: so viele Werte darf ein Strom haben (wie die Regel TEXT des Entwurfs, entwurf_folge.MAX_AUSGABEN)
HOECHSTENS_WERTE = 4096
_ADRESSE = re.compile(r"^(?:https?://[^\s<>\"']{1,300}|mailto:[^\s<>\"']{1,300}|#abschnitt-\d{1,3})$", re.IGNORECASE)
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
KENNZEICHNUNG = "Diese Seite schreibt ein KAIZEN-Programm"
_CSS = {
    "hell": "body{margin:0;font-family:system-ui,sans-serif;background:#f7f8fb;color:#1b2333;line-height:1.5}",
    "dunkel": "body{margin:0;font-family:system-ui,sans-serif;background:#0b1020;color:#dfe8ff;line-height:1.5}",
}
_GERUEST = ("main{max-width:46rem;margin:0 auto;padding:0 1.5rem 3rem}header{padding:3rem 0 1.5rem;text-align:center}"
            "h1{margin:0;font-size:2.2rem}nav{text-align:center;padding:.5rem 0 1rem}nav a{margin:0 .6rem;color:inherit}"
            "section{margin:1.5rem 0}h2{font-size:1.3rem;margin:0 0 .4rem}label{display:block;margin:.5rem 0}"
            "input{margin-left:.5rem}button{font:inherit;padding:.4rem .9rem;margin:.3rem .3rem 0 0}"
            "footer{font-size:.8rem;opacity:.7;text-align:center;padding:1rem}")


class StrukturFehler(ValueError):
    """Der Strom ist keine gültige Seitenstruktur (Kopf, Codes, Texte, Verschachtelung, Adressen)."""


def lesen(werte: list[int]) -> dict[str, Any]:
    """Den Strom prüfen und als Seite lesen: {titel, stil, inhalt: [Knoten]}. Knoten: ('abschnitt', überschrift, [kinder]),
    ('absatz', text), ('liste', [punkte]), ('link', text, adresse), ('feld', name, typ, beschriftung), ('knopf', text,
    aktion), ('nav',). StrukturFehler mit Stelle bei jedem Verstoß."""
    werte = [int(w) for w in werte]
    if len(werte) > HOECHSTENS_WERTE:
        raise StrukturFehler(f"mehr als {HOECHSTENS_WERTE} Werte")
    if tuple(werte[:2]) != KOPF:
        raise StrukturFehler(f"Kopf {werte[:2]} statt {list(KOPF)}")
    pos = 2

    def wert() -> int:
        nonlocal pos
        if pos >= len(werte):
            raise StrukturFehler(f"Strom endet mitten im Eintrag (Stelle {pos})")
        pos += 1
        return werte[pos - 1]

    def text() -> str:
        zeichen = []
        while (w := wert()) != 0:
            if not 1 <= w <= 0x10FFFF or 0xD800 <= w <= 0xDFFF:
                raise StrukturFehler(f"kein Zeichen: {w} (Stelle {pos - 1})")
            zeichen.append(chr(w))
        return "".join(zeichen)

    seite: dict[str, Any] = {"titel": None, "stil": "hell", "inhalt": [], "zustand": None}
    ziel: list[Any] = seite["inhalt"]
    abschnitt: list[Any] | None = None
    while pos < len(werte):
        code = wert()
        if code == TITEL:
            if seite["titel"] is not None:
                raise StrukturFehler("zweiter Titel")
            seite["titel"] = text()
        elif code == STIL:
            n = wert()
            if n not in STILE:
                raise StrukturFehler(f"Stil {n} unbekannt")
            seite["stil"] = STILE[n]
        elif code == NAV:
            ziel.append(("nav",))
        elif code == ABSCHNITT:
            if abschnitt is not None:
                raise StrukturFehler("Abschnitt im Abschnitt")
            abschnitt = []
            seite["inhalt"].append(("abschnitt", text(), abschnitt))
            ziel = abschnitt
        elif code == ABSCHNITT_ENDE:
            if abschnitt is None:
                raise StrukturFehler("Abschnittsende ohne Abschnitt")
            abschnitt, ziel = None, seite["inhalt"]
        elif code == ABSATZ:
            ziel.append(("absatz", text()))
        elif code == LISTE:
            punkte = []
            while (c := wert()) != LISTE_ENDE:
                if c != PUNKT:
                    raise StrukturFehler(f"in einer Liste nur Punkte, nicht {c} (Stelle {pos - 1})")
                punkte.append(text())
            ziel.append(("liste", punkte))
        elif code == LINK:
            beschriftung, adresse = text(), text()
            if not _ADRESSE.fullmatch(adresse):
                raise StrukturFehler(f"Adresse {adresse[:60]!r} nicht erlaubt (nur https, http, mailto, #abschnitt-n)")
            ziel.append(("link", beschriftung, adresse))
        elif code == FELD:
            name, typ = text(), wert()
            if not _NAME.fullmatch(name) or typ not in FELDTYPEN:
                raise StrukturFehler(f"Feld {name!r}/{typ} ungültig")
            ziel.append(("feld", name, FELDTYPEN[typ], text()))
        elif code == ZUSTAND:
            n = wert()
            if not 0 <= n < 2**31:
                raise StrukturFehler(f"Zustand {n} außerhalb 0..2^31-1")
            seite["zustand"] = n
        elif code == KNOPF:
            beschriftung, aktion = text(), wert()
            if not 1 <= aktion <= 999:
                raise StrukturFehler(f"Aktion {aktion} außerhalb 1..999")
            ziel.append(("knopf", beschriftung, aktion))
        else:
            raise StrukturFehler(f"Code {code} unbekannt (Stelle {pos - 1})")
    if abschnitt is not None:
        raise StrukturFehler("Abschnitt ohne Ende")
    if not seite["titel"]:
        raise StrukturFehler("Titel fehlt")
    return seite


def _knoten_html(knoten: tuple, abschnitte: list[tuple[int, str]]) -> str:
    e = _html.escape
    art = knoten[0]
    if art == "absatz":
        return f"<p>{e(knoten[1])}</p>"
    if art == "liste":
        return "<ul>" + "".join(f"<li>{e(p)}</li>" for p in knoten[1]) + "</ul>"
    if art == "link":
        return f'<p><a href="{e(knoten[2])}">{e(knoten[1])}</a></p>'
    if art == "feld":
        return f'<label>{e(knoten[3])}<input name="{e(knoten[1])}" type="{knoten[2]}"></label>'
    if art == "knopf":
        return f'<button type="button" data-aktion="{knoten[2]}">{e(knoten[1])}</button>'
    if art == "nav":
        return "<nav>" + "".join(f'<a href="#abschnitt-{i}">{e(h)}</a>' for i, h in abschnitte) + "</nav>"
    raise StrukturFehler(f"Knoten {art}")


def inhalt_html(seite: dict[str, Any]) -> str:
    """Der Inhalt von `main#seite` -- genau das, was der JS-Renderer (`RENDERER_JS`) im Browser baut."""
    e = _html.escape
    abschnitte = [(i, k[1]) for i, k in enumerate(seite["inhalt"]) if k[0] == "abschnitt" and k[1]]
    teile = [f"<header><h1>{e(seite['titel'])}</h1></header>"]
    for i, k in enumerate(seite["inhalt"]):
        if k[0] == "abschnitt":
            kopf = f"<h2>{e(k[1])}</h2>" if k[1] else ""
            teile.append(f'<section id="abschnitt-{i}">{kopf}' + "".join(_knoten_html(x, abschnitte) for x in k[2])
                         + "</section>")
        else:
            teile.append(_knoten_html(k, abschnitte))
    return "".join(teile)


def _rahmen(titel: str, stil: str, inhalt: str, skript: str = "") -> str:
    return (f'<!doctype html><html lang="de"><head><meta charset="utf-8"><title>{_html.escape(titel)}</title>'
            f"<style>{_CSS[stil]}{_GERUEST}</style></head><body><main id=\"seite\">{inhalt}</main>"
            f'<footer id="kennung">{KENNZEICHNUNG}</footer>{skript}</body></html>')


def html(werte: list[int]) -> str:
    """Ziel `seite`: der Strom als statische HTML-Seite (eigenständig, ohne Skript)."""
    seite = lesen(werte)
    return _rahmen(seite["titel"], seite["stil"], inhalt_html(seite))


#: der Renderer im Browser: liest den Strom wie `lesen` (gekürzt auf das Bauen; die Prüfung macht der Kern beim Bau) und baut
#: `main#seite` mit createElement/textContent; Adressen nur wie `_ADRESSE`
RENDERER_JS = r"""
const ADRESSE = /^(?:https?:\/\/[^\s<>"']{1,300}|mailto:[^\s<>"']{1,300}|#abschnitt-\d{1,3})$/i;
const FELDTYPEN = {1: 'text', 2: 'email', 3: 'number'};
function el(tag, text) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; return e; }
function strukturBauen(werte, haupt, ausfuehren) {
  let pos = 2; const wert = () => Number(werte[pos++]);
  const text = () => { let s = ''; for (let w = wert(); w !== 0; w = wert()) s += String.fromCodePoint(w); return s; };
  const inhalt = []; let titel = '', ziel = inhalt, abschnitt = null, zustandNeu = 0;
  while (pos < werte.length) {
    const c = wert();
    if (c === 1) titel = text();
    else if (c === 2) wert();
    else if (c === 12) ziel.push(['nav']);
    else if (c === 3) { abschnitt = []; inhalt.push(['abschnitt', text(), abschnitt]); ziel = abschnitt; }
    else if (c === 11) { abschnitt = null; ziel = inhalt; }
    else if (c === 4) ziel.push(['absatz', text()]);
    else if (c === 5) { const p = []; for (let k = wert(); k !== 7; k = wert()) p.push(text()); ziel.push(['liste', p]); }
    else if (c === 8) { const t = text(); ziel.push(['link', t, text()]); }
    else if (c === 9) { const n = text(); const t = wert(); ziel.push(['feld', n, FELDTYPEN[t], text()]); }
    else if (c === 10) { const t = text(); ziel.push(['knopf', t, wert()]); }
    else if (c === 13) zustandNeu = wert();
    else throw new Error('Code ' + c);
  }
  const abschnitte = []; inhalt.forEach((k, i) => { if (k[0] === 'abschnitt' && k[1]) abschnitte.push([i, k[1]]); });
  const knoten = (k) => {
    if (k[0] === 'absatz') return el('p', k[1]);
    if (k[0] === 'liste') { const u = el('ul'); k[1].forEach((p) => u.append(el('li', p))); return u; }
    if (k[0] === 'link') { const p = el('p'); const a = el('a', k[1]); if (ADRESSE.test(k[2])) a.setAttribute('href', k[2]); p.append(a); return p; }
    if (k[0] === 'feld') { const l = el('label', k[3]); const i = el('input'); i.setAttribute('name', k[1]); i.setAttribute('type', k[2]); l.append(i); return l; }
    if (k[0] === 'knopf') { const b = el('button', k[1]); b.setAttribute('type', 'button'); b.setAttribute('data-aktion', String(k[2])); b.addEventListener('click', () => ausfuehren(k[2])); return b; }
    const n = el('nav'); abschnitte.forEach(([i, h]) => { const a = el('a', h); a.setAttribute('href', '#abschnitt-' + i); n.append(a); }); return n;
  };
  const kopf = el('header'); kopf.append(el('h1', titel)); haupt.replaceChildren(kopf);
  inhalt.forEach((k, i) => {
    if (k[0] !== 'abschnitt') { haupt.append(knoten(k)); return; }
    const s = el('section'); s.setAttribute('id', 'abschnitt-' + i); if (k[1]) s.append(el('h2', k[1]));
    k[2].forEach((x) => s.append(knoten(x))); haupt.append(s);
  });
  document.title = titel;
  return zustandNeu;
}
"""


def html_js(werte: list[int], programm_js: str) -> str:
    """Ziel `seite_js`: die Seite führt das Programm (`programm_js`, aus `compile_bitcode_to_javascript(export=False)`)
    im Browser aus und baut `main#seite` aus seinem Strom; ein Knopf ruft es mit seiner Aktionsnummer als Eingabe auf.
    `werte` ist der Strom der VM ohne Eingaben: er legt Titel und Stil der Hülle fest und ist zugleich die Prüfung beim Bau."""
    seite = lesen(werte)
    skript = (f"<script>{programm_js}\n{RENDERER_JS}\n"
              "const haupt = document.getElementById('seite');\n"
              "let zustand = 0;\n"
              "function ausfuehren(aktion) {\n"
              "  const res = kaizenProgram([BigInt(aktion || 0), BigInt(zustand)]);\n"
              "  zustand = strukturBauen(res.output, haupt, ausfuehren);\n}\n"
              "ausfuehren(0);\n</script>")
    return _rahmen(seite["titel"], seite["stil"], "", skript)


def _text(s: str) -> list[int]:
    return [ord(z) for z in s] + [0]


def schreiben(seite: dict[str, Any]) -> list[int]:
    """Eine Seite (wie `lesen` sie liefert) als Strom -- die Umkehrung von `lesen`."""
    werte = [*KOPF, TITEL, *_text(seite["titel"])]
    if seite.get("stil", "hell") != "hell":
        werte += [STIL, {v: k for k, v in STILE.items()}[seite["stil"]]]

    def knoten(k: tuple) -> list[int]:
        if k[0] == "absatz":
            return [ABSATZ, *_text(k[1])]
        if k[0] == "liste":
            return [LISTE, *(x for p in k[1] for x in (PUNKT, *_text(p))), LISTE_ENDE]
        if k[0] == "link":
            return [LINK, *_text(k[1]), *_text(k[2])]
        if k[0] == "feld":
            return [FELD, *_text(k[1]), {v: n for n, v in FELDTYPEN.items()}[k[2]], *_text(k[3])]
        if k[0] == "knopf":
            return [KNOPF, *_text(k[1]), k[2]]
        if k[0] == "nav":
            return [NAV]
        raise StrukturFehler(f"Knoten {k[0]}")

    for k in seite["inhalt"]:
        if k[0] == "abschnitt":
            werte += [ABSCHNITT, *_text(k[1]), *(x for kind in k[2] for x in knoten(kind)), ABSCHNITT_ENDE]
        else:
            werte += knoten(k)
    if seite.get("zustand") is not None:
        werte += [ZUSTAND, int(seite["zustand"])]
    lesen(werte)
    return werte


def entwerfen(titel: str, text: str, *, stil: str = "hell") -> dict[str, Any]:
    """Der Entwurf des Kerns: aus Titel und Text die Seitenstruktur -- Absätze (getrennt durch eine Leerzeile) werden
    Abschnitte, die erste Zeile eines mehrzeiligen Absatzes ihre Überschrift, Zeilen mit '- ' davor eine Liste; bei zwei oder
    mehr Abschnitten mit Überschrift kommt eine Navigation dazu. Der Kern erfindet keinen Text: jede Zeile kommt aus `text`."""
    titel = str(titel or "").strip()
    if not titel:
        raise StrukturFehler("Titel fehlt")
    if stil not in STILE.values():
        raise StrukturFehler(f"Stil {stil!r} unbekannt")
    absaetze = [a for a in re.split(r"\n\s*\n", str(text or "").replace("\r\n", "\n").strip()) if a.strip()]
    if not absaetze:
        raise StrukturFehler("Text fehlt")
    inhalt: list[Any] = []
    for absatz in absaetze:
        zeilen = [z.strip() for z in absatz.split("\n") if z.strip()]
        kopf = zeilen[0] if len(zeilen) > 1 and not zeilen[0].startswith("- ") else ""
        kinder: list[Any] = []
        for z in zeilen[1:] if kopf else zeilen:
            if z.startswith("- "):
                if kinder and kinder[-1][0] == "liste":
                    kinder[-1][1].append(z[2:].strip())
                else:
                    kinder.append(("liste", [z[2:].strip()]))
            elif kinder and kinder[-1][0] == "absatz" and not kopf:
                kinder.append(("absatz", z))
            elif kinder and kinder[-1][0] == "absatz":
                kinder[-1] = ("absatz", f"{kinder[-1][1]} {z}")
            else:
                kinder.append(("absatz", z))
        inhalt.append(("abschnitt", kopf, kinder))
    if sum(1 for k in inhalt if k[1]) >= 2:
        inhalt.insert(0, ("nav",))
    seite = {"titel": titel, "stil": stil, "inhalt": inhalt}
    return {"seite": seite, "werte": schreiben(seite)}


def _konst(n: int) -> list[str]:
    from .entwurf import konst

    return konst(n)


def entwerfen_reiter(titel: str, text: str, *, stil: str = "hell") -> dict[str, Any]:
    """Web-Oberfläche als Hauptfall (01.11.2026 17:1x, C794): die Abschnitte aus Titel und Text (wie `entwerfen`) werden
    Reiter -- je Abschnitt ein Knopf, ein Klick zeigt seinen Abschnitt. Das KIZ-Programm verzweigt selbst nach der Aktion
    (IN, SUB, JZ) und gibt je Reiter seinen Strom mit ZUSTAND aus; kein neuer Befehl. Ergebnis: {instructions (mit Marken),
    fälle (je Reiter Aktion und Zustand 0 und der erwartete Strom), seiten}."""
    basis = entwerfen(titel, text, stil=stil)["seite"]
    abschnitte = [k for k in basis["inhalt"] if k[0] == "abschnitt"]
    if len(abschnitte) < 2 or not all(k[1] for k in abschnitte):
        raise StrukturFehler("Reiter brauchen mindestens zwei Abschnitte mit Überschrift")
    if len(abschnitte) > 9:
        raise StrukturFehler("höchstens neun Reiter")
    knoepfe = [("knopf", k[1], i + 1) for i, k in enumerate(abschnitte)]
    seiten, stroeme = [], []
    for i, k in enumerate(abschnitte):
        seite = {"titel": basis["titel"], "stil": basis["stil"], "zustand": i + 1,
                 "inhalt": [("abschnitt", "", knoepfe), k]}
        seiten.append(seite)
        stroeme.append(schreiben(seite))
    code = ["IN", "STORE:0", "IN", "STORE:1"]
    for i in range(len(abschnitte)):
        code += ["LOAD:0", *_konst(i + 1), "SUB", f"JZ:@reiter{i + 1}"]
    code.append("JMP:@reiter1")
    for i, strom in enumerate(stroeme):
        code += [f"reiter{i + 1}:", *(x for w in strom for x in (*_konst(w), "OUT")), "HALT"]
    faelle = [{"inputs": [0, 0], "expected": stroeme[0]}]
    faelle += [{"inputs": [i + 1, 0], "expected": s} for i, s in enumerate(stroeme)]
    return {"instructions": code, "faelle": faelle, "seiten": seiten}


__all__ = ["FELDTYPEN", "HOECHSTENS_WERTE", "KENNZEICHNUNG", "KOPF", "RENDERER_JS", "START", "STILE", "StrukturFehler", "entwerfen", "entwerfen_reiter",
           "html", "html_js", "inhalt_html", "lesen", "schreiben"]
