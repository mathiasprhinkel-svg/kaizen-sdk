# SPDX-License-Identifier: Apache-2.0
"""Die normative Semantik der KAIZEN-ISA (ADR-0303, Stufe 1).

**Wozu diese Datei.** Bis hierher stand die Bedeutung jeder Instruktion
sechsfach im Projekt: einmal in der VM (`codec_v6.run_v6`) und je einmal
in fünf Backend-Übersetzern. Sechs Stellen, die auseinanderlaufen
können, und ein Test, der sie nur paarweise an Beispielen verglich.

Real auseinandergelaufen sind sie auch: `1 << 64` ergab in der VM
**2⁶⁴** — einen Wert, der in 64 Bit nicht hineinpasst —, während das
C-Backend `a << b` auf `int64_t` erzeugt, was in C **undefiniertes
Verhalten** ist. Dasselbe Programm lieferte in der VM ein exaktes
Ergebnis und im kompilierten Programm ein beliebiges.

Hier steht ab jetzt, was richtig ist. Die VM ruft diese Funktionen auf,
die Backends werden gegen sie geprüft.

Das Zahlenmodell
----------------
**64 Bit mit definiertem Umlauf** (Owner-Entscheidung 2026-09-21,
ADR-0303). Jede Zelle trägt 64 Bit. Arithmetik rechnet modulo 2⁶⁴;
das Ergebnis wird als vorzeichenbehaftet gelesen, wo die Instruktion
das vorsieht, und als vorzeichenlos, wo ihr Name es sagt (`DIVU`,
`LTU`, `SHRU`, …).

Damit ist KAIZEN auf Zielsysteme abbildbar, statt nur auf sich selbst.
Der Preis: `1 << 64` ergibt **0**, nicht 2⁶⁴ — eine Verhaltensänderung
gegenüber jeder Fassung vor 0.5.322.

Die Ränder, die vorher niemand festgelegt hatte
-----------------------------------------------
Ein Zahlenmodell allein genügt nicht. Die folgenden Fälle treten real
auf, und ohne Festlegung tut jedes Ziel etwas anderes:

* **Division durch Null** — Fehler, kein Ergebnis. Die VM wirft, die
  Backends müssen ebenso abbrechen. (So war es in der VM schon.)
* **INT64_MIN / -1** — der mathematisch richtige Wert 2⁶³ passt nicht
  in 64 Bit. In C ist dieser Fall **undefiniert**. Festgelegt:
  Umlauf, das Ergebnis ist wieder INT64_MIN. Das ist, was eine
  x86-Maschine ohne Prüfung täte, und es bleibt eine Rechnung statt
  eines Absturzes.
* **Schieben um ≥ 64** — in C undefiniert, in JavaScript modulo 32, in
  Python ein beliebig großes Ergebnis. Festgelegt: das Ergebnis ist
  **0** für `SHL` und `SHRU`; für `SAR` ist es **0 oder -1**, je nach
  Vorzeichen. Das ist die Bedeutung, die ein unbegrenzter Schiebevorgang
  hätte, ohne dass eine Maschine sie liefern müsste.
* **Negative Schiebeweite** — es gibt keine. Die Weite wird als
  vorzeichenlose Zahl gelesen, und damit ist jede Weite ≥ 64 der Fall
  oben.
* **NEG von INT64_MIN** — Umlauf, ergibt wieder INT64_MIN.
* **32-Bit-Ergebnisse in einer 64-Bit-Zelle** — werden
  **vorzeichenerweitert**, auch bei vorzeichenlosen Operationen wie
  `DIVU32` oder `ROL32`. Das ist die Konvention von RISC-V (die
  `W`-Befehle) und die verbreitete Wahl bei 64-Bit-Maschinen mit
  32-Bit-Operationen.

  `ZEXT32` ist die ausdrückliche Ausnahme — dafür gibt es diese
  Instruktion: sie füllt mit Nullen und liefert nie einen negativen
  Wert.

  Vor dieser Festlegung lieferte die VM bei `ROL32` ein vorzeichenloses
  Ergebnis (2147483648) und bei `WRAP32` ein vorzeichenbehaftetes
  (-2147483648) — dieselbe Bitfolge, zwei Lesarten, je nach
  Instruktion.

Wer eine dieser Regeln ändert, ändert die Bedeutung bestehender
Programme. Deshalb stehen sie hier und nicht verstreut im Code.
"""
from __future__ import annotations

