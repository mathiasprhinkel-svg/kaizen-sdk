# SPDX-License-Identifier: Apache-2.0
"""Entwurf LISTE: Aufgaben über eine Zahlenliste mit Längenpräfix (Sortieren, Umkehren, Summe, Maximum, Minimum), ohne
Fremdmodell (C780, 01.11.2026 nach der Owner-Frage 'kannst du mir ein quicksort programmcode bauen?').

Befund 01.11.2026 (Gegenlesen 14:23): '3 1 2 = 1 2 3 ; 5 4 9 1 = 1 4 5 9' endete mit KEIN_KIZ_WEG und dem Rat 'gib die
Anzahl als erste Eingabe mit' -- und mit der Anzahl vorn kam dieselbe Meldung, weil es keine Schablone für Listen gab. Ein
KIZ-Programm kann die Zahl der Eingaben nicht erfahren (IN ohne weitere Eingabe ist ein Fehler, ein Befehl dafür ist ein
Bedarf, den nur der Owner freigibt); die Liste trägt ihre Länge deshalb als erste Eingabe: ``n x1 … xn``.

Jede Form hat eine Python-Referenz (VM-Semantik, 64 Bit) und ihren KIZ-Code aus vorhandenen Befehlen (Baustein
`schleife_laengenpraefix`, ``LOADI``/``STOREI`` für das Feld im Speicher, kein neuer Befehl). Sortiert wird mit Quicksort
(iterativ, Lomuto-Zerlegung mit dem mittleren Element als Pivot, Zerlegungsstapel im Speicher). Gewählt wird unter den Formen,
die ALLE Testfälle erfüllen: Regel WORTBEZUG (nennt der Zweck ein Fachwort, zählen nur Formen mit Bezug), dann Regel
EINDEUTIG (gleichrangige Formen, die an einer Probe Verschiedenes ausgeben, ergeben eine Rückfrage statt einer Wahl). Was
keine Form trifft, wird nicht geraten: der Grund sagt, warum.

Vertrag der erzeugten Programme: Länge 0 bis `MAX_N` (Sortieren, Umkehren) bzw. `MAX_STROM` (Summe, Maximum, Minimum); eine
andere Länge gibt -1 aus. Maximum und Minimum einer leeren Liste ebenso -1. Bei vielen gleichen Werten wird Quicksort
quadratisch (die VM-Schrittgrenze greift dann bei großen n).

Selbst erzeugte Testfälle (`selbst_testfaelle`): nur für das Sortieren von Zahlen, aus der Referenz, nie aus dem Programm;
der Aufrufer kennzeichnet sie als 'selbst erzeugt'.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .entwurf import _Marken, konst, schleife_laengenpraefix
from .entwurf_folge import zweck_konstanten
from .semantik import add, div, mul, s64, sub

#: Obergrenze der Länge bei Formen mit Feld (Sortieren, Umkehren); Feld ab Zelle `_FELD`, Stapel ab `_STAPEL`
MAX_N = 4096
#: Obergrenze bei Formen ohne Feld (die Eingaben werden im Strom verrechnet)
MAX_STROM = 100_000
_FELD = 1024
_STAPEL = 8192

# Speicherzellen der Programme
_N, _LO, _HI, _I, _J, _PIV, _SP, _TMP, _MID, _ZAEHL, _BASIS, _SBASIS = 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11
_MARKER = 4   # Zelle 4 hält bei Maximum/Minimum, ob schon ein Wert da ist (nur dort, kein Feld)


# ================================================================== Referenzen (VM-Semantik)
def liste_von(x: list[int]) -> list[int] | None:
    """Die Zahlen der Eingabe ``n x1 … xn``; None, wenn der Längenpräfix nicht passt."""
    if not x or len(x) != x[0] + 1 or x[0] < 0:
        return None
    return list(x[1:])


def _ref_sort(ab: bool) -> Callable[[list[int]], list[int] | None]:
    def ref(x: list[int]) -> list[int] | None:
        xs = liste_von(x)
        if xs is None:
            return None
        return [-1] if len(xs) > MAX_N else sorted(xs, reverse=ab)
    return ref


def _ref_umkehren(x: list[int]) -> list[int] | None:
    xs = liste_von(x)
    if xs is None:
        return None
    return [-1] if len(xs) > MAX_N else xs[::-1]


def _ref_summe(x: list[int]) -> list[int] | None:
    xs = liste_von(x)
    if xs is None:
        return None
    if len(xs) > MAX_STROM:
        return [-1]
    summe = 0
    for v in xs:
        summe = s64(summe + v)
    return [summe]


def _ref_extrem(groesstes: bool) -> Callable[[list[int]], list[int] | None]:
    def ref(x: list[int]) -> list[int] | None:
        xs = liste_von(x)
        if xs is None:
            return None
        if not xs or len(xs) > MAX_STROM:
            return [-1]
        return [max(xs) if groesstes else min(xs)]
    return ref


def _ref_anzahl(x: list[int]) -> list[int] | None:
    xs = liste_von(x)
    if xs is None:
        return None
    return [-1] if len(xs) > MAX_STROM else [len(xs)]


def _ref_mittelwert(x: list[int]) -> list[int] | None:
    """Mittelwert ganzzahlig, zur Null gerundet wie DIV der VM (`semantik.div`); eine leere Liste gibt -1."""
    from .semantik import div

    xs = liste_von(x)
    if xs is None:
        return None
    if not xs or len(xs) > MAX_STROM:
        return [-1]
    summe = 0
    for v in xs:
        summe = s64(summe + v)
    return [div(summe, len(xs))]


def _ref_spannweite(x: list[int]) -> list[int] | None:
    xs = liste_von(x)
    if xs is None:
        return None
    if not xs or len(xs) > MAX_STROM:
        return [-1]
    return [s64(max(xs) - min(xs))]


def _ref_elementweise(f: Callable[[int], int]) -> Callable[[list[int]], list[int] | None]:
    """Jede Zahl der Liste einzeln durch f ersetzt, Länge bleibt gleich (z. B. 'jede Zahl um eins erhöhen';
    Regel LISTE 03.11.2026, belegt in `test_nicht_abgedeckte_listenaufgabe_ergibt_nie_eine_form` als vorher nicht
    abgedeckter Fall)."""
    def ref(x: list[int]) -> list[int] | None:
        xs = liste_von(x)
        if xs is None:
            return None
        if len(xs) > MAX_STROM:
            return [-1]
        return [s64(f(v)) for v in xs]
    return ref


def _ref_filter(pred: Callable[[int], bool]) -> Callable[[list[int]], list[int] | None]:
    """Nur die Zahlen der Liste, die `pred` erfüllen, in ihrer Reihenfolge; die Ausgabelänge hängt von den Werten ab,
    nicht nur von der Eingabelänge (Regel LISTE 03.11.2026, belegt in
    `test_nicht_abgedeckte_listenaufgabe_ergibt_nie_eine_form` als vorher nicht abgedeckter Fall: 'nur die geraden
    Zahlen ausgeben')."""
    def ref(x: list[int]) -> list[int] | None:
        xs = liste_von(x)
        if xs is None:
            return None
        if len(xs) > MAX_STROM:
            return [-1]
        return [v for v in xs if pred(v)]
    return ref


def _ref_anzahl_rest(gerade: bool) -> Callable[[list[int]], list[int] | None]:
    def ref(x: list[int]) -> list[int] | None:
        xs = liste_von(x)
        if xs is None:
            return None
        if len(xs) > MAX_STROM:
            return [-1]
        return [sum(1 for v in xs if (v % 2 == 0) == gerade)]
    return ref


# ================================================================== Code
def _lade_feld(zelle: int) -> list[str]:
    return [f"LOAD:{_BASIS}", f"LOAD:{zelle}", "ADD", "LOADI"]


def _speichere_feld(zelle: int) -> list[str]:
    """Der Wert liegt unten auf dem Stapel; sein Platz im Feld ist Feldbasis + Inhalt der Zelle."""
    return [f"LOAD:{_BASIS}", f"LOAD:{zelle}", "ADD", "STOREI"]


def _vertausche(a: int, b: int) -> list[str]:
    return [*_lade_feld(a), f"STORE:{_TMP}", *_lade_feld(b), *_speichere_feld(a), f"LOAD:{_TMP}", *_speichere_feld(b)]


def _stapel_legen(wert: list[str]) -> list[str]:
    return [*wert, f"LOAD:{_SBASIS}", f"LOAD:{_SP}", "ADD", "STOREI", f"LOAD:{_SP}", "PUSHI:1", "ADD", f"STORE:{_SP}"]


def _stapel_holen(ziel: int) -> list[str]:
    return [f"LOAD:{_SP}", "PUSHI:1", "SUB", f"STORE:{_SP}", f"LOAD:{_SBASIS}", f"LOAD:{_SP}", "ADD", "LOADI", f"STORE:{ziel}"]


def _feld_einlesen(m: _Marken) -> list[str]:
    """Länge lesen (und prüfen), dann die Zahlen ins Feld; danach ist Zelle `_N` die Länge."""
    koerper = ["IN", *_speichere_feld(_I), f"LOAD:{_I}", "PUSHI:1", "ADD", f"STORE:{_I}"]
    return [*konst(_FELD), f"STORE:{_BASIS}", *konst(_STAPEL), f"STORE:{_SBASIS}", "PUSHI:0", f"STORE:{_I}",
            *schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, laenge_in=_N, grenze=MAX_N)]


