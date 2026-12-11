# SPDX-License-Identifier: Apache-2.0
"""Entwurf RECHNUNG: ganzzahlige Rechenaufgaben aus Zweck und Testfällen, ohne Fremdmodell (C780).

Befund 01.11.2026 (Owner 31.10. 23:5x: 'einen simplen coding auftrag erkennt es nicht, kein kiz job wird getriggert nix,
das geht so nicht weiter schon wochen'): der Entwurf des Kerns kannte nur drei Schablonen (Prüfsumme, Einheiten,
Kalender); 'addiert zwei Zahlen', 'Fakultät', 'Fibonacci', 'Maximum' … endeten alle mit 'keine Schablone eindeutig
gewählt' (7 von 7 Proben). Hier: eine echte Suche über

* Ausdrücke aus den Eingaben und kleinen Konstanten mit + - * / % min max und Vergleichen (bis drei Operationen),
* feste Schleifenformen (Fakultät, Summe/Quadratsumme 1..n, Fibonacci, Potenz, Quersumme, Stellen, Umkehrzahl,
  Primtest, ggT, kgV, Summe a..b).

Jeder Kandidat hat eine Python-Referenz in der Semantik der VM (64 Bit, DIV zur Null, MOD mit dem Vorzeichen des
Dividenden, zenith.kaizen.semantik) und seinen KIZ-Code. Gewählt wird unter den Kandidaten, die ALLE Testfälle erfüllen:
zuerst die mit den meisten Treffern auf Wörter des Zwecks, dann der kleinste (Occam). Die Herkunft nennt Ausdruck, Zahl
der passenden Kandidaten und die Wahlregel -- 'eindeutig' heißt nur: eindeutig unter diesen Regeln, nicht bewiesen. Den
Beweis gegen die Testfälle führt danach `programmierjob.job()` auf der VM; ein falscher Entwurf wird dort rot, nie grün.
"""
from __future__ import annotations

import itertools
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

from .semantik import KaizenSemantikFehler, add, div, mod, mul, s64, sub

#: Konstanten der Ausdruckssuche
KONSTANTEN = (0, 1, 2, 3, 10)
#: höchstens so viele Operationen je Ausdruck
MAX_OPERATIONEN = 3
#: Zeitgrenze der Suche; erreicht, gilt der beste bis dahin gefundene Stand (die Herkunft nennt es)
ZEIT_S = 8.0
#: höchstens so viele Schleifenschritte je Referenzlauf (Schutz gegen große Eingaben in den Testfällen)
MAX_SCHRITTE = 100_000


#: verschieden viele Eingaben ('Summe aller Eingaben': 1 2 3 4 = 10 ; 5 5 = 10): ein KIZ-Programm kann die Zahl der Eingaben
#: nicht erfahren -- IN ohne weitere Eingabe ist in VM und allen Zielen ein Fehler, einen Befehl dafür gibt es nicht (geprüft
#: 01.11.2026); neue Befehle gibt nur der Owner frei (C780, Regel BEFEHLSSATZ)
EINGABEZAHL_BEDARF = ("die Testfälle haben verschieden viele Eingaben; das kann ein KIZ-Programm heute nicht: es gibt keinen "
                      "Befehl für die Zahl der Eingaben (IN ohne weitere Eingabe ist ein Fehler). Bedarf für einen neuen "
                      "Befehl, den nur der Owner freigibt -- oder gib die Anzahl als erste Eingabe mit")


class _Abbruch(Exception):
    pass


# ================================================================== Ausdrücke
@dataclass(frozen=True)
class _Op:
    name: str            # Anzeige
    befehl: list[str]    # KIZ (Stapel: a b -> a op b)
    f: Callable[[int, int], int]
    woerter: frozenset[str]
    kommutativ: bool = False


def _vergleich(art: str) -> Callable[[int, int], int]:
    return {"==": lambda a, b: int(a == b), "<": lambda a, b: int(a < b), ">": lambda a, b: int(a > b)}[art]


