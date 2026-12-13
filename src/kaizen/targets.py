# SPDX-License-Identifier: Apache-2.0
"""KAIZEN-Backends: aus **einem** ISA-Teil viele Zielstrukturen.

Owner 2026-09-20, endgültige Festlegung: „Es soll kein .kis geben es
gibt nur .kiz was in jedes Target kompiliert werden kann.“

Damit ist das Modell so einfach wie möglich: **eine** Quelle, beliebig
viele Backends. VCA ist eines davon, kein Sonderfall mit eigenem
Dateiformat. Ein zweites Format hätte bedeutet, dass ein Ziel anders
behandelt wird als die übrigen -- und dass jedes Werkzeug beide Formen
kennen muss.

Jedes Backend erzeugt aus dem **Bitcode** eine Zielstruktur -- der Bitcode
ist die kanonische Form; ein Backend mit eigenem Eingabeformat wäre ein
zweiter Compiler mit eigenen Abweichungen.

Der gemeinsame Bauplan ist derselbe wie beim Python-Target: eine
Zustandsmaschine mit `pc`-Verteiler, Stapel, Speicher und Aufrufkeller.
Was sich je Ziel unterscheidet, ist nur die Schreibweise.

Wertebereich -- **der einzige Punkt, an dem die Ziele auseinandergehen**
-------------------------------------------------------------------------
Die VM rechnet mit Pythons unbegrenzten Ganzzahlen. C und Arduino rechnen
mit `int64_t`, JavaScript mit `BigInt`:

===========  ==========================  ==================================
Ziel         Zahlen                      Abweichung von der VM
===========  ==========================  ==================================
``vm``       unbegrenzt                  --
``python``   unbegrenzt                  keine
``javascript`` BigInt, unbegrenzt        keine
``html``     BigInt, unbegrenzt          keine
``c``        ``int64_t``                 ab |x| >= 2^63 (Überlauf)
``arduino``  ``int64_t``                 ab |x| >= 2^63; kein ``IN`` ohne Serial
===========  ==========================  ==================================

Das wird hier benannt statt verschwiegen: ein Backend, das bei großen
Zahlen still etwas anderes rechnet als die VM, ist schlimmer als eines,
das es zugibt. `target_notes()` gibt die Tabelle maschinenlesbar aus.

Nicht abgebildet
----------------
Registerbefehle (``RALLOC`` und Verwandte) bildet **kein** Nicht-VM-Ziel
ab -- wie schon beim Python-Target. Sie werden abgelehnt statt still
übersprungen.
"""
from __future__ import annotations

from typing import Any

from .bitcode import REGISTERBEFEHLE, REGISTERBITS, as_isa, unpack_bitcode
from .isa import KaizenDecodeError
from .rahmen import (compile_bitcode_to_dialog, compile_bitcode_to_dialog_c, compile_bitcode_to_dialog_python,
                     compile_bitcode_to_konsole, compile_bitcode_to_konsole_c, compile_bitcode_to_leinwand,
                     compile_bitcode_to_python_skript, compile_bitcode_to_seite, compile_bitcode_to_seite_js,
                     compile_bitcode_to_spiel, compile_bitcode_to_webseite)

#: Speichergrößen des Arduino-Ziels (Befund 12.11.2026: mit den 65536 Zellen der VM -- 512 KiB -- lässt sich der Sketch für
#: ein GIGA R1 nicht binden). Vorgabe ohne Heap, Vorgabe mit Heap (der Heap liegt bis Zelle 32767), Stapelwerte = Aufrufe =
#: Ausgaben. Beide Größen sind am Übersetzer wählbar (`zellen`, `stapel`).
ARDUINO_ZELLEN = 4096
ARDUINO_ZELLEN_MIT_HEAP = 32768
ARDUINO_STAPEL = 256

#: HOSTCALL (Owner 13.12.2026 12:08 MEZ): transzendente Fremdfunktionen rechnen mit der Bibliothek des Ziels
HOSTCALL_ABWEICHUNG = "HOSTCALL: Mathebibliothek des Ziels, bis 1 ULP neben der VM (Katalog kaizen.fremd/1)"

#: Ziele dieses Moduls. `vm` und `python` leben weiterhin in `bitcode.py`.
TARGET_NOTES: dict[str, dict[str, Any]] = {
    "c": {"language": "C99", "numbers": "int64_t",
          "deviation": "Überlauf ab |x| >= 2^63; " + HOSTCALL_ABWEICHUNG,
          "suffix": ".c", "builds": ["Windows-Binary", "Linux-Executable"]},
    "javascript": {"language": "ECMAScript (ES2020+)", "numbers": "BigInt",
                   "deviation": HOSTCALL_ABWEICHUNG, "suffix": ".js", "builds": []},
    "html": {"language": "HTML + ECMAScript", "numbers": "BigInt",
             "deviation": None, "suffix": ".html", "builds": []},
    # ADR-0424: Rahmen für Beispiele -- dasselbe JavaScript (BigInt), nur was aus den Ausgaben wird
    "webseite": {"language": "HTML + ECMAScript", "numbers": "BigInt", "deviation": None, "suffix": ".html",
                 "builds": [], "rahmen": "Ausgaben sind die Zeichen einer Seite (Sandbox ohne Skripte)"},
    # C794: Seitenstruktur als KIZ-Ausgabe (kaizen.seitenstruktur)
    "seite": {"language": "HTML", "numbers": "BigInt", "deviation": None, "suffix": ".html", "builds": [],
              "rahmen": "Seitenstruktur: das Programm gibt einen Strukturstrom aus, der Konverter macht statisches HTML"},
    "seite_js": {"language": "HTML + ECMAScript", "numbers": "BigInt", "deviation": None, "suffix": ".html", "builds": [],
                 "rahmen": "Seitenstruktur im Browser: das Programm baut die Seite, Knöpfe rufen es mit ihrer Aktion auf"},
    "spiel": {"language": "HTML + ECMAScript", "numbers": "BigInt", "deviation": None, "suffix": ".html",
              "builds": [], "rahmen": "Rasterspiel: das Programm rechnet je Takt, der Rahmen zeichnet und liest Tasten"},
    # ADR-0425: Konsolenrahmen -- im Browser (BigInt) und als C mit Eingabeschleife (native EXE)
    "konsole": {"language": "HTML + ECMAScript", "numbers": "BigInt", "deviation": None, "suffix": ".html",
                "builds": [], "rahmen": "Konsole: Text je Runde, die eingetippte Zahl geht in die nächste"},
    "konsole_c": {"language": "C99", "numbers": "int64_t",
                  "deviation": "Überlauf ab |x| >= 2^63", "suffix": ".c",
                  "builds": ["Windows-Binary", "Linux-Executable"],
                  "rahmen": "Konsole als native EXE: liest je Runde eine Zeile von der Tastatur"},
    "python_skript": {"language": "Python 3", "numbers": "int (unbegrenzt)", "deviation": None, "suffix": ".py",
                      "builds": [], "rahmen": "Skript: Eingaben von der Kommandozeile, Text oder Zahlen als Ausgabe"},
    # ADR-0443: Leinwand (Zeichenbefehle, Maus und Tasten) und Dialog (Textzeilen) -- der Dialog als
    # dasselbe Programm im Browser, als native EXE und als Python-Skript
    "leinwand": {"language": "HTML + ECMAScript", "numbers": "BigInt", "deviation": None, "suffix": ".html",
                 "builds": [], "rahmen": "Leinwand: je Bild Zeichenbefehle (Flächen, Kreise, Ringe, Linien, Sektoren, Text), Maus und Tasten als Eingabe"},
    "dialog": {"language": "HTML + ECMAScript", "numbers": "BigInt", "deviation": None, "suffix": ".html",
               "builds": [], "rahmen": "Dialog: Text je Runde, die eingegebene Zeile geht als Zeichen in die nächste"},
    "dialog_c": {"language": "C99", "numbers": "int64_t",
                 "deviation": "Überlauf ab |x| >= 2^63", "suffix": ".c",
                 "builds": ["Windows-Binary", "Linux-Executable"],
                 "rahmen": "Dialog als native EXE: liest je Runde eine Zeile (UTF-8) von der Tastatur"},
    "dialog_python": {"language": "Python 3", "numbers": "int (unbegrenzt)", "deviation": None, "suffix": ".py",
                      "builds": [], "rahmen": "Dialog als Python-Skript im Terminal"},
    "arduino": {"language": "Arduino C++", "numbers": "int64_t",
                "deviation": "Überlauf ab |x| >= 2^63; `IN` liest von Serial und "
                             "blockiert, bis eine Zahl anliegt; Speicher für Mikrocontroller: "
                             f"{ARDUINO_ZELLEN} Zellen (mit Heap {ARDUINO_ZELLEN_MIT_HEAP}), {ARDUINO_STAPEL} Stapelwerte, "
                             "Aufrufe und Ausgaben (wählbar) statt 65536 und 4096; HOSTCALL: libm des Boards, ohne "
                             "Toleranzzusage (AVR: double hat 32 Bit)",
                "suffix": ".ino", "builds": ["Arduino-Sketch"]},
}