def _ausgabe_auf(m: _Marken) -> list[str]:
    kopf, ende = m("aus"), m("aus_ende")
    return ["PUSHI:0", f"STORE:{_I}", f"{kopf}:", f"LOAD:{_I}", f"LOAD:{_N}", "LT", f"JZ:@{ende}", *_lade_feld(_I), "OUT",
            f"LOAD:{_I}", "PUSHI:1", "ADD", f"STORE:{_I}", f"JMP:@{kopf}", f"{ende}:", "HALT"]


def _ausgabe_ab(m: _Marken) -> list[str]:
    kopf, ende = m("rueck"), m("rueck_ende")
    return [f"LOAD:{_N}", f"STORE:{_I}", f"{kopf}:", f"LOAD:{_I}", f"JZ:@{ende}", f"LOAD:{_I}", "PUSHI:1", "SUB",
            f"STORE:{_I}", *_lade_feld(_I), "OUT", f"JMP:@{kopf}", f"{ende}:", "HALT"]


def _code_sortieren(ab: bool) -> list[str]:
    m = _Marken()
    haupt, weiter, geteilt, innen, los, r1, r2, aus = (m(n) for n in ("haupt", "weiter", "geteilt", "innen", "los", "r1", "r2", "aus"))
    vergleich = "GT" if ab else "LT"
    return [
        *_feld_einlesen(m),
        f"LOAD:{_N}", "PUSHI:2", "LT", f"JZ:@{los}", f"JMP:@{aus}", f"{los}:",
        "PUSHI:0", f"STORE:{_SP}",
        *_stapel_legen(["PUSHI:0"]), *_stapel_legen([f"LOAD:{_N}", "PUSHI:1", "SUB"]),
        f"{haupt}:", f"LOAD:{_SP}", f"JZ:@{aus}",
        *_stapel_holen(_HI), *_stapel_holen(_LO),
        f"LOAD:{_LO}", f"LOAD:{_HI}", "LT", f"JZ:@{haupt}",
        # der mittlere Wert wird Pivot (nach hi getauscht): sortierte Eingaben bleiben so n log n
        f"LOAD:{_LO}", f"LOAD:{_HI}", "ADD", "PUSHI:2", "DIV", f"STORE:{_MID}", *_vertausche(_MID, _HI),
        *_lade_feld(_HI), f"STORE:{_PIV}", f"LOAD:{_LO}", f"STORE:{_I}", f"LOAD:{_LO}", f"STORE:{_J}",
        f"{innen}:", f"LOAD:{_J}", f"LOAD:{_HI}", "LT", f"JZ:@{geteilt}",
        *_lade_feld(_J), f"LOAD:{_PIV}", vergleich, f"JZ:@{weiter}",
        *_vertausche(_I, _J), f"LOAD:{_I}", "PUSHI:1", "ADD", f"STORE:{_I}",
        f"{weiter}:", f"LOAD:{_J}", "PUSHI:1", "ADD", f"STORE:{_J}", f"JMP:@{innen}",
        f"{geteilt}:", *_vertausche(_I, _HI),
        f"LOAD:{_LO}", f"LOAD:{_I}", "PUSHI:1", "SUB", "LT", f"JZ:@{r1}",
        *_stapel_legen([f"LOAD:{_LO}"]), *_stapel_legen([f"LOAD:{_I}", "PUSHI:1", "SUB"]), f"{r1}:",
        f"LOAD:{_I}", "PUSHI:1", "ADD", f"LOAD:{_HI}", "LT", f"JZ:@{r2}",
        *_stapel_legen([f"LOAD:{_I}", "PUSHI:1", "ADD"]), *_stapel_legen([f"LOAD:{_HI}"]), f"{r2}:",
        f"JMP:@{haupt}",
        f"{aus}:", *_ausgabe_auf(m),
    ]


