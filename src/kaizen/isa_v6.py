# SPDX-License-Identifier: Apache-2.0
"""KAIZEN ISA v0.6 -- Escape-Erweiterung: Raum für das, was echte Sprachen brauchen.

Owner 2026-09-20: „ISA erweitern um möglichst großflächig alle
programmiersprachmöglichkeiten abzudecken.“

Der Befund, der diese Fassung ausgelöst hat
--------------------------------------------
Die v5-Tabelle ist zu **97,66 %** ausgeschoepft (Kraft-Summe 0,9766). Es
blieben genau **drei** freie 7-Bit-Codes -- `1111101`, `1111110`,
`1111111`. Für Gleitkomma, indirekte Aufrufe, Heap und Byte-Zugriffe
reicht das nicht annähernd; eine Tabelle neu zu bauen hätte jedes
bestehende Programm ungültig gemacht.

Deshalb ein **Escape-Präfix**, wie x86 es mit `0x0F` macht::

    1111111  <8 Bit>    ->  eine von 256 erweiterten Instruktionen

Kosten: 15 Bit je erweiterter Instruktion statt 7. Das ist der richtige
Handel -- die erweiterten Befehle sind selten (Gleitkomma-Rechnen,
Speicherverwaltung), die häufigen bleiben bei 3 bis 7 Bit. Zwei Codes
(`1111101`, `1111110`) bleiben weiterhin frei: wenn eine Messung über
reale Programme zeigt, dass ein erweiterter Befehl doch häufig ist,
kann er dort nach vorn rutschen.

**Jedes v5-Programm ist ein gültiges v6-Programm.** Die v5-Tabelle wird
unverändert übernommen, nicht neu vergeben.

Warum Gleitkomma als Bitmuster
------------------------------
Die VM rechnet mit Pythons unbegrenzten Ganzzahlen; eine Zelle hat
keinen Typ. Echte `float`-Zellen einzuführen hiesse, jeder Zelle einen
Typ zu geben -- ein Bruch, der jede Instruktion beruehrt.

Stattdessen liegt ein `double` als **IEEE-754-Bitmuster** in einer Zelle,
und `FADD` & Co. deuten ihre Operanden als solches. `ITOF`/`FTOI` wandeln
um. Das hält die Zelle typfrei und funktioniert in **allen** Backends
gleich: `struct` in Python, `memcpy`/Union in C, `DataView` in
JavaScript. Der Preis: wer ein Bitmuster mit `ADD` addiert, bekommt
Unsinn -- aber das gilt für jede untypisierte Maschine, und die
Alternative wäre ein Typsystem in einer Sprache, die bewusst keines hat.

Feste Breiten: 32 und 64 Bit
----------------------------
Owner 2026-09-20: „32-64 bit wär gut um kompatibel zu heutigen systemen
zu sein.“ Die VM rechnet mit Pythons **unbegrenzten** Ganzzahlen -- das
ist für die Sprache bequem, aber es ist nicht, was ein echter Prozessor
tut, und es ist nicht, was ein C-, JavaScript- oder WebAssembly-Backend
nachbilden kann.

Deshalb gibt es die Breiten **ausdrücklich**, nicht als stillen
Nebeneffekt:

* ``WRAP32``/``WRAP64`` schneiden auf Zweierkomplement-Breite ab -- genau
  das, was ``int32_t``/``int64_t`` bei Überlauf tun.
* ``SEXT8``/``SEXT16``/``SEXT32`` erweitern das Vorzeichen, ``ZEXT32``
  füllt mit Nullen -- die beiden Weisen, eine schmale Zahl zu verbreitern.
* Die vorzeichenlosen Befehle gibt es in beiden Breiten (``DIVU``/``DIVU32``
  und so fort). Eine 32-Bit-Division ist nicht dasselbe wie eine
  64-Bit-Division auf denselben Bits, und wer das verwechselt, bekommt
  Ergebnisse, die nur manchmal stimmen.
* Gleitkomma gibt es als ``double`` (Standard) und als ``float``:
  ``F32DEMOTE``/``F32PROMOTE`` runden zwischen beiden. Single Precision
  ist kein eigener Rechenweg, sondern eine Rundung -- so macht es auch
  WebAssembly, und es hält die Zahl der Instruktionen klein.

**Ohne** diese Befehle bleibt alles wie bisher unbegrenzt. Sie sind das
Werkzeug, um Systemverhalten nachzubilden, nicht eine neue Grundregel --
ein Programm, das sie nicht benutzt, rechnet exakt wie in v5.

Ausnahmen: `TRY`, `ENDTRY`, `THROW`
-----------------------------------
Owner 20.12.2026 19:36 MEZ: „ja, lückenliste erstellen und fehlende befehle
einbauen“. Der Bedarf steht in `docs/BEFEHLSSATZ-LUECKEN.md`. Die
Handler-Kette ist ein kleiner Keller neben Stapel und Aufrufkeller
(höchstens 32 Einträge aus Ziel, Stapeltiefe, Aufruftiefe); die Ziele
bleiben damit dieselbe Schleife in verschiedenen Schreibweisen. Die Regeln
stehen in `ausnahmen.py`:

* `TRY:ziel` merkt Ziel, Stapeltiefe und Aufruftiefe; `ENDTRY` nimmt den
  obersten Handler weg; ein `RET` aus der Funktion des `TRY` ebenso.
* `THROW` nimmt den Code vom Stapel, setzt Stapel und Aufrufkeller auf die
  gemerkte Tiefe, legt den Code ab und springt zum Ziel.
* Fehler der Maschine, die in jedem Ziel gleich eintreten, sind ebenso
  fangbar: -1 Division durch null, -2 Adresse/Stelle außerhalb, -3
  ungültiger Wert. Grenzen der Maschine (Schritte, Stapel, Aufruftiefe,
  Ausgabepuffer) und Programmfehler (leerer Stapel, `RET` ohne `CALL`)
  sind nie fangbar: sie liegen je Ziel woanders.

Was hier NICHT dazukommt
------------------------
**Nebenlaeufigkeit** mit gemeinsamem Speicher: sie braucht einen Scheduler
und liesse sich in den Backends nicht mehr als reine Zustandsmaschine
abbilden.
"""
from __future__ import annotations

