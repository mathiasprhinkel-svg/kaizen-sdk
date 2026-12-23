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
* Eingebaut: `ein()` `aus(x)` `text("…")` `zahl(x)` `abs(x)` `min(a, b)` `max(a, b)` `zufall(n)` `halt()`;
  `int(x)` (x selbst) und `bool(x)` (x != 0) mit genau einem Argument.

**Modi** -- die Rahmen aus `kaizen.rahmen` rufen das Programm je Runde bzw. Bild neu auf; was zwischen den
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
import struct
from dataclasses import dataclass, field
from typing import Any

from .ausnahmen import CODE_ADRESSE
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
#: Listen im Heap (Modus `listen=True`, Owner-Auftrag 13.12.2026 11:1x): Zellen [LISTEN_BASIS, LISTEN_ENDE) -- derselbe
#: Bereich, den die v6-VM für ALLOC vorsieht (codec_v6.HEAP_BASE), aber ohne neue Befehle: der Übersetzer vergibt ihn
#: selbst (Zeiger in einer globalen Zelle, nur wachsend). Eine Liste ist ein Zeiger p auf das erste Element, die Länge
#: steht in p-1 -- so bleibt `x[i]` dieselbe Adressrechnung p+i wie bei einem übergebenen Feld.
LISTEN_BASIS, LISTEN_ENDE = 16384, ZEILE
_LISTEN_ZEIGER = "__listen_zeiger"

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

# ---------------------------------------------------------------------- Modus ausnahmen (try/except/finally, with)
# Owner 22.12.2026 22:2x („ja“ zum Umbau des Übersetzers auf TRY/ENDTRY/THROW, ohne neue Befehle). Jede Python-Klasse
# bekommt einen festen Code für THROW; die Reihenfolge der Liste ist Teil des Formats und wird nie umgestellt, nur ergänzt.
# ZeroDivisionError trägt den Code der VM für die Division durch null (`ausnahmen.CODE_DIVISION`), so fängt
# `except ZeroDivisionError` auch das DIV/MOD/FDIV der Maschine. Alles, dessen Python-Art der Übersetzer nicht kennt
# (Abbruch einer Laufzeithilfe, voller Listenbereich, Fehlercodes -2/-3 der Maschine), ist „unbestimmt“: das fangen nur
# `except:`, `except Exception` und `except BaseException`. Steht im selben Programm ein Handler für eine bestimmte Art und
# eine unbestimmte Quelle, lehnt der Übersetzer ab -- lieber eine Funktion weniger als eine falsche.
AUSNAHME_KLASSEN: tuple[str, ...] = (
    "BaseException", "Exception", "ArithmeticError", "AssertionError", "AttributeError", "BufferError", "EOFError",
    "FloatingPointError", "GeneratorExit", "ImportError", "IndexError", "KeyError", "KeyboardInterrupt", "LookupError",
    "MemoryError", "ModuleNotFoundError", "NameError", "NotImplementedError", "OSError", "OverflowError", "RecursionError",
    "ReferenceError", "RuntimeError", "StopIteration", "StopAsyncIteration", "SyntaxError", "IndentationError", "TabError",
    "SystemError", "SystemExit", "TypeError", "UnboundLocalError", "UnicodeError", "UnicodeDecodeError",
    "UnicodeEncodeError", "UnicodeTranslateError", "ValueError", "ConnectionError", "BlockingIOError",
    "ChildProcessError", "BrokenPipeError", "ConnectionAbortedError", "ConnectionRefusedError", "ConnectionResetError",
    "FileExistsError", "FileNotFoundError", "InterruptedError", "IsADirectoryError", "NotADirectoryError",
    "PermissionError", "ProcessLookupError", "TimeoutError")
AUSNAHME_BASIS = 100          #: Code der ersten Klasse der Liste
CODE_UNBESTIMMT = 99          #: Abbruch ohne bekannte Python-Art
#: Was CODE_UNBESTIMMT in Python ist: die Laufzeithilfe `fehler` wirft je Aufrufstelle TypeError oder ValueError (die
#: übrigen Abbrüche tragen ihre Art). Ein except, das beide fängt, fängt ihn exakt; eines, das keine fängt, lässt ihn
#: exakt durch; eines mit genau einer der beiden ist nicht bestimmbar.
UNBESTIMMT_ARTEN = ("TypeError", "ValueError")

#: Zeit und Zufall über den Wirtskatalog (kaizen.fremd, Kennungen 19-21; Owner-Freigabe der Fähigkeiten 20.12.2026 19:36
#: MEZ, Übersetzer Owner 22.12.2026 22:2x): nur die Formen, deren Wert Python genau so liefert -- ganze Millisekunden der
#: Weltzeit, ganze Mikrosekunden einer monotonen Uhr, k <= 63 gleichverteilte Bit. `time.time()`, `perf_counter()` und
#: `monotonic()` liefern Gleitkomma mit feinerer Auflösung: nicht abgebildet. Nur mit Zulassung (`dienste`).
WIRT_FORMEN = {("time", "time_ns", 1_000_000): (19, "zeit"), ("time", "perf_counter_ns", 1000): (20, "zeit")}


def wirt_form(k: ast.expr) -> tuple[int, str, int | None] | None:
    """(Kennung, Fähigkeit, Maske) einer abbildbaren Zeit-/Zufallsform, sonst None."""
    if (isinstance(k, ast.BinOp) and isinstance(k.op, ast.FloorDiv) and isinstance(k.left, ast.Call)
            and not k.left.args and not k.left.keywords and isinstance(k.left.func, ast.Attribute)
            and isinstance(k.left.func.value, ast.Name) and isinstance(k.right, ast.Constant)
            and type(k.right.value) is int):
        f = WIRT_FORMEN.get((k.left.func.value.id, k.left.func.attr, k.right.value))
        return None if f is None else (f[0], f[1], None)
    if (isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and isinstance(k.func.value, ast.Name)
            and k.func.value.id == "secrets" and k.func.attr == "randbits" and len(k.args) == 1 and not k.keywords
            and isinstance(k.args[0], ast.Constant) and type(k.args[0].value) is int and 1 <= k.args[0].value <= 63):
        return 21, "zufall", (1 << k.args[0].value) - 1
    return None
#: Grenze der Maschine, wo Python keine Ausnahme kennt (voller Listenbereich, `**` mit negativem Exponenten -- Python
#: rechnet dort Gleitkomma) und Adresse außerhalb des Speichers (Code -2 der VM): jeder except-Handler wirft sie sofort
#: weiter, nur finally läuft -- so wird aus einer Grenze nie still ein Wert
CODE_GRENZE = 98
GRENZE = "<Grenze>"
ALLES_FANGEN = ("BaseException", "Exception")
#: Befehle, deren fangbarer Fehler keiner bestimmten Python-Art entspricht (DIV/MOD/FDIV: ZeroDivisionError; LOADI/STOREI:
#: Rahmen und Listen, deren Grenzen der Übersetzer selbst prüft)
UNBESTIMMTE_BEFEHLE = frozenset({"DIVU", "MODU", "DIVU32", "MODU32", "LOADB", "STOREB", "MEMCPY", "MEMSET", "MEMCMP",
                                 "PICK", "INAT", "IN", "FTOI", "FSQRT", "FFLOOR", "FRINT", "F32DEMOTE", "HOSTCALL",
                                 "VFADD", "VFMUL", "VFSCALE", "VFSUM", "VFDOT", "VFMATMUL"})



