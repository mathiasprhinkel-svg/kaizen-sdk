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
from .ausnahmen import FANGBAR, HANDLER_MAX
from .felder import FELDBEFEHLE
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


#: Fähigkeit datei im C-Kern (Owner 19.12.2026): nur in Programmen, die sie benutzen. POSIX-Funktionen (lstat, getpid)
#: brauchen unter -std=c99 das Merkmal _POSIX_C_SOURCE vor der ersten Kopfdatei -- deshalb ein eigener Vorspann.
_C_DATEI_VORSPANN = """#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
"""
#: wie _C_DATEI_VORSPANN, dazu rand_s der Windows-Laufzeit (muss vor <stdlib.h> stehen)
_C_DIENST_VORSPANN = """#if defined(_WIN32) && !defined(_CRT_RAND_S)
#define _CRT_RAND_S
#endif
#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
"""
_C_DIENST = r'''
#ifndef KZ_HILFE_DIENSTE
#define KZ_HILFE_DIENSTE
/* Fähigkeiten zeit und zufall des Katalogs kaizen.fremd/1 (Kennungen 19 bis 21) */
#ifdef _WIN32
#include <windows.h>
#undef IN
#undef OUT
static int64_t kz_zeit_unix_ms(void) {
    FILETIME t;
    GetSystemTimeAsFileTime(&t);
    return (int64_t)((((uint64_t)t.dwHighDateTime << 32) | t.dwLowDateTime) / 10000u) - (int64_t)11644473600000;
}
static int64_t kz_zeit_monoton_us(void) {
    LARGE_INTEGER n, f;
    QueryPerformanceCounter(&n); QueryPerformanceFrequency(&f);
    return (int64_t)(n.QuadPart / f.QuadPart * 1000000 + n.QuadPart % f.QuadPart * 1000000 / f.QuadPart);
}
static int64_t kz_zufall_wort(kz_state *s) {
    unsigned int h = 0, l = 0;
    if (rand_s(&h) || rand_s(&l)) { s->error = "HOSTCALL: the host does not provide this capability"; return 0; }
    return (int64_t)(((uint64_t)h << 32) | l);
}
#else
#include <time.h>
static int64_t kz_zeit_unix_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_REALTIME, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}
static int64_t kz_zeit_monoton_us(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}
static int64_t kz_zufall_wort(kz_state *s) {
    int64_t w = 0;
    FILE *f = fopen("/dev/urandom", "rb");
    if (!f || fread(&w, sizeof w, 1, f) != 1) s->error = "HOSTCALL: the host does not provide this capability";
    if (f) fclose(f);
    return w;
}
#endif
#endif
'''
_C_DATEI = r'''
/* Fähigkeit datei des Katalogs kaizen.fremd/1 (Kennungen 16 bis 18). Regeln wie dateizugang.py, Zeile für Zeile
 * nachgebaut: Dateiwurzel vom Wirt (kz_dateiwurzel; mit main() aus KAIZEN_DATEIWURZEL), ohne sie liefert jeder Aufruf -1. */
#include <sys/types.h>
#include <sys/stat.h>
#ifdef _WIN32
#include <windows.h>
#include <process.h>
#define KZ_PID() ((long)_getpid())
#else
#include <unistd.h>
#define KZ_PID() ((long)getpid())
#endif
#ifndef S_ISREG
#define S_ISREG(m) (((m) & S_IFMT) == S_IFREG)
#endif
#ifndef S_ISDIR
#define S_ISDIR(m) (((m) & S_IFMT) == S_IFDIR)
#endif
#define KZ_DATEI_MAX 67108864LL
#define KZ_PFAD_MAX 255
static const char *kz_dateiwurzel = NULL;

static int kz_bget(kz_state *s, int64_t a) {
    if (a < 0 || a / 8 >= KZ_MEM) { s->error = "address outside memory"; return -1; }
    return (int)(((uint64_t)s->mem[a / 8] >> ((a % 8) * 8)) & 0xFF);
}
static int kz_bset(kz_state *s, int64_t a, int v) {
    uint64_t sh;
    if (a < 0 || a / 8 >= KZ_MEM) { s->error = "address outside memory"; return -1; }
    sh = (uint64_t)((a % 8) * 8);
    s->mem[a / 8] = (int64_t)(((uint64_t)s->mem[a / 8] & ~((uint64_t)0xFF << sh)) | ((uint64_t)(v & 0xFF) << sh));
    return 0;
}
/* 1 = der Pfad selbst ist eine Verknüpfung (Symlink; unter Windows jeder Analysepunkt, also auch Junctions) */
static int kz_verknuepft(const char *p) {
#ifdef _WIN32
    DWORD at = GetFileAttributesA(p);
    return at != INVALID_FILE_ATTRIBUTES && (at & FILE_ATTRIBUTE_REPARSE_POINT) != 0;
#else
    struct stat st;
    return lstat(p, &st) == 0 && S_ISLNK(st.st_mode);
#endif
}
/* 1 = der Teil vor dem ersten Punkt ist ein Windows-Gerätename */
static int kz_geraet(const char *seg, size_t n) {
    char k[5];
    size_t i, m = 0;
    while (m < n && seg[m] != '.') m++;
    if (m < 3 || m > 4) return 0;
    for (i = 0; i < m; i++) k[i] = (char)((seg[i] >= 'a' && seg[i] <= 'z') ? seg[i] - 32 : seg[i]);
    k[m] = 0;
    if (m == 3) return !strcmp(k, "CON") || !strcmp(k, "PRN") || !strcmp(k, "AUX") || !strcmp(k, "NUL");
    return (!strncmp(k, "COM", 3) || !strncmp(k, "LPT", 3)) && k[3] >= '1' && k[3] <= '9';
}
/* Pfadregel: 1 = erlaubt */
static int kz_pfad_ok(const char *rel, size_t n) {
    size_t i, seg = 0;
    if (n < 1 || n > KZ_PFAD_MAX) return 0;
    for (i = 0; i <= n; i++) {
        if (i == n || rel[i] == '/') {
            if (i == seg || rel[i - 1] == '.' || kz_geraet(rel + seg, i - seg)) return 0;
            seg = i + 1;
        } else {
            unsigned char c = (unsigned char)rel[i];
            if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) return 0;
        }
    }
    return 1;
}
/* voll = Wurzel + '/' + rel; 1 = erlaubt, 0 = abgelehnt (keine Wurzel, Pfadregel, Verknüpfung auf dem Weg) */
static int kz_aufloesen(const char *rel, size_t n, char *voll, size_t cap) {
    struct stat st;
    size_t wl, i;
    if (!kz_dateiwurzel || !kz_pfad_ok(rel, n)) return 0;
    wl = strlen(kz_dateiwurzel);
    while (wl > 1 && (kz_dateiwurzel[wl - 1] == '/' || kz_dateiwurzel[wl - 1] == '\\') && kz_dateiwurzel[wl - 2] != ':') wl--;
    if (wl == 0 || wl + 1 + n + 1 > cap) return 0;
    memcpy(voll, kz_dateiwurzel, wl);
    voll[wl] = 0;
    if (stat(voll, &st) != 0 || !S_ISDIR(st.st_mode) || kz_verknuepft(voll)) return 0;
    voll[wl] = '/';
    for (i = 0; i <= n; i++) {
        if (i == n || rel[i] == '/') {
            voll[wl + 1 + i] = 0;
            if (kz_verknuepft(voll)) return 0;
        }
        if (i < n) voll[wl + 1 + i] = rel[i];
    }
    return 1;
}
static int64_t kz_datei_groesse(const char *voll) {
    struct stat st;
    if (stat(voll, &st) != 0 || !S_ISREG(st.st_mode) || (int64_t)st.st_size > KZ_DATEI_MAX) return -1;
    return (int64_t)st.st_size;
}
static int64_t kz_datei_schreiben(const char *voll, const unsigned char *buf, size_t n) {
    static char zw[1344], eltern[1280];
    struct stat st;
    FILE *f;
    size_t i, l = strlen(voll);
    int ok;
    memcpy(eltern, voll, l + 1);
    for (i = l; i > 0 && eltern[i] != '/'; i--) { }
    eltern[i] = 0;
    if (stat(eltern, &st) != 0 || !S_ISDIR(st.st_mode)) return -1;
    if (stat(voll, &st) == 0 && !S_ISREG(st.st_mode)) return -1;
    snprintf(zw, sizeof(zw), "%s.%ld.kztmp", voll, KZ_PID());
    if (stat(zw, &st) == 0) return -1;
    f = fopen(zw, "wb");
    if (!f) return -1;
    ok = (n == 0 || fwrite(buf, 1, n, f) == n);
    ok = (fclose(f) == 0) && ok;
#ifdef _WIN32
    if (ok) ok = MoveFileExA(zw, voll, MOVEFILE_REPLACE_EXISTING) != 0;
#else
    if (ok) ok = rename(zw, voll) == 0;
#endif
    if (!ok) remove(zw);
    return ok ? 0 : -1;
}
/* Ein Aufruf: Argumente vom Stapel, Ergebnis auf den Stapel. Reihenfolge wie dateizugang.datei_aufruf. */
static void kz_datei_aufruf(kz_state *s, int art) {
    static char rel[KZ_PFAD_MAX + 1], voll[1280];
    int64_t anzahl = 0, puffer = 0, plen, padr, k, groesse, res = -1;
    unsigned char *buf;
    int pfad_ok = 0, ch;
    if (art != 16) { anzahl = kz_pop(s); puffer = kz_pop(s); }
    plen = kz_pop(s); padr = kz_pop(s);
    if (s->error) return;
    if (plen < 0) { s->error = "negative length"; return; }
    if (plen <= KZ_PFAD_MAX) {
        for (k = 0; k < plen; k++) { ch = kz_bget(s, padr + k); if (ch < 0) return; rel[k] = (char)ch; }
        rel[plen] = 0;
        pfad_ok = kz_aufloesen(rel, (size_t)plen, voll, sizeof(voll));
    }
    if (art == 16) { kz_push(s, pfad_ok ? kz_datei_groesse(voll) : -1); return; }
    if (art == 17) {
        if (anzahl > 0 && (puffer < 0 || puffer / 8 >= KZ_MEM || anzahl > (int64_t)KZ_MEM * 8 || (puffer + anzahl - 1) / 8 >= KZ_MEM)) {
            s->error = "address outside memory"; return;
        }
        groesse = (pfad_ok && anzahl >= 0) ? kz_datei_groesse(voll) : -1;
        if (groesse >= 0) {
            FILE *f = fopen(voll, "rb");
            size_t will = (size_t)(anzahl < groesse ? anzahl : groesse), hat;
            buf = (unsigned char *)malloc(will ? will : 1);
            if (f && buf) {
                hat = fread(buf, 1, will, f);
                if (!ferror(f)) { for (k = 0; k < (int64_t)hat; k++) kz_bset(s, puffer + k, buf[k]); res = (int64_t)hat; }
            }
            if (f) fclose(f);
            free(buf);
        }
        if (!s->error) kz_push(s, res);
        return;
    }
    if (anzahl < 0) { s->error = "negative length"; return; }
    if (anzahl > KZ_DATEI_MAX) { kz_push(s, -1); return; }
    buf = (unsigned char *)malloc(anzahl ? (size_t)anzahl : 1);
    if (!buf) { s->error = "out of memory"; return; }
    for (k = 0; k < anzahl; k++) { ch = kz_bget(s, puffer + k); if (ch < 0) { free(buf); return; } buf[k] = (unsigned char)ch; }
    if (pfad_ok) res = kz_datei_schreiben(voll, buf, (size_t)anzahl);
    free(buf);
    kz_push(s, res);
}
'''