import struct

from .isa import KaizenDecodeError, is_prefix_free
from .isa_v5 import OPCODES_V5, OPERAND_FIELDS_V5

#: Der Escape-Code. Danach folgen 8 Bit, die die erweiterte Instruktion
#: benennen. Einer der drei freien v5-Codes -- die beiden anderen bleiben
#: frei für spätere **kurze** Instruktionen.
EXT_PREFIX = "1111111"
EXT_OPERAND_BITS = 8

ISA_VERSION_V6 = 6

#: Erweiterte Instruktionen: Name -> 8-Bit-Nummer nach dem Escape.
#: Gruppenweise vergeben, damit Luecken beim Nachtragen sichtbar bleiben.
EXT_OPCODES: dict[str, int] = {
    # -- 0x00-0x0F: Aufrufe und Stapel -------------------------------------
    # CALLI ist der größte einzelne Abdeckungsgewinn dieser Fassung:
    # Funktionszeiger, Rückrufe, virtuelle Methoden, Verteilertabellen und
    # Abschluesse (closures) brauchen alle genau einen indirekten Aufruf.
    "CALLI": 0x00,     # Ziel vom Stapel
    "PICK": 0x01,      # n vom Stapel -> kopiert das n-te Element (0 = Top)
    "DEPTH": 0x02,     # Stapeltiefe auf den Stapel
    "NIP": 0x03,       # a b -> b
    "TUCK": 0x04,      # a b -> b a b
    # Konstanten mit 16-Bit-Operand (Owner-Freigabe 20.12.2026 19:36 MEZ, „fehlende befehle einbauen“): PUSHI trägt nur
    # 8 Bit; eine 64-Bit-Konstante (Adresse, Hashwert, Gleitkommazahl) brauchte bis zu 29 Befehle, jetzt höchstens 4.
    "PUSHW": 0x05,     # :w -> w (0 bis 65535)
    "APPW": 0x06,      # :w, a -> (a << 16) | w

    # -- 0x10-0x1F: Ganzzahl-Ergänzungen ----------------------------------
    "ABS": 0x10,
    "MIN": 0x11,
    "MAX": 0x12,
    "SAR": 0x13,       # arithmetische Rechtsverschiebung (SHR ist dasselbe,
                       # SAR steht für die Absicht -- Backends mit
                       # logischem SHR brauchen die Unterscheidung)
    "SHRU": 0x14,      # logische Rechtsverschiebung auf 64 Bit
    "ROL": 0x15,       # Rotation links, 64 Bit -- Hashing, Kryptographie
    "ROR": 0x16,
    "DIVU": 0x17,      # vorzeichenlose Division auf 64 Bit
    "MODU": 0x18,
    "LTU": 0x19,       # vorzeichenloser Vergleich -- Adressen, Hashes
    "GTU": 0x1A,
    "CLZ": 0x1B,       # führende Nullen (64 Bit) -- Zweierpotenzen, Bitsaetze
    "POPCNT": 0x1C,    # gesetzte Bits
    "MULHU": 0x1D,     # obere 64 Bit des vorzeichenlosen 128-Bit-Produkts -- Langzahlen, Hashing, Skalieren
    "BSWAP": 0x1E,     # Bytefolge umdrehen -- Dateiformate und Netzformate mit höchstwertigem Byte zuerst

    # -- 0x20-0x2F: Gleitkomma (IEEE-754 double als Bitmuster) -------------
    "ITOF": 0x20,      # Ganzzahl -> Bitmuster
    "FTOI": 0x21,      # Bitmuster -> Ganzzahl (zur Null gerundet)
    "FADD": 0x22,
    "FSUB": 0x23,
    "FMUL": 0x24,
    "FDIV": 0x25,
    "FNEG": 0x26,
    "FLT": 0x27,       # -> 1/0
    "FEQ": 0x28,
    "FSQRT": 0x29,
    "FFLOOR": 0x2A,
    "FABS": 0x2B,
    "FRINT": 0x2C,     # nächste ganze Zahl, bei Gleichstand die gerade (wie rint und Pythons round)

    # -- 0x30-0x3F: Speicher -----------------------------------------------
    # Ein echter Heap: ohne ihn gibt es keine Datenstruktur, deren Größe
    # erst zur Laufzeit feststeht -- also keine Listen, keine Zeichenketten
    # variabler Länge, keine Objekte.
    "ALLOC": 0x30,     # Größe vom Stapel -> Adresse (0 = kein Platz)
    "FREE": 0x31,      # Adresse vom Stapel
    "MEMCPY": 0x32,    # ziel quelle länge
    "MEMSET": 0x33,    # ziel wert länge
    "MEMCMP": 0x34,    # a b länge -> -1/0/1

    # -- 0x40-0x4F: Byte-Zugriff (Zeichenketten, Puffer) -------------------
    # Eine Zelle hält 8 Bytes; LOADB/STOREB adressieren byteweise darin.
    "LOADB": 0x40,     # byte-adresse -> byte
    "STOREB": 0x41,    # wert byte-adresse

    # -- 0x50-0x5F: feste Breiten (Kompatibilitaet mit echten Systemen) ----
    "WRAP32": 0x50,    # auf int32 abschneiden (Zweierkomplement)
    "WRAP64": 0x51,    # auf int64 abschneiden
    "SEXT8": 0x52,     # Vorzeichen aus 8 Bit erweitern
    "SEXT16": 0x53,
    "SEXT32": 0x54,
    "ZEXT32": 0x55,    # untere 32 Bit, mit Nullen aufgefüllt
    "SHRU32": 0x56,    # logische Rechtsverschiebung auf 32 Bit
    "ROL32": 0x57,
    "ROR32": 0x58,
    "DIVU32": 0x59,
    "MODU32": 0x5A,
    "LTU32": 0x5B,
    "GTU32": 0x5C,
    "CLZ32": 0x5D,
    "POPCNT32": 0x5E,

    # -- 0x60-0x6F: Gleitkomma einfacher Genauigkeit -----------------------
    # Kein eigener Rechenweg, sondern Rundung -- so macht es auch WebAssembly.
    "F32DEMOTE": 0x60,   # double -> float-genau (gerundet, als double abgelegt)
    "F32PROMOTE": 0x61,  # float-genau -> double (verlustfrei)

    # -- 0x70-0x7F: Datenparallel ------------------------------------------
    # Owner-Freigabe 12.11.2026, genau diese drei: ein Programm, das auf vielen Threads zugleich läuft (CUDA: ein
    # Programm je Thread), erfaehrt, welcher Thread es ist, liest das gemeinsame Eingabefeld an beliebiger Stelle und
    # kennt die Zahl seiner Eingaben. In der VM gibt es einen Thread: TID ist 0, das gemeinsame Feld ist die
    # Eingabeliste, INCNT ihre Länge. INCNT schließt zugleich den Bedarf 'variable Zahl von Eingaben'.
    "TID": 0x70,       # -> Nummer des Threads (VM und Einzelprogramm: 0)
    "INAT": 0x71,      # index -> Wert des gemeinsamen Felds an dieser Stelle (nur lesen; ausserhalb: Laufzeitfehler)
    "INCNT": 0x72,     # -> Zahl der Eingaben dieses Programms

    # -- 0x80-0x8F: Wirt ---------------------------------------------------
    # Owner-Freigabe 13.12.2026 12:08 MEZ, wörtlich „3 hostcall freigeben“ (Entwurf
    # ADR-1265): eine Fremdfunktion des Wirts aufrufen. Stapel
    # `a1 … an kennung -> r1 … rm`; die Kennung ist eine Konstante (unmittelbar davor ein PUSHI) und steht im
    # Katalog `kaizen.fremd/1` (fremd.py, fremd.kiz), der Signatur, Stapelwirkung, Fähigkeit und Determinismus führt.
    # Unbekannte oder nicht konstante Kennung: der Verifier weist ab, die VM bricht mit Laufzeitfehler ab.
    "HOSTCALL": 0x80,  # a1 … an kennung -> r1 … rm (Wirkung aus dem Katalog)

    # -- 0x90-0x9F: Ausnahmen (Owner-Freigabe 20.12.2026 19:36 MEZ) --------
    "TRY": 0x90,       # :ziel, merkt Ziel, Stapeltiefe und Aufruftiefe
    "ENDTRY": 0x91,    # oberster Handler weg
    "THROW": 0x92,     # code -> Sprung zum obersten Handler, dort liegt der Code oben

    # -- 0xA0-0xAF: Felder aus double im Speicher (Owner-Freigabe 20.12.2026 19:36/19:38 MEZ) ------------------
    # Ein Wert je Zelle als Bitmuster; gerechnet wird streng in aufsteigender Reihenfolge, damit jedes Ziel dieselbe
    # Rundung hat. Die Arbeit zählt auf das Schrittbudget (ein Schritt je 16 Rechnungen). Regeln: `felder.py`.
    "VFADD": 0xA0,     # ziel a b n: ziel[i] = a[i] + b[i]
    "VFMUL": 0xA1,     # ziel a b n: ziel[i] = a[i] * b[i]
    "VFSCALE": 0xA2,   # ziel a f n: ziel[i] = a[i] * f
    "VFSUM": 0xA3,     # a n -> Summe
    "VFDOT": 0xA4,     # a b n -> Skalarprodukt
    "VFMATMUL": 0xA5,  # ziel a b m k n: ziel (m*n) = a (m*k) mal b (k*n), zeilenweise
}