def target_notes() -> dict[str, dict[str, Any]]:
    """Was jedes Ziel kann und wo es von der VM abweicht."""
    return {name: dict(note) for name, note in TARGET_NOTES.items()}


def _parsed(bitcode: bytes, target: str) -> list[tuple[str, tuple[int, ...]]]:
    # ADR-0268: `validate_program_v6` statt `_v5`, sonst fällt jede
    # erweiterte Instruktion als "unbekannt" durch.
    from .codec_v6 import validate_program_v6
    from .fremd import mit_kennungen

    program = unpack_bitcode(as_isa(bitcode))
    # HOSTCALL (Owner 13.12.2026 12:08 MEZ): die konstante Kennung als Operand, Skriptziele lehnen ab (kaizen.fremd/1)
    parsed = mit_kennungen(validate_program_v6(program), target)
    if target in ZIELE_MIT_REGISTERN:
        return parsed
    unsupported = sorted({name for name, _ in parsed if name in REGISTERBEFEHLE})
    if unsupported:
        raise KaizenDecodeError(f"{target} target does not support register instructions: {unsupported}")
    return parsed


#: Ziele, deren Erzeuger die Registerbefehle selbst abbilden (C99 und JavaScript, damit auch alle Rahmen darauf);
#: die Skriptziele bash, powershell und bat lehnen sie weiter ab
ZIELE_MIT_REGISTERN = frozenset({"c", "javascript"})


def _c_register(name: str, operands: tuple[int, ...], nxt: str) -> list[str]:
    """Registerbefehle in C: Platz -> Breite (`kz_rw`, 0 = frei) und Wert (`kz_rv`), wie der Register-Pool der VM."""
    platz = operands[0]
    frei = f'if (!kz_rw[{platz}]) {{ s->error = "{name} on unallocated slot"; break; }}'
    if name == "RALLOC":
        return [f'if (kz_rw[{platz}]) {{ s->error = "slot is already allocated -- RFREE it first"; break; }}',
                f"kz_rw[{platz}] = {REGISTERBITS[operands[1]]}; kz_rv[{platz}] = 0;", nxt]
    if name == "RFREE":
        return [frei, f"kz_rw[{platz}] = 0;", nxt]
    bits = REGISTERBITS[operands[1]]
    maske = f"{(1 << bits) - 1}LL"
    sicht = f'if ({bits} > kz_rw[{platz}]) {{ s->error = "register pool: view width exceeds allocated register width"; break; }}'
    if name == "RLOAD":
        return [frei, sicht, f"kz_push(s, kz_rv[{platz}] & {maske});", nxt]
    return [frei, "a = kz_pop(s);", sicht,
            f'if (a < 0 || a > {maske}) {{ s->error = "register pool: value does not fit in the view"; break; }}',
            f"kz_rv[{platz}] = (kz_rv[{platz}] & ~{maske} & (((int64_t)1 << kz_rw[{platz}]) - 1)) | a;", nxt]


def _js_register(name: str, operands: tuple[int, ...], nxt: str) -> list[str]:
    """Registerbefehle in JavaScript: zwei Maps (Breite, Wert), wie der Register-Pool der VM."""
    platz = operands[0]
    frei = f"if (!regw.has({platz})) throw new Error('{name} on unallocated slot {platz}');"
    if name == "RALLOC":
        return [f"if (regw.has({platz})) throw new Error('slot {platz} is already allocated -- RFREE it first');",
                f"regw.set({platz}, {REGISTERBITS[operands[1]]}); regv.set({platz}, 0n);", nxt]
    if name == "RFREE":
        return [frei, f"regw.delete({platz}); regv.delete({platz});", nxt]
    bits = REGISTERBITS[operands[1]]
    maske = f"{(1 << bits) - 1}n"
    sicht = f"if ({bits} > regw.get({platz})) throw new Error('register pool: view width exceeds allocated register width');"
    if name == "RLOAD":
        return [frei, sicht, f"stack.push(regv.get({platz}) & {maske});", nxt]
    return [frei, "a = stack.pop();", sicht,
            f"if (a < 0n || a > {maske}) throw new Error('register pool: value does not fit in the view');",
            f"regv.set({platz}, (regv.get({platz}) & ~{maske} & ((1n << BigInt(regw.get({platz}))) - 1n)) | a);", nxt]


# --------------------------------------------------------------------------- #
# C99 -- der gemeinsame Nenner für Windows, Linux und (als C++) Arduino
# --------------------------------------------------------------------------- #
_C_PROLOGUE = """/* Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern --
 * Änderungen gehören in die KAIZEN-Quelle, nicht hierher.
 *
 * Semantik wie die KAIZEN-VM, mit EINER benannten Abweichung: hier wird
 * mit int64_t gerechnet, die VM rechnet unbegrenzt. Ab |x| >= 2^63
 * laufen die beiden auseinander.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

#define KZ_STACK 4096
#define KZ_CALLS 4096
#define KZ_MEM   65536
#define KZ_HEAP_BASE 16384
#define KZ_HEAP_TOP  32768
#define KZ_HEAP_BLOCKS 256

typedef struct {
    int64_t stack[KZ_STACK];
    int     sp;
    int     calls[KZ_CALLS];
    int     cp;
    int64_t mem[KZ_MEM];
    int64_t out[KZ_STACK];
    int     outc;
    const int64_t *inputs;
    int     inputc;
    int     ip;
    long    steps;
    long    max_steps;
    const char *error;
    /* derselbe schlichte Belegungsplan wie in der VM --
     * Blöcke werden wiederverwendet, aber nicht verschmolzen. Ein
     * KAIZEN-Programm ist eine Berechnung, kein Dauerläufer. */
    int64_t heap_next;
    int64_t heap_addr[KZ_HEAP_BLOCKS];
    int64_t heap_size[KZ_HEAP_BLOCKS];
    int     heap_used[KZ_HEAP_BLOCKS];   /* 1 = belegt, 0 = frei */
    int     heap_count;
} kz_state;

/* Ein double liegt als IEEE-754-Bitmuster in einer Zelle.
 * `memcpy` statt Zeiger-Umdeutung: Letzteres verletzt die
 * Alias-Regeln und darf vom Übersetzer wegoptimiert werden. */
static int64_t kz_f2b(double v) { int64_t b; memcpy(&b, &v, 8); return b; }
static double  kz_b2f(int64_t b) { double v; memcpy(&v, &b, 8); return v; }

static int64_t kz_sext(int64_t v, int bits) {
    int64_t m = (bits >= 64) ? -1 : ((int64_t)1 << bits) - 1;
    v &= m;
    return (v >> (bits - 1)) & 1 ? v - ((int64_t)1 << bits) : v;
}

static int64_t kz_alloc(kz_state *s, int64_t size) {
    int i;
    if (size <= 0) return 0;
    for (i = 0; i < s->heap_count; i++)
        if (!s->heap_used[i] && s->heap_size[i] >= size) { s->heap_used[i] = 1; return s->heap_addr[i]; }
    if (s->heap_next == 0) s->heap_next = KZ_HEAP_BASE;
    if (s->heap_next + size > KZ_HEAP_TOP || s->heap_count >= KZ_HEAP_BLOCKS) return 0;
    s->heap_addr[s->heap_count] = s->heap_next;
    s->heap_size[s->heap_count] = size;
    s->heap_used[s->heap_count] = 1;
    s->heap_count++;
    s->heap_next += size;
    return s->heap_addr[s->heap_count - 1];
}

static void kz_free(kz_state *s, int64_t addr) {
    int i;
    for (i = 0; i < s->heap_count; i++)
        if (s->heap_addr[i] == addr) { s->heap_used[i] = 0; return; }
}

static int64_t kz_tdiv(int64_t a, int64_t b) {
    /* C436 (07.10.): `-a` auf INT64_MIN ist Überlauf (undefiniert, in der
       Praxis wieder INT64_MIN -- also noch negativ, keine Betragsbildung). Die
       Beträge deshalb in uint64_t bilden, wo Überlauf wohldefiniert umläuft
       (ADR-0303), und die Vorzeichenkorrektur ebenso unsigned -- der
       Rückumlauf nach int64_t liefert INT64_MIN für den einen Fall, in dem
       der Betrag (2^63) selbst nicht mehr positiv passt (INT64_MIN/-1). */
    uint64_t ua = (a < 0) ? (uint64_t)0 - (uint64_t)a : (uint64_t)a;
    uint64_t ub = (b < 0) ? (uint64_t)0 - (uint64_t)b : (uint64_t)b;
    uint64_t uq = ua / ub;
    if ((a < 0) != (b < 0)) uq = (uint64_t)0 - uq;
    return (int64_t)uq;
}

static int64_t kz_tmod(int64_t a, int64_t b) {
    /* P4 (10.10., QA zu C436): `a - b * kz_tdiv(a, b)` ist bei INT64_MIN MOD -1
       selbst wieder signed Überlauf (b * q = -1 * INT64_MIN, formal UB), obwohl das
       Ergebnis (0) nie überläuft. Dieselbe unsigned-Rechnung wie `kz_tdiv`, ohne den
       Umweg über die Multiplikation. */
    uint64_t ua = (a < 0) ? (uint64_t)0 - (uint64_t)a : (uint64_t)a;
    uint64_t ub = (b < 0) ? (uint64_t)0 - (uint64_t)b : (uint64_t)b;
    uint64_t ur = ua % ub;
    if (a < 0) ur = (uint64_t)0 - ur;
    return (int64_t)ur;
}
"""