def _code_umkehren() -> list[str]:
    m = _Marken()
    return [*_feld_einlesen(m), *_ausgabe_ab(m)]


def _code_summe() -> list[str]:
    m = _Marken()
    koerper = ["IN", f"LOAD:{_I}", "ADD", f"STORE:{_I}"]
    return ["PUSHI:0", f"STORE:{_I}", *schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, grenze=MAX_STROM),
            f"LOAD:{_I}", "OUT", "HALT"]


def _code_extrem(groesstes: bool) -> list[str]:
    m = _Marken()
    setzen, fertig, leer = m("setzen"), m("fertig"), m("leer")
    vergleich = "GT" if groesstes else "LT"
    koerper = ["IN", f"STORE:{_TMP}", f"LOAD:{_MARKER}", f"JZ:@{setzen}", f"LOAD:{_TMP}", f"LOAD:{_I}", vergleich,
               f"JZ:@{fertig}", f"{setzen}:", f"LOAD:{_TMP}", f"STORE:{_I}", "PUSHI:1", f"STORE:{_MARKER}", f"{fertig}:"]
    return ["PUSHI:0", f"STORE:{_MARKER}", "PUSHI:0", f"STORE:{_I}",
            *schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, laenge_in=_N, grenze=MAX_STROM),
            f"LOAD:{_N}", f"JZ:@{leer}", f"LOAD:{_I}", "OUT", "HALT", f"{leer}:", *konst(-1), "OUT", "HALT"]


def _code_elementweise(anweisung: tuple[str, ...]) -> list[str]:
    """Jede Zahl einlesen, `anweisung` darauf anwenden (lässt genau einen Wert auf dem Stapel), ausgeben -- im
    Strom, kein Feld nötig (die Ausgabereihenfolge ist die Eingabereihenfolge)."""
    m = _Marken()
    koerper = ["IN", *anweisung, "OUT"]
    return [*schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, grenze=MAX_STROM), "HALT"]