from .isa_v6 import MASK32, MASK64, to_signed32, to_signed64

#: Die Wortbreite, in der gerechnet wird. Eine Konstante, kein
#: Literal an zwanzig Stellen -- eine spätere Breite bliebe sonst
#: ein Suchproblem.
WORT_BITS = 64
WORT_MASKE = MASK64

#: Größter und kleinster vorzeichenbehafteter Wert.
INT64_MAX = (1 << 63) - 1
INT64_MIN = -(1 << 63)


class KaizenSemantikFehler(ValueError):
    """Ein Fall, den die Semantik ausdrücklich als Fehler festlegt --
    Division durch Null etwa. Kein Programmierfehler in KAIZEN,
    sondern ein Programm, das etwas Unzulässiges verlangt."""


# --------------------------------------------------------------------
#  Grundlagen
# --------------------------------------------------------------------

def wort(wert: int) -> int:
    """Auf die Wortbreite bringen, vorzeichenlos gelesen."""
    return wert & WORT_MASKE


def s64(wert: int) -> int:
    """Auf die Wortbreite bringen, vorzeichenbehaftet gelesen."""
    return to_signed64(wert)


def u64(wert: int) -> int:
    return wert & MASK64


# --------------------------------------------------------------------
#  Arithmetik
# --------------------------------------------------------------------

def add(a: int, b: int) -> int:
    return s64(a + b)


def sub(a: int, b: int) -> int:
    return s64(a - b)


def mul(a: int, b: int) -> int:
    return s64(a * b)


def neg(a: int) -> int:
    """`-INT64_MIN` passt nicht in 64 Bit -- Umlauf, wieder INT64_MIN."""
    return s64(-a)


def div(a: int, b: int) -> int:
    """Ganzzahldivision, zur Null gerundet (wie C99 und wie `tdiv` in
    den Backends).

    `INT64_MIN / -1` ist in C undefiniert; hier festgelegt als Umlauf.
    """
    if b == 0:
        raise KaizenSemantikFehler("DIV by zero")
    a, b = s64(a), s64(b)
    q = abs(a) // abs(b)
    if (a >= 0) != (b >= 0):
        q = -q
    return s64(q)


def mod(a: int, b: int) -> int:
    """Rest mit dem Vorzeichen des Dividenden -- passend zu `div`,
    sodass `div(a,b) * b + mod(a,b) == a` gilt (im Rahmen des Umlaufs)."""
    if b == 0:
        raise KaizenSemantikFehler("MOD by zero")
    a, b = s64(a), s64(b)
    r = abs(a) % abs(b)
    return s64(-r if a < 0 else r)


