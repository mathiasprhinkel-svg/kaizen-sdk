# SPDX-License-Identifier: Apache-2.0
"""Lesbarer Zielerzeuger: idiomatischer Quelltext in mehreren Sprachen aus dem geprüften KIZ-Bitcode (C780).

Owner 20.11.2026 09:1x auf 'lesbaren Zielerzeuger bauen lassen? strukturiertes JavaScript bzw. Python mit Funktionen und
Schleifen statt switch je Befehl': '1 ja'; Maßstab: 'Der erzeugte Code sollte zb genauso aussehen wie wenn du mir den Code
erzeugst', 'Kurz gut lesbar, kommentiert, sinnvolle variablennamen' und 'nicht nur javascript ziel, sondern alle bekannten
programmiersprachen, ggf lernen'.

Der 1:1-Erzeuger (`bitcode.compile_bitcode_to_python`, `targets.compile_bitcode_to_javascript`) bildet jeden KIZ-Befehl auf
einen Fall eines Programmzähler-Verteilers ab: prüfbar, aber Quicksort wird so 1470 Zeilen JavaScript. Dieser Erzeuger arbeitet
in drei Stufen:

1. **Erkennen aus dem Bitcode** (`erkennen`). Der Bitcode wird Befehl für Befehl mit den Bausteinen des Kerns verglichen, aus
   denen der Entwurf ihn gebaut hat (`entwurf_liste.FORMEN` und die Formen mit Faktor k). Ein Treffer sagt, was das Programm
   tut; kein Treffer (Modellvorschlag, andere Schablone, ein einziger geänderter Befehl) heißt: keine lesbare Fassung, es bleibt
   beim 1:1-Ziel -- nie geraten.
2. **Zwischenform** (`zwischenform`). Je Kernform eine sprachneutrale, strukturierte Form: Funktionen mit benannten,
   typisierten Parametern, Schleifen, Bedingungen, Tausch, Sammeloperationen (Summe, Größte, Filtern, Abbilden …) und
   Kommentare zum Warum. Sie ist die eine Quelle aller Sprachen.
3. **Ausgeber je Sprache** (`AUSGEBER`). Ein kleiner Ausgeber mit den Stilregeln der Sprache schreibt die Zwischenform so, wie
   ein Entwickler es täte (Python mit Typhinweisen und Doctest, JavaScript/TypeScript mit `export function` und Tausch per
   Destrukturierung, C mit Zeiger und Länge, C++ mit `std::vector` und Algorithmen, Rust mit Iteratoren, Go mit `slices`, Java
   mit Streams, C# mit LINQ), dazu die KIZ-Schnittstelle (Länge vorn, Grenze, -1 bei ungültiger Länge) und die Herkunft
   (KIZ-SHA-256, Job) als Kopfkommentar. Eine neue Sprache ist ein neuer Ausgeber, keine neue Analyse.

Gleichwertigkeit wird gemessen, nicht angenommen: `rundreise` übersetzt bzw. startet den Code mit dem echten Werkzeug der
Sprache und vergleicht jede Ausgabe mit der VM (Testfälle plus `pruefeingaben`); fehlt das Werkzeug, heißt es UNVERIFIED.
Abweichungen zur VM stehen je Sprache in `ABWEICHUNG` (keine Schrittgrenze; Zahlenmodell der Sprache). Keine neuen
KIZ-Befehle; der Erzeuger liest nur.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bitcode import unpack_bitcode

# ====================================================================== Erkennen
#: höchstens so viele k je Faktorform (wie `entwurf_folge.zweck_konstanten`: 2 bis 1000)
_K_BEREICH = range(2, 1001)


@dataclass(frozen=True)
class Hebung:
    """Was der Bitcode tut: Name der Kernform, Faktor k (nur Faktorformen), Längengrenze."""

    form: str
    k: int | None
    grenze: int


@functools.lru_cache(maxsize=1)
def _tabelle() -> dict[tuple[str, ...], Hebung]:
    """Befehlsfolge -> Hebung für alle Listenformen des Kerns (einmal gebaut; gemessen rund 0,05 s für 4000 Faktorformen)."""
    from . import entwurf_liste as el
    from .isa_v5 import assemble_v5

    def grenze(form: Any) -> int:
        return el.MAX_N if "feld" in form.bausteine else el.MAX_STROM

    tabelle: dict[tuple[str, ...], Hebung] = {}
    for form in el.FORMEN:
        tabelle[tuple(assemble_v5(form.code()))] = Hebung(form.name, None, grenze(form))
    for k in _K_BEREICH:
        for form in el._formen_mit_faktor(str(k)):
            tabelle.setdefault(tuple(assemble_v5(form.code())), Hebung(form.name.rsplit("_", 1)[0], k, grenze(form)))
    return tabelle


def erkennen(bitcode: bytes) -> Hebung | None:
    """Die Kernform, deren Befehlsfolge der Bitcode genau trägt -- sonst None (dann keine lesbare Fassung)."""
    try:
        befehle = tuple(unpack_bitcode(bitcode))
    except Exception:  # noqa: BLE001 -- unlesbarer Bitcode hat keine lesbare Fassung
        return None
    return _tabelle().get(befehle)


# ====================================================================== Zwischenform
@dataclass(frozen=True)
class V:
    """Variable."""
    name: str


@dataclass(frozen=True)
class N:
    """Ganzzahl."""
    wert: int


@dataclass(frozen=True)
class B:
    """Zweistellige Operation: + - * % < > <= >= == != sowie '//' (Division, beide Seiten nie negativ) und 'tdiv'
    (Division zur Null gerundet wie die VM; der Teiler ist hier immer positiv)."""
    op: str
    a: Any
    b: Any


@dataclass(frozen=True)
class Idx:
    feld: str
    index: Any


@dataclass(frozen=True)
class Len:
    feld: str


@dataclass(frozen=True)
class Agg:
    """Sammeloperation über eine Liste: sum, max, min, reverse, map (ausdruck über `value`), filter und count_if (Bedingung
    über `value`)."""
    art: str
    feld: str
    ausdruck: Any = None


@dataclass(frozen=True)
class Ret:
    wert: Any = None


@dataclass(frozen=True)
class If:
    bed: Any
    dann: tuple
    kommentar: str | None = None


@dataclass(frozen=True)
class Let:
    name: str
    wert: Any
    veraenderlich: bool = False
    art: str = "zahl"          # zahl | index | liste
    kommentar: str | None = None


@dataclass(frozen=True)
class Inc:
    name: str


@dataclass(frozen=True)
class Swap:
    feld: str
    i: Any
    j: Any


@dataclass(frozen=True)
class For:
    var: str
    von: Any
    bis: Any                   # ausschließlich
    rumpf: tuple


@dataclass(frozen=True)
class Call:
    fn: str
    args: tuple


@dataclass(frozen=True)
class Note:
    text: str


@dataclass(frozen=True)
class Fn:
    """Funktion. params: (Name, Art) mit Art liste | liste_mut | zahl | index; ergebnis: liste | zahl | nichts."""
    name: str
    params: tuple
    ergebnis: str
    doc: str
    rumpf: tuple
    oeffentlich: bool = True


@dataclass(frozen=True)
class Programm:
    """Die Zwischenform eines Programms: Funktionen, die öffentliche Hauptfunktion, wie sie ihr Ergebnis liefert (an_ort:
    sortiert die Liste an Ort und Stelle; liste; zahl), die Längengrenze der KIZ-Schnittstelle und der Titel. `faltbar`:
    die Hauptfunktion ruft nur eine Hilfsfunktion über den ganzen Bereich (Sprachen mit Vorgabeparametern falten beide)."""
    titel: str
    fns: tuple
    haupt: str
    liefert: str
    grenze: int
    faltbar: tuple | None = None   # (Hilfsfunktion, Parameter unten, Parameter oben)


_LEER = If(B("==", Len("numbers"), N(0)), (Ret(N(-1)),), "leere Liste: Vertrag des KIZ-Programms")


def _sortieren(absteigend: bool, grenze: int, titel: str) -> Programm:
    vergleich, wort, rel = (">", "absteigend", "größer") if absteigend else ("<", "aufsteigend", "kleiner")
    haupt = "quicksort_descending" if absteigend else "quicksort"
    hilfe = Fn("sort_range", (("numbers", "liste_mut"), ("low", "index"), ("high", "index")), "nichts",
               "Sortiert numbers[low:high] (high ausschließlich).", (
                   If(B("<", B("-", V("high"), V("low")), N(2)), (Ret(),), "weniger als zwei Zahlen: schon sortiert"),
                   Note("mittleres Element als Pivot ans Ende: schon sortierte Eingaben bleiben schnell"),
                   Let("middle", B("+", V("low"), B("//", B("-", V("high"), V("low")), N(2))), art="index"),
                   Let("last", B("-", V("high"), N(1)), art="index"),
                   Swap("numbers", V("middle"), V("last")),
                   Let("pivot", Idx("numbers", V("last"))),
                   Let("i", V("low"), True, "index", f"links von i steht alles, was {rel} als der Pivot ist"),
                   For("j", V("low"), V("last"), (
                       If(B(vergleich, Idx("numbers", V("j")), V("pivot")), (Swap("numbers", V("i"), V("j")), Inc("i"))),)),
                   Swap("numbers", V("i"), V("last")),
                   Call("sort_range", (V("numbers"), V("low"), V("i"))),
                   Call("sort_range", (V("numbers"), B("+", V("i"), N(1)), V("high"))),
               ), oeffentlich=False)
    oben = Fn(haupt, (("numbers", "liste_mut"),), "nichts",
              f"Sortiert die Zahlen {wort} an Ort und Stelle (Quicksort, Lomuto, Pivot aus der Mitte).",
              (Call("sort_range", (V("numbers"), N(0), Len("numbers"))),))
    return Programm(titel, (hilfe, oben), haupt, "an_ort", grenze, ("sort_range", "low", "high"))


def _rest(gerade: bool) -> Any:
    return B("==" if gerade else "!=", B("%", V("value"), N(2)), N(0))


def zwischenform(h: Hebung) -> Programm:
    """Die sprachneutrale Zwischenform der erkannten Kernform."""
    f, k, g = h.form, h.k, h.grenze
    titel = _titel(h)

    def eine(name: str, doc: str, rumpf: tuple, ergebnis: str) -> Programm:
        return Programm(titel, (Fn(name, (("numbers", "liste"),), ergebnis, doc, rumpf),), name,
                        "liste" if ergebnis == "liste" else "zahl", g)

    if f in ("sortieren_auf", "sortieren_ab"):
        return _sortieren(f == "sortieren_ab", g, titel)
    if f == "umkehren":
        return eine("reverse_numbers", "Gibt die Zahlen in umgekehrter Reihenfolge zurück.",
                    (Ret(Agg("reverse", "numbers")),), "liste")
    if f == "summe":
        return eine("total", "Summe aller Zahlen.", (Ret(Agg("sum", "numbers")),), "zahl")
    if f == "anzahl":
        return eine("count_numbers", "Anzahl der Zahlen.", (Ret(Len("numbers")),), "zahl")
    if f in ("maximum", "minimum"):
        groesste = f == "maximum"
        return eine("largest" if groesste else "smallest",
                    f"Die {'größte' if groesste else 'kleinste'} Zahl; -1 für eine leere Liste.",
                    (_LEER, Ret(Agg("max" if groesste else "min", "numbers"))), "zahl")
    if f == "spannweite":
        return eine("value_range", "Spannweite: größte minus kleinste Zahl; -1 für eine leere Liste.",
                    (_LEER, Let("largest", Agg("max", "numbers")), Let("smallest", Agg("min", "numbers")),
                     Ret(B("-", V("largest"), V("smallest")))), "zahl")
    if f == "mittelwert":
        return eine("mean", "Mittelwert, ganzzahlig und zur Null gerundet; -1 für eine leere Liste.",
                    (_LEER, Let("total", Agg("sum", "numbers")),
                     Ret(B("tdiv", V("total"), Len("numbers")))), "zahl")
    if f in ("anzahl_gerade", "anzahl_ungerade"):
        gerade = f == "anzahl_gerade"
        return eine("count_even" if gerade else "count_odd", f"Anzahl der {'geraden' if gerade else 'ungeraden'} Zahlen.",
                    (Ret(Agg("count_if", "numbers", _rest(gerade))),), "zahl")
    if f.startswith("filter_"):
        art = f.split("_", 1)[1]
        bed = {"gerade": _rest(True), "ungerade": _rest(False), "positiv": B(">", V("value"), N(0)),
               "negativ": B("<", V("value"), N(0))}[art]
        wort = {"gerade": "geraden", "ungerade": "ungeraden", "positiv": "positiven", "negativ": "negativen"}[art]
        name = {"gerade": "even", "ungerade": "odd", "positiv": "positive", "negativ": "negative"}[art]
        return eine(f"{name}_numbers", f"Nur die {wort} Zahlen, in ihrer Reihenfolge.",
                    (Ret(Agg("filter", "numbers", bed)),), "liste")
    elementweise = {"plus_eins": ("add_one", "Jede Zahl um eins erhöht.", B("+", V("value"), N(1))),
                    "minus_eins": ("subtract_one", "Jede Zahl um eins verringert.", B("-", V("value"), N(1))),
                    "verdoppeln_liste": ("double_numbers", "Jede Zahl verdoppelt.", B("*", V("value"), N(2)))}
    if k is not None:
        elementweise.update({
            "multiplizieren_mit": (f"multiply_by_{k}", f"Jede Zahl mit {k} multipliziert.", B("*", V("value"), N(k))),
            "plus": (f"add_{k}", f"Jede Zahl um {k} erhöht.", B("+", V("value"), N(k))),
            "minus": (f"subtract_{k}", f"Jede Zahl um {k} verringert.", B("-", V("value"), N(k))),
            "teilen_durch": (f"divide_by_{k}", f"Jede Zahl durch {k} geteilt, zur Null gerundet.",
                             B("tdiv", V("value"), N(k)))})
    if f in elementweise:
        name, doc, ausdruck = elementweise[f]
        return eine(name, doc, (Ret(Agg("map", "numbers", ausdruck)),), "liste")
    raise ValueError(f"keine Zwischenform für die Form {f}")


def _titel(h: Hebung) -> str:
    from . import entwurf_liste as el

    if h.k is None:
        return next(f.text for f in el.FORMEN if f.name == h.form)
    return next(f.text for f in el._formen_mit_faktor(str(h.k)) if f.name == f"{h.form}_{h.k}")


def _benutzt(knoten: Any, typ: type) -> bool:
    """Kommt ein Knoten dieser Art irgendwo in der Zwischenform vor?"""
    if isinstance(knoten, typ):
        return True
    if isinstance(knoten, (tuple, list)):
        return any(_benutzt(x, typ) for x in knoten)
    if hasattr(knoten, "__dataclass_fields__"):
        return any(_benutzt(getattr(knoten, n), typ) for n in knoten.__dataclass_fields__)
    return False


def _aggs(knoten: Any) -> set[str]:
    if isinstance(knoten, Agg):
        return {knoten.art}
    if isinstance(knoten, (tuple, list)):
        return set().union(*(_aggs(x) for x in knoten)) if knoten else set()
    if hasattr(knoten, "__dataclass_fields__"):
        return set().union(*(_aggs(getattr(knoten, n)) for n in knoten.__dataclass_fields__))
    return set()


# ====================================================================== Ausgeber
_RANG = {"*": 5, "//": 5, "tdiv": 5, "%": 5, "+": 4, "-": 4, "<": 3, ">": 3, "<=": 3, ">=": 3, "==": 2, "!=": 2}


@dataclass
class Ausgeber:
    """Grundform eines Ausgebers für Sprachen mit C-artiger Syntax; Unterklassen setzen Namen, Typen und Sammeloperationen."""

    sprache: str = ""
    endung: str = ""
    kommentar: str = "//"
    einzug: str = "    "
    falten: bool = False
    gleich: str = "=="
    ungleich: str = "!="
    _zeilen: list = field(default_factory=list)

    # -- Namen -----------------------------------------------------------
    def fn_name(self, name: str) -> str:
        return name

    def var(self, name: str) -> str:
        return name

    @staticmethod
    def camel(name: str, gross: bool = False) -> str:
        teile = name.split("_")
        aus = teile[0] + "".join(t[:1].upper() + t[1:] for t in teile[1:])
        return aus[:1].upper() + aus[1:] if gross else aus

    # -- Ausdrücke -------------------------------------------------------
    def ausdruck(self, e: Any, rang: int = 0) -> str:
        if isinstance(e, _Roh):
            return e.text
        if isinstance(e, V):
            return self.var(e.name)
        if isinstance(e, N):
            return self.zahl(e.wert)
        if isinstance(e, Idx):
            return f"{self.var(e.feld)}[{self.ausdruck(e.index)}]"
        if isinstance(e, Len):
            return self.laenge(e.feld)
        if isinstance(e, B):
            return self.binaer(e, rang)
        raise ValueError(f"Ausdruck {e!r} ohne Darstellung in {self.sprache}")

    def zahl(self, wert: int) -> str:
        return str(wert)

    def leer(self, feld: str) -> str:
        """Bedingung 'Liste leer' in der Form der Sprache."""
        return f"{self.laenge(feld)} == 0"

    def binaer(self, e: B, rang: int) -> str:
        if e.op == "==" and isinstance(e.a, Len) and e.b == N(0):
            return self.leer(e.a.feld)
        r = _RANG[e.op]
        if e.op == "tdiv":
            text = self.tdiv(e)
        elif e.op == "//":
            text = self.halbieren(e)
        else:
            op = {"==": self.gleich, "!=": self.ungleich}.get(e.op, e.op)
            text = f"{self.ausdruck(e.a, r)} {op} {self.ausdruck(e.b, r + 1)}"
        return f"({text})" if r < rang else text

    def tdiv(self, e: B) -> str:
        return f"{self.ausdruck(e.a, 5)} / {self.ausdruck(e.b, 6)}"

    def halbieren(self, e: B) -> str:
        return f"{self.ausdruck(e.a, 5)} / {self.ausdruck(e.b, 6)}"

    def laenge(self, feld: str) -> str:
        return f"{self.var(feld)}.length"

    # -- Anweisungen -----------------------------------------------------
    def schreib(self, tiefe: int, text: str) -> None:
        self._zeilen.append(self.einzug * tiefe + text if text else "")

    def notiz(self, text: str | None) -> str:
        return f"  {self.kommentar} {text}" if text else ""

    def anweisungen(self, rumpf: tuple, tiefe: int, fn: Fn) -> None:
        for s in rumpf:
            self.anweisung(s, tiefe, fn)

    def anweisung(self, s: Any, tiefe: int, fn: Fn) -> None:
        if isinstance(s, Note):
            self.schreib(tiefe, f"{self.kommentar} {s.text}")
        elif isinstance(s, Ret):
            self.rueckgabe(s, tiefe, fn)
        elif isinstance(s, If):
            if s.kommentar:
                self.schreib(tiefe, f"{self.kommentar} {s.kommentar}")
            self.wenn(s, tiefe, fn)
        elif isinstance(s, Let):
            if isinstance(s.wert, Agg):
                self.sammeln(s.name, s.wert, tiefe, fn)
            else:
                self.lege(s, tiefe)
        elif isinstance(s, Inc):
            self.schreib(tiefe, f"{self.var(s.name)}++;")
        elif isinstance(s, Swap):
            self.tausch(s, tiefe)
        elif isinstance(s, For):
            self.schleife(s, tiefe, fn)
        elif isinstance(s, Call):
            self.schreib(tiefe, f"{self.fn_name(s.fn)}({', '.join(self.argument(a) for a in s.args)});")
        else:
            raise TypeError(f"Anweisung {s!r} ohne Darstellung in {self.sprache}")

    def argument(self, a: Any) -> str:
        return self.ausdruck(a)

    def wenn(self, s: If, tiefe: int, fn: Fn) -> None:
        if len(s.dann) == 1 and isinstance(s.dann[0], Ret):
            self.schreib(tiefe, f"if ({self.ausdruck(s.bed)}) {self.ret_text(s.dann[0], fn)}")
            return
        self.schreib(tiefe, f"if ({self.ausdruck(s.bed)}) {{")
        self.anweisungen(s.dann, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def ret_text(self, s: Ret, fn: Fn) -> str:
        return "return;" if s.wert is None else f"return {self.ausdruck(s.wert)};"

    def rueckgabe(self, s: Ret, tiefe: int, fn: Fn) -> None:
        if isinstance(s.wert, Agg):
            self.sammeln(None, s.wert, tiefe, fn)
        else:
            self.schreib(tiefe, self.ret_text(s, fn))

    def lege(self, s: Let, tiefe: int) -> None:
        raise NotImplementedError

    def tausch(self, s: Swap, tiefe: int) -> None:
        raise NotImplementedError

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        raise NotImplementedError

    def sammeln(self, name: str | None, a: Agg, tiefe: int, fn: Fn) -> None:
        """Sammeloperation als Ausdruck (`sammel_ausdruck`) -- Sprachen ohne passenden Ausdruck überschreiben das."""
        text = self.sammel_ausdruck(a)
        if name is None:
            self.schreib(tiefe, f"return {text};")
        else:
            self.lege(Let(name, _Roh(text)), tiefe)

    def sammel_ausdruck(self, a: Agg) -> str:
        raise NotImplementedError

    # -- Datei -----------------------------------------------------------
    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **optionen: Any) -> str:
        raise NotImplementedError


@dataclass(frozen=True)
class _Roh:
    """Schon geschriebener Ausdruck (aus einer Sammeloperation)."""
    text: str


def _liste_text(werte: list[int], auf: str = "[", zu: str = "]") -> str:
    return auf + ", ".join(map(str, werte)) + zu


# ---------------------------------------------------------------------- Python
@dataclass
class PythonAusgeber(Ausgeber):
    sprache: str = "Python 3"
    endung: str = ".py"
    kommentar: str = "#"
    falten: bool = True

    def laenge(self, feld: str) -> str:
        return f"len({feld})"

    def leer(self, feld: str) -> str:
        return f"not {feld}"

    def tdiv(self, e: B) -> str:
        a, b = self.ausdruck(e.a, 6), self.ausdruck(e.b, 6)
        # Pythons // rundet nach unten; die VM rundet zur Null (der Teiler ist hier positiv)
        return f"{a} // {b} if {a} >= 0 else -(-{a} // {b})"

    def halbieren(self, e: B) -> str:
        return f"{self.ausdruck(e.a, 5)} // {self.ausdruck(e.b, 6)}"

    def wenn(self, s: If, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"if {self.ausdruck(s.bed)}:")
        self.anweisungen(s.dann, tiefe + 1, fn)

    def ret_text(self, s: Ret, fn: Fn) -> str:
        if s.wert is None:
            return f"return {fn.params[0][0]}" if self.falten and fn.name == "sort_range" else "return"
        return f"return {self.ausdruck(s.wert)}"

    def lege(self, s: Let, tiefe: int) -> None:
        self.schreib(tiefe, f"{s.name} = {self.ausdruck(s.wert)}{self.notiz(s.kommentar)}")

    def anweisung(self, s: Any, tiefe: int, fn: Fn) -> None:
        if isinstance(s, Inc):
            self.schreib(tiefe, f"{s.name} += 1")
        elif isinstance(s, Call):
            self.schreib(tiefe, f"{self.fn_name(s.fn)}({', '.join(self.ausdruck(a) for a in s.args)})")
        else:
            super().anweisung(s, tiefe, fn)

    def tausch(self, s: Swap, tiefe: int) -> None:
        a, i, j = s.feld, self.ausdruck(s.i), self.ausdruck(s.j)
        self.schreib(tiefe, f"{a}[{i}], {a}[{j}] = {a}[{j}], {a}[{i}]")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for {s.var} in range({self.ausdruck(s.von)}, {self.ausdruck(s.bis)}):")
        self.anweisungen(s.rumpf, tiefe + 1, fn)

    def sammel_ausdruck(self, a: Agg) -> str:
        x = a.feld
        e = self.ausdruck(a.ausdruck) if a.ausdruck is not None else ""
        return {"sum": f"sum({x})", "max": f"max({x})", "min": f"min({x})", "reverse": f"{x}[::-1]",
                "map": f"[{e} for value in {x}]", "filter": f"[value for value in {x} if {e}]",
                "count_if": f"sum(1 for value in {x} if {e})"}[a.art]

    def typ(self, art: str) -> str:
        return {"liste": "list[int]", "liste_mut": "list[int]", "zahl": "int", "index": "int"}[art]

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, *, skript: bool = False,
              **_: Any) -> str:
        z: list[str] = [*kopf, "", ""]
        self._zeilen = z
        haupt = next(f for f in p.fns if f.name == p.haupt)
        if p.faltbar:
            hilfe = next(f for f in p.fns if f.name == p.faltbar[0])
            self.fn_name = lambda name, h=hilfe.name: p.haupt if name == h else name  # type: ignore[method-assign]
            z.append(f"def {p.haupt}(numbers: list[int], low: int = 0, high: int | None = None) -> list[int]:")
            self._doc(haupt, beispiel, p)
            self.schreib(1, "if high is None:")
            self.schreib(2, "high = len(numbers)")
            self.anweisungen(hilfe.rumpf, 1, hilfe)
            self.schreib(1, "return numbers")
        else:
            params = ", ".join(f"{n}: {self.typ(a)}" for n, a in haupt.params)
            z.append(f"def {haupt.name}({params}) -> {self.typ(haupt.ergebnis)}:")
            self._doc(haupt, beispiel, p)
            self.anweisungen(haupt.rumpf, 1, haupt)
        aufruf = f"{p.haupt}(numbers[:n])"
        z += ["", "", "def kaizen_program(inputs: list[int]) -> dict[str, list[int]]:",
              f'    """KIZ-Schnittstelle: Eingabe n, x1 … xn; ist n nicht 0 bis {p.grenze}, lautet die Ausgabe [-1]."""',
              "    n, numbers = inputs[0], list(inputs[1:])",
              f"    if not 0 <= n <= {p.grenze}:",
              '        return {"output": [-1]}',
              "    if len(numbers) < n:",
              '        raise ValueError(f"{n} Zahlen angekündigt, nur {len(numbers)} erhalten")',
              f'    return {{"output": [{aufruf}]}}' if p.liefert == "zahl" else f'    return {{"output": {aufruf}}}']
        if skript:
            z += ["", "", 'if __name__ == "__main__":', "    import sys", "",
                  "    # Aufruf: python datei.py n x1 … xn -- eine Zahl je Zeile",
                  '    print("\\n".join(map(str, kaizen_program([int(a) for a in sys.argv[1:]])["output"])))']
        return "\n".join(z) + "\n"

    def _doc(self, fn: Fn, beispiel: tuple[list[int], Any] | None, p: Programm) -> None:
        if not beispiel:
            self.schreib(1, f'"""{fn.doc}"""')
            return
        rein, aus = beispiel
        self.schreib(1, f'"""{fn.doc}')
        self.schreib(0, "")
        self.schreib(1, f">>> {p.haupt}({rein!r})")
        self.schreib(1, repr(aus))
        self.schreib(1, '"""')