_C_HELPERS = """
static void kz_push(kz_state *s, int64_t v) {
    if (s->sp >= KZ_STACK) { s->error = "stack overflow"; return; }
    s->stack[s->sp++] = v;
}

static int64_t kz_pop(kz_state *s) {
    if (s->sp <= 0) { s->error = "stack underflow"; return 0; }
    return s->stack[--s->sp];
}
"""


#: die datenparallelen Befehle im C-Kern -- als Konstanten, weil das CUDA-Ziel genau diese Zeilen ersetzt
C_TID = "kz_push(s, 0); /* TID: ein Programm, ein Thread */"
C_INAT_GRENZE = 'if (addr < 0 || addr >= (int64_t)s->inputc) { s->error = "INAT outside the field"; break; }'
C_INAT_LESEN = "kz_push(s, s->inputs[addr]);"

#: arithmetisch rechts schieben ohne implementierungsabhängiges `>>` auf negativen Zahlen
_C_SAR = ("kz_push(s, ((uint64_t)b >= 64) ? (a < 0 ? -1 : 0) "
          ": (a < 0 ? ~(int64_t)(~(uint64_t)a >> b) : (int64_t)((uint64_t)a >> b)));")


def _c_body(name: str, operands: tuple[int, ...], index: int) -> list[str]:
    """Ein Instruktionsrumpf in C. `pc` wird gesetzt, nicht gesprungen --
    derselbe Verteiler wie im Python-Target, damit beide Ziele Zeile für
    Zeile vergleichbar bleiben."""
    nxt = f"pc = {index + 1};"
    two = "b = kz_pop(s); a = kz_pop(s);"
    if name == "HOSTCALL":
        from .fremd import c_zeilen

        return c_zeilen(operands[0], index)
    simple: dict[str, list[str]] = {
        # ADR-0303 Stufe 1, Teil 2: Umlauf in uint64_t gerechnet -- Überlauf auf int64_t ist in C undefiniert,
        # die normative Semantik (`semantik.py`) legt ihn als Umlauf fest
        "ADD": [two, "kz_push(s, (int64_t)((uint64_t)a + (uint64_t)b));"],
        "SUB": [two, "kz_push(s, (int64_t)((uint64_t)a - (uint64_t)b));"],
        "MUL": [two, "kz_push(s, (int64_t)((uint64_t)a * (uint64_t)b));"],
        "DIV": [two, 'if (b == 0) { s->error = "DIV by zero"; break; }', "kz_push(s, kz_tdiv(a, b));"],
        "MOD": [two, 'if (b == 0) { s->error = "MOD by zero"; break; }',
                "kz_push(s, kz_tmod(a, b));"],
        "NEG": ["kz_push(s, (int64_t)((uint64_t)0 - (uint64_t)kz_pop(s)));"],
        "AND": [two, "kz_push(s, a & b);"], "OR": [two, "kz_push(s, a | b);"],
        "XOR": [two, "kz_push(s, a ^ b);"],
        "NOT": ["kz_push(s, ~kz_pop(s));"],
        # Schiebeweite vorzeichenlos gelesen; ab 64 ist das Ergebnis festgelegt (0 bzw. 0/-1), in C wäre es undefiniert
        "SHL": [two, "kz_push(s, ((uint64_t)b >= 64) ? 0 : (int64_t)((uint64_t)a << b));"],
        "SHR": [two, _C_SAR],
        "EQ": [two, "kz_push(s, a == b ? 1 : 0);"], "NE": [two, "kz_push(s, a != b ? 1 : 0);"],
        "LT": [two, "kz_push(s, a < b ? 1 : 0);"], "LE": [two, "kz_push(s, a <= b ? 1 : 0);"],
        "GT": [two, "kz_push(s, a > b ? 1 : 0);"], "GE": [two, "kz_push(s, a >= b ? 1 : 0);"],
        "DUP": ['if (s->sp < 1) { s->error = "stack underflow"; break; }',
                "kz_push(s, s->stack[s->sp - 1]);"],
        "POP": ["kz_pop(s);"],
        "SWAP": [two, "kz_push(s, b); kz_push(s, a);"],
        "OVER": ['if (s->sp < 2) { s->error = "stack underflow"; break; }',
                 "kz_push(s, s->stack[s->sp - 2]);"],
        "ROT": ['if (s->sp < 3) { s->error = "stack underflow"; break; }',
                "a = s->stack[s->sp - 3]; b = s->stack[s->sp - 2]; c = s->stack[s->sp - 1];",
                "s->stack[s->sp - 3] = b; s->stack[s->sp - 2] = c; s->stack[s->sp - 1] = a;"],
        "NOP": [],
        # ADR-0443: vorher ohne Grenzprüfung -- mehr als KZ_STACK Ausgaben schrieben über den Puffer hinaus
        "OUT": ['if (s->outc >= KZ_STACK) { s->error = "OUT: output buffer full"; break; }',
                "s->out[s->outc++] = kz_pop(s);"],
        "IN": ['if (s->ip >= s->inputc) { s->error = "IN: no more input values"; break; }',
               "kz_push(s, s->inputs[s->ip++]);"],
        "LOADI": ["addr = kz_pop(s);",
                  'if (addr < 0 || addr >= KZ_MEM) { s->error = "address outside memory"; break; }',
                  "kz_push(s, s->mem[addr]);"],
        "STOREI": ["addr = kz_pop(s);",
                   'if (addr < 0 || addr >= KZ_MEM) { s->error = "address outside memory"; break; }',
                   "s->mem[addr] = kz_pop(s);"],
        "RET": ['if (s->cp <= 0) { s->error = "RET without CALL"; break; }', "pc = s->calls[--s->cp];"],
        "HALT": ["goto done;"],
    }
    if name in simple:
        body = list(simple[name])
        if name not in ("RET", "HALT"):
            body.append(nxt)
        return body
    extended = _c_extended(name, index)
    if extended is not None:
        return extended
    if name == "PUSHI":
        return [f"kz_push(s, {operands[0]}LL);", nxt]
    if name == "LOAD":
        return [f"kz_push(s, s->mem[{operands[0]}]);", nxt]
    if name == "STORE":
        return [f"s->mem[{operands[0]}] = kz_pop(s);", nxt]
    if name == "JMP":
        return [f"pc = {operands[0]};"]
    if name == "JZ":
        return [f"pc = (kz_pop(s) == 0) ? {operands[0]} : {index + 1};"]
    if name == "JNZ":
        return [f"pc = (kz_pop(s) != 0) ? {operands[0]} : {index + 1};"]
    if name == "CALL":
        return ['if (s->cp >= KZ_CALLS) { s->error = "call depth exceeded"; break; }',
                f"s->calls[s->cp++] = {index + 1}; pc = {operands[0]};"]
    if name in REGISTERBEFEHLE:
        return _c_register(name, operands, nxt)
    raise KaizenDecodeError(f"c target does not know instruction {name!r}")