def ausnahme_klasse(name: str) -> type | None:
    """Die eingebaute Ausnahmeklasse zu `name` (auch Aliasse wie IOError) oder None."""
    import builtins

    k = getattr(builtins, name, None)
    if isinstance(k, type) and issubclass(k, BaseException) and (k.__name__ in AUSNAHME_KLASSEN or k is ZeroDivisionError):
        return k
    return None


def ausnahme_code(name: str) -> int:
    """Der THROW-Code einer eingebauten Ausnahmeklasse (ZeroDivisionError: der Divisionscode der VM)."""
    from .ausnahmen import CODE_DIVISION

    k = ausnahme_klasse(name)
    if k is None:
        raise KeyError(name)
    if k is ZeroDivisionError:
        return CODE_DIVISION
    return AUSNAHME_BASIS + AUSNAHME_KLASSEN.index(k.__name__)


def ausnahme_codes(namen: list[str]) -> list[int] | None:
    """Die Codes, die `except (namen)` fängt -- None: alles (BaseException, Exception)."""
    from .ausnahmen import CODE_DIVISION

    klassen = []
    for n in namen:
        k = ausnahme_klasse(n)
        if k is None:
            raise KeyError(n)
        if k.__name__ in ALLES_FANGEN:
            return None
        klassen.append(k)
    codes = [AUSNAHME_BASIS + i for i, n in enumerate(AUSNAHME_KLASSEN)
             if any(issubclass(ausnahme_klasse(n), k) for k in klassen)]   # type: ignore[arg-type]
    if any(issubclass(ZeroDivisionError, k) for k in klassen):
        codes.insert(0, CODE_DIVISION)
    return codes


def ausnahme_namen(typ: ast.expr | None) -> list[str] | None:
    """Die Klassennamen eines except-Typs (Name oder Tupel aus Namen); None ohne Typ (nacktes except); KeyError sonst."""
    if typ is None:
        return None
    teile = typ.elts if isinstance(typ, ast.Tuple) else [typ]
    if not teile or not all(isinstance(t, ast.Name) for t in teile):
        raise KeyError(ast.unparse(typ))
    return [t.id for t in teile]   # type: ignore[union-attr]


def einfacher_ausdruck(e: ast.expr | None) -> bool:
    """Ein Ausdruck, dessen Auswertung keine eigene Ausnahme werfen kann (Meldung bei raise/assert, Ursache bei from)."""
    if e is None or isinstance(e, (ast.Constant, ast.Name)):
        return True
    if isinstance(e, ast.JoinedStr):
        return all(isinstance(v, ast.Constant) or (isinstance(v, ast.FormattedValue) and v.conversion in (-1, 114, 115)
                                                   and v.format_spec is None and isinstance(v.value, (ast.Name, ast.Constant)))
                   for v in e.values)
    return False