OPS: tuple[_Op, ...] = (
    _Op("+", ["ADD"], add, frozenset({"addier", "addiere", "addiert", "summe", "plus", "zusammen", "add", "addition"}), True),
    _Op("-", ["SUB"], sub, frozenset({"subtrahier", "subtrahiere", "subtrahiert", "differenz", "minus", "abzieh", "subtraktion",
                                      "weniger", "sub"})),
    _Op("*", ["MUL"], mul, frozenset({"multiplizier", "multipliziere", "multipliziert", "produkt", "mal", "mul", "multiplikation",
                                      "quadrat", "quadriert", "verdoppel", "verdoppelt", "doppelt"}), True),
    _Op("/", ["DIV"], div, frozenset({"teil", "teile", "teilt", "geteilt", "dividier", "dividiere", "dividiert",
                                      "quotient", "halbier", "halbiert", "durch", "division"})),
    _Op("%", ["MOD"], mod, frozenset({"rest", "modulo", "mod", "teilbar", "gerade", "ungerade"})),
    _Op("max", ["CALL:@rmax"], lambda a, b: a if a >= b else b,
        frozenset({"maximum", "max", "größte", "groesste", "größere", "groessere", "grösste"}), True),
    _Op("min", ["CALL:@rmin"], lambda a, b: a if a <= b else b,
        frozenset({"minimum", "min", "kleinste", "kleinere"}), True),
    _Op("==", ["EQ"], _vergleich("=="), frozenset({"gleich", "gerade", "ungerade", "ist"}), True),
    _Op("<", ["LT"], _vergleich("<"), frozenset({"kleiner"})),
    _Op(">", ["GT"], _vergleich(">"), frozenset({"größer", "groesser"})),
)


@dataclass(frozen=True)
class _Ausdruck:
    text: str
    groesse: int
    code: tuple[str, ...]
    ops: frozenset[str]
    werte: tuple[Any, ...]     # Wert je Testfall, danach je Probe-Eingabe (None: dort nicht definiert)
    variablen: frozenset[int] = frozenset()   # benutzte Eingaben


def _konst_code(n: int) -> list[str]:
    from .entwurf import konst

    return konst(n)


#: Probe-Eingaben (nach den Testfällen gerechnet): unterscheiden Ausdrücke, die alle Testfälle erfüllen, aber verschieden
#: rechnen -- dann fragt der Entwurf nach statt zu raten (Gegenlesen 01.11.2026: 'durch 7 teilbar' mit
#: 14 -> 1, 15 -> 0, 21 -> 1 ergab '(1 - (x0 % (3 - 10)))', falsch bei 30)
PROBEN: dict[int, tuple[tuple[int, ...], ...]] = {
    1: ((0,), (1,), (2,), (3,), (5,), (8,), (13,), (30,), (100,), (255,)),
    2: ((0, 0), (1, 0), (0, 1), (2, 3), (5, 2), (7, 7), (30, 4), (13, 100)),
    3: ((0, 0, 0), (1, 2, 3), (3, 2, 1), (5, 5, 1), (10, 0, 7), (2, 9, 4)),
}


def _anwenden(f: Callable[[int, int], int], av: tuple[Any, ...], bv: tuple[Any, ...], n: int) -> tuple[Any, ...] | None:
    """Elementweise; ein Fehler in einem Testfall verwirft den Kandidaten, in einer Probe wird es None."""
    aus: list[Any] = []
    for i, (x, y) in enumerate(zip(av, bv)):
        try:
            if x is None or y is None:
                raise ValueError("nicht definiert")
            aus.append(s64(f(x, y)))
        except Exception:  # noqa: BLE001 -- Division durch null u. ä.
            if i < n:
                return None
            aus.append(None)
    return tuple(aus)


def _ausdruecke(k: int, eingaben: list[list[int]], frist: float, n: int | None = None,
                woerter: set[str] | None = None) -> tuple[dict[tuple[Any, ...], _Ausdruck], bool]:
    """Alle Ausdrücke bis MAX_OPERATIONEN, je (Wertesignatur über die Testfall-Eingaben, benutzte Eingaben) nur der
    kleinste. Zweites Ergebnis: ob die Suche vollständig war (sonst Zeitgrenze, das bis dahin Gefundene zählt)."""
    blaetter: list[_Ausdruck] = []
    for i in range(k):
        blaetter.append(_Ausdruck(f"x{i}", 0, (f"LOAD:{i}",), frozenset(), tuple(e[i] for e in eingaben),
                                  frozenset({i})))
    for c in KONSTANTEN:
        blaetter.append(_Ausdruck(str(c), 0, tuple(_konst_code(c)), frozenset(), tuple(c for _ in eingaben)))
    beste: dict[tuple[Any, ...], _Ausdruck] = {}
    stufen: list[list[_Ausdruck]] = [[]]
    for b in blaetter:
        if (b.werte, b.variablen) not in beste:
            beste[(b.werte, b.variablen)] = b
            stufen[0].append(b)
    try:
        _aufbauen(stufen, beste, frist, len(eingaben) if n is None else n, woerter or set())
    except _Abbruch:
        return beste, False
    return beste, True