def _code_filter(bedingung: tuple[str, ...]) -> list[str]:
    """Jede Zahl einlesen, in `_TMP` ablegen, `bedingung` darauf prüfen (lässt genau ein 0/1 auf dem Stapel); nur
    bei 1 wird sie ausgegeben -- im Strom, kein Feld nötig."""
    m = _Marken()
    weiter = m("weiter")
    koerper = ["IN", f"STORE:{_TMP}", *bedingung, f"JZ:@{weiter}", f"LOAD:{_TMP}", "OUT", f"{weiter}:"]
    return [*schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, grenze=MAX_STROM), "HALT"]


def _code_anzahl() -> list[str]:
    m = _Marken()
    return [*schleife_laengenpraefix(m, ["IN", "POP"], zaehler=_ZAEHL, laenge_in=_N, grenze=MAX_STROM),
            f"LOAD:{_N}", "OUT", "HALT"]


def _code_mittelwert() -> list[str]:
    m = _Marken()
    leer = m("leer")
    koerper = ["IN", f"LOAD:{_I}", "ADD", f"STORE:{_I}"]
    return ["PUSHI:0", f"STORE:{_I}", *schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, laenge_in=_N, grenze=MAX_STROM),
            f"LOAD:{_N}", f"JZ:@{leer}", f"LOAD:{_I}", f"LOAD:{_N}", "DIV", "OUT", "HALT",
            f"{leer}:", *konst(-1), "OUT", "HALT"]


def _code_spannweite() -> list[str]:
    m = _Marken()
    setzen, kein_max, fertig, leer = m("setzen"), m("kein_max"), m("fertig"), m("leer")
    koerper = ["IN", f"STORE:{_TMP}", f"LOAD:{_MARKER}", f"JZ:@{setzen}",
               f"LOAD:{_TMP}", f"LOAD:{_I}", "GT", f"JZ:@{kein_max}", f"LOAD:{_TMP}", f"STORE:{_I}", f"{kein_max}:",
               f"LOAD:{_TMP}", f"LOAD:{_PIV}", "LT", f"JZ:@{fertig}", f"LOAD:{_TMP}", f"STORE:{_PIV}", f"JMP:@{fertig}",
               f"{setzen}:", f"LOAD:{_TMP}", f"STORE:{_I}", f"LOAD:{_TMP}", f"STORE:{_PIV}", "PUSHI:1", f"STORE:{_MARKER}",
               f"{fertig}:"]
    return ["PUSHI:0", f"STORE:{_MARKER}",
            *schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, laenge_in=_N, grenze=MAX_STROM),
            f"LOAD:{_N}", f"JZ:@{leer}", f"LOAD:{_I}", f"LOAD:{_PIV}", "SUB", "OUT", "HALT",
            f"{leer}:", *konst(-1), "OUT", "HALT"]


def _code_anzahl_rest(gerade: bool) -> list[str]:
    m = _Marken()
    zaehlen, weiter = m("zaehlen"), m("weiter")
    # Rest 0 springt bei 'gerade' zum Zählen, bei 'ungerade' daran vorbei (MOD mit dem Vorzeichen des Dividenden)
    sprung = [f"JZ:@{zaehlen}", f"JMP:@{weiter}"] if gerade else [f"JZ:@{weiter}"]
    koerper = ["IN", "PUSHI:2", "MOD", *sprung, f"{zaehlen}:", f"LOAD:{_I}", "PUSHI:1", "ADD", f"STORE:{_I}",
               f"{weiter}:"]
    return ["PUSHI:0", f"STORE:{_I}", *schleife_laengenpraefix(m, koerper, zaehler=_ZAEHL, grenze=MAX_STROM),
            f"LOAD:{_I}", "OUT", "HALT"]


# ================================================================== Formen
@dataclass(frozen=True)
class Form:
    name: str
    text: str                                        # Anzeige in Herkunft und Rückfrage
    woerter: tuple[str, ...]                         # Wortanfänge des Zwecks, die auf diese Form deuten
    ref: Callable[[list[int]], list[int] | None]
    code: Callable[[], list[str]]
    bausteine: tuple[str, ...]
    erfordert_wortbezug: bool = False                # Regel WORTBEZUG gilt für diese Form zwingend (C826,
                                                      # Befund 03.11.2026 17:30: ein Filter passte ohne
                                                      # jeden Wortbezug zufällig auf fremde Testfälle, weil er
                                                      # bei "keine Treffer" eine leere Liste ausgibt, die mit
                                                      # fehlendem/falsch benanntem erwartetem Ergebnis verwechselt
                                                      # werden kann -- Formen, die plausibel eine leere Ausgabe
                                                      # liefern (Filter), brauchen immer ihr eigenes Wort im Zweck)