#: Erweiterte Instruktionen mit Operandenfeldern (nach den 8 Escape-Bits).
#: Nur wo der Operand eine Konstante ist: alle anderen erweiterten Befehle
#: nehmen ihre Werte vom Stapel, denn ein Operandenfeld ist im
#: Escape-Pfad teuer (15 Bit Opcode plus Feld).
EXT_OPERAND_FIELDS: dict[str, tuple[int, ...]] = {"PUSHW": (16,), "APPW": (16,), "TRY": (16,)}

EXT_BY_CODE: dict[int, str] = {code: name for name, code in EXT_OPCODES.items()}

#: Wie viele Werte jede erweiterte Instruktion vom Stapel nimmt und
#: zurückgibt. Wird vom Prüfer (ADR-0266) gebraucht und hält die
#: Backends ehrlich -- wer eine Instruktion ergänzt, muss sie hier
#: eintragen, sonst fällt sie beim Test auf.
EXT_STACK_EFFECT: dict[str, tuple[int, int]] = {
    "CALLI": (1, 0), "PICK": (1, 1), "DEPTH": (0, 1), "NIP": (2, 1), "TUCK": (2, 3),
    "ABS": (1, 1), "MIN": (2, 1), "MAX": (2, 1), "SAR": (2, 1), "SHRU": (2, 1),
    "ROL": (2, 1), "ROR": (2, 1), "DIVU": (2, 1), "MODU": (2, 1),
    "LTU": (2, 1), "GTU": (2, 1), "CLZ": (1, 1), "POPCNT": (1, 1),
    "ITOF": (1, 1), "FTOI": (1, 1), "FADD": (2, 1), "FSUB": (2, 1),
    "FMUL": (2, 1), "FDIV": (2, 1), "FNEG": (1, 1), "FLT": (2, 1), "FEQ": (2, 1),
    "FSQRT": (1, 1), "FFLOOR": (1, 1), "FABS": (1, 1),
    "ALLOC": (1, 1), "FREE": (1, 0), "MEMCPY": (3, 0), "MEMSET": (3, 0), "MEMCMP": (3, 1),
    "LOADB": (1, 1), "STOREB": (2, 0),
    "WRAP32": (1, 1), "WRAP64": (1, 1), "SEXT8": (1, 1), "SEXT16": (1, 1),
    "SEXT32": (1, 1), "ZEXT32": (1, 1),
    "SHRU32": (2, 1), "ROL32": (2, 1), "ROR32": (2, 1),
    "DIVU32": (2, 1), "MODU32": (2, 1), "LTU32": (2, 1), "GTU32": (2, 1),
    "CLZ32": (1, 1), "POPCNT32": (1, 1),
    "F32DEMOTE": (1, 1), "F32PROMOTE": (1, 1),
    "TID": (0, 1), "INAT": (1, 1), "INCNT": (0, 1),
    # nur die Kennung; die Argumente und Ergebnisse kommen aus dem Katalog (`fremd.wirkung`, Verifier `_wirkung`)
    "HOSTCALL": (1, 0),
    "PUSHW": (0, 1), "APPW": (1, 1), "MULHU": (2, 1), "BSWAP": (1, 1), "FRINT": (1, 1),
    # am Ziel von TRY liegt der Code oben auf der gemerkten Tiefe (Verifier `check_stack_depth`)
    "TRY": (0, 0), "ENDTRY": (0, 0), "THROW": (1, 0),
    "VFADD": (4, 0), "VFMUL": (4, 0), "VFSCALE": (4, 0), "VFSUM": (2, 1), "VFDOT": (3, 1), "VFMATMUL": (6, 0),
}