def _aufbauen(stufen: list[list[_Ausdruck]], beste: dict[tuple[Any, ...], _Ausdruck], frist: float, n: int,
              woerter: set[str]) -> None:
    zwischen: dict[frozenset[str], int] = {}

    def punkte(ops: frozenset[str]) -> int:
        if ops not in zwischen:
            zwischen[ops] = _wortpunkte(woerter, ops)
        return zwischen[ops]

    # 'stufe' (nicht n): n ist die Zahl der Testfälle -- Fehler in einem Testfall verwerfen, in einer Probe None
    for stufe in range(1, MAX_OPERATIONEN + 1):
        neu: dict[tuple[Any, ...], _Ausdruck] = {}   # je Schlüssel einer: ein Ersatz ersetzt, statt anzuhängen
        for links_n in range(stufe):
            rechts_n = stufe - 1 - links_n
            for op in OPS:
                for a in stufen[links_n]:
                    if time.monotonic() > frist:
                        raise _Abbruch
                    for b in stufen[rechts_n]:
                        if op.kommutativ and links_n == rechts_n and a.text > b.text:
                            continue
                        werte = _anwenden(op.f, a.werte, b.werte, n)
                        if werte is None:
                            continue
                        schluessel = (werte, a.variablen | b.variablen)
                        alt = beste.get(schluessel)
                        ops = a.ops | b.ops | {op.name}
                        # gleiche Werte: der kleinere bleibt; bei gleicher Größe der mit mehr Worttreffern (Gegenlesen
                        # 01.11.: 'das Doppelte' behielt '(x0 + x0)' und verlor '(x0 * 2)' mit 'doppelt')
                        if alt is not None and (alt.groesse < stufe or punkte(alt.ops) >= punkte(ops)):
                            continue
                        e = _Ausdruck(f"({a.text} {op.name} {b.text})" if op.name not in ("max", "min")
                                      else f"{op.name}({a.text}, {b.text})", stufe,
                                      (*a.code, *b.code, *op.befehl), ops, werte,
                                      a.variablen | b.variablen)
                        beste[schluessel] = e
                        neu[schluessel] = e
        stufen.append(list(neu.values()))


# ================================================================== Schleifenformen
@dataclass(frozen=True)
class _Form:
    name: str
    stellen: int
    woerter: frozenset[str]
    ref: Callable[[list[int]], int]
    code: Callable[[], list[str]]


def _schritte(n: int) -> int:
    if n > MAX_SCHRITTE:
        raise ValueError("zu viele Schritte")
    return n


def _fak(e: list[int]) -> int:
    acc = 1
    for i in range(1, _schritte(e[0]) + 1):
        acc = mul(acc, i)
    return acc


def _summe_bis(e: list[int]) -> int:
    return sum(range(1, _schritte(e[0]) + 1))


def _quadratsumme(e: list[int]) -> int:
    return sum(i * i for i in range(1, _schritte(e[0]) + 1))


def _fib(e: list[int]) -> int:
    a, b = 0, 1
    for _ in range(_schritte(e[0])):
        a, b = b, add(a, b)
    return a


def _potenz(e: list[int]) -> int:
    acc = 1
    for _ in range(_schritte(e[1])):
        acc = mul(acc, e[0])
    return acc


def _quersumme(e: list[int]) -> int:
    n = e[0]
    if n < 0:
        raise ValueError("negativ")
    return sum(int(z) for z in str(n))


def _stellen(e: list[int]) -> int:
    if e[0] < 0:
        raise ValueError("negativ")
    return len(str(e[0]))


def _umkehr(e: list[int]) -> int:
    if e[0] < 0:
        raise ValueError("negativ")
    return int(str(e[0])[::-1])


def _prim(e: list[int]) -> int:
    n = e[0]
    if n < 2:
        return 0
    d = 2
    while d * d <= n:
        if n % d == 0:
            return 0
        d += 1
        _schritte(d)
    return 1


def _ggt(e: list[int]) -> int:
    a, b = abs(e[0]), abs(e[1])
    while b:
        a, b = b, a % b
    return a


def _kgv(e: list[int]) -> int:
    g = _ggt(e)
    if g == 0:
        raise ValueError("kgV von 0")
    return abs(e[0] * e[1]) // g


def _summe_von_bis(e: list[int]) -> int:
    a, b = e
    _schritte(abs(b - a))
    return sum(range(a, b + 1))


# KIZ: Zelle 0 = n (bzw. a), 1 = b, 2.. Hilfszellen; jede Form endet mit 'DUP OUT HALT' wie die übrigen Schablonen
def _code_akkumulator(start: int, schritt: list[str]) -> list[str]:
    """acc = start; solange n > 0: acc = schritt(acc, n); n -= 1. Zelle 0 = n, Zelle 1 = acc."""
    return ["IN", "STORE:0", *_konst_code(start), "STORE:1", "k:", "LOAD:0", "PUSHI:0", "GT", "JZ:@e",
            *schritt, "STORE:1", "LOAD:0", "PUSHI:1", "SUB", "STORE:0", "JMP:@k", "e:", "LOAD:1", "DUP", "OUT", "HALT"]