# ---------------------------------------------------------------------- JavaScript / TypeScript
@dataclass
class JsAusgeber(Ausgeber):
    sprache: str = "ECMAScript (ES2020+)"
    endung: str = ".js"
    einzug: str = "  "
    falten: bool = True
    gleich: str = "==="
    ungleich: str = "!=="
    typen: bool = False

    def fn_name(self, name: str) -> str:
        return self.camel(name)

    def var(self, name: str) -> str:
        return self.camel(name)

    def leer(self, feld: str) -> str:
        return f"{feld}.length === 0"

    def tdiv(self, e: B) -> str:
        return f"Math.trunc({self.ausdruck(e.a, 5)} / {self.ausdruck(e.b, 6)})"

    def halbieren(self, e: B) -> str:
        return f"Math.floor({self.ausdruck(e.a, 5)} / {self.ausdruck(e.b, 6)})"

    def ret_text(self, s: Ret, fn: Fn) -> str:
        if s.wert is None:
            return "return numbers;" if self.falten and fn.name == "sort_range" else "return;"
        return f"return {self.ausdruck(s.wert)};"

    def lege(self, s: Let, tiefe: int) -> None:
        self.schreib(tiefe, f"{'let' if s.veraenderlich else 'const'} {self.var(s.name)} = {self.ausdruck(s.wert)};"
                            f"{self.notiz(s.kommentar).replace('  //', ' //')}")

    def tausch(self, s: Swap, tiefe: int) -> None:
        a, i, j = s.feld, self.ausdruck(s.i), self.ausdruck(s.j)
        self.schreib(tiefe, f"[{a}[{i}], {a}[{j}]] = [{a}[{j}], {a}[{i}]];")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        v = self.var(s.var)
        self.schreib(tiefe, f"for (let {v} = {self.ausdruck(s.von)}; {v} < {self.ausdruck(s.bis)}; {v}++) {{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def lam(self, e: Any) -> str:
        return f"({'value: number' if self.typen else 'value'}) => {self.ausdruck(e)}"

    def sammel_ausdruck(self, a: Agg) -> str:
        x = a.feld
        return {"sum": f"{x}.reduce((sum, value) => sum + value, 0)",
                "max": f"{x}.reduce((a, b) => Math.max(a, b))", "min": f"{x}.reduce((a, b) => Math.min(a, b))",
                "reverse": f"[...{x}].reverse()",
                "map": f"{x}.map({self.lam(a.ausdruck) if a.ausdruck is not None else ''})",
                "filter": f"{x}.filter({self.lam(a.ausdruck) if a.ausdruck is not None else ''})",
                "count_if": f"{x}.filter({self.lam(a.ausdruck) if a.ausdruck is not None else ''}).length"}[a.art]

    def t(self, art: str) -> str:
        if not self.typen:
            return ""
        return ": " + {"liste": "number[]", "liste_mut": "number[]", "zahl": "number", "index": "number",
                       "nichts": "void"}[art]

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        z: list[str] = [*kopf, "", "/**"]
        self._zeilen = z
        haupt = next(f for f in p.fns if f.name == p.haupt)
        z.append(f" * {haupt.doc}")
        if beispiel:
            rein, aus = beispiel
            z.append(f" * @example {self.fn_name(p.haupt)}({_liste_text(rein)}) // → "
                     f"{_liste_text(aus) if isinstance(aus, list) else aus}")
        z.append(" */")
        if p.faltbar:
            hilfe = next(f for f in p.fns if f.name == p.faltbar[0])
            self.fn_name = lambda name, h=hilfe.name: self.camel(p.haupt if name == h else name)  # type: ignore[method-assign]
            z.append(f"export function {self.fn_name(p.haupt)}(numbers{self.t('liste')}, low = 0, high = numbers.length)"
                     f"{self.t('liste')} {{")
            self.anweisungen(hilfe.rumpf, 1, hilfe)
            self.schreib(1, "return numbers;")
        else:
            params = ", ".join(f"{self.var(n)}{self.t(a)}" for n, a in haupt.params)
            z.append(f"export function {self.fn_name(haupt.name)}({params}){self.t(haupt.ergebnis)} {{")
            self.anweisungen(haupt.rumpf, 1, haupt)
        z.append("}")
        aufruf = f"{self.fn_name(p.haupt)}(numbers.slice(0, n))"
        eingabe = "inputs: readonly (number | bigint)[]" if self.typen else "inputs"
        z += ["", f"/** KIZ-Schnittstelle: [n, x1 … xn] → {{ output }}; ist n nicht 0 bis {p.grenze}, lautet die Ausgabe [-1]. */",
              f"export function kaizenProgram({eingabe}){': { output: number[] }' if self.typen else ''} {{",
              "  const [n, ...numbers] = inputs.map(Number);",
              "  if (n === undefined) throw new Error('keine Eingabe: zuerst kommt die Anzahl');",
              f"  if (n < 0 || n > {p.grenze}) return {{ output: [-1] }};",
              "  if (numbers.length < n) throw new Error(`${n} Zahlen angekündigt, nur ${numbers.length} erhalten`);",
              f"  return {{ output: [{aufruf}] }};" if p.liefert == "zahl" else f"  return {{ output: {aufruf} }};", "}"]
        return "\n".join(z) + "\n"


@dataclass
class TsAusgeber(JsAusgeber):
    sprache: str = "TypeScript"
    endung: str = ".ts"
    typen: bool = True


# ---------------------------------------------------------------------- C
@dataclass
class CAusgeber(Ausgeber):
    sprache: str = "C99"
    endung: str = ".c"

    def laenge(self, feld: str) -> str:
        return "(int64_t)count"

    def leer(self, feld: str) -> str:
        return "count == 0"

    def lege(self, s: Let, tiefe: int) -> None:
        typ = "size_t" if s.art == "index" else "int64_t"
        self.schreib(tiefe, f"{typ} {s.name} = {self.ausdruck(s.wert)};{self.notiz(s.kommentar)}")

    def argument(self, a: Any) -> str:
        return "count" if isinstance(a, Len) else self.ausdruck(a)

    def tausch(self, s: Swap, tiefe: int) -> None:
        self.schreib(tiefe, f"swap(&{s.feld}[{self.ausdruck(s.i)}], &{s.feld}[{self.ausdruck(s.j)}]);")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for (size_t {s.var} = {self.ausdruck(s.von)}; {s.var} < {self.ausdruck(s.bis)}; {s.var}++) {{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def wert_k(self, e: Any) -> str:
        """Ausdruck über `value`, im Schleifenrumpf mit numbers[k] geschrieben."""
        return self.ausdruck(_ersetzen(e, "value", Idx("numbers", V("k"))))

    def sammeln(self, name: str | None, a: Agg, tiefe: int, fn: Fn) -> None:
        schleife = "for (size_t k = 0; k < count; k++)"
        if a.art in ("map", "filter", "reverse"):
            if a.art == "reverse":
                self.schreib(tiefe, f"{schleife} out[k] = numbers[count - 1 - k];")
                self.schreib(tiefe, "return count;")
            elif a.art == "map":
                self.schreib(tiefe, f"{schleife} out[k] = {self.wert_k(a.ausdruck)};")
                self.schreib(tiefe, "return count;")
            else:
                self.schreib(tiefe, "size_t kept = 0;")
                self.schreib(tiefe, f"{schleife} {{")
                self.schreib(tiefe + 1, f"if ({self.wert_k(a.ausdruck)}) out[kept++] = numbers[k];")
                self.schreib(tiefe, "}")
                self.schreib(tiefe, "return kept;")
            return
        ziel = name or {"sum": "total", "max": "largest", "min": "smallest", "count_if": "matches"}[a.art]
        if a.art in ("max", "min"):
            rel = ">" if a.art == "max" else "<"
            self.schreib(tiefe, f"int64_t {ziel} = numbers[0];")
            self.schreib(tiefe, "for (size_t k = 1; k < count; k++) {")
            self.schreib(tiefe + 1, f"if (numbers[k] {rel} {ziel}) {ziel} = numbers[k];")
            self.schreib(tiefe, "}")
        else:
            self.schreib(tiefe, f"int64_t {ziel} = 0;")
            if a.art == "sum":
                self.schreib(tiefe, f"{schleife} {ziel} += numbers[k];")
            else:
                self.schreib(tiefe, f"{schleife} {{")
                self.schreib(tiefe + 1, f"if ({self.wert_k(a.ausdruck)}) {ziel}++;")
                self.schreib(tiefe, "}")
        if name is None:
            self.schreib(tiefe, f"return {ziel};")

    def kopfzeile(self, fn: Fn) -> str:
        if fn.name == "sort_range":
            return "static void sort_range(int64_t *numbers, size_t low, size_t high)"
        if fn.ergebnis == "nichts":
            return f"void {fn.name}(int64_t *numbers, size_t count)"
        if fn.ergebnis == "liste":
            return f"size_t {fn.name}(const int64_t *numbers, size_t count, int64_t *out)"
        return f"int64_t {fn.name}(const int64_t *numbers, size_t count)"

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        z: list[str] = [*kopf, "", "#include <inttypes.h>", "#include <stdio.h>", "#include <stdlib.h>", ""]
        self._zeilen = z
        if _benutzt(p.fns, Swap):
            z += ["static void swap(int64_t *a, int64_t *b) {", "    int64_t tmp = *a;", "    *a = *b;", "    *b = tmp;", "}", ""]
        for fn in p.fns:
            if fn.oeffentlich:
                z.append(f"/* {fn.doc}" + (" Ergebnis in out, Rückgabe: Anzahl." if fn.ergebnis == "liste" else ""))
                if beispiel and fn.name == p.haupt:
                    z.append(f"   Beispiel: {_liste_text(beispiel[0], '{', '}')} ergibt "
                             f"{_liste_text(beispiel[1], '{', '}') if isinstance(beispiel[1], list) else beispiel[1]}.")
                z[-1] += " */"
            z.append(self.kopfzeile(fn) + " {")
            self.anweisungen(fn.rumpf, 1, fn)
            z += ["}", ""]
        rufe = {"an_ort": [f"{p.haupt}(numbers, count);", "print_all(numbers, count);"],
                "liste": ["int64_t *out = malloc((count ? count : 1) * sizeof *out);",
                          f"print_all(out, {p.haupt}(numbers, count, out));", "free(out);"],
                "zahl": [f'printf("%" PRId64 "\\n", {p.haupt}(numbers, count));']}[p.liefert]
        if p.liefert != "zahl":
            z += ["static void print_all(const int64_t *values, size_t count) {",
                  '    for (size_t k = 0; k < count; k++) printf("%" PRId64 "\\n", values[k]);', "}", ""]
        z += ["/* KIZ-Schnittstelle: Aufruf mit n x1 … xn; eine Zahl je Zeile, -1 bei ungültiger Länge. */",
              "int main(int argc, char **argv) {",
              "    if (argc < 2) {",
              '        fputs("keine Eingabe: zuerst kommt die Anzahl\\n", stderr);',
              "        return 1;", "    }",
              "    long long n = strtoll(argv[1], NULL, 10);",
              f"    if (n < 0 || n > {p.grenze}) {{", '        puts("-1");', "        return 0;", "    }",
              "    if (argc - 2 < n) {",
              '        fprintf(stderr, "%lld Zahlen angekündigt, nur %d erhalten\\n", n, argc - 2);',
              "        return 1;", "    }",
              "    size_t count = (size_t)n;",
              "    int64_t *numbers = malloc((count ? count : 1) * sizeof *numbers);",
              "    for (size_t k = 0; k < count; k++) numbers[k] = strtoll(argv[k + 2], NULL, 10);",
              *("    " + r for r in rufe), "    free(numbers);", "    return 0;", "}"]
        return "\n".join(z) + "\n"


def _ersetzen(e: Any, name: str, durch: Any) -> Any:
    if isinstance(e, V) and e.name == name:
        return durch
    if isinstance(e, B):
        return B(e.op, _ersetzen(e.a, name, durch), _ersetzen(e.b, name, durch))
    return e


# ---------------------------------------------------------------------- C++
@dataclass
class CppAusgeber(Ausgeber):
    sprache: str = "C++20"
    endung: str = ".cpp"

    def laenge(self, feld: str) -> str:
        return f"static_cast<std::int64_t>({feld}.size())"

    def leer(self, feld: str) -> str:
        return f"{feld}.empty()"

    def argument(self, a: Any) -> str:
        return f"{a.feld}.size()" if isinstance(a, Len) else self.ausdruck(a)

    def lege(self, s: Let, tiefe: int) -> None:
        typ = "std::size_t" if s.art == "index" else ("std::int64_t" if s.veraenderlich else "const std::int64_t")
        if s.art == "index" and not s.veraenderlich:
            typ = "const std::size_t"
        self.schreib(tiefe, f"{typ} {s.name} = {self.ausdruck(s.wert)};{self.notiz(s.kommentar)}")

    def tausch(self, s: Swap, tiefe: int) -> None:
        self.schreib(tiefe, f"std::swap({s.feld}[{self.ausdruck(s.i)}], {s.feld}[{self.ausdruck(s.j)}]);")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for (std::size_t {s.var} = {self.ausdruck(s.von)}; {s.var} < {self.ausdruck(s.bis)}; ++{s.var}) {{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def anweisung(self, s: Any, tiefe: int, fn: Fn) -> None:
        if isinstance(s, Inc):
            self.schreib(tiefe, f"++{s.name};")
        else:
            super().anweisung(s, tiefe, fn)

    def lam(self, e: Any) -> str:
        return f"[](std::int64_t value) {{ return {self.ausdruck(e)}; }}"

    def sammeln(self, name: str | None, a: Agg, tiefe: int, fn: Fn) -> None:
        if a.art in ("map", "filter"):
            self.schreib(tiefe, "std::vector<std::int64_t> result;")
            self.schreib(tiefe, "for (const std::int64_t value : numbers) {")
            if a.art == "map":
                self.schreib(tiefe + 1, f"result.push_back({self.ausdruck(a.ausdruck)});")
            else:
                self.schreib(tiefe + 1, f"if ({self.ausdruck(a.ausdruck)}) result.push_back(value);")
            self.schreib(tiefe, "}")
            self.schreib(tiefe, "return result;")
            return
        super().sammeln(name, a, tiefe, fn)

    def sammel_ausdruck(self, a: Agg) -> str:
        x, r = a.feld, f"{a.feld}.begin(), {a.feld}.end()"
        return {"sum": f"std::accumulate({r}, std::int64_t{{0}})", "max": f"*std::max_element({r})",
                "min": f"*std::min_element({r})", "reverse": f"std::vector<std::int64_t>({x}.rbegin(), {x}.rend())",
                "count_if": f"std::count_if({r}, {self.lam(a.ausdruck) if a.ausdruck is not None else ''})"}[a.art]

    def kopfzeile(self, fn: Fn) -> str:
        if fn.name == "sort_range":
            return "static void sort_range(std::vector<std::int64_t>& numbers, std::size_t low, std::size_t high)"
        if fn.ergebnis == "nichts":
            return f"void {fn.name}(std::vector<std::int64_t>& numbers)"
        rueck = "std::vector<std::int64_t>" if fn.ergebnis == "liste" else "std::int64_t"
        return f"{rueck} {fn.name}(const std::vector<std::int64_t>& numbers)"

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        aggs = _aggs(p.fns)
        z: list[str] = [*kopf, ""]
        incl = ["<cstdint>", "<iostream>", "<string>", "<vector>"]
        if aggs & {"max", "min", "count_if"} or _benutzt(p.fns, Swap):
            incl.append("<algorithm>")
        if "sum" in aggs:
            incl.append("<numeric>")
        z += [f"#include {i}" for i in sorted(incl)] + [""]
        self._zeilen = z
        for fn in p.fns:
            if fn.oeffentlich:
                z.append(f"// {fn.doc}")
                if beispiel and fn.name == p.haupt:
                    z.append(f"// Beispiel: {_liste_text(beispiel[0], '{', '}')} ergibt "
                             f"{_liste_text(beispiel[1], '{', '}') if isinstance(beispiel[1], list) else beispiel[1]}")
            z.append(self.kopfzeile(fn) + " {")
            self.anweisungen(fn.rumpf, 1, fn)
            z += ["}", ""]
        ausgabe = {"an_ort": [f"{p.haupt}(numbers);", "for (const std::int64_t value : numbers) std::cout << value << '\\n';"],
                   "liste": [f"for (const std::int64_t value : {p.haupt}(numbers)) std::cout << value << '\\n';"],
                   "zahl": [f"std::cout << {p.haupt}(numbers) << '\\n';"]}[p.liefert]
        z += ["// KIZ-Schnittstelle: Aufruf mit n x1 … xn; eine Zahl je Zeile, -1 bei ungültiger Länge.",
              "int main(int argc, char** argv) {",
              "    if (argc < 2) {", '        std::cerr << "keine Eingabe: zuerst kommt die Anzahl\\n";', "        return 1;", "    }",
              "    const long long n = std::stoll(argv[1]);",
              f"    if (n < 0 || n > {p.grenze}) {{", '        std::cout << "-1\\n";', "        return 0;", "    }",
              "    if (argc - 2 < n) {",
              '        std::cerr << n << " Zahlen angekündigt, nur " << argc - 2 << " erhalten\\n";', "        return 1;", "    }",
              "    std::vector<std::int64_t> numbers;",
              "    for (long long k = 0; k < n; ++k) numbers.push_back(std::stoll(argv[k + 2]));",
              *("    " + a for a in ausgabe), "    return 0;", "}"]
        return "\n".join(z) + "\n"


# ---------------------------------------------------------------------- Rust
@dataclass
class RustAusgeber(Ausgeber):
    sprache: str = "Rust 2021"
    endung: str = ".rs"

    def laenge(self, feld: str) -> str:
        return f"{feld}.len() as i64"

    def leer(self, feld: str) -> str:
        return f"{feld}.is_empty()"

    def argument(self, a: Any) -> str:
        return f"{a.feld}.len()" if isinstance(a, Len) else self.ausdruck(a)

    def wenn(self, s: If, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"if {self.ausdruck(s.bed)} {{")
        self.anweisungen(s.dann, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def lege(self, s: Let, tiefe: int) -> None:
        self.schreib(tiefe, f"let {'mut ' if s.veraenderlich else ''}{s.name} = {self.ausdruck(s.wert)};"
                            f"{self.notiz(s.kommentar)}")

    def anweisung(self, s: Any, tiefe: int, fn: Fn) -> None:
        if isinstance(s, Inc):
            self.schreib(tiefe, f"{s.name} += 1;")
        elif isinstance(s, Call) and any(isinstance(a, Len) for a in s.args):
            # die Länge vorher lesen: numbers ist im Aufruf schon veränderlich ausgeliehen
            self.schreib(tiefe, "let len = numbers.len();")
            self.schreib(tiefe, f"{s.fn}({', '.join('len' if isinstance(a, Len) else self.ausdruck(a) for a in s.args)});")
        else:
            super().anweisung(s, tiefe, fn)

    def tausch(self, s: Swap, tiefe: int) -> None:
        self.schreib(tiefe, f"{s.feld}.swap({self.ausdruck(s.i)}, {self.ausdruck(s.j)});")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for {s.var} in {self.ausdruck(s.von)}..{self.ausdruck(s.bis)} {{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def rueckgabe(self, s: Ret, tiefe: int, fn: Fn) -> None:
        if isinstance(s.wert, Agg):
            self.schreib(tiefe, self.sammel_ausdruck(s.wert))     # letzter Ausdruck ist die Rückgabe
        elif s.wert is not None and fn.rumpf and s is fn.rumpf[-1]:
            self.schreib(tiefe, self.ausdruck(s.wert))
        else:
            self.schreib(tiefe, self.ret_text(s, fn))

    def sammel_ausdruck(self, a: Agg) -> str:
        x = a.feld
        e = self.ausdruck(a.ausdruck) if a.ausdruck is not None else ""
        return {"sum": f"{x}.iter().sum::<i64>()", "max": f"*{x}.iter().max().unwrap()", "min": f"*{x}.iter().min().unwrap()",
                "reverse": f"{x}.iter().rev().copied().collect()", "map": f"{x}.iter().map(|&value| {e}).collect()",
                "filter": f"{x}.iter().copied().filter(|&value| {e}).collect()",
                "count_if": f"{x}.iter().filter(|&&value| {e}).count() as i64"}[a.art]

    def kopfzeile(self, fn: Fn) -> str:
        if fn.name == "sort_range":
            return "fn sort_range(numbers: &mut [i64], low: usize, high: usize)"
        if fn.ergebnis == "nichts":
            return f"pub fn {fn.name}(numbers: &mut [i64])"
        return f"pub fn {fn.name}(numbers: &[i64]) -> {'Vec<i64>' if fn.ergebnis == 'liste' else 'i64'}"

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        z: list[str] = [*kopf, ""]
        self._zeilen = z
        for fn in p.fns:
            if fn.oeffentlich:
                z.append(f"/// {fn.doc}")
                if beispiel and fn.name == p.haupt:
                    z.append(f"/// Beispiel: `{_liste_text(beispiel[0])}` ergibt "
                             f"`{_liste_text(beispiel[1]) if isinstance(beispiel[1], list) else beispiel[1]}`.")
            z.append(self.kopfzeile(fn) + " {")
            self.anweisungen(fn.rumpf, 1, fn)
            z += ["}", ""]
        ausgabe = {"an_ort": [f"{p.haupt}(&mut numbers);", "for value in numbers {", '        println!("{value}");', "    }"],
                   "liste": [f"for value in {p.haupt}(&numbers) {{", '        println!("{value}");', "    }"],
                   "zahl": [f'println!("{{}}", {p.haupt}(&numbers));']}[p.liefert]
        z += ["/// KIZ-Schnittstelle: Aufruf mit n x1 … xn; eine Zahl je Zeile, -1 bei ungültiger Länge.",
              "fn main() {",
              '    let args: Vec<i64> = std::env::args().skip(1).map(|a| a.parse().expect("ganze Zahl erwartet")).collect();',
              "    let Some((&n, rest)) = args.split_first() else {",
              '        eprintln!("keine Eingabe: zuerst kommt die Anzahl");', "        std::process::exit(1);", "    };",
              f"    if !(0..={p.grenze}).contains(&n) {{", '        println!("-1");', "        return;", "    }",
              "    if (rest.len() as i64) < n {",
              '        eprintln!("{n} Zahlen angekündigt, nur {} erhalten", rest.len());', "        std::process::exit(1);", "    }",
              f"    let {'mut ' if p.liefert == 'an_ort' else ''}numbers = rest[..n as usize].to_vec();",
              *("    " + a for a in ausgabe), "}"]
        return "\n".join(z) + "\n"


# ---------------------------------------------------------------------- Go
@dataclass
class GoAusgeber(Ausgeber):
    sprache: str = "Go 1.21"
    endung: str = ".go"
    einzug: str = "\t"

    def fn_name(self, name: str) -> str:
        return self.camel(name)

    def var(self, name: str) -> str:
        return self.camel(name)

    def laenge(self, feld: str) -> str:
        return f"int64(len({feld}))"

    def leer(self, feld: str) -> str:
        return f"len({feld}) == 0"

    def argument(self, a: Any) -> str:
        return f"len({a.feld})" if isinstance(a, Len) else self.ausdruck(a)

    def wenn(self, s: If, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"if {self.ausdruck(s.bed)} {{")
        self.anweisungen(s.dann, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def ret_text(self, s: Ret, fn: Fn) -> str:
        return "return" if s.wert is None else f"return {self.ausdruck(s.wert)}"

    def lege(self, s: Let, tiefe: int) -> None:
        self.schreib(tiefe, f"{self.var(s.name)} := {self.ausdruck(s.wert)}{self.notiz(s.kommentar)}")

    def anweisung(self, s: Any, tiefe: int, fn: Fn) -> None:
        if isinstance(s, Inc):
            self.schreib(tiefe, f"{s.name}++")
        elif isinstance(s, Call):
            self.schreib(tiefe, f"{self.fn_name(s.fn)}({', '.join(self.argument(a) for a in s.args)})")
        else:
            super().anweisung(s, tiefe, fn)

    def tausch(self, s: Swap, tiefe: int) -> None:
        a, i, j = s.feld, self.ausdruck(s.i), self.ausdruck(s.j)
        self.schreib(tiefe, f"{a}[{i}], {a}[{j}] = {a}[{j}], {a}[{i}]")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for {s.var} := {self.ausdruck(s.von)}; {s.var} < {self.ausdruck(s.bis)}; {s.var}++ {{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def sammeln(self, name: str | None, a: Agg, tiefe: int, fn: Fn) -> None:
        if a.art in ("max", "min"):
            text = f"slices.{'Max' if a.art == 'max' else 'Min'}({a.feld})"
            self.schreib(tiefe, f"return {text}" if name is None else f"{self.var(name)} := {text}")
            return
        if a.art == "reverse":
            self.schreib(tiefe, f"reversed := slices.Clone({a.feld})")
            self.schreib(tiefe, "slices.Reverse(reversed)")
            self.schreib(tiefe, "return reversed")
            return
        if a.art in ("map", "filter"):
            self.schreib(tiefe, f"result := make([]int64, 0, len({a.feld}))")
            self.schreib(tiefe, f"for _, value := range {a.feld} {{")
            if a.art == "map":
                self.schreib(tiefe + 1, f"result = append(result, {self.ausdruck(a.ausdruck)})")
            else:
                self.schreib(tiefe + 1, f"if {self.ausdruck(a.ausdruck)} {{")
                self.schreib(tiefe + 2, "result = append(result, value)")
                self.schreib(tiefe + 1, "}")
            self.schreib(tiefe, "}")
            self.schreib(tiefe, "return result")
            return
        ziel = self.var(name or {"sum": "total", "count_if": "matches"}[a.art])
        self.schreib(tiefe, f"var {ziel} int64")
        self.schreib(tiefe, f"for _, value := range {a.feld} {{")
        if a.art == "sum":
            self.schreib(tiefe + 1, f"{ziel} += value")
        else:
            self.schreib(tiefe + 1, f"if {self.ausdruck(a.ausdruck)} {{")
            self.schreib(tiefe + 2, f"{ziel}++")
            self.schreib(tiefe + 1, "}")
        self.schreib(tiefe, "}")
        if name is None:
            self.schreib(tiefe, f"return {ziel}")

    def kopfzeile(self, fn: Fn) -> str:
        if fn.name == "sort_range":
            return "func sortRange(numbers []int64, low, high int)"
        rueck = {"nichts": "", "liste": " []int64", "zahl": " int64"}[fn.ergebnis]
        return f"func {self.fn_name(fn.name)}(numbers []int64){rueck}"

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        imports = ["fmt", "os", "strconv"] + (["slices"] if _aggs(p.fns) & {"max", "min", "reverse"} else [])
        z: list[str] = [*kopf, "", "package main", "", "import (", *(f'\t"{i}"' for i in sorted(imports)), ")", ""]
        self._zeilen = z
        h = self.fn_name(p.haupt)
        for fn in p.fns:
            if fn.oeffentlich:
                z.append(f"// {self.fn_name(fn.name)}: {fn.doc}")
                if beispiel and fn.name == p.haupt:
                    z.append(f"// Beispiel: {_liste_text(beispiel[0])} ergibt "
                             f"{_liste_text(beispiel[1]) if isinstance(beispiel[1], list) else beispiel[1]}.")
            z.append(self.kopfzeile(fn) + " {")
            self.anweisungen(fn.rumpf, 1, fn)
            z += ["}", ""]
        ausgabe = {"an_ort": [f"{h}(numbers)", "for _, value := range numbers {", "\t\tfmt.Println(value)", "\t}"],
                   "liste": [f"for _, value := range {h}(numbers) {{", "\t\tfmt.Println(value)", "\t}"],
                   "zahl": [f"fmt.Println({h}(numbers))"]}[p.liefert]
        z += ["// KIZ-Schnittstelle: Aufruf mit n x1 … xn; eine Zahl je Zeile, -1 bei ungültiger Länge.",
              "func main() {", "\targs := os.Args[1:]",
              "\tif len(args) == 0 {", '\t\tfmt.Fprintln(os.Stderr, "keine Eingabe: zuerst kommt die Anzahl")', "\t\tos.Exit(1)", "\t}",
              "\tn, _ := strconv.ParseInt(args[0], 10, 64)",
              f"\tif n < 0 || n > {p.grenze} {{", "\t\tfmt.Println(-1)", "\t\treturn", "\t}",
              "\tif int64(len(args)-1) < n {",
              '\t\tfmt.Fprintf(os.Stderr, "%d Zahlen angekündigt, nur %d erhalten\\n", n, len(args)-1)', "\t\tos.Exit(1)", "\t}",
              "\tnumbers := make([]int64, n)",
              "\tfor k := range numbers {", "\t\tnumbers[k], _ = strconv.ParseInt(args[k+1], 10, 64)", "\t}",
              *("\t" + a for a in ausgabe), "}"]
        return "\n".join(z) + "\n"


# ---------------------------------------------------------------------- Java
@dataclass
class JavaAusgeber(Ausgeber):
    sprache: str = "Java 21"
    endung: str = ".java"

    def fn_name(self, name: str) -> str:
        return self.camel(name)

    def var(self, name: str) -> str:
        return self.camel(name)

    def argument(self, a: Any) -> str:
        return f"{a.feld}.length" if isinstance(a, Len) else self.ausdruck(a)

    def lege(self, s: Let, tiefe: int) -> None:
        self.schreib(tiefe, f"{'int' if s.art == 'index' else 'long'} {self.var(s.name)} = {self.ausdruck(s.wert)};"
                            f"{self.notiz(s.kommentar)}")

    def tausch(self, s: Swap, tiefe: int) -> None:
        self.schreib(tiefe, f"swap({s.feld}, {self.ausdruck(s.i)}, {self.ausdruck(s.j)});")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for (int {s.var} = {self.ausdruck(s.von)}; {s.var} < {self.ausdruck(s.bis)}; {s.var}++) {{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def sammel_ausdruck(self, a: Agg) -> str:
        s = f"Arrays.stream({a.feld})"
        e = self.ausdruck(a.ausdruck) if a.ausdruck is not None else ""
        return {"sum": f"{s}.sum()", "max": f"{s}.max().getAsLong()", "min": f"{s}.min().getAsLong()",
                "reverse": f"IntStream.range(0, {a.feld}.length).mapToLong(k -> {a.feld}[{a.feld}.length - 1 - k]).toArray()",
                "map": f"{s}.map(value -> {e}).toArray()", "filter": f"{s}.filter(value -> {e}).toArray()",
                "count_if": f"{s}.filter(value -> {e}).count()"}[a.art]

    def kopfzeile(self, fn: Fn) -> str:
        if fn.name == "sort_range":
            return "    private static void sortRange(long[] numbers, int low, int high)"
        rueck = {"nichts": "void", "liste": "long[]", "zahl": "long"}[fn.ergebnis]
        return f"    static {rueck} {self.fn_name(fn.name)}(long[] numbers)"

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        z: list[str] = [*kopf, ""]
        if _aggs(p.fns):
            z.append("import java.util.Arrays;")
        if "reverse" in _aggs(p.fns):
            z.append("import java.util.stream.IntStream;")
        z += ["", "public class Main {"]
        self._zeilen = z
        h = self.fn_name(p.haupt)
        for fn in p.fns:
            if fn.oeffentlich:
                bsp = ""
                if beispiel and fn.name == p.haupt:
                    bsp = (f" Beispiel: {{{', '.join(map(str, beispiel[0]))}}} ergibt "
                           f"{_liste_text(beispiel[1], '{', '}') if isinstance(beispiel[1], list) else beispiel[1]}.")
                z.append(f"    /** {fn.doc}{bsp} */")
            z.append(self.kopfzeile(fn) + " {")
            self.anweisungen(fn.rumpf, 2, fn)
            z += ["    }", ""]
        if _benutzt(p.fns, Swap):
            z += ["    private static void swap(long[] numbers, int i, int j) {", "        long tmp = numbers[i];",
                  "        numbers[i] = numbers[j];", "        numbers[j] = tmp;", "    }", ""]
        ausgabe = {"an_ort": [f"{h}(numbers);", "for (long value : numbers) System.out.println(value);"],
                   "liste": [f"for (long value : {h}(numbers)) System.out.println(value);"],
                   "zahl": [f"System.out.println({h}(numbers));"]}[p.liefert]
        z += ["    /** KIZ-Schnittstelle: Aufruf mit n x1 … xn; eine Zahl je Zeile, -1 bei ungültiger Länge. */",
              "    public static void main(String[] args) {",
              '        if (args.length == 0) throw new IllegalArgumentException("keine Eingabe: zuerst kommt die Anzahl");',
              "        long n = Long.parseLong(args[0]);",
              f"        if (n < 0 || n > {p.grenze}) {{", "            System.out.println(-1);", "            return;", "        }",
              "        if (args.length - 1 < n) {",
              '            throw new IllegalArgumentException(n + " Zahlen angekündigt, nur " + (args.length - 1) + " erhalten");',
              "        }",
              "        long[] numbers = new long[(int) n];",
              "        for (int k = 0; k < n; k++) numbers[k] = Long.parseLong(args[k + 1]);",
              *("        " + a for a in ausgabe), "    }", "}"]
        return "\n".join(z) + "\n"


# ---------------------------------------------------------------------- C#
@dataclass
class CsAusgeber(Ausgeber):
    sprache: str = "C# 14 (.NET 10)"
    endung: str = ".cs"

    def fn_name(self, name: str) -> str:
        return self.camel(name, gross=True)

    def var(self, name: str) -> str:
        return self.camel(name)

    def laenge(self, feld: str) -> str:
        return f"{feld}.Length"

    def lege(self, s: Let, tiefe: int) -> None:
        typ = "int" if s.art == "index" else "long"
        self.schreib(tiefe, f"{typ} {self.var(s.name)} = {self.ausdruck(s.wert)};{self.notiz(s.kommentar)}")

    def tausch(self, s: Swap, tiefe: int) -> None:
        a, i, j = s.feld, self.ausdruck(s.i), self.ausdruck(s.j)
        self.schreib(tiefe, f"({a}[{i}], {a}[{j}]) = ({a}[{j}], {a}[{i}]);")

    def schleife(self, s: For, tiefe: int, fn: Fn) -> None:
        self.schreib(tiefe, f"for (int {s.var} = {self.ausdruck(s.von)}; {s.var} < {self.ausdruck(s.bis)}; {s.var}++)")
        self.schreib(tiefe, "{")
        self.anweisungen(s.rumpf, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def wenn(self, s: If, tiefe: int, fn: Fn) -> None:
        if len(s.dann) == 1 and isinstance(s.dann[0], Ret):
            self.schreib(tiefe, f"if ({self.ausdruck(s.bed)}) {self.ret_text(s.dann[0], fn)}")
            return
        self.schreib(tiefe, f"if ({self.ausdruck(s.bed)})")
        self.schreib(tiefe, "{")
        self.anweisungen(s.dann, tiefe + 1, fn)
        self.schreib(tiefe, "}")

    def sammel_ausdruck(self, a: Agg) -> str:
        x = a.feld
        e = self.ausdruck(a.ausdruck) if a.ausdruck is not None else ""
        return {"sum": f"{x}.Sum()", "max": f"{x}.Max()", "min": f"{x}.Min()",
                "reverse": f"Enumerable.Reverse({x}).ToArray()", "map": f"{x}.Select(value => {e}).ToArray()",
                "filter": f"{x}.Where(value => {e}).ToArray()", "count_if": f"{x}.Count(value => {e})"}[a.art]

    def kopfzeile(self, fn: Fn) -> str:
        if fn.name == "sort_range":
            return "static void SortRange(long[] numbers, int low, int high)"
        rueck = {"nichts": "void", "liste": "long[]", "zahl": "long"}[fn.ergebnis]
        return f"static {rueck} {self.fn_name(fn.name)}(long[] numbers)"

    def datei(self, p: Programm, kopf: list[str], beispiel: tuple[list[int], Any] | None, **_: Any) -> str:
        h = self.fn_name(p.haupt)
        ausgabe = {"an_ort": [f"{h}(numbers);", "foreach (long value in numbers) Console.WriteLine(value);"],
                   "liste": [f"foreach (long value in {h}(numbers)) Console.WriteLine(value);"],
                   "zahl": [f"Console.WriteLine({h}(numbers));"]}[p.liefert]
        z: list[str] = [*kopf, "", "using System;", "using System.Linq;", "",
                        "// KIZ-Schnittstelle: Aufruf mit n x1 … xn; eine Zahl je Zeile, -1 bei ungültiger Länge.",
                        "if (args.Length == 0)", "{", '    Console.Error.WriteLine("keine Eingabe: zuerst kommt die Anzahl");',
                        "    return 1;", "}",
                        "long n = long.Parse(args[0]);",
                        f"if (n < 0 || n > {p.grenze})", "{", "    Console.WriteLine(-1);", "    return 0;", "}",
                        "if (args.Length - 1 < n)", "{",
                        '    Console.Error.WriteLine($"{n} Zahlen angekündigt, nur {args.Length - 1} erhalten");',
                        "    return 1;", "}",
                        "long[] numbers = args.Skip(1).Take((int)n).Select(long.Parse).ToArray();",
                        *ausgabe, "return 0;", ""]
        self._zeilen = z
        for fn in p.fns:
            if fn.oeffentlich:
                z.append(f"/// <summary>{fn.doc}</summary>")
                if beispiel and fn.name == p.haupt:
                    z.append(f"/// <example>{_liste_text(beispiel[0])} ergibt "
                             f"{_liste_text(beispiel[1]) if isinstance(beispiel[1], list) else beispiel[1]}</example>")
            z.append(self.kopfzeile(fn))
            z.append("{")
            self.anweisungen(fn.rumpf, 1, fn)
            z += ["}", ""]
        while z and z[-1] == "":
            z.pop()
        return "\n".join(z) + "\n"


#: Sprache -> Ausgeber (eine neue Sprache ist ein neuer Eintrag hier, die Zwischenform bleibt)
AUSGEBER: dict[str, type[Ausgeber]] = {"python": PythonAusgeber, "python_skript": PythonAusgeber, "javascript": JsAusgeber,
                                       "typescript": TsAusgeber, "c": CAusgeber, "cpp": CppAusgeber, "rust": RustAusgeber,
                                       "go": GoAusgeber, "java": JavaAusgeber, "csharp": CsAusgeber}
#: Ziele des Programmierjobs mit lesbarer Fassung (Endung) -- die Ziele, die der Job heute erzeugt und prüft
ZIELE = {"python": ".py", "python_skript": ".py", "javascript": ".js", "c": ".c"}
#: Endung und Sprachname je Sprache
ENDUNG = {name: cls().endung for name, cls in AUSGEBER.items()}
SPRACHE = {name: cls().sprache for name, cls in AUSGEBER.items()}

_KEINE_SCHRITTGRENZE = "keine Schrittgrenze"
ABWEICHUNG = {
    "python": f"{_KEINE_SCHRITTGRENZE}; Ganzzahlen exakt, die VM läuft modulo 2^64 um (verschieden erst bei Überlauf)",
    "javascript": f"{_KEINE_SCHRITTGRENZE}; Number statt 64-Bit-Ganzzahl: exakt bis ±2^53 (Number.MAX_SAFE_INTEGER)",
    "typescript": f"{_KEINE_SCHRITTGRENZE}; number statt 64-Bit-Ganzzahl: exakt bis ±2^53",
    "c": f"{_KEINE_SCHRITTGRENZE}; int64_t, ein Überlauf ist in C undefiniert (die VM läuft modulo 2^64 um)",
    "cpp": f"{_KEINE_SCHRITTGRENZE}; std::int64_t, ein Überlauf ist in C++ undefiniert (die VM läuft modulo 2^64 um)",
    "rust": f"{_KEINE_SCHRITTGRENZE}; i64, ein Überlauf bricht im Debug-Bau ab (die VM läuft modulo 2^64 um)",
    "go": f"{_KEINE_SCHRITTGRENZE}; int64 läuft wie die VM modulo 2^64 um",
    "java": f"{_KEINE_SCHRITTGRENZE}; long läuft wie die VM modulo 2^64 um",
    "csharp": f"{_KEINE_SCHRITTGRENZE}; long läuft um, aber LINQ-Sum prüft und wirft bei Überlauf",
}
ABWEICHUNG["python_skript"] = ABWEICHUNG["python"]


# ====================================================================== Erzeugen
def _beispiel(faelle: list[dict[str, Any]] | None, liefert: str) -> tuple[list[int], Any] | None:
    """Ein echter Testfall mit gültiger Länge: am liebsten 3 bis 6 Zahlen (Eingabe ohne Länge, Ausgabe der VM)."""
    gut = []
    for f in faelle or []:
        e, a = [int(x) for x in f.get("inputs") or []], f.get("output")
        if not e or e[0] <= 0 or len(e) != e[0] + 1 or not isinstance(a, list) or not a:
            continue
        gut.append((e[1:], [int(x) for x in a]))
    if not gut:
        return None
    rein, aus = min(gut, key=lambda p: (not 3 <= len(p[0]) <= 6, abs(len(p[0]) - 5)))
    return rein, (aus[0] if liefert == "zahl" else aus)


def _kopf(kommentar: str, titel: str, kiz_sha256: str, job: str | None) -> list[str]:
    jobtext = f", Job {job}" if job else ""
    return [f"{kommentar} {titel}",
            f"{kommentar} Aus KIZ-Bitcode erzeugt und geprüft (KAIZEN-VM, Rundreise): SHA-256 {kiz_sha256[:16]}{jobtext}"]


def erzeugen(ziel: str, bitcode: bytes, *, job: str | None = None,
             faelle: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Die lesbare Fassung für `ziel` (ein Schlüssel aus `AUSGEBER`) -- None, wenn der Bitcode keine bekannte Kernform trägt
    oder es für das Ziel keinen Ausgeber gibt. `faelle`: die VM-geprüften Testfälle (das Beispiel im Code ist einer davon).
    Zurück: quelltext, form, k, funktion, abweichung, beispiel, aufruf. Deterministisch: gleiche Angaben, gleicher Text."""
    if ziel not in AUSGEBER:
        return None
    h = erkennen(bitcode)
    if h is None:
        return None
    p = zwischenform(h)
    ausgeber = AUSGEBER[ziel]()
    sha = hashlib.sha256(bitcode).hexdigest()
    beispiel = _beispiel(faelle, p.liefert)
    quelltext = ausgeber.datei(p, _kopf(ausgeber.kommentar, p.titel, sha, job), beispiel, skript=ziel == "python_skript")
    funktion = AUSGEBER[ziel]().fn_name(p.haupt)
    aufruf = f"{funktion}({_liste_text(beispiel[0])})" if beispiel and ziel in ("python", "javascript", "typescript") else None
    return {"quelltext": quelltext, "form": h.form, "k": h.k, "grenze": h.grenze, "funktion": funktion,
            "abweichung": ABWEICHUNG[ziel], "sprache": ausgeber.sprache,
            "beispiel": {"eingabe": beispiel[0], "ausgabe": beispiel[1]} if beispiel else None,
            "aufruf": aufruf, "kiz_sha256": sha}


# ====================================================================== Prüfeingaben und Rundreise
def _lcg(seed: int, anzahl: int, spanne: int) -> list[int]:
    aus, x = [], seed
    for _ in range(anzahl):
        x = (x * 6364136223846793005 + 1442695040888963407) % (1 << 64)
        aus.append((x >> 11) % (2 * spanne + 1) - spanne)
    return aus


def pruefeingaben(bitcode: bytes, anzahl_zufall: int = 4) -> list[list[int]]:
    """Grenz- und Zufallsfälle für die Rundreise der lesbaren Fassung (Eingaben mit Länge vorn): leere Liste, ein Wert,
    Gleiche, Negative, die Länge -1 und Grenze+1 (Ausgabe -1), dazu `anzahl_zufall` Zufallslisten (feste Saat). Die Werte
    bleiben im Vertrag aller Sprachen (Beträge bis 10^9, kein 64-Bit-Überlauf, kein Verlust bei Number)."""
    h = erkennen(bitcode)
    if h is None:
        return []
    listen = [[], [0], [-7], [4, 4, 4], [-3, 0, -3, 8, -1], [1000000000, -1000000000, 5]]
    for i in range(anzahl_zufall):
        listen.append(_lcg(17 + i, 5 + 7 * i, 1000 if i % 2 else 1000000000))
    faelle = [[len(x), *x] for x in listen]
    faelle += [[-1], [h.grenze + 1]]
    return faelle


#: wie die Rundreise je Sprache läuft: Werkzeug (Name für shutil.which bzw. Liste von Alternativen)
WERKZEUG = {"python": ["python"], "python_skript": ["python"], "javascript": ["node"], "typescript": ["node"],
            "c": ["gcc", "zig"], "cpp": ["g++", "clang++", "zig"], "rust": ["rustc"], "go": ["go"], "java": ["java"],
            "csharp": ["dotnet"]}


def werkzeug(sprache: str) -> str | None:
    """Das lokale Werkzeug der Rundreise für `sprache` (erstes gefundenes) -- None, wenn keines da ist. Nichts wird
    installiert oder geladen."""
    for name in WERKZEUG.get(sprache, []):
        pfad = shutil.which(name)
        if pfad:
            return pfad
    return None


def rundreise(sprache: str, quelltext: str, faelle: list[dict[str, Any]], *, art: str = "zahlen") -> dict[str, Any]:
    """Den lesbaren Code mit dem echten Werkzeug der Sprache ausführen und je Fall mit der VM-Ausgabe (`output`) vergleichen:
    PASS, FAIL oder UNVERIFIED (Werkzeug fehlt -- dann steht der Grund da). Python, Python-Skript, JavaScript und C laufen über
    die Rundreise des Programmierjobs; die übrigen Sprachen hier, im selben temporären Laufordner mit reduzierter Umgebung."""
    from . import programmierjob as pj

    if sprache in ("python", "python_skript", "javascript", "c"):
        return pj._rundreise(sprache, quelltext, b"", faelle, art)
    if sprache not in AUSGEBER:
        return {"verdict": "UNVERIFIED", "grund": f"keine Sprache {sprache}", "faelle": []}
    pfad = werkzeug(sprache)
    if pfad is None:
        return {"verdict": "UNVERIFIED", "grund": f"{' bzw. '.join(WERKZEUG[sprache])} nicht gefunden (nichts installiert)",
                "faelle": []}
    with pj._laufordner() as ordner:
        env = pj._umgebung(ordner)
        try:
            befehl = _vorbereiten(sprache, pfad, quelltext, ordner, env, pj)
        except _Bau as fehler:
            return {"verdict": "FAIL", "grund": str(fehler)[:600], "faelle": []}
        ergebnisse = []
        for f in faelle:
            argv, stdin = befehl(f["inputs"])
            r = pj._lauf(argv, stdin, ordner=ordner, env=env)
            if sprache == "typescript":
                try:
                    ist: Any = [int(v) for v in json.loads(r.stdout.strip() or "null")]
                except (ValueError, TypeError):
                    ist = None
                soll: Any = list(f["output"])
            else:
                ist, soll = r.stdout.replace("\r\n", "\n"), pj._zahlen_zeilen(f["output"])
            ergebnisse.append({"inputs": f["inputs"], "ok": r.returncode == 0 and ist == soll, "ziel": ist, "vm": soll,
                               **({"stderr": r.stderr[:300]} if r.returncode else {})})
    return {"verdict": "PASS" if ergebnisse and all(x["ok"] for x in ergebnisse) else "FAIL", "faelle": ergebnisse,
            "werkzeug": Path(pfad).name}


class _Bau(Exception):
    """Übersetzung gescheitert."""


def _vorbereiten(sprache: str, pfad: str, quelltext: str, ordner: Path, env: dict[str, str], pj: Any) -> Any:
    """Quelltext ablegen und übersetzen; zurück eine Funktion Eingaben -> (argv, stdin)."""
    exe = ".exe" if os.name == "nt" else ""

    def bauen(befehl: list[str], extra_env: dict[str, str] | None = None) -> None:
        r = pj._lauf(befehl, None, ordner=ordner, env={**env, **(extra_env or {})})
        if r.returncode != 0:
            raise _Bau(f"Übersetzung {Path(befehl[0]).name} gescheitert: {(r.stdout + r.stderr)[-600:]}")

    if sprache == "typescript":
        datei = ordner / "kizjob.ts"

        def lauf_ts(e: list[int]) -> tuple[list[str], str | None]:
            datei.write_text(quelltext + f"\nconsole.log(JSON.stringify(kaizenProgram({json.dumps(e)}).output.map(String)));\n",
                             encoding="utf-8")
            return [pfad, "--no-warnings", str(datei)], None
        return lauf_ts
    if sprache == "cpp":
        quelle, programm = ordner / "kizjob.cpp", ordner / f"kizjob{exe}"
        quelle.write_text(quelltext, encoding="utf-8")
        vorn = [pfad, "c++"] if Path(pfad).stem == "zig" else [pfad]
        bauen([*vorn, "-std=c++20", "-O2", "-o", str(programm), str(quelle)])
        return lambda e: ([str(programm), *map(str, e)], None)
    if sprache == "rust":
        quelle, programm = ordner / "kizjob.rs", ordner / f"kizjob{exe}"
        quelle.write_text(quelltext, encoding="utf-8")
        bauen([pfad, "--edition", "2021", "-O", "-o", str(programm), str(quelle)])
        return lambda e: ([str(programm), *map(str, e)], None)
    if sprache == "go":
        quelle, programm = ordner / "kizjob.go", ordner / f"kizjob{exe}"
        quelle.write_text(quelltext, encoding="utf-8")
        bauen([pfad, "build", "-o", str(programm), str(quelle)], {"GOCACHE": str(ordner / "gocache"), "GOFLAGS": "-mod=mod"})
        return lambda e: ([str(programm), *map(str, e)], None)
    if sprache == "java":
        quelle = ordner / "Main.java"
        quelle.write_text(quelltext, encoding="utf-8")
        return lambda e: ([pfad, str(quelle), *map(str, e)], None)
    if sprache == "csharp":
        # Dateiprogramm von .NET 10, ohne NativeAOT (das bräuchte Pakete aus dem Netz) und mit leerer Paketquelle: kein Download
        quelle, aus, leer = ordner / "kizjob.cs", ordner / "out", ordner / "keine-pakete"
        leer.mkdir()
        quelle.write_text(quelltext, encoding="utf-8")
        bauen([pfad, "build", str(quelle), "-o", str(aus), "--source", str(leer), "-p:PublishAot=false", "-v:q", "-nologo"],
              {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE": "1",
               # Befund 23.11.2026: ohne diesen Schalter trägt der erste dotnet-Lauf <Wegwerfordner>/.dotnet/tools dauerhaft in
               # den Benutzer-PATH ein (81 tote Einträge); kein Zertifikat im Benutzerspeicher
               "DOTNET_ADD_GLOBAL_TOOLS_TO_PATH": "false", "DOTNET_GENERATE_ASPNET_CERTIFICATE": "false",
               "NUGET_PACKAGES": str(ordner / "nuget"), "DOTNET_CLI_HOME": str(ordner), "APPDATA": str(ordner / "appdata"),
               "LOCALAPPDATA": str(ordner / "local"), "ProgramData": str(ordner / "programdata"),
               # NuGet liest die maschinenweite Konfiguration unter den Programmordnern (nur Systempfade, keine Geheimnisse)
               **{k: os.environ[k] for k in ("ProgramFiles", "ProgramFiles(x86)") if k in os.environ}})
        return lambda e: ([str(aus / f"kizjob{exe}"), *map(str, e)], None)
    raise _Bau(f"keine Rundreise für {sprache}")


__all__ = ["ABWEICHUNG", "AUSGEBER", "ENDUNG", "SPRACHE", "WERKZEUG", "ZIELE", "Hebung", "Programm", "erkennen", "erzeugen",
           "pruefeingaben", "rundreise", "werkzeug", "zwischenform"]