MASK64 = (1 << 64) - 1
MASK32 = (1 << 32) - 1


def _check_tables() -> None:
    """Fehler in der Tabelle sollen beim Import auffallen, nicht im Betrieb."""
    if EXT_PREFIX in OPCODES_V5.values():
        raise ValueError("EXT_PREFIX kollidiert mit einem v5-Opcode")
    for code in OPCODES_V5.values():
        if EXT_PREFIX.startswith(code) or code.startswith(EXT_PREFIX):
            raise ValueError(f"EXT_PREFIX {EXT_PREFIX} ist nicht praefixfrei gegen {code}")
    if len(EXT_BY_CODE) != len(EXT_OPCODES):
        doubles = [n for n in EXT_OPCODES if list(EXT_OPCODES.values()).count(EXT_OPCODES[n]) > 1]
        raise ValueError(f"doppelt vergebene Erweiterungsnummern: {sorted(set(doubles))}")
    for name, code in EXT_OPCODES.items():
        if not 0 <= code < (1 << EXT_OPERAND_BITS):
            raise ValueError(f"{name}: Nummer {code} passt nicht in {EXT_OPERAND_BITS} Bit")
    missing = sorted(set(EXT_OPCODES) - set(EXT_STACK_EFFECT))
    if missing:
        raise ValueError(f"Stapelwirkung fehlt fuer: {missing}")
    if not is_prefix_free(OPCODES_V5):
        raise ValueError("die v5-Tabelle ist nicht mehr präfixfrei")