_SORT_WOERTER = ("sortier", "quicksort", "schnellsort", "sort")
FORMEN: tuple[Form, ...] = (
    Form("sortieren_auf", "Zahlen sortieren, aufsteigend (Quicksort)", (*_SORT_WOERTER, "aufsteigend", "steigend"),
         _ref_sort(False), lambda: _code_sortieren(False), ("schleife_laengenpraefix", "konstante", "feld")),
    Form("sortieren_ab", "Zahlen sortieren, absteigend (Quicksort)", (*_SORT_WOERTER, "absteigend", "fallend", "descending"),
         _ref_sort(True), lambda: _code_sortieren(True), ("schleife_laengenpraefix", "konstante", "feld")),
    Form("umkehren", "Reihenfolge der Zahlen umkehren", ("umkehr", "umgekehrt", "rueckwaerts", "rückwärts", "revers"),
         _ref_umkehren, _code_umkehren, ("schleife_laengenpraefix", "konstante", "feld")),
    Form("summe", "Summe aller Zahlen", ("summe", "addier", "zusammenzaehl", "gesamt"),
         _ref_summe, _code_summe, ("schleife_laengenpraefix",)),
    Form("maximum", "größte Zahl", ("maximum", "max", "größt", "groesst", "grösst"),
         _ref_extrem(True), lambda: _code_extrem(True), ("schleife_laengenpraefix", "konstante")),
    Form("minimum", "kleinste Zahl", ("minimum", "min", "kleinst"),
         _ref_extrem(False), lambda: _code_extrem(False), ("schleife_laengenpraefix", "konstante")),
    # 01.11.2026 17:1x, (a) der Code-Formen aus dem ChatGPT-Export ('daten', 'rechnen'): Formen über
    # Zahlenlisten mit vorhandenen Befehlen, gleiche Regeln (WORTBEZUG, EINDEUTIG) und dieselben Gegenproben
    Form("anzahl", "Anzahl der Zahlen", ("anzahl", "zähl", "zaehl", "wieviel", "count", "menge"),
         _ref_anzahl, _code_anzahl, ("schleife_laengenpraefix",)),
    Form("mittelwert", "Mittelwert, ganzzahlig zur Null gerundet", ("mittelwert", "durchschnitt", "mittel", "average",
                                                                      "schnitt"),
         _ref_mittelwert, _code_mittelwert, ("schleife_laengenpraefix", "konstante")),
    Form("spannweite", "Spannweite (größte minus kleinste Zahl)", ("spannweite", "spanne", "range"),
         _ref_spannweite, _code_spannweite, ("schleife_laengenpraefix", "konstante")),
    Form("anzahl_gerade", "Anzahl der geraden Zahlen", ("gerad", "anzahl", "zähl", "zaehl"),
         _ref_anzahl_rest(True), lambda: _code_anzahl_rest(True), ("schleife_laengenpraefix",)),
    Form("anzahl_ungerade", "Anzahl der ungeraden Zahlen", ("ungerad", "anzahl", "zähl", "zaehl"),
         _ref_anzahl_rest(False), lambda: _code_anzahl_rest(False), ("schleife_laengenpraefix",)),
    # Regel LISTE, elementweise Formen (03.11.2026, belegt in test_nicht_abgedeckte_listenaufgabe_ergibt_nie_eine_form,
    # vorher 'jede Zahl um eins erhöhen' -- Länge bleibt gleich, kein Feld nötig, Ausgabe im Strom)
    Form("plus_eins", "jede Zahl um eins erhöht", ("erhöh", "erhoeh", "inkrement", "hochzähl", "hochzaehl"),
         _ref_elementweise(lambda v: v + 1), lambda: _code_elementweise(("PUSHI:1", "ADD")), ("schleife_laengenpraefix",)),
    Form("minus_eins", "jede Zahl um eins verringert", ("verringer", "vermind", "dekrement", "reduzier"),
         _ref_elementweise(lambda v: v - 1), lambda: _code_elementweise(("PUSHI:1", "SUB")), ("schleife_laengenpraefix",)),
    Form("verdoppeln_liste", "jede Zahl verdoppelt", ("verdoppel", "doppel"),
         _ref_elementweise(lambda v: v * 2), lambda: _code_elementweise(("PUSHI:2", "MUL")), ("schleife_laengenpraefix",)),
    # Regel LISTE, Filter (03.11.2026, belegt in test_nicht_abgedeckte_listenaufgabe_ergibt_nie_eine_form, vorher
    # 'nur die geraden Zahlen ausgeben' -- Ausgabelänge hängt von den Werten ab, kein Feld nötig, Ausgabe im Strom)
    Form("filter_gerade", "nur die geraden Zahlen", ("gerad",),
         _ref_filter(lambda v: v % 2 == 0),
         lambda: _code_filter((f"LOAD:{_TMP}", "PUSHI:2", "MOD", "PUSHI:0", "EQ")), ("schleife_laengenpraefix",),
         erfordert_wortbezug=True),
    Form("filter_ungerade", "nur die ungeraden Zahlen", ("ungerad",),
         _ref_filter(lambda v: v % 2 != 0),
         lambda: _code_filter((f"LOAD:{_TMP}", "PUSHI:2", "MOD", "PUSHI:0", "NE")), ("schleife_laengenpraefix",),
         erfordert_wortbezug=True),
    Form("filter_positiv", "nur die positiven Zahlen", ("positiv",),
         _ref_filter(lambda v: v > 0),
         lambda: _code_filter((f"LOAD:{_TMP}", "PUSHI:0", "GT")), ("schleife_laengenpraefix",),
         erfordert_wortbezug=True),
    Form("filter_negativ", "nur die negativen Zahlen", ("negativ",),
         _ref_filter(lambda v: v < 0),
         lambda: _code_filter((f"LOAD:{_TMP}", "PUSHI:0", "LT")), ("schleife_laengenpraefix",),
         erfordert_wortbezug=True),
)