def _c_extended(name: str, index: int) -> list[str] | None:
    """Die v6-Instruktionen in C.

    Getrennt von `_c_body`, damit sichtbar bleibt, was zur Grund-ISA
    gehört und was zur Erweiterung -- und damit die Grundfassung lesbar
    bleibt.
    """
    nxt = f"pc = {index + 1};"
    two = "b = kz_pop(s); a = kz_pop(s);"
    utwo = "ub = (uint64_t)kz_pop(s); ua = (uint64_t)kz_pop(s);"
    u32two = "ub = (uint32_t)kz_pop(s); ua = (uint32_t)kz_pop(s);"
    ftwo = "fb = kz_b2f(kz_pop(s)); fa = kz_b2f(kz_pop(s));"
    fone = "fa = kz_b2f(kz_pop(s));"
    table: dict[str, list[str]] = {
        "PICK": ["n = kz_pop(s);",
                 'if (n < 0 || n >= s->sp) { s->error = "PICK outside the stack"; break; }',
                 "kz_push(s, s->stack[s->sp - 1 - n]);"],
        "DEPTH": ["kz_push(s, (int64_t)s->sp);"],
        "NIP": [two, "kz_push(s, b);"],
        "TUCK": [two, "kz_push(s, b); kz_push(s, a); kz_push(s, b);"],
        "ABS": ["a = kz_pop(s); kz_push(s, a < 0 ? (int64_t)((uint64_t)0 - (uint64_t)a) : a);"],
        "MIN": [two, "kz_push(s, a < b ? a : b);"],
        "MAX": [two, "kz_push(s, a > b ? a : b);"],
        "SAR": [two, _C_SAR],
        "SHRU": [two, "kz_push(s, ((uint64_t)b >= 64) ? 0 : (int64_t)((uint64_t)a >> b));"],
        "ROL": [two, "n = b & 63; ua = (uint64_t)a;",
                "kz_push(s, (int64_t)(n ? ((ua << n) | (ua >> (64 - n))) : ua));"],
        "ROR": [two, "n = (64 - (b & 63)) & 63; ua = (uint64_t)a;",
                "kz_push(s, (int64_t)(n ? ((ua << n) | (ua >> (64 - n))) : ua));"],
        "DIVU": [utwo, 'if (ub == 0) { s->error = "DIVU by zero"; break; }',
                 "kz_push(s, (int64_t)(ua / ub));"],
        "MODU": [utwo, 'if (ub == 0) { s->error = "MODU by zero"; break; }',
                 "kz_push(s, (int64_t)(ua % ub));"],
        "LTU": [utwo, "kz_push(s, ua < ub ? 1 : 0);"],
        "GTU": [utwo, "kz_push(s, ua > ub ? 1 : 0);"],
        "CLZ": ["ua = (uint64_t)kz_pop(s); n = 0;",
                "if (ua == 0) { n = 64; } else { while (!(ua >> 63)) { ua <<= 1; n++; } }",
                "kz_push(s, n);"],
        "POPCNT": ["ua = (uint64_t)kz_pop(s); n = 0;",
                   "while (ua) { n += (int64_t)(ua & 1); ua >>= 1; }", "kz_push(s, n);"],
        "ITOF": ["kz_push(s, kz_f2b((double)kz_pop(s)));"],
        "FTOI": [fone,
                 'if (fa != fa || fa > 9.2e18 || fa < -9.2e18) { s->error = "FTOI on NaN or infinity"; break; }',
                 "kz_push(s, (int64_t)fa);"],
        "FADD": [ftwo, "kz_push(s, kz_f2b(fa + fb));"],
        "FSUB": [ftwo, "kz_push(s, kz_f2b(fa - fb));"],
        "FMUL": [ftwo, "kz_push(s, kz_f2b(fa * fb));"],
        "FDIV": [ftwo, 'if (fb == 0.0) { s->error = "FDIV by zero"; break; }',
                 "kz_push(s, kz_f2b(fa / fb));"],
        "FNEG": [fone, "kz_push(s, kz_f2b(-fa));"],
        "FLT": [ftwo, "kz_push(s, fa < fb ? 1 : 0);"],
        "FEQ": [ftwo, "kz_push(s, fa == fb ? 1 : 0);"],
        "FSQRT": [fone, 'if (fa < 0.0) { s->error = "FSQRT of a negative number"; break; }',
                  "kz_push(s, kz_f2b(sqrt(fa)));"],
        "FFLOOR": [fone, "kz_push(s, kz_f2b(floor(fa)));"],
        "FABS": [fone, "kz_push(s, kz_f2b(fa < 0.0 ? -fa : fa));"],
        "F32DEMOTE": [fone, "kz_push(s, kz_f2b((double)(float)fa));"],
        "F32PROMOTE": [fone, "kz_push(s, kz_f2b(fa));"],
        "ALLOC": ["kz_push(s, kz_alloc(s, kz_pop(s)));"],
        "FREE": ["kz_free(s, kz_pop(s));"],
        "MEMCPY": ["ln = kz_pop(s); src = kz_pop(s); dst = kz_pop(s);",
                   'if (ln < 0) { s->error = "MEMCPY with a negative length"; break; }',
                   "for (i = 0; i < ln; i++) {",
                   "    if (dst + i < 0 || dst + i >= KZ_MEM || src + i < 0 || src + i >= KZ_MEM) {",
                   '        s->error = "address outside memory"; break; }',
                   "    s->mem[dst + i] = s->mem[src + i];",
                   "}"],
        "MEMSET": ["ln = kz_pop(s); c = kz_pop(s); dst = kz_pop(s);",
                   'if (ln < 0) { s->error = "MEMSET with a negative length"; break; }',
                   "for (i = 0; i < ln; i++) {",
                   '    if (dst + i < 0 || dst + i >= KZ_MEM) { s->error = "address outside memory"; break; }',
                   "    s->mem[dst + i] = c;",
                   "}"],
        "MEMCMP": ["ln = kz_pop(s); b = kz_pop(s); a = kz_pop(s); c = 0;",
                   "for (i = 0; i < ln; i++) {",
                   "    if (a + i < 0 || a + i >= KZ_MEM || b + i < 0 || b + i >= KZ_MEM) {",
                   '        s->error = "address outside memory"; break; }',
                   "    if (s->mem[a + i] != s->mem[b + i]) {",
                   "        c = s->mem[a + i] < s->mem[b + i] ? -1 : 1; break; }",
                   "}",
                   "kz_push(s, c);"],
        "LOADB": ["addr = kz_pop(s);",
                  'if (addr / 8 < 0 || addr / 8 >= KZ_MEM) { s->error = "address outside memory"; break; }',
                  "kz_push(s, (int64_t)(((uint64_t)s->mem[addr / 8] >> ((addr % 8) * 8)) & 0xFF));"],
        "STOREB": ["addr = kz_pop(s); c = kz_pop(s);",
                   'if (addr / 8 < 0 || addr / 8 >= KZ_MEM) { s->error = "address outside memory"; break; }',
                   "n = (addr % 8) * 8;",
                   "ua = (uint64_t)s->mem[addr / 8];",
                   "s->mem[addr / 8] = (int64_t)((ua & ~((uint64_t)0xFF << n)) "
                   "| (((uint64_t)c & 0xFF) << n));"],
        "WRAP32": ["kz_push(s, (int64_t)(int32_t)kz_pop(s));"],
        "WRAP64": ["kz_push(s, kz_pop(s));"],
        "SEXT8": ["kz_push(s, kz_sext(kz_pop(s), 8));"],
        "SEXT16": ["kz_push(s, kz_sext(kz_pop(s), 16));"],
        "SEXT32": ["kz_push(s, kz_sext(kz_pop(s), 32));"],
        "ZEXT32": ["kz_push(s, (int64_t)(uint32_t)kz_pop(s));"],
        # 32-Bit-Ergebnisse sind vorzeichenbehaftet (`to_signed32` der Semantik), nicht mit Nullen aufgefüllt
        "SHRU32": [two, "kz_push(s, ((uint64_t)b >= 32) ? 0 : (int64_t)(int32_t)((uint32_t)a >> b));"],
        "ROL32": [two, "n = b & 31; ua = (uint32_t)a;",
                  "kz_push(s, (int64_t)(int32_t)(uint32_t)(n ? ((ua << n) | (ua >> (32 - n))) : ua));"],
        "ROR32": [two, "n = (32 - (b & 31)) & 31; ua = (uint32_t)a;",
                  "kz_push(s, (int64_t)(int32_t)(uint32_t)(n ? ((ua << n) | (ua >> (32 - n))) : ua));"],
        "DIVU32": [u32two, 'if (ub == 0) { s->error = "DIVU32 by zero"; break; }',
                   "kz_push(s, (int64_t)(int32_t)(uint32_t)(ua / ub));"],
        "MODU32": [u32two, 'if (ub == 0) { s->error = "MODU32 by zero"; break; }',
                   "kz_push(s, (int64_t)(int32_t)(uint32_t)(ua % ub));"],
        "LTU32": [u32two, "kz_push(s, ua < ub ? 1 : 0);"],
        "GTU32": [u32two, "kz_push(s, ua > ub ? 1 : 0);"],
        "CLZ32": ["ua = (uint32_t)kz_pop(s); n = 0;",
                  "if (ua == 0) { n = 32; } else { while (!(ua & 0x80000000u)) { ua <<= 1; n++; } }",
                  "kz_push(s, n);"],
        "POPCNT32": ["ua = (uint32_t)kz_pop(s); n = 0;",
                     "while (ua) { n += (int64_t)(ua & 1); ua >>= 1; }", "kz_push(s, n);"],
        # -- Datenparallel: ein Programm, ein Thread; das gemeinsame Feld ist die Eingabeliste. Das CUDA-Ziel ersetzt
        # genau diese Zeilen (Thread-Nummer, ganzes Eingabefeld); im Arduino-Ziel gibt es keine Eingabeliste (INCNT 0).
        "TID": [C_TID],
        "INCNT": ["kz_push(s, (int64_t)s->inputc);"],
        "INAT": ["addr = kz_pop(s);", C_INAT_GRENZE, C_INAT_LESEN],
    }
    if name == "CALLI":
        return ["addr = kz_pop(s);",
                'if (s->cp >= KZ_CALLS) { s->error = "call depth exceeded"; break; }',
                f"s->calls[s->cp++] = {index + 1}; pc = (int)addr;"]
    body = table.get(name)
    return None if body is None else body + [nxt]