_check_tables()


# --------------------------------------------------------------------------- #
# Gleitkomma als Bitmuster
# --------------------------------------------------------------------------- #
def float_to_bits(value: float) -> int:
    """IEEE-754 double -> vorzeichenloses 64-Bit-Muster."""
    return int.from_bytes(struct.pack("<d", value), "little")


def bits_to_float(bits: int) -> float:
    """Bitmuster -> double. Nimmt auch negative Zellwerte entgegen: die VM
    rechnet vorzeichenbehaftet und unbegrenzt, das Muster sind die unteren
    64 Bit."""
    return struct.unpack("<d", (bits & MASK64).to_bytes(8, "little"))[0]


def to_signed64(value: int) -> int:
    """Zellwert als vorzeichenbehaftete 64-Bit-Zahl."""
    value &= MASK64
    return value - (1 << 64) if value >> 63 else value


def to_unsigned64(value: int) -> int:
    return value & MASK64


def to_signed32(value: int) -> int:
    """Zellwert als vorzeichenbehaftete 32-Bit-Zahl -- was `int32_t` bei
    Überlauf tut."""
    value &= MASK32
    return value - (1 << 32) if value >> 31 else value


def to_unsigned32(value: int) -> int:
    return value & MASK32


def sign_extend(value: int, bits: int) -> int:
    """Die unteren `bits` Bits als vorzeichenbehaftete Zahl deuten."""
    mask = (1 << bits) - 1
    value &= mask
    return value - (1 << bits) if value >> (bits - 1) else value