def ist_suppress(w: ast.With | ast.AsyncWith) -> bool:
    """`with contextlib.suppress(A, B):` -- dasselbe wie try/except (A, B): pass."""
    if not isinstance(w, ast.With) or len(w.items) != 1 or w.items[0].optional_vars is not None:
        return False
    c = w.items[0].context_expr
    return (isinstance(c, ast.Call) and not c.keywords and isinstance(c.func, ast.Attribute) and c.func.attr == "suppress"
            and isinstance(c.func.value, ast.Name) and c.func.value.id == "contextlib"
            and all(isinstance(a, ast.Name) and ausnahme_klasse(a.id) is not None for a in c.args))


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
    def __init__(self, baum: ast.Module, modus: str, *, python_division: bool = False, listen: bool = False,
                 gleitkomma: bool = False, ausnahmen: bool = False, dienste: tuple[str, ...] = ()) -> None:
        if modus not in MODI:
            raise ValueError(f"Modus {modus!r} unbekannt, erwartet einer von {MODI}")
        unbekannt = set(dienste) - {"zeit", "zufall"}
        if unbekannt:
            raise ValueError(f"Fähigkeiten {sorted(unbekannt)} nicht übersetzbar (erlaubt: zeit, zufall)")
        self.ausnahmen = ausnahmen
        self.dienste = frozenset(dienste)
        # Modus ausnahmen: offene Schutzbereiche (finally-Rumpf oder None, Zahl der Schleifen beim Eintritt), je Schleife die
        # Zahl der Schutzbereiche bei ihrem Eintritt, die Zellen der gerade behandelten Ausnahmen, Zähler für die Prüfung
        self._kontexte: list[tuple[list[ast.stmt] | None, int]] = []
        self._schleifen_tiefe: list[int] = []
        self._aktiv: list[str] = []
        self._unbestimmt = 0
        self._getypt = 0
        self._halb = 0          # except mit genau einer der UNBESTIMMT_ARTEN
        self.listen = listen
        self.gleitkomma = gleitkomma
        self._gk_namen: dict[str, set[str]] = {"": set()}     # Funktion ('' = Modulebene) -> Namen mit Gleitkommawert
        self._gk_rueck: set[str] = set()                        # Funktionen, die Gleitkomma zurückgeben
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
            if self.ausnahmen and isinstance(knoten, ast.ExceptHandler) and isinstance(knoten.type, ast.Tuple):
                self._feldknoten.add(id(knoten.type))           # except (A, B): Klassen, keine Liste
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
                    if not self.listen or isinstance(knoten.value, ast.Tuple):
                        self._feld_anlegen(name, knoten.value)
                        continue
                    try:
                        self._feld_anlegen(name, knoten.value)
                        continue
                    except StrukturFehler:
                        pass                 # Modus listen: nicht konstant -> eine Liste im Heap (globale Variable)
                if zuweisungen.get(name) == 1:
                    try:
                        self._konstanten[name] = self.konstant(knoten.value)
                    except StrukturFehler:
                        pass
        for knoten in ast.walk(self.baum):
            if isinstance(knoten, (ast.List, ast.Tuple)) and not self._im_feld(knoten):
                if self.listen and isinstance(knoten, ast.List) and isinstance(knoten.ctx, ast.Load):
                    continue                 # Modus listen: eine neue Liste im Heap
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
        if self.gleitkomma:
            self._gk_vorlauf()
        if self.listen:
            self._global(_LISTEN_ZEIGER)
            if self._naechstes_feld > LISTEN_BASIS:
                raise StrukturFehler(None, f"Felder reichen in den Listenbereich ab {LISTEN_BASIS}")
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

    # ------------------------------------------------------------------ Gleitkomma (Modus gleitkomma, VERSUCH)
    # Owner-Auftrag 13.12.2026 11:1x, Schritt 3: Grundrechnung über die vorhandenen F-Befehle der ISA v6 (ITOF, FTOI,
    # FADD, FSUB, FMUL, FDIV, FNEG, FLT, FEQ, FSQRT, FFLOOR, FABS) -- keine neuen Befehle. Ein double liegt als
    # IEEE-754-Bitmuster in einer Zelle (isa_v6). Der Typ jedes Ausdrucks steht zur Übersetzungszeit fest (Annotation
    # `float`, Gleitkomma-Literal, `/`, `float(…)`, `math.sqrt` …). VERSUCH: das Ergebnis braucht den v6-Weg
    # (`codec_v6.run_v6`); `pack_bitcode`/`run_bitcode` und damit `werkzeuge.bauen` kennen ihn nicht (nur v5).
    #: Fremdfunktionen über HOSTCALL (Owner 13.12.2026 12:08 MEZ, „3 hostcall freigeben“; Katalog kaizen.fremd/1)
    FREMD_MATHE = ("sin", "cos", "tan", "log", "exp", "atan2", "pow",
                   "asin", "acos", "sinh", "cosh", "tanh", "log2", "log10", "fmod")

    def _gk_menge(self) -> set[str]:
        return self._gk_namen.get(self.fn.name if self.fn is not None else "", set()) | self._gk_namen[""]

    @staticmethod
    def _ist_mathe(k: ast.expr, *namen: str) -> bool:
        return (isinstance(k, ast.Attribute) and isinstance(k.value, ast.Name) and k.value.id == "math"
                and k.attr in namen)

    def _ist_gk(self, k: ast.expr, namen: set[str] | None = None) -> bool:
        """Liefert der Ausdruck einen Gleitkommawert? (nur Modus gleitkomma)"""
        if not self.gleitkomma:
            return False
        namen = self._gk_menge() if namen is None else namen
        if isinstance(k, ast.Constant):
            return isinstance(k.value, float)
        if isinstance(k, ast.Name):
            return k.id in namen
        if self._ist_mathe(k, "pi", "e"):
            return True
        if isinstance(k, ast.BinOp):
            return isinstance(k.op, ast.Div) or self._ist_gk(k.left, namen) or self._ist_gk(k.right, namen)
        if isinstance(k, ast.UnaryOp) and isinstance(k.op, (ast.USub, ast.UAdd)):
            return self._ist_gk(k.operand, namen)
        if isinstance(k, ast.IfExp):
            return self._ist_gk(k.body, namen) or self._ist_gk(k.orelse, namen)
        if isinstance(k, ast.Call):
            if self._ist_mathe(k.func, "sqrt", "fabs", *self.FREMD_MATHE):
                return True
            if isinstance(k.func, ast.Name):
                if k.func.id in ("float", "gleitkomma_aus_bits"):
                    return True
                if k.func.id in ("abs", "min", "max") and k.func.id not in self.funktionen:
                    return any(self._ist_gk(a, namen) for a in k.args)
                return k.func.id in self._gk_rueck
        return False

    def _gk_vorlauf(self) -> None:
        """Welche Namen und Funktionen Gleitkomma tragen: Parameter-Annotationen, dann Zuweisungen und Rückgaben bis zum
        Fixpunkt."""
        fdefs = [k for k in self.baum.body if isinstance(k, ast.FunctionDef)]
        for fdef in fdefs:
            menge = self._gk_namen.setdefault(fdef.name, set())
            for p in fdef.args.args:
                if isinstance(p.annotation, ast.Name) and p.annotation.id == "float":
                    menge.add(p.arg)
            # die Rückgabe-Annotation zählt nicht: Python gibt zurück, was der Ausdruck liefert (`-> float` mit
            # `return 1` liefert 1, nicht 1.0) -- der Typ der Rückgabe kommt nur aus den return-Ausdrücken
        oben = [k for k in self.baum.body if not isinstance(k, ast.FunctionDef)]
        for _ in range(64):
            vorher = (sum(len(m) for m in self._gk_namen.values()), len(self._gk_rueck))
            for schluessel, knoten in [("", oben)] + [(f.name, [f]) for f in fdefs]:
                menge = self._gk_namen[schluessel]
                sicht = menge | self._gk_namen[""]
                for wurzel in knoten:
                    for n in ast.walk(wurzel):
                        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                                and self._ist_gk(n.value, sicht):
                            menge.add(n.targets[0].id)
                        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) \
                                and (isinstance(n.op, ast.Div) or self._ist_gk(n.value, sicht)):
                            menge.add(n.target.id)
                        elif isinstance(n, ast.Return) and n.value is not None and schluessel \
                                and self._ist_gk(n.value, sicht):
                            self._gk_rueck.add(schluessel)
            if (sum(len(m) for m in self._gk_namen.values()), len(self._gk_rueck)) == vorher:
                break
        else:
            raise StrukturFehler(None, "Gleitkomma-Typen ohne Fixpunkt")
        # Python gibt je Pfad zurück, was dort steht: eine Funktion, die mal eine ganze Zahl und mal Gleitkomma
        # zurückgibt, hat keinen festen Typ -- abgewiesen statt still umgewandelt (sonst 1.0 statt 1)
        for fdef in fdefs:
            if fdef.name not in self._gk_rueck:
                continue
            sicht = self._gk_namen[fdef.name] | self._gk_namen[""]
            for n in ast.walk(fdef):
                if isinstance(n, ast.Return) and (n.value is None or not self._ist_gk(n.value, sicht)):
                    raise StrukturFehler(n, f"{fdef.name} gibt mal eine ganze Zahl, mal Gleitkomma zurück")

    def _gk_konstante(self, wert: float) -> None:
        self.zahl(struct.unpack("<q", struct.pack("<d", float(wert)))[0])   # dieselben unteren 64 Bit wie isa_v6.float_to_bits

    def _gk(self, k: ast.expr) -> None:
        """Ausdruck als Gleitkomma-Bitmuster auf den Stapel (ganze Zahlen werden umgewandelt wie in Python)."""
        if isinstance(k, ast.Constant) and isinstance(k.value, (bool, int, float)):
            self._gk_konstante(float(k.value))
            return
        if not self._ist_gk(k):
            self.ausdruck(k)
            self.emit("ITOF")
            return
        if isinstance(k, ast.Name):
            self.lade(k.id, k)
            return
        if self._ist_mathe(k, "pi", "e"):
            import math

            self._gk_konstante(getattr(math, k.attr))   # type: ignore[union-attr]
            return
        if isinstance(k, ast.BinOp):
            fop = {ast.Add: "FADD", ast.Sub: "FSUB", ast.Mult: "FMUL", ast.Div: "FDIV"}.get(type(k.op))
            if fop is None:
                raise StrukturFehler(k, "Gleitkomma: nur + - * / (kein //, %, **)")
            self._gk(k.left)
            self._gk(k.right)
            self.emit(fop)
            return
        if isinstance(k, ast.UnaryOp):
            self._gk(k.operand)
            if isinstance(k.op, ast.USub):
                self.emit("FNEG")
            return
        if isinstance(k, ast.IfExp):
            sonst, ende = self.marke(), self.marke()
            self.ausdruck(k.test)
            self.emit(f"JZ:@{sonst}")
            self._gk(k.body)
            self.emit(f"JMP:@{ende}")
            self.setze(sonst)
            self._gk(k.orelse)
            self.setze(ende)
            return
        if isinstance(k, ast.Call):
            if k.keywords:
                raise StrukturFehler(k, "keine Schlüsselwort-Argumente")
            if self._ist_mathe(k.func, "sqrt", "fabs"):
                if len(k.args) != 1:
                    raise StrukturFehler(k, "math.sqrt/math.fabs erwarten ein Argument")
                self._gk(k.args[0])
                self.emit("FSQRT" if k.func.attr == "sqrt" else "FABS")   # type: ignore[union-attr]
                return
            if self._ist_mathe(k.func, *self.FREMD_MATHE):
                from .fremd import nach_name, wirkung

                kennung = nach_name(f"math.{k.func.attr}")   # type: ignore[union-attr]
                stelle = wirkung(kennung) if kennung is not None else None
                if stelle is None:
                    raise StrukturFehler(k, f"math.{k.func.attr} steht nicht im Katalog kaizen.fremd/1")   # type: ignore[union-attr]
                if len(k.args) != stelle[0]:
                    raise StrukturFehler(k, f"math.{k.func.attr} erwartet {stelle[0]} Argument(e)")   # type: ignore[union-attr]
                for a in k.args:
                    self._gk(a)
                self.zahl(kennung)
                self.emit("HOSTCALL")
                return
            name = k.func.id if isinstance(k.func, ast.Name) else ""
            if name == "gleitkomma_aus_bits" and name not in self.funktionen:
                if len(k.args) != 1:
                    raise StrukturFehler(k, "gleitkomma_aus_bits erwartet ein Argument")
                self.ausdruck(k.args[0])      # das Bitmuster selbst (etwa aus ein()), ohne Umwandlung
                return
            if name == "float" and name not in self.funktionen:
                if len(k.args) != 1:
                    raise StrukturFehler(k, "float erwartet ein Argument")
                self._gk(k.args[0])
                return
            if name == "abs" and name not in self.funktionen:
                if len(k.args) != 1:
                    raise StrukturFehler(k, "abs erwartet ein Argument")
                self._gk(k.args[0])
                self.emit("FABS")
                return
            if name in ("min", "max") and name not in self.funktionen:
                if len(k.args) != 2:
                    raise StrukturFehler(k, f"{name} erwartet zwei Argumente")
                ta, _ = self._hilfsplatz("ga")
                tb, _ = self._hilfsplatz("gb")
                self._gk(k.args[0])
                self.speichere(ta, k)
                self._gk(k.args[1])
                self.speichere(tb, k)
                # wie Python: min(a, b) = b wenn b < a sonst a; max(a, b) = b wenn a < b sonst a
                erst, zweit = (tb, ta) if name == "min" else (ta, tb)
                nimm_b, ende = self.marke(), self.marke()
                self.lade(erst, k)
                self.lade(zweit, k)
                self.emit("FLT", f"JNZ:@{nimm_b}")
                self.lade(ta, k)
                self.emit(f"JMP:@{ende}")
                self.setze(nimm_b)
                self.lade(tb, k)
                self.setze(ende)
                return
            if name in self._gk_rueck:
                if not self.aufruf(k):
                    raise StrukturFehler(k, f"{name}(…) liefert keinen Wert")
                return
        raise StrukturFehler(k, "Gleitkomma: dieser Ausdruck ist nicht abgebildet")

    def _gk_vergleich(self, k: ast.Compare) -> bool:
        """Vergleich mit Gleitkomma-Seite: beide Seiten als double (FLT/FEQ); False, wenn keine Seite Gleitkomma ist."""
        teile = [k.left, *k.comparators]
        if not any(self._ist_gk(x) for x in teile):
            return False
        if len(k.ops) != 1:
            raise StrukturFehler(k, "Gleitkomma: keine verketteten Vergleiche")
        ta, _ = self._hilfsplatz("va")
        tb, _ = self._hilfsplatz("vb")
        self._gk(teile[0])
        self.speichere(ta, k)
        self._gk(teile[1])
        self.speichere(tb, k)

        def paar(x: str, y: str, befehl: str) -> None:
            self.lade(x, k)
            self.lade(y, k)
            self.emit(befehl)

        op = type(k.ops[0])
        if op is ast.Lt:
            paar(ta, tb, "FLT")
        elif op is ast.Gt:
            paar(tb, ta, "FLT")
        elif op is ast.Eq:
            paar(ta, tb, "FEQ")
        elif op is ast.NotEq:
            paar(ta, tb, "FEQ")
            self.emit("PUSHI:0", "EQ")
        elif op in (ast.LtE, ast.GtE):
            x, y = (ta, tb) if op is ast.LtE else (tb, ta)
            paar(x, y, "FLT")
            paar(x, y, "FEQ")
            self.emit("OR")            # wie Python auch bei NaN: a <= b nur, wenn a < b oder a == b
        else:
            raise StrukturFehler(k, "Vergleich nicht erlaubt")
        return True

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
        if isinstance(knoten.slice, ast.Slice):
            raise StrukturFehler(knoten, "keine Teilbereiche (a[i:j])")
        self.ausdruck(knoten.slice)
        if f is None and self.listen:
            self._heap_adresse(knoten)
            return None
        self.emit("ADD")
        return f

    # ------------------------------------------------------------------ Listen im Heap (Modus listen)
    def _liste_laenge(self, zeiger: str, knoten: ast.AST) -> None:
        self.lade(zeiger, knoten)
        self.zahl(1)
        self.emit("SUB", "LOADI")

    def _heap_adresse(self, knoten: ast.AST) -> None:
        """Zeiger und Index oben auf dem Stapel -> Adresse des Elements; negativer Index wie in Python von hinten,
        außerhalb der Liste bricht ab (`_abbruch`, wie Pythons IndexError)."""
        ti, _ = self._hilfsplatz("li")
        tp, _ = self._hilfsplatz("lp")
        self.speichere(ti, knoten)
        self.speichere(tp, knoten)
        positiv, fehl, gut = self.marke("lpos"), self.marke("lfehl"), self.marke("lgut")
        self.lade(ti, knoten)
        self.zahl(0)
        self.emit("LT", f"JZ:@{positiv}")
        self.lade(ti, knoten)
        self._liste_laenge(tp, knoten)
        self.emit("ADD")
        self.speichere(ti, knoten)
        self.setze(positiv)
        self.lade(ti, knoten)
        self.zahl(0)
        self.emit("LT", f"JNZ:@{fehl}")
        self.lade(ti, knoten)
        self._liste_laenge(tp, knoten)
        self.emit("LT", f"JNZ:@{gut}")
        self.setze(fehl)
        self._abbruch("IndexError")
        self.setze(gut)
        self.lade(tp, knoten)
        self.lade(ti, knoten)
        self.emit("ADD")

    def _liste_neu(self, knoten: ast.AST) -> None:
        """Länge oben auf dem Stapel -> Zeiger einer neuen Liste (negative Länge wie Python: leer). Reicht der
        Listenbereich nicht, bricht das Programm ab."""
        tn, _ = self._hilfsplatz("ln")
        self.speichere(tn, knoten)
        ok, weiter = self.marke("lnok"), self.marke("lnplatz")
        self.lade(tn, knoten)
        self.zahl(0)
        self.emit("LT", f"JZ:@{ok}")
        self.zahl(0)
        self.speichere(tn, knoten)
        self.setze(ok)
        zg = self.globale[_LISTEN_ZEIGER]
        self.emit(f"LOAD:{zg}")
        self.zahl(LISTEN_BASIS + 1)
        self.emit("ADD")                                   # p
        self.lade(tn, knoten)
        self.emit("OVER")
        self.zahl(1)
        self.emit("SUB", "STOREI")                         # mem[p-1] = n
        self.emit(f"LOAD:{zg}")
        self.lade(tn, knoten)
        self.emit("ADD")
        self.zahl(1)
        self.emit("ADD", "DUP", f"STORE:{zg}")
        self.zahl(LISTEN_ENDE - LISTEN_BASIS)
        self.emit("GT", f"JZ:@{weiter}")
        self._abbruch(GRENZE)
        self.setze(weiter)

    def _liste_literal(self, k: ast.List) -> None:
        if any(isinstance(e, ast.Starred) for e in k.elts):
            raise StrukturFehler(k, "kein *x in Listen")
        self.zahl(len(k.elts))
        self._liste_neu(k)
        for i, e in enumerate(k.elts):
            self.emit("DUP")
            self.ausdruck(e)
            self.emit("SWAP")
            self.zahl(i)
            self.emit("ADD", "STOREI")

    def _liste_mal(self, k: ast.BinOp, liste: ast.List, anzahl: ast.expr) -> None:
        """`[e] * n` (oder `n * [e]`): e einmal ausgewertet, dann n-mal abgelegt."""
        te, _ = self._hilfsplatz("le")
        tp, _ = self._hilfsplatz("lq")
        tz, _ = self._hilfsplatz("lz")
        self.ausdruck(liste.elts[0])
        self.speichere(te, k)
        self.ausdruck(anzahl)
        self._liste_neu(k)
        self.emit("DUP")
        self.speichere(tp, k)
        self.zahl(0)
        self.speichere(tz, k)
        oben, ende = self.marke("lmal"), self.marke("lmalende")
        self.setze(oben)
        self.lade(tz, k)
        self._liste_laenge(tp, k)
        self.emit("LT", f"JZ:@{ende}")
        self.lade(te, k)
        self.lade(tp, k)
        self.lade(tz, k)
        self.emit("ADD", "STOREI")
        self.lade(tz, k)
        self.zahl(1)
        self.emit("ADD")
        self.speichere(tz, k)
        self.emit(f"JMP:@{oben}")
        self.setze(ende)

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

    def _abbruch(self, art: str | None = None) -> None:
        """Modus ausnahmen: THROW mit dem Code der Python-Art `art` (None: unbestimmt, siehe `AUSNAHME_KLASSEN`).

        ZEN-122: `raise`/`assert` brechen das Programm ab. Kein neuer Befehl -- eine Division
        durch Null, denselben Fehler, den jedes der 17 Ziele schon kennt und übereinstimmend
        meldet (ADR-0303, die Randwert-Prüfung in `test_kaizen_semantik_differenz.py` deckt
        'DIV by zero' bereits auf allen Zielen ab). Damit endet ein Beispiel, das in Python wirft,
        auch in der VM mit einem Fehler -- 'die VM rechnet anders' entfällt für genau diesen Fall."""
        # Owner 13.12.2026 12:08 („1 a“): der Abbruch ist markiert -- `NOP` zwischen den Konstanten und `DIV`
        # (`verifier.ABBRUCH_IDIOM`); der Verifier führt ihn als eigene Prüfart 'abbruch' statt als Division durch null.
        # Ein unbeabsichtigtes `/0` (ohne Marke) bleibt ein Fehler. Die VM bricht unverändert mit 'DIV by zero' ab.
        if self.ausnahmen:
            self._werfen(art)
            return
        self.zahl(1)
        self.zahl(0)
        self.emit("NOP", "DIV")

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
        self._abbruch(GRENZE)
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
        if self.gleitkomma and self._ist_gk(k):
            raise StrukturFehler(k, "Gleitkomma an einer Stelle, die eine ganze Zahl braucht (int(…) oder bitmuster(…))")
        if self.gleitkomma and isinstance(k, ast.Compare) and self._gk_vergleich(k):
            return
        if isinstance(k, ast.Constant):
            if isinstance(k.value, bool) or isinstance(k.value, int):
                self.zahl(int(k.value))
                return
            raise StrukturFehler(k, "nur ganze Zahlen (Text nur in text(…) und schrift(…))")
        if isinstance(k, ast.Name):
            if k.id in ("True", "False"):
                self.zahl(1 if k.id == "True" else 0)
            elif k.id in self.felder and not (self.fn is not None and k.id in self.fn.lokale):
                if self.listen:
                    raise StrukturFehler(k, f"{k.id} ist ein Feld -- im Modus listen nicht als Wert (keine Länge)")
                self.zahl(self.felder[k.id].basis)        # ein Feld als Wert: seine Basis (Referenz)
            else:
                self.lade(k.id, k)
            return
        if self.listen and isinstance(k, ast.List) and isinstance(k.ctx, ast.Load):
            self._liste_literal(k)
            return
        if (self.listen and isinstance(k, ast.BinOp) and isinstance(k.op, ast.Mult)
                and any(isinstance(s, ast.List) and len(s.elts) == 1 for s in (k.left, k.right))):
            if isinstance(k.left, ast.List) and len(k.left.elts) == 1:
                self._liste_mal(k, k.left, k.right)
            else:
                self._liste_mal(k, k.right, k.left)   # type: ignore[arg-type]
            return
        form = wirt_form(k) if self.dienste else None
        if form is not None:
            modul = k.left.func.value.id if isinstance(k, ast.BinOp) else k.func.value.id   # type: ignore[attr-defined]
            if not (self.fn is not None and modul in self.fn.lokale) and modul not in self.globale:
                kennung, faehigkeit, maske = form
                if faehigkeit not in self.dienste:
                    raise StrukturFehler(k, f"Fähigkeit {faehigkeit} nicht zugelassen")
                self.zahl(kennung)
                self.emit("HOSTCALL")
                if maske is not None:
                    self.zahl(maske)
                    self.emit("AND")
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
        if self.gleitkomma and self._ist_mathe(k.func, "floor", "ceil"):
            if len(k.args) != 1 or k.keywords:
                raise StrukturFehler(k, "math.floor/math.ceil erwarten ein Argument")
            if not self._ist_gk(k.args[0]):
                self.ausdruck(k.args[0])                        # ganze Zahl: unverändert
                return True
            self._gk(k.args[0])
            if k.func.attr == "ceil":                             # type: ignore[union-attr]
                self.emit("FNEG", "FFLOOR", "FNEG", "FTOI")
            else:
                self.emit("FFLOOR", "FTOI")
            return True
        name = self._name(k)
        if name in self.funktionen:
            f = self.funktionen[name]
            if self.gleitkomma:
                if len(k.args) != len(f.parameter):
                    raise StrukturFehler(k, f"{name} erwartet {len(f.parameter)} Argument(e)")
                gk = self._gk_namen.get(name, set())
                for p, a in zip(f.parameter, k.args):
                    if p in gk:
                        self._gk(a)
                    else:
                        self.ausdruck(a)
            else:
                self._argumente(k, len(f.parameter))
            self.emit(f"CALL:@f_{name}")
            return True
        if self.gleitkomma and name == "bitmuster":
            if len(k.args) != 1:
                raise StrukturFehler(k, "bitmuster erwartet ein Argument")
            self._gk(k.args[0])                                   # das IEEE-754-Bitmuster als ganze Zahl
            self.emit("PUSHI:0", "ADD")                           # kanonisch vorzeichenbehaftet (ADD läuft auf 64 Bit um)
            return True
        if self.gleitkomma and name == "round" and name not in self.funktionen and len(k.args) == 1 and not k.keywords:
            if not self._ist_gk(k.args[0]):
                self.ausdruck(k.args[0])
                return True
            # round(x) wie Python: zur nächsten ganzen Zahl, bei genau .5 zur geraden (x - floor(x) ist exakt)
            tx, _ = self._hilfsplatz("rx")
            tr, _ = self._hilfsplatz("rr")
            self._gk(k.args[0])
            self.speichere(tx, k)
            self.lade(tx, k)
            self.emit("FFLOOR")
            self.speichere(tr, k)
            hoch, gleich, ende = self.marke(), self.marke(), self.marke()
            self._gk_konstante(0.5)
            self.lade(tx, k)
            self.lade(tr, k)
            self.emit("FSUB", "FLT", f"JNZ:@{hoch}")            # 0.5 < x - r: aufrunden
            self.lade(tx, k)
            self.lade(tr, k)
            self.emit("FSUB")
            self._gk_konstante(0.5)
            self.emit("FEQ", f"JNZ:@{gleich}")
            self.lade(tr, k)
            self.emit("FTOI", f"JMP:@{ende}")
            self.setze(gleich)                                     # genau .5: zur geraden Zahl
            self.lade(tr, k)
            self.emit("FTOI", "DUP", "PUSHI:1", "AND", "ADD", f"JMP:@{ende}")
            self.setze(hoch)
            self.lade(tr, k)
            self.emit("FTOI", "PUSHI:1", "ADD")
            self.setze(ende)
            return True
        if self.gleitkomma and name in ("int", "bool") and len(k.args) == 1 and self._ist_gk(k.args[0]):
            self._gk(k.args[0])
            if name == "int":
                self.emit("FTOI")                                 # zur Null hin wie int(); NaN/inf bricht ab
            else:
                self._gk_konstante(0.0)
                self.emit("FEQ", "PUSHI:0", "EQ")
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
        if name in ("int", "bool"):
            # 13.12.2026 (Prototyp zum Owner-Auftrag Übertragbarkeit, 10:5x): in der Teilmenge ist jeder Wert eine ganze Zahl --
            # int(x) ist x selbst, bool(x) ist x != 0 (1 oder 0, wie Pythons True/False als Zahl). Nur ein Argument
            # (int(text, basis) bleibt Text und damit draußen); keine neuen Befehle.
            self._argumente(k, 1)
            if name == "bool":
                self.emit("PUSHI:0", "NE")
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
            if self.listen and not (isinstance(k.args[0], ast.Name) and k.args[0].id in self.felder):
                self.ausdruck(k.args[0])                   # Liste im Heap: die Länge steht vor dem ersten Element
                self.zahl(1)
                self.emit("SUB", "LOADI")
                return True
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
            if self.gleitkomma and isinstance(ziel, ast.Name) and ziel.id in self._gk_menge():
                self._gk(a.value)
            else:
                self.ausdruck(a.value)
            self._ablegen(ziel)
            return
        if self.gleitkomma and isinstance(a, ast.AugAssign) and isinstance(a.target, ast.Name) \
                and a.target.id in self._gk_menge():
            fop = {ast.Add: "FADD", ast.Sub: "FSUB", ast.Mult: "FMUL", ast.Div: "FDIV"}.get(type(a.op))
            if fop is None:
                raise StrukturFehler(a, "Gleitkomma: nur += -= *= /=")
            self.lade(a.target.id, a)
            self._gk(a.value)
            self.emit(fop)
            self.speichere(a.target.id, a)
            return
        if self.gleitkomma and isinstance(a, ast.Import) and all(n.name == "math" and n.asname is None for n in a.names):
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
            self._schleife_betreten(anfang, ende)
            self.block(a.body)
            self._schleife_verlassen()
            self.emit(f"JMP:@{anfang}")
            self.setze(ende)
            return
        if isinstance(a, ast.For):
            self._for(a)
            return
        if isinstance(a, ast.Break):
            if not self.schleifen:
                raise StrukturFehler(a, "break außerhalb einer Schleife")
            self._verlassen(self._schleifen_tiefe[-1])
            self.emit(f"JMP:@{self.schleifen[-1][1]}")
            return
        if isinstance(a, ast.Continue):
            if not self.schleifen:
                raise StrukturFehler(a, "continue außerhalb einer Schleife")
            self._verlassen(self._schleifen_tiefe[-1])
            self.emit(f"JMP:@{self.schleifen[-1][0]}")
            return
        if isinstance(a, ast.Return):
            if self.fn is None:
                raise StrukturFehler(a, "return nur in Funktionen")
            if a.value is None:
                self.zahl(0)
            elif self.gleitkomma and self.fn.name in self._gk_rueck:
                self._gk(a.value)
            else:
                self.ausdruck(a.value)
            if self._kontexte:
                # Modus ausnahmen: der Wert steht fest, bevor finally läuft (wie Python); dann alle Schutzbereiche verlassen
                rueck, _ = self._hilfsplatz("rw")
                self.speichere(rueck, a)
                self._verlassen(0)
                self.lade(rueck, a)
            self._ruecksprung()
            return
        if isinstance(a, (ast.Pass, ast.Global)):
            return
        if isinstance(a, ast.Assert):
            # ZEN-122: `assert` bricht ab (`_abbruch`), wenn die Bedingung falsch ist -- dieselbe
            # Division durch Null wie bei `raise`, kein eigener Fehlercode (siehe `_abbruch`).
            # Modus ausnahmen: AssertionError; die Meldung muss ohne eigene Ausnahme auswertbar sein.
            if self.ausnahmen and not einfacher_ausdruck(a.msg):
                raise StrukturFehler(a, "assert: Meldung mit möglicher eigener Ausnahme nicht abgebildet")
            self.ausdruck(a.test)
            weiter = self.marke("assertok")
            self.emit(f"JNZ:@{weiter}")
            self._abbruch("AssertionError")
            self.setze(weiter)
            return
        if isinstance(a, ast.Raise):
            # ZEN-122: `raise` bricht immer ab -- Ausnahmeart und -text spielen für die VM keine
            # Rolle (sie kennt keine Ausnahmen), nur dass ein Beispiel, das in Python wirft, auch
            # hier mit einem Fehler endet. Modus ausnahmen: THROW mit dem Code der Klasse (`_raise`).
            if self.ausnahmen:
                self._raise(a)
            else:
                self._abbruch()
            return
        if self.ausnahmen and isinstance(a, ast.Try):
            self._try(a)
            return
        if self.ausnahmen and isinstance(a, ast.With) and ist_suppress(a):
            klassen = a.items[0].context_expr.args   # type: ignore[attr-defined]
            if not klassen:
                self.block(a.body)              # suppress() ohne Klasse unterdrückt nichts
                return
            typ = klassen[0] if len(klassen) == 1 else ast.Tuple(elts=list(klassen), ctx=ast.Load())
            ersatz = ast.Try(body=a.body, handlers=[ast.ExceptHandler(type=typ, name=None, body=[ast.Pass()])],
                             orelse=[], finalbody=[])
            self._try(ast.copy_location(ersatz, a))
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
        heap: str | None = None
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
        elif self.listen:
            schritt = 1
            heap, _ = self._hilfsplatz("lf")
            self.ausdruck(it)                               # Liste im Heap: einmal ausgewertet
            self.speichere(heap, a)
            self.zahl(0)
            self.speichere(zaehler, a)
            self._liste_laenge(heap, a)
            self.speichere(grenze, a)
        else:
            raise StrukturFehler(a, "for nur über range(…) oder ein Feld")
        anfang, weiter, ende = self.marke(), self.marke(), self.marke()
        self.setze(anfang)
        self.lade(zaehler, a)
        self.lade(grenze, a)
        self.emit("LT" if schritt > 0 else "GT", f"JZ:@{ende}")
        if feld is None and heap is not None:
            self.lade(heap, a)
            self.lade(zaehler, a)
            self.emit("ADD", "LOADI")
        elif feld is None:
            self.lade(zaehler, a)
        else:
            self.zahl(feld.basis)
            self.lade(zaehler, a)
            self.emit("ADD", "LOADI")
        self.speichere(a.target.id, a)
        self._schleife_betreten(weiter, ende)
        self.block(a.body)
        self._schleife_verlassen()
        self.setze(weiter)
        self.lade(zaehler, a)
        self.zahl(schritt)
        self.emit("ADD")
        self.speichere(zaehler, a)
        self.emit(f"JMP:@{anfang}")
        self.setze(ende)

    # ------------------------------------------------------------------ Modus ausnahmen
    # Ein Schutzbereich legt FP und SP auf den Stapel und setzt dann TRY; die VM stellt beim Fangen Stapel- und Aufruftiefe
    # wieder her (darüber der Code), die Rahmenzellen FP und SP stellt der Handler aus den gemerkten Werten selbst her --
    # so endet auch ein Fehler in einer gerufenen Funktion im Rahmen der Funktion mit dem try. Wer einen Schutzbereich
    # vorzeitig verlässt (return, break, continue), setzt ENDTRY, nimmt FP und SP vom Stapel und führt finally aus.
    def _schleife_betreten(self, anfang: str, ende: str) -> None:
        self.schleifen.append((anfang, ende))
        self._schleifen_tiefe.append(len(self._kontexte))

    def _schleife_verlassen(self) -> None:
        self.schleifen.pop()
        self._schleifen_tiefe.pop()

    def _werfen(self, art: str | None) -> None:
        if art is None:
            self._unbestimmt += 1
            self.zahl(CODE_UNBESTIMMT)
        elif art == GRENZE:
            self.zahl(CODE_GRENZE)
        else:
            self.zahl(ausnahme_code(art))
        self.emit("THROW")

    def _schutz_beginn(self, handler: str) -> None:
        self.emit(f"LOAD:{FP}", f"LOAD:{SP}", f"TRY:@{handler}")

    def _schutz_ende(self) -> None:
        self.emit("ENDTRY", "POP", "POP")

    def _gefangen(self, marke: str, knoten: ast.AST) -> str:
        """Eintritt in den Handler: Stapel [… FP SP Code] -> Rahmen zurück, Code in eine versteckte Zelle (ihr Name)."""
        self.setze(marke)
        self.emit("SWAP", f"STORE:{SP}", "SWAP", f"STORE:{FP}")
        zelle, _ = self._hilfsplatz("ex")
        self.speichere(zelle, knoten)
        return zelle

    def _final(self, rumpf: list[ast.stmt]) -> None:
        """Ein finally-Rumpf: dort ist ein nacktes `raise` nicht abgebildet (welche Ausnahme gerade läuft, hängt am Weg)."""
        aktiv, self._aktiv = self._aktiv, []
        self.block(rumpf)
        self._aktiv = aktiv

    def _verlassen(self, bis: int) -> None:
        """Alle Schutzbereiche über der Tiefe `bis` verlassen (innerster zuerst), finally-Rümpfe dabei ausführen."""
        stapel, schleifen, tiefen = self._kontexte, self.schleifen, self._schleifen_tiefe
        for i in range(len(stapel) - 1, bis - 1, -1):
            final, n_schleifen = stapel[i]
            self._schutz_ende()
            if final is not None:
                # der Rumpf sieht nur die Schutzbereiche und Schleifen außerhalb seines try (break im finally)
                self._kontexte = stapel[:i]
                self.schleifen, self._schleifen_tiefe = schleifen[:n_schleifen], tiefen[:n_schleifen]
                self._final(final)
                self._kontexte, self.schleifen, self._schleifen_tiefe = stapel, schleifen, tiefen

    def _raise(self, a: ast.Raise) -> None:
        if not einfacher_ausdruck(a.cause):
            raise StrukturFehler(a, "raise … from: Ursache mit möglicher eigener Ausnahme nicht abgebildet")
        if a.exc is None:
            if self._aktiv:
                self.lade(self._aktiv[-1], a)       # die gerade behandelte Ausnahme weiter
                self.emit("THROW")
                return
            if self.fn is not None and self.fn.name.startswith("__kz_"):
                self._werfen(None)                  # Abbruch einer Laufzeithilfe der Absenkung: Art unbestimmt
                return
            raise StrukturFehler(a, "raise ohne Ausnahme außerhalb von except nicht abgebildet")
        exc = a.exc
        if isinstance(exc, ast.Call):
            if exc.keywords or not all(einfacher_ausdruck(x) for x in exc.args):
                raise StrukturFehler(a, "raise: Argumente mit möglicher eigener Ausnahme nicht abgebildet")
            exc = exc.func
        if isinstance(exc, ast.Name) and exc.id == "__kz_grenze" and self.fn is not None and self.fn.name.startswith("__kz_"):
            self._werfen(GRENZE)                    # Laufzeithilfe der Absenkung: Python wirft hier nicht
            return
        if not isinstance(exc, ast.Name) or ausnahme_klasse(exc.id) is None:
            raise StrukturFehler(a, f"raise {ast.unparse(a.exc)}: Klasse nicht abgebildet")
        self._werfen(exc.id)

    def _try(self, a: ast.Try) -> None:
        fin = self.marke("fin") if a.finalbody else None
        if fin:
            self._schutz_beginn(fin)
            self._kontexte.append((a.finalbody, len(self.schleifen)))
        if a.handlers:
            fang, weiter = self.marke("fang"), self.marke("fangende")
            self._schutz_beginn(fang)
            self._kontexte.append((None, len(self.schleifen)))
            self.block(a.body)
            self._kontexte.pop()
            self._schutz_ende()
            self.block(a.orelse)
            self.emit(f"JMP:@{weiter}")
            zelle = self._gefangen(fang, a)
            durch = self.marke("fanggrenze")
            for code in (CODE_GRENZE, CODE_ADRESSE):    # Grenzen der Maschine fängt kein except
                self.lade(zelle, a)
                self.zahl(code)
                self.emit("EQ", f"JNZ:@{durch}")
            for h in a.handlers:
                try:
                    namen = ausnahme_namen(h.type)
                    codes = None if namen is None else ausnahme_codes(namen)
                except KeyError as fehler:
                    raise StrukturFehler(h, f"except {fehler.args[0]}: Klasse nicht abgebildet") from None
                if h.name:
                    ursachen = {id(r.cause) for s in h.body for r in ast.walk(s) if isinstance(r, ast.Raise)}
                    benutzt = any(isinstance(n, ast.Name) and n.id == h.name and id(n) not in ursachen
                                  for s in h.body for n in ast.walk(s))
                    if benutzt or (self.fn is not None and h.name in self.fn.lokale) or h.name in self.globale:
                        raise StrukturFehler(h, f"except … as {h.name}: der Name wird benutzt, nicht abgebildet")
                naechster = self.marke("fangnicht")
                if codes is not None:
                    self._getypt += 1
                    beide = [ausnahme_code(n) in codes for n in UNBESTIMMT_ARTEN]
                    if all(beide):
                        codes = [*codes, CODE_UNBESTIMMT]
                    elif any(beide):
                        self._halb += 1
                    for j, code in enumerate(codes):
                        self.lade(zelle, h)
                        self.zahl(code)
                        self.emit("EQ")
                        if j:
                            self.emit("OR")
                    self.emit(f"JZ:@{naechster}")
                self._aktiv.append(zelle)
                self.block(h.body)
                self._aktiv.pop()
                self.emit(f"JMP:@{weiter}")
                self.setze(naechster)
            self.setze(durch)
            self.lade(zelle, a)                     # keine Klausel passt: weiter nach außen
            self.emit("THROW")
            self.setze(weiter)
        else:
            self.block(a.body)
        if fin:
            nach = self.marke("tryende")
            self._kontexte.pop()
            self._schutz_ende()
            self._final(a.finalbody)
            self.emit(f"JMP:@{nach}")
            zelle2 = self._gefangen(fin, a)
            self._final(a.finalbody)
            self.lade(zelle2, a)
            self.emit("THROW")
            self.setze(nach)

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
        if self.ausnahmen and self._getypt:
            quellen = (self._unbestimmt if self._halb else 0) \
                + sum(1 for b in self.code if b.split(":", 1)[0] in UNBESTIMMTE_BEFEHLE)
            if quellen:
                raise StrukturFehler(None, f"Ausnahmeart nicht bestimmbar: {quellen} Fehlerquelle(n) ohne bekannte Python-Klasse "
                                     "neben except mit bestimmter Klasse")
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