def _code_fak() -> list[str]:
    return _code_akkumulator(1, ["LOAD:1", "LOAD:0", "MUL"])


def _code_summe_bis() -> list[str]:
    return _code_akkumulator(0, ["LOAD:1", "LOAD:0", "ADD"])


def _code_quadratsumme() -> list[str]:
    return _code_akkumulator(0, ["LOAD:1", "LOAD:0", "LOAD:0", "MUL", "ADD"])


def _code_fib() -> list[str]:
    # a (1) = 0, b (2) = 1; n-mal: t = a + b; a = b; b = t
    return ["IN", "STORE:0", "PUSHI:0", "STORE:1", "PUSHI:1", "STORE:2", "k:", "LOAD:0", "PUSHI:0", "GT", "JZ:@e",
            "LOAD:1", "LOAD:2", "ADD", "LOAD:2", "STORE:1", "STORE:2", "LOAD:0", "PUSHI:1", "SUB", "STORE:0", "JMP:@k",
            "e:", "LOAD:1", "DUP", "OUT", "HALT"]


def _code_potenz() -> list[str]:
    # Basis (0), Exponent (1), acc (2)
    return ["IN", "STORE:0", "IN", "STORE:1", "PUSHI:1", "STORE:2", "k:", "LOAD:1", "PUSHI:0", "GT", "JZ:@e",
            "LOAD:2", "LOAD:0", "MUL", "STORE:2", "LOAD:1", "PUSHI:1", "SUB", "STORE:1", "JMP:@k",
            "e:", "LOAD:2", "DUP", "OUT", "HALT"]


def _code_ziffern(schritt: list[str], start: int, *, mindestens_eins: bool = False) -> list[str]:
    """Ziffernschleife: solange n > 0: acc = schritt(acc, n % 10); n = n / 10. Zelle 0 = n, 1 = acc."""
    code = ["IN", "STORE:0", *_konst_code(start), "STORE:1", "k:", "LOAD:0", "PUSHI:0", "GT", "JZ:@e",
            *schritt, "STORE:1", "LOAD:0", "PUSHI:10", "DIV", "STORE:0", "JMP:@k", "e:", "LOAD:1"]
    if mindestens_eins:   # 0 hat eine Stelle
        code += ["DUP", "PUSHI:0", "EQ", "JZ:@f", "POP", "PUSHI:1", "f:"]
    return code + ["DUP", "OUT", "HALT"]


def _code_quersumme() -> list[str]:
    return _code_ziffern(["LOAD:1", "LOAD:0", "PUSHI:10", "MOD", "ADD"], 0)


def _code_stellen() -> list[str]:
    return _code_ziffern(["LOAD:1", "PUSHI:1", "ADD"], 0, mindestens_eins=True)


def _code_umkehr() -> list[str]:
    return _code_ziffern(["LOAD:1", "PUSHI:10", "MUL", "LOAD:0", "PUSHI:10", "MOD", "ADD"], 0)


def _code_prim() -> list[str]:
    # n (0), d (1); n < 2 -> 0; solange d*d <= n: n % d == 0 -> 0; d += 1; -> 1
    return ["IN", "STORE:0", "LOAD:0", "PUSHI:2", "LT", "JZ:@w", "PUSHI:0", "DUP", "OUT", "HALT",
            "w:", "PUSHI:2", "STORE:1", "k:", "LOAD:1", "LOAD:1", "MUL", "LOAD:0", "LE", "JZ:@ja",
            "LOAD:0", "LOAD:1", "MOD", "PUSHI:0", "EQ", "JZ:@n", "PUSHI:0", "DUP", "OUT", "HALT",
            "n:", "LOAD:1", "PUSHI:1", "ADD", "STORE:1", "JMP:@k", "ja:", "PUSHI:1", "DUP", "OUT", "HALT"]


# ------------------------------------------------------------ Regel ZAEHLER (03.11.2026, bedingter Zähler über [1..x])
def _teilt_x(i: int, x: int) -> bool:
    return i != 0 and x % i == 0


def _ist_prim_zelle(i: int) -> bool:
    if i < 2:
        return False
    d = 2
    while d * d <= i:
        if i % d == 0:
            return False
        d += 1
        _schritte(d)
    return True


def _zaehler_ref(bedingung: Any) -> Any:
    def ref(e: list[int]) -> int:
        x = e[0]
        aus = 0
        for i in range(1, max(0, x) + 1):
            _schritte(i)
            if bedingung(i, x):
                aus += 1
        return aus
    return ref