def divu(a: int, b: int) -> int:
    if b == 0:
        raise KaizenSemantikFehler("DIVU by zero")
    return s64(u64(a) // u64(b))


def modu(a: int, b: int) -> int:
    if b == 0:
        raise KaizenSemantikFehler("MODU by zero")
    return s64(u64(a) % u64(b))


def abs_(a: int) -> int:
    """`abs(INT64_MIN)` passt nicht -- Umlauf, wieder INT64_MIN."""
    return s64(abs(s64(a)))


def min_(a: int, b: int) -> int:
    return s64(min(s64(a), s64(b)))


def max_(a: int, b: int) -> int:
    return s64(max(s64(a), s64(b)))


# --------------------------------------------------------------------
#  Bitoperationen
# --------------------------------------------------------------------

def mulhu(a: int, b: int) -> int:
    """Obere 64 Bit des vorzeichenlosen 128-Bit-Produkts."""
    return s64((u64(a) * u64(b)) >> WORT_BITS)


def bswap(a: int) -> int:
    """Die acht Bytes in umgekehrter Reihenfolge."""
    return s64(int.from_bytes(u64(a).to_bytes(8, "little"), "big"))


def und(a: int, b: int) -> int:
    return s64(u64(a) & u64(b))


def oder(a: int, b: int) -> int:
    return s64(u64(a) | u64(b))


def xor(a: int, b: int) -> int:
    return s64(u64(a) ^ u64(b))


def nicht(a: int) -> int:
    return s64(~u64(a))


def _weite(b: int) -> int:
    """Die Schiebeweite, vorzeichenlos gelesen.

    Es gibt keine negative Weite: `-1` ist 2⁶⁴-1 und damit ≥ 64, also
    der Randfall, den die Regeln unten behandeln.
    """
    return u64(b)


def shl(a: int, b: int) -> int:
    """Links schieben. Weite ≥ 64 ergibt 0 (in C undefiniert)."""
    n = _weite(b)
    if n >= WORT_BITS:
        return 0
    return s64(u64(a) << n)


def shru(a: int, b: int) -> int:
    """Logisch rechts schieben, Nullen nach. Weite ≥ 64 ergibt 0."""
    n = _weite(b)
    if n >= WORT_BITS:
        return 0
    return s64(u64(a) >> n)


def sar(a: int, b: int) -> int:
    """Arithmetisch rechts schieben, Vorzeichen nach.

    Weite ≥ 64 ergibt **0 oder -1**, je nach Vorzeichen -- das Ergebnis,
    das ein unbegrenztes Schieben hätte.
    """
    wert = s64(a)
    n = _weite(b)
    if n >= WORT_BITS:
        return -1 if wert < 0 else 0
    return s64(wert >> n)


def rol(a: int, b: int) -> int:
    n = _weite(b) % WORT_BITS
    v = u64(a)
    return s64(((v << n) | (v >> (WORT_BITS - n))) & MASK64) if n else s64(v)


def ror(a: int, b: int) -> int:
    n = _weite(b) % WORT_BITS
    v = u64(a)
    return s64(((v >> n) | (v << (WORT_BITS - n))) & MASK64) if n else s64(v)


def popcnt(a: int) -> int:
    return bin(u64(a)).count("1")


def clz(a: int) -> int:
    """Führende Nullen. Für 0 sind es alle 64."""
    v = u64(a)
    return WORT_BITS if v == 0 else WORT_BITS - v.bit_length()


# --------------------------------------------------------------------
#  Vergleiche -- liefern 1 oder 0
# --------------------------------------------------------------------

def eq(a: int, b: int) -> int:
    return 1 if u64(a) == u64(b) else 0


def ne(a: int, b: int) -> int:
    return 1 if u64(a) != u64(b) else 0


def lt(a: int, b: int) -> int:
    return 1 if s64(a) < s64(b) else 0


def le(a: int, b: int) -> int:
    return 1 if s64(a) <= s64(b) else 0


def gt(a: int, b: int) -> int:
    return 1 if s64(a) > s64(b) else 0


def ge(a: int, b: int) -> int:
    return 1 if s64(a) >= s64(b) else 0


def ltu(a: int, b: int) -> int:
    return 1 if u64(a) < u64(b) else 0


def gtu(a: int, b: int) -> int:
    return 1 if u64(a) > u64(b) else 0


# --------------------------------------------------------------------
#  32-Bit-Varianten
# --------------------------------------------------------------------

def wrap32(a: int) -> int:
    return s64(to_signed32(a))


def wrap64(a: int) -> int:
    return s64(a)


def _u32(a: int) -> int:
    return a & MASK32


def divu32(a: int, b: int) -> int:
    if _u32(b) == 0:
        raise KaizenSemantikFehler("DIVU32 by zero")
    return s64(to_signed32(_u32(a) // _u32(b)))


def modu32(a: int, b: int) -> int:
    if _u32(b) == 0:
        raise KaizenSemantikFehler("MODU32 by zero")
    return s64(to_signed32(_u32(a) % _u32(b)))


def shru32(a: int, b: int) -> int:
    n = _weite(b)
    if n >= 32:
        return 0
    return s64(to_signed32(_u32(a) >> n))


def rol32(a: int, b: int) -> int:
    n = _weite(b) % 32
    v = _u32(a)
    return s64(to_signed32(((v << n) | (v >> (32 - n))) & MASK32)) if n else s64(to_signed32(v))


def ror32(a: int, b: int) -> int:
    n = _weite(b) % 32
    v = _u32(a)
    return s64(to_signed32(((v >> n) | (v << (32 - n))) & MASK32)) if n else s64(to_signed32(v))


def popcnt32(a: int) -> int:
    return bin(_u32(a)).count("1")


def clz32(a: int) -> int:
    v = _u32(a)
    return 32 if v == 0 else 32 - v.bit_length()


def ltu32(a: int, b: int) -> int:
    return 1 if _u32(a) < _u32(b) else 0


def gtu32(a: int, b: int) -> int:
    return 1 if _u32(a) > _u32(b) else 0


# --------------------------------------------------------------------
#  Breitenwechsel
# --------------------------------------------------------------------

def _sext(a: int, bits: int) -> int:
    """Vorzeichenerweiterung aus `bits` Bit."""
    maske = (1 << bits) - 1
    v = a & maske
    return s64(v - (1 << bits) if v >> (bits - 1) else v)


def sext8(a: int) -> int:
    return _sext(a, 8)


def sext16(a: int) -> int:
    return _sext(a, 16)


def sext32(a: int) -> int:
    return _sext(a, 32)


def zext32(a: int) -> int:
    """Vorzeichenlos auf 32 Bit beschneiden -- das Ergebnis ist nie
    negativ, anders als bei `sext32`."""
    return s64(a & MASK32)


# --------------------------------------------------------------------
#  Die Tabelle
# --------------------------------------------------------------------

#: Instruktion -> (Stelligkeit, Referenzfunktion).
#:
#: Was hier fehlt, hängt am **Zustand** der Maschine und nicht nur an
#: seinen Operanden: Sprünge, Speicher, Stapel, Ein-/Ausgabe. Die
#: bleiben in der VM.
#:
#: Die **Gleitkomma-Instruktionen** fehlen aus einem anderen Grund: sie
#: folgen IEEE-754, einem Standard, den alle Ziele bereits teilen. Das
#: ist keine Festlegung, die hier zu treffen wäre -- aber auch kein
#: Freibrief: ob jedes Backend ihn gleich umsetzt (NaN, Unendlich,
#: Rundung), ist nicht geprüft und gehört in eine eigene Runde.
TABELLE: dict[str, tuple[int, object]] = {
    "ADD": (2, add), "SUB": (2, sub), "MUL": (2, mul), "DIV": (2, div),
    "MOD": (2, mod), "NEG": (1, neg), "ABS": (1, abs_),
    "MIN": (2, min_), "MAX": (2, max_),
    "DIVU": (2, divu), "MODU": (2, modu), "MULHU": (2, mulhu), "BSWAP": (1, bswap),
    "AND": (2, und), "OR": (2, oder), "XOR": (2, xor), "NOT": (1, nicht),
    "SHL": (2, shl), "SHR": (2, sar), "SHRU": (2, shru), "SAR": (2, sar),
    "ROL": (2, rol), "ROR": (2, ror),
    "POPCNT": (1, popcnt), "CLZ": (1, clz),
    "EQ": (2, eq), "NE": (2, ne), "LT": (2, lt), "LE": (2, le),
    "GT": (2, gt), "GE": (2, ge), "LTU": (2, ltu), "GTU": (2, gtu),
    "WRAP32": (1, wrap32), "WRAP64": (1, wrap64),
    "DIVU32": (2, divu32), "MODU32": (2, modu32), "SHRU32": (2, shru32),
    "ROL32": (2, rol32), "ROR32": (2, ror32),
    "POPCNT32": (1, popcnt32), "CLZ32": (1, clz32),
    "LTU32": (2, ltu32), "GTU32": (2, gtu32),
    "SEXT8": (1, sext8), "SEXT16": (1, sext16), "SEXT32": (1, sext32),
    "ZEXT32": (1, zext32),
}

#: Randwerte, gegen die jede Instruktion geprüft wird. Nicht „ein
#: Beispielprogramm mit kleinen Werten“ (so prüfte ADR-0268, und genau
#: deshalb blieb die `SHL`-Abweichung unbemerkt), sondern die Stellen,
#: an denen sich Zahlenmodelle unterscheiden.
RANDWERTE: tuple[int, ...] = (
    0, 1, -1, 2, -2,
    INT64_MAX, INT64_MIN,
    INT64_MAX - 1, INT64_MIN + 1,
    63, 64, 65, 31, 32, 33, 127, 255,
    (1 << 32), (1 << 32) - 1, -(1 << 32),
    (1 << 63) - 1, 0x5555555555555555, -0x5555555555555555,
)


def anwenden(name: str, *operanden: int) -> int:
    """Eine Instruktion nach der normativen Semantik ausführen.

    Die VM ruft das auf. Wer hier etwas ändert, ändert die Sprache --
    und nicht nur eine von sechs Umsetzungen.
    """
    eintrag = TABELLE.get(name)
    if eintrag is None:
        raise KeyError(f"keine normative Semantik fuer {name!r}")
    stelligkeit, funktion = eintrag
    if len(operanden) != stelligkeit:
        raise TypeError(f"{name} nimmt {stelligkeit} Operanden, "
                        f"{len(operanden)} gegeben")
    return funktion(*operanden)               # type: ignore[operator]


def hat_semantik(name: str) -> bool:
    return name in TABELLE


__all__ = ["INT64_MAX", "INT64_MIN", "KaizenSemantikFehler", "RANDWERTE",
           "TABELLE", "WORT_BITS", "WORT_MASKE", "anwenden", "hat_semantik",
           "als_python_quelltext", "s64", "u64", "wort"]


# --------------------------------------------------------------------
#  Für Backends, die Python erzeugen
# --------------------------------------------------------------------

#: Die Funktionen, die ein erzeugtes Python-Programm braucht, in der
#: Reihenfolge ihrer Abhängigkeiten.
_EINBETTBAR = (
    "s64", "u64", "_weite", "add", "sub", "mul", "neg", "div", "mod",
    "divu", "modu", "mulhu", "bswap", "abs_", "min_", "max_", "und", "oder", "xor", "nicht",
    "shl", "shru", "sar", "rol", "ror", "popcnt", "clz",
    "eq", "ne", "lt", "le", "gt", "ge", "ltu", "gtu",
    "wrap32", "wrap64", "_u32", "divu32", "modu32", "shru32",
    "rol32", "ror32", "popcnt32", "clz32", "ltu32", "gtu32",
    "_sext", "sext8", "sext16", "sext32", "zext32",
)


def als_python_quelltext(einrueckung: str = "    ") -> str:
    """Die normative Semantik als Python-Quelltext, zum Einbetten.

    **Warum wörtlich und nicht nachgebaut:** Das Python-Backend erzeugt
    ein eigenständiges Programm ohne Abhängigkeit von diesem Paket. Es
    hatte deshalb eigene Hilfsfunktionen -- und die rechneten mit
    Pythons unbegrenzten Ganzzahlen weiter, während die VM längst
    maskierte. Real gemessen: **29 von 46 Instruktionen** wichen ab,
    `SHL` stürzte mit `MemoryError` ab, weil `1 << 2⁶⁴` eine Zahl mit
    Trillionen Bits wäre.

    Mit dem eingebetteten Quelltext ist das Backend **per Konstruktion**
    konform: ändert sich die Semantik hier, ändert sich der erzeugte
    Code mit. Das ist derselbe Gedanke wie beim eingebetteten UDS7-Leser
    im Installer (ADR-0298) -- eine Quelle, kein Abbild.

    `KaizenSemantikFehler` wird zu `RuntimeError`: das erzeugte Programm
    soll nichts aus diesem Paket brauchen.
    """
    import inspect

    # Die Basis zuerst und ausgeschrieben. `s64()` ruft `to_signed64()`
    # aus `isa_v6` -- ein blosser Verweis zurück auf `s64` wäre eine
    # Endlosrekursion (real passiert beim ersten Versuch).
    teile = [
        f"{einrueckung}MASK64 = (1 << 64) - 1",
        f"{einrueckung}MASK32 = (1 << 32) - 1",
        f"{einrueckung}WORT_BITS = 64",
        f"{einrueckung}WORT_MASKE = MASK64",
        f"{einrueckung}KaizenSemantikFehler = RuntimeError",
        f"{einrueckung}def to_signed64(v):",
        f"{einrueckung}    v &= MASK64",
        f"{einrueckung}    return v - (1 << 64) if v >> 63 else v",
        f"{einrueckung}def to_signed32(v):",
        f"{einrueckung}    v &= MASK32",
        f"{einrueckung}    return v - (1 << 32) if v >> 31 else v",
    ]
    hier = globals()
    for name in _EINBETTBAR:
        funktion = hier.get(name)
        if funktion is None:
            continue
        quelle = inspect.getsource(funktion)
        # Docstrings und Kommentare bleiben -- wer den erzeugten Code
        # liest, soll dieselbe Begründung finden wie hier.
        for zeile in quelle.splitlines():
            teile.append(einrueckung + zeile if zeile.strip() else "")
    return "\n".join(teile)