def compile_bitcode_to_c(bitcode: bytes, *, function_name: str = "kaizen_program",
                         with_main: bool = True) -> str:
    """Bitcode -> C99-Quelltext.

    `with_main` hängt ein `main()` an, das Eingaben als Argumente nimmt
    und die Ausgaben zeilenweise druckt -- damit ist die Datei ohne
    weiteres Zutun übersetzbar und ausführbar. Ohne `main` bleibt eine
    reine Funktion zum Einbinden.
    """
    parsed = _parsed(bitcode, "c")
    lines = [_C_PROLOGUE, _C_HELPERS,
             f"static void {function_name}_run(kz_state *s) {{",
             "    int64_t a = 0, b = 0, c = 0, addr = 0, n = 0, ln = 0, src = 0, dst = 0;",
             "    uint64_t ua = 0, ub = 0;",
             "    double fa = 0.0, fb = 0.0;",
             "    int pc = 0, i = 0;",
             "    (void)a; (void)b; (void)c; (void)addr; (void)n; (void)ln;",
             "    (void)src; (void)dst; (void)ua; (void)ub; (void)fa; (void)fb; (void)i;",
             "    while (1) {",
             "        if (++s->steps > s->max_steps) { s->error = \"exceeded max_steps\"; break; }",
             "        switch (pc) {"]
    if any(name in REGISTERBEFEHLE for name, _ in parsed):
        # nur in Programmen mit Registerbefehlen: Platz -> Breite in Bit (0 = frei) und Platz -> Wert
        lines[-5:-5] = ["    static int kz_rw[256];", "    static int64_t kz_rv[256];"]
        lines[-3:-3] = ["    memset(kz_rw, 0, sizeof(kz_rw)); memset(kz_rv, 0, sizeof(kz_rv));"]
    for index, (name, operands) in enumerate(parsed):
        lines.append(f"        case {index}: {{")
        lines.extend("            " + part for part in _c_body(name, operands, index))
        lines.append("            break;")
        lines.append("        }")
    lines += ['        default: s->error = "program ran past its last instruction without HALT"; goto done;',
              "        }",
              "        if (s->error) break;",
              "    }",
              "done:",
              "    return;",
              "}"]
    if with_main:
        lines += ["",
                  "int main(int argc, char **argv) {",
                  "    static kz_state s;",
                  "    static int64_t args[256];",
                  "    int i;",
                  "    memset(&s, 0, sizeof(s));",
                  "    s.max_steps = 1000000L;",
                  "    for (i = 1; i < argc && i <= 256; i++) args[i - 1] = (int64_t)strtoll(argv[i], NULL, 10);",
                  "    s.inputs = args; s.inputc = argc - 1;",
                  f"    {function_name}_run(&s);",
                  '    if (s.error) { fprintf(stderr, "kaizen: %s\\n", s.error); return 1; }',
                  '    for (i = 0; i < s.outc; i++) printf("%lld\\n", (long long)s.out[i]);',
                  "    return 0;",
                  "}"]
    return "\n".join(lines) + "\n"


def compile_bitcode_to_arduino(bitcode: bytes, *, baud: int = 9600, zellen: int | None = None,
                               stapel: int = ARDUINO_STAPEL) -> str:
    """Bitcode -> Arduino-Sketch (C++).

    Derselbe Rechenkern wie das C-Target; nur die Aussenwelt ist eine
    andere: `OUT` schreibt auf Serial, und ein Sketch hat kein `main()`,
    sondern `setup()`/`loop()`. Das Programm läuft **einmal** in `setup()`
    -- ein KAIZEN-Programm ist eine Berechnung, keine Endlosschleife, und
    es in `loop()` zu legen würde es endlos wiederholen.
    """
    core = compile_bitcode_to_c(bitcode, function_name="kaizen_program", with_main=False)
    core = core.replace("#include <stdio.h>\n", "").replace("#include <stdlib.h>\n", "")
    # Speichergrößen für einen Mikrocontroller: `zellen` Speicherzellen (ohne Angabe ARDUINO_ZELLEN, mit Heap-Befehlen
    # ARDUINO_ZELLEN_MIT_HEAP), `stapel` Stapelwerte, Aufrufe und Ausgaben. Eine Adresse jenseits davon ist ein
    # Laufzeitfehler des Sketches ('address outside memory'), nie ein stiller Zugriff.
    if zellen is None:
        zellen = ARDUINO_ZELLEN_MIT_HEAP if {name for name, _ in _parsed(bitcode, "c")} & {"ALLOC", "FREE"} else ARDUINO_ZELLEN
    for name, wert, von, bis in (("zellen", zellen, 256, 65536), ("stapel", stapel, 16, 4096)):
        if isinstance(wert, bool) or not isinstance(wert, int) or not von <= wert <= bis:
            raise KaizenDecodeError(f"arduino target: {name} muss zwischen {von} und {bis} liegen")
    for alt, neu in (("#define KZ_STACK 4096\n", f"#define KZ_STACK {stapel}\n"), ("#define KZ_CALLS 4096\n", f"#define KZ_CALLS {stapel}\n"),
                     ("#define KZ_MEM   65536\n", f"#define KZ_MEM   {zellen}\n")):
        if core.count(alt) != 1:
            raise KaizenDecodeError("arduino target: Groessenangabe im C-Kern nicht gefunden")  # pragma: no cover
        core = core.replace(alt, neu)
    # `IN` liest eine Dezimalzahl von Serial und wartet, bis eine anliegt (die benannte Abweichung dieses Ziels):
    # ein Sketch hat keine Kommandozeile. Im C-Kern steht dafür die Eingabeliste; hier wird genau dieser Rumpf ersetzt.
    kern_in = ('            if (s->ip >= s->inputc) { s->error = "IN: no more input values"; break; }\n'
               "            kz_push(s, s->inputs[s->ip++]);\n")
    liest = kern_in in core
    core = core.replace(kern_in, "            kz_push(s, kz_serial_in());\n")
    if liest:
        core = core.replace("#include <math.h>\n", "#include <math.h>\n\nstatic int64_t kz_serial_in(void);\n", 1)
    sketch = [core, "",
              "/* Arduino-Aussenwelt: OUT geht als Dezimalzahl je Zeile auf Serial (volle 64 Bit, nicht `long`). */",
              "static void kz_print64(int64_t v) {",
              "    char puffer[21];",
              "    int stelle = 20;",
              "    uint64_t u = (v < 0) ? (uint64_t)0 - (uint64_t)v : (uint64_t)v;",
              "    puffer[stelle] = 0;",
              "    do { puffer[--stelle] = (char)('0' + (int)(u % 10)); u /= 10; } while (u);",
              "    if (v < 0) Serial.print('-');",
              "    Serial.println(&puffer[stelle]);",
              "}",
              ""]
    if liest:
        sketch += ["static int64_t kz_serial_in(void) {",
                   "    uint64_t u = 0;",
                   "    int minus = 0, ziffern = 0, zeichen = 0;",
                   "    for (;;) {",
                   "        while (!Serial.available()) { ; }",
                   "        zeichen = Serial.read();",
                   "        if (zeichen == '-' && !ziffern) { minus = 1; continue; }",
                   "        if (zeichen >= '0' && zeichen <= '9') { u = u * 10 + (uint64_t)(zeichen - '0'); ziffern++; continue; }",
                   "        if (ziffern) break;",
                   "        minus = 0;",
                   "    }",
                   "    return (int64_t)(minus ? (uint64_t)0 - u : u);",
                   "}",
                   ""]
    sketch += ["void setup() {",
               f"    Serial.begin({baud});",
               "    while (!Serial) { ; }",
               "    static kz_state s;",
               "    memset(&s, 0, sizeof(s));",
               "    s.max_steps = 1000000L;",
               "    s.inputs = 0; s.inputc = 0;",
               "    kaizen_program_run(&s);",
               "    if (s.error) { Serial.print(F(\"kaizen: \")); Serial.println(s.error); return; }",
               "    for (int i = 0; i < s.outc; i++) kz_print64(s.out[i]);",
               "}",
              "",
              "void loop() { /* eine Berechnung, keine Schleife -- siehe oben */ }"]
    return "\n".join(sketch) + "\n"