def _zaehler_code(bedingung_code: list[str]) -> list[str]:
    """Zähle, wie viele i in [1..x] eine Bedingung erfüllen; `bedingung_code` liest x aus Zelle 0 und i aus Zelle 1
    und lässt genau ein 0/1 auf dem Stapel (1 = zählen)."""
    return ["IN", "STORE:0", "PUSHI:0", "STORE:2", "PUSHI:1", "STORE:1",
            "k:", "LOAD:1", "LOAD:0", "GT", "JNZ:@e",
            *bedingung_code, "JZ:@weiter",
            "LOAD:2", "PUSHI:1", "ADD", "STORE:2",
            "weiter:", "LOAD:1", "PUSHI:1", "ADD", "STORE:1", "JMP:@k",
            "e:", "LOAD:2", "DUP", "OUT", "HALT"]


#: i teilt x (Divisorenzahl)
_BEDINGUNG_TEILT_X: list[str] = ["LOAD:0", "LOAD:1", "MOD", "PUSHI:0", "EQ"]
#: i ist prim, i aus Zelle 1, Hilfszelle 3 (wie `_code_prim`, nur ohne eigenes IN/OUT/HALT)
_BEDINGUNG_PRIM: list[str] = [
    "LOAD:1", "PUSHI:2", "LT", "JZ:@pw", "PUSHI:0", "JMP:@pdone",
    "pw:", "PUSHI:2", "STORE:3",
    "pk:", "LOAD:3", "LOAD:3", "MUL", "LOAD:1", "LE", "JZ:@pja",
    "LOAD:1", "LOAD:3", "MOD", "PUSHI:0", "EQ", "JZ:@pn", "PUSHI:0", "JMP:@pdone",
    "pn:", "LOAD:3", "PUSHI:1", "ADD", "STORE:3", "JMP:@pk",
    "pja:", "PUSHI:1",
    "pdone:",
]


def _ggt_kern(a: int, b: int, t: int) -> list[str]:
    """Zellen a, b (Beträge), Hilfszelle t; Ergebnis in Zelle a."""
    return [f"LOAD:{a}", "ABS", f"STORE:{a}", f"LOAD:{b}", "ABS", f"STORE:{b}",
            "g:", f"LOAD:{b}", "PUSHI:0", "NE", "JZ:@ge", f"LOAD:{a}", f"LOAD:{b}", "MOD", f"STORE:{t}",
            f"LOAD:{b}", f"STORE:{a}", f"LOAD:{t}", f"STORE:{b}", "JMP:@g", "ge:"]


def _code_ggt() -> list[str]:
    return ["IN", "STORE:0", "IN", "STORE:1", *_ggt_kern(0, 1, 2), "LOAD:0", "DUP", "OUT", "HALT"]


def _code_kgv() -> list[str]:
    # Originale in 3, 4; ggT in 0; kgV = |a * b| / ggT
    return ["IN", "DUP", "STORE:0", "STORE:3", "IN", "DUP", "STORE:1", "STORE:4", *_ggt_kern(0, 1, 2),
            "LOAD:3", "LOAD:4", "MUL", "ABS", "LOAD:0", "DIV", "DUP", "OUT", "HALT"]


def _code_summe_von_bis() -> list[str]:
    # i (0) = a, b (1), acc (2): solange i <= b: acc += i; i += 1
    return ["IN", "STORE:0", "IN", "STORE:1", "PUSHI:0", "STORE:2", "k:", "LOAD:0", "LOAD:1", "LE", "JZ:@e",
            "LOAD:2", "LOAD:0", "ADD", "STORE:2", "LOAD:0", "PUSHI:1", "ADD", "STORE:0", "JMP:@k",
            "e:", "LOAD:2", "DUP", "OUT", "HALT"]


