# SPDX-License-Identifier: Apache-2.0
"""C750 Stufe 1 des eigenen Entwurfswegs (29.10.2026): der Entwurfsweg entwirft
KIZ-Werkzeuge selbst -- ohne Fremdmodell, ohne Quelltextsprache (ADR-0284: direkt in Instruktionen).

Drei Teile:

1. **Bausteine** (`BAUSTEINE`): wiederkehrende Stücke als erzeugte Instruktionsfolgen -- Schleife über ein Längenpräfix,
   Konstante über 255 (aus ``MUL``/``ADD``, die der Prüfer nachbildet), Tabellenwahl mit Rücksprung, ``days_from_civil``,
   min/max, halb aufwärts runden. Jeder Baustein hat ein Prüfgerüst mit Testfällen; `bausteine_pruefen` misst je
   Baustein Instruktionen, Z3-Urteil mit Schranke und VM-Schritte gegen eine Python-Referenz.
2. **Schablonen** (`SCHABLONEN`) je Aufgabenart -- Faltung über Bytes, Tabellenumrechnung, Kalenderrechnung. Jede hat
   eine Familie von Parametern, eine Referenzsemantik in Python und einen Codeerzeuger aus Bausteinen.
3. **Entwurf** (`entwerfen`): die Regel SCHABLONENWAHL wählt die Schablone über Wörter des Zwecks; eine vollständige
   Suche über die Parameterfamilie behält die, deren Referenz alle Testfälle besteht (die erste in fester Reihenfolge;
   wie viele passten, steht in der Herkunft). Gebaut wird wie jedes Werkzeug über `werkzeuge.bauen` -- Prüfer, VM,
   Determinismus --, als Kandidat; die Herkunft nennt ``weg: schablone`` und kein Modell.

Was keine Schablone trifft oder keine Parameter findet, wird nicht geraten: `entwerfen` sagt warum, dann bleibt nur der
Entwurf durch ein Fremdmodell (gekennzeichnet, ADR-0859). Gegenbeispielgeführte Synthese (CEGIS) ist Stufe 2.
"""
from __future__ import annotations

import itertools
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ._basis import schema_gleich

AUTOR = "kaizen-entwurf"
WEG = "schablone"


# ================================================================== Bausteine
class _Marken:
    """Eindeutige Sprungmarken je Erzeugung (zwei Bausteine dürfen sich nie eine Marke teilen)."""

    def __init__(self) -> None:
        self.n = 0

    def __call__(self, name: str) -> str:
        self.n += 1
        return f"{name}_{self.n}"