#: Probe-Eingaben (Längenpräfix vorn): gleichrangige Formen, die hier Verschiedenes ausgeben, ergeben eine Rückfrage
PROBEN: tuple[tuple[int, ...], ...] = ((3, 3, 1, 2), (4, -2, 7, 7, 0), (5, 9, 8, 7, 6, 5), (2, 1, 5), (1, 5), (0,))

# Regel LISTE, Operation mit variablem Faktor aus dem Zweck (03.11.2026, Lieferung 017, Freigabe des Plans):
# k kommt ausschließlich über `zweck_konstanten()` (Vorbild entwurf_folge.py) direkt aus Zahlen im Zweck -- die
# Bedingung "k muss selbst im Zweck stehen" ist damit durch den Bauplan selbst erzwungen, nicht nur geprüft.
# k = 0 und k = 1 werden ausgeschlossen (k = 1 kollidiert mit plus_eins/minus_eins/verdoppeln_liste; k = 0 macht
# teilen_durch_k ungültig und multiplizieren_mit_k trivial). Fachwörter bewusst NICHT "teil"/"durch"/"mal"
# (03.11.2026 18:56): "teil" träfe als Wortanfang auch "teiler" (ZAEHLER-Fachwort der Regel RECHNUNG,
# entwurf_rechnung.py), "durch" und "mal" stehen in GENERISCH der Regel RECHNUNG -- stattdessen "multiplizier" (schon
# als Operator-Fachwort in entwurf_rechnung.py ohne Konflikt) und das volle Wort "teilen" (kein Präfix von "teiler":
# an der fünften Stelle 'e' gegen 'e' gleich, an der sechsten 'n' gegen 'r' verschieden -- kein Treffer).
_PLUS_K_WOERTER = ("erhöh", "erhoeh", "inkrement", "hochzähl", "hochzaehl")
_MINUS_K_WOERTER = ("verringer", "vermind", "dekrement", "reduzier")


def _formen_mit_faktor(zweck: str) -> list[Form]:
    """Je Zahl `k` aus `zweck_konstanten(zweck)` (2 bis 1000, höchstens ZWECK_KONSTANTEN, ohne Doppelte, in der
    Reihenfolge im Zweck) vier Formen mit diesem `k` als Operand; k in {0, 1} wird ausgeschlossen (siehe oben)."""
    aus: list[Form] = []
    for k in zweck_konstanten(zweck):
        if k in (0, 1):
            continue
        aus.append(Form(f"multiplizieren_mit_{k}", f"jede Zahl mit {k} multipliziert", ("multiplizier",),
                         _ref_elementweise(lambda v, k=k: mul(v, k)),
                         lambda k=k: _code_elementweise((*konst(k), "MUL")),
                         ("schleife_laengenpraefix", "konstante"), erfordert_wortbezug=True))
        aus.append(Form(f"teilen_durch_{k}", f"jede Zahl durch {k} geteilt", ("teilen",),
                         _ref_elementweise(lambda v, k=k: div(v, k)),
                         lambda k=k: _code_elementweise((*konst(k), "DIV")),
                         ("schleife_laengenpraefix", "konstante"), erfordert_wortbezug=True))
        aus.append(Form(f"plus_{k}", f"jede Zahl um {k} erhöht", _PLUS_K_WOERTER,
                         _ref_elementweise(lambda v, k=k: add(v, k)),
                         lambda k=k: _code_elementweise((*konst(k), "ADD")),
                         ("schleife_laengenpraefix", "konstante"), erfordert_wortbezug=True))
        aus.append(Form(f"minus_{k}", f"jede Zahl um {k} verringert", _MINUS_K_WOERTER,
                         _ref_elementweise(lambda v, k=k: sub(v, k)),
                         lambda k=k: _code_elementweise((*konst(k), "SUB")),
                         ("schleife_laengenpraefix", "konstante"), erfordert_wortbezug=True))
    return aus


def _woerter(zweck: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß]+", zweck)]


def _treffer(woerter: list[str], form: Form) -> int:
    return sum(1 for f in form.woerter if any(w.startswith(f) for w in woerter))