def uebersetzen(quelle: str, modus: str = "programm", *, python_division: bool = False, listen: bool = False,
                gleitkomma: bool = False, sammlungen: bool = False, ausnahmen: bool = False,
                dienste: tuple[str, ...] = ()) -> list[str]:
    """Quelle (Python-Teilmenge) -> KAIZEN-Assembler mit Marken (Eingabe für `beispiele.uebersetzen`).

    ZEN-122-Nachtrag (QA): `python_division` ist bewusst ausgeschaltet vorgegeben.
    Ohne sie rechnen `//`/`%` wie die VM-eigenen DIV/MOD-Befehle (zur Null hin, 'wie C') -- bitgleich zu
    jedem vorhandenen, eingecheckten Programm (Knoten-KIZ, VCA, Beispiele, Werkstatt). Nur wer ausdrücklich
    Gleichheit mit Python verlangt (etwa die Bibliothek aus den Funktionen des Wirts), setzt sie auf
    True und bekommt `_boden`s Python-Rundung. `listen` (ebenfalls aus vorgegeben, Owner-Auftrag 13.12.2026): Listen
    im Heap -- `[a, b]`, `[e] * n`, Listen als Parameter, `x[i]` mit Grenzprüfung, `len(x)`, `for v in x`; ohne neue
    Befehle (LOADI/STOREI), ohne `listen` bleibt jedes Programm bitgleich. `gleitkomma` (VERSUCH, aus vorgegeben):
    Grundrechnung über die F-Befehle der ISA v6 -- das Ergebnis läuft nur über `codec_v6.run_v6`, nicht über
    `pack_bitcode`/`run_bitcode` (v5). `sammlungen` (aus vorgegeben, Owner 15.12.2026 17:1x, schließt `listen` ein): Folgen,
    Text, Typprüfungen und Comprehensions -- `absenken` schreibt die Quelle vorher in die Teilmenge des Modus listen um, ohne
    neue Befehle; ohne `sammlungen` bleibt jedes Programm bitgleich (LEHRE 478). `ausnahmen` (aus vorgegeben, Owner
    22.12.2026 22:2x): `try`/`except`/`else`/`finally` und `with contextlib.suppress(…)` über TRY/ENDTRY/THROW, `raise` und
    `assert` mit dem Code ihrer Python-Klasse (`AUSNAHME_KLASSEN`); ohne `ausnahmen` bleibt jedes Programm bitgleich. `dienste`
    (leer vorgegeben): zugelassene Fähigkeiten `zeit`/`zufall` für die Formen aus `WIRT_FORMEN` (HOSTCALL 19-21); ohne
    Zulassung bleibt ein solcher Aufruf abgelehnt und jedes Programm bitgleich."""
    if sammlungen:
        from .absenken import absenken

        quelle, listen = absenken(quelle), True
    try:
        baum = ast.parse(quelle)
    except SyntaxError as fehler:
        raise StrukturFehler(None, f"Zeile {fehler.lineno}: {fehler.msg}") from fehler
    return _Uebersetzer(baum, modus, python_division=python_division, listen=listen, gleitkomma=gleitkomma,
                        ausnahmen=ausnahmen, dienste=dienste).uebersetzen()


