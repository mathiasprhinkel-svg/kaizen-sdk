# SPDX-License-Identifier: Apache-2.0
"""Strukturiertes KAIZEN: Programme in einer Python-Teilmenge -> KAIZEN-Befehle (ADR-0443, Paket BS).

Owner 2026-09-25: 'für die ganzen beispiele muss der kaizen befehlssatz vermutlich erweitert werden
kontrollstrukturen operatoren unterfunktionen, ...'. Der Befehlssatz bleibt, wie er ist -- eine Stapelmaschine mit
Sprüngen und Speicher reicht; was fehlte, war eine Schreibweise darüber. Die Quelle wird mit Pythons eigenem Parser
gelesen (`ast`), damit Klammern, Vorrang und Einrückung nicht neu erfunden werden müssen; übersetzt wird aber
ausschließlich nach KAIZEN. Das Ergebnis ist ein gewöhnliches KAIZEN-Programm (`.kiz`), das in der VM, als
JavaScript, C, Python oder native EXE läuft.

**Sprache** (was nicht aufgeführt ist, wird mit Zeilennummer abgelehnt):

* ganze Zahlen; `+ - * // % & | ^ << >>`, `-x`, `~x`, `not x`; Vergleiche (auch verkettet über einfache Namen);
  `and`/`or` mit Pythons Kurzschluss und Wert; `a if b else c`. `//` und `%` runden wie C zur Null hin.
* Variablen: global auf Modulebene, lokal in Funktionen (Python-Regeln, `global x` erlaubt).
* Felder auf Modulebene: `name = [0] * N`, `name = [1, 2, 3]` (veränderlich) oder `name = (1, 2, 3)` (Tabelle,
  unveränderlich); Zugriff `name[i]`, `len(name)`, `fuellen(name, wert)`.
* `if/elif/else`, `while` (mit `break`/`continue`), `for i in range(a[, b[, schritt]])` (Schritt konstant),
  `for x in name`, `a, b = b, a`, `+=` und Verwandte.
* Funktionen mit Parametern, Rückgabewert und Rekursion (Rahmenzeiger im Speicher, `CALL`/`RET`).
* Eingebaut: `ein()` `aus(x)` `text("…")` `zahl(x)` `abs(x)` `min(a, b)` `max(a, b)` `zufall(n)` `halt()`.

**Modi** -- die Rahmen aus `zenith.kaizen.rahmen` rufen das Programm je Runde bzw. Bild neu auf; was zwischen den
Aufrufen bleiben soll, trägt der Zustand (alle globalen Zellen außer den Tabellen, automatisch):

* `programm` -- ein Lauf von oben nach unten.
* `konsole` -- Modulebene beim ersten Aufruf, danach `runde()` je Eingabe (`eingabe()`, `runde_nr()`); Ausgabe mit
  `text`/`zahl`, `ende()` beendet.
* `dialog` -- wie `konsole`, aber die Eingabe ist eine Textzeile (`zeile_laenge()`, `zeile(i)`) -- so läuft
  dasselbe Programm im Browser, als EXE und als Python-Skript.
* `leinwand` -- Modulebene beim ersten Bild, danach `bild()` je Takt; Eingaben `taste()`, `maus_x()`, `maus_y()`,
  `klick()`, `takt()`; Zeichnen mit `flaeche`, `rechteck`, `kreis`, `ring`, `linie`, `sektor`, `schrift`,
  `zahl_bei`; `punkte(n)`, `ende()`.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any

from .beispiele import pushn

MODI = ("programm", "konsole", "dialog", "leinwand")

# Speicher: 1 Rahmenzeiger, 2 Rahmenstapel, 3 Zufallszustand, 4-15 Rahmeneingaben, ab 16 globale Zahlen,
# ab 256 Felder, ab ZEILE die Textzeile des Dialogs, ab RAHMEN die Aufrufrahmen der Funktionen.
FP, SP, SAAT = 1, 2, 3
TASTE, MAUS_X, MAUS_Y, KLICK, TAKT, RUNDE, EINGABE, STATUS, PUNKTE, ZEILE_LEN = 4, 5, 6, 7, 8, 9, 10, 11, 12, 13
GLOBAL_START, GLOBAL_ENDE = 16, 256
FELD_START = 256
ZEILE, ZEILE_MAX = 30000, 1024
RAHMEN = 40000

#: Zeichenbefehle der Leinwand (Code, Zahl der Werte) -- dieselbe Tabelle liest der Rahmen
ZEICHNEN = {"flaeche": (1, 3), "rechteck": (2, 5), "kreis": (3, 4), "ring": (4, 5), "linie": (5, 6),
            "sektor": (6, 7), "zahl_bei": (8, 5)}
SCHRIFT = 7          # schrift(x, y, größe, farbe, "Text"): 7, x, y, größe, farbe, länge, zeichen…

_OP = {ast.Add: "ADD", ast.Sub: "SUB", ast.Mult: "MUL", ast.FloorDiv: "DIV", ast.Mod: "MOD", ast.BitAnd: "AND",
       ast.BitOr: "OR", ast.BitXor: "XOR", ast.LShift: "SHL", ast.RShift: "SHR"}
_VERGLEICH = {ast.Eq: "EQ", ast.NotEq: "NE", ast.Lt: "LT", ast.LtE: "LE", ast.Gt: "GT", ast.GtE: "GE"}
_RAHMEN_WERTE = {"taste": TASTE, "maus_x": MAUS_X, "maus_y": MAUS_Y, "klick": KLICK, "takt": TAKT,
                 "runde_nr": RUNDE, "eingabe": EINGABE, "zeile_laenge": ZEILE_LEN}
_MODUS_WERTE = {"programm": set(), "konsole": {"runde_nr", "eingabe"}, "dialog": {"runde_nr", "zeile_laenge"},
                "leinwand": {"taste", "maus_x", "maus_y", "klick", "takt"}}


class StrukturFehler(ValueError):
    """Ein Konstrukt, das die Teilmenge nicht kennt -- mit Zeile."""

    def __init__(self, knoten: Any, text: str) -> None:
        zeile = getattr(knoten, "lineno", None)
        super().__init__(f"Zeile {zeile}: {text}" if zeile else text)


@dataclass
class _Feld:
    name: str
    basis: int
    groesse: int
    werte: list[int] | None      # None: alles 0
    tabelle: bool                # Tupel: unveränderlich, nicht im Zustand


@dataclass
class _Funktion:
    name: str
    parameter: list[str]
    lokale: dict[str, int] = field(default_factory=dict)       # Name -> Platz im Rahmen (ab 1)
    globale: set[str] = field(default_factory=set)


class _Uebersetzer:
    def __init__(self, baum: ast.Module, modus: str, *, python_division: bool = False) -> None:
        if modus not in MODI:
            raise ValueError(f"Modus {modus!r} unbekannt, erwartet einer von {MODI}")
        self.modus = modus
        self.baum = baum
        self.python_division = python_division
        self.code: list[str] = []
        self.marken = 0
        self.globale: dict[str, int] = {}
        self.felder: dict[str, _Feld] = {}
        self.funktionen: dict[str, _Funktion] = {}
        self.fn: _Funktion | None = None
        self.schleifen: list[tuple[str, str]] = []
        self.helfer: set[str] = set()
        self._naechstes_feld = FELD_START

    # ------------------------------------------------------------------ Hilfen
    def marke(self, art: str = "m") -> str:
        self.marken += 1
        return f"_{art}{self.marken}"

    def setze(self, marke: str) -> None:
        self.code.append(f"{marke}:")

    def emit(self, *befehle: str) -> None:
        self.code.extend(befehle)

    def zahl(self, wert: int) -> None:
        self.code.extend(pushn(int(wert)))

    def konstant(self, knoten: ast.expr) -> int:
        """Zur Übersetzungszeit bekannte Zahl: Literal, -Literal, bereits zugewiesene Modulkonstante."""
        if isinstance(knoten, ast.Constant) and isinstance(knoten.value, (bool, int)):
            return int(knoten.value)
        if isinstance(knoten, ast.UnaryOp) and isinstance(knoten.op, ast.USub):
            return -self.konstant(knoten.operand)
        if isinstance(knoten, ast.Name) and knoten.id in self._konstanten:
            return self._konstanten[knoten.id]
        if isinstance(knoten, ast.BinOp) and type(knoten.op) in (ast.Add, ast.Sub, ast.Mult):
            a, b = self.konstant(knoten.left), self.konstant(knoten.right)
            return a + b if isinstance(knoten.op, ast.Add) else (a - b if isinstance(knoten.op, ast.Sub) else a * b)
        raise StrukturFehler(knoten, "hier ist eine Konstante nötig")

    # ------------------------------------------------------------------ Vorlauf: Namen und Felder
    def vorlauf(self) -> None:
        self._konstanten: dict[str, int] = {}
        self._feldknoten: set[int] = set()
        for knoten in ast.walk(self.baum):
            if isinstance(knoten, ast.Assign) and isinstance(knoten.targets[0], ast.Tuple) \
                    and isinstance(knoten.value, ast.Tuple):
                self._feldknoten.add(id(knoten.value))          # a, b = b, a
        zuweisungen: dict[str, int] = {}
        for knoten in ast.walk(self.baum):
            if isinstance(knoten, ast.Assign):
                for ziel in knoten.targets:
                    for n in ast.walk(ziel):
                        if isinstance(n, ast.Name):
                            zuweisungen[n.id] = zuweisungen.get(n.id, 0) + 1
            elif isinstance(knoten, (ast.AugAssign, ast.For)):
                for n in ast.walk(knoten.target):
                    if isinstance(n, ast.Name):
                        zuweisungen[n.id] = zuweisungen.get(n.id, 0) + 2
        for knoten in self.baum.body:
            if isinstance(knoten, ast.FunctionDef):
                if knoten.name in self.funktionen:
                    raise StrukturFehler(knoten, f"Funktion {knoten.name} doppelt")
                a = knoten.args
                if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.posonlyargs or knoten.decorator_list:
                    raise StrukturFehler(knoten, "nur einfache Parameter ohne Vorgaben")
                self.funktionen[knoten.name] = _Funktion(knoten.name, [p.arg for p in a.args])
            elif isinstance(knoten, ast.Assign) and len(knoten.targets) == 1 and isinstance(knoten.targets[0], ast.Name):
                name = knoten.targets[0].id
                if isinstance(knoten.value, (ast.List, ast.Tuple, ast.BinOp)) and self._ist_feld(knoten.value):
                    self._feld_anlegen(name, knoten.value)
                    continue
                if zuweisungen.get(name) == 1:
                    try:
                        self._konstanten[name] = self.konstant(knoten.value)
                    except StrukturFehler:
                        pass
        for knoten in ast.walk(self.baum):
            if isinstance(knoten, (ast.List, ast.Tuple)) and not self._im_feld(knoten):
                if not isinstance(getattr(knoten, "ctx", None), ast.Store):
                    raise StrukturFehler(knoten, "Listen und Tupel nur als Feld auf Modulebene oder beim Tauschen")
        # globale Namen: alles, was auf Modulebene zugewiesen wird oder mit `global` in einer Funktion steht
        namen: list[str] = []
        for knoten in self.baum.body:
            if isinstance(knoten, ast.FunctionDef):
                for n in ast.walk(knoten):
                    if isinstance(n, ast.Global):
                        namen += n.names
                continue
            for n in ast.walk(knoten):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id not in self.felder:
                    namen.append(n.id)
        for name in namen:
            self._global(name)
        for knoten in self.baum.body:
            if isinstance(knoten, ast.FunctionDef):
                self._lokale_bestimmen(knoten)

    def _ist_feld(self, wert: ast.expr) -> bool:
        if isinstance(wert, (ast.List, ast.Tuple)):
            return True
        return (isinstance(wert, ast.BinOp) and isinstance(wert.op, ast.Mult)
                and isinstance(wert.left, ast.List) and len(wert.left.elts) == 1)

    def _im_feld(self, knoten: ast.AST) -> bool:
        return id(knoten) in self._feldknoten

    def _feld_anlegen(self, name: str, wert: ast.expr) -> None:
        if name in self.felder:
            raise StrukturFehler(wert, f"Feld {name} doppelt angelegt")
        if isinstance(wert, (ast.List, ast.Tuple)):
            werte = [self.konstant(e) for e in wert.elts]
            groesse = len(werte)
            tabelle = isinstance(wert, ast.Tuple)
            self._feldknoten.add(id(wert))
        else:
            groesse = self.konstant(wert.right)
            anfang = self.konstant(wert.left.elts[0])
            werte = None if anfang == 0 else [anfang] * groesse
            tabelle = False
            self._feldknoten.add(id(wert.left))
        if not 0 < groesse <= 8192:
            raise StrukturFehler(wert, "Feldgröße 1 bis 8192")
        self.felder[name] = _Feld(name, self._naechstes_feld, groesse, werte, tabelle)
        self._naechstes_feld += groesse
        if self._naechstes_feld > ZEILE:
            raise StrukturFehler(wert, "zu viele Feldzellen")

    def _global(self, name: str) -> int:
        if name in self.felder:
            raise StrukturFehler(None, f"{name} ist ein Feld")
        if name not in self.globale:
            platz = GLOBAL_START + len(self.globale)
            if platz >= GLOBAL_ENDE:
                raise StrukturFehler(None, "mehr als 240 globale Variablen")
            self.globale[name] = platz
        return self.globale[name]

    def _lokale_bestimmen(self, fdef: ast.FunctionDef) -> None:
        f = self.funktionen[fdef.name]
        for n in ast.walk(fdef):
            if isinstance(n, ast.Global):
                f.globale.update(n.names)
            if isinstance(n, ast.FunctionDef) and n is not fdef:
                raise StrukturFehler(n, "keine Funktionen in Funktionen")
        for p in f.parameter:
            f.lokale[p] = len(f.lokale) + 1
        for n in ast.walk(fdef):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id not in f.globale:
                if n.id in self.felder:
                    raise StrukturFehler(n, f"{n.id} ist ein Feld -- Elemente mit {n.id}[i] setzen")
                if n.id not in f.lokale:
                    f.lokale[n.id] = len(f.lokale) + 1

    def _hilfsplatz(self, art: str) -> tuple[str, Any]:
        """Eine versteckte Variable (Schleifengrenze, Zähler) -- lokal in Funktionen, sonst global."""
        name = f"__{art}{self.marken}"
        self.marken += 1
        if self.fn is not None:
            self.fn.lokale[name] = len(self.fn.lokale) + 1
        else:
            self._global(name)
        return name, None

    # ------------------------------------------------------------------ Laden und Speichern
    def lade(self, name: str, knoten: ast.AST) -> None:
        if self.fn is not None and name in self.fn.lokale and name not in self.fn.globale:
            self.emit("LOAD:1")
            self.zahl(self.fn.lokale[name])
            self.emit("ADD", "LOADI")
        elif name in self.globale:
            self.emit(f"LOAD:{self.globale[name]}")
        elif name in self.felder:
            raise StrukturFehler(knoten, f"{name} ist ein Feld -- {name}[i] oder len({name})")
        else:
            raise StrukturFehler(knoten, f"unbekannter Name {name}")

    def speichere(self, name: str, knoten: ast.AST) -> None:
        if self.fn is not None and name in self.fn.lokale and name not in self.fn.globale:
            self.emit("LOAD:1")
            self.zahl(self.fn.lokale[name])
            self.emit("ADD", "STOREI")
        elif name in self.globale:
            self.emit(f"STORE:{self.globale[name]}")
        else:
            raise StrukturFehler(knoten, f"unbekannter Name {name}")

    def feld(self, knoten: ast.expr) -> _Feld:
        if not isinstance(knoten, ast.Name) or knoten.id not in self.felder:
            raise StrukturFehler(knoten, "hier ist ein Feld nötig")
        return self.felder[knoten.id]

    def adresse(self, knoten: ast.Subscript) -> _Feld | None:
        """Adresse von `feld[i]` auf den Stapel. Ein Feld auf Modulebene hat eine feste Basis; ein Parameter, dem
        ein Feld übergeben wurde, trägt seine Basis als Wert (Übergabe als Referenz wie in Python)."""
        if isinstance(knoten.value, ast.Name) and knoten.value.id in self.felder:
            f = self.felder[knoten.value.id]
            self.zahl(f.basis)
        else:
            f = None
            self.ausdruck(knoten.value)
        self.ausdruck(knoten.slice)
        self.emit("ADD")
        return f

    def _boden(self, knoten: ast.AST, *, mod: bool) -> None:
        """ZEN-122 (Owner 05.10. 23:4x/23:5x), nur bei `python_division=True` aufgerufen (QA
        -- global hätte dies Knoten-KIZ, VCA, Beispiele und Werkstatt bitweise verändert): `//` und `%` runden
        wie Python ab (zum Betragskleineren hin rundet nur die VM-eigene DIV/MOD, 'wie C'). Kein neuer Befehl --
        die Anpassung ist aus den vorhandenen DIV/MOD/Vergleichsbefehlen abgesenkt: `q = a DIV b, r = a MOD b`
        (zur Null hin), und wenn `r` nicht null ist und sein Vorzeichen von `b` abweicht, `q -= 1, r += b` (das
        Python-Ergebnis). Erwartet a, b oben auf dem Stapel (b zuletzt); hinterlässt genau einen Wert."""
        ta, _ = self._hilfsplatz("ba")
        tb, _ = self._hilfsplatz("bb")
        tq, _ = self._hilfsplatz("bq")
        tr, _ = self._hilfsplatz("br")
        weiter = self.marke("bfertig")
        self.speichere(tb, knoten)
        self.speichere(ta, knoten)
        self.lade(ta, knoten)
        self.lade(tb, knoten)
        self.emit("DIV")
        self.speichere(tq, knoten)
        self.lade(ta, knoten)
        self.lade(tb, knoten)
        self.emit("MOD")
        self.speichere(tr, knoten)
        self.lade(tr, knoten)
        self.zahl(0)
        self.emit("EQ", f"JNZ:@{weiter}")               # r == 0 -> keine Anpassung
        self.lade(tr, knoten)
        self.zahl(0)
        self.emit("LT")
        self.lade(tb, knoten)
        self.zahl(0)
        self.emit("LT", "NE", f"JZ:@{weiter}")           # Vorzeichen von r und b gleich -> keine Anpassung
        self.lade(tq, knoten)
        self.zahl(1)
        self.emit("SUB")
        self.speichere(tq, knoten)
        self.lade(tr, knoten)
        self.lade(tb, knoten)
        self.emit("ADD")
        self.speichere(tr, knoten)
        self.setze(weiter)
        self.lade(tr if mod else tq, knoten)

    def _abbruch(self) -> None:
        """ZEN-122: `raise`/`assert` brechen das Programm ab. Kein neuer Befehl -- eine Division
        durch Null, denselben Fehler, den jedes der 17 Ziele schon kennt und übereinstimmend
        meldet (ADR-0303, die Randwert-Prüfung in `test_kaizen_semantik_differenz.py` deckt
        'DIV by zero' bereits auf allen Zielen ab). Damit endet ein Beispiel, das in Python wirft,
        auch in der VM mit einem Fehler -- 'die VM rechnet anders' entfällt für genau diesen Fall."""
        self.zahl(1)
        self.zahl(0)
        self.emit("DIV")

    def _potenz(self, knoten: ast.AST) -> None:
        """ZEN-122: `**` mit ganzzahligem Exponenten >= 0 -- kein neuer Befehl, nur `MUL` in einer
        Schleife (Basis hoch Exponent durch wiederholte Multiplikation, Exponent zur Laufzeit, nicht
        nur als Literal). Ein negativer Exponent bricht ab (`_abbruch`) statt ein falsches ganzzahliges
        Ergebnis vorzutäuschen -- Python liefert dort ohnehin eine Gleitkommazahl."""
        tb, _ = self._hilfsplatz("pb")
        te, _ = self._hilfsplatz("pe")
        tr, _ = self._hilfsplatz("pr")
        self.speichere(te, knoten)
        self.speichere(tb, knoten)
        negativ_ok = self.marke("potfg")
        self.lade(te, knoten)
        self.zahl(0)
        self.emit("LT", f"JZ:@{negativ_ok}")
        self._abbruch()
        self.setze(negativ_ok)
        self.zahl(1)
        self.speichere(tr, knoten)
        schleife = self.marke("potf")
        ende = self.marke("potfende")
        self.setze(schleife)
        self.lade(te, knoten)
        self.zahl(0)
        self.emit("GT", f"JZ:@{ende}")
        self.lade(tr, knoten)
        self.lade(tb, knoten)
        self.emit("MUL")
        self.speichere(tr, knoten)
        self.lade(te, knoten)
        self.zahl(1)
        self.emit("SUB")
        self.speichere(te, knoten)
        self.emit(f"JMP:@{schleife}")
        self.setze(ende)
        self.lade(tr, knoten)

    # ------------------------------------------------------------------ Ausdrücke
    def ausdruck(self, k: ast.expr) -> None:
        if isinstance(k, ast.Constant):
            if isinstance(k.value, bool) or isinstance(k.value, int):
                self.zahl(int(k.value))
                return
            raise StrukturFehler(k, "nur ganze Zahlen (Text nur in text(…) und schrift(…))")
        if isinstance(k, ast.Name):
            if k.id in ("True", "False"):
                self.zahl(1 if k.id == "True" else 0)
            elif k.id in self.felder and not (self.fn is not None and k.id in self.fn.lokale):
                self.zahl(self.felder[k.id].basis)        # ein Feld als Wert: seine Basis (Referenz)
            else:
                self.lade(k.id, k)
            return
        if isinstance(k, ast.BinOp):
            if isinstance(k.op, ast.Pow):
                self.ausdruck(k.left)
                self.ausdruck(k.right)
                self._potenz(k)
                return
            if type(k.op) not in _OP:
                raise StrukturFehler(k, "Operator nicht erlaubt (statt / bitte //)")
            self.ausdruck(k.left)
            self.ausdruck(k.right)
            if isinstance(k.op, (ast.FloorDiv, ast.Mod)) and self.python_division:
                self._boden(k, mod=isinstance(k.op, ast.Mod))
            else:
                self.emit(_OP[type(k.op)])
            return
        if isinstance(k, ast.UnaryOp):
            self.ausdruck(k.operand)
            if isinstance(k.op, ast.USub):
                self.emit("NEG")
            elif isinstance(k.op, ast.Not):
                self.emit("PUSHI:0", "EQ")
            elif isinstance(k.op, ast.Invert):
                self.emit("NOT")
            return
        if isinstance(k, ast.Compare):
            teile = [k.left, *k.comparators]
            # die mittleren Teile werden zweimal ausgewertet -- erlaubt, solange sie nichts aufrufen
            if len(teile) > 2 and any(isinstance(n, ast.Call) for t in teile[1:-1] for n in ast.walk(t)):
                raise StrukturFehler(k, "verkettete Vergleiche: in der Mitte kein Aufruf")
            ende = self.marke()
            for i, op in enumerate(k.ops):
                if type(op) not in _VERGLEICH:
                    raise StrukturFehler(k, "Vergleich nicht erlaubt")
                self.ausdruck(teile[i])
                self.ausdruck(teile[i + 1])
                self.emit(_VERGLEICH[type(op)])
                if i < len(k.ops) - 1:
                    self.emit("DUP", f"JZ:@{ende}", "POP")
            self.setze(ende)
            return
        if isinstance(k, ast.BoolOp):
            ende = self.marke()
            for i, wert in enumerate(k.values):
                self.ausdruck(wert)
                if i < len(k.values) - 1:
                    self.emit("DUP", (f"JZ:@{ende}" if isinstance(k.op, ast.And) else f"JNZ:@{ende}"), "POP")
            self.setze(ende)
            return
        if isinstance(k, ast.IfExp):
            sonst, ende = self.marke(), self.marke()
            self.ausdruck(k.test)
            self.emit(f"JZ:@{sonst}")
            self.ausdruck(k.body)
            self.emit(f"JMP:@{ende}")
            self.setze(sonst)
            self.ausdruck(k.orelse)
            self.setze(ende)
            return
        if isinstance(k, ast.Subscript):
            self.adresse(k)
            self.emit("LOADI")
            return
        if isinstance(k, ast.Call):
            if not self.aufruf(k):
                raise StrukturFehler(k, f"{self._name(k)}(…) liefert keinen Wert")
            return
        raise StrukturFehler(k, f"Ausdruck {type(k).__name__} nicht erlaubt")

    def _name(self, k: ast.Call) -> str:
        if not isinstance(k.func, ast.Name):
            raise StrukturFehler(k, "nur einfache Funktionsnamen")
        if k.keywords:
            raise StrukturFehler(k, "keine Schlüsselwort-Argumente")
        return k.func.id

    def _argumente(self, k: ast.Call, anzahl: int) -> None:
        if len(k.args) != anzahl:
            raise StrukturFehler(k, f"{self._name(k)} erwartet {anzahl} Argument(e)")
        for a in k.args:
            self.ausdruck(a)

    def aufruf(self, k: ast.Call) -> bool:
        """Übersetzt den Aufruf; True, wenn danach ein Wert auf dem Stapel liegt."""
        name = self._name(k)
        if name in self.funktionen:
            f = self.funktionen[name]
            self._argumente(k, len(f.parameter))
            self.emit(f"CALL:@f_{name}")
            return True
        if name in _RAHMEN_WERTE:
            if name not in _MODUS_WERTE[self.modus]:
                raise StrukturFehler(k, f"{name}() gibt es nur im passenden Modus, nicht in {self.modus!r}")
            self._argumente(k, 0)
            self.emit(f"LOAD:{_RAHMEN_WERTE[name]}")
            return True
        if name == "ein":
            if self.modus != "programm":
                raise StrukturFehler(k, "ein() nur im Modus programm -- sonst liefert der Rahmen die Eingaben")
            self._argumente(k, 0)
            self.emit("IN")
            return True
        if name == "aus":
            self._argumente(k, 1)
            self.emit("OUT")
            return False
        if name == "text":
            if len(k.args) != 1 or not isinstance(k.args[0], ast.Constant) or not isinstance(k.args[0].value, str):
                raise StrukturFehler(k, 'text("…") erwartet genau eine Zeichenkette')
            for zeichen in k.args[0].value:
                self.zahl(ord(zeichen))
                self.emit("OUT")
            return False
        if name == "zahl":
            self._argumente(k, 1)
            self.helfer.add("zahl")
            self.emit("CALL:@_zahl")
            return False
        if name == "abs":
            self._argumente(k, 1)
            weiter = self.marke()
            self.emit("DUP", "PUSHI:0", "LT", f"JZ:@{weiter}", "NEG")
            self.setze(weiter)
            return True
        if name in ("min", "max"):
            self._argumente(k, 2)
            b, ende = self.marke(), self.marke()
            self.emit("OVER", "OVER", "LT" if name == "min" else "GT", f"JZ:@{b}", "POP", f"JMP:@{ende}")
            self.setze(b)
            self.emit("SWAP", "POP")
            self.setze(ende)
            return True
        if name == "len":
            if len(k.args) != 1:
                raise StrukturFehler(k, "len erwartet ein Feld")
            self.zahl(self.feld(k.args[0]).groesse)
            return True
        if name == "zufall":
            self._argumente(k, 1)
            # lineare Kongruenz (glibc-Konstanten), Zustand in Zelle 3 -- der Rahmen setzt je Runde einen neuen Keim
            self.emit(f"LOAD:{SAAT}")
            self.zahl(1103515245)
            self.emit("MUL")
            self.zahl(12345)
            self.emit("ADD")
            self.zahl(2147483648)
            self.emit("MOD", "DUP", f"STORE:{SAAT}", "PUSHI:16", "SHR", "SWAP", "MOD")
            return True
        if name == "fuellen":
            if len(k.args) != 2:
                raise StrukturFehler(k, "fuellen(feld, wert)")
            f = self.feld(k.args[0])
            if f.tabelle:
                raise StrukturFehler(k, f"{f.name} ist eine Tabelle und unveränderlich")
            zaehler, _ = self._hilfsplatz("i")
            anfang, ende = self.marke(), self.marke()
            self.zahl(0)
            self.speichere(zaehler, k)
            self.setze(anfang)
            self.lade(zaehler, k)
            self.zahl(f.groesse)
            self.emit("LT", f"JZ:@{ende}")
            self.ausdruck(k.args[1])
            self.zahl(f.basis)
            self.lade(zaehler, k)
            self.emit("ADD", "STOREI")
            self.lade(zaehler, k)
            self.emit("PUSHI:1", "ADD")
            self.speichere(zaehler, k)
            self.emit(f"JMP:@{anfang}")
            self.setze(ende)
            return False
        if name == "halt":
            self._argumente(k, 0)
            self.emit("HALT")
            return False
        if name == "zeile":
            if self.modus != "dialog":
                raise StrukturFehler(k, "zeile(i) nur im Modus dialog")
            self.zahl(ZEILE)
            self._argumente(k, 1)
            self.emit("ADD", "LOADI")
            return True
        if name == "ende":
            if self.modus == "programm":
                raise StrukturFehler(k, "ende() nur in konsole, dialog und leinwand")
            self._argumente(k, 0)
            self.emit("PUSHI:1", f"STORE:{STATUS}")
            return False
        if name == "punkte":
            if self.modus != "leinwand":
                raise StrukturFehler(k, "punkte(n) nur im Modus leinwand")
            self._argumente(k, 1)
            self.emit(f"STORE:{PUNKTE}")
            return False
        if name in ZEICHNEN or name == "schrift":
            if self.modus != "leinwand":
                raise StrukturFehler(k, f"{name}(…) nur im Modus leinwand")
            if name == "schrift":
                if len(k.args) != 5 or not isinstance(k.args[4], ast.Constant) or not isinstance(k.args[4].value, str):
                    raise StrukturFehler(k, 'schrift(x, y, groesse, farbe, "Text")')
                self.zahl(SCHRIFT)
                self.emit("OUT")
                for a in k.args[:4]:
                    self.ausdruck(a)
                    self.emit("OUT")
                inhalt = k.args[4].value
                self.zahl(len(inhalt))
                self.emit("OUT")
                for zeichen in inhalt:
                    self.zahl(ord(zeichen))
                    self.emit("OUT")
                return False
            code, anzahl = ZEICHNEN[name]
            if len(k.args) != anzahl:
                raise StrukturFehler(k, f"{name} erwartet {anzahl} Werte")
            self.zahl(code)
            self.emit("OUT")
            for a in k.args:
                self.ausdruck(a)
                self.emit("OUT")
            return False
        raise StrukturFehler(k, f"unbekannte Funktion {name}")

    # ------------------------------------------------------------------ Anweisungen
    def block(self, anweisungen: list[ast.stmt]) -> None:
        for a in anweisungen:
            self.anweisung(a)

    def anweisung(self, a: ast.stmt) -> None:
        if isinstance(a, ast.Assign):
            if len(a.targets) != 1:
                raise StrukturFehler(a, "nur ein Ziel je Zuweisung")
            ziel = a.targets[0]
            if self.fn is None and isinstance(ziel, ast.Name) and ziel.id in self.felder:
                return                         # Felddeklaration -- angelegt im Vorlauf
            if isinstance(ziel, ast.Tuple):
                if not isinstance(a.value, ast.Tuple) or len(a.value.elts) != len(ziel.elts):
                    raise StrukturFehler(a, "Tauschen nur Tupel gegen Tupel gleicher Länge")
                for w in a.value.elts:
                    self.ausdruck(w)
                for z in reversed(ziel.elts):
                    self._ablegen(z)
                return
            self.ausdruck(a.value)
            self._ablegen(ziel)
            return
        if isinstance(a, ast.AugAssign):
            if type(a.op) not in _OP and not isinstance(a.op, ast.Pow):
                raise StrukturFehler(a, "Operator nicht erlaubt")
            if isinstance(a.target, ast.Name):
                self.lade(a.target.id, a)
                self.ausdruck(a.value)
                if isinstance(a.op, (ast.FloorDiv, ast.Mod)) and self.python_division:
                    self._boden(a, mod=isinstance(a.op, ast.Mod))
                elif isinstance(a.op, ast.Pow):
                    self._potenz(a)
                else:
                    self.emit(_OP[type(a.op)])
                self.speichere(a.target.id, a)
            elif isinstance(a.target, ast.Subscript):
                f = self.adresse(a.target)
                if f is not None and f.tabelle:
                    raise StrukturFehler(a, f"{f.name} ist eine Tabelle und unveränderlich")
                self.emit("DUP", "LOADI")
                self.ausdruck(a.value)
                if isinstance(a.op, (ast.FloorDiv, ast.Mod)) and self.python_division:
                    self._boden(a, mod=isinstance(a.op, ast.Mod))
                elif isinstance(a.op, ast.Pow):
                    self._potenz(a)
                else:
                    self.emit(_OP[type(a.op)])
                self.emit("SWAP", "STOREI")
            else:
                raise StrukturFehler(a, "Ziel nicht erlaubt")
            return
        if isinstance(a, ast.Expr):
            if isinstance(a.value, ast.Constant) and isinstance(a.value.value, str):
                return                         # Dokumentationstext
            if not isinstance(a.value, ast.Call):
                raise StrukturFehler(a, "nur Aufrufe als Anweisung")
            if self.aufruf(a.value):
                self.emit("POP")
            return
        if isinstance(a, ast.If):
            sonst, ende = self.marke(), self.marke()
            self.ausdruck(a.test)
            self.emit(f"JZ:@{sonst}")
            self.block(a.body)
            if a.orelse:
                self.emit(f"JMP:@{ende}")
            self.setze(sonst)
            if a.orelse:
                self.block(a.orelse)
                self.setze(ende)
            return
        if isinstance(a, ast.While):
            if a.orelse:
                raise StrukturFehler(a, "while … else nicht erlaubt")
            anfang, ende = self.marke(), self.marke()
            self.setze(anfang)
            immer = isinstance(a.test, ast.Constant) and a.test.value is True
            if not immer:
                self.ausdruck(a.test)
                self.emit(f"JZ:@{ende}")
            self.schleifen.append((anfang, ende))
            self.block(a.body)
            self.schleifen.pop()
            self.emit(f"JMP:@{anfang}")
            self.setze(ende)
            return
        if isinstance(a, ast.For):
            self._for(a)
            return
        if isinstance(a, ast.Break):
            if not self.schleifen:
                raise StrukturFehler(a, "break außerhalb einer Schleife")
            self.emit(f"JMP:@{self.schleifen[-1][1]}")
            return
        if isinstance(a, ast.Continue):
            if not self.schleifen:
                raise StrukturFehler(a, "continue außerhalb einer Schleife")
            self.emit(f"JMP:@{self.schleifen[-1][0]}")
            return
        if isinstance(a, ast.Return):
            if self.fn is None:
                raise StrukturFehler(a, "return nur in Funktionen")
            if a.value is None:
                self.zahl(0)
            else:
                self.ausdruck(a.value)
            self._ruecksprung()
            return
        if isinstance(a, (ast.Pass, ast.Global)):
            return
        if isinstance(a, ast.Assert):
            # ZEN-122: `assert` bricht ab (`_abbruch`), wenn die Bedingung falsch ist -- dieselbe
            # Division durch Null wie bei `raise`, kein eigener Fehlercode (siehe `_abbruch`).
            self.ausdruck(a.test)
            weiter = self.marke("assertok")
            self.emit(f"JNZ:@{weiter}")
            self._abbruch()
            self.setze(weiter)
            return
        if isinstance(a, ast.Raise):
            # ZEN-122: `raise` bricht immer ab -- Ausnahmeart und -text spielen für die VM keine
            # Rolle (sie kennt keine Ausnahmen), nur dass ein Beispiel, das in Python wirft, auch
            # hier mit einem Fehler endet.
            self._abbruch()
            return
        if isinstance(a, ast.FunctionDef):
            raise StrukturFehler(a, "Funktionen nur auf Modulebene")
        raise StrukturFehler(a, f"Anweisung {type(a).__name__} nicht erlaubt")

    def _ablegen(self, ziel: ast.expr) -> None:
        """Wert oben auf dem Stapel nach `ziel`."""
        if isinstance(ziel, ast.Name):
            self.speichere(ziel.id, ziel)
        elif isinstance(ziel, ast.Subscript):
            f = self.adresse(ziel)
            if f is not None and f.tabelle:
                raise StrukturFehler(ziel, f"{f.name} ist eine Tabelle und unveränderlich")
            self.emit("STOREI")
        else:
            raise StrukturFehler(ziel, "Ziel nicht erlaubt")

    def _for(self, a: ast.For) -> None:
        if a.orelse:
            raise StrukturFehler(a, "for … else nicht erlaubt")
        if not isinstance(a.target, ast.Name):
            raise StrukturFehler(a, "Schleifenvariable muss ein Name sein")
        it = a.iter
        zaehler, _ = self._hilfsplatz("z")
        grenze, _ = self._hilfsplatz("g")
        feld = None
        if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range":
            args = it.args
            if not 1 <= len(args) <= 3 or it.keywords:
                raise StrukturFehler(a, "range(a[, b[, schritt]])")
            schritt = self.konstant(args[2]) if len(args) == 3 else 1
            if schritt == 0:
                raise StrukturFehler(a, "Schritt 0")
            if len(args) == 1:
                self.zahl(0)
            else:
                self.ausdruck(args[0])
            self.speichere(zaehler, a)
            self.ausdruck(args[1] if len(args) > 1 else args[0])
            self.speichere(grenze, a)
        elif isinstance(it, ast.Name) and it.id in self.felder:
            feld = self.felder[it.id]
            schritt = 1
            self.zahl(0)
            self.speichere(zaehler, a)
            self.zahl(feld.groesse)
            self.speichere(grenze, a)
        else:
            raise StrukturFehler(a, "for nur über range(…) oder ein Feld")
        anfang, weiter, ende = self.marke(), self.marke(), self.marke()
        self.setze(anfang)
        self.lade(zaehler, a)
        self.lade(grenze, a)
        self.emit("LT" if schritt > 0 else "GT", f"JZ:@{ende}")
        if feld is None:
            self.lade(zaehler, a)
        else:
            self.zahl(feld.basis)
            self.lade(zaehler, a)
            self.emit("ADD", "LOADI")
        self.speichere(a.target.id, a)
        self.schleifen.append((weiter, ende))
        self.block(a.body)
        self.schleifen.pop()
        self.setze(weiter)
        self.lade(zaehler, a)
        self.zahl(schritt)
        self.emit("ADD")
        self.speichere(zaehler, a)
        self.emit(f"JMP:@{anfang}")
        self.setze(ende)

    def _ruecksprung(self) -> None:
        # SP = FP; FP = mem[FP]; RET -- der Rückgabewert bleibt auf dem Stapel
        self.emit(f"LOAD:{FP}", f"STORE:{SP}", f"LOAD:{FP}", "LOADI", f"STORE:{FP}", "RET")

    def funktion(self, fdef: ast.FunctionDef) -> None:
        f = self.funktionen[fdef.name]
        self.fn = f
        self.setze(f"f_{fdef.name}")
        platz_index = len(self.code)
        self.block(fdef.body)
        self.zahl(0)
        self._ruecksprung()
        # der Prolog steht erst fest, wenn alle Hilfsplätze bekannt sind
        prolog = [f"LOAD:{FP}", f"LOAD:{SP}", "STOREI", f"LOAD:{SP}", f"STORE:{FP}", f"LOAD:{SP}"]
        prolog += pushn(1 + len(f.lokale)) + ["ADD", f"STORE:{SP}"]
        for p in reversed(f.parameter):
            prolog += [f"LOAD:{FP}"] + pushn(f.lokale[p]) + ["ADD", "STOREI"]
        self.code[platz_index:platz_index] = prolog
        self.fn = None

    # ------------------------------------------------------------------ Laufzeithilfen und Rahmen
    def _hilfen(self) -> None:
        if "zahl" in self.helfer:
            # C437 (07.10.): das alte NEG hier machte aus n den vermeintlichen Betrag --
            # bei INT64_MIN passt der Betrag (2^63) nicht in 64 Bit, NEG läuft nach ADR-0303
            # auf INT64_MIN selbst zurück (weiter negativ). Die Ziffernschleife rechnete dann
            # MOD/DIV auf einem noch negativen Wert, jede Ziffer kam negativ heraus -- Zeichensalat.
            # Fix: n bleibt bei negativen Zahlen die ganze Schleife über negativ (MOD/DIV sind dafür
            # sicher, siehe `_boden`/C436), nur jede einzelne Ziffer (immer -9..9, nie INT64_MIN) wird
            # vor der Ausgabe betragsmaessig genommen. Der Sentinel wechselt von -1 auf -99, weil -1
            # bei negativen Zahlen eine echte Ziffer sein kann (z. B. -21 MOD 10 == -1) und sonst mit
            # dem Schleifenende verwechselt würde.
            self.code += ["_zahl:", "DUP", "PUSHI:0", "LT", "JZ:@_zahl_pos", "PUSHI:45", "OUT", "_zahl_pos:",
                          *pushn(-99), "SWAP", "_zahl_zer:", "DUP", "PUSHI:10", "MOD", "SWAP", "PUSHI:10", "DIV",
                          "DUP", "JNZ:@_zahl_zer", "POP", "_zahl_aus:", "DUP", *pushn(-99), "EQ", "JNZ:@_zahl_ende",
                          "DUP", "PUSHI:0", "LT", "JZ:@_zahl_dpos", "NEG", "_zahl_dpos:",
                          "PUSHI:48", "ADD", "OUT", "JMP:@_zahl_aus", "_zahl_ende:", "POP", "RET"]

    def _zustandsbereich(self) -> list[tuple[int, int]]:
        """(Anfang, Zahl) der Zellen, die zwischen den Aufrufen bleiben: Zufallszustand, globale Zahlen,
        veränderliche Felder -- nicht die Tabellen."""
        bereiche = [(SAAT, 1)]
        if self.globale:
            bereiche.append((GLOBAL_START, len(self.globale)))
        for f in sorted(self.felder.values(), key=lambda x: x.basis):
            if not f.tabelle:
                bereiche.append((f.basis, f.groesse))
        return bereiche

    def zustand_groesse(self) -> int:
        return sum(n for _, n in self._zustandsbereich())

    def _felder_initialisieren(self, nur_tabellen: bool) -> None:
        for f in self.felder.values():
            if f.werte is None or (nur_tabellen and not f.tabelle):
                continue
            for i, w in enumerate(f.werte):
                if w:
                    self.zahl(w)
                    self.zahl(f.basis + i)
                    self.emit("STOREI")

    def _schleife_zellen(self, anfang: int, anzahl: int, lesen: bool) -> None:
        """Zellen [anfang, anfang+anzahl) aus der Eingabe lesen oder ausgeben -- Zähler in Zelle 14."""
        oben, ende = self.marke(), self.marke()
        self.zahl(anfang)
        self.emit("STORE:14")
        self.setze(oben)
        self.emit("LOAD:14")
        self.zahl(anfang + anzahl)
        self.emit("LT", f"JZ:@{ende}")
        if lesen:
            self.emit("IN", "LOAD:14", "STOREI")
        else:
            self.emit("LOAD:14", "LOADI", "OUT")
        self.emit("LOAD:14", "PUSHI:1", "ADD", "STORE:14", f"JMP:@{oben}")
        self.setze(ende)

    def uebersetzen(self) -> list[str]:
        self.vorlauf()
        haupt = [k for k in self.baum.body if not isinstance(k, ast.FunctionDef)]
        # Rahmenstapel
        self.zahl(RAHMEN)
        self.emit(f"STORE:{SP}", "PUSHI:0", f"STORE:{FP}")
        if self.modus == "programm":
            self._felder_initialisieren(nur_tabellen=False)
            self.block(haupt)
            self.emit("HALT")
        else:
            self._rahmen_lauf(haupt)
        for knoten in self.baum.body:
            if isinstance(knoten, ast.FunctionDef):
                self.funktion(knoten)
        self._hilfen()
        return self.code

    def _rahmen_lauf(self, haupt: list[ast.stmt]) -> None:
        m = self.modus
        handler = {"konsole": "runde", "dialog": "runde", "leinwand": "bild"}[m]
        if handler not in self.funktionen or self.funktionen[handler].parameter:
            raise StrukturFehler(None, f"Modus {m!r} braucht eine Funktion {handler}() ohne Parameter")
        # Eingaben lesen
        if m == "konsole":
            self.emit(f"IN", f"STORE:{EINGABE}", "IN", f"STORE:{RUNDE}", "IN", "STORE:15")
        elif m == "dialog":
            self.emit("IN", f"STORE:{RUNDE}", "IN", "STORE:15", "IN", f"STORE:{ZEILE_LEN}")
            oben, ende = self.marke(), self.marke()
            self.emit("PUSHI:0", "STORE:14")
            self.setze(oben)
            self.emit("LOAD:14", f"LOAD:{ZEILE_LEN}", "LT", f"JZ:@{ende}", "IN")
            self.zahl(ZEILE)
            self.emit("LOAD:14", "ADD", "STOREI", "LOAD:14", "PUSHI:1", "ADD", "STORE:14", f"JMP:@{oben}")
            self.setze(ende)
        else:
            for platz in (TASTE, MAUS_X, MAUS_Y, KLICK, TAKT):
                self.emit("IN", f"STORE:{platz}")
            self.emit("IN", "STORE:15")
        # Zustand: n == 0 -> erster Aufruf (Modulebene), sonst die Zellen zurücklesen
        erst, weiter = self.marke(), self.marke()
        self.emit("IN", f"JZ:@{erst}")
        platzhalter = len(self.code)            # Rücklesen: erst am Ende, wenn alle globalen Zellen feststehen
        self._felder_initialisieren(nur_tabellen=True)
        # der Keim des Rahmens mischt jede Runde neu mit
        self.emit(f"LOAD:{SAAT}", "LOAD:15", "XOR")
        self.zahl(2147483648)
        self.emit("MOD", f"STORE:{SAAT}")
        self.emit(f"JMP:@{weiter}")
        self.setze(erst)
        self.emit("LOAD:15", f"STORE:{SAAT}")
        self._felder_initialisieren(nur_tabellen=False)
        self.block(haupt)
        self.setze(weiter)
        self.emit("PUSHI:0", f"STORE:{STATUS}")
        self.emit(f"CALL:@f_{handler}", "POP")
        if m == "leinwand":
            self.emit("PUSHI:0", "OUT", f"LOAD:{PUNKTE}", "OUT")
        else:
            self.zahl(-1)
            self.emit("OUT")
        self.emit(f"LOAD:{STATUS}", "OUT")
        self.zahl(self.zustand_groesse())
        self.emit("OUT")
        for anfang, anzahl in self._zustandsbereich():
            self._schleife_zellen(anfang, anzahl, lesen=False)
        self.emit("HALT")
        rest, self.code = self.code[platzhalter:], self.code[:platzhalter]
        for anfang, anzahl in self._zustandsbereich():
            self._schleife_zellen(anfang, anzahl, lesen=True)
        self.code += rest


def uebersetzen(quelle: str, modus: str = "programm", *, python_division: bool = False) -> list[str]:
    """Quelle (Python-Teilmenge) -> KAIZEN-Assembler mit Marken (Eingabe für `beispiele.uebersetzen`).

    ZEN-122-Nachtrag (QA): `python_division` ist bewusst ausgeschaltet vorgegeben.
    Ohne sie rechnen `//`/`%` wie die VM-eigenen DIV/MOD-Befehle (zur Null hin, 'wie C') -- bitgleich zu
    jedem vorhandenen, eingecheckten Programm (Knoten-KIZ, VCA, Beispiele, Werkstatt). Nur wer ausdrücklich
    Gleichheit mit Python verlangt (die ZENITH-KAIZEN-Bibliothek, `zenith_bibliothek.py`), setzt sie auf
    True und bekommt `_boden`s Python-Rundung."""
    try:
        baum = ast.parse(quelle)
    except SyntaxError as fehler:
        raise StrukturFehler(None, f"Zeile {fehler.lineno}: {fehler.msg}") from fehler
    return _Uebersetzer(baum, modus, python_division=python_division).uebersetzen()


def befehle(quelle: str, modus: str = "programm", *, python_division: bool = False) -> list[str]:
    """Quelle -> fertige KAIZEN-Instruktionen (Marken aufgelöst)."""
    from .isa_v5 import assemble_v5

    return assemble_v5(uebersetzen(quelle, modus, python_division=python_division))


# ---------------------------------------------------------------------- Gegenprobe mit echtem Python

class _KZ:
    """Division wie C (zur Null hin) -- so rechnet die KAIZEN-VM."""


def _div(a: int, b: int) -> int:
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def _mod(a: int, b: int) -> int:
    return a - _div(a, b) * b


class _CDivision(ast.NodeTransformer):
    def visit_BinOp(self, k: ast.BinOp) -> ast.AST:
        self.generic_visit(k)
        if isinstance(k.op, (ast.FloorDiv, ast.Mod)):
            name = "_div" if isinstance(k.op, ast.FloorDiv) else "_mod"
            return ast.copy_location(ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=[k.left, k.right],
                                              keywords=[]), k)
        return k

    def visit_AugAssign(self, k: ast.AugAssign) -> ast.AST:
        self.generic_visit(k)
        if isinstance(k.op, (ast.FloorDiv, ast.Mod)):
            lesen = ast.copy_location(type(k.target)(**{f: getattr(k.target, f) for f in k.target._fields}), k)
            lesen.ctx = ast.Load()
            name = "_div" if isinstance(k.op, ast.FloorDiv) else "_mod"
            wert = ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=[lesen, k.value], keywords=[])
            return ast.copy_location(ast.Assign(targets=[k.target], value=wert), k)
        return k


def gegenprobe(quelle: str, eingaben: list[int] | tuple[int, ...] = (), *, python_division: bool = False) -> list[int]:
    """Das Programm (Modus `programm`) mit echtem Python ausführen -- die unabhängige Seite der Prüfung.

    ZEN-122, Nachtrag QA: `_boden` (Python-Rundung von `//`/`%`) ist im Übersetzer
    ein ausdrücklicher Modus (`python_division=True`), vorgegeben aus ist er False -- bitgleich zu
    Knoten-KIZ, VCA, Beispielen und Werkstatt. Diese Gegenprobe muss denselben Modus spiegeln: ohne ihn
    (vorgegeben) rechnet sie `//`/`%` über `_CDivision` wie C (zur Null hin, wie die VM-eigenen DIV/MOD-
    Befehle ohne `_boden`); mit `python_division=True` laufen Pythons eigene Operatoren (wie `_boden` es
    übersetzt). `_div`/`_mod` bleiben außerdem für `zufall()` unten (das VM-eigene SAAT rechnet immer
    mit der VM-Opcode-MOD, unabhängig vom Modus)."""
    baum = ast.parse(quelle)
    if not python_division:
        baum = _CDivision().visit(baum)
    ast.fix_missing_locations(baum)
    ausgabe: list[int] = []
    rest = list(eingaben)
    saat = [0]

    def zufall(n: int) -> int:
        saat[0] = (saat[0] * 1103515245 + 12345) % 2147483648
        return _mod(saat[0] >> 16, n)

    def zahl(x: int) -> None:
        ausgabe.extend(ord(c) for c in str(int(x)))

    def fuellen(feld: list[int], wert: int) -> None:
        for i in range(len(feld)):
            feld[i] = wert

    umgebung = {"__builtins__": {"range": range, "len": len, "abs": abs, "min": min, "max": max,
                                 "True": True, "False": False},
                "ein": lambda: rest.pop(0), "aus": lambda x: ausgabe.append(int(x)),
                "text": lambda s: ausgabe.extend(ord(c) for c in s), "zahl": zahl, "zufall": zufall,
                "fuellen": fuellen, "_div": _div, "_mod": _mod}
    exec(compile(baum, "<kaizen-s>", "exec"), umgebung)
    return ausgabe


__all__ = ["MODI", "StrukturFehler", "ZEICHNEN", "befehle", "gegenprobe", "uebersetzen"]