FORMEN: tuple[_Form, ...] = (
    _Form("fakultaet(n)", 1, frozenset({"fakultät", "fakultaet", "faktorielle", "factorial"}), _fak, _code_fak),
    _Form("summe(1..n)", 1, frozenset({"summe", "aufsummier", "aufsummiert", "dreieckszahl", "bis"}), _summe_bis,
          _code_summe_bis),
    _Form("quadratsumme(1..n)", 1, frozenset({"quadratsumme", "quadrate", "quadratzahlen"}), _quadratsumme,
          _code_quadratsumme),
    _Form("fibonacci(n)", 1, frozenset({"fibonacci", "fib", "fibonaccizahl"}), _fib, _code_fib),
    _Form("potenz(a, b)", 2, frozenset({"potenz", "hoch", "exponent", "potenzier", "potenziert"}), _potenz, _code_potenz),
    _Form("quersumme(n)", 1, frozenset({"quersumme", "ziffernsumme", "ziffern"}), _quersumme, _code_quersumme),
    _Form("stellen(n)", 1, frozenset({"stellen", "ziffern", "stellenzahl", "anzahl"}), _stellen, _code_stellen),
    _Form("umkehrzahl(n)", 1, frozenset({"umkehr", "umkehrzahl", "rückwärts", "rueckwaerts", "umgedreht", "spiegel"}),
          _umkehr, _code_umkehr),
    _Form("ist_prim(n)", 1, frozenset({"prim", "primzahl", "primzahltest", "prime"}), _prim, _code_prim),
    _Form("ggt(a, b)", 2, frozenset({"ggt", "teiler", "gcd", "größter", "groesster"}), _ggt, _code_ggt),
    _Form("kgv(a, b)", 2, frozenset({"kgv", "vielfache", "vielfaches", "lcm"}), _kgv, _code_kgv),
    _Form("summe(a..b)", 2, frozenset({"summe", "von", "bis", "zwischen"}), _summe_von_bis, _code_summe_von_bis),
    # Regel ZAEHLER (03.11.2026, Auswahl aus der Lückenliste von Lieferung 013, Zeilen #5/#6): bedingter Zähler
    # über [1..x], gemeinsamer Baustein `_zaehler_code`/`_zaehler_ref`; nur mit Owner-freigegebenen isa_v6-Befehlen
    _Form("teileranzahl(n)", 1, frozenset({"teiler", "teileranzahl", "teilerzahl"}), _zaehler_ref(_teilt_x),
          lambda: _zaehler_code(_BEDINGUNG_TEILT_X)),
    _Form("primzahlanzahl(n)", 1, frozenset({"primzahl", "primzahlen", "primzahlanzahl"}),
          _zaehler_ref(lambda i, x: _ist_prim_zelle(i)), lambda: _zaehler_code(_BEDINGUNG_PRIM)),
)

#: Hilfsunterprogramme der Ausdrücke (nur angehängt, wenn benutzt)
_RMAX = ["rmax:", "OVER", "OVER", "LT", "JNZ:@rmax_b", "POP", "RET", "rmax_b:", "SWAP", "POP", "RET"]
_RMIN = ["rmin:", "OVER", "OVER", "GT", "JNZ:@rmin_b", "POP", "RET", "rmin_b:", "SWAP", "POP", "RET"]


def _linear(eingaben: list[list[int]], ziel: tuple[int, ...]) -> tuple[int, int, int] | None:
    """y = (p * x) / q + c (Division wie die VM) aus zwei Fällen mit verschiedenem x, geprüft an allen; kleinstes q
    zuerst (Umrechnungen wie Celsius -> Fahrenheit: p 9, q 5, c 32). Braucht mindestens DREI verschiedene x: durch zwei
    Punkte geht immer eine Gerade (01.11.2026: 12 -> 223, 7 -> 7 ergab sonst '(x0 * 216) / 5 - 295')."""
    paare = sorted({(e[0], y) for e, y in zip(eingaben, ziel)})
    xs = {x for x, _ in paare}
    if len(xs) < 3 or len(xs) != len(paare):
        return None
    (x1, y1), (x2, y2) = paare[0], paare[-1]
    for q in range(1, 13):
        zaehler = (y2 - y1) * q
        if zaehler % (x2 - x1):
            continue
        p = zaehler // (x2 - x1)
        if p == 0:
            continue
        c = y1 - div(p * x1, q)
        if all(div(p * x, q) + c == y for x, y in paare):
            return p, q, c
    return None


#: Allerweltswörter: sie helfen bei der Rangfolge, sind aber kein Fachwort für die Regel WORTBEZUG. 'teiler' bewusst
#: NICHT mehr hier drin (03.11.2026, Regel ZAEHLER): es ist jetzt das Fachwort der Form 'teileranzahl(n)' -- geprüft
#: gegen die ganze Matrix (LEHRE 1108), siehe BERICHT der Lieferung 014
GENERISCH = frozenset({"ist", "von", "bis", "zwischen", "durch", "mal", "zusammen", "anzahl", "ziffern",
                       "größter", "groesster", "gleich", "plus", "minus", "weniger"})


def _wortpunkte(woerter: set[str], ops: frozenset[str]) -> int:
    """Worttreffer der benutzten Operationen -- ohne Allerweltswörter (Gegenlesen 01.11.: 'ist' in 'Prüfen,
    ob … ein Schaltjahr ist' traf '==' und machte die Parität zum Gewinner)."""
    return sum(_treffer(woerter, op.woerter - GENERISCH) for op in OPS if op.name in ops)


def _woerter(zweck: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß0-9]+", zweck)}


def _treffer(woerter: set[str], muster: frozenset[str]) -> int:
    """Wort oder Wortanfang ('addiert' trifft 'addier'); Anfänge erst ab vier Zeichen ('minuten' trifft nicht 'min',
    'malen' nicht 'mal' -- Gegenlesen 01.11.2026)."""
    return sum(1 for m in muster if any(w == m or (len(m) >= 4 and w.startswith(m)) for w in woerter))


