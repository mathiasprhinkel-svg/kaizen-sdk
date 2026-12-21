# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-Prüfer: Eigenschaften eines Programms **beweisen**, nicht testen.

Owner 2026-09-20: 'dann ein ISA Prüfer implementieren.'

Warum auf ISA-Ebene
-------------------
Weil dort der Beweis am meisten wert ist. Alle Backends -- Python, C,
JavaScript, HTML, Arduino, Windows- und Linux-Binary -- entstehen aus
**demselben** Bitcode. Was hier bewiesen ist, gilt für sie alle.

Und die ISA ist dafür ungewöhnlich günstig: 95 Instruktionen, keine
Zeiger auf Funktionen fremder Bibliotheken, keine Nebenläufigkeit, ein
flacher Speicher. Ein C++-Verifizierer kämpft mit Aliasing,
undefiniertem Verhalten und der Standardbibliothek -- hier gibt es
nichts davon.

Zwei Stufen, mit klarer Trennung
--------------------------------
**Stufe 1 -- statisch, ohne Z3.** Stapeltiefe, Erreichbarkeit,
Sprungziele, HALT. Das sind Eigenschaften, die sich durch Verfolgen aller
Pfade im Programmgraphen entscheiden lassen, ohne einen Solver. Läuft
immer, kostet nichts.

**Stufe 2 -- mit Z3.** Division durch Null, Speichergrenzen,
benutzerdefinierte Behauptungen über Werte. Hier wird symbolisch
gerechnet; Z3 sucht ein Gegenbeispiel. Findet er keines **und** ist der
Pfadraum vollständig abgesucht, ist die Eigenschaft bewiesen.

**Was hier nicht behauptet wird.** Der Prüfer ist *bounded*: Schleifen
werden bis zu einer Schranke entrollt. Ohne Gegenbeispiel bis Schranke n
heißt das 'kein Gegenbeispiel bis n' -- **nicht** 'unmöglich'. Das steht
in jedem Ergebnis als `bounded` und `unrolled`, damit niemand mehr
herausliest, als bewiesen wurde. ADR-0085 hat das von Anfang an so
angelegt: 'selektiv, nicht total'.