def demote_to_float32(value: float) -> float:
    """Auf einfache Genauigkeit runden, aber als double weitergeben.

    Das ist keine Sparmassnahme, sondern die Nachbildung dessen, was
    passiert, wenn ein Wert durch ein `float` läuft: die Genauigkeit ist
    weg, die Darstellung bleibt breit."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


# --------------------------------------------------------------------------- #
# Kodierung
# --------------------------------------------------------------------------- #
def encode_ext(name: str) -> str:
    """Erweiterte Instruktion -> Bitkette (Escape + 8 Bit)."""
    if name not in EXT_OPCODES:
        raise KaizenDecodeError(f"unknown extended instruction {name!r}")
    return EXT_PREFIX + format(EXT_OPCODES[name], f"0{EXT_OPERAND_BITS}b")


def is_extended(name: str) -> bool:
    return name in EXT_OPCODES


def all_instructions() -> dict[str, str]:
    """Die vollstaendige v6-Tabelle: v5-Codes plus Escape-Codes.

    Nicht präfixfrei im Sinne von `is_prefix_free` prüfbar, weil die
    erweiterten Codes alle mit demselben Escape beginnen -- das ist gerade
    der Zweck. Die Präfixfreiheit gilt auf der **ersten** Stufe (v5 plus
    Escape), und dort wird sie beim Import geprüft.
    """
    out = dict(OPCODES_V5)
    for name in EXT_OPCODES:
        out[name] = encode_ext(name)
    return out


def instruction_count() -> dict[str, int]:
    return {
        "base": len(OPCODES_V5),
        "extended": len(EXT_OPCODES),
        "total": len(OPCODES_V5) + len(EXT_OPCODES),
        "extension_slots_free": (1 << EXT_OPERAND_BITS) - len(EXT_OPCODES),
        "short_codes_free": 2,
    }


def operand_fields(name: str) -> tuple[int, ...]:
    """Operandenbreiten einer Instruktion, gleich welcher Stufe."""
    if name in EXT_OPCODES:
        return EXT_OPERAND_FIELDS.get(name, ())
    return OPERAND_FIELDS_V5.get(name, ())


def stack_effect(name: str) -> tuple[int, int] | None:
    """(genommen, zurückgegeben) -- None, wenn unbekannt."""
    return EXT_STACK_EFFECT.get(name)


__all__ = ["EXT_BY_CODE", "EXT_OPCODES", "EXT_OPERAND_BITS", "EXT_OPERAND_FIELDS",
           "EXT_PREFIX", "EXT_STACK_EFFECT", "ISA_VERSION_V6", "MASK32", "MASK64",
           "all_instructions", "bits_to_float", "demote_to_float32", "encode_ext",
           "float_to_bits", "instruction_count", "is_extended", "operand_fields",
           "sign_extend", "stack_effect", "to_signed32", "to_signed64",
           "to_unsigned32", "to_unsigned64"]