#: die datenparallelen Befehle im C-Kern -- als Konstanten, weil das CUDA-Ziel genau diese Zeilen ersetzt
#: Ausnahmen im C-Kern (nur Programme mit TRY, ENDTRY oder THROW); Regeln: `ausnahmen.py`. `@DEV@` ist `static` bzw. im
#: CUDA-Ziel `KZ_DEV`.
_C_AUSNAHMEN = """
/* Ausnahmen (TRY, ENDTRY, THROW): Handler-Keller neben Stapel und Aufrufkeller. */
typedef struct {
    int n;                      /* belegte Handler */
    int sp0;                    /* Stapeltiefe vor dem laufenden Befehl */
    int ziel[%d], sp[%d], cp[%d];
} kz_fang;

@DEV@ int kz_enthaelt(const char *text, const char *teil) {
    int i, k;
    for (i = 0; text[i]; i++) {
        for (k = 0; teil[k] && text[i + k] == teil[k]; k++) { ; }
        if (!teil[k]) return 1;
    }
    return 0;
}

/* Code eines fangbaren Fehlers oder 0 */
@DEV@ int64_t kz_fehlercode(const char *text) {
%s
    return 0;
}

@DEV@ int kz_zum_handler(kz_state *s, kz_fang *f, int64_t code, int *pc) {
    if (f->n <= 0) { s->error = "uncaught THROW"; return 0; }
    f->n--;
    if (f->sp0 < f->sp[f->n]) { s->error = "stack is below the TRY level"; return 0; }
    s->sp = f->sp[f->n]; s->cp = f->cp[f->n]; *pc = f->ziel[f->n]; s->error = NULL;
    kz_push(s, code);
    return s->error == NULL;
}

@DEV@ int kz_fangen(kz_state *s, kz_fang *f, int *pc) {
    int64_t code = kz_fehlercode(s->error);
    if (!code || f->n <= 0 || f->sp0 < f->sp[f->n - 1]) return 0;
    return kz_zum_handler(s, f, code, pc);
}
""" % (HANDLER_MAX, HANDLER_MAX, HANDLER_MAX,
       "\n".join(f'    if (kz_enthaelt(text, "{teil}")) return {code};' for teil, code in FANGBAR))