def konst(n: int) -> list[str]:
    """Baustein KONSTANTE: jede ganze Zahl aus 8-Bit-``PUSHI`` mit ``MUL``/``ADD`` (der Prüfer bildet beide nach; aus
    ``SHL``/``OR`` gebaute Konstanten waren ihm vor C750 unbekannt)."""
    if n < 0:
        return [*konst(-n), "NEG"]
    teile = list(n.to_bytes(max(1, (n.bit_length() + 7) // 8), "big"))
    aus = [f"PUSHI:{teile[0]}"]
    for b in teile[1:]:
        aus += ["PUSHI:16", "PUSHI:16", "MUL", "MUL", f"PUSHI:{b}", "ADD"]
    return aus


def schleife_laengenpraefix(marke: _Marken, koerper: list[str], *, zaehler: int, laenge_in: int | None = None,
                            grenze: int | None = None) -> list[str]:
    """Baustein SCHLEIFE: Länge lesen (``IN``), dann ``koerper`` so oft ausführen; der Körper liest sein Element selbst
    (die VM kennt bei ``IN`` kein Eingabeende -- daher das Präfix). Zählerzelle `zaehler`.

    Optional (Regel LISTE, 01.11.2026): `laenge_in` legt die gelesene Länge zusätzlich in diese Zelle (der Zähler zählt
    herunter und ist am Ende null); `grenze` prüft die Länge vor der Schleife -- eine negative oder größere Länge gibt -1
    aus und endet (sonst liefe die Schleife bei einer negativen Länge unbegrenzt weiter). Ohne beide Angaben bleibt die
    Instruktionsfolge wie vor 0.9.96."""
    kopf, ende = marke("schleife"), marke("schleife_ende")
    vor = ["IN", *(["DUP", f"STORE:{laenge_in}"] if laenge_in is not None else []), f"STORE:{zaehler}"]
    if grenze is not None:
        zweite, ungueltig = marke("schleife_grenze"), marke("schleife_ungueltig")
        vor += [f"LOAD:{zaehler}", *konst(grenze), "GT", f"JZ:@{zweite}", f"JMP:@{ungueltig}", f"{zweite}:",
                f"LOAD:{zaehler}", "PUSHI:0", "LT", f"JZ:@{kopf}", f"{ungueltig}:", *konst(-1), "OUT", "HALT"]
    return [*vor, f"{kopf}:", f"LOAD:{zaehler}", f"JZ:@{ende}", *koerper,
            f"LOAD:{zaehler}", "PUSHI:1", "SUB", f"STORE:{zaehler}", f"JMP:@{kopf}", f"{ende}:"]


def tabellenwahl(marke: _Marken, name: str, werte: list[int]) -> list[str]:
    """Baustein TABELLENWAHL (Unterprogramm ``name``): Code oben auf dem Stapel -> ``werte[code]``; ein unbekannter Code
    beendet mit Ausgabe -1. Jede Zeile ist eine Konstante -- der Prüfer kennt den Wert auf jedem Pfad."""
    aus = [f"{name}:"]
    for i, w in enumerate(werte):
        weiter = marke(f"{name}_nicht")
        aus += ["DUP", *konst(i), "EQ", f"JZ:@{weiter}", "POP", *konst(w), "RET", f"{weiter}:"]
    return aus + ["POP", *konst(-1), "OUT", "HALT"]


def min_max(name: str, art: str) -> list[str]:
    """Baustein MIN/MAX (Unterprogramm ``name``): [a, b] -> min(a, b) bzw. max(a, b), nur über den Stapel."""
    vergleich = "GT" if art == "min" else "LT"
    behalte_b = f"{name}_b"
    return [f"{name}:", "OVER", "OVER", vergleich, f"JNZ:@{behalte_b}", "POP", "RET", f"{behalte_b}:", "SWAP", "POP", "RET"]


def runden_halb_auf(name: str, *, zellen: tuple[int, int] = (20, 21)) -> list[str]:
    """Baustein RUNDEN (Unterprogramm ``name``): [z, n] -> (2z + n) div 2n = z/n halb aufwärts (z >= 0, n > 0)."""
    z, n = zellen
    return [f"{name}:", f"STORE:{n}", f"STORE:{z}", f"LOAD:{z}", "PUSHI:2", "MUL", f"LOAD:{n}", "ADD",
            f"LOAD:{n}", "PUSHI:2", "MUL", "DIV", "RET"]


def floor_teilen(name: str, *, zellen: tuple[int, int, int] = (40, 41, 42)) -> list[str]:
    """Baustein FLOOR (Unterprogramm ``name``): [a, b] -> ⌊a / b⌋ für b > 0. ``DIV`` der VM schneidet zur Null hin ab;
    ist der Rest negativ (nur bei a < 0 möglich), liegt der wahre Abrundungswert eins darunter (29.10.2026: Grenze
    der Werktage vor 1969-12-29)."""
    a, b, q = zellen
    ok = f"{name}_ok"
    return [f"{name}:", f"STORE:{b}", f"STORE:{a}", f"LOAD:{a}", f"LOAD:{b}", "DIV", f"STORE:{q}",
            f"LOAD:{a}", f"LOAD:{b}", "MOD", "PUSHI:0", "LT", f"JZ:@{ok}", f"LOAD:{q}", "PUSHI:1", "SUB", "RET",
            f"{ok}:", f"LOAD:{q}", "RET"]


def tage_seit_1970(name: str, *, zellen: tuple[int, ...] = (10, 11, 12, 13, 14, 15)) -> list[str]:
    """Baustein TAGNUMMER (Unterprogramm ``name``, ``days_from_civil`` nach H. Hinnant): [j, m, t] -> Tage seit
    1970-01-01. Gültig für j >= 1 (nach der Monatsverschiebung); nur ``DIV`` durch Konstanten."""
    zj, zm, zt, era, yoe, doy = zellen
    kein_vorjahr, klein, fertig = f"{name}_kv", f"{name}_mk", f"{name}_mf"
    return [f"{name}:", f"STORE:{zt}", f"STORE:{zm}", f"STORE:{zj}",
            f"LOAD:{zm}", "PUSHI:2", "LE", f"JZ:@{kein_vorjahr}", f"LOAD:{zj}", "PUSHI:1", "SUB", f"STORE:{zj}",
            f"{kein_vorjahr}:",
            f"LOAD:{zj}", *konst(400), "DIV", f"STORE:{era}",
            f"LOAD:{zj}", f"LOAD:{era}", *konst(400), "MUL", "SUB", f"STORE:{yoe}",
            f"LOAD:{zm}", "PUSHI:2", "GT", f"JZ:@{klein}", f"LOAD:{zm}", "PUSHI:3", "SUB", f"JMP:@{fertig}",
            f"{klein}:", f"LOAD:{zm}", "PUSHI:9", "ADD", f"{fertig}:",
            "PUSHI:153", "MUL", "PUSHI:2", "ADD", "PUSHI:5", "DIV", f"LOAD:{zt}", "ADD", "PUSHI:1", "SUB", f"STORE:{doy}",
            f"LOAD:{yoe}", *konst(365), "MUL", f"LOAD:{yoe}", "PUSHI:4", "DIV", "ADD", f"LOAD:{yoe}", "PUSHI:100", "DIV",
            "SUB", f"LOAD:{doy}", "ADD",
            f"LOAD:{era}", *konst(146097), "MUL", "ADD", *konst(719468), "SUB", "RET"]


def _tage_ref(j: int, m: int, t: int) -> int:
    import datetime as dt

    return (dt.date(j, m, t) - dt.date(1970, 1, 1)).days


@dataclass
class Baustein:
    name: str
    zweck: str
    #: Prüfgerüst: ganzes Programm (mit HALT), das den Baustein nutzt; Eingaben -> Ergebnis
    geruest: Callable[[], list[str]]
    faelle: list[tuple[list[int], int]]


def _geruest_konst() -> list[str]:
    # Eingabe w: Ausgabe konst(65521) + konst(1_000_000_007) * w -- zwei Konstanten über 255 im Einsatz
    return [*konst(65521), *konst(1_000_000_007), "IN", "MUL", "ADD", "DUP", "OUT", "HALT"]


def _geruest_schleife() -> list[str]:
    m = _Marken()
    return ["PUSHI:0", "STORE:0", *schleife_laengenpraefix(m, ["IN", "LOAD:0", "ADD", "STORE:0"], zaehler=9),
            "LOAD:0", "DUP", "OUT", "HALT"]


def _geruest_tabelle() -> list[str]:
    m = _Marken()
    return ["IN", "CALL:@tab", "DUP", "OUT", "HALT", *tabellenwahl(m, "tab", [7, 300, 65521, 1_000_000_000])]


def _geruest_min() -> list[str]:
    return ["IN", "IN", "CALL:@mn", "IN", "IN", "CALL:@mx", "ADD", "DUP", "OUT", "HALT",
            *min_max("mn", "min"), *min_max("mx", "max")]


def _geruest_runden() -> list[str]:
    # n <= 0 wird vor dem Aufruf abgefangen (Ausgabe -1): nur so beweist der Prüfer die Division -- bei n = -2**63 wäre
    # 2n im 64-Bit-Umlauf null (Befund des Prüfers, 29.10.2026)
    return ["IN", "IN", "DUP", "PUSHI:0", "GT", "JZ:@nein", "CALL:@rd", "DUP", "OUT", "HALT", "nein:", "POP", "POP", *konst(-1), "OUT",
            "HALT", *runden_halb_auf("rd")]


def _geruest_floor() -> list[str]:
    # b <= 0 wird vor dem Aufruf abgefangen (Vertrag b > 0), Ausgabe -1
    return ["IN", "IN", "DUP", "PUSHI:0", "GT", "JZ:@nein", "CALL:@fd", "DUP", "OUT", "HALT", "nein:", "POP", "POP",
            *konst(-1), "OUT", "HALT", *floor_teilen("fd")]


def _geruest_tage() -> list[str]:
    return ["IN", "IN", "IN", "CALL:@tg", "DUP", "OUT", "HALT", *tage_seit_1970("tg")]


BAUSTEINE: list[Baustein] = [
    Baustein("konstante", "ganze Zahl über 255 aus PUSHI mit MUL/ADD", _geruest_konst,
             [([0], 65521), ([1], 65521 + 1_000_000_007), ([3], 65521 + 3_000_000_021)]),
    Baustein("schleife_laengenpraefix", "Körper n-mal, n als erste Eingabe", _geruest_schleife,
             [([0], 0), ([3, 1, 2, 3], 6), ([4, 255, 255, 255, 255], 1020)]),
    Baustein("tabellenwahl", "Code -> Tabellenwert, unbekannt -> -1", _geruest_tabelle,
             [([0], 7), ([2], 65521), ([3], 1_000_000_000)]),
    Baustein("min_max", "min(a, b) + max(c, d)", _geruest_min,
             [([3, 5, 2, 9], 12), ([5, 3, 9, 2], 12), ([-4, -4, -1, -7], -5)]),
    Baustein("runden_halb_auf", "z/n halb aufwärts (n > 0)", _geruest_runden,
             [([7, 2], 4), ([5, 3], 2), ([10, 4], 3), ([0, 5], 0)]),
    Baustein("floor_teilen", "⌊a / b⌋ für b > 0 (auch für negative a)", _geruest_floor,
             [([7, 2], 3), ([-7, 2], -4), ([-8, 2], -4), ([-1, 7], -1), ([0, 7], 0), ([-15, 7], -3)]),
    Baustein("tage_seit_1970", "days_from_civil: [j, m, t] -> Tage seit 1970-01-01", _geruest_tage,
             [([1970, 1, 1], 0), ([2000, 2, 29], _tage_ref(2000, 2, 29)), ([2026, 10, 29], _tage_ref(2026, 10, 29)),
              ([1900, 3, 1], _tage_ref(1900, 3, 1))]),
]


def bausteine_pruefen() -> list[dict[str, Any]]:
    """Je Baustein: Prüfgerüst assemblieren, mit Z3 prüfen (Urteil, erreichte Schranke, Sekunden) und jeden Testfall in
    der VM rechnen (Ergebnis gegen die Erwartung, Schritte). Ein Baustein gilt nur mit allem grün als geprüft."""
    from .bitcode import pack_bitcode, run_bitcode
    from .isa_v5 import assemble_v5
    from .verifier import verify_program

    aus = []
    for b in BAUSTEINE:
        programm = assemble_v5(b.geruest())
        t = time.perf_counter()
        bericht = verify_program(programm)
        verify_s = round(time.perf_counter() - t, 3)
        bitcode = pack_bitcode(programm)
        laeufe = []
        for eingaben, erwartet in b.faelle:
            r = run_bitcode(bitcode, inputs=eingaben, max_steps=100_000)
            laeufe.append({"eingaben": eingaben, "erwartet": erwartet, "ergebnis": r.result, "schritte": r.steps,
                           "ok": r.result == erwartet})
        aus.append({"name": b.name, "zweck": b.zweck, "instruktionen": len(programm), "bitcode_bytes": len(bitcode),
                    "verify_ok": bool(bericht.ok), "schranke": bericht.unrolled, "verify_s": verify_s,
                    "faelle": len(laeufe), "faelle_ok": sum(lf["ok"] for lf in laeufe),
                    "schritte_max": max(lf["schritte"] for lf in laeufe), "laeufe": laeufe,
                    "geprueft": bool(bericht.ok) and all(lf["ok"] for lf in laeufe)})
    return aus


def bausteine_ablegen(root: Any) -> dict[str, Any]:
    """Den Prüfbericht der Bausteine als KIZ-Datensatz ``<storage>/kiz-werkzeuge/bausteine.kiz`` ablegen (C693) --
    mit Kernstand und Zeit; Antwort: Pfad, Zahl geprüft/gesamt."""
    from .host import version as _hoststand
    from .host import datensaetze as json_ablage
    from .host import jetzt as ortszeit

    from . import werkzeuge as W

    bericht = bausteine_pruefen()
    pfad = W.ablage(root) / "bausteine.kiz"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    json_ablage.schreiben(pfad, {"schema": "kaizen.kiz-bausteine/1", "kernstand": _hoststand(),
                                 "zeit": ortszeit().isoformat(timespec="seconds"), "bausteine": bericht})
    return {"pfad": str(pfad), "geprueft": sum(b["geprueft"] for b in bericht), "gesamt": len(bericht)}


# ================================================================== Schablonen
@dataclass
class Schablone:
    name: str
    #: Regel SCHABLONENWAHL: Wörter (klein, ohne Umlautfaltung), die im Zweck oder in den Schlagworten stehen müssen
    woerter: frozenset[str]
    #: Parameterfamilie in fester Reihenfolge (die erste passende gewinnt)
    parameter: Callable[[str, list[dict[str, Any]]], list[dict[str, Any]]]
    #: Referenzsemantik: (Parameter, Eingaben) -> Ergebnis
    referenz: Callable[[dict[str, Any], list[int]], int]
    #: Codeerzeuger: Parameter -> Instruktionen (mit Marken)
    code: Callable[[dict[str, Any]], list[str]]
    bausteine: list[str] = field(default_factory=list)


# --- Faltung über Bytes: Eingabe [n, b1..bn] ------------------------------------------------------------------------
_MODULI = (256, 255, 65521, 65536, 1 << 32)


def _faltung_parameter(_zweck: str, _faelle: list[dict[str, Any]]) -> list[dict[str, Any]]:
    aus: list[dict[str, Any]] = [{"art": "xor"}]
    aus += [{"art": "summe", "m": m} for m in _MODULI]
    aus += [{"art": "zwei_summen", "m": m, "start": s, "schub": k}
            for m, s, k in itertools.product(_MODULI, (1, 0), (16, 8, 32))]
    return aus


def _faltung_ref(p: dict[str, Any], e: list[int]) -> int:
    n, daten = e[0], e[1:]
    if n != len(daten):
        raise ValueError("Länge passt nicht")
    if p["art"] == "xor":
        s = 0
        for b in daten:
            s ^= b
        return s
    if p["art"] == "summe":
        return sum(daten) % p["m"]
    s1, s2 = p["start"], 0
    for b in daten:
        s1 = (s1 + b) % p["m"]
        s2 = (s2 + s1) % p["m"]
    return s2 * (1 << p["schub"]) + s1


def _faltung_code(p: dict[str, Any]) -> list[str]:
    m = _Marken()
    if p["art"] == "xor":
        koerper = ["IN", "LOAD:0", "XOR", "STORE:0"]
        return ["PUSHI:0", "STORE:0", *schleife_laengenpraefix(m, koerper, zaehler=9), "LOAD:0", "DUP", "OUT", "HALT"]
    if p["art"] == "summe":
        koerper = ["IN", "LOAD:0", "ADD", *konst(p["m"]), "MOD", "STORE:0"]
        return ["PUSHI:0", "STORE:0", *schleife_laengenpraefix(m, koerper, zaehler=9), "LOAD:0", "DUP", "OUT", "HALT"]
    koerper = ["IN", "LOAD:0", "ADD", *konst(p["m"]), "MOD", "DUP", "STORE:0",
               "LOAD:1", "ADD", *konst(p["m"]), "MOD", "STORE:1"]
    return [*konst(p["start"]), "STORE:0", "PUSHI:0", "STORE:1", *schleife_laengenpraefix(m, koerper, zaehler=9),
            "LOAD:1", *konst(1 << p["schub"]), "MUL", "LOAD:0", "ADD", "DUP", "OUT", "HALT"]


# --- Tabellenumrechnung: Eingabe [von, nach, wert >= 0] -------------------------------------------------------------
#: eigene Einheitentabellen, je in der kleinsten ganzzahligen Basiseinheit (exakt, keine Rundung in der Tabelle)
EINHEITEN: dict[str, dict[str, int]] = {
    "laenge_mikrometer": {"mm": 1000, "cm": 10_000, "m": 1_000_000, "km": 1_000_000_000, "in": 25_400,
                          "ft": 304_800, "yd": 914_400, "mi": 1_609_344_000},
    "masse_nanogramm": {"mg": 1_000_000, "g": 1_000_000_000, "kg": 1_000_000_000_000, "lb": 453_592_370_000,
                        "oz": 28_349_523_125},
    "zeit_millisekunden": {"ms": 1, "s": 1000, "min": 60_000, "h": 3_600_000, "d": 86_400_000, "wk": 604_800_000},
    "daten_byte": {"B": 1, "KB": 1000, "MB": 1_000_000, "GB": 1_000_000_000, "KiB": 1024, "MiB": 1 << 20,
                   "GiB": 1 << 30},
}


def einheiten_aus_zweck(zweck: str) -> tuple[str, list[str]] | None:
    """Regel EINHEITEN: die Einheitennamen des Zwecks in der Reihenfolge ihres Auftretens (ganze Wörter, Groß-/Klein-
    schreibung wie in der Tabelle); gewählt wird die Tabelle, aus der alle gefundenen Namen stammen, mit mindestens
    zwei. Die Codes 0, 1, 2 … sind diese Reihenfolge. Sonst None."""
    woerter = re.findall(r"[A-Za-zµ]+", zweck)
    for tabelle, werte in EINHEITEN.items():
        gefunden: list[str] = []
        for w in woerter:
            if w in werte and w not in gefunden:
                gefunden.append(w)
        fremd = [w for w in woerter if any(w in t for n, t in EINHEITEN.items() if n != tabelle) and w not in werte]
        if len(gefunden) >= 2 and not fremd:
            return tabelle, gefunden
    return None


def _tabelle_parameter(zweck: str, _faelle: list[dict[str, Any]]) -> list[dict[str, Any]]:
    gefunden = einheiten_aus_zweck(zweck)
    if gefunden is None:
        return []
    tabelle, namen = gefunden
    faktoren = [EINHEITEN[tabelle][n] for n in namen]
    return [{"tabelle": tabelle, "einheiten": namen, "faktoren": faktoren, "runden": r}
            for r in ("halb_auf", "abschneiden")]


def _tabelle_ref(p: dict[str, Any], e: list[int]) -> int:
    von, nach, w = e
    f = p["faktoren"]
    if not (0 <= von < len(f) and 0 <= nach < len(f)) or w < 0:
        raise ValueError("außerhalb der Tabelle")
    z, n = w * f[von], f[nach]
    return (2 * z + n) // (2 * n) if p["runden"] == "halb_auf" else z // n


def _tabelle_code(p: dict[str, Any]) -> list[str]:
    m = _Marken()
    teilen = ["CALL:@rd"] if p["runden"] == "halb_auf" else ["DIV"]
    return ["IN", "STORE:0", "IN", "STORE:1", "IN", "STORE:2",
            "LOAD:0", "CALL:@tab", "LOAD:2", "MUL", "LOAD:1", "CALL:@tab", *teilen, "DUP", "OUT", "HALT",
            *tabellenwahl(m, "tab", p["faktoren"]), *(runden_halb_auf("rd") if p["runden"] == "halb_auf" else [])]


# --- Kalenderrechnung: Eingabe [j, m, t] oder [j1, m1, t1, j2, m2, t2] ----------------------------------------------
_KALENDER = ("werktage_zwischen", "tage_zwischen", "wochentag", "tag_im_jahr")


def _kalender_parameter(_zweck: str, faelle: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stellen = {len(f.get("eingaben") or []) for f in faelle}
    if stellen == {6}:
        return [{"art": a} for a in ("werktage_zwischen", "tage_zwischen")]
    if stellen == {3}:
        return [{"art": a} for a in ("wochentag", "tag_im_jahr")]
    return []


def _kalender_ref(p: dict[str, Any], e: list[int]) -> int:
    import datetime as dt

    a = dt.date(*e[:3])
    if p["art"] == "wochentag":
        return a.weekday()
    if p["art"] == "tag_im_jahr":
        return a.timetuple().tm_yday
    b = dt.date(*e[3:6])
    if p["art"] == "tage_zwischen":
        return (b - a).days

    def bis(d: dt.date) -> int:   # Werktage in [Mo 1969-12-29, d)
        k = (d - dt.date(1970, 1, 1)).days + 3
        return (k // 7) * 5 + min(k % 7, 5)
    return bis(b) - bis(a)


def _kalender_code(p: dict[str, Any]) -> list[str]:
    art = p["art"]
    tage = tage_seit_1970("tg")
    if art in ("werktage_zwischen", "tage_zwischen"):
        nach = ["CALL:@wb"] if art == "werktage_zwischen" else []
        # k = N + 3; (k div 7) * 5 + min(k mod 7, 5) mit Abrunden (floor), damit auch vor 1969-12-29 richtig
        wb = (["wb:", "PUSHI:3", "ADD", "STORE:43", "LOAD:43", "PUSHI:7", "CALL:@fd", "STORE:44",
               "LOAD:44", "PUSHI:5", "MUL", "LOAD:43", "LOAD:44", "PUSHI:7", "MUL", "SUB",
               "PUSHI:5", "CALL:@mn", "ADD", "RET", *min_max("mn", "min"), *floor_teilen("fd")] if nach else [])
        return ["IN", "IN", "IN", "CALL:@tg", *nach, "STORE:20", "IN", "IN", "IN", "CALL:@tg", *nach, "LOAD:20", "SUB",
                "DUP", "OUT", "HALT", *tage, *wb]
    if art == "wochentag":   # ((N + 3) mod 7 + 7) mod 7 -- auch vor 1970 im Bereich 0..6
        return ["IN", "IN", "IN", "CALL:@tg", "PUSHI:3", "ADD", "PUSHI:7", "MOD", "PUSHI:7", "ADD", "PUSHI:7", "MOD",
                "DUP", "OUT", "HALT", *tage]
    # tag_im_jahr: N(j, m, t) - N(j, 1, 1) + 1
    return ["IN", "STORE:30", "IN", "STORE:31", "IN", "STORE:32",
            "LOAD:30", "LOAD:31", "LOAD:32", "CALL:@tg", "STORE:33", "LOAD:30", "PUSHI:1", "PUSHI:1", "CALL:@tg",
            "LOAD:33", "SWAP", "SUB", "PUSHI:1", "ADD", "DUP", "OUT", "HALT", *tage]


SCHABLONEN: list[Schablone] = [
    Schablone("faltung_bytes", frozenset({"prüfsumme", "checksumme", "pruefsumme", "bytes", "adler", "fletcher",
                                          "xor"}),
              _faltung_parameter, _faltung_ref, _faltung_code, ["schleife_laengenpraefix", "konstante"]),
    Schablone("tabellenumrechnung", frozenset({"umrechnen", "umrechnung", "einheiten", "einheit"}),
              _tabelle_parameter, _tabelle_ref, _tabelle_code, ["tabellenwahl", "runden_halb_auf", "konstante"]),
    Schablone("kalenderrechnung", frozenset({"datum", "daten", "datums", "tage", "werktage", "wochentag", "kalender",
                                             "kalendertag"}),
              _kalender_parameter, _kalender_ref, _kalender_code, ["tage_seit_1970", "floor_teilen", "min_max",
                                                                     "konstante"]),
]


def schablone_waehlen(zweck: str, schlagworte: list[str] | None = None) -> tuple[Schablone | None, dict[str, int]]:
    """Regel SCHABLONENWAHL: je Schablone die Zahl ihrer Wörter in Zweck und Schlagworten; gewählt wird die mit den
    meisten, wenn sie eindeutig vorn liegt -- bei Gleichstand oder null Treffern keine."""
    woerter = {w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß0-9]+", f"{zweck} {' '.join(schlagworte or [])}")}
    treffer = {s.name: len(s.woerter & woerter) for s in SCHABLONEN}
    beste = max(treffer.values())
    vorn = [s for s in SCHABLONEN if treffer[s.name] == beste]
    return (vorn[0] if beste > 0 and len(vorn) == 1 else None), treffer


def _erwartung(fall: dict[str, Any]) -> int | None:
    if "erwartet_ergebnis" in fall and fall["erwartet_ergebnis"] is not None:
        return int(fall["erwartet_ergebnis"])
    aus = fall.get("erwartet_ausgabe")
    return int(aus[0]) if isinstance(aus, list) and len(aus) == 1 else None


def _erwartung_liste(fall: dict[str, Any]) -> list[int] | None:
    """Das erwartete Ergebnis eines Testfalls als Liste -- `erwartet_ausgabe` (Liste, FOLGE/LISTE) oder
    `erwartet_ergebnis` (einzelner Wert, RECHNUNG; als Liste mit einem Element) gelesen. `None`, wenn keiner der
    beiden Schlüssel lesbar ist -- nie als leere Ausgabe deuten (Befund 03.11.2026 17:47: ein Fall ohne
    `erwartet_ausgabe`, nur mit `erwartet_ergebnis`, wurde in `entwurf_folge`/`entwurf_liste` sonst stillschweigend
    zu einer leeren erwarteten Ausgabe)."""
    aus = fall.get("erwartet_ausgabe")
    if isinstance(aus, list):
        return [int(v) for v in aus]
    if "erwartet_ergebnis" in fall and fall["erwartet_ergebnis"] is not None:
        return [int(fall["erwartet_ergebnis"])]
    return None


# ================================================================== Stufe 2a: Löcher per Z3 (CEGIS mit Orakel)
#: Lochbereiche je Faltungsart (Name -> (unten, oben), beide eingeschlossen). Modul ab 2: nie 0 oder 1 (N4).
LOECHER: dict[str, dict[str, tuple[int, int]]] = {
    "xor": {},
    "summe": {"m": (2, (1 << 31) - 1)},
    "zwei_summen": {"m": (2, (1 << 31) - 1), "start": (0, 65535), "schub": (0, 32)},
}
#: Höchstzahl der Orakelrunden je Entwurf (N6)
CEGIS_RUNDEN = 12
#: Zeitgrenze je Z3-Frage; erreicht sie Z3, heißt das „nicht entschieden“, nie Erfolg (N5)
Z3_ZEIT_MS = 10_000
#: Prüfbereich der Eindeutigkeit: Eingaben aus 1..2 Bytes (0..255). Gemessen 29.10.2026 (zwei Summen, BV64): je Frage
#: 2,1-3,5 s bei 1-2 Bytes, 13-36 s bei 3-4 Bytes -- deshalb 1..2; „eindeutig“ gilt nur in diesem Bereich
PRUEF_LAENGEN = (1, 2)
_BREITE = 64


class _NichtEntschieden(Exception):
    pass


class _Uhr:
    """Z3-Zeit eines Entwurfs (Auflage a: die Herkunft nennt Grenze und gemessene Zeit)."""

    def __init__(self) -> None:
        self.sekunden = 0.0
        self.fragen = 0


_UHR = _Uhr()


def _teiler_ab(d: int, unten: int, oben: int) -> list[int]:
    """Teiler von d in (unten, oben], aufsteigend (Probedivision bis √d; d stammt aus den Testfällen)."""
    import math

    aus = set()
    for i in range(1, math.isqrt(d) + 1):
        if d % i == 0:
            for t in (i, d // i):
                if unten < t <= oben:
                    aus.add(t)
    return sorted(aus)


def _modul_kandidaten(art: str, faelle: list[tuple[list[int], int]]) -> list[int] | None:
    """Auflage c: der Modul exakt aus den Testfällen. Summe: m teilt Σb - Ergebnis und ist größer als jedes
    Ergebnis. Zwei Summen (Regel ÜBERLAPPUNGSFREI, m <= 2^schub): je Schub zerfällt das Ergebnis eindeutig in s2·2^schub
    + s1; mit a_i = s1_i - Σb, b_i = s2_i - Σ(n - i)·b_i folgt start ≡ a_0 und m teilt a_i - a_0 und b_i - n_i·a_0.
    Kandidaten sind die Teiler des ggT im Lochbereich. None: der ggT ist 0 (keine Reduktion beobachtet), m ist durch die
    Fälle nicht beschränkt -- dann sucht Z3 symbolisch wie bisher. [] heißt: kein Modul passt."""
    import math

    oben = LOECHER[art]["m"][1]
    werte = []
    for e, w in faelle:
        if not e or e[0] != len(e) - 1 or any(not 0 <= b <= 255 for b in e[1:]) or w < 0:
            return []
        werte.append((e[0], sum(e[1:]), sum((e[0] - i) * b for i, b in enumerate(e[1:])), w))
    if art == "summe":
        if any(w > s for _n, s, _g, w in werte):
            return []
        d = 0
        for _n, s, _g, w in werte:
            d = math.gcd(d, s - w)
        return None if d == 0 else [m for m in _teiler_ab(d, max(w for *_x, w in werte), oben) if m >= 2]
    kandidaten: set[int] = set()
    for schub in range(LOECHER[art]["schub"][1] + 1):
        maske = (1 << schub) - 1
        zerlegt = [(n, s, g, w & maske, w >> schub) for n, s, g, w in werte]
        a0 = zerlegt[0][3] - zerlegt[0][1]
        d = 0
        for n, s, g, s1, s2 in zerlegt:
            d = math.gcd(d, abs((s1 - s) - a0))
            d = math.gcd(d, abs((s2 - g) - n * a0))
        unten = max(max(s1, s2) for *_x, s1, s2 in zerlegt)
        grenze = min(1 << schub, oben)
        if d == 0:
            if unten + 1 < grenze:
                return None                   # m in diesem Schub unbeschränkt -- symbolisch weiter
            continue
        for m in _teiler_ab(d, unten, grenze):
            if m >= 2 and a0 % m <= LOECHER[art]["start"][1]:
                kandidaten.add(m)
    return sorted(kandidaten)


def _faltung_z3(z3: Any, art: str, h: dict[str, Any], n: int, bytes_bv: list[Any]) -> Any:
    """Ergebnis der Faltung als 64-Bit-Bitvektor (Wortsemantik der VM; Bytes nullerweitert). Geschlossene Form für
    Modul >= 2 (gleich der Schleife der VM, weil (a + b) mod m schrittweise denselben Rest hat):
    s1 = (start + Σb) mod m, s2 = (n·start + Σ Präfixsummen) mod m = (n·start + Σ (n - i)·b_i) mod m;
    Ergebnis s2 · 2^schub + s1."""
    null = z3.BitVecVal(0, _BREITE)
    if art == "xor":
        acc = null
        for x in bytes_bv:
            acc = acc ^ x
        return acc
    summe, gewichtet = null, null
    for i, x in enumerate(bytes_bv):
        summe = summe + x
        gewichtet = gewichtet + (n - i) * x
    if art == "summe":
        return z3.URem(summe, h["m"])
    s1 = z3.URem(h["start"] + summe, h["m"])
    s2 = z3.URem(n * h["start"] + gewichtet, h["m"])
    return (s2 << h["schub"]) + s1


def _loch_variablen(z3: Any, art: str, kennung: str, moduln: list[int] | None = None) -> tuple[dict[str, Any], list[Any]]:
    """Lochvariablen mit Bereichen; `moduln` (aus `_modul_kandidaten`) beschränkt m auf diese endliche Menge.
    Regel ÜBERLAPPUNGSFREI: bei zwei Summen m <= 2^schub -- s1 passt in die unteren Bits (Adler-32, Fletcher)."""
    h: dict[str, Any] = {}
    bedingungen: list[Any] = []
    for name, (unten, oben) in LOECHER[art].items():
        if name == "m" and moduln is not None and len(moduln) == 1:
            h[name] = z3.BitVecVal(moduln[0], _BREITE)    # fester Modul: Z3 teilt durch eine Konstante
            continue
        h[name] = z3.BitVec(f"{kennung}_{name}", _BREITE)
        bedingungen += [z3.UGE(h[name], unten), z3.ULE(h[name], oben)]
    if "schub" in h:
        bedingungen.append(z3.ULE(h["m"], z3.BitVecVal(1, _BREITE) << h["schub"]))
    if "start" in h:
        # Regel START: der Start wirkt nur mod m (s1 und s2 rechnen mod m) -- start < m ändert kein Verhalten, nur den
        # Suchraum (gemessen 29.10.2026, Fletcher-16 gleiche Art bei 2 Bytes: 44,7 s -> 0,44 s mit beiden Längen)
        bedingungen.append(z3.ULT(h["start"], h["m"]))
    if moduln is not None and "m" in h and not z3.is_bv_value(h["m"]):
        bedingungen.append(z3.Or([h["m"] == m for m in moduln]) if moduln else z3.BoolVal(False))
    return h, bedingungen


def _varianten(art: str, faelle: list[tuple[list[int], int]]) -> list[list[int] | None]:
    """Je Frage ein fester Modul (aus `_modul_kandidaten`), sonst eine symbolische Frage (None)."""
    if "m" not in LOECHER[art]:
        return [None]
    moduln = _modul_kandidaten(art, faelle)
    return [None] if moduln is None else [[m] for m in moduln]


def _konstante_bytes(z3: Any, e: list[int]) -> list[Any]:
    return [z3.BitVecVal(b, _BREITE) for b in e[1:]]


def _faelle_bedingungen(z3: Any, art: str, h: dict[str, Any], faelle: list[tuple[list[int], int]]) -> list[Any] | None:
    aus = []
    for e, w in faelle:
        if not e or e[0] != len(e) - 1 or any(not 0 <= b <= 255 for b in e[1:]) or not 0 <= w < (1 << 63):
            return None                                      # keine Bytefolge mit Längenpräfix: diese Art passt nicht
        aus.append(_faltung_z3(z3, art, h, e[0], _konstante_bytes(z3, e)) == z3.BitVecVal(w, _BREITE))
    return aus


def _loeser(z3: Any) -> Any:
    s = z3.Solver()
    s.set("timeout", int(Z3_ZEIT_MS))
    return s


def _pruefen(z3: Any, s: Any) -> bool:
    t0 = time.perf_counter()
    r = s.check()
    _UHR.sekunden += time.perf_counter() - t0
    _UHR.fragen += 1
    if r == z3.unknown:
        raise _NichtEntschieden(s.reason_unknown())
    return r == z3.sat


def _belegung_finden(z3: Any, art: str, faelle: list[tuple[list[int], int]]) -> dict[str, int] | None:
    for moduln in _varianten(art, faelle):
        h, bed = _loch_variablen(z3, art, "h", moduln)
        fb = _faelle_bedingungen(z3, art, h, faelle)
        if fb is None:
            return None
        s = _loeser(z3)
        s.add(*bed, *fb)
        if _pruefen(z3, s):
            break
    else:
        return None
    m = s.model()
    werte = {name: m.eval(h[name], model_completion=True).as_long() for name in LOECHER[art]}
    if "start" in werte:
        werte["start"] %= werte["m"]                      # gleichwertig (Start wirkt nur mod m), lesbarer Wert
    return werte


def _konkret(z3: Any, werte: dict[str, int]) -> dict[str, Any]:
    return {k: z3.BitVecVal(v, _BREITE) for k, v in werte.items()}


def _unterscheidung(z3: Any, art1: str, werte1: dict[str, int], faelle: list[tuple[list[int], int]],
                    arten: list[str]) -> dict[str, Any] | None:
    """Gibt es eine andere Belegung (gleiche oder andere Art), die alle Fälle erfüllt und sich auf einer Eingabe des
    Prüfbereichs von (art1, werte1) unterscheidet? Dann diese Eingabe mit beiden Ausgaben, sonst None."""
    h1 = _konkret(z3, werte1)
    for art2, moduln in ((a, v) for a in arten for v in _varianten(a, faelle)):
        h2, bed = _loch_variablen(z3, art2, "z", moduln)
        fb = _faelle_bedingungen(z3, art2, h2, faelle)
        if fb is None:
            continue
        for laenge in PRUEF_LAENGEN:
            bv = [z3.BitVec(f"x{i}", 8) for i in range(laenge)]
            xi = [z3.ZeroExt(_BREITE - 8, b) for b in bv]
            a = _faltung_z3(z3, art1, h1, laenge, xi)
            b = _faltung_z3(z3, art2, h2, laenge, xi)
            s = _loeser(z3)
            s.add(*bed, *fb, a != b)
            if _pruefen(z3, s):
                m = s.model()
                eingabe = [laenge] + [m.eval(x, model_completion=True).as_long() for x in bv]
                return {"eingaben": eingabe, "ausgaben": [m.eval(a, model_completion=True).as_long(),
                                                          m.eval(b, model_completion=True).as_long()],
                        "arten": [art1, art2], "andere": {k: m.eval(h2[k], model_completion=True).as_long()
                                                           for k in LOECHER[art2]}}
    return None


def _faltung_stufe2(faelle: list[tuple[list[int], int]], *, arten: list[str], start: dict[str, Any] | None,
                    orakel: Callable[[list[int]], int | None] | None) -> dict[str, Any]:
    """CEGIS: Belegung finden (oder die aus Stufe 1 übernehmen), Eindeutigkeit im Prüfbereich prüfen, bei Mehrdeutigkeit
    das Orakel fragen und neu beginnen. Ergebnis ``ok`` mit Art und Lochwerten oder ``grund``."""
    import z3

    faelle = list(faelle)
    fragen: list[list[int]] = []
    kandidat = (start["art"], {k: start[k] for k in LOECHER[start["art"]]}) if start else None
    aus_stufe1 = kandidat is not None
    try:
        for _runde in range(CEGIS_RUNDEN + 1):
            if kandidat is None:
                for art in arten:
                    werte = _belegung_finden(z3, art, faelle)
                    if werte is not None:
                        kandidat = (art, werte)
                        break
            if kandidat is None:
                return {"ok": False, "grund": "kein Parameter (Löcher per Z3) besteht die Testfälle",
                        "orakelfragen": fragen}
            try:
                u = _unterscheidung(z3, kandidat[0], kandidat[1], faelle, arten)
            except _NichtEntschieden as f:
                if not aus_stufe1:
                    raise
                # Stufe 1 fand genau eine Belegung ihrer festen Liste (sie besteht die Fälle, die VM prüft sie); ob es
                # im Prüfbereich eine andere gibt, konnte Z3 in der Zeitgrenze nicht entscheiden -- gekennzeichnet
                return {"ok": True, "art": kandidat[0], "loecher": kandidat[1], "orakelfragen": fragen,
                        "eindeutig": f"nicht entschieden (Z3: {f})"}
            if u is None:
                return {"ok": True, "art": kandidat[0], "loecher": kandidat[1], "orakelfragen": fragen}
            if orakel is None:
                return {"ok": False, "grund": "mehrdeutig: zwei Belegungen erfüllen alle Testfälle und unterscheiden "
                        f"sich auf der Eingabe {u['eingaben']} ({u['ausgaben'][0]} gegen {u['ausgaben'][1]})",
                        "unterscheidung": u, "orakelfragen": fragen}
            if len(fragen) >= CEGIS_RUNDEN:
                break
            antwort = orakel(list(u["eingaben"]))
            fragen.append(list(u["eingaben"]))
            if antwort is None:
                return {"ok": False, "grund": "mehrdeutig, das Orakel wusste keine Antwort", "unterscheidung": u,
                        "orakelfragen": fragen}
            faelle.append((list(u["eingaben"]), int(antwort)))
            kandidat, aus_stufe1 = None, False
    except _NichtEntschieden as f:
        return {"ok": False, "grund": f"nicht entschieden (Z3: {f})", "orakelfragen": fragen}
    return {"ok": False, "grund": f"nach {CEGIS_RUNDEN} Orakelfragen nicht eindeutig", "orakelfragen": fragen}


# ================================================================== Stufe 2b: Korpus (Lernschleife)
KORPUS_DATEI = "entwurf-korpus.kiz"
KORPUS_SCHEMA = "kaizen.kiz-entwurf-korpus/1"
MAX_KORPUS = 1000
#: Regel KORPUS: gemeinsame Zweckwörter zählen erst ab dieser Länge (Füllwörter wie „für“, „über“ zählen nie)
KORPUS_WORTLAENGE = 5


def korpus_vermerken(root: Any, *, zweck: str, schlagworte: list[str] | None, testfaelle: list[dict[str, Any]],
                     herkunft: dict[str, Any], sha256: str | None) -> None:
    """Ein angenommenes Paar „Zweck und Testfälle -> Werkzeug“ (nur nach erfolgreichem Bau aufrufen, N7)."""
    import hashlib
    import json

    from .host import datensaetze as json_ablage
    from .host import jetzt as ortszeit

    from . import werkzeuge as W

    pfad = W.ablage(root) / KORPUS_DATEI
    satz = json_ablage.lesen(pfad) if json_ablage.vorhanden(pfad) else {}
    if not isinstance(satz, dict) or not schema_gleich(satz.get("schema"), KORPUS_SCHEMA):
        satz = {"schema": KORPUS_SCHEMA, "paare": []}
    satz["paare"] = (satz["paare"] + [{
        "zeit": ortszeit().isoformat(timespec="seconds"), "zweck": str(zweck)[:500],
        "schlagworte": [str(s)[:40] for s in (schlagworte or [])][:20], "testfaelle": len(testfaelle),
        "testfaelle_sha256": hashlib.sha256(json.dumps(testfaelle, sort_keys=True, default=str).encode()).hexdigest(),
        "herkunft": {k: herkunft.get(k) for k in ("autor", "modell", "weg", "schablone", "parameter", "loecher")},
        "sha256": sha256}])[-MAX_KORPUS:]
    pfad.parent.mkdir(parents=True, exist_ok=True)
    json_ablage.schreiben(pfad, satz)


def korpus(root: Any) -> list[dict[str, Any]]:
    from .host import datensaetze as json_ablage

    from . import werkzeuge as W

    pfad = W.ablage(root) / KORPUS_DATEI
    satz = json_ablage.lesen(pfad) if json_ablage.vorhanden(pfad) else {}
    return list((satz.get("paare") if isinstance(satz, dict) else None) or [])


def _lange_woerter(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-zÄÖÜäöüß0-9]+", text) if len(w) >= KORPUS_WORTLAENGE}


def korpus_vorschlag(root: Any, zweck: str) -> tuple[Schablone | None, dict[str, Any] | None]:
    """Regel KORPUS: unter den selbst gebauten Paaren (Schablone, kein Modell -- N10) das mit den meisten gemeinsamen
    langen Zweckwörtern (mindestens eins); bei Gleichstand das älteste. Sonst keine."""
    woerter = _lange_woerter(zweck)
    beste, paar = 0, None
    for p in korpus(root):
        h = p.get("herkunft") or {}
        if not h.get("schablone") or h.get("modell"):
            continue
        gemeinsam = len(woerter & _lange_woerter(p.get("zweck") or ""))
        if gemeinsam > beste:
            beste, paar = gemeinsam, p
    if paar is None:
        return None, None
    return next((s for s in SCHABLONEN if s.name == paar["herkunft"]["schablone"]), None), paar


# ================================================================== Entwurf
def entwerfen(zweck: str, testfaelle: list[dict[str, Any]], *, schlagworte: list[str] | None = None,
              orakel: Callable[[list[int]], int | None] | None = None, root: Any = None, stufe: int | None = None,
              art: str | None = None) -> dict[str, Any]:
    """Ein Werkzeug ohne Fremdmodell entwerfen. Antwort mit ``ok``: die Instruktionen (mit Marken), Eingabekodierung und
    die Herkunft (Weg, Schablone, Bausteine, Parameter bzw. Lochwerte, Orakelfragen); sonst ``grund``.

    Reihenfolge: Regel SCHABLONENWAHL (sonst mit `root` die Regel KORPUS), Stufe 1 (feste Parameterliste); hat die
    Schablone Löcher, prüft Z3 die Eindeutigkeit im Prüfbereich und sucht frei, wenn Stufe 1 nichts oder mehrere fand
    (Stufe 2). `stufe=1` nur Stufe 1 wie bisher, `stufe=2` nur die Lochsuche; `art` grenzt die Faltungsarten ein."""
    t0 = time.perf_counter()
    schablone, treffer = schablone_waehlen(zweck, schlagworte)
    aus_korpus = None
    if schablone is None and root is not None:
        schablone, aus_korpus = korpus_vorschlag(root, zweck)
    if schablone is None:
        # Regel RECHNUNG (01.11.2026, Owner 31.10.: 'einen simplen coding auftrag erkennt es nicht'): ohne Fachschablone
        # die Suche über Ausdrücke und Schleifenformen gegen die Testfälle (entwurf_rechnung)
        if stufe is None and art is None:
            from . import entwurf_folge, entwurf_liste, entwurf_rechnung

            # Regel LISTE (01.11.2026, Owner: 'kannst du mir ein quicksort programmcode bauen?'): trägt die erste Eingabe die
            # Länge der Liste, entwerfen Sortieren, Umkehren, Summe, Maximum und Minimum -- vor RECHNUNG und FOLGE, die
            # verschieden viele Eingaben nicht können. Passt keine Form und haben die Fälle verschieden viele Eingaben, ist die
            # Absage der Liste endgültig (die alten Regeln könnten hier nur den Rat wiederholen)
            if entwurf_liste.zustaendig(testfaelle):
                liste = entwurf_liste.entwerfen(zweck, testfaelle)
                if liste.get("ok"):
                    return liste
                if liste.get("endgueltig") or liste.get("mehrdeutig"):
                    return {"ok": False, "grund": "keine Schablone eindeutig gewählt (Regel SCHABLONENWAHL, Regel KORPUS); "
                            + str(liste["grund"]), "treffer": treffer, **{k: liste[k] for k in ("mehrdeutig",) if k in liste}}

            # Regeln TEXT und FOLGE (01.11.2026: 'Gib Hallo Welt aus', 'Zahlen 1 bis n', 'Teiler von n' scheiterten an
            # 'genau ein erwartetes Ergebnis'): mehrere Ausgaben oder Fälle ohne Eingaben gehen an entwurf_folge
            weg = entwurf_folge if entwurf_folge.zustaendig(testfaelle) else entwurf_rechnung
            r = weg.entwerfen(zweck, testfaelle)
            if r.get("ok"):
                return r
            return {"ok": False, "grund": "keine Schablone eindeutig gewählt (Regel SCHABLONENWAHL, Regel KORPUS); "
                    + str(r.get("grund") or ""), "treffer": treffer}
        return {"ok": False, "grund": "keine Schablone eindeutig gewählt (Regel SCHABLONENWAHL, Regel KORPUS)",
                "treffer": treffer}
    vorsilbe = f"Korpus-Vorschlag {schablone.name}: " if aus_korpus else ""
    erwartet = [(list(f.get("eingaben") or []), _erwartung(f)) for f in testfaelle]
    if not erwartet or any(e is None for _, e in erwartet):
        return {"ok": False, "grund": vorsilbe + "jeder Testfall braucht genau ein erwartetes Ergebnis",
                "schablone": schablone.name}
    passend: list[dict[str, Any]] = []
    familie = schablone.parameter(zweck, testfaelle) if stufe != 2 else []
    for p in familie:
        if art and p.get("art") != art:
            continue
        try:
            if all(schablone.referenz(p, e) == w for e, w in erwartet):
                passend.append(p)
        except (ValueError, TypeError, IndexError, OverflowError):
            continue
    herkunft: dict[str, Any] = {"autor": AUTOR, "weg": WEG, "schablone": schablone.name,
                                "bausteine": schablone.bausteine, "familie": len(familie), "modell": None}
    if aus_korpus:
        herkunft.update(schablone_aus="korpus", korpus_zweck=aus_korpus.get("zweck"))
    if schablone.name == "faltung_bytes" and stufe != 1:
        arten = [a for a in LOECHER if not art or a == art]
        start = passend[0] if len(passend) == 1 else None
        _UHR.sekunden, _UHR.fragen = 0.0, 0
        z = _faltung_stufe2(erwartet, arten=arten, start=start, orakel=orakel)
        eindeutigkeit = {"z3_grenze_ms": int(Z3_ZEIT_MS), "z3_sekunden": round(_UHR.sekunden, 3),
                         "z3_fragen": _UHR.fragen, "pruefbereich": f"Eingaben aus {PRUEF_LAENGEN[0]}..{PRUEF_LAENGEN[-1]} Bytes",
                         "modul": {a: ("exakt (ggT der Testfälle)" if _modul_kandidaten(a, erwartet) is not None
                                       else "symbolisch (Fälle beschränken m nicht)") for a in arten if "m" in LOECHER[a]}}
        if not z["ok"]:
            return {"ok": False, "grund": vorsilbe + z["grund"], "schablone": schablone.name, "eindeutigkeit": eindeutigkeit,
                    **{k: z[k] for k in ("unterscheidung", "orakelfragen") if k in z}}
        p = {"art": z["art"], **z["loecher"]}
        if start is None or z["orakelfragen"]:
            herkunft.update(weg="schablone+z3", loecher=z["loecher"])
        eindeutigkeit["ergebnis"] = z.get("eindeutig") or "eindeutig"
        herkunft.update(parameter=p, passende_parameter=len(passend), orakelfragen=z["orakelfragen"],
                        eindeutigkeit=eindeutigkeit, eindeutig=z.get("eindeutig") or
                        f"Z3 im Prüfbereich (Eingaben aus {PRUEF_LAENGEN[0]}..{PRUEF_LAENGEN[-1]} Bytes)")
    else:
        if not passend:
            return {"ok": False, "grund": f"{vorsilbe}kein Parameter der Schablone {schablone.name} besteht die "
                    "Testfälle", "schablone": schablone.name, "familie": len(familie)}
        p = passend[0]
        herkunft.update(parameter=p, passende_parameter=len(passend))
    return {"ok": True, "instructions": schablone.code(p), "eingabe": "zahlen", "ausgabe": "zahlen",
            "sekunden": round(time.perf_counter() - t0, 3), "herkunft": herkunft}


def selbst_bauen(root: Any, name: str, zweck: str, testfaelle: list[dict[str, Any]], *,
                 schlagworte: list[str] | None = None,
                 orakel: Callable[[list[int]], int | None] | None = None) -> dict[str, Any]:
    """Entwerfen und über `werkzeuge.bauen` prüfen und ablegen (Kandidat); ein erfolgreicher Bau wird Korpuspaar.
    Ohne Entwurf: ``ok: false`` mit Grund, kein Korpuspaar (N7)."""
    from . import werkzeuge as W

    e = entwerfen(zweck, testfaelle, schlagworte=schlagworte, orakel=orakel, root=root)
    if not e["ok"]:
        return {"ok": False, "stufe": "entwurf", **e}
    gebaut = W.bauen(root, {"name": name, "zweck": zweck, "instructions": e["instructions"], "eingabe": e["eingabe"],
                            "ausgabe": e["ausgabe"], "testfaelle": testfaelle,
                            "schlagworte": list(schlagworte or [])}, herkunft=e["herkunft"])
    if gebaut.get("ok"):
        korpus_vermerken(root, zweck=zweck, schlagworte=schlagworte, testfaelle=testfaelle, herkunft=e["herkunft"],
                         sha256=gebaut.get("sha256"))
    return {**gebaut, "entwurf": {k: e[k] for k in ("sekunden", "herkunft")}}


# ================================================================== Ausgang je Bauauftrag (erst der eigene Entwurf)
#: 29.10.2026 (Auflage b): jeder Bauauftrag endet in genau einem Ausgang -- gezählt im Kern
AUSGAENGE = ("selbst", "rueckfall_modell", "beide_gescheitert")
AUSGANG_DATEI = "entwurf-ausgaenge.kiz"
AUSGANG_SCHEMA = "kaizen.kiz-entwurf-ausgaenge/1"
EREIGNIS_AUSGANG = "kiz.entwurf.ausgang"
MAX_AUSGANG_ZEILEN = 200


def ausgang_vermerken(root: Any, ausgang: str, *, zweck: str = "", grund: str = "", sha256: str | None = None,
                      ereignis: Callable[[str, dict[str, Any]], Any] | None = None) -> dict[str, int]:
    """Einen Ausgang vermerken: ``selbst`` (der eigene Entwurf hat entworfen und gebaut), ``rueckfall_modell`` (der eigene Entwurf
    scheiterte mit `grund`, das Modell baute), ``beide_gescheitert``. Antwort: die Zähler danach."""
    from .host import datensaetze as json_ablage
    from .host import jetzt as ortszeit

    from . import werkzeuge as W

    if ausgang not in AUSGAENGE:
        raise W.WerkzeugFehler(f"Ausgang: {', '.join(AUSGAENGE)}")
    pfad = W.ablage(root) / AUSGANG_DATEI
    satz = json_ablage.lesen(pfad) if json_ablage.vorhanden(pfad) else {}
    if not isinstance(satz, dict) or not schema_gleich(satz.get("schema"), AUSGANG_SCHEMA):
        satz = {"schema": AUSGANG_SCHEMA, "zaehler": dict.fromkeys(AUSGAENGE, 0), "zeilen": []}
    zeile = {"zeit": ortszeit().isoformat(timespec="seconds"), "ausgang": ausgang, "zweck": str(zweck)[:500],
             "grund": str(grund)[:500], "sha256": sha256}
    satz["zaehler"][ausgang] += 1
    satz["zeilen"] = (satz["zeilen"] + [zeile])[-MAX_AUSGANG_ZEILEN:]
    pfad.parent.mkdir(parents=True, exist_ok=True)
    json_ablage.schreiben(pfad, satz)
    if ereignis is not None:
        ereignis(EREIGNIS_AUSGANG, zeile)
    return dict(satz["zaehler"])


def ausgaenge(root: Any) -> dict[str, Any]:
    """Zähler und letzte Zeilen der Ausgänge, dazu der Anteil ohne Fremdmodell (selbst / alle, None ohne Auftrag)."""
    from .host import datensaetze as json_ablage

    from . import werkzeuge as W

    pfad = W.ablage(root) / AUSGANG_DATEI
    satz = json_ablage.lesen(pfad) if json_ablage.vorhanden(pfad) else {}
    zaehler = (satz.get("zaehler") if isinstance(satz, dict) else None) or dict.fromkeys(AUSGAENGE, 0)
    alle = sum(zaehler.values())
    return {"zaehler": zaehler, "anteil_ohne_fremdmodell": (zaehler["selbst"] / alle) if alle else None,
            "zeilen": list(reversed((satz.get("zeilen") if isinstance(satz, dict) else None) or []))[:20]}


__all__ = ["AUSGAENGE", "AUTOR", "BAUSTEINE", "EINHEITEN", "EREIGNIS_AUSGANG", "SCHABLONEN", "WEG", "ausgaenge",
           "ausgang_vermerken", "bausteine_ablegen", "bausteine_pruefen", "einheiten_aus_zweck", "entwerfen",
           "konst", "schablone_waehlen", "selbst_bauen"]