def befehle(quelle: str, modus: str = "programm", *, python_division: bool = False, listen: bool = False,
            gleitkomma: bool = False, sammlungen: bool = False, ausnahmen: bool = False,
            dienste: tuple[str, ...] = ()) -> list[str]:
    """Quelle -> fertige KAIZEN-Instruktionen (Marken aufgelöst)."""
    from .isa_v5 import assemble_v5

    return assemble_v5(uebersetzen(quelle, modus, python_division=python_division, listen=listen, gleitkomma=gleitkomma,
                                   sammlungen=sammlungen, ausnahmen=ausnahmen, dienste=dienste))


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

    umgebung = {"__builtins__": {"range": range, "len": len, "abs": abs, "min": min, "max": max, "int": int, "bool": bool,
                                 "True": True, "False": False},
                "ein": lambda: rest.pop(0), "aus": lambda x: ausgabe.append(int(x)),
                "text": lambda s: ausgabe.extend(ord(c) for c in s), "zahl": zahl, "zufall": zufall,
                "fuellen": fuellen, "_div": _div, "_mod": _mod}
    exec(compile(baum, "<kaizen-s>", "exec"), umgebung)
    return ausgabe


__all__ = ["MODI", "StrukturFehler", "ZEICHNEN", "befehle", "gegenprobe", "uebersetzen"]