#: Feldbefehle im C-Kern (nur Programme, die sie benutzen); Reihenfolge der Prüfungen und Rechnungen wie `felder.py`.
_C_FELDER = """
/* Jedes Produkt wird einzeln gerundet: wo der Übersetzer Multiplizieren und Addieren verschmelzen darf, hält volatile
 * die Zwischenwerte auseinander. */
#if (defined(__x86_64__) || defined(_M_X64)) && !defined(__FMA__) && !defined(__AVX2__) && !defined(__CUDACC__)
#define KZ_PRODUKT double
#else
#define KZ_PRODUKT volatile double
#endif

@DEV@ int kz_bereich(kz_state *s, int64_t a, int64_t n) {
    if (n > 0 && (a < 0 || a >= KZ_MEM || n > KZ_MEM - a)) { s->error = "address outside memory"; return 0; }
    return 1;
}

/* art: 0 VFADD, 1 VFMUL, 2 VFSCALE, 3 VFSUM, 4 VFDOT, 5 VFMATMUL */
@DEV@ void kz_feld(kz_state *s, int art) {
    int64_t n = kz_pop(s), k = 0, m = 0, a = 0, b = 0, d = 0, i, j, q;
    double summe = 0.0;
    KZ_PRODUKT p = 0.0;
    if (art == 5) { k = kz_pop(s); m = kz_pop(s); }
    if (art != 3) b = kz_pop(s);
    a = kz_pop(s);
    if (art != 3 && art != 4) d = kz_pop(s);
    if (s->error) return;
    if (n < 0 || k < 0 || m < 0) { s->error = "vector instruction with a negative length"; return; }
    if (art == 5) {
        if (m == 0 || n == 0) return;
        if (m > KZ_MEM || k > KZ_MEM || n > KZ_MEM) { s->error = "address outside memory"; return; }
        if (!kz_bereich(s, d, m * n) || !kz_bereich(s, a, m * k) || !kz_bereich(s, b, k * n)) return;
        for (i = 0; i < m; i++)
            for (j = 0; j < n; j++) {
                summe = 0.0;
                for (q = 0; q < k; q++) { p = kz_b2f(s->mem[a + i * k + q]) * kz_b2f(s->mem[b + q * n + j]); summe += p; }
                s->mem[d + i * n + j] = kz_f2b(summe);
            }
        s->steps += (long)(m * k * n / 16);
        return;
    }
    if (art != 3 && art != 4 && !kz_bereich(s, d, n)) return;
    if (!kz_bereich(s, a, n) || (art != 2 && art != 3 && !kz_bereich(s, b, n))) return;
    for (i = 0; i < n; i++) {
        double x = kz_b2f(s->mem[a + i]), y = art == 2 ? kz_b2f(b) : art == 3 ? 0.0 : kz_b2f(s->mem[b + i]);
        if (art == 0) s->mem[d + i] = kz_f2b(x + y);
        else if (art < 3) s->mem[d + i] = kz_f2b(x * y);
        else if (art == 3) summe += x;
        else { p = x * y; summe += p; }
    }
    s->steps += (long)(n / 16);
    if (art >= 3) kz_push(s, kz_f2b(summe));
}
"""
#: nach RET: das TRY der verlassenen Funktion gilt nicht mehr
C_RET_FANG = "while (fang.n > 0 && fang.cp[fang.n - 1] > s->cp) fang.n--;"
AUSNAHMEBEFEHLE = frozenset({"TRY", "ENDTRY", "THROW"})