# --------------------------------------------------------------------------- #
# JavaScript -- BigInt, damit die Semantik der VM exakt erhalten bleibt
# --------------------------------------------------------------------------- #
#: ADR-0303 Stufe 1, Teil 2: die normative Semantik (`semantik.TABELLE`) in BigInt -- Name -> (Vorbereitung, Ausdruck).
#: BigInt rechnet unbegrenzt; jede Instruktion setzt deshalb ihr Ergebnis selbst auf 64 Bit (`s64`), wie `semantik.py`.
_JS_SEMANTIK: dict[str, tuple[list[str], str]] = {
    "ADD": ([], "s64(a + b)"), "SUB": ([], "s64(a - b)"), "MUL": ([], "s64(a * b)"),
    "DIV": (["if (b === 0n) throw new Error('DIV by zero');"], "s64(tdiv(s64(a), s64(b)))"),
    "MOD": (["if (b === 0n) throw new Error('MOD by zero');", "a = s64(a); b = s64(b);"], "s64(a - b * tdiv(a, b))"),
    "NEG": ([], "s64(-a)"), "ABS": (["a = s64(a);"], "s64(a < 0n ? -a : a)"),
    "MIN": (["a = s64(a); b = s64(b);"], "a < b ? a : b"), "MAX": (["a = s64(a); b = s64(b);"], "a > b ? a : b"),
    "DIVU": (["if (b === 0n) throw new Error('DIVU by zero');"], "s64(u64(a) / u64(b))"),
    "MODU": (["if (b === 0n) throw new Error('MODU by zero');"], "s64(u64(a) % u64(b))"),
    "AND": ([], "s64(u64(a) & u64(b))"), "OR": ([], "s64(u64(a) | u64(b))"), "XOR": ([], "s64(u64(a) ^ u64(b))"),
    "NOT": ([], "s64(~u64(a))"),
    "SHL": (["n = u64(b);"], "n >= 64n ? 0n : s64(u64(a) << n)"),
    "SHR": (["n = u64(b); a = s64(a);"], "n >= 64n ? (a < 0n ? -1n : 0n) : s64(a >> n)"),
    "SAR": (["n = u64(b); a = s64(a);"], "n >= 64n ? (a < 0n ? -1n : 0n) : s64(a >> n)"),
    "SHRU": (["n = u64(b);"], "n >= 64n ? 0n : s64(u64(a) >> n)"),
    "ROL": (["n = u64(b) % 64n; ua = u64(a);"], "s64(n === 0n ? ua : ((ua << n) | (ua >> (64n - n))) & M64)"),
    "ROR": (["n = u64(b) % 64n; ua = u64(a);"], "s64(n === 0n ? ua : ((ua >> n) | (ua << (64n - n))) & M64)"),
    "POPCNT": ([], "popcnt(u64(a))"), "CLZ": ([], "clzN(u64(a), 64)"),
    "EQ": ([], "u64(a) === u64(b) ? 1n : 0n"), "NE": ([], "u64(a) !== u64(b) ? 1n : 0n"),
    "LT": ([], "s64(a) < s64(b) ? 1n : 0n"), "LE": ([], "s64(a) <= s64(b) ? 1n : 0n"),
    "GT": ([], "s64(a) > s64(b) ? 1n : 0n"), "GE": ([], "s64(a) >= s64(b) ? 1n : 0n"),
    "LTU": ([], "u64(a) < u64(b) ? 1n : 0n"), "GTU": ([], "u64(a) > u64(b) ? 1n : 0n"),
    "WRAP32": ([], "s32(a)"), "WRAP64": ([], "s64(a)"),
    "DIVU32": (["if (u32(b) === 0n) throw new Error('DIVU32 by zero');"], "s32(u32(a) / u32(b))"),
    "MODU32": (["if (u32(b) === 0n) throw new Error('MODU32 by zero');"], "s32(u32(a) % u32(b))"),
    "SHRU32": (["n = u64(b);"], "n >= 32n ? 0n : s32(u32(a) >> n)"),
    "ROL32": (["n = u64(b) % 32n; ua = u32(a);"], "s32(n === 0n ? ua : ((ua << n) | (ua >> (32n - n))) & M32)"),
    "ROR32": (["n = u64(b) % 32n; ua = u32(a);"], "s32(n === 0n ? ua : ((ua >> n) | (ua << (32n - n))) & M32)"),
    "POPCNT32": ([], "popcnt(u32(a))"), "CLZ32": ([], "clzN(u32(a), 32)"),
    "LTU32": ([], "u32(a) < u32(b) ? 1n : 0n"), "GTU32": ([], "u32(a) > u32(b) ? 1n : 0n"),
    "SEXT8": ([], "sext(a, 8)"), "SEXT16": ([], "sext(a, 16)"), "SEXT32": ([], "sext(a, 32)"), "ZEXT32": ([], "u32(a)"),
}


def _js_body(name: str, operands: tuple[int, ...], index: int) -> list[str]:
    nxt = f"pc = {index + 1};"
    two = "b = stack.pop(); a = stack.pop();"
    if name == "HOSTCALL":
        from .fremd import js_zeilen

        return js_zeilen(operands[0], index)
    if name in _JS_SEMANTIK:
        from .semantik import TABELLE

        vorbereitung, ausdruck = _JS_SEMANTIK[name]
        return [two if TABELLE[name][0] == 2 else "a = stack.pop();", *vorbereitung, f"stack.push({ausdruck});", nxt]
    simple: dict[str, list[str]] = {
        "ADD": [two, "stack.push(a + b);"], "SUB": [two, "stack.push(a - b);"],
        "MUL": [two, "stack.push(a * b);"],
        "DIV": [two, "if (b === 0n) throw new Error('DIV by zero');", "stack.push(tdiv(a, b));"],
        "MOD": [two, "if (b === 0n) throw new Error('MOD by zero');", "stack.push(a - b * tdiv(a, b));"],
        "NEG": ["stack.push(-stack.pop());"],
        "AND": [two, "stack.push(a & b);"], "OR": [two, "stack.push(a | b);"],
        "XOR": [two, "stack.push(a ^ b);"],
        "NOT": ["stack.push(~stack.pop());"],
        "SHL": [two, "stack.push(a << b);"], "SHR": [two, "stack.push(a >> b);"],
        "EQ": [two, "stack.push(a === b ? 1n : 0n);"], "NE": [two, "stack.push(a !== b ? 1n : 0n);"],
        "LT": [two, "stack.push(a < b ? 1n : 0n);"], "LE": [two, "stack.push(a <= b ? 1n : 0n);"],
        "GT": [two, "stack.push(a > b ? 1n : 0n);"], "GE": [two, "stack.push(a >= b ? 1n : 0n);"],
        "DUP": ["stack.push(stack[stack.length - 1]);"], "POP": ["stack.pop();"],
        "SWAP": [two, "stack.push(b); stack.push(a);"],
        "OVER": ["stack.push(stack[stack.length - 2]);"],
        "ROT": ["a = stack[stack.length - 3]; b = stack[stack.length - 2]; c = stack[stack.length - 1];",
                "stack.splice(stack.length - 3, 3, b, c, a);"],
        "NOP": [],
        "OUT": ["out.push(stack.pop());"],
        "IN": ["if (ip >= inputs.length) throw new Error('IN: no more input values');",
               "stack.push(BigInt(inputs[ip])); ip += 1;"],
        "LOADI": ["addr = stack.pop();",
                  "if (addr < 0n || addr >= BigInt(memoryCells)) throw new Error('address outside memory');",
                  "stack.push(mem.get(String(addr)) ?? 0n);"],
        "STOREI": ["addr = stack.pop();",
                   "if (addr < 0n || addr >= BigInt(memoryCells)) throw new Error('address outside memory');",
                   "mem.set(String(addr), stack.pop());"],
        "RET": ["if (calls.length === 0) throw new Error('RET without CALL');", "pc = calls.pop();"],
        "HALT": ["running = false; break;"],
    }
    if name in simple:
        body = list(simple[name])
        if name not in ("RET", "HALT"):
            body.append(nxt)
        return body
    extended = _js_extended(name, index)
    if extended is not None:
        return extended
    if name == "PUSHI":
        return [f"stack.push({operands[0]}n);", nxt]
    if name == "LOAD":
        return [f"stack.push(mem.get('{operands[0]}') ?? 0n);", nxt]
    if name == "STORE":
        return [f"mem.set('{operands[0]}', stack.pop());", nxt]
    if name == "JMP":
        return [f"pc = {operands[0]};"]
    if name == "JZ":
        return [f"pc = (stack.pop() === 0n) ? {operands[0]} : {index + 1};"]
    if name == "JNZ":
        return [f"pc = (stack.pop() !== 0n) ? {operands[0]} : {index + 1};"]
    if name == "CALL":
        return ["if (calls.length >= maxCallDepth) throw new Error('call depth exceeded');",
                f"calls.push({index + 1}); pc = {operands[0]};"]
    if name in REGISTERBEFEHLE:
        return _js_register(name, operands, nxt)
    raise KaizenDecodeError(f"javascript target does not know instruction {name!r}")