Ohne Z3
-------
`z3-solver` ist eine **optionale** Abhängigkeit. Fehlt sie, laufen die
statischen Prüfungen trotzdem, und die Solver-Prüfungen erscheinen als
`available: false` mit Grund -- nicht als 'bestanden'.
"""
from __future__ import annotations

import math
import operator
from dataclasses import dataclass, field
from typing import Any

from .ausnahmen import CODE_DIVISION, FANGBARE_BEFEHLE
from .isa_v5 import OPCODES_V5, SPRUNGBEFEHLE, split_operand_v5
from .isa_v6 import EXT_OPCODES, EXT_STACK_EFFECT

VERIFIER_SCHEMA = "kaizen.verify/1"

#: Wie oft eine Schleife beim symbolischen Durchlauf höchstens entrollt wird.
DEFAULT_UNROLL = 32

#: Stapelwirkung der Basisbefehle: (genommen, zurückgegeben).
BASE_STACK_EFFECT: dict[str, tuple[int, int]] = {
    "ADD": (2, 1), "SUB": (2, 1), "MUL": (2, 1), "DIV": (2, 1), "MOD": (2, 1),
    "NEG": (1, 1), "AND": (2, 1), "OR": (2, 1), "XOR": (2, 1), "NOT": (1, 1),
    "SHL": (2, 1), "SHR": (2, 1),
    "EQ": (2, 1), "NE": (2, 1), "LT": (2, 1), "LE": (2, 1), "GT": (2, 1), "GE": (2, 1),
    "DUP": (1, 2), "POP": (1, 0), "SWAP": (2, 2), "OVER": (2, 3), "ROT": (3, 3),
    "NOP": (0, 0), "OUT": (1, 0), "IN": (0, 1), "HALT": (0, 0),
    "PUSHI": (0, 1), "LOAD": (0, 1), "STORE": (1, 0),
    "LOADI": (1, 1), "STOREI": (2, 0),
    "JMP": (0, 0), "JZ": (1, 0), "JNZ": (1, 0), "CALL": (0, 0), "RET": (0, 0),
    "RALLOC": (0, 0), "RFREE": (0, 0), "RLOAD": (0, 1), "RSTORE": (1, 0),
}


#: Wie tief Aufrufe beim symbolischen Durchlauf höchstens geschachtelt werden. Tiefer heißt 'nicht prüfbar'.
DEFAULT_MAX_CALL_DEPTH = 64

class KaizenVerifyError(ValueError):
    """Das Programm ließ sich nicht prüfen (nicht: es ist falsch)."""


@dataclass
class Finding:
    """Ein Befund. `proved` unterscheidet Beweis von Gegenbeispiel."""

    check: str
    ok: bool
    detail: str
    at: int | None = None
    proved: bool = False
    counterexample: dict[str, Any] | None = None
    schranke: int | None = None         # tatsächlich vollständig abgesuchte Entroll-Schranke

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"check": self.check, "ok": self.ok, "detail": self.detail,
                               "proved": self.proved}
        if self.at is not None:
            out["at"] = self.at
        if self.schranke is not None:
            out["schranke"] = self.schranke
        if self.counterexample is not None:
            out["counterexample"] = self.counterexample
        return out


@dataclass
class VerifyReport:
    findings: list[Finding] = field(default_factory=list)
    z3_available: bool = False
    z3_reason: str | None = None
    unrolled: int = 0
    bounded: bool = True

    @property
    def ok(self) -> bool:
        return all(f.ok for f in self.findings)

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": VERIFIER_SCHEMA,
            "ok": self.ok,
            "findings": [f.as_dict() for f in self.findings],
            "z3": {"available": self.z3_available, "reason": self.z3_reason},
            # Ohne diese beiden Felder liest jemand aus "ok: true" einen
            # Totalbeweis heraus, den es nicht gibt.
            "bounded": self.bounded,
            "unrolled": self.unrolled,
            "means": ("keine Verletzung bis zur angegebenen Entroll-Schranke gefunden; "
                      "das ist kein Beweis für unbegrenzte Läufe"),
        }


def _stack_effect(name: str) -> tuple[int, int] | None:
    if name in BASE_STACK_EFFECT:
        return BASE_STACK_EFFECT[name]
    return EXT_STACK_EFFECT.get(name)


def _wirkung(parsed: list[tuple[str, tuple[int, ...]]], pc: int) -> tuple[int, int] | None:
    """Stapelwirkung an `pc`; bei `HOSTCALL` mit konstanter, bekannter Kennung aus dem Katalog `kaizen.fremd/1`
    (Kennung plus Argumente -> Ergebnisse), sonst die Grundwirkung (nur die Kennung) -- dann meldet `check_hostcall`."""
    name = parsed[pc][0]
    if name == "HOSTCALL":
        from .fremd import konstante_kennung, wirkung

        kennung = konstante_kennung(parsed, pc)
        stelle = wirkung(kennung) if kennung is not None else None
        if stelle is not None:
            return 1 + stelle[0], stelle[1]
    return _stack_effect(name)


def check_hostcall(parsed: list[tuple[str, tuple[int, ...]]], faehigkeiten: Any = ()) -> list[Finding]:
    """Prüfart `hostcall` (Owner 13.12.2026 12:08 MEZ, „3 hostcall freigeben“): vor dem Lauf, ohne Solver.

    Jeder `HOSTCALL` braucht unmittelbar davor ein `PUSHI` mit einer Kennung aus dem Katalog `kaizen.fremd/1`, und kein
    Sprung darf direkt auf den `HOSTCALL` führen (dann käme die Kennung auf einem anderen Pfad von woanders). Ein
    Programm mit `CALLI` kann das nicht zeigen (das Ziel steht erst zur Laufzeit fest) und wird mit `HOSTCALL`
    abgewiesen. Erlaubt ist die Fähigkeit `rein`; jede andere (`datei`, Owner 19.12.2026) nur, wenn der Aufrufer sie in
    `faehigkeiten` ausdrücklich zulässt -- ohne Angabe bleibt alles wie bisher."""
    erlaubt = {"rein", *(str(f) for f in faehigkeiten)}
    stellen = [pc for pc, (name, _) in enumerate(parsed) if name == "HOSTCALL"]
    if not stellen:
        return []
    from .fremd import eintrag, konstante_kennung

    ziele = {ops[0] for name, ops in parsed if name in SPRUNGBEFEHLE}
    mit_calli = any(name == "CALLI" for name, _ in parsed)
    for pc in stellen:
        kennung = konstante_kennung(parsed, pc)
        if kennung is None:
            grund = f"HOSTCALL an Stelle {pc}: Kennung nicht konstant (davor kein PUSHI)"
        elif pc in ziele:
            grund = f"HOSTCALL an Stelle {pc}: ein Sprung führt direkt darauf, die Kennung ist nicht sicher konstant"
        elif mit_calli:
            grund = f"HOSTCALL an Stelle {pc}: das Programm hat CALLI, die Kennung ist nicht sicher konstant"
        elif eintrag(kennung) is None:
            grund = f"HOSTCALL an Stelle {pc}: Kennung {kennung} steht nicht im Katalog kaizen.fremd/1"
        elif eintrag(kennung)["faehigkeit"] not in erlaubt:
            grund = (f"HOSTCALL an Stelle {pc}: Fähigkeit {eintrag(kennung)['faehigkeit']} nicht erlaubt "
                     f"(erlaubt: {', '.join(sorted(erlaubt))})")
        else:
            continue
        return [Finding(check="hostcall", ok=False, at=pc, proved=True, detail=grund)]
    namen = sorted({eintrag(konstante_kennung(parsed, pc))["name"] for pc in stellen})   # type: ignore[arg-type,index]
    return [Finding(check="hostcall", ok=True, proved=True,
                    detail=f"{len(stellen)} HOSTCALL mit konstanter Kennung aus kaizen.fremd/1: {', '.join(namen)}")]


def _parse(program: list[str]) -> list[tuple[str, tuple[int, ...]]]:
    parsed = []
    for entry in program:
        name, operands = split_operand_v5(entry)
        if name not in OPCODES_V5 and name not in EXT_OPCODES:
            raise KaizenVerifyError(f"unknown instruction {name!r}")
        parsed.append((name, operands))
    return parsed


# --------------------------------------------------------------------------- #
# Stufe 1 -- statisch
# --------------------------------------------------------------------------- #
def check_stack_depth(parsed: list[tuple[str, tuple[int, ...]]]) -> list[Finding]:
    """Kann der Stapel leerlaufen?

    Verfolgt alle Pfade durch den Programmgraphen und führt je Stelle die
    **kleinstmögliche** Tiefe mit. Wird sie an einer Stelle negativ, ist ein
    Unterlauf erreichbar -- unabhängig von allen Werten, allein aus der
    Struktur. Das ist die stärkste Aussage dieser Stufe: sie braucht keinen
    Solver und gilt für jeden Eingabewert.

    `CALL` legt die Rücksprungstelle auf einen Rücksprungstapel, `RET`
    kehrt dorthin zurück (C750, 29.10.2026): eine Funktion, die
    einen Wert zurückgibt oder Argumente verbraucht, verändert die Tiefe
    beim Aufrufer -- vorher galt `CALL` als tiefenneutral, mit Fehlalarm
    im einen und übersehenem Unterlauf im anderen Fall. Nur bei Rekursion
    oder Aufruftiefe über `DEFAULT_MAX_CALL_DEPTH` fällt ein `CALL` auf
    die alte, tiefenneutrale Behandlung zurück.
    """
    n = len(parsed)
    Zustand = tuple[int, tuple[int, ...]]           # (pc, Rücksprungstapel)
    best: dict[Zustand, float] = {(0, ()): 0}
    queue: list[Zustand] = [(0, ())]
    findings: list[Finding] = []
    seen_underflow = False

    while queue:
        zustand = queue.pop()
        pc, calls = zustand
        depth = best[zustand]
        if not 0 <= pc < n:
            continue
        name, operands = parsed[pc]
        effect = _wirkung(parsed, pc)
        if effect is None:
            continue
        takes, gives = effect
        if depth - takes < 0 and not seen_underflow:
            seen_underflow = True
            findings.append(Finding(
                check="stack_underflow", ok=False, at=pc, proved=True,
                detail=(f"{name} an Stelle {pc} nimmt {takes} Wert(e), aber der Stapel "
                        f"kann dort mit {depth} ankommen")))
        new_depth = max(0, depth - takes) + gives

        targets: list[Zustand] = []
        if name == "JMP":
            targets = [(operands[0], calls)]
        elif name in ("JZ", "JNZ"):
            targets = [(operands[0], calls), (pc + 1, calls)]
        elif name == "CALL":
            if pc + 1 in calls or len(calls) >= DEFAULT_MAX_CALL_DEPTH:
                targets = [(operands[0], calls), (pc + 1, calls)]       # Rekursion: alte Behandlung
            else:
                targets = [(operands[0], calls + (pc + 1,))]
        elif name == "RET":
            targets = [(calls[-1], calls[:-1])] if calls else []
        elif name in ("HALT", "THROW"):
            targets = []                    # THROW: den Weg zum Handler trägt die Kante des TRY
        elif name == "TRY":
            # am Ziel liegt der Code über der gemerkten Tiefe; tiefer verbraucht heißt Laufzeitfehler, nicht Handler
            targets = [(pc + 1, calls)]
            fang = (operands[0], calls)
            if 0 <= fang[0] < n and (fang not in best or new_depth + 1 < best[fang]):
                best[fang] = new_depth + 1
                queue.append(fang)
        elif name == "CALLI":
            new_depth = math.inf            # Ziel und Wirkung unbekannt: dahinter ist kein Unterlauf bewiesen
            targets = [(pc + 1, calls)]
        else:
            targets = [(pc + 1, calls)]

        for target in targets:
            if not 0 <= target[0] < n:
                continue
            if target not in best or new_depth < best[target]:
                best[target] = new_depth
                queue.append(target)

    if not seen_underflow:
        findings.append(Finding(
            check="stack_underflow", ok=True, proved=not any(name == "CALLI" for name, _ in parsed),
            detail="auf keinem Pfad kann der Stapel leerlaufen (strukturell, für jede Eingabe)"
                   + ("; hinter CALLI ist die Tiefe unbekannt und nicht geprüft" if any(name == "CALLI" for name, _ in parsed) else "")))
    return findings


def check_reachability(parsed: list[tuple[str, tuple[int, ...]]]) -> list[Finding]:
    """Erreicht jeder Pfad ein HALT, und ist jede Instruktion erreichbar?

    Unerreichbarer Code ist kein Fehler, aber fast immer ein Versehen --
    ein Sprungziel daneben, ein `return` zu früh. Er wird deshalb gemeldet,
    aber nicht als Verletzung gewertet.
    """
    n = len(parsed)
    reached = set()
    queue = [0]
    while queue:
        pc = queue.pop()
        if pc in reached or not 0 <= pc < n:
            continue
        reached.add(pc)
        name, operands = parsed[pc]
        if name == "JMP":
            queue.append(operands[0])
        elif name in ("JZ", "JNZ", "CALL", "TRY"):
            queue.extend((operands[0], pc + 1))
        elif name in ("HALT", "RET", "THROW"):
            pass
        else:
            queue.append(pc + 1)

    findings = []
    unreachable = sorted(set(range(n)) - reached)
    findings.append(Finding(
        check="reachable", ok=True, proved=True,
        detail=("jede Instruktion ist erreichbar" if not unreachable
                else f"unerreichbar (kein Fehler, aber meist ein Versehen): {unreachable[:12]}")))

    has_halt = any(name == "HALT" for i, (name, _) in enumerate(parsed) if i in reached)
    findings.append(Finding(
        check="halt_reachable", ok=has_halt, proved=True,
        detail=("ein HALT ist erreichbar" if has_halt
                else "kein erreichbares HALT -- das Programm läuft bis max_steps")))
    return findings


def check_jump_targets(parsed: list[tuple[str, tuple[int, ...]]]) -> list[Finding]:
    n = len(parsed)
    bad = [(i, name, operands[0]) for i, (name, operands) in enumerate(parsed)
           if name in SPRUNGBEFEHLE and not 0 <= operands[0] < n]
    if bad:
        i, name, target = bad[0]
        return [Finding(check="jump_targets", ok=False, at=i, proved=True,
                        detail=f"{name} an Stelle {i} springt nach {target}, "
                               f"das Programm hat {n} Instruktionen")]
    indirect = [i for i, (name, _) in enumerate(parsed) if name == "CALLI"]
    detail = "alle Sprungziele liegen im Programm"
    if indirect:
        detail += (f"; {len(indirect)} indirekte(r) Aufruf(e) bei {indirect[:8]} -- "
                   f"deren Ziel steht erst zur Laufzeit fest und wird hier nicht geprüft")
    return [Finding(check="jump_targets", ok=True, proved=not indirect, detail=detail)]


# --------------------------------------------------------------------------- #
# Stufe 2 -- mit Z3
# --------------------------------------------------------------------------- #
def _load_z3() -> tuple[Any, str | None]:
    try:
        import z3
    except ImportError as error:
        return None, f"z3-solver nicht installiert ({error})"
    return z3, None


def _as_constant(z3: Any, expr: Any) -> int | None:
    """Ist der Ausdruck eine feste Zahl? Sonst None.

    Gebraucht für Speicheradressen: nur bei bekannter Adresse lässt sich
    sagen, welche Zelle getroffen wird. Bitvektoren werden vorzeichenbehaftet
    gelesen, wie die VM ihre Woerter liest.
    """
    try:
        if z3.is_int_value(expr):
            return expr.as_long()
        einfach = z3.simplify(expr)
        if z3.is_bv_value(einfach):
            return einfach.as_signed_long()
    except Exception:                                    # noqa: BLE001
        return None
    return None


#: Rechenschritte des symbolischen Durchlaufs insgesamt (über alle Vertiefungen); reichen sie nicht einmal für die
#: Schranke 1, heißt das 'nicht prüfbar'.
DEFAULT_MAX_SYMBOLIC_STEPS = 120_000

#: Befehle, die Speicherzellen schreiben, ohne dass der symbolische Durchlauf sie nachbildet
_SPEICHERSCHREIBER = frozenset({"MEMCPY", "MEMSET", "STOREB", "VFADD", "VFMUL", "VFSCALE", "VFMATMUL"})


def _schreibt_speicher(parsed: list[tuple[str, tuple[int, ...]]], pc: int) -> bool:
    """Schreibt der nicht nachgebildete Befehl an `pc` Speicherzellen? Beim HOSTCALL nur `datei.lesen`."""
    if parsed[pc][0] != "HOSTCALL":
        return parsed[pc][0] in _SPEICHERSCHREIBER
    from .fremd import eintrag, konstante_kennung

    kennung = konstante_kennung(parsed, pc)
    e = eintrag(kennung) if kennung is not None else None
    return e is None or e["name"] == "datei.lesen"


_DIVISIONEN = ("DIV", "MOD", "DIVU", "MODU", "DIVU32", "MODU32", "FDIV")

#: Zweistellige Wortbefehle, die auf 64-Bit-Bitvektoren genau der VM entsprechen (Umlauf inklusive).
_BITVEKTOR_OP = {"ADD": operator.add, "SUB": operator.sub, "MUL": operator.mul,
                 "AND": operator.and_, "OR": operator.or_, "XOR": operator.xor}


def _erreicht_division(parsed: list[tuple[str, tuple[int, ...]]]) -> set[int]:
    """Stellen, von denen aus im Programmgraphen noch eine Division erreichbar ist.

    Rückwärts über den Graphen: `CALL` geht zum Ziel **und** -- nach dem
    `RET` -- zur Stelle dahinter, `RET` zu jeder Rücksprungstelle. Das ist
    eine Überschätzung (sicher): ein Pfad, dessen Stelle nicht in dieser
    Menge liegt, kann keine Division mehr ausführen.
    """
    n = len(parsed)
    ruecksprung = [pc + 1 for pc, (name, _) in enumerate(parsed) if name == "CALL"]
    vor: dict[int, list[int]] = {}
    for pc, (name, operands) in enumerate(parsed):
        if name == "JMP":
            ziele = [operands[0]]
        elif name in ("JZ", "JNZ", "TRY"):
            ziele = [operands[0], pc + 1]
        elif name == "CALL":
            ziele = [operands[0], pc + 1]
        elif name == "RET":
            ziele = ruecksprung
        elif name in ("HALT", "THROW"):     # nach einem THROW: über die Kante des TRY und den Handler im Pfadzustand
            ziele = []
        elif name == "CALLI":
            ziele = list(range(n))      # Ziel unbekannt -- alles
        else:
            ziele = [pc + 1]
        for z in ziele:
            if 0 <= z < n:
                vor.setdefault(z, []).append(pc)
    menge = {pc for pc, (name, _) in enumerate(parsed) if name in _DIVISIONEN}
    offen = list(menge)
    while offen:
        for v in vor.get(offen.pop(), ()):
            if v not in menge:
                menge.add(v)
                offen.append(v)
    return menge


def _rekursion(parsed: list[tuple[str, tuple[int, ...]]]) -> int | None:
    """Stelle eines `CALL`, der einen Kreis im Aufrufgraphen schließt -- sonst None.

    Rekursion lässt sich mit einer Schranke je Stelle nicht ehrlich
    absuchen: die Schranke schnitte sie stillschweigend ab. Deshalb wird
    sie erkannt und als 'nicht prüfbar' gemeldet (C750, 29.10.2026).
    """
    n = len(parsed)

    def aufrufe(start: int) -> list[tuple[int, int]]:
        gesehen: set[int] = set()
        offen = [start]
        aus: list[tuple[int, int]] = []
        while offen:
            pc = offen.pop()
            if not 0 <= pc < n or pc in gesehen:
                continue
            gesehen.add(pc)
            name, operands = parsed[pc]
            if name == "CALL":
                aus.append((pc, operands[0]))
                offen.append(pc + 1)
            elif name == "JMP":
                offen.append(operands[0])
            elif name in ("JZ", "JNZ", "TRY"):
                offen.extend((operands[0], pc + 1))
            elif name not in ("RET", "HALT", "THROW"):
                offen.append(pc + 1)
        return aus

    aktiv: list[int] = []
    fertig: set[int] = set()

    def besuche(funktion: int) -> int | None:
        aktiv.append(funktion)
        for stelle, ziel in aufrufe(funktion):
            if ziel in aktiv:
                return stelle
            if ziel not in fertig:
                treffer = besuche(ziel)
                if treffer is not None:
                    return treffer
        aktiv.pop()
        fertig.add(funktion)
        return None

    return besuche(0)


#: Der absichtliche Abbruch (Grenzprüfung, `raise`, `assert` -- `struktur._abbruch`, ZEN-122): `PUSHI 1, PUSHI 0, NOP,
#: DIV`. Owner 13.12.2026 12:08 MEZ („1 a“): eigene Prüfart 'abbruch' („Abbruch bei ungültiger Eingabe“) statt
#: 'division_by_zero'; nur genau diese markierte Folge, jedes andere `/0` bleibt ein Fehler.
ABBRUCH_IDIOM: tuple[tuple[str, tuple[int, ...]], ...] = (("PUSHI", (1,)), ("PUSHI", (0,)), ("NOP", ()))


def ist_abbruch(parsed: list[tuple[str, tuple[int, ...]]], pc: int) -> bool:
    """Ist das `DIV` an `pc` der markierte, absichtliche Abbruch?"""
    return (0 <= pc < len(parsed) and parsed[pc][0] == "DIV" and pc >= len(ABBRUCH_IDIOM)
            and tuple((n, tuple(o)) for n, o in parsed[pc - len(ABBRUCH_IDIOM):pc]) == ABBRUCH_IDIOM)


def check_division_by_zero(parsed: list[tuple[str, tuple[int, ...]]], *,
                           unroll: int = DEFAULT_UNROLL,
                           max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
                           max_steps: int = DEFAULT_MAX_SYMBOLIC_STEPS) -> tuple[list[Finding], int]:
    """Kann ein Divisor null werden?

    Symbolische Ausführung: Eingaben und Speicherinhalte sind freie
    Variablen, alles andere wird mitgerechnet. An jedem `DIV`/`MOD` fragt
    Z3, ob der Divisor unter den Pfadbedingungen null sein **kann**.

    Gerechnet wird in 64-Bit-Bitvektoren mit der Semantik der VM
    (`semantik.py`): Umlauf bei `ADD`/`MUL`, Division zur Null hin, Rest
    mit dem Vorzeichen des Dividenden, `SHL`/`SHR` mit Weite >= 64. So
    kann auch ein Divisor auffallen, der erst durch Umlauf null wird, und
    `AND`/`OR`/`XOR`/`SHL`/`SHR` sind nachgebildet statt frei.

    `CALL` legt die Rücksprungstelle auf einen Rücksprungstapel im
    Pfadzustand, `RET` kehrt dorthin zurück (C750, 29.10.2026: vorher
    endete der Pfad bei `RET`, und Code hinter einem `CALL` blieb
    ungeprüft; ebenso endete jeder Pfad nach 32 **Befehlen**, nicht nach
    32 Schleifendurchläufen). Schleifen werden je Stelle und Pfad
    höchstens `k`-mal durchlaufen; `k` wächst schrittweise 1, 2, 4 … bis
    `unroll`, solange das Schrittbudget reicht. Die erreichte Schranke
    steht im Befund (`schranke`) und im Bericht (`unrolled`) -- nie mehr,
    als wirklich abgesucht ist.

    Ehrliche Grenzen statt Grün: eine Aufruftiefe über `max_call_depth`
    oder ein Budget, das nicht einmal für die Schranke 1 reicht, ergeben
    'nicht prüfbar' (`ok=False`). Hängt ein möglicher Null-Divisor nur an
    Werten nicht nachgebildeter Instruktionen, wird die Stelle als
    'ungeprüft' geführt, nicht als Fehler -- ein Gegenbeispiel aus einem
    freien Platzhalter ist keines.

    Unter einem `TRY` ist eine Division durch null kein Befund, sondern ein
    Weg zur Fehlerbehandlung (Code -1); jeder andere fangbare Befehl
    (`ausnahmen.FANGBARE_BEFEHLE`) öffnet denselben Weg mit freiem Code.
    """
    z3, reason = _load_z3()
    if z3 is None:
        return [Finding(check="division_by_zero", ok=True, proved=False,
                        detail=f"nicht geprüft: {reason}")], 0

    relevant = _erreicht_division(parsed)
    if not any(name in _DIVISIONEN for name, _ in parsed):
        return [Finding(check="division_by_zero", ok=True, proved=True,
                        detail="keine Division im Programm (strukturell, für jede Eingabe)")], 0

    rekursiv = _rekursion(parsed)
    if rekursiv is not None:
        return [Finding(check="division_by_zero", ok=False, at=rekursiv, proved=False,
                        detail=f"nicht prüfbar: rekursiver Aufruf an Stelle {rekursiv}")], 0

    breite = 64
    n = len(parsed)
    zaehler = [0]
    ungenau: dict[str, str] = {}        # freier Platzhalter -> nicht nachgebildete Instruktion
    schritte = [0]
    solver = z3.Solver()

    def bv(wert: int) -> Any:
        return z3.BitVecVal(wert, breite)

    null, eins = bv(0), bv(1)

    def frei(praefix: str, *, unmodelliert: str | None = None) -> Any:
        zaehler[0] += 1
        name = f"{praefix}_{zaehler[0]}"
        if unmodelliert is not None:
            ungenau[name] = unmodelliert
        return z3.BitVec(name, breite)

    def namen(ausdruecke: list[Any]) -> set[str]:
        gefunden: set[str] = set()
        offen = list(ausdruecke)
        while offen:
            e = offen.pop()
            if z3.is_const(e) and e.decl().kind() == z3.Z3_OP_UNINTERPRETED:
                gefunden.add(str(e))
            else:
                offen.extend(e.children())
        return gefunden

    def lesen(mem: dict[int | None, Any], zelle: int, pc: int) -> dict[int | None, Any]:
        """Ist der Speicher unbekannt (Schlüssel None: der Befehl, der ihn beschrieb), bekommt die Zelle beim ersten Lesen
        einen festen freien Wert -- eine Prüfung `x != 0` davor gilt dann auch für das nächste Lesen."""
        if None not in mem or zelle in mem:
            return mem
        return {**mem, zelle: frei(f"m{pc}", unmodelliert=mem[None])}

    def wert(model: Any, d: Any) -> str:
        v = model[d]
        return str(v.as_signed_long()) if z3.is_bv_value(v) else str(v)

    def suche(k: int) -> dict[str, Any]:
        """Ein vollständiger Durchlauf mit Schranke `k` je Stelle und Pfad -- oder der Grund, warum nicht."""
        abgeschnitten = 0
        abbrueche: set[int] = set()
        ungeprueft: list[tuple[int, str]] = []
        # (pc, Stapel, Speicher, Pfadbedingungen, Rücksprungstapel, Besuche je Stelle)
        #
        # **Der Speicher gehört dazu.** Jede Variable geht über
        # STORE/LOAD; ohne Modell wird sie beim Lesen zu einer freien
        # Variablen, und die Pfadbedingung `x != 0` aus dem `if` davor ist
        # verloren. Das Ergebnis wäre ein Fehlalarm auf **jedem**
        # geschuetzten Programm -- real beobachtet, bevor dieser Teil da war.
        #
        # Kein Besuchsschlüssel über Pfade hinweg: zwei Wege zur selben
        # Stelle mit gleich vielen Bedingungen können Verschiedenes wissen,
        # und den zweiten zu verwerfen hiesse, einen Pfad ungeprüft zu
        # lassen. Die Schranke je Stelle und Pfad hält die Suche endlich.
        # Zuletzt der Handler-Keller: (Ziel, Stapeltiefe, Aufruftiefe) je offenem TRY.
        Handler = tuple[tuple[int, int, int], ...]
        work: list[tuple[int, list[Any], dict[int | None, Any], list[Any], tuple[int, ...], dict[int, int], Handler]] = [
            (0, [], {}, [], (), {}, ())]

        def zum_handler(code: Any, stack: list[Any], mem: dict[int | None, Any], path: list[Any], calls: tuple[int, ...],
                        besuche: dict[int, int], handler: Handler) -> None:
            """Der Weg zur Fehlerbehandlung; liegt der Stapel unter der gemerkten Tiefe, endet der Pfad."""
            fang_ziel, tiefe, aufruftiefe = handler[-1]
            if len(stack) >= tiefe:
                work.append((fang_ziel, [*stack[:tiefe], code], dict(mem), path, calls[:aufruftiefe], besuche, handler[:-1]))

        while work:
            if schritte[0] >= max_steps:
                return {"art": "budget", "offen": len(work)}
            pc, stack, mem, path, calls, besuche, handler = work.pop()
            schritte[0] += 1
            # Nichts mehr zu teilen: weder hier noch nach einem Rücksprung.
            if not 0 <= pc < n or (pc not in relevant and not any(r in relevant for r in calls)
                                   and not any(h[0] in relevant for h in handler)):
                continue
            if besuche.get(pc, 0) >= k:
                abgeschnitten += 1
                continue
            besuche = {**besuche, pc: besuche.get(pc, 0) + 1}

            name, operands = parsed[pc]

            def pop(stack: list[Any] = stack) -> Any:
                return stack.pop() if stack else frei("in")

            # Fortsetzung am Schleifenende: Stelle und Rücksprungstapel (None: der Pfad endet hier).
            ziel: int | None = pc + 1
            aufrufe = calls

            if handler and name in FANGBARE_BEFEHLE and name not in _DIVISIONEN:
                adresse = _as_constant(z3, stack[-1]) if stack and name in ("LOADI", "STOREI") else None
                if adresse is None or not 0 <= adresse < 65536:
                    # ein Block kann halb geschrieben sein: dann gilt über den Speicher nichts mehr
                    zum_handler(frei(f"e{pc}", unmodelliert=name), stack, {None: name} if _schreibt_speicher(parsed, pc) else mem,
                                path, calls, besuche, handler)
            if name in _DIVISIONEN and handler and stack:
                divisor = stack[-1]
                fest = _as_constant(z3, divisor)
                if fest is None:
                    solver.push()
                    solver.add(*path, divisor == null)
                    moeglich = solver.check() != z3.unsat
                    solver.pop()
                else:
                    moeglich = fest == 0
                if moeglich:
                    zum_handler(bv(CODE_DIVISION), stack, mem, path if fest is not None else path + [divisor == null],
                                calls, besuche, handler)
                    if fest is not None:
                        continue
                    path = path + [divisor != null]
            elif name in _DIVISIONEN and ist_abbruch(parsed, pc):
                abbrueche.add(pc)              # absichtlicher Abbruch: der Pfad endet hier mit einem Laufzeitfehler
                continue
            if name in _DIVISIONEN:
                divisor = pop()
                dividend = pop()
                fest = _as_constant(z3, divisor)
                if fest is None:
                    solver.push()
                    solver.add(*path, divisor == null)
                    if solver.check() == z3.sat:
                        model = solver.model()
                        beteiligt = namen([divisor, *path])
                        solver.pop()
                        if beteiligt & ungenau.keys():
                            ungeprueft.append((pc, ", ".join(sorted({ungenau[x] for x in beteiligt & ungenau.keys()}))))
                            stack.append(frei(f"q{pc}", unmodelliert=name))
                            work.append((pc + 1, stack, mem, path, calls, besuche, handler))
                            continue
                        example = {str(d): wert(model, d) for d in model.decls()}
                        return {"art": "gegenbeispiel", "befund": Finding(
                            check="division_by_zero", ok=False, at=pc, proved=False,
                            detail=f"{name} an Stelle {pc} kann durch null teilen",
                            counterexample=example or {"hinweis": "erreichbar ohne Bedingung an die Eingabe"})}
                    solver.pop()
                elif fest == 0:
                    return {"art": "gegenbeispiel", "befund": Finding(
                        check="division_by_zero", ok=False, at=pc, proved=False,
                        detail=f"{name} an Stelle {pc} kann durch null teilen",
                        counterexample={"hinweis": "erreichbar ohne Bedingung an die Eingabe"})}
                # Auf diesem Pfad ist der Divisor nie null -- also exakt weiterrechnen.
                if name == "DIV":
                    stack.append(dividend / divisor)            # bvsdiv: zur Null hin, MIN/-1 läuft um
                elif name == "MOD":
                    stack.append(z3.SRem(dividend, divisor))    # Vorzeichen des Dividenden
                elif name == "DIVU":
                    stack.append(z3.UDiv(dividend, divisor))
                elif name == "MODU":
                    stack.append(z3.URem(dividend, divisor))
                else:
                    stack.append(frei(f"q{pc}", unmodelliert=name))
            elif name in ("PUSHI", "PUSHW"):
                stack.append(bv(operands[0]))
            elif name == "APPW":
                stack.append((pop() << bv(16)) | bv(operands[0]))
            elif name == "TRY":
                handler = (*handler, (operands[0], len(stack), len(calls)))
            elif name == "ENDTRY":
                if not handler:
                    continue                    # Laufzeitfehler: der Pfad endet
                handler = handler[:-1]
            elif name == "THROW":
                code = stack[-1] if stack else frei("in")
                if handler:
                    zum_handler(code, stack, mem, path, calls, besuche, handler)
                continue
            elif name == "IN":
                stack.append(frei("in"))
            elif name in ("ADD", "SUB", "MUL", "AND", "OR", "XOR"):
                b, a = pop(), pop()
                stack.append(_BITVEKTOR_OP[name](a, b))
            elif name in ("SHL", "SHR"):
                # Weite vorzeichenlos; >= 64 ergibt 0 bzw. das Vorzeichen -- wie bvshl/bvashr.
                b, a = pop(), pop()
                stack.append(a << b if name == "SHL" else a >> b)
            elif name == "NEG":
                stack.append(-pop())
            elif name == "NOT":
                stack.append(~pop())
            elif name == "DUP":
                v = pop(); stack.extend((v, v))
            elif name == "POP":
                pop()
            elif name == "SWAP":
                b, a = pop(), pop(); stack.extend((b, a))
            elif name == "OVER":
                b, a = pop(), pop(); stack.extend((a, b, a))
            elif name == "ROT":
                c, b, a = pop(), pop(), pop(); stack.extend((b, c, a))
            elif name == "OUT":
                pop()
            elif name in ("EQ", "NE", "LT", "LE", "GT", "GE"):
                b, a = pop(), pop()
                cond = {"EQ": a == b, "NE": a != b, "LT": a < b,      # vorzeichenbehaftet, wie semantik.lt
                        "LE": a <= b, "GT": a > b, "GE": a >= b}[name]
                stack.append(z3.If(cond, eins, null))
            elif name == "STORE":
                mem = dict(mem)
                mem[operands[0]] = pop()
            elif name == "LOAD":
                # Eine nie beschriebene Zelle ist 0 -- so verhält sich die VM.
                mem = lesen(mem, operands[0], pc)
                stack.append(mem.get(operands[0], null))
            elif name == "STOREI":
                addr = pop()
                value = pop()
                const = _as_constant(z3, addr)
                mem = dict(mem)
                if const is None:
                    # Berechnete Adresse: welche Zelle getroffen wird, ist
                    # unbekannt -- also gilt nichts mehr über den Speicher.
                    mem = {None: name}
                else:
                    mem[const] = value
            elif name == "LOADI":
                addr = pop()
                const = _as_constant(z3, addr)
                if const is not None:
                    mem = lesen(mem, const, pc)
                stack.append(mem.get(const, null) if const is not None else frei(f"m{pc}"))
            elif name in ("JZ", "JNZ"):
                test = z3.simplify(pop())
                taken = (test == null) if name == "JZ" else (test != null)
                fest = _as_constant(z3, test)
                if fest is None or (fest == 0) == (name == "JZ"):
                    work.append((operands[0], list(stack), dict(mem), path + [taken], calls, besuche, handler))
                if fest is None or (fest == 0) != (name == "JZ"):
                    work.append((pc + 1, list(stack), dict(mem), path + [z3.Not(taken)], calls, besuche, handler))
                continue
            elif name == "JMP":
                ziel = operands[0]
            elif name == "HALT":
                ziel = None
            elif name == "CALL":
                if len(calls) >= max_call_depth:
                    return {"art": "aufruftiefe", "at": pc}
                ziel, aufrufe = operands[0], calls + (pc + 1,)
            elif name == "RET":
                # ohne Aufrufer endet die VM mit einem Laufzeitfehler -- kein Teilen mehr
                ziel, aufrufe = (calls[-1], calls[:-1]) if calls else (None, calls)
                while handler and handler[-1][2] > len(aufrufe):
                    handler = handler[:-1]      # das TRY der verlassenen Funktion
            else:
                # Unmodellierte Instruktion: der Stapel wird nach ihrer
                # bekannten Wirkung fortgeschrieben, die Werte werden frei
                # und als ungenau markiert.
                effect = _wirkung(parsed, pc)
                if effect is None:
                    continue
                takes, gives = effect
                for _ in range(takes):
                    pop()
                for _ in range(gives):
                    stack.append(frei(f"v{pc}", unmodelliert=name))
                if _schreibt_speicher(parsed, pc):
                    mem = {None: name}
            if ziel is not None:
                work.append((ziel, stack, mem, path, aufrufe, besuche, handler))
        return {"art": "fertig", "abgeschnitten": abgeschnitten, "ungeprueft": ungeprueft, "abbrueche": abbrueche}

    erreicht: dict[str, Any] | None = None
    schranke = 0
    k = 1
    while True:
        ergebnis = suche(k)
        if ergebnis["art"] == "gegenbeispiel":
            return [ergebnis["befund"]], schritte[0]
        if ergebnis["art"] == "aufruftiefe":
            return [Finding(check="division_by_zero", ok=False, at=ergebnis["at"], proved=False,
                            detail=f"nicht prüfbar: Aufruftiefe über {max_call_depth} an Stelle {ergebnis['at']}")], \
                schritte[0]
        if ergebnis["art"] == "budget":
            break
        erreicht, schranke = ergebnis, k
        if not ergebnis["abgeschnitten"] or k >= unroll:
            break                       # nichts mehr abgeschnitten: tiefer bringt nichts Neues
        k = min(unroll, k * 2)

    if erreicht is None:
        return [Finding(check="division_by_zero", ok=False, proved=False,
                        detail=f"nicht prüfbar: Schrittbudget {max_steps} reicht nicht für Schranke 1")], schritte[0]
    findings: list[Finding] = [Finding(
        check="division_by_zero_ungeprueft", ok=True, at=at, proved=False,
        detail=f"ungeprüft: Divisor an Stelle {at} hängt an nicht nachgebildeten Werten ({wovon})")
        for at, wovon in sorted(set(erreicht["ungeprueft"]))]
    findings += [Finding(check="abbruch", ok=True, at=at, proved=False,
                         detail=f"Abbruch bei ungültiger Eingabe an Stelle {at} erreichbar (absichtlich, markiert)")
                 for at in sorted(erreicht.get("abbrueche", ()))]
    if erreicht["abgeschnitten"]:
        text = (f"kein durch null teilender Pfad bis Schranke {schranke} gefunden "
                f"({erreicht['abgeschnitten']} Pfadstücke dort abgeschnitten"
                + (f"; Schrittbudget {max_steps} reichte nicht für mehr" if schranke < unroll else "") + ")")
    else:
        text = f"kein durch null teilender Pfad gefunden (Schranke {schranke}, nichts abgeschnitten)"
    findings.append(Finding(check="division_by_zero", ok=True, proved=False, detail=text, schranke=schranke))
    return findings, schritte[0]


# --------------------------------------------------------------------------- #
def verify_program(program: list[str], *, unroll: int = DEFAULT_UNROLL,
                   use_z3: bool = True, faehigkeiten: Any = ()) -> VerifyReport:
    """Ein KAIZEN-Programm prüfen. `program` ist die Instruktionsliste. `faehigkeiten` nennt die Fähigkeiten des Katalogs
    `kaizen.fremd/1`, die der Aufrufer über `rein` hinaus zulässt (etwa `{"datei"}`)."""
    parsed = _parse(program)
    report = VerifyReport(unrolled=unroll)

    report.findings.extend(check_jump_targets(parsed))
    report.findings.extend(check_hostcall(parsed, faehigkeiten))
    report.findings.extend(check_stack_depth(parsed))
    report.findings.extend(check_reachability(parsed))

    z3, reason = _load_z3()
    report.z3_available = z3 is not None
    report.z3_reason = reason
    if use_z3 and z3 is not None:
        findings, _steps = check_division_by_zero(parsed, unroll=unroll)
        report.findings.extend(findings)
        # Nie mehr behaupten, als abgesucht ist: die erreichte Schranke, nicht die gewünschte.
        report.unrolled = min([unroll, *(f.schranke for f in findings if f.schranke is not None)])
    else:
        # **Immer** ein Befund, auch wenn nichts geprüft wurde. Ihn
        # wegzulassen hieße: ein Bericht ohne Beanstandung sähe aus, als
        # sei alles geprüft worden. `proved=False` sagt das Gegenteil.
        why = reason if z3 is None else "auf Wunsch abgeschaltet (--no-z3)"
        report.findings.append(Finding(check="division_by_zero", ok=True, proved=False,
                                       detail=f"nicht geprüft: {why}"))
    return report


def verify_bitcode(bitcode: bytes, **kwargs: Any) -> VerifyReport:
    """Wie `verify_program`, aber aus einem `.kiz` -- beide Teile."""
    from .bitcode import as_isa, unpack_bitcode

    return verify_program(unpack_bitcode(as_isa(bitcode)), **kwargs)


__all__ = ["BASE_STACK_EFFECT", "DEFAULT_MAX_CALL_DEPTH", "DEFAULT_MAX_SYMBOLIC_STEPS", "DEFAULT_UNROLL", "Finding", "KaizenVerifyError",
           "VERIFIER_SCHEMA", "VerifyReport", "check_division_by_zero", "check_hostcall",
           "check_jump_targets", "check_reachability", "check_stack_depth",
           "verify_bitcode", "verify_program"]