def c_zusaetze(namen: set[str], dev: str = "static") -> str:
    """Hilfsfunktionen des C-Kerns, die nur Programme mit Ausnahmen bzw. Feldbefehlen brauchen."""
    # der Wächter, weil mehrere erzeugte Funktionen in einer Übersetzungseinheit stehen dürfen
    return "".join(f"\n#ifndef {marke}\n#define {marke}{text}#endif\n" for marke, text, noetig in (
        ("KZ_HILFE_FELDER", _C_FELDER, namen & set(FELDBEFEHLE)), ("KZ_HILFE_AUSNAHMEN", _C_AUSNAHMEN, namen & AUSNAHMEBEFEHLE))
        if noetig).replace("@DEV@", dev)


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
    if name in ("PUSHI", "PUSHW"):
        return [f"kz_push(s, {operands[0]}LL);", nxt]
    if name == "APPW":
        return ["a = kz_pop(s);", f"kz_push(s, (int64_t)(((uint64_t)a << 16) | {operands[0]}u));", nxt]
    if name == "TRY":
        return [f'if (fang.n >= {HANDLER_MAX}) {{ s->error = "too many nested TRY"; break; }}',
                f"fang.ziel[fang.n] = {operands[0]}; fang.sp[fang.n] = s->sp; fang.cp[fang.n] = s->cp; fang.n++;", nxt]
    if name == "ENDTRY":
        return ['if (fang.n <= 0) { s->error = "ENDTRY without TRY"; break; }', "fang.n--;", nxt]
    if name == "THROW":
        return ["a = kz_pop(s);", "if (s->error) break;", "fang.sp0 = s->sp;", "kz_zum_handler(s, &fang, a, &pc);"]
    if name in FELDBEFEHLE:
        return [f"kz_feld(s, {list(FELDBEFEHLE).index(name)}); /* {name} */", nxt]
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
        "FFLOOR": [fone, 'if (fa - fa != 0.0) { s->error = "FFLOOR on NaN or infinity"; break; }',
                   "kz_push(s, kz_f2b(floor(fa)));"],
        # wie rint() bei Rundung zur geraden Zahl, ohne die Funktion (avr-libc kennt sie nicht); Vorzeichen der Null bleibt
        "FRINT": [fone, 'if (fa - fa != 0.0) { s->error = "FRINT on NaN or infinity"; break; }',
                  "fb = floor(fa);",
                  "if (fa - fb > 0.5 || (fa - fb == 0.5 && floor(fb / 2.0) * 2.0 != fb)) fb += 1.0;",
                  "kz_push(s, fb == 0.0 ? (int64_t)((uint64_t)kz_f2b(fa) & ((uint64_t)1 << 63)) : kz_f2b(fb));"],
        "MULHU": [utwo, "{ uint64_t h1 = ua >> 32, h2 = ub >> 32, l1 = ua & 0xFFFFFFFFu, l2 = ub & 0xFFFFFFFFu;",
                  "  uint64_t m1 = h1 * l2 + ((l1 * l2) >> 32), m2 = l1 * h2 + (m1 & 0xFFFFFFFFu);",
                  "  kz_push(s, (int64_t)(h1 * h2 + (m1 >> 32) + (m2 >> 32))); }"],
        "BSWAP": ["ua = (uint64_t)kz_pop(s); ub = 0;",
                  "for (i = 0; i < 8; i++) { ub = (ub << 8) | (ua & 0xFFu); ua >>= 8; }", "kz_push(s, (int64_t)ub);"],
        "FABS": [fone, "kz_push(s, kz_f2b(fa < 0.0 ? -fa : fa));"],
        "F32DEMOTE": [fone, "fb = (double)(float)fa;",
                      'if (fb - fb != 0.0 && fa - fa == 0.0) { s->error = "F32DEMOTE: value too large for float"; break; }',
                      "kz_push(s, kz_f2b(fb));"],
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
                   "if (s->error) break;",
                   "kz_push(s, c);"],
        "LOADB": ["addr = kz_pop(s);",
                  'if (addr < 0 || addr / 8 >= KZ_MEM) { s->error = "address outside memory"; break; }',
                  "kz_push(s, (int64_t)(((uint64_t)s->mem[addr / 8] >> ((addr % 8) * 8)) & 0xFF));"],
        "STOREB": ["addr = kz_pop(s); c = kz_pop(s);",
                   'if (addr < 0 || addr / 8 >= KZ_MEM) { s->error = "address outside memory"; break; }',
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
    from .fremd import nutzt_datei, nutzt_faehigkeit

    parsed = _parsed(bitcode, "c")
    mit_dateien = nutzt_datei(parsed)
    namen = {name for name, _ in parsed}
    mit_try = bool(namen & AUSNAHMEBEFEHLE)
    zusatz = c_zusaetze(namen)
    mit_diensten = nutzt_faehigkeit(parsed, "zeit", "zufall")
    lines = [(_C_DIENST_VORSPANN if mit_diensten else _C_DATEI_VORSPANN if mit_dateien else "") + _C_PROLOGUE, _C_HELPERS,
             *([_C_DATEI] if mit_dateien else []), *([_C_DIENST] if mit_diensten else []),
             *([zusatz] if zusatz else []),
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
    if mit_try:
        lines[-3:-3] = ["    kz_fang fang;", "    fang.n = 0;"]
        lines[-1:-1] = ["        fang.sp0 = s->sp;"]
    for index, (name, operands) in enumerate(parsed):
        lines.append(f"        case {index}: {{")
        lines.extend("            " + part for part in _c_body(name, operands, index))
        if name == "RET" and mit_try:
            lines.append("            " + C_RET_FANG)
        lines.append("            break;")
        lines.append("        }")
    lines += ['        default: s->error = "program ran past its last instruction without HALT"; goto done;',
              "        }",
              "        if (s->error && !kz_fangen(s, &fang, &pc)) break;" if mit_try else "        if (s->error) break;",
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
                  *(['    kz_dateiwurzel = getenv("KAIZEN_DATEIWURZEL");'] if mit_dateien else []),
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
    from .codec_v6 import validate_program_v6
    from .fremd import mit_kennungen

    # Fremdfunktionen, die es auf dem Board nicht gibt (Fähigkeit datei), lehnt der Katalog je Eintrag ab
    mit_kennungen(validate_program_v6(unpack_bitcode(as_isa(bitcode))), "arduino")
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
    "MULHU": ([], "s64((u64(a) * u64(b)) >> 64n)"),
    "BSWAP": (["ua = u64(a); n = 0n;", "for (let k = 0; k < 8; k++) { n = (n << 8n) | (ua & 0xFFn); ua >>= 8n; }"], "s64(n)"),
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
    if name in ("PUSHI", "PUSHW"):
        return [f"stack.push({operands[0]}n);", nxt]
    if name == "APPW":
        return ["a = stack.pop();", f"stack.push(s64((a << 16n) | {operands[0]}n));", nxt]
    if name == "TRY":
        return [f"if (fang.length >= {HANDLER_MAX}) throw new Error('too many nested TRY');",
                f"fang.push([{operands[0]}, stack.length, calls.length]);", nxt]
    if name == "ENDTRY":
        return ["if (fang.length === 0) throw new Error('ENDTRY without TRY');", "fang.pop();", nxt]
    if name == "THROW":
        return ["if (stack.length === 0) throw new Error('stack underflow');", "a = s64(stack.pop());", "pc = kzZumHandler(a, stack.length);"]
    if name in FELDBEFEHLE:
        return [f"if (stack.length < {FELDBEFEHLE[name]}) throw new Error('stack underflow');",
                f"steps += kzFeld('{name}', stack.splice(stack.length - {FELDBEFEHLE[name]}).map(s64));", nxt]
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
        "FFLOOR": [fone, "if (!Number.isFinite(fa)) throw new Error('FFLOOR on NaN or infinity');",
                   "stack.push(f2b(Math.floor(fa)));"],
        "FRINT": [fone, "if (!Number.isFinite(fa)) throw new Error('FRINT on NaN or infinity');",
                  "fb = Math.floor(fa);", "if (fa - fb > 0.5 || (fa - fb === 0.5 && fb % 2 !== 0)) fb += 1;",
                  "stack.push(f2b(fb === 0 ? (fa < 0 || Object.is(fa, -0) ? -0 : 0) : fb));"],
        "FABS": [fone, "stack.push(f2b(Math.abs(fa)));"],
        "F32DEMOTE": [fone, "fb = Math.fround(fa);",
                      "if (Number.isFinite(fa) && !Number.isFinite(fb)) throw new Error('F32DEMOTE: value too large for float');",
                      "stack.push(f2b(fb));"],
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
                  "if (addr < 0n || addr / 8n >= BigInt(memoryCells)) "
                  "throw new Error('address outside memory');",
                  "stack.push((u64(cell(addr / 8n)) >> ((addr % 8n) * 8n)) & 0xFFn);"],
        "STOREB": ["addr = stack.pop(); c = stack.pop();",
                   "if (addr < 0n || addr / 8n >= BigInt(memoryCells)) "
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


#: Wirtsobjekte der Fähigkeit datei (Owner 19.12.2026), nur in Programmen, die sie benutzen. Regeln wie dateizugang.py.
#: kaizenNodeDateien(fs, path, wurzel): echte Dateien unter `wurzel` (Node). kaizenBrowserDateien(): flache virtuelle
#: Ablage im Browser (Hochladen füllt sie, Schreiben legt dort ab, Herunterladen holt sie); ein Pfad mit '/' braucht
#: einen vorhandenen Elternordner. Ohne Wirtsobjekt (`dateien = null`) liefert jeder Aufruf -1.
JS_DATEI_WIRT = [
    "const KAIZEN_DATEI_MAX = 67108864;",
    "function kaizenPfadOk(b) {",
    "  if (b.length < 1 || b.length > 255) return null;",
    "  let t = '';",
    "  for (const c of b) {",
    "    if (!((c >= 65 && c <= 90) || (c >= 97 && c <= 122) || (c >= 48 && c <= 57) || c === 46 || c === 95 || c === 45 || c === 47)) return null;",
    "    t += String.fromCharCode(c);",
    "  }",
    "  for (const x of t.split('/')) {",
    "    if (x === '' || x.endsWith('.') || /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i.test(x.split('.')[0])) return null;",
    "  }",
    "  return t;",
    "}",
    "function kaizenNodeDateien(fs, path, wurzel) {",
    "  const verknuepft = (p) => { try { return fs.lstatSync(p).isSymbolicLink(); } catch (e) { return false; } };",
    "  const aufloesen = (b) => {",
    "    const t = kaizenPfadOk(b);",
    "    if (t === null || wurzel === null || wurzel === undefined || wurzel === '') return null;",
    "    const w = path.resolve(String(wurzel));",
    "    try { if (!fs.statSync(w).isDirectory() || verknuepft(w)) return null; } catch (e) { return null; }",
    "    let p = w;",
    "    for (const x of t.split('/')) { p = path.join(p, x); if (verknuepft(p)) return null; }",
    "    return p;",
    "  };",
    "  const groesse = (p) => { try { const s = fs.statSync(p); return s.isFile() && s.size <= KAIZEN_DATEI_MAX ? s.size : -1; } catch (e) { return -1; } };",
    "  return {",
    "    groesse(b) { const p = aufloesen(b); return p === null ? -1 : groesse(p); },",
    "    lesen(b, mx) {",
    "      const p = aufloesen(b); if (p === null || mx < 0) return null;",
    "      const g = groesse(p); if (g < 0) return null;",
    "      try {",
    "        const fd = fs.openSync(p, 'r');",
    "        try { const buf = Buffer.alloc(Math.min(mx, g)); const n = buf.length ? fs.readSync(fd, buf, 0, buf.length, 0) : 0; return new Uint8Array(buf.subarray(0, n)); }",
    "        finally { fs.closeSync(fd); }",
    "      } catch (e) { return null; }",
    "    },",
    "    schreiben(b, d) {",
    "      const p = aufloesen(b); if (p === null || d.length > KAIZEN_DATEI_MAX) return -1;",
    "      try { if (!fs.statSync(path.dirname(p)).isDirectory()) return -1; } catch (e) { return -1; }",
    "      try { if (!fs.lstatSync(p).isFile()) return -1; } catch (e) { /* neu */ }",
    "      const zw = p + '.' + process.pid + '.kztmp';",
    "      try { fs.writeFileSync(zw, d, { flag: 'wx' }); } catch (e) { return -1; }",
    "      try { fs.renameSync(zw, p); return 0; } catch (e) { try { fs.unlinkSync(zw); } catch (e2) { /* schon weg */ } return -1; }",
    "    },",
    "  };",
    "}",
    "function kaizenBrowserDateien() {",
    "  const dateien = new Map();",
    "  const ordnerDa = (t) => { const i = t.lastIndexOf('/'); if (i < 0) return true; const o = t.slice(0, i) + '/'; for (const k of dateien.keys()) if (k.startsWith(o)) return true; return false; };",
    "  const istOrdner = (t) => { const o = t + '/'; for (const k of dateien.keys()) if (k.startsWith(o)) return true; return false; };",
    "  return { dateien,",
    "    groesse(b) { const t = kaizenPfadOk(b); if (t === null) return -1; const d = dateien.get(t); return d && d.length <= KAIZEN_DATEI_MAX ? d.length : -1; },",
    "    lesen(b, mx) { const t = kaizenPfadOk(b); if (t === null || mx < 0) return null; const d = dateien.get(t); return d && d.length <= KAIZEN_DATEI_MAX ? d.slice(0, mx) : null; },",
    "    schreiben(b, d) { const t = kaizenPfadOk(b); if (t === null || d.length > KAIZEN_DATEI_MAX || !ordnerDa(t) || istOrdner(t)) return -1; dateien.set(t, new Uint8Array(d)); return 0; },",
    "  };",
    "}",
]
#: Speicherzugang und Aufruf im Programm: dieselben Ausdrücke wie LOADB/STOREB, Reihenfolge wie dateizugang.datei_aufruf
JS_DATEI_AUFRUF = [
    "  const kzAdr = (adr) => { if (adr < 0n || adr / 8n >= BigInt(memoryCells)) throw new Error('address outside memory'); };",
    "  const kzBytesLesen = (adr, len) => { const r = new Uint8Array(Number(len)); for (let i = 0; i < r.length; i++) { const p = adr + BigInt(i); kzAdr(p); "
    "r[i] = Number((u64(cell(p / 8n)) >> ((p % 8n) * 8n)) & 0xFFn); } return r; };",
    "  const kzBytesSchreiben = (adr, d) => { for (let i = 0; i < d.length; i++) { const p = adr + BigInt(i); kzAdr(p); const sh = (p % 8n) * 8n; "
    "mem.set(String(p / 8n), (u64(cell(p / 8n)) & ~(0xFFn << sh)) | (BigInt(d[i]) << sh)); } };",
    "  const kzDateiAufruf = (name, arg) => {",
    "    const padr = arg[0], plen = arg[1];",
    "    if (plen < 0n) throw new Error('negative length');",
    "    const pfad = plen <= 255n ? kzBytesLesen(padr, plen) : null;",
    "    if (name === 'datei.groesse') return BigInt(pfad === null || !dateien ? -1 : dateien.groesse(pfad));",
    "    const puffer = arg[2], anzahl = arg[3];",
    "    if (name === 'datei.lesen') {",
    "      if (anzahl > 0n) { kzAdr(puffer); kzAdr(puffer + anzahl - 1n); }",
    "      const d = (pfad === null || !dateien || anzahl < 0n) ? null : dateien.lesen(pfad, Number(anzahl));",
    "      if (d === null) return -1n;",
    "      kzBytesSchreiben(puffer, d); return BigInt(d.length);",
    "    }",
    "    if (anzahl < 0n) throw new Error('negative length');",
    "    if (anzahl > BigInt(KAIZEN_DATEI_MAX)) return -1n;",
    "    const d = kzBytesLesen(puffer, anzahl);",
    "    return BigInt(pfad === null || !dateien ? -1 : dateien.schreiben(pfad, d));",
    "  };",
]


#: Ausnahmen im JavaScript-Ziel (nur Programme mit TRY, ENDTRY oder THROW); Regeln: `ausnahmen.py`
_JS_AUSNAHMEN = [
    "  const fang = [];",
    "  const kzFangbar = [" + ", ".join(f"['{teil}', {code}n]" for teil, code in FANGBAR) + "];",
    "  const kzZumHandler = (code, tiefe) => {",
    "    if (fang.length === 0) throw new Error('uncaught THROW ' + code);",
    "    const [ziel, stapeltiefe, aufruftiefe] = fang.pop();",
    "    if (tiefe < stapeltiefe) throw new Error('stack is below the TRY level');",
    "    stack.length = stapeltiefe; calls.length = aufruftiefe; stack.push(code);",
    "    return ziel;",
    "  };",
    "  const kzFangen = (text, oben, tiefe) => {",
    "    const treffer = kzFangbar.find(([teil]) => text.includes(teil));",
    "    if (!treffer || fang.length === 0 || tiefe < fang[fang.length - 1][1]) return null;",
    "    stack.splice(tiefe - oben.length, stack.length, ...oben);",
    "    return kzZumHandler(treffer[1], tiefe);",
    "  };",
]
#: Feldbefehle im JavaScript-Ziel; Reihenfolge der Prüfungen und Rechnungen wie `felder.py`
_JS_FELDER = [
    "  const kzBereich = (adr, anzahl) => { if (anzahl > 0n && (adr < 0n || adr >= BigInt(memoryCells) || anzahl > BigInt(memoryCells) - adr)) "
    "throw new Error('address outside memory'); };",
    "  const kzFeld = (name, arg) => {",
    "    const zahl = (k) => b2f(mem.get(String(k)) ?? 0n), len = arg[arg.length - 1];",
    "    if (name === 'VFMATMUL') {",
    "      const [d, x, y, m, k, w] = arg;",
    "      if (m < 0n || k < 0n || w < 0n) throw new Error('VFMATMUL with a negative length');",
    "      if (m === 0n || w === 0n) return 0;",
    "      if ([m, k, w].some((v) => v > BigInt(memoryCells))) throw new Error('address outside memory');",
    "      kzBereich(d, m * w); kzBereich(x, m * k); kzBereich(y, k * w);",
    "      const D = Number(d), X = Number(x), Y = Number(y), M = Number(m), K = Number(k), W = Number(w);",
    "      for (let i = 0; i < M; i++) for (let j = 0; j < W; j++) {",
    "        let summe = 0;",
    "        for (let q = 0; q < K; q++) summe += zahl(X + i * K + q) * zahl(Y + q * W + j);",
    "        mem.set(String(D + i * W + j), f2b(summe));",
    "      }",
    "      return Math.floor(M * K * W / 16);",
    "    }",
    "    if (len < 0n) throw new Error(name + ' with a negative length');",
    "    let summe = 0;",
    "    if (name === 'VFSUM' || name === 'VFDOT') {",
    "      kzBereich(arg[0], len); if (name === 'VFDOT') kzBereich(arg[1], len);",
    "      const X = Number(arg[0]), Y = name === 'VFDOT' ? Number(arg[1]) : 0;",
    "      for (let i = 0; i < len; i++) summe += name === 'VFDOT' ? zahl(X + i) * zahl(Y + i) : zahl(X + i);",
    "      stack.push(f2b(summe));",
    "    } else {",
    "      kzBereich(arg[0], len); kzBereich(arg[1], len); if (name !== 'VFSCALE') kzBereich(arg[2], len);",
    "      const D = Number(arg[0]), X = Number(arg[1]), Y = Number(arg[2]), f = b2f(arg[2]);",
    "      for (let i = 0; i < len; i++) {",
    "        const x = zahl(X + i), y = name === 'VFSCALE' ? f : zahl(Y + i);",
    "        mem.set(String(D + i), f2b(name === 'VFADD' ? x + y : x * y));",
    "      }",
    "    }",
    "    return Math.floor(Number(len) / 16);",
    "  };",
]


def compile_bitcode_to_javascript(bitcode: bytes, *, function_name: str = "kaizenProgram",
                                  export: bool = True) -> str:
    """Bitcode -> JavaScript.

    **BigInt statt Number**: Pythons Ganzzahlen sind unbegrenzt,
    JavaScripts `Number` ist ab 2^53 ungenau. Mit BigInt rechnet dieses
    Ziel exakt dasselbe wie die VM -- der Preis ist, dass Ausgaben als
    BigInt herauskommen und beim Anzeigen in Strings gewandelt werden.
    """
    from .fremd import nutzt_datei, nutzt_faehigkeit

    parsed = _parsed(bitcode, "javascript")
    mit_dateien = nutzt_datei(parsed)
    lines = ["// Erzeugt aus einem KAIZEN-ISA-Teil (.kiz). Nicht von Hand ändern.",
             "// BigInt, damit die Semantik der KAIZEN-VM exakt erhalten bleibt.",
             *(JS_DATEI_WIRT if mit_dateien else []),
             f"{'export ' if export else ''}function {function_name}(inputs = [], "
             "maxSteps = 1000000, memoryCells = 65536, maxCallDepth = 4096" + (", dateien = null) {" if mit_dateien else ") {"),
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
    if mit_dateien:
        lines[len(lines) - 4:len(lines) - 4] = JS_DATEI_AUFRUF
    namen = {name for name, _ in parsed}
    mit_try = bool(namen & AUSNAHMEBEFEHLE)
    if namen & set(FELDBEFEHLE):
        lines[len(lines) - 4:len(lines) - 4] = _JS_FELDER
    if mit_try:
        lines[len(lines) - 4:len(lines) - 4] = _JS_AUSNAHMEN
        lines[-1:-1] = ["    const kzOben = stack.slice(-8), kzTiefe = stack.length;", "    try {"]
    for index, (name, operands) in enumerate(parsed):
        lines.append(f"      case {index}: {{")
        lines.extend("        " + part for part in _js_body(name, operands, index))
        if name == "RET" and mit_try:
            lines.append("        while (fang.length && fang[fang.length - 1][2] > calls.length) fang.pop();")
        lines.append("        break;")
        lines.append("      }")
    lines += ["      default: throw new Error('program ran past its last instruction without HALT');",
              "    }",
              *(["    } catch (fehler) {", "      const ziel = kzFangen(String(fehler.message), kzOben, kzTiefe);",
                 "      if (ziel === null) throw fehler;", "      pc = ziel;", "    }"] if mit_try else []),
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
    # Fähigkeit datei (Owner 19.12.2026): Hochladen füllt die virtuelle Ablage der Seite (kein Zugriff auf das Dateisystem
    # außer den gewählten Dateien); nach dem Lauf bietet die Seite jede Datei der Ablage zum Herunterladen an
    mit_dateien = "function kaizenBrowserDateien()" in js
    dateien_ui = ('<p><label>Dateien hochladen: <input id="dateien" type="file" multiple></label></p>\n'
                  '<div id="ablage" class="hint">Ablage leer</div>\n') if mit_dateien else ""
    dateien_js = """
const kzWirt = kaizenBrowserDateien();
function kzAblageZeigen(abgelehnt) {
  const ziel = document.getElementById('ablage');
  ziel.textContent = '';
  if (abgelehnt && abgelehnt.length) {
    const p = document.createElement('div');
    p.id = 'abgelehnt';
    p.textContent = 'Abgelehnt (Name oder Größe): ' + abgelehnt.join(', ');
    ziel.appendChild(p);
  }
  if (!kzWirt.dateien.size) ziel.appendChild(document.createTextNode('Ablage leer'));
  for (const [name, daten] of kzWirt.dateien) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([daten], { type: 'application/octet-stream' }));
    a.download = name.split('/').pop();
    a.textContent = name + ' (' + daten.length + ' Bytes) herunterladen';
    ziel.appendChild(a);
    ziel.appendChild(document.createElement('br'));
  }
}
document.getElementById('dateien').addEventListener('change', async (ev) => {
  const abgelehnt = [];
  for (const f of ev.target.files) {
    if (kaizenPfadOk(new TextEncoder().encode(f.name)) === null || f.size > KAIZEN_DATEI_MAX) { abgelehnt.push(f.name); continue; }
    kzWirt.dateien.set(f.name, new Uint8Array(await f.arrayBuffer()));
  }
  kzAblageZeigen(abgelehnt);
});
""" if mit_dateien else ""
    aufruf = "kaizenProgram(values, 1000000, 65536, 4096, kzWirt)" if mit_dateien else "kaizenProgram(values)"
    nach_lauf = "    kzAblageZeigen([]);\n" if mit_dateien else ""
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
{dateien_ui}<output id="result">noch nicht ausgef&uuml;hrt</output>
<script>
{js}{dateien_js}
document.getElementById('run').addEventListener('click', () => {{
  const raw = document.getElementById('inputs').value.trim();
  const values = raw ? raw.split(/\\s+/).map((v) => BigInt(v)) : [];
  const target = document.getElementById('result');
  try {{
    const res = {aufruf};
    target.textContent = res.output.length
      ? res.output.map(String).join('\\n')
      : '(keine Ausgabe) Ergebnis: ' + String(res.result);
{nach_lauf}  }} catch (error) {{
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