def _js_extended(name: str, index: int) -> list[str] | None:
    """Die v6-Instruktionen in JavaScript.

    Alles in BigInt, wie der Rest des Ziels -- `Number` wäre ab 2^53
    still ungenau, und genau bei Bitmustern und 64-Bit-Rotationen fällt
    das sofort auf.
    """
    nxt = f"pc = {index + 1};"
    two = "b = stack.pop(); a = stack.pop();"
    ftwo = "fb = b2f(stack.pop()); fa = b2f(stack.pop());"
    fone = "fa = b2f(stack.pop());"
    table: dict[str, list[str]] = {
        "PICK": ["n = stack.pop();",
                 "if (n < 0n || n >= BigInt(stack.length)) throw new Error('PICK outside the stack');",
                 "stack.push(stack[stack.length - 1 - Number(n)]);"],
        "DEPTH": ["stack.push(BigInt(stack.length));"],
        "NIP": [two, "stack.push(b);"],
        "TUCK": [two, "stack.push(b); stack.push(a); stack.push(b);"],
        "ABS": ["a = stack.pop(); stack.push(a < 0n ? -a : a);"],
        "MIN": [two, "stack.push(a < b ? a : b);"],
        "MAX": [two, "stack.push(a > b ? a : b);"],
        "SAR": [two, "stack.push(a >> b);"],
        "SHRU": [two, "stack.push(u64(a) >> (b & 63n));"],
        "ROL": [two, "n = b & 63n; ua = u64(a);",
                "stack.push(n === 0n ? ua : u64((ua << n) | (ua >> (64n - n))));"],
        "ROR": [two, "n = (64n - (b & 63n)) & 63n; ua = u64(a);",
                "stack.push(n === 0n ? ua : u64((ua << n) | (ua >> (64n - n))));"],
        "DIVU": [two, "ua = u64(a); ub = u64(b);",
                 "if (ub === 0n) throw new Error('DIVU by zero');", "stack.push(ua / ub);"],
        "MODU": [two, "ua = u64(a); ub = u64(b);",
                 "if (ub === 0n) throw new Error('MODU by zero');", "stack.push(ua % ub);"],
        "LTU": [two, "stack.push(u64(a) < u64(b) ? 1n : 0n);"],
        "GTU": [two, "stack.push(u64(a) > u64(b) ? 1n : 0n);"],
        "CLZ": ["stack.push(clzN(u64(stack.pop()), 64));"],
        "POPCNT": ["stack.push(popcnt(u64(stack.pop())));"],
        "ITOF": ["stack.push(f2b(Number(s64(stack.pop()))));"],
        "FTOI": [fone,
                 "if (!Number.isFinite(fa)) throw new Error('FTOI on NaN or infinity');",
                 "stack.push(BigInt(Math.trunc(fa)));"],
        "FADD": [ftwo, "stack.push(f2b(fa + fb));"],
        "FSUB": [ftwo, "stack.push(f2b(fa - fb));"],
        "FMUL": [ftwo, "stack.push(f2b(fa * fb));"],
        "FDIV": [ftwo, "if (fb === 0) throw new Error('FDIV by zero');",
                 "stack.push(f2b(fa / fb));"],
        "FNEG": [fone, "stack.push(f2b(-fa));"],
        "FLT": [ftwo, "stack.push(fa < fb ? 1n : 0n);"],
        "FEQ": [ftwo, "stack.push(fa === fb ? 1n : 0n);"],
        "FSQRT": [fone, "if (fa < 0) throw new Error('FSQRT of a negative number');",
                  "stack.push(f2b(Math.sqrt(fa)));"],
        "FFLOOR": [fone, "stack.push(f2b(Math.floor(fa)));"],
        "FABS": [fone, "stack.push(f2b(Math.abs(fa)));"],
        "F32DEMOTE": [fone, "stack.push(f2b(Math.fround(fa)));"],
        "F32PROMOTE": [fone, "stack.push(f2b(fa));"],
        "ALLOC": ["stack.push(halloc(stack.pop()));"],
        "FREE": ["hfree(stack.pop());"],
        "MEMCPY": ["ln = stack.pop(); src = stack.pop(); dst = stack.pop();",
                   "if (ln < 0n) throw new Error('MEMCPY with a negative length');",
                   "for (let k = 0n; k < ln; k++) {",
                   "  if (dst + k < 0n || dst + k >= BigInt(memoryCells) || "
                   "src + k < 0n || src + k >= BigInt(memoryCells)) "
                   "throw new Error('address outside memory');",
                   "  mem.set(String(dst + k), cell(src + k));",
                   "}"],
        "MEMSET": ["ln = stack.pop(); c = stack.pop(); dst = stack.pop();",
                   "if (ln < 0n) throw new Error('MEMSET with a negative length');",
                   "for (let k = 0n; k < ln; k++) {",
                   "  if (dst + k < 0n || dst + k >= BigInt(memoryCells)) "
                   "throw new Error('address outside memory');",
                   "  mem.set(String(dst + k), c);",
                   "}"],
        "MEMCMP": ["ln = stack.pop(); b = stack.pop(); a = stack.pop(); c = 0n;",
                   "for (let k = 0n; k < ln; k++) {",
                   "  if (a + k < 0n || a + k >= BigInt(memoryCells) || "
                   "b + k < 0n || b + k >= BigInt(memoryCells)) "
                   "throw new Error('address outside memory');",
                   "  const x1 = cell(a + k), y1 = cell(b + k);",
                   "  if (x1 !== y1) { c = x1 < y1 ? -1n : 1n; break; }",
                   "}",
                   "stack.push(c);"],
        "LOADB": ["addr = stack.pop();",
                  "if (addr / 8n < 0n || addr / 8n >= BigInt(memoryCells)) "
                  "throw new Error('address outside memory');",
                  "stack.push((u64(cell(addr / 8n)) >> ((addr % 8n) * 8n)) & 0xFFn);"],
        "STOREB": ["addr = stack.pop(); c = stack.pop();",
                   "if (addr / 8n < 0n || addr / 8n >= BigInt(memoryCells)) "
                   "throw new Error('address outside memory');",
                   "n = (addr % 8n) * 8n;",
                   "ua = u64(cell(addr / 8n));",
                   "mem.set(String(addr / 8n), (ua & ~(0xFFn << n)) | ((c & 0xFFn) << n));"],
        "WRAP32": ["stack.push(s32(stack.pop()));"],
        "WRAP64": ["stack.push(s64(stack.pop()));"],
        "SEXT8": ["stack.push(sext(stack.pop(), 8));"],
        "SEXT16": ["stack.push(sext(stack.pop(), 16));"],
        "SEXT32": ["stack.push(sext(stack.pop(), 32));"],
        "ZEXT32": ["stack.push(u32(stack.pop()));"],
        "SHRU32": [two, "stack.push(u32(a) >> (b & 31n));"],
        "ROL32": [two, "n = b & 31n; ua = u32(a);",
                  "stack.push(n === 0n ? ua : u32((ua << n) | (ua >> (32n - n))));"],
        "ROR32": [two, "n = (32n - (b & 31n)) & 31n; ua = u32(a);",
                  "stack.push(n === 0n ? ua : u32((ua << n) | (ua >> (32n - n))));"],
        "DIVU32": [two, "ua = u32(a); ub = u32(b);",
                   "if (ub === 0n) throw new Error('DIVU32 by zero');", "stack.push(ua / ub);"],
        "MODU32": [two, "ua = u32(a); ub = u32(b);",
                   "if (ub === 0n) throw new Error('MODU32 by zero');", "stack.push(ua % ub);"],
        "LTU32": [two, "stack.push(u32(a) < u32(b) ? 1n : 0n);"],
        "GTU32": [two, "stack.push(u32(a) > u32(b) ? 1n : 0n);"],
        "CLZ32": ["stack.push(clzN(u32(stack.pop()), 32));"],
        "POPCNT32": ["stack.push(popcnt(u32(stack.pop())));"],
        # -- Datenparallel: ein Programm, ein Thread; das gemeinsame Feld ist die Eingabeliste --
        "TID": ["stack.push(0n);"],
        "INCNT": ["stack.push(BigInt(inputs.length));"],
        "INAT": ["addr = stack.pop();",
                 "if (addr < 0n || addr >= BigInt(inputs.length)) throw new Error('INAT outside the field');",
                 "stack.push(BigInt(inputs[Number(addr)]));"],
    }
    if name == "CALLI":
        return ["addr = stack.pop();",
                "if (calls.length >= maxCallDepth) throw new Error('call depth exceeded');",
                f"calls.push({index + 1}); pc = Number(addr);"]
    body = table.get(name)
    return None if body is None else body + [nxt]