def zustaendig(faelle: list[dict[str, Any]]) -> bool:
    """Der Längenpräfix liegt vor: in jedem Fall nennt die erste Eingabe die Zahl der folgenden, und mindestens ein Fall hat
    zwei oder mehr Zahlen -- sonst wären '1 5 = 5' oder '0 = 0' schon Zufall."""
    if len(faelle) < 1 or any(f.get("text") for f in faelle):
        return False
    xs = [list(f.get("eingaben") or []) for f in faelle]
    return all(x and x[0] >= 0 and len(x) == x[0] + 1 for x in xs) and any(x[0] >= 2 for x in xs)


def _anzeige(werte: list[int]) -> str:
    return " ".join(map(str, werte[:12])) + (" …" if len(werte) > 12 else "") if werte else "nichts"


def entwerfen(zweck: str, faelle: list[dict[str, Any]]) -> dict[str, Any]:
    """Entwurf wie `entwurf.entwerfen` (gleiche Antwortform). `faelle` im Entwurfsformat {eingaben, erwartet_ausgabe}. Bei einer
    Absage trägt die Antwort ``endgültig: true``, wenn der Aufrufer es nicht mit den alten Regeln weiter versuchen soll (die
    Fälle haben verschieden viele Eingaben: das können RECHNUNG und FOLGE ohnehin nicht)."""
    from .entwurf import _erwartung_liste

    t0 = time.perf_counter()
    eingaben = [list(f.get("eingaben") or []) for f in faelle]
    endgueltig = len({len(e) for e in eingaben}) > 1

    def absagen(grund: str, **mehr: Any) -> dict[str, Any]:
        return {"ok": False, "schablone": "liste", "grund": "Liste: " + grund, "endgueltig": endgueltig, **mehr}

    erwartet = [_erwartung_liste(f) for f in faelle]
    if any(e is None for e in erwartet):
        return absagen("Testfall ohne erwartetes Ergebnis")
    ziel = erwartet

    # Regel LISTE, variabler Faktor (Lieferung 017): je Zahl im Zweck vier zusätzliche Kandidaten, nur für diesen
    # Aufruf -- kein Eintrag in der festen Tabelle FORMEN, weil k vom Zweck abhängt
    alle_formen = FORMEN + tuple(_formen_mit_faktor(zweck))
    passend = [f for f in alle_formen if all(f.ref(e) == z for e, z in zip(eingaben, ziel))]
    if not passend:
        return absagen("die Eingaben tragen die Länge vorn (Liste), aber keine Listenform (Zahlen sortieren, Reihenfolge "
                       "umkehren, Summe, größte oder kleinste Zahl) erfüllt alle Testfälle -- das kann der Kern heute nicht "
                       "entwerfen")
    woerter = _woerter(zweck)
    # Formen mit erfordert_wortbezug (Filter, 03.11.2026, Befund 17:30): eine leere Ausgabe (kein Treffer) sieht
    # einem fehlenden/falsch benannten erwarteten Ergebnis zu ähnlich -- ohne ihr eigenes Wort im Zweck zählen sie nie
    passend = [f for f in passend if not f.erfordert_wortbezug or _treffer(woerter, f)]
    if not passend:
        return absagen("die Eingaben tragen die Länge vorn (Liste), aber keine Listenform (Zahlen sortieren, Reihenfolge "
                       "umkehren, Summe, größte oder kleinste Zahl) erfüllt alle Testfälle -- das kann der Kern heute nicht "
                       "entwerfen")
    # Regel WORTBEZUG: nennt der Zweck ein Fachwort der Listenformen, zählen nur Formen, die dazu passen
    fach = sorted({f.name for f in alle_formen if _treffer(woerter, f)})
    if fach:
        mit_bezug = [f for f in passend if _treffer(woerter, f)]
        if not mit_bezug:
            return absagen(f"der Zweck deutet auf {', '.join(fach)}, aber keine dazu passende Form erfüllt die Testfälle "
                           f"(gefunden nur {passend[0].text}) -- lieber kein Programm als ein falsches")
        passend = mit_bezug
    beste = max(_treffer(woerter, f) for f in passend)
    vorn = [f for f in passend if _treffer(woerter, f) == beste]
    proben = [list(p) for p in PROBEN if list(p) not in eingaben]
    # Regel EINDEUTIG: gleichrangige Formen, die an einer Probe Verschiedenes ausgeben, ergeben eine Rückfrage
    for andere in vorn[1:]:
        for p in proben:
            a, b = vorn[0].ref(p), andere.ref(p)
            if a != b:
                ein = " ".join(map(str, p))
                return absagen(f"mehrdeutig -- {vorn[0].text} und {andere.text} erfüllen alle Testfälle, geben aber bei {ein} "
                               f"Verschiedenes aus ({_anzeige(a or [])} oder {_anzeige(b or [])}); gib den Testfall "
                               f"'{ein} = <Ausgaben>' dazu",
                               mehrdeutig={"eingabe": p, "kandidaten": [{"ausdruck": vorn[0].text, "ergebnis": a},
                                                                        {"ausdruck": andere.text, "ergebnis": b}]})
    form = vorn[0]
    grenze = MAX_N if "feld" in form.bausteine else MAX_STROM
    herkunft = {"autor": "zenith-entwurf", "weg": "schablone", "schablone": "liste", "art": form.name,
                "ausdruck": f"{form.text}; Länge vorn, 0 bis {grenze}", "bausteine": list(form.bausteine),
                "passende_formen": [f.name for f in passend], "gleichrangig": [f.name for f in vorn],
                "wahlregel": "alle Testfälle erfüllt; Wortbezug; gleichrangige müssen an allen Proben gleich ausgeben",
                "proben": len(proben), "modell": None}
    return {"ok": True, "instructions": form.code(), "eingabe": "zahlen", "ausgabe": "zahlen",
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


# ================================================================== Rat bei verschieden vielen Eingaben
def eingabezahl_rat(faelle: list[dict[str, Any]]) -> str:
    """Der Satz zum Rat 'gib die Anzahl als erste Eingabe mit', mit den Testfällen so umgeschrieben, wie der Kern sie dann
    annimmt (Zeile je Testfall). Befolgt man ihn, entsteht ein Programm oder die ehrliche Absage der Regel LISTE.
    Ohne Zahlenfälle (Text) bleibt es beim allgemeinen Rat."""
    from .entwurf import _erwartung_liste

    zeilen = []
    for f in faelle:
        e, a = list(f.get("eingaben") or []), _erwartung_liste(f)
        if f.get("text") or a is None:
            return ""
        zeilen.append(f"{' '.join(map(str, [len(e), *e]))} = {' '.join(map(str, a))}".replace("  ", " ").strip())
    zeigen = zeilen[:4]
    block = "\n".join(z[:120] for z in zeigen) + ("\n…" if len(zeilen) > len(zeigen) else "")
    return (f" -- also (jeder Testfall in einer eigenen Zeile):\n{block}\nDann entwirft der Kern Listen: Zahlen sortieren, "
            "Reihenfolge umkehren, Summe, größte oder kleinste Zahl; anderes meldet er ehrlich als nicht entwerfbar.")


# ================================================================== Selbst erzeugte Testfälle
#: Wörter einer Sortieraufgabe über Zahlen; ein Zweck mit Dingen, die keine Zahlen sind, bekommt keine eigenen Testfälle
_SORTIEREN = re.compile(r"(?i)\b(quick ?sort\w*|schnellsort\w*|sortier\w*|sort)\b")
_KEINE_ZAHLEN = re.compile(r"(?i)\b(datei\w*|ordner\w*|wort|wörter|woerter|worte|text\w*|name\w*|string\w*|zeichen\w*|"
                           r"buchstab\w*|zeile\w*|tabelle\w*|csv|json|bild\w*|liste von \w+)\b")
_ABSTEIGEND = re.compile(r"(?i)\b(absteigend\w*|fallend\w*|descending|von groß nach klein|von gross nach klein|"
                         r"größte\w* zuerst|groesste\w* zuerst)\b")


def _lcg(seed: int, anzahl: int) -> list[int]:
    aus, x = [], seed
    for _ in range(anzahl):
        x = (x * 1103515245 + 12345) % (1 << 31)
        aus.append(x % 201 - 100)
    return aus


#: feste Listen (Rand, Doppelte, Negatives, schon sortiert, umgekehrt, gleiche Werte, länger)
_SORT_LISTEN: tuple[tuple[int, ...], ...] = (
    (), (7,), (3, 1, 2), (5, 4, 9, 1, 4), (6, 5, 4, 3, 2, 1), (1, 2, 3, 4), (2, 5, 5), (4, -3, 0, -3, 8),
    (255, -255, 0, 256, -1, 1), tuple(_lcg(7, 25)),
)


def selbst_testfaelle(zweck: str) -> dict[str, Any] | None:
    """Testfälle, die der Kern für eine bekannte Aufgabe selbst ableitet (bisher: Zahlen sortieren), aus der Referenz -- nie
    aus dem Programm. Antwort: ``text`` (Zeile je Testfall, wie der Chat sie annimmt), ``fälle``, ``aufgabe``, ``richtung``,
    ``schnittstelle``; None, wenn der Zweck keine Sortieraufgabe über Zahlen ist (dann fragt der Chat nach)."""
    if not _SORTIEREN.search(zweck) or _KEINE_ZAHLEN.search(zweck):
        return None
    ab = bool(_ABSTEIGEND.search(zweck))
    ref = _ref_sort(ab)
    faelle = []
    for liste in _SORT_LISTEN:
        eingabe = [len(liste), *liste]
        faelle.append({"inputs": eingabe, "expected": ref(eingabe)})
    text = "\n".join(f"{' '.join(map(str, f['inputs']))} = {' '.join(map(str, f['expected']))}".replace("  ", " ")
                     for f in faelle)
    return {"aufgabe": "Zahlen sortieren", "richtung": "absteigend" if ab else "aufsteigend", "text": text, "faelle": faelle,
            "schnittstelle": "Eingabe: zuerst die Anzahl, dann die Zahlen; Ausgabe: die Zahlen sortiert, je eine"}


__all__ = ["FORMEN", "MAX_N", "MAX_STROM", "Form", "eingabezahl_rat", "entwerfen", "liste_von", "selbst_testfaelle",
           "zustaendig"]
