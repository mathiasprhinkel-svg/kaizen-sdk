# SPDX-License-Identifier: Apache-2.0
"""Entwurf FOLGE und TEXT: Programme mit mehreren Ausgaben aus Zweck und Testfällen, ohne Fremdmodell (C780).

Befund 01.11.2026 09:31 (Owner 31.10.: 'einen simplen coding auftrag erkennt es nicht'): die typischen ersten
Programmieraufträge -- 'Gib Hallo Welt aus', 'die Zahlen 1 bis n', 'Countdown', 'alle Teiler von n', 'die ersten n
Fibonacci-Zahlen' -- scheiterten alle (6 von 6) an 'Rechnung: jeder Testfall braucht genau ein erwartetes Ergebnis'.
Hier zwei Regeln für Testfälle mit mehreren Ausgaben:

* TEXT: ohne Eingaben eine feste Ausgabe, genau die Werte der Testfälle (Text oder Zahlen). Der Kern erfindet keinen Text:
  was ausgegeben wird, steht wörtlich im Auftrag.
* FOLGE: eine Suche über Formen, gebaut aus kleinen Bausteinen (Grenzen, Bedingungen, Glieder):
  `[g(i) für i von a bis b (auf- oder absteigend), falls p(i)]`, `die ersten n Werte g(i) mit p(i)`, die Rekurrenz
  zweiter Ordnung (Fibonacci-Folge); seit Stufe 2 (01.11.2026) dazu die laufende Summe bzw. das laufende Produkt
  (KUMULATIV: Dreieckszahlen, Fakultäten), die ITERATION `a <- h(a)` (Potenzen, Halbieren, Collatz) und die ZIFFERN einer Zahl.
  Zahlen aus dem Zweck ('Vielfache von 11', 'bis 20') sind Konstanten der Suche (vorher fest 3, 5, 7).
  Eine ITERATION, die bis zu einem Halt läuft, hat im erzeugten Programm eine feste Obergrenze von `MAX_GLIEDER` Gliedern
  (Auflage 01.11.: ein Programm, das nie hält, ist sonst möglich); die Herkunft nennt sie.

Dieselben Schutzregeln wie RECHNUNG (Gegenlesen 01.11.): mindestens zwei Fälle (mit Eingaben), jede Eingabe wird
benutzt, Regel WORTBEZUG, Regel EINDEUTIG (gleichrangige Kandidaten, die an einer Probe-Eingabe verschieden rechnen, ergeben
eine Rückfrage mit genau dieser Eingabe), Regel ZWEI_FAELLE. Jeder Kandidat hat eine Python-Referenz in der Semantik der VM
und seinen KIZ-Code; den Beweis gegen die Testfälle führt danach `programmierjob.job()` auf der VM.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from itertools import product
from typing import Any

from .entwurf_rechnung import EINGABEZAHL_BEDARF, PROBEN, _treffer, _woerter
from .semantik import KaizenSemantikFehler, add, div, mod, mul, s64, sub

#: höchstens so viele Schleifenschritte je Referenzlauf
MAX_SCHRITTE = 100_000
#: so viele Ausgaben fasst die VM (OUT: output buffer full)
MAX_AUSGABEN = 4096
#: feste Obergrenze der Glieder einer ITERATION im erzeugten Programm (Auflage 01.11.2026)
MAX_GLIEDER = 1000
#: Zahlen aus dem Zweck, die die Suche als Konstante nimmt: 2 bis 1000, höchstens so viele
ZWECK_KONSTANTEN = 4
#: Zellen der Folgenprogramme: Eingaben 0..2, Laufvariable, Ende, Zähler, Rekurrenz a/b/t, Teiler des Primtests
I, ENDE, ZAEHLER, A, B, T, D = 8, 9, 10, 11, 12, 13, 14


class _ZuGross(Exception):
    pass


def _schritt(n: int) -> None:
    if n > MAX_SCHRITTE:
        raise _ZuGross("zu viele Schritte")


def _konst(n: int) -> list[str]:
    from .entwurf import konst

    return konst(n)


def _erw(fall: dict[str, Any]) -> list[int] | None:
    """Das erwartete Ergebnis eines Testfalls als Liste, `erwartet_ausgabe` oder `erwartet_ergebnis` gelesen; `None`
    bei keinem lesbaren Schlüssel (Befund 03.11.2026 17:47, siehe `entwurf._erwartung_liste`)."""
    from .entwurf import _erwartung_liste

    return _erwartung_liste(fall)


# ================================================================== Bausteine
@dataclass(frozen=True)
class _Teil:
    name: str
    groesse: int
    woerter: frozenset[str]
    eingaben: frozenset[int]
    ref: Callable[..., Any]          # Grenze: ref(x); Bedingung: ref(i, x) -> bool; Glied: ref(i, x) -> int
    code: tuple[str, ...]            # KIZ: legt den Wert (Bedingung: 0/1) auf den Stapel; i liegt in Zelle I


_LEER: frozenset[str] = frozenset()


def zweck_konstanten(zweck: str) -> tuple[int, ...]:
    """Zahlen aus dem Zweck ('Vielfache von 11', 'bis 20'): 2 bis 1000, in Reihenfolge, ohne Doppelte, höchstens
    ZWECK_KONSTANTEN. Sie ersetzen die frühere feste Liste 3, 5, 7 (Gegenlesen 01.11.: 'durch 11 teilbar')."""
    aus: list[int] = []
    for z in re.findall(r"(?<![\d.,-])\d{1,4}(?![\d.,])", zweck):
        n = int(z)
        if 2 <= n <= 1000 and n not in aus:
            aus.append(n)
    return tuple(aus[:ZWECK_KONSTANTEN])


#: Gegenlesen (01.11. 10:41): 'Zahlen verdoppeln' (3 = 2 4 6) war in Stufe 1 grün und scheiterte in Stufe 2, weil nur
#: die Iteration 'verdoppeln' trug -- ein Wort, das zwei Bausteine meinen, steht deshalb an beiden
_VERDOPPELN = frozenset({"doppelt", "doppelte", "doppelten", "verdoppel", "verdoppelt", "verdoppeln", "verdopple"})


def _grenzen(k: int, konst: tuple[int, ...] = ()) -> list[_Teil]:
    aus = [_Teil(str(c), 0, _LEER, frozenset(), lambda x, c=c: c, tuple(_konst(c)))
           for c in dict.fromkeys((0, 1, 2, 10, *konst))]
    for j in range(k):
        aus.append(_Teil(f"x{j}", 0, _LEER, frozenset({j}), lambda x, j=j: x[j], (f"LOAD:{j}",)))
        aus.append(_Teil(f"x{j} - 1", 1, _LEER, frozenset({j}), lambda x, j=j: sub(x[j], 1), (f"LOAD:{j}", "PUSHI:1", "SUB")))
        aus.append(_Teil(f"2 * x{j}", 1, _LEER, frozenset({j}), lambda x, j=j: mul(2, x[j]), ("PUSHI:2", f"LOAD:{j}", "MUL")))
    return aus


def _ist_prim(n: int) -> bool:
    if n < 2:
        return False
    d = 2
    while d * d <= n:
        if n % d == 0:
            return False
        d += 1
        _schritt(d)
    return True


#: Primtest der Zahl in Zelle I, Ergebnis 0/1 auf dem Stapel (Hilfszelle D)
_PRIM_CODE = (f"LOAD:{I}", "PUSHI:2", "LT", "JZ:@pw", "PUSHI:0", "JMP:@pe",
              "pw:", "PUSHI:2", f"STORE:{D}",
              "pk:", f"LOAD:{D}", f"LOAD:{D}", "MUL", f"LOAD:{I}", "GT", "JNZ:@pj",
              f"LOAD:{I}", f"LOAD:{D}", "MOD", "PUSHI:0", "EQ", "JZ:@pn", "PUSHI:0", "JMP:@pe",
              "pn:", f"LOAD:{D}", "PUSHI:1", "ADD", f"STORE:{D}", "JMP:@pk",
              "pj:", "PUSHI:1", "pe:")


def _teilt(a: int, b: int) -> bool:
    """a teilt b (VM: MOD durch null ist ein Fehler)."""
    if a == 0:
        raise ZeroDivisionError("MOD by zero")
    return mod(b, a) == 0


def _bedingungen(k: int, konst: tuple[int, ...] = ()) -> list[_Teil]:
    aus = [_Teil("immer", 0, _LEER, frozenset(), lambda i, x: True, ()),
           _Teil("i gerade", 1, frozenset({"gerade", "geraden"}), frozenset(), lambda i, x: mod(i, 2) == 0,
                 (f"LOAD:{I}", "PUSHI:2", "MOD", "PUSHI:0", "EQ")),
           _Teil("i ungerade", 1, frozenset({"ungerade", "ungeraden"}), frozenset(), lambda i, x: mod(i, 2) != 0,
                 (f"LOAD:{I}", "PUSHI:2", "MOD", "PUSHI:0", "NE")),
           _Teil("i prim", 1, frozenset({"prim", "primzahl", "primzahlen"}), frozenset(), lambda i, x: _ist_prim(i),
                 _PRIM_CODE)]
    for c in konst:
        aus.append(_Teil(f"{c} teilt i", 1, frozenset({"vielfache", "vielfachen", "teilbar"}), frozenset(),
                         lambda i, x, c=c: _teilt(c, i), (f"LOAD:{I}", *_konst(c), "MOD", "PUSHI:0", "EQ")))
    for j in range(k):
        aus.append(_Teil(f"i teilt x{j}", 1, frozenset({"teiler", "teilern", "teilt"}), frozenset({j}),
                         lambda i, x, j=j: _teilt(i, x[j]), (f"LOAD:{j}", f"LOAD:{I}", "MOD", "PUSHI:0", "EQ")))
        aus.append(_Teil(f"x{j} teilt i", 1, frozenset({"vielfache", "vielfachen", "teilbar"}), frozenset({j}),
                         lambda i, x, j=j: _teilt(x[j], i), (f"LOAD:{I}", f"LOAD:{j}", "MOD", "PUSHI:0", "EQ")))
    return aus


#: Wörter von i * x und i * c -- ohne 'reihe': als Wortanfang traf es 'Reihenfolge' und 'der Reihe nach', WORTBEZUG verlangte dann
#: ein Einmaleins (Gegenlesen 01.11. 11:22, Altfehler aus Stufe 1)
_MAL = frozenset({"mal", "einmaleins", "vielfache", "vielfachen"})


def _glieder(k: int, konst: tuple[int, ...] = ()) -> list[_Teil]:
    aus = [_Teil("i", 0, _LEER, frozenset(), lambda i, x: i, (f"LOAD:{I}",)),
           _Teil("i * i", 1, frozenset({"quadrat", "quadrate", "quadratzahl", "quadratzahlen"}), frozenset(),
                 lambda i, x: mul(i, i), (f"LOAD:{I}", f"LOAD:{I}", "MUL")),
           _Teil("i * i * i", 1, frozenset({"kubik", "kubikzahl", "kubikzahlen"}), frozenset(),
                 lambda i, x: mul(mul(i, i), i), (f"LOAD:{I}", f"LOAD:{I}", "MUL", f"LOAD:{I}", "MUL")),
           _Teil("2 * i", 1, _VERDOPPELN, frozenset(),
                 lambda i, x: mul(2, i), ("PUSHI:2", f"LOAD:{I}", "MUL"))]
    for j in range(k):
        aus.append(_Teil(f"i * x{j}", 1, _MAL,
                         frozenset({j}), lambda i, x, j=j: mul(i, x[j]), (f"LOAD:{I}", f"LOAD:{j}", "MUL")))
    for c in konst:
        aus.append(_Teil(f"i * {c}", 1, _MAL,
                         frozenset(), lambda i, x, c=c: mul(i, c), (f"LOAD:{I}", *_konst(c), "MUL")))
    return aus


# ------------------------------------------------------------------ ITERATION: Start, Schritt a <- h(a), Halt
#: Schritte (Name, Größe, Wörter, Eingabe oder None, Referenz h(a, x), KIZ: neuer Wert aus Zelle A auf den Stapel)
#: Fachwörter der Stufe 2 -- nur Wörter, die die Form wirklich benennen: 'laufende', 'einzeln', 'stellen' und 'hoch' sind
#: Allerweltswörter ('laufende Nummern', 'einzeln ausgeben', 'hochzählen') und würden über WORTBEZUG die neue Form erzwingen
_KUMULATIV_SUMME = frozenset({"dreieckszahl", "dreieckszahlen", "kumulativ", "kumuliert", "teilsumme", "teilsummen",
                              "aufsummiert", "aufsummieren"})
_KUMULATIV_PRODUKT = frozenset({"fakultäten", "fakultaeten", "kumulativ", "kumuliert"})
_COLLATZ = frozenset({"collatz", "ulam", "syracuse"})
_ZIFFERN = frozenset({"ziffer", "ziffern"})
_PRIMFAKTOREN = frozenset({"primfaktor", "primfaktoren", "primfaktorzerlegung", "faktorisier", "faktorisiere",
                            "faktorisieren", "faktorzerlegung"})
_BINAER = frozenset({"binär", "binaer", "binärdarstellung", "binaerdarstellung", "dualzahl", "dualdarstellung",
                      "bits", "bitdarstellung", "zweiersystem"})
_TRIBONACCI_WOERTER = frozenset({"tribonacci"})


def _schritte_iteration(k: int, konst: tuple[int, ...]) -> list[_Teil]:
    potenz = frozenset({"potenz", "potenzen", "zweierpotenz", "zweierpotenzen"})
    aus = [_Teil("2 * a", 1, potenz | _VERDOPPELN, frozenset(),
                 lambda a, x: mul(a, 2), (f"LOAD:{A}", "PUSHI:2", "MUL")),
           _Teil("a / 2", 1, frozenset({"halbier", "halbiert", "halbieren", "halbiere", "halbe"}), frozenset(),
                 lambda a, x: div(a, 2), (f"LOAD:{A}", "PUSHI:2", "DIV")),
           _Teil("collatz(a)", 1, _COLLATZ, frozenset(), lambda a, x: div(a, 2) if mod(a, 2) == 0 else add(mul(a, 3), 1),
                 (f"LOAD:{A}", "PUSHI:2", "MOD", "JZ:@cg", f"LOAD:{A}", "PUSHI:3", "MUL", "PUSHI:1", "ADD", "JMP:@ce",
                  "cg:", f"LOAD:{A}", "PUSHI:2", "DIV", "ce:"))]
    for j in range(k):
        aus.append(_Teil(f"a * x{j}", 1, potenz, frozenset({j}), lambda a, x, j=j: mul(a, x[j]),
                         (f"LOAD:{A}", f"LOAD:{j}", "MUL")))
    for c in konst:
        aus.append(_Teil(f"a * {c}", 1, potenz, frozenset(), lambda a, x, c=c: mul(a, c), (f"LOAD:{A}", *_konst(c), "MUL")))
    return aus


#: Richtung des Bereichs
_AB = frozenset({"rückwärts", "rueckwaerts", "countdown", "absteigend", "abwärts", "abwaerts", "herunter", "runter"})
_REKURRENZ = ((0, 1), (1, 1), (2, 1))
_REKURRENZ_WOERTER = frozenset({"fibonacci", "fib", "fibonaccifolge", "fibonaccizahlen", "lucas"})


def _vokabular(k: int) -> frozenset[str]:
    """Alle Fachwörter der Regel FOLGE (für WORTBEZUG)."""
    w: set[str] = (set(_AB) | _REKURRENZ_WOERTER | _KUMULATIV_SUMME | _KUMULATIV_PRODUKT | _ZIFFERN | _PRIMFAKTOREN
                   | _BINAER | _TRIBONACCI_WOERTER | _WIEDERHOLUNG)
    for t in (*_bedingungen(k, (2,)), *_glieder(k, (2,)), *_schritte_iteration(k, (2,))):
        w |= t.woerter
    return frozenset(w)


# ================================================================== Kandidaten
@dataclass(frozen=True)
class _Kandidat:
    text: str
    groesse: int
    woerter: frozenset[str]
    eingaben: frozenset[int]
    ref: Callable[[list[int]], list[int]]
    rumpf: tuple[str, ...]           # Code nach dem Einlesen der Eingaben, endet mit HALT
    obergrenze: int | None = None    # feste Obergrenze der Glieder im Programm (ITERATION)


def _ausgeben(aus: list[int], wert: int) -> None:
    aus.append(s64(wert))
    if len(aus) > MAX_AUSGABEN:
        raise _ZuGross("zu viele Ausgaben")


def _bereich(s: _Teil, e: _Teil, ab: bool, p: _Teil, g: _Teil) -> _Kandidat:
    def ref(x: list[int]) -> list[int]:
        i, ende, aus = s.ref(x), e.ref(x), []
        _schritt(abs(ende - i))
        while (i >= ende) if ab else (i <= ende):
            if p.ref(i, x):
                _ausgeben(aus, g.ref(i, x))
            i = i - 1 if ab else i + 1
        return aus

    pruefen = (*p.code, "JZ:@n") if p.code else ()
    rumpf = (*s.code, f"STORE:{I}", *e.code, f"STORE:{ENDE}",
             "k:", f"LOAD:{I}", f"LOAD:{ENDE}", "LT" if ab else "GT", "JNZ:@e",
             *pruefen, *g.code, "OUT",
             "n:", f"LOAD:{I}", "PUSHI:1", "SUB" if ab else "ADD", f"STORE:{I}", "JMP:@k", "e:", "HALT")
    falls = f", falls {p.name}" if p.groesse else ""
    text = f"[{g.name} für i von {s.name} bis {e.name}{' absteigend' if ab else ''}{falls}]"
    return _Kandidat(text, s.groesse + e.groesse + p.groesse + g.groesse, (_AB if ab else _LEER) | p.woerter | g.woerter,
                     s.eingaben | e.eingaben | p.eingaben | g.eingaben, ref, rumpf)


#: Fachwort der Regel WIEDERHOLUNG (03.11.2026, PROGRAMMIERJOB.md: 'weitere Folgen ... Wiederholungen')
_WIEDERHOLUNG = frozenset({"wiederholung", "wiederholungen", "wiederholt", "zweimal", "dreimal", "mehrfach"})


def _bereich_wdh(s: _Teil, e: _Teil, ab: bool, g: _Teil, r: int) -> _Kandidat:
    """Wie `_bereich`, aber jeder Wert g(i) kommt r-mal hintereinander (Regel WIEDERHOLUNG, kein Baustein für eine
    Bedingung -- die Form ist schon ohne Bedingung häufig genug ('Zahlen 1 bis n je zweimal'))."""
    def ref(x: list[int]) -> list[int]:
        i, ende, aus = s.ref(x), e.ref(x), []
        _schritt(abs(ende - i) * r)
        while (i >= ende) if ab else (i <= ende):
            for _ in range(r):
                _ausgeben(aus, g.ref(i, x))
            i = i - 1 if ab else i + 1
        return aus

    wiederholt = tuple(x for _ in range(r) for x in (*g.code, "OUT"))
    rumpf = (*s.code, f"STORE:{I}", *e.code, f"STORE:{ENDE}",
             "k:", f"LOAD:{I}", f"LOAD:{ENDE}", "LT" if ab else "GT", "JNZ:@e",
             *wiederholt,
             f"LOAD:{I}", "PUSHI:1", "SUB" if ab else "ADD", f"STORE:{I}", "JMP:@k", "e:", "HALT")
    text = f"[{g.name} für i von {s.name} bis {e.name}{' absteigend' if ab else ''}, je {r}-mal]"
    return _Kandidat(text, s.groesse + e.groesse + g.groesse + 1, (_AB if ab else _LEER) | g.woerter | _WIEDERHOLUNG,
                     s.eingaben | e.eingaben | g.eingaben, ref, rumpf)


def _erste(j: int, start: int, p: _Teil, g: _Teil) -> _Kandidat:
    def ref(x: list[int]) -> list[int]:
        aus: list[int] = []
        i, gefunden, schritte = start, 0, 0
        while gefunden < x[j]:
            schritte += 1
            _schritt(schritte)
            if p.ref(i, x):
                _ausgeben(aus, g.ref(i, x))
                gefunden += 1
            i += 1
        return aus

    pruefen = (*p.code, "JZ:@n") if p.code else ()
    rumpf = ("PUSHI:0", f"STORE:{ZAEHLER}", *_konst(start), f"STORE:{I}",
             "k:", f"LOAD:{ZAEHLER}", f"LOAD:{j}", "LT", "JZ:@e",
             *pruefen, *g.code, "OUT", f"LOAD:{ZAEHLER}", "PUSHI:1", "ADD", f"STORE:{ZAEHLER}",
             "n:", f"LOAD:{I}", "PUSHI:1", "ADD", f"STORE:{I}", "JMP:@k", "e:", "HALT")
    mit = f" mit {p.name}" if p.groesse else ""
    return _Kandidat(f"die ersten x{j} Werte {g.name} ab i = {start}{mit}", 1 + p.groesse + g.groesse + (start != 1),
                     p.woerter | g.woerter, frozenset({j}) | p.eingaben | g.eingaben, ref, rumpf)


def _rekurrenz(j: int, a0: int, a1: int) -> _Kandidat:
    def ref(x: list[int]) -> list[int]:
        a, b, aus = a0, a1, []
        _schritt(x[j])
        for _ in range(max(0, x[j])):
            _ausgeben(aus, a)
            a, b = b, add(a, b)
        return aus

    rumpf = (*_konst(a0), f"STORE:{A}", *_konst(a1), f"STORE:{B}", f"LOAD:{j}", f"STORE:{ZAEHLER}",
             "k:", f"LOAD:{ZAEHLER}", "PUSHI:0", "GT", "JZ:@e", f"LOAD:{A}", "OUT",
             f"LOAD:{A}", f"LOAD:{B}", "ADD", f"STORE:{T}", f"LOAD:{B}", f"STORE:{A}", f"LOAD:{T}", f"STORE:{B}",
             f"LOAD:{ZAEHLER}", "PUSHI:1", "SUB", f"STORE:{ZAEHLER}", "JMP:@k", "e:", "HALT")
    return _Kandidat(f"fibonacci_folge(x{j}) ab {a0}, {a1}", 1 + ((a0, a1) != (0, 1)), _REKURRENZ_WOERTER, frozenset({j}),
                     ref, rumpf)


def _tribonacci(j: int) -> _Kandidat:
    """Die ersten x_j Glieder der Tribonacci-Folge (0, 0, 1, 1, 2, 4, 7, 13, ...; jedes Glied die Summe der drei
    vorigen, ab 0, 0, 1)."""
    def ref(x: list[int]) -> list[int]:
        a, b, c, aus = 0, 0, 1, []
        _schritt(x[j])
        for _ in range(max(0, x[j])):
            _ausgeben(aus, a)
            a, b, c = b, c, add(add(a, b), c)
        return aus

    rumpf = ("PUSHI:0", f"STORE:{A}", "PUSHI:0", f"STORE:{B}", "PUSHI:1", f"STORE:{D}",
             f"LOAD:{j}", f"STORE:{ZAEHLER}",
             "k:", f"LOAD:{ZAEHLER}", "PUSHI:0", "GT", "JZ:@e", f"LOAD:{A}", "OUT",
             f"LOAD:{A}", f"LOAD:{B}", "ADD", f"LOAD:{D}", "ADD", f"STORE:{T}",
             f"LOAD:{B}", f"STORE:{A}", f"LOAD:{D}", f"STORE:{B}", f"LOAD:{T}", f"STORE:{D}",
             f"LOAD:{ZAEHLER}", "PUSHI:1", "SUB", f"STORE:{ZAEHLER}", "JMP:@k", "e:", "HALT")
    return _Kandidat(f"tribonacci_folge(x{j})", 1, _TRIBONACCI_WOERTER, frozenset({j}), ref, rumpf)


def _kumulativ(s: _Teil, e: _Teil, g: _Teil, produkt: bool) -> _Kandidat:
    """Laufende Summe bzw. laufendes Produkt von g(i) für i von s bis e (Dreieckszahlen, Fakultäten)."""
    def ref(x: list[int]) -> list[int]:
        i, ende, acc, aus = s.ref(x), e.ref(x), 1 if produkt else 0, []
        _schritt(abs(ende - i))
        while i <= ende:
            acc = mul(acc, g.ref(i, x)) if produkt else add(acc, g.ref(i, x))
            _ausgeben(aus, acc)
            i += 1
        return aus

    rumpf = (*s.code, f"STORE:{I}", *e.code, f"STORE:{ENDE}", "PUSHI:1" if produkt else "PUSHI:0", f"STORE:{A}",
             "k:", f"LOAD:{I}", f"LOAD:{ENDE}", "GT", "JNZ:@e",
             f"LOAD:{A}", *g.code, "MUL" if produkt else "ADD", f"STORE:{A}", f"LOAD:{A}", "OUT",
             f"LOAD:{I}", "PUSHI:1", "ADD", f"STORE:{I}", "JMP:@k", "e:", "HALT")
    art = "laufendes Produkt" if produkt else "laufende Summe"
    return _Kandidat(f"{art} von {g.name} für i von {s.name} bis {e.name}", 1 + s.groesse + e.groesse + g.groesse,
                     (_KUMULATIV_PRODUKT if produkt else _KUMULATIV_SUMME) | g.woerter, s.eingaben | e.eingaben | g.eingaben,
                     ref, rumpf)


#: Halt einer ITERATION: (Name, Größe, Eingabe oder None, Bedingung vor der Ausgabe als Referenz und KIZ, Halt nach a = 1)
def _halte(k: int) -> list[tuple[str, int, int | None, Callable[[int, list[int], int], bool] | None, tuple[str, ...], bool]]:
    aus: list[tuple[str, int, int | None, Callable[[int, list[int], int], bool] | None, tuple[str, ...], bool]] = [
        ("solange a > 0", 0, None, lambda a, x, n: a > 0, (f"LOAD:{A}", "PUSHI:0", "GT"), False),
        # 'bis a = 1' prüft vorher auch a > 0: ab 0 (Collatz und Halbieren bleiben dort bei 0) gäbe es sonst MAX_GLIEDER
        # Nullen statt keiner Ausgabe, und 'Halbieren bis 0' wurde an der Probe 0 mehrdeutig (01.11.2026)
        ("bis a = 1 (einschließlich)", 0, None, lambda a, x, n: a > 0, (f"LOAD:{A}", "PUSHI:0", "GT"), True)]
    for j in range(k):
        aus.append((f"x{j} Glieder", 0, j, lambda a, x, n, j=j: n < x[j], (f"LOAD:{ZAEHLER}", f"LOAD:{j}", "LT"), False))
        aus.append((f"solange a <= x{j}", 0, j, lambda a, x, n, j=j: a <= x[j], (f"LOAD:{A}", f"LOAD:{j}", "LE"), False))
    return aus


def _iteration(start: _Teil, h: _Teil, halt: tuple[str, int, int | None, Any, tuple[str, ...], bool]) -> _Kandidat:
    """a = start; höchstens MAX_GLIEDER Glieder: (Halt vorher prüfen) a ausgeben (bei 'bis a = 1': danach halten); a = h(a).
    Die Obergrenze steht im erzeugten Programm, nicht nur in der Referenz (Auflage 01.11.2026)."""
    name, groesse, j, vorher, vorher_code, bis_eins = halt

    def ref(x: list[int]) -> list[int]:
        a, aus = start.ref(x), []
        for n in range(MAX_GLIEDER):
            if vorher is not None and not vorher(a, x, n):
                break
            _ausgeben(aus, a)
            if bis_eins and a == 1:
                break
            a = h.ref(a, x)
        return aus

    pruefen = (*vorher_code, "JZ:@e") if vorher_code else ()
    danach = (f"LOAD:{A}", "PUSHI:1", "EQ", "JNZ:@e") if bis_eins else ()
    rumpf = (*start.code, f"STORE:{A}", "PUSHI:0", f"STORE:{ZAEHLER}",
             "k:", f"LOAD:{ZAEHLER}", *_konst(MAX_GLIEDER), "LT", "JZ:@e",
             *pruefen, f"LOAD:{A}", "OUT", f"LOAD:{ZAEHLER}", "PUSHI:1", "ADD", f"STORE:{ZAEHLER}", *danach,
             *h.code, f"STORE:{A}", "JMP:@k", "e:", "HALT")
    eingaben = start.eingaben | h.eingaben | (frozenset({j}) if j is not None else frozenset())
    return _Kandidat(f"iteriere a <- {h.name} ab a = {start.name}, {name} (höchstens {MAX_GLIEDER} Glieder)",
                     1 + start.groesse + h.groesse + groesse, h.woerter, eingaben, ref, rumpf, MAX_GLIEDER)


def _ziffern(j: int, rueckwaerts: bool) -> _Kandidat:
    """Die Ziffern von x_j einzeln, von vorn oder von hinten (0 hat die Ziffer 0, negative Zahlen sind nicht definiert)."""
    def ref(x: list[int]) -> list[int]:
        if x[j] < 0:
            raise ValueError("negativ")
        ziffern = [int(z) for z in str(x[j])]
        return ziffern[::-1] if rueckwaerts else ziffern

    if rueckwaerts:
        rumpf = (f"LOAD:{j}", "PUSHI:0", "LT", "JNZ:@e", f"LOAD:{j}", f"STORE:{A}",
                 "k:", f"LOAD:{A}", "PUSHI:10", "MOD", "OUT", f"LOAD:{A}", "PUSHI:10", "DIV", f"STORE:{A}",
                 f"LOAD:{A}", "PUSHI:0", "GT", "JNZ:@k", "e:", "HALT")
    else:
        # p = größte Zehnerpotenz <= n (über n / p >= 10, ohne Überlauf von p * 10); dann je Stelle (n / p) % 10
        rumpf = (f"LOAD:{j}", "PUSHI:0", "LT", "JNZ:@e", "PUSHI:1", f"STORE:{T}",
                 "p:", f"LOAD:{j}", f"LOAD:{T}", "DIV", "PUSHI:10", "LT", "JNZ:@k",
                 f"LOAD:{T}", "PUSHI:10", "MUL", f"STORE:{T}", "JMP:@p",
                 "k:", f"LOAD:{T}", "PUSHI:0", "GT", "JZ:@e", f"LOAD:{j}", f"LOAD:{T}", "DIV", "PUSHI:10", "MOD", "OUT",
                 f"LOAD:{T}", "PUSHI:10", "DIV", f"STORE:{T}", "JMP:@k", "e:", "HALT")
    return _Kandidat(f"ziffern(x{j}){' rückwärts' if rueckwaerts else ''}", 1 + rueckwaerts,
                     _ZIFFERN | (_AB if rueckwaerts else _LEER), frozenset({j}), ref, rumpf)


def _primfaktoren(j: int) -> _Kandidat:
    """Primfaktoren von x_j aufsteigend, mit Vielfachheit (z. B. 12 -> 2, 2, 3; 7 -> 7; 1 -> keine Ausgabe); x_j < 2
    ist nicht definiert (kleinste Primzahl ist 2)."""
    def ref(x: list[int]) -> list[int]:
        if x[j] < 2:
            raise ValueError("kleiner als 2")
        n, aus, d = x[j], [], 2
        while d * d <= n:
            while n % d == 0:
                _ausgeben(aus, d)
                n //= d
            d += 1
            _schritt(d)
        if n > 1:
            _ausgeben(aus, n)
        return aus

    rumpf = (f"LOAD:{j}", "PUSHI:2", "LT", "JNZ:@e", "PUSHI:2", f"STORE:{D}",
             "p:", f"LOAD:{D}", f"LOAD:{D}", "MUL", f"LOAD:{j}", "GT", "JNZ:@n1",
             "q:", f"LOAD:{j}", f"LOAD:{D}", "MOD", "PUSHI:0", "EQ", "JZ:@inc",
             f"LOAD:{D}", "OUT", f"LOAD:{j}", f"LOAD:{D}", "DIV", f"STORE:{j}", "JMP:@q",
             "inc:", f"LOAD:{D}", "PUSHI:1", "ADD", f"STORE:{D}", "JMP:@p",
             "n1:", f"LOAD:{j}", "PUSHI:1", "GT", "JZ:@e", f"LOAD:{j}", "OUT",
             "e:", "HALT")
    return _Kandidat(f"primfaktoren(x{j})", 1, _PRIMFAKTOREN, frozenset({j}), ref, rumpf)


def _binaer(j: int) -> _Kandidat:
    """Binärdarstellung von x_j, führende Ziffer zuerst, ohne führende Nullen (0 hat die Ziffer 0, negative Zahlen
    sind nicht definiert) -- wie `bin(x_j)[2:]`, ziffernweise."""
    def ref(x: list[int]) -> list[int]:
        if x[j] < 0:
            raise ValueError("negativ")
        return [int(z) for z in bin(x[j])[2:]]

    # größte Zweierpotenz <= n (wie bei _ziffern, nur Basis 2 statt 10); dann je Stelle (n / p) % 2
    rumpf = (f"LOAD:{j}", "PUSHI:0", "LT", "JNZ:@e", "PUSHI:1", f"STORE:{T}",
             "p:", f"LOAD:{j}", f"LOAD:{T}", "DIV", "PUSHI:2", "LT", "JNZ:@k",
             f"LOAD:{T}", "PUSHI:2", "MUL", f"STORE:{T}", "JMP:@p",
             "k:", f"LOAD:{T}", "PUSHI:0", "GT", "JZ:@e", f"LOAD:{j}", f"LOAD:{T}", "DIV", "PUSHI:2", "MOD", "OUT",
             f"LOAD:{T}", "PUSHI:2", "DIV", f"STORE:{T}", "JMP:@k", "e:", "HALT")
    return _Kandidat(f"binär(x{j})", 1, _BINAER, frozenset({j}), ref, rumpf)


def _kandidaten(k: int, konst: tuple[int, ...] = ()) -> list[_Kandidat]:
    aus: list[_Kandidat] = []
    grenzen, bedingungen, glieder = _grenzen(k, konst), _bedingungen(k, konst), _glieder(k, konst)
    for s, e, ab, p, g in product(grenzen, grenzen, (False, True), bedingungen, glieder):
        if s is e:
            continue
        aus.append(_bereich(s, e, ab, p, g))
    for s, e, g, produkt in product(grenzen, grenzen, glieder, (False, True)):
        if s is not e:
            aus.append(_kumulativ(s, e, g, produkt))
    for s, e, ab, g, r in product(grenzen, grenzen, (False, True), glieder, (2, 3)):
        if s is not e:
            aus.append(_bereich_wdh(s, e, ab, g, r))
    starts = [t for t in grenzen if t.name in {"1", "2", *(f"x{j}" for j in range(k)), *map(str, konst)}]
    for start, h, halt in product(starts, _schritte_iteration(k, konst), _halte(k)):
        # 'bis a = 1' nur für Collatz und Halbieren (sonst hält es nie vor der Obergrenze)
        if halt[5] and h.name not in ("collatz(a)", "a / 2"):
            continue
        aus.append(_iteration(start, h, halt))
    for j in range(k):
        for start, p, g in product((0, 1, 2), bedingungen, glieder):
            aus.append(_erste(j, start, p, g))
        for a0, a1 in _REKURRENZ:
            aus.append(_rekurrenz(j, a0, a1))
        aus.append(_tribonacci(j))
        aus += [_ziffern(j, False), _ziffern(j, True), _primfaktoren(j), _binaer(j)]
    return [c for c in aus if c.eingaben == frozenset(range(k))]


def _lauf(c: _Kandidat, x: list[int]) -> list[int] | None:
    try:
        return c.ref(list(x))
    except (_ZuGross, ZeroDivisionError, ArithmeticError, ValueError, KaizenSemantikFehler):
        return None


def _code(k: int, rumpf: tuple[str, ...]) -> list[str]:
    return [*(x for j in range(k) for x in ("IN", f"STORE:{j}")), *rumpf]


# ================================================================== Entwurf
def zustaendig(faelle: list[dict[str, Any]]) -> bool:
    """FOLGE/TEXT statt RECHNUNG: ein Fall mit nicht genau einer Ausgabe, ein Textfall oder Fälle ohne Eingaben."""
    if not faelle:
        return False
    return any(len(_erw(f) or []) != 1 or f.get("text") for f in faelle) \
        or all(not f.get("eingaben") for f in faelle)


def _text_oder_zahlen(faelle: list[dict[str, Any]]) -> str:
    return "text" if any(f.get("text") for f in faelle) else "zahlen"


def _konstante(zweck: str, faelle: list[dict[str, Any]], t0: float) -> dict[str, Any]:
    """Regel TEXT: ohne Eingaben genau die Ausgabe der Testfälle."""
    if any(_erw(f) is None for f in faelle):
        return {"ok": False, "schablone": "text", "grund": "Text: Testfall ohne erwartetes Ergebnis"}
    ausgaben = {tuple(_erw(f) or []) for f in faelle}
    if len(ausgaben) != 1:
        return {"ok": False, "schablone": "text",
                "grund": "Text: ohne Eingaben müssen alle Testfälle dieselbe Ausgabe haben -- das Programm hat sonst nichts, "
                         "woran es sich unterscheiden könnte"}
    werte = list(next(iter(ausgaben)))
    if not werte:
        return {"ok": False, "schablone": "text", "grund": "Text: der Testfall nennt keine Ausgabe"}
    if len(werte) > MAX_AUSGABEN:
        return {"ok": False, "schablone": "text", "grund": f"Text: mehr als {MAX_AUSGABEN} Ausgaben"}
    art = _text_oder_zahlen(faelle)
    code = [x for w in werte for x in (*_konst(w), "OUT")] + ["HALT"]
    gezeigt = "".join(chr(w) for w in werte) if art == "text" else " ".join(map(str, werte))
    ausdruck = f'Text "{gezeigt[:60]}"' if art == "text" else f"Zahlen {gezeigt[:60]}"
    herkunft = {"autor": "kaizen-entwurf", "weg": "suche", "schablone": "text", "art": "konstante", "ausdruck": ausdruck,
                "bausteine": ["konstante"], "passende_kandidaten": 1, "gleichrangig": [ausdruck],
                "wahlregel": "ohne Eingaben genau die Ausgabe der Testfälle; nichts erfunden", "proben": 0,
                "suche_vollstaendig": True, "modell": None}
    return {"ok": True, "instructions": code, "eingabe": "keine", "ausgabe": art,
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


def _text_mit_eingabe(faelle: list[dict[str, Any]], k: int, t0: float) -> dict[str, Any] | None:
    """Regel TEXT_EINGABE (03.11.2026, PROGRAMMIERJOB.md 'Entwurf: Text mit Eingaben', Beispiel 'Begrüße n'): bei genau
    einer Eingabe und derselben wörtlichen Vorsilbe vor den Dezimalziffern der Eingabe in jedem Testfall (z. B.
    '3 = "Hallo 3"', '4 = "Hallo 4"') -- `Vorsilbe + str(x0)`. Passt kein Testfall in dieses enge Muster, gibt diese
    Funktion `None` zurück (kein Programm erfunden), und der Aufrufer bleibt bei der bisherigen Ablehnung."""
    if k != 1:
        return None
    vorsilben: set[str] = set()
    for f in faelle:
        n = int((f.get("eingaben") or [None])[0])
        if n < 0:
            return None
        aus = _erw(f)
        if aus is None:
            return None
        text = "".join(chr(int(v)) for v in aus)
        ziffern = str(n)
        if not text.endswith(ziffern):
            return None
        vorsilben.add(text[: len(text) - len(ziffern)])
    if len(vorsilben) != 1:
        return None
    vorsilbe = next(iter(vorsilben))
    rumpf: list[str] = ["IN", f"STORE:{0}", *(x for ch in vorsilbe for x in (*_konst(ord(ch)), "OUT")),
                        f"LOAD:{0}", "PUSHI:1", f"STORE:{T}", "p:", f"LOAD:{0}", f"LOAD:{T}", "DIV", "PUSHI:10",
                        "LT", "JNZ:@k", f"LOAD:{T}", "PUSHI:10", "MUL", f"STORE:{T}", "JMP:@p", "k:", f"LOAD:{T}",
                        "PUSHI:0", "GT", "JZ:@e", f"LOAD:{0}", f"LOAD:{T}", "DIV", "PUSHI:10", "MOD", "PUSHI:48",
                        "ADD", "OUT", f"LOAD:{T}", "PUSHI:10", "DIV", f"STORE:{T}", "JMP:@k", "e:", "HALT"]
    ausdruck = f'Text "{vorsilbe}" + Dezimalziffern von x0'
    herkunft = {"autor": "kaizen-entwurf", "weg": "suche", "schablone": "folge", "art": "text_eingabe",
                "ausdruck": ausdruck, "bausteine": ["vorsilbe", "ziffern"], "passende_kandidaten": 1,
                "gleichrangig": [ausdruck], "wahlregel": "einzige Eingabe, dieselbe wörtliche Vorsilbe vor den "
                "Dezimalziffern der Eingabe in jedem Testfall; nichts erfunden", "proben": 0,
                "suche_vollstaendig": True, "modell": None}
    return {"ok": True, "instructions": rumpf, "eingabe": "zahlen", "ausgabe": "text",
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


def _wort(text: str) -> tuple[str, ...]:
    return tuple(x for ch in text for x in (*_konst(ord(ch)), "OUT"))


def _fizzbuzz_text(n: int) -> str:
    teile = []
    for i in range(1, n + 1):
        s = ("Fizz" if i % 3 == 0 else "") + ("Buzz" if i % 5 == 0 else "")
        teile.append(s or str(i))
    return " ".join(teile)


def _fizzbuzz(faelle: list[dict[str, Any]], k: int, t0: float) -> dict[str, Any] | None:
    """FizzBuzz (03.11.2026, PROGRAMMIERJOB.md 'Entwurf: Text mit Eingaben', zweiter Teil -- Bedingungen je
    Ausgabewert): bei genau einer Eingabe n, wenn jeder Testfall genau der klassischen FizzBuzz-Folge 1..n
    entspricht (durch 3 'Fizz', durch 5 'Buzz', durch beide 'FizzBuzz', sonst die Zahl; mit Leerzeichen
    getrennt). Passt kein Testfall, gibt diese Funktion `None` zurück -- kein Programm erfunden."""
    if k != 1:
        return None
    for f in faelle:
        n = int((f.get("eingaben") or [None])[0])
        if n < 0:
            return None
        aus = _erw(f)
        if aus is None:
            return None
        text = "".join(chr(int(v)) for v in aus)
        if text != _fizzbuzz_text(n):
            return None
    rumpf: list[str] = [
        "IN", f"STORE:{0}", "PUSHI:1", f"STORE:{ZAEHLER}",
        "loop:", f"LOAD:{ZAEHLER}", f"LOAD:{0}", "GT", "JNZ:@ende",
        f"LOAD:{ZAEHLER}", "PUSHI:1", "EQ", "JNZ:@nospace", "PUSHI:32", "OUT", "nospace:",
        f"LOAD:{ZAEHLER}", "PUSHI:3", "MOD", "PUSHI:0", "EQ", f"STORE:{A}",
        f"LOAD:{ZAEHLER}", "PUSHI:5", "MOD", "PUSHI:0", "EQ", f"STORE:{B}",
        f"LOAD:{A}", "JZ:@notfizz",
        f"LOAD:{B}", "JZ:@onlyfizz", *_wort("FizzBuzz"), "JMP:@contd",
        "onlyfizz:", *_wort("Fizz"), "JMP:@contd",
        "notfizz:", f"LOAD:{B}", "JZ:@zahl", *_wort("Buzz"), "JMP:@contd",
        "zahl:", f"LOAD:{ZAEHLER}", "PUSHI:1", f"STORE:{T}",
        "dp:", f"LOAD:{ZAEHLER}", f"LOAD:{T}", "DIV", "PUSHI:10", "LT", "JNZ:@dk",
        f"LOAD:{T}", "PUSHI:10", "MUL", f"STORE:{T}", "JMP:@dp",
        "dk:", f"LOAD:{T}", "PUSHI:0", "GT", "JZ:@contd",
        f"LOAD:{ZAEHLER}", f"LOAD:{T}", "DIV", "PUSHI:10", "MOD", "PUSHI:48", "ADD", "OUT",
        f"LOAD:{T}", "PUSHI:10", "DIV", f"STORE:{T}", "JMP:@dk",
        "contd:", f"LOAD:{ZAEHLER}", "PUSHI:1", "ADD", f"STORE:{ZAEHLER}", "JMP:@loop",
        "ende:", "HALT",
    ]
    ausdruck = "FizzBuzz(x0): durch 3 Fizz, durch 5 Buzz, durch beide FizzBuzz, sonst die Zahl, mit Leerzeichen getrennt"
    herkunft = {"autor": "kaizen-entwurf", "weg": "suche", "schablone": "folge", "art": "fizzbuzz",
                "ausdruck": ausdruck, "bausteine": ["fizzbuzz"], "passende_kandidaten": 1,
                "gleichrangig": [ausdruck], "wahlregel": "einzige Eingabe, jeder Testfall entspricht genau der "
                "klassischen FizzBuzz-Folge 1..n; nichts erfunden", "proben": 0, "suche_vollstaendig": True,
                "modell": None}
    return {"ok": True, "instructions": rumpf, "eingabe": "zahlen", "ausgabe": "text",
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


def entwerfen(zweck: str, faelle: list[dict[str, Any]]) -> dict[str, Any]:
    """Entwurf wie `entwurf.entwerfen` (gleiche Antwortform). `faelle` im Entwurfsformat: {eingaben, erwartet_ausgabe,
    text?}; Fälle mit Eingaben brauchen dieselbe Zahl Eingaben (1..3)."""
    t0 = time.perf_counter()
    if not faelle:
        return {"ok": False, "grund": "Folge: kein Testfall"}
    if any(_erw(f) is None for f in faelle):
        return {"ok": False, "grund": "Folge: Testfall ohne erwartetes Ergebnis"}
    eingaben = [list(f.get("eingaben") or []) for f in faelle]
    ziel = [_erw(f) or [] for f in faelle]
    stellen = {len(e) for e in eingaben}
    if stellen == {0}:
        return _konstante(zweck, faelle, t0)
    if any(f.get("text") for f in faelle):
        if len(faelle) >= 2 and len(stellen) == 1:
            r = _text_mit_eingabe(faelle, next(iter(stellen)), t0)
            if r is not None:
                return r
            r = _fizzbuzz(faelle, next(iter(stellen)), t0)
            if r is not None:
                return r
        return {"ok": False, "schablone": "folge",
                "grund": "Folge: Text mit Eingaben kann der Kern noch nicht entwerfen (nur feste Texte ohne Eingaben, "
                         "dieselbe wörtliche Vorsilbe vor den Dezimalziffern der einzigen Eingabe, oder die klassische "
                         "FizzBuzz-Folge)"}
    if len(stellen) > 1:
        from .entwurf_liste import eingabezahl_rat

        return {"ok": False, "schablone": "folge", "grund": "Folge: " + EINGABEZAHL_BEDARF + eingabezahl_rat(faelle)}
    if not 1 <= next(iter(stellen)) <= 3:
        return {"ok": False, "schablone": "folge", "grund": "Folge: jeder Testfall braucht dieselbe Zahl Eingaben (1 bis 3)"}
    if len(faelle) < 2:
        return {"ok": False, "schablone": "folge",
                "grund": "Folge: mindestens zwei Testfälle nötig, ein Fall legt das Programm nicht fest"}
    k = next(iter(stellen))
    woerter = _woerter(zweck)
    konst = zweck_konstanten(zweck)
    # Probe-Eingaben mit einer 0 zuletzt: die Rückfrage nennt lieber '13 = …' als '0 = …' (bei 'Teiler von n' unnatürlich)
    proben = sorted((list(e) for e in PROBEN[k] if list(e) not in eingaben), key=lambda e: 0 in e)
    passend: list[tuple[int, int, int, _Kandidat, tuple[Any, ...]]] = []
    for c in _kandidaten(k, konst):
        if all(_lauf(c, x) == y for x, y in zip(eingaben, ziel)):
            passend.append((c.groesse, -_treffer(woerter, c.woerter), len(c.rumpf), c,
                            tuple(_lauf(c, p) for p in proben)))
    if not passend:
        return {"ok": False, "schablone": "folge",
                "grund": "Folge: keine Folgenform (Bereich, erste n Werte, Fibonacci-Folge, laufende Summe oder Produkt, "
                         "Iteration, Ziffern) erfüllt alle Testfälle"}
    # Regel WORTBEZUG: nennt der Zweck ein Fachwort der Folgen, zählen nur Kandidaten, die ein Wort des Zwecks treffen
    fach = sorted(m for m in _vokabular(k) if _treffer(woerter, frozenset({m})))
    if fach:
        mit_bezug = [c for c in passend if c[1] < 0]
        if not mit_bezug:
            return {"ok": False, "schablone": "folge",
                    "grund": f"Folge: der Zweck nennt {', '.join(fach)}, aber kein dazu passender Kandidat erfüllt die "
                             f"Testfälle (gefunden nur {passend[0][3].text}) -- lieber kein Programm als ein falsches"}
        passend = mit_bezug
    passend.sort(key=lambda c: (c[0], c[1], c[2]))
    best = passend[0]
    # Regel EINDEUTIG: gleichrangig (Größe und Worttreffer) und an einer Probe verschieden -> nachfragen
    for c in passend[1:]:
        if c[:2] != best[:2]:
            break
        for i, (a, b) in enumerate(zip(best[4], c[4])):
            if a is not None and b is not None and a != b:
                ein = " ".join(map(str, proben[i]))
                zeig = (lambda v: " ".join(map(str, v[:12])) + (" …" if len(v) > 12 else "") or "nichts")
                return {"ok": False, "schablone": "folge", "mehrdeutig": {"eingabe": proben[i], "kandidaten":
                        [{"ausdruck": best[3].text, "ergebnis": a}, {"ausdruck": c[3].text, "ergebnis": b}]},
                        "grund": f"Folge: mehrdeutig -- {best[3].text} und {c[3].text} erfüllen alle Testfälle, geben aber "
                                 f"bei {ein} Verschiedenes aus ({zeig(a)} oder {zeig(b)}); gib den Testfall "
                                 f"'{ein} = <Ausgaben>' dazu"}
    # Regel ZWEI_FAELLE: zwei Fälle tragen nur eine kleine Form oder eine mit Wortbezug
    if len(faelle) == 2 and best[1] == 0 and best[0] > 1:
        return {"ok": False, "schablone": "folge",
                "grund": f"Folge: zwei Testfälle passen zu zu vielen Programmen (gefunden {best[3].text}) -- nenn mir "
                         "mindestens einen dritten Testfall"}
    gleich = [c[3].text for c in passend if c[:2] == best[:2]]
    herkunft = {"autor": "kaizen-entwurf", "weg": "suche", "schablone": "folge", "art": "folge", "ausdruck": best[3].text,
                "bausteine": ["schleife", "folge"], "passende_kandidaten": len(passend), "gleichrangig": gleich,
                "wahlregel": "alle Testfälle erfüllt; Wortbezug; dann kleinste Form; dann meiste Wörter des Zwecks; "
                             "gleichrangige müssen an allen Proben gleich ausgeben", "proben": len(proben),
                "suche_vollstaendig": True, "modell": None, "zweck_konstanten": list(konst),
                **({"obergrenze_glieder": best[3].obergrenze} if best[3].obergrenze else {})}
    return {"ok": True, "instructions": _code(k, best[3].rumpf), "eingabe": "zahlen", "ausgabe": "zahlen",
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


__all__ = ["MAX_AUSGABEN", "MAX_GLIEDER", "entwerfen", "zustaendig", "zweck_konstanten"]