def compile_bitcode_to_javascript(bitcode: bytes, *, function_name: str = "kaizenProgram",
                                  export: bool = True) -> str:
    """Bitcode -> JavaScript.

    **BigInt statt Number**: Pythons Ganzzahlen sind unbegrenzt,
    JavaScripts `Number` ist ab 2^53 ungenau. Mit BigInt rechnet dieses
    Ziel exakt dasselbe wie die VM -- der Preis ist, dass Ausgaben als
    BigInt herauskommen und beim Anzeigen in Strings gewandelt werden.
    """
    parsed = _parsed(bitcode, "javascript")
    lines = ["// Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern.",
             "// BigInt, damit die Semantik der KAIZEN-VM exakt erhalten bleibt.",
             f"{'export ' if export else ''}function {function_name}(inputs = [], "
             "maxSteps = 1000000, memoryCells = 65536, maxCallDepth = 4096) {",
             "  const tdiv = (a, b) => {",
             "    const q = (a < 0n ? -a : a) / (b < 0n ? -b : b);",
             "    return ((a >= 0n) === (b >= 0n)) ? q : -q;",
             "  };",
             "  // Ein double liegt als IEEE-754-Bitmuster in einer Zelle.",
             "  // `DataView` ist der Weg, in JavaScript an diese Bits zu kommen.",
             "  const _dv = new DataView(new ArrayBuffer(8));",
             "  const M64 = (1n << 64n) - 1n, M32 = (1n << 32n) - 1n;",
             "  const f2b = (v) => { _dv.setFloat64(0, v, true); return _dv.getBigUint64(0, true); };",
             "  const b2f = (b) => { _dv.setBigUint64(0, BigInt.asUintN(64, b), true); "
             "return _dv.getFloat64(0, true); };",
             "  const s64 = (v) => BigInt.asIntN(64, v), s32 = (v) => BigInt.asIntN(32, v);",
             "  const u64 = (v) => BigInt.asUintN(64, v), u32 = (v) => BigInt.asUintN(32, v);",
             "  const sext = (v, n) => BigInt.asIntN(n, v);",
             "  const clzN = (u, w) => { if (u === 0n) return BigInt(w); "
             "let n = 0n; let x = u; while (x < (1n << BigInt(w - 1))) { x <<= 1n; n++; } return n; };",
             "  const popcnt = (u) => { let n = 0n; let x = u; "
             "while (x > 0n) { n += x & 1n; x >>= 1n; } return n; };",
             "  // Derselbe schlichte Belegungsplan wie in der VM.",
             "  let heapNext = 16384n; const heapBlocks = new Map(), heapFreed = new Map();",
             "  const halloc = (size) => {",
             "    if (size <= 0n) return 0n;",
             "    for (const [a, b] of heapFreed) if (b >= size) "
             "{ heapFreed.delete(a); heapBlocks.set(a, b); return a; }",
             "    if (heapNext + size > 32768n) return 0n;",
             "    const a = heapNext; heapNext += size; heapBlocks.set(a, size); return a;",
             "  };",
             "  const hfree = (a) => { const s = heapBlocks.get(a); "
             "if (s !== undefined) { heapBlocks.delete(a); heapFreed.set(a, s); } };",
             "  const cell = (k) => mem.get(String(k)) ?? 0n;",
             "  const stack = [], calls = [], mem = new Map(), out = [];",
             "  let pc = 0, steps = 0, ip = 0, a = 0n, b = 0n, c = 0n, addr = 0n, running = true;",
             "  let n = 0n, ln = 0n, src = 0n, dst = 0n, ua = 0n, ub = 0n, fa = 0, fb = 0;",
             "  while (running) {",
             "    steps += 1;",
             "    if (steps > maxSteps) throw new Error('exceeded max_steps');",
             "    switch (pc) {"]
    if any(name in REGISTERBEFEHLE for name, _ in parsed):
        lines.insert(len(lines) - 4, "  const regw = new Map(), regv = new Map();   // Register: Platz -> Breite in Bit, Platz -> Wert")
    for index, (name, operands) in enumerate(parsed):
        lines.append(f"      case {index}: {{")
        lines.extend("        " + part for part in _js_body(name, operands, index))
        lines.append("        break;")
        lines.append("      }")
    lines += ["      default: throw new Error('program ran past its last instruction without HALT');",
              "    }",
              "  }",
              "  return { result: stack.length ? stack[stack.length - 1] : null, "
              "output: out, steps, stack: [...stack] };",
              "}"]
    return "\n".join(lines) + "\n"


def compile_bitcode_to_html(bitcode: bytes, *, title: str = "KAIZEN-Programm") -> str:
    """Bitcode -> eine Seite, die das Programm im Browser ausführt.

    Bewusst eine **vollstaendige, eigenstaendige** Datei: kein CDN, kein
    Build-Schritt, keine externe Abhängigkeit. Sie lässt sich per
    Doppelklick öffnen, und das ist der Sinn dieses Ziels -- ein KAIZEN-
    Programm vorzeigen zu können, ohne etwas zu installieren.
    """
    js = compile_bitcode_to_javascript(bitcode, export=False)
    escaped_title = (title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
    return f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<title>{escaped_title}</title>
<style>
  :root {{ color-scheme: light dark; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
  body {{ margin: 0 auto; max-width: 46rem; padding: 2rem 1rem; line-height: 1.5; }}
  input, button {{ font: inherit; padding: .4rem .6rem; }}
  output {{ display: block; white-space: pre-wrap; margin-top: 1rem; padding: .8rem;
            border-left: 3px solid currentColor; opacity: .85; }}
  .hint {{ opacity: .7; font-size: .9em; }}
</style>
<h1>{escaped_title}</h1>
<p class="hint">Erzeugt aus einem KAIZEN-ISA-Teil. Rechnet mit BigInt und
liefert damit exakt dasselbe wie die KAIZEN-VM.</p>
<p>
  <label>Eingaben (durch Leerzeichen getrennt):
    <input id="inputs" value="" size="24" inputmode="numeric"></label>
  <button id="run" type="button">Ausf&uuml;hren</button>
</p>
<output id="result">noch nicht ausgef&uuml;hrt</output>
<script>
{js}
document.getElementById('run').addEventListener('click', () => {{
  const raw = document.getElementById('inputs').value.trim();
  const values = raw ? raw.split(/\\s+/).map((v) => BigInt(v)) : [];
  const target = document.getElementById('result');
  try {{
    const res = kaizenProgram(values);
    target.textContent = res.output.length
      ? res.output.map(String).join('\\n')
      : '(keine Ausgabe) Ergebnis: ' + String(res.result);
  }} catch (error) {{
    target.textContent = 'Fehler: ' + error.message;
  }}
}});
</script>
</html>
"""


EXTRA_TARGETS = {
    "c": compile_bitcode_to_c,
    "arduino": compile_bitcode_to_arduino,
    "javascript": compile_bitcode_to_javascript,
    "html": compile_bitcode_to_html,
    "webseite": compile_bitcode_to_webseite,   # ADR-0424
    "spiel": compile_bitcode_to_spiel,         # ADR-0424
    "seite": compile_bitcode_to_seite,         # C794: Strukturstrom -> statisches HTML
    "seite_js": compile_bitcode_to_seite_js,   # C794: Strukturstrom im Browser gebaut, Knöpfe rufen das Programm
    "konsole": compile_bitcode_to_konsole,     # ADR-0425
    "konsole_c": compile_bitcode_to_konsole_c,  # ADR-0425
    "python_skript": compile_bitcode_to_python_skript,  # ADR-0425
    "leinwand": compile_bitcode_to_leinwand,   # ADR-0443
    "dialog": compile_bitcode_to_dialog,       # ADR-0443
    "dialog_c": compile_bitcode_to_dialog_c,   # ADR-0443
    "dialog_python": compile_bitcode_to_dialog_python,  # ADR-0443
}


def _register_cuda_target() -> None:
    """CUDA (Owner 12.11.2026): ein Programm je Thread; spaet importiert, weil jenes Modul `_c_body` von hier braucht."""
    from . import cuda_target

    EXTRA_TARGETS["cuda"] = cuda_target.compile_bitcode_to_cuda
    TARGET_NOTES["cuda"] = dict(cuda_target.TARGET_NOTE_CUDA)


def _register_shell_targets() -> None:
    """ZEN-117: Bash/PowerShell/Batch dazu. Spaet importiert -- jenes Modul
    braucht `_parsed` von hier, ein Import oben wäre ein Zirkel (wie bei
    `bitcode._register_extra_targets`)."""
    from . import shell_targets

    EXTRA_TARGETS.update(shell_targets.EXTRA_TARGETS_SHELL)
    TARGET_NOTES.update(shell_targets.TARGET_NOTES_SHELL)


_register_shell_targets()
_register_cuda_target()

__all__ = ["EXTRA_TARGETS", "TARGET_NOTES", "compile_bitcode_to_arduino", "compile_bitcode_to_c",
           "compile_bitcode_to_html", "compile_bitcode_to_javascript", "target_notes"]