def _ausdruck_code(e: _Ausdruck, k: int) -> list[str]:
    kopf = [x for i in range(k) for x in ("IN", f"STORE:{i}")]
    code = [*kopf, *e.code, "DUP", "OUT", "HALT"]
    if "max" in e.ops:
        code += _RMAX
    if "min" in e.ops:
        code += _RMIN
    return code


def entwerfen(zweck: str, faelle: list[dict[str, Any]], *, zeit_s: float = ZEIT_S) -> dict[str, Any]:
    """Entwurf wie `entwurf.entwerfen` (gleiche Antwortform). `faelle` im Entwurfsformat: {eingaben, erwartet_ausgabe |
    erwartet_ergebnis}; jeder Fall braucht dieselbe Zahl Eingaben (1..3) und genau ein erwartetes Ergebnis."""
    from .entwurf import _erwartung

    t0 = time.perf_counter()
    eingaben = [list(f.get("eingaben") or []) for f in faelle]
    erwartet = [_erwartung(f) for f in faelle]
    stellen = {len(e) for e in eingaben}
    if not faelle or None in erwartet:
        return {"ok": False, "grund": "Rechnung: jeder Testfall braucht genau ein erwartetes Ergebnis"}
    if len(faelle) < 2:
        # ein einziger Fall legt fast nichts fest (Primfaktoren 12 -> 2 passt auf die Konstante 2)
        return {"ok": False, "grund": "Rechnung: mindestens zwei Testfälle nötig, ein Fall legt das Programm nicht fest"}
    if len(stellen) > 1:
        from .entwurf_liste import eingabezahl_rat

        return {"ok": False, "grund": "Rechnung: " + EINGABEZAHL_BEDARF + eingabezahl_rat(faelle)}
    if not 1 <= next(iter(stellen)) <= 3:
        return {"ok": False, "grund": "Rechnung: jeder Testfall braucht dieselbe Zahl Eingaben (1 bis 3)"}
    k = next(iter(stellen))
    ziel = tuple(int(w) for w in erwartet)  # type: ignore[arg-type]
    woerter = _woerter(zweck)
    proben = [list(e) for e in PROBEN[k] if list(e) not in eingaben]

    def an_proben(fn: Callable[[list[int]], int]) -> tuple[Any, ...]:
        aus: list[Any] = []
        for e in proben:
            try:
                aus.append(s64(fn(e)))
            except (ValueError, OverflowError, ArithmeticError, KaizenSemantikFehler):
                aus.append(None)
        return tuple(aus)

    # (−Worttreffer, Größe, Text, Code, Art, Ausgaben an den Proben)
    kandidaten: list[tuple[int, int, str, list[str], str, tuple[Any, ...]]] = []
    for f in FORMEN:
        if f.stellen != k:
            continue
        try:
            if tuple(f.ref(e) for e in eingaben) == ziel:
                kandidaten.append((-_treffer(woerter, f.woerter - GENERISCH), 2, f.name, f.code(), "schleife",
                                   an_proben(f.ref)))
        except (ValueError, OverflowError, ZeroDivisionError):
            continue
    if k == 1:
        linear = _linear(eingaben, ziel)
        if linear is not None:
            p, q, c = linear
            kandidaten.append((0, 3, f"(x0 * {p}) / {q} + {c}",
                               ["IN", "STORE:0", "LOAD:0", *_konst_code(p), "MUL", *_konst_code(q), "DIV",
                                *_konst_code(c), "ADD", "DUP", "OUT", "HALT"], "linear",
                               an_proben(lambda e: add(div(mul(e[0], p), q), c))))
    n = len(eingaben)
    alle, vollstaendig = _ausdruecke(k, eingaben + proben, time.monotonic() + zeit_s, n, woerter)
    # ein Programm muss jede Eingabe benutzen -- sonst ist es eine Konstante, kein Entwurf; je verschiedenem Verhalten an
    # den Proben der kleinste Ausdruck
    for (werte, variablen), e in alle.items():
        if werte[:n] == ziel and variablen == frozenset(range(k)):
            punkte = _wortpunkte(woerter, e.ops)
            kandidaten.append((-punkte, e.groesse, e.text, _ausdruck_code(e, k), "ausdruck", werte[n:]))
    if not kandidaten:
        grund = ("Rechnung: kein Ausdruck bis drei Operationen und keine Schleifenform erfüllt alle Testfälle"
                 if vollstaendig else f"Rechnung: Suche nach {zeit_s} s ohne Treffer abgebrochen")
        return {"ok": False, "grund": grund, "schablone": "rechnung"}
    # Rangfolge: kleinste Form zuerst, Worttreffer brechen nur den Gleichstand (sonst schob sich ein größerer Ausdruck mit
    # mehr 'Fachoperationen' vor '(1 - (x0 % 2))', 01.11.2026)
    # benannte Schleifenform mit exaktem Fachwort im Zweck vor Ausdrücken mit nur Wortanfang-Treffer (Gegenlesen
    # B2'': 'größter gemeinsamer Teiler ggT' stand sonst gleichrangig neben '(x1 / (3 % x0))', das 'teil' traf)
    benannt = {f.name for f in FORMEN if woerter & (f.woerter - GENERISCH)}

    def rang(c: tuple[Any, ...]) -> tuple[int, int, int]:
        # Größe, dann benannte Form (exaktes Fachwort), dann Worttreffer -- 'Teiler' traf beim Ausdruck zwei Wortanfänge
        # der Division ('teil', 'teile') und hätte die Form mit dem exakten 'ggt' sonst überholt
        return c[1], 0 if c[4] == "schleife" and c[2] in benannt else 1, c[0]

    kandidaten.sort(key=lambda c: (*rang(c), len(c[3])))
    # Regel WORTBEZUG (01.11.2026: 'Primfaktoren zerlegen' mit 6 7 = 42 ; 3 4 = 12 ergab sonst 'x0 * x1'): nennt der
    # Zweck ein Fachwort einer Form oder Operation, zählen nur Kandidaten, die wenigstens ein Wort des Zwecks treffen
    fach = sorted({m for q in (*FORMEN, *OPS) for m in q.woerter - GENERISCH
                   if _treffer(woerter, frozenset({m}))})
    if fach:
        mit_bezug = [c for c in kandidaten if c[0] < 0]
        if not mit_bezug:
            return {"ok": False, "schablone": "rechnung",
                    "grund": f"Rechnung: der Zweck nennt {', '.join(fach)}, aber kein dazu passender Kandidat erfüllt "
                             f"die Testfälle (gefunden nur {kandidaten[0][2]}) -- lieber kein Programm als ein falsches"}
        kandidaten = mit_bezug
    best = kandidaten[0]
    # Regel EINDEUTIG: gleichrangige Kandidaten (gleiche Größe, gleiche Worttreffer) mit anderem Verhalten an einer Probe
    # -> nachfragen, welches gemeint ist, statt still den ersten zu nehmen
    for c in kandidaten[1:]:
        if rang(c) != rang(best):
            break
        for i, (a, b) in enumerate(zip(best[5], c[5])):
            if a is not None and b is not None and a != b:
                ein = " ".join(map(str, proben[i]))
                return {"ok": False, "schablone": "rechnung", "mehrdeutig": {"eingabe": proben[i], "kandidaten":
                        [{"ausdruck": best[2], "ergebnis": a}, {"ausdruck": c[2], "ergebnis": b}]},
                        "grund": f"Rechnung: mehrdeutig -- {best[2]} und {c[2]} erfüllen alle Testfälle, rechnen aber "
                                 f"bei {ein} verschieden ({a} oder {b}); gib den Testfall '{ein} = <Ergebnis>' dazu"}
    # Regel ZWEI_FAELLE (Gegenlesen 01.11.2026: 'Summe der Teiler' 6 -> 12, 10 -> 18 ergab
    # '(x0 + (3 + (x0 / 2)))', 'Schaltjahr' 2024 -> 1, 2023 -> 0 die Parität): zwei Fälle tragen nur die kleinste Form, die
    # ein Wort des Zwecks trifft (eine Operation oder eine benannte Schleifenform); alles andere braucht einen dritten Fall
    if len(faelle) == 2 and not (best[0] < 0 and (best[4] == "schleife" or best[1] <= 1)):
        return {"ok": False, "schablone": "rechnung",
                "grund": f"Rechnung: zwei Testfälle passen zu zu vielen Programmen (gefunden {best[2]}) -- nenn mir "
                         "mindestens einen dritten Testfall"}
    gleich = [c for c in kandidaten if rang(c) == rang(best)]   # gleiches Verhalten an allen Proben (sonst oben gefragt)
    herkunft = {"autor": "zenith-entwurf", "weg": "suche", "schablone": "rechnung", "art": best[4], "ausdruck": best[2],
                "bausteine": ["konstante", "min_max"] if best[4] == "ausdruck" else ["schleife"],
                "passende_kandidaten": len(kandidaten), "gleichrangig": [c[2] for c in gleich],
                "wahlregel": "alle Testfälle erfüllt; dann meiste Wörter des Zwecks; dann kleinste Form; gleichrangige "
                             "müssen an allen Proben gleich rechnen", "proben": len(proben),
                "suche_vollstaendig": vollstaendig, "modell": None}
    return {"ok": True, "instructions": best[3], "eingabe": "zahlen", "ausgabe": "zahlen",
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


__all__ = ["FORMEN", "KONSTANTEN", "MAX_OPERATIONEN", "OPS", "entwerfen"]
