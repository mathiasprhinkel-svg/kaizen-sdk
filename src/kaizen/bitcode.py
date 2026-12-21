# SPDX-License-Identifier: Apache-2.0
"""KAIZEN Bitcode -- die kanonische Programmform für Ausführung und
Maschine-Maschine-Austausch.

Ein Bitcode-Container ist der **ISA-Teil** eines `.kiz` (siehe
`container.py`): Magic 0x4B, Teil-Kennung 0x49 ('I'), ISA-Version, CRC32,
danach der bitgepackte Programmstrom der ISA v0.5 (16-Bit-
Instruktionszahl + Präfixcodes + Operandenfelder). Kein Text, kein JSON:
zwei Maschinen tauschen Programme ausschließlich in dieser Form aus; die
Instruktionsliste in Textform ist nur eine Sicht für Menschen/Tests.

Container ohne Prüfsumme (bis 0.5.281 geschrieben) werden weiterhin
gelesen -- `unpack_container()` erkennt sie am Kopf.

Zielstrukturen (Targets) werden AUS dem Bitcode erzeugt:
  - "vm"     : der eingebaute Interpreter (run_bitcode)
  - "python" : Python-Quelltext einer Funktion `kaizen_program(inputs)`,
               die dasselbe Ergebnis liefert wie die VM (erstes Nicht-VM-
               Target; beweist den Pfad Bitcode -> Zielstruktur)
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any, Callable

from .ausnahmen import FANGBAR, HANDLER_MAX
from .container import MAGIC, PART_ISA, checksum, pack_container, unpack_container
from .felder import FELDBEFEHLE, als_python_quelltext as felder_als_python
from .interpreter_v5 import RunResultV5, run_v5
from .isa import KaizenDecodeError
from .isa_v5 import decode_program_v5, encode_program_v5
from .registers import WIDTH_BITS, WIDTH_CODE

BITCODE_MAGIC = MAGIC
BITCODE_ISA_VERSION = 5
#: die Registerbefehle der Grund-ISA und die Breite in Bit je 2-Bit-Breitencode (`registers.WIDTH_BITS`/`WIDTH_CODE`)
REGISTERBEFEHLE = frozenset({"RALLOC", "RFREE", "RLOAD", "RSTORE"})
# Zuletzt dekodierte Container (Bitcode -> Instruktionen): jedes Ziel dekodiert selbst, `wirt_bibliothek.ziele_von` übersetzt
# denselben Bitcode in rund 20 Ziele -- gemessen 15.12.2026 waren 40 % seiner Zeit dieselbe Dekodierung. Das Ergebnis ist
# eine Liste von Zeichenketten; jeder Aufruf bekommt eine eigene Kopie, Fehler werden nicht gemerkt.
_ENTPACKT_MAX = 8
REGISTERBITS = {WIDTH_CODE[breite]: WIDTH_BITS[breite] for breite in WIDTH_CODE}


def pack_bitcode(instructions: list[str], *, klartext: dict[str, str] | None = None) -> bytes:
    """Instruktionsliste -> Bitcode-Container (ISA-Teil, mit Prüfsumme); `klartext` hängt Titel, Zielplattform
    und Beschreibung lesbar ans Ende (Owner-Auftrag 9) -- der Bitstrom bleibt derselbe.

    Owner 13.12.2026 12:08 MEZ („2 ja“): ein Programm mit erweiterten Befehlen (Gleitkomma, Heap, feste Breiten,
    HOSTCALL …) trägt den v6-Strom im selben ISA-Container (wie `werkstatt.packen`, C780.1; `unpack_bitcode` liest ihn
    seit ADR-0268); ohne erweiterte Befehle bleibt der Bitcode bytegleich zur v5-Kodierung."""
    from .codec_v6 import encode_program_v6, program_uses_extensions

    strom = encode_program_v6(instructions) if program_uses_extensions(instructions) else encode_program_v5(instructions)
    return pack_container(PART_ISA, BITCODE_ISA_VERSION, strom, klartext=klartext)


def unpack_bitcode(bitcode: bytes) -> list[str]:
    """Bitcode-Container -> Instruktionsliste.

    Prüft Magic, Teil-Kennung, Prüfsumme und ISA-Version. Ein
    Container mit anderem Teil fällt hier mit einer klaren Meldung durch, statt als
    wirrer Bitstrom dekodiert zu werden.

    **Liest v6** (ADR-0268): der v6-Decoder versteht den Escape-Präfix
    und fällt für jeden Strom ohne Escape auf dasselbe Ergebnis wie der
    v5-Decoder zurück -- ein v5-Strom ist ein v6-Strom ohne erweiterte
    Instruktionen.

    Vorher rief diese Funktion `decode_program_v5`, und damit konnte
    **kein Backend** ein Programm mit Gleitkomma, `CALLI`, Heap oder
    festen Breiten übersetzen: die 54 erweiterten Instruktionen liefen
    nur in der VM. Der Fehler war beim Erweitern der ISA nicht
    aufgefallen, weil die Backends danach nicht gegengeprüft wurden.
    """
    # Veränderliche Eingaben genau einmal kopieren. Der Schlüssel ist auch der geprüfte Inhalt.
    return list(_entpacken(bytes(bitcode)))


@lru_cache(maxsize=_ENTPACKT_MAX)
def _entpacken(bitcode: bytes) -> tuple[str, ...]:
    from .codec_v6 import decode_program_v6

    container = unpack_container(bitcode, expect=PART_ISA)
    if container.version != BITCODE_ISA_VERSION:
        raise KaizenDecodeError(
            f"unsupported KAIZEN ISA version {container.version} (expected {BITCODE_ISA_VERSION})")
    return tuple(decode_program_v6(container.payload))


def as_isa(data: bytes) -> bytes:
    """Sicherstellen, dass hier ein gültiger ISA-Teil vorliegt.

    Es gibt nur eine Form -- KAIZEN ist eine Sprache für Maschinen,
    und ein Programm **ist** sein Bitcode, statt aus Text erzeugt zu
    werden.

    Geblieben ist die Rolle als *eine* Stelle, an der entschieden wird,
    was als Programm durchgeht. Was kein Container ist, wird hier
    abgewiesen -- mit einer Meldung, nicht mit wirren Instruktionen.
    """
    from .container import looks_like_container

    if not looks_like_container(data):
        raise KaizenDecodeError(
            "kein KAIZEN-Container: ein Programm ist sein Bitcode "
            "-- Instruktionen packt `pack_bitcode([...])`.")
    return data


def bitcode_info(bitcode: bytes) -> dict[str, Any]:
    bitcode = as_isa(bitcode)
    container = unpack_container(bitcode, expect=PART_ISA)
    program = unpack_bitcode(bitcode)
    return {"isa_version": container.version, "instructions": len(program),
            "container_bytes": len(bitcode), "stream_bytes": len(container.payload),
            "checksum": None if container.legacy else f"{checksum(container.payload):08X}",
            "legacy_container": container.legacy, "klartext": container.klartext}


def run_bitcode(bitcode: bytes, *, inputs: list[int] | tuple[int, ...] = (), **run_kwargs: Any) -> RunResultV5:
    """Programm (ISA-Teil) in der VM ausführen. Mit erweiterten Befehlen über `codec_v6.run_v6` (Owner 13.12.2026
    12:08, „2 ja“; dort ohne Schrittspur), sonst unverändert über `run_v5`."""
    from .codec_v6 import program_uses_extensions, run_v6

    programm = unpack_bitcode(as_isa(bitcode))
    if program_uses_extensions(programm):
        run_kwargs.pop("spur", None)
        run_kwargs.pop("spur_max", None)
        return run_v6(programm, inputs=inputs, **run_kwargs)   # type: ignore[return-value]
    return run_v5(programm, inputs=inputs, **run_kwargs)


# --------------------------------------------------------- Klartext-Kontrolle
_EXPLAIN = {
    "ADD": "a + b", "SUB": "a - b", "MUL": "a * b", "DIV": "a / b (zur Null gerundet)", "MOD": "a mod b",
    "NEG": "Vorzeichen umkehren", "AND": "bitweises UND", "OR": "bitweises ODER", "XOR": "bitweises XOR",
    "NOT": "bitweises Komplement", "SHL": "a << b", "SHR": "a >> b", "EQ": "a == b -> 1/0", "NE": "a != b -> 1/0",
    "LT": "a < b -> 1/0", "LE": "a <= b -> 1/0", "GT": "a > b -> 1/0", "GE": "a >= b -> 1/0",
    "DUP": "Top verdoppeln", "POP": "Top verwerfen", "SWAP": "oberste zwei tauschen", "OVER": "zweitoberstes kopieren",
    "ROT": "a b c -> b c a", "NOP": "nichts", "OUT": "Top ausgeben", "IN": "nächste Eingabe lesen",
    "LOADI": "Speicher[Adresse vom Stack] laden", "STOREI": "Wert nach Speicher[Adresse vom Stack]",
    "RET": "Rücksprung", "HALT": "Ende",
    # erweiterte Befehle (isa_v6)
    "CALLI": "Unterprogramm an der Adresse vom Stapel aufrufen",
    "PICK": "n-tes Element kopieren (0 = Top)",
    "DEPTH": "Stapeltiefe",
    "NIP": "a b -> b",
    "TUCK": "a b -> b a b",
    "PUSHW": "Konstante w (16 Bit) auf den Stapel",
    "APPW": "a -> (a << 16) | w",
    "ABS": "Betrag",
    "MIN": "kleinerer Wert",
    "MAX": "größerer Wert",
    "SAR": "a >> b, Vorzeichen nach",
    "SHRU": "a >> b, Nullen nach",
    "ROL": "links drehen (64 Bit)",
    "ROR": "rechts drehen (64 Bit)",
    "DIVU": "a / b vorzeichenlos",
    "MODU": "a mod b vorzeichenlos",
    "LTU": "a < b vorzeichenlos -> 1/0",
    "GTU": "a > b vorzeichenlos -> 1/0",
    "CLZ": "führende Nullbits (64)",
    "POPCNT": "gesetzte Bits (64)",
    "MULHU": "obere 64 Bit von a * b vorzeichenlos",
    "BSWAP": "Bytefolge umdrehen",
    "ITOF": "Ganzzahl -> double",
    "FTOI": "double -> Ganzzahl (zur Null gerundet)",
    "FADD": "a + b (double)",
    "FSUB": "a - b (double)",
    "FMUL": "a * b (double)",
    "FDIV": "a / b (double)",
    "FNEG": "Vorzeichen umkehren (double)",
    "FLT": "a < b (double) -> 1/0",
    "FEQ": "a == b (double) -> 1/0",
    "FSQRT": "Wurzel (double)",
    "FFLOOR": "abrunden (double)",
    "FABS": "Betrag (double)",
    "FRINT": "nächste ganze Zahl, Gleichstand zur geraden (double)",
    "ALLOC": "Zellen belegen -> Adresse oder 0",
    "FREE": "Block freigeben",
    "MEMCPY": "ziel quelle länge: Zellen kopieren",
    "MEMSET": "ziel wert länge: Zellen füllen",
    "MEMCMP": "a b länge -> -1/0/1",
    "LOADB": "Byte an Byteadresse laden",
    "STOREB": "wert byteadresse: Byte schreiben",
    "WRAP32": "auf int32 abschneiden",
    "WRAP64": "auf int64 abschneiden",
    "SEXT8": "Vorzeichen aus 8 Bit erweitern",
    "SEXT16": "Vorzeichen aus 16 Bit erweitern",
    "SEXT32": "Vorzeichen aus 32 Bit erweitern",
    "ZEXT32": "untere 32 Bit, Nullen davor",
    "SHRU32": "a >> b auf 32 Bit, Nullen nach",
    "ROL32": "links drehen (32 Bit)",
    "ROR32": "rechts drehen (32 Bit)",
    "DIVU32": "a / b vorzeichenlos (32 Bit)",
    "MODU32": "a mod b vorzeichenlos (32 Bit)",
    "LTU32": "a < b vorzeichenlos (32 Bit) -> 1/0",
    "GTU32": "a > b vorzeichenlos (32 Bit) -> 1/0",
    "CLZ32": "führende Nullbits (32)",
    "POPCNT32": "gesetzte Bits (32)",
    "F32DEMOTE": "auf float runden",
    "F32PROMOTE": "float -> double",
    "TID": "Thread-Nummer (VM: 0)",
    "INAT": "Eingabe an einer Stelle",
    "INCNT": "Zahl der Eingaben",
    "HOSTCALL": "a1 … an kennung -> Ergebnis einer Fremdfunktion",
    "TRY": "Fehlerbehandlung bei n: merkt Stapel- und Aufruftiefe",
    "ENDTRY": "oberste Fehlerbehandlung weg",
    "THROW": "code: zur Fehlerbehandlung springen, dort liegt der Code oben",
    "VFADD": "ziel a b n: ziel[i] = a[i] + b[i] (double)",
    "VFMUL": "ziel a b n: ziel[i] = a[i] * b[i] (double)",
    "VFSCALE": "ziel a f n: ziel[i] = a[i] * f (double)",
    "VFSUM": "a n -> Summe (double)",
    "VFDOT": "a b n -> Skalarprodukt (double)",
    "VFMATMUL": "ziel a b m k n: ziel (m*n) = a (m*k) mal b (k*n), zeilenweise (double)",
}
#: dieselben Kurzbedeutungen auf Englisch (Kommandozeile mit `--lang en`, Vorgabe seit 23.11.2026)
_EXPLAIN_EN = {
    "ADD": "a + b", "SUB": "a - b", "MUL": "a * b", "DIV": "a / b (rounded toward zero)", "MOD": "a mod b",
    "NEG": "negate", "AND": "bitwise AND", "OR": "bitwise OR", "XOR": "bitwise XOR",
    "NOT": "bitwise complement", "SHL": "a << b", "SHR": "a >> b", "EQ": "a == b -> 1/0", "NE": "a != b -> 1/0",
    "LT": "a < b -> 1/0", "LE": "a <= b -> 1/0", "GT": "a > b -> 1/0", "GE": "a >= b -> 1/0",
    "DUP": "duplicate top", "POP": "drop top", "SWAP": "swap the top two", "OVER": "copy the second item",
    "ROT": "a b c -> b c a", "NOP": "nothing", "OUT": "output top", "IN": "read next input",
    "LOADI": "load memory[address from stack]", "STOREI": "store value to memory[address from stack]",
    "RET": "return", "HALT": "end",
    "CALLI": "call subroutine at address from stack",
    "PICK": "copy the nth item (0 = top)",
    "DEPTH": "stack depth",
    "NIP": "a b -> b",
    "TUCK": "a b -> b a b",
    "PUSHW": "push constant w (16 bit)",
    "APPW": "a -> (a << 16) | w",
    "ABS": "absolute value",
    "MIN": "smaller value",
    "MAX": "larger value",
    "SAR": "a >> b, sign fill",
    "SHRU": "a >> b, zero fill",
    "ROL": "rotate left (64 bit)",
    "ROR": "rotate right (64 bit)",
    "DIVU": "a / b unsigned",
    "MODU": "a mod b unsigned",
    "LTU": "a < b unsigned -> 1/0",
    "GTU": "a > b unsigned -> 1/0",
    "CLZ": "leading zero bits (64)",
    "POPCNT": "set bits (64)",
    "MULHU": "upper 64 bits of a * b unsigned",
    "BSWAP": "reverse byte order",
    "ITOF": "integer -> double",
    "FTOI": "double -> integer (toward zero)",
    "FADD": "a + b (double)",
    "FSUB": "a - b (double)",
    "FMUL": "a * b (double)",
    "FDIV": "a / b (double)",
    "FNEG": "negate (double)",
    "FLT": "a < b (double) -> 1/0",
    "FEQ": "a == b (double) -> 1/0",
    "FSQRT": "square root (double)",
    "FFLOOR": "round down (double)",
    "FABS": "absolute value (double)",
    "FRINT": "nearest integer, ties to even (double)",
    "ALLOC": "allocate cells -> address or 0",
    "FREE": "free block",
    "MEMCPY": "dest source length: copy cells",
    "MEMSET": "dest value length: fill cells",
    "MEMCMP": "a b length -> -1/0/1",
    "LOADB": "load byte at byte address",
    "STOREB": "value byte-address: store byte",
    "WRAP32": "truncate to int32",
    "WRAP64": "truncate to int64",
    "SEXT8": "sign-extend from 8 bit",
    "SEXT16": "sign-extend from 16 bit",
    "SEXT32": "sign-extend from 32 bit",
    "ZEXT32": "lower 32 bits, zero-extended",
    "SHRU32": "a >> b on 32 bit, zero fill",
    "ROL32": "rotate left (32 bit)",
    "ROR32": "rotate right (32 bit)",
    "DIVU32": "a / b unsigned (32 bit)",
    "MODU32": "a mod b unsigned (32 bit)",
    "LTU32": "a < b unsigned (32 bit) -> 1/0",
    "GTU32": "a > b unsigned (32 bit) -> 1/0",
    "CLZ32": "leading zero bits (32)",
    "POPCNT32": "set bits (32)",
    "F32DEMOTE": "round to float",
    "F32PROMOTE": "float -> double",
    "TID": "thread number (VM: 0)",
    "INAT": "input at a position",
    "INCNT": "number of inputs",
    "HOSTCALL": "a1 … an id -> result of a foreign function",
    "TRY": "error handler at n: remembers stack and call depth",
    "ENDTRY": "drop the innermost handler",
    "THROW": "code: jump to the handler, where the code is on top",
    "VFADD": "dest a b n: dest[i] = a[i] + b[i] (double)",
    "VFMUL": "dest a b n: dest[i] = a[i] * b[i] (double)",
    "VFSCALE": "dest a f n: dest[i] = a[i] * f (double)",
    "VFSUM": "a n -> sum (double)",
    "VFDOT": "a b n -> dot product (double)",
    "VFMATMUL": "dest a b m k n: dest (m*n) = a (m*k) times b (k*n), row by row (double)",
}
#: Kommentare der Klartextform je Sprache (eine Tabelle je Sprache)
_KLARTEXT = {
    "de": {"kopf": "; KAIZEN bitcode v{v} -- {n} Instruktionen, {b} Bytes", "call": "Funktion {z} aufrufen",
           "JMP": "springe nach {z}", "JZ": "springe wenn Top == 0 nach {z}", "JNZ": "springe wenn Top != 0 nach {z}",
           "TRY": "Fehlerbehandlung bei {z}",
           "pushi": "{w} auf den Stack", "load": "Speicher[{w}] laden", "store": "Top nach Speicher[{w}]",
           "register": "Register {name}", "erklaerung": _EXPLAIN},
    "en": {"kopf": "; KAIZEN bitcode v{v} -- {n} instructions, {b} bytes", "call": "call function {z}",
           "JMP": "jump to {z}", "JZ": "jump to {z} if top == 0", "JNZ": "jump to {z} if top != 0",
           "TRY": "error handler at {z}",
           "pushi": "push {w}", "load": "load memory[{w}]", "store": "store top to memory[{w}]",
           "register": "register {name}", "erklaerung": _EXPLAIN_EN},
}


def disassemble_bitcode(bitcode: bytes, *, sprache: str = "de") -> list[str]:
    """Bitcode -> Klartext zur Kontrolle: Marken für Sprungziele (L<idx>) und
    Aufrufziele (F<idx>), je Instruktion Mnemonik mit symbolischem Operanden
    und Kommentar in der Sprache `sprache` (de, en). Die Textform ist VERLUSTFREI:
    `reassemble()` liefert exakt denselben Bitcode zurück (Test); Kommentare
    ab ';' liest es nicht."""
    k = _KLARTEXT[sprache if sprache in _KLARTEXT else "de"]
    program = unpack_bitcode(bitcode)
    from .codec_v6 import validate_program_v6

    parsed = validate_program_v6(program)
    call_targets = {ops[0] for name, ops in parsed if name == "CALL"}
    jump_targets = {ops[0] for name, ops in parsed if name in ("JMP", "JZ", "JNZ", "TRY")} - call_targets
    # die Containerversion steht im Kopf (Magic, Teil, Version); bitcode[1] ist die Teilkennung 0x49 (Befund 15.11.2026)
    version = unpack_container(as_isa(bitcode), expect=PART_ISA).version
    lines: list[str] = [k["kopf"].format(v=version, n=len(parsed), b=len(bitcode))]
    for index, (name, ops) in enumerate(parsed):
        if index in call_targets:
            lines.append(f"F{index}:")
        if index in jump_targets:
            lines.append(f"L{index}:")
        zusatz = (" (FP)" if ops and ops[0] == 0 else " (SP)" if ops and ops[0] == 1 else "")
        if name == "CALL":
            text, note = f"CALL:@F{ops[0]}", k["call"].format(z=f"F{ops[0]}")
        elif name in ("JMP", "JZ", "JNZ", "TRY"):
            label = f"F{ops[0]}" if ops[0] in call_targets else f"L{ops[0]}"
            text, note = f"{name}:@{label}", k[name].format(z=label)
        elif name == "PUSHI":
            text, note = f"PUSHI:{ops[0]}", k["pushi"].format(w=ops[0])
        elif name == "LOAD":
            text, note = f"LOAD:{ops[0]}", k["load"].format(w=ops[0]) + zusatz
        elif name == "STORE":
            text, note = f"STORE:{ops[0]}", k["store"].format(w=ops[0]) + zusatz
        elif name == "PUSHW":
            text, note = f"PUSHW:{ops[0]}", k["pushi"].format(w=ops[0])
        elif name == "APPW":
            text, note = f"APPW:{ops[0]}", k["erklaerung"]["APPW"].replace("w", str(ops[0]))
        elif ops:
            text, note = name + ":" + ":".join(str(o) for o in ops), k["register"].format(name=name)
        else:
            text, note = name, k["erklaerung"].get(name, name)
        lines.append(f"    {text:<16} ; {index:>5}: {note}")
    return lines


def reassemble(lines: list[str]) -> bytes:
    """Klartextform (Ausgabe von `disassemble_bitcode`, auch von Hand
    geändert) -> Bitcode. Kommentare ab ';' werden ignoriert."""
    from .isa_v5 import assemble_v5

    cleaned = []
    for raw in lines:
        text = raw.split(";", 1)[0].strip()
        if text:
            cleaned.append(text)
    return pack_bitcode(assemble_v5(cleaned))


# ------------------------------------------------------------------ Targets
def _semantik_quelltext() -> str:
    """Die normative Semantik als Quelltext für das erzeugte Programm."""
    from .semantik import als_python_quelltext

    return als_python_quelltext("    ")


def compile_bitcode_to_python(bitcode: bytes, *, function_name: str = "kaizen_program") -> str:
    """Bitcode -> Python-Quelltext. Erzeugt eine Funktion, die das Programm
    als Zustandsmaschine (pc-Dispatch) ausführt -- keine Abhängigkeit von
    diesem Paket, reines Standard-Python; Semantik identisch zur VM
    (Rundung zur Null, Fehler als RuntimeError). Registerbefehle (RALLOC
    u. a.) rechnen wie der Register-Pool der VM (Platz, Breite, Sicht);
    ihre zwei Zustandszeilen stehen nur in Programmen, die sie benutzen."""
    from .codec_v6 import validate_program_v6
    from .fremd import mit_kennungen, nutzt_datei

    program = unpack_bitcode(bitcode)
    parsed = mit_kennungen(validate_program_v6(program), "python")   # HOSTCALL: Kennung als Operand (kaizen.fremd/1)
    # Fähigkeit datei (Owner 19.12.2026): nur Programme, die sie benutzen, bekommen den Parameter `dateiwurzel` und die
    # Regeln aus dateizugang.py; jedes andere Programm wird zeichengleich wie bisher erzeugt
    mit_dateien = nutzt_datei(parsed)
    lines = [
        f"def {function_name}(inputs=(), max_steps={10**6}, memory_cells=65536, max_call_depth=4096"
        + (", dateiwurzel=None):" if mit_dateien else "):"),
        "    # Standardbibliothek, INNERHALB der Funktion: der erzeugte Code",
        "    # bleibt damit eine einzelne, kopierbare Funktion ohne",
        "    # Modulkopf -- und ohne jede Abhängigkeit von diesem Paket.",
        "    import math as _math, struct as _struct",
        "    def tdiv(a, b):",
        "        q = abs(a) // abs(b)",
        "        return q if (a >= 0) == (b >= 0) else -q",
        "    # Ein double liegt als IEEE-754-Bitmuster in einer Zelle --",
        "    # die Zelle bleibt damit typfrei, so wie in der VM.",
        "    M64 = (1 << 64) - 1",
        "    M32 = (1 << 32) - 1",
        "    def f2b(v): return int.from_bytes(_struct.pack('<d', v), 'little')",
        "    def b2f(b): return _struct.unpack('<d', (b & M64).to_bytes(8, 'little'))[0]",
        # ADR-0303 Stufe 1: die normative Semantik woertlich, aus
        # `semantik.py`. Kein Nachbau -- ändert sie sich, ändert sich
        # der erzeugte Code mit.
        _semantik_quelltext(),
        "    def s64(v):",
        "        v &= M64",
        "        return v - (1 << 64) if v >> 63 else v",
        "    def s32(v):",
        "        v &= M32",
        "        return v - (1 << 32) if v >> 31 else v",
        "    def sext(v, n):",
        "        m = (1 << n) - 1",
        "        v &= m",
        "        return v - (1 << n) if v >> (n - 1) else v",
        "    # Derselbe schlichte Belegungsplan wie in der VM: Blöcke werden",
        "    # wiederverwendet, aber nicht verschmolzen.",
        "    heap_next, heap_blocks, heap_freed = [16384], {}, {}",
        "    def halloc(size):",
        "        if size <= 0: return 0",
        "        for a, b in list(heap_freed.items()):",
        "            if b >= size:",
        "                del heap_freed[a]; heap_blocks[a] = b; return a",
        "        if heap_next[0] + size > 32768: return 0",
        "        a = heap_next[0]; heap_next[0] += size; heap_blocks[a] = size; return a",
        "    def hfree(a):",
        "        s = heap_blocks.pop(a, None)",
        "        if s is not None: heap_freed[a] = s",
        "    stack, calls, mem, out = [], [], {}, []",
        "    pc, steps, ip = 0, 0, 0",
        "    while True:",
        "        steps += 1",
        "        if steps > max_steps: raise RuntimeError('exceeded max_steps')",
    ]
    if any(name in REGISTERBEFEHLE for name, _ in parsed):
        lines.insert(len(lines) - 5, "    regw, regv = {}, {}   # Register: Platz -> Breite in Bit, Platz -> Wert")
    if mit_dateien:
        from .dateizugang import als_python_quelltext

        lines[len(lines) - 5:len(lines) - 5] = [als_python_quelltext("    "), *_PYTHON_DATEI_SPEICHER]
    namen = {name for name, _ in parsed}
    if namen & set(FELDBEFEHLE):
        lines[len(lines) - 5:len(lines) - 5] = [felder_als_python(), "    def kz_feldfehler(text): raise RuntimeError(text)"]
    mit_try = bool(namen & {"TRY", "ENDTRY", "THROW"})
    if mit_try:
        lines[len(lines) - 5:len(lines) - 5] = _PYTHON_AUSNAHMEN
        lines += ["        oben, tiefe = stack[-8:], len(stack)", "        try:"]
    _python_verteilen(lines, parsed, 0, len(parsed), 1 if mit_try else 0, mit_try)
    if mit_try:
        lines += ["        except RuntimeError as fehler:",
                  "            pc = kz_fangen(str(fehler), oben, tiefe)",
                  "            if pc is None: raise"]
    lines.append("    return {'result': stack[-1] if stack else None, 'output': out, 'steps': steps, 'stack': list(stack)}")
    return "\n".join(lines) + "\n"


#: Ausnahmen im Python-Ziel (nur Programme mit TRY, ENDTRY oder THROW); Regeln: `ausnahmen.py`
_PYTHON_AUSNAHMEN = [
    "    handler = []   # (Ziel, Stapeltiefe, Aufruftiefe)",
    f"    KZ_FANGBAR = {FANGBAR!r}",
    "    def kz_zum_handler(code, tiefe):",
    "        if not handler: raise RuntimeError(f'uncaught THROW {code}')",
    "        ziel, stapeltiefe, aufruftiefe = handler.pop()",
    "        if tiefe < stapeltiefe: raise RuntimeError('stack is below the TRY level')",
    "        del stack[stapeltiefe:]",
    "        del calls[aufruftiefe:]",
    "        stack.append(code)",
    "        return ziel",
    "    def kz_fangen(text, oben, tiefe):",
    "        code = next((c for teil, c in KZ_FANGBAR if teil in text), 0)",
    "        if not code or not handler or tiefe < handler[-1][1]: return None",
    "        stack[tiefe - len(oben):] = oben",
    "        return kz_zum_handler(code, tiefe)",
]
#: Speicherzugang der Fähigkeit datei im Python-Ziel: dieselben Ausdrücke wie LOADB und STOREB
_PYTHON_DATEI_SPEICHER = [
    "    def kz_fehler(text): raise RuntimeError(text)",
    "    def kz_adresse_pruefen(a):",
    "        if not 0 <= a // 8 < memory_cells: raise RuntimeError('address outside memory')",
    "    def kz_bytes_lesen(a, n):",
    "        roh = bytearray()",
    "        for i in range(a, a + n):",
    "            kz_adresse_pruefen(i)",
    "            roh.append(((mem.get(i // 8, 0) & M64) >> ((i % 8) * 8)) & 0xFF)",
    "        return bytes(roh)",
    "    def kz_bytes_schreiben(a, daten):",
    "        for i, b in enumerate(daten, a):",
    "            kz_adresse_pruefen(i)",
    "            sh = (i % 8) * 8",
    "            mem[i // 8] = ((mem.get(i // 8, 0) & M64) & ~(0xFF << sh)) | (b << sh)",
]


def _python_verteilen(lines: list[str], parsed: list[tuple[str, list[int]]], lo: int, hi: int, tiefe: int,
                      fang: bool = False) -> None:
    """ADR-0443: der pc-Verteiler als ausgewogener Baum (`if pc < mitte`) mit Blättern aus höchstens 32 Fällen.
    Vorher eine einzige `elif`-Kette: ab einigen tausend Instruktionen brach Pythons Parser ab ('too complex to
    parse'), und jeder Schritt prüfte im Mittel die Hälfte aller Fälle."""
    einzug = "        " + "    " * tiefe
    if hi - lo <= 32:
        for index in range(lo, hi):
            name, operands = parsed[index]
            lines.append(f"{einzug}{'if' if index == lo else 'elif'} pc == {index}:")
            lines.extend(einzug + "    " + b for b in _python_body(name, operands, index))
            if name == "RET" and fang:
                lines.append(einzug + "    while handler and handler[-1][2] > len(calls): handler.pop()")
        lines.append(f"{einzug}else: raise RuntimeError('program ran past its last instruction without HALT')")
        return
    mitte = (lo + hi) // 2
    lines.append(f"{einzug}if pc < {mitte}:")
    _python_verteilen(lines, parsed, lo, mitte, tiefe + 1, fang)
    lines.append(f"{einzug}else:")
    _python_verteilen(lines, parsed, mitte, hi, tiefe + 1, fang)


def _python_extended(name: str, index: int) -> list[str] | None:
    """Die v6-Instruktionen als Python-Zeilen.

    Getrennt von `_python_body`, damit beim Nachtragen einer Instruktion
    sichtbar ist, ob sie zur Grund-ISA oder zur Erweiterung gehört --
    und damit die Grundfassung lesbar bleibt.
    """
    nxt = f"pc = {index + 1}"
    two = "b = stack.pop(); a = stack.pop()"
    fone = "x = b2f(stack.pop())"
    ftwo = "b = b2f(stack.pop()); a = b2f(stack.pop())"
    table: dict[str, list[str]] = {
        # -- Aufrufe und Stapel ------------------------------------------
        "PICK": ["n = stack.pop()",
                 "if not 0 <= n < len(stack): raise RuntimeError('PICK outside the stack')",
                 "stack.append(stack[-1 - n])"],
        "DEPTH": ["stack.append(len(stack))"],
        "NIP": [two, "stack.append(b)"],
        "TUCK": [two, "stack.extend((b, a, b))"],
        # -- Ganzzahl ------------------------------------------------------
        "ABS": ["stack.append(abs(stack.pop()))"],
        "MIN": [two, "stack.append(min(a, b))"],
        "MAX": [two, "stack.append(max(a, b))"],
        "SAR": [two, "stack.append(a >> b)"],
        "SHRU": [two, "stack.append((a & M64) >> (b & 63))"],
        "ROL": [two, "n = b & 63; u = a & M64",
                "stack.append(((u << n) | (u >> (64 - n))) & M64 if n else u)"],
        "ROR": [two, "n = (64 - (b & 63)) & 63; u = a & M64",
                "stack.append(((u << n) | (u >> (64 - n))) & M64 if n else u)"],
        "DIVU": [two, "a &= M64; b &= M64",
                 "if b == 0: raise RuntimeError('DIVU by zero')", "stack.append(a // b)"],
        "MODU": [two, "a &= M64; b &= M64",
                 "if b == 0: raise RuntimeError('MODU by zero')", "stack.append(a % b)"],
        "LTU": [two, "stack.append(1 if (a & M64) < (b & M64) else 0)"],
        "GTU": [two, "stack.append(1 if (a & M64) > (b & M64) else 0)"],
        "CLZ": ["u = stack.pop() & M64", "stack.append(64 if u == 0 else 64 - u.bit_length())"],
        "POPCNT": ["stack.append(bin(stack.pop() & M64).count('1'))"],
        # -- Gleitkomma ----------------------------------------------------
        "ITOF": ["stack.append(f2b(float(s64(stack.pop()))))"],
        "FTOI": [fone,
                 "if _math.isnan(x) or _math.isinf(x): raise RuntimeError('FTOI on NaN or infinity')",
                 "stack.append(int(x))"],
        "FADD": [ftwo, "stack.append(f2b(a + b))"],
        "FSUB": [ftwo, "stack.append(f2b(a - b))"],
        "FMUL": [ftwo, "stack.append(f2b(a * b))"],
        "FDIV": [ftwo, "if b == 0.0: raise RuntimeError('FDIV by zero')",
                 "stack.append(f2b(a / b))"],
        "FNEG": [fone, "stack.append(f2b(-x))"],
        "FLT": [ftwo, "stack.append(1 if a < b else 0)"],
        "FEQ": [ftwo, "stack.append(1 if a == b else 0)"],
        "FSQRT": [fone, "if x < 0: raise RuntimeError('FSQRT of a negative number')",
                  "stack.append(f2b(_math.sqrt(x)))"],
        "FFLOOR": [fone, "if _math.isnan(x) or _math.isinf(x): raise RuntimeError('FFLOOR on NaN or infinity')",
                   "y = float(_math.floor(x))", "stack.append(f2b(_math.copysign(y, x) if y == 0.0 else y))"],
        "FRINT": [fone, "if _math.isnan(x) or _math.isinf(x): raise RuntimeError('FRINT on NaN or infinity')",
                  "y = float(round(x))", "stack.append(f2b(_math.copysign(y, x) if y == 0.0 else y))"],
        "FABS": [fone, "stack.append(f2b(abs(x)))"],
        "F32DEMOTE": [fone, "try: _struct.pack('<f', x)",
                      "except OverflowError: raise RuntimeError('F32DEMOTE: value too large for float')",
                      "stack.append(f2b(_struct.unpack('<f', _struct.pack('<f', x))[0]))"],
        "F32PROMOTE": [fone, "stack.append(f2b(x))"],
        # -- Speicher ------------------------------------------------------
        "ALLOC": ["stack.append(halloc(stack.pop()))"],
        "FREE": ["hfree(stack.pop())"],
        "MEMCPY": ["ln = stack.pop(); src = stack.pop(); dst = stack.pop()",
                   "if ln < 0: raise RuntimeError('MEMCPY with a negative length')",
                   "for i in range(ln):",
                   "    if not (0 <= dst + i < memory_cells and 0 <= src + i < memory_cells):",
                   "        raise RuntimeError('address outside memory')",
                   "    mem[dst + i] = mem.get(src + i, 0)"],
        "MEMSET": ["ln = stack.pop(); val = stack.pop(); dst = stack.pop()",
                   "if ln < 0: raise RuntimeError('MEMSET with a negative length')",
                   "for i in range(ln):",
                   "    if not 0 <= dst + i < memory_cells: raise RuntimeError('address outside memory')",
                   "    mem[dst + i] = val"],
        "MEMCMP": ["ln = stack.pop(); bb = stack.pop(); aa = stack.pop()",
                   "verdict = 0",
                   "for i in range(max(0, ln)):",
                   "    if not (0 <= aa + i < memory_cells and 0 <= bb + i < memory_cells):",
                   "        raise RuntimeError('address outside memory')",
                   "    x1, y1 = mem.get(aa + i, 0), mem.get(bb + i, 0)",
                   "    if x1 != y1:",
                   "        verdict = -1 if x1 < y1 else 1",
                   "        break",
                   "stack.append(verdict)"],
        # -- Byte-Zugriff --------------------------------------------------
        "LOADB": ["addr = stack.pop()",
                  "if not 0 <= addr // 8 < memory_cells: raise RuntimeError('address outside memory')",
                  "stack.append(((mem.get(addr // 8, 0) & M64) >> ((addr % 8) * 8)) & 0xFF)"],
        "STOREB": ["addr = stack.pop(); val = stack.pop()",
                   "if not 0 <= addr // 8 < memory_cells: raise RuntimeError('address outside memory')",
                   "sh = (addr % 8) * 8",
                   "w = mem.get(addr // 8, 0) & M64",
                   "mem[addr // 8] = (w & ~(0xFF << sh)) | ((val & 0xFF) << sh)"],
        # -- feste Breiten --------------------------------------------------
        "WRAP32": ["stack.append(s32(stack.pop()))"],
        "WRAP64": ["stack.append(s64(stack.pop()))"],
        "SEXT8": ["stack.append(sext(stack.pop(), 8))"],
        "SEXT16": ["stack.append(sext(stack.pop(), 16))"],
        "SEXT32": ["stack.append(sext(stack.pop(), 32))"],
        "ZEXT32": ["stack.append(stack.pop() & M32)"],
        "SHRU32": [two, "stack.append((a & M32) >> (b & 31))"],
        "ROL32": [two, "n = b & 31; u = a & M32",
                  "stack.append(((u << n) | (u >> (32 - n))) & M32 if n else u)"],
        "ROR32": [two, "n = (32 - (b & 31)) & 31; u = a & M32",
                  "stack.append(((u << n) | (u >> (32 - n))) & M32 if n else u)"],
        "DIVU32": [two, "a &= M32; b &= M32",
                   "if b == 0: raise RuntimeError('DIVU32 by zero')", "stack.append(a // b)"],
        "MODU32": [two, "a &= M32; b &= M32",
                   "if b == 0: raise RuntimeError('MODU32 by zero')", "stack.append(a % b)"],
        "LTU32": [two, "stack.append(1 if (a & M32) < (b & M32) else 0)"],
        "GTU32": [two, "stack.append(1 if (a & M32) > (b & M32) else 0)"],
        "CLZ32": ["u = stack.pop() & M32", "stack.append(32 if u == 0 else 32 - u.bit_length())"],
        "POPCNT32": ["stack.append(bin(stack.pop() & M32).count('1'))"],
        # -- Datenparallel: ein Programm, ein Thread; das gemeinsame Feld ist die Eingabeliste --
        "TID": ["stack.append(0)"],
        "INCNT": ["stack.append(len(inputs))"],
        "INAT": ["addr = stack.pop()", "if not (0 <= addr < len(inputs)): raise RuntimeError('INAT outside the field')",
                 "stack.append(int(inputs[addr]))"],
    }
    if name == "CALLI":
        # Der einzige erweiterte Befehl, der den Programmzähler setzt.
        return ["target = stack.pop()",
                "if len(calls) >= max_call_depth: raise RuntimeError('call depth exceeded')",
                f"calls.append({index + 1})", "pc = target"]
    if name == "ENDTRY":
        return ["if not handler: raise RuntimeError('ENDTRY without TRY')", "handler.pop()", nxt]
    if name == "THROW":
        return ["kz_code = s64(stack.pop())", "pc = kz_zum_handler(kz_code, len(stack))"]
    if name in FELDBEFEHLE:
        anzahl = FELDBEFEHLE[name]
        return [f"if len(stack) < {anzahl}: raise RuntimeError('stack underflow')",
                f"vargs = [s64(v) for v in stack[-{anzahl}:]]; del stack[-{anzahl}:]",
                f"steps += feld_rechnen({name!r}, vargs, stack, mem, memory_cells, kz_feldfehler)", nxt]
    body = table.get(name)
    return None if body is None else body + [nxt]


def _python_body(name: str, operands: tuple[int, ...], index: int) -> list[str]:
    nxt = f"pc = {index + 1}"
    two = "b = stack.pop(); a = stack.pop()"
    if name == "HOSTCALL":
        from .fremd import python_zeilen

        return python_zeilen(operands[0], index)
    # ADR-0303 Stufe 1: alles, was eine normative Semantik hat, wird
    # aus `semantik.py` aufgerufen statt hier nachgebaut.
    #
    # Vorher stand hier `stack.append(a + b)` und `stack.append(a << b)`
    # -- unbegrenzte Python-Arithmetik. Gemessen: 29 von 46
    # Instruktionen wichen von der VM ab, `SHL` stuerzte mit
    # MemoryError ab (`1 << 2**64` wäre eine Zahl mit Trillionen Bits).
    from .semantik import TABELLE as _SEM

    simple = {}
    for _name, (_stell, _fn) in _SEM.items():
        if _stell == 2:
            simple[_name] = [two, f"stack.append({_fn.__name__}(a, b))"]
        else:
            simple[_name] = [f"stack.append({_fn.__name__}(stack.pop()))"]

    simple.update({
        "DUP": ["stack.append(stack[-1])"], "POP": ["stack.pop()"],
        "SWAP": [two, "stack.extend((b, a))"], "OVER": ["stack.append(stack[-2])"],
        "ROT": ["a, b, c = stack[-3], stack[-2], stack[-1]", "stack[-3:] = [b, c, a]"],
        "NOP": [],
        "OUT": ["out.append(stack.pop())"],
        "IN": ["if ip >= len(inputs): raise RuntimeError('IN: no more input values')",
               "stack.append(int(inputs[ip])); ip += 1"],
        "LOADI": ["addr = stack.pop()", "if not (0 <= addr < memory_cells): raise RuntimeError('address outside memory')",
                  "stack.append(mem.get(addr, 0))"],
        "STOREI": ["addr = stack.pop()", "if not (0 <= addr < memory_cells): raise RuntimeError('address outside memory')",
                   "mem[addr] = stack.pop()"],
        "RET": ["if not calls: raise RuntimeError('RET without CALL')", "pc = calls.pop()"],
        "HALT": ["break"],
    })
    if name in simple:
        body = list(simple[name])
        if name not in ("RET", "HALT"):
            body.append(nxt)
        return body
    if name in ("PUSHI", "PUSHW"):
        return [f"stack.append({operands[0]})", nxt]
    if name == "APPW":
        return [f"stack.append(s64((stack.pop() << 16) | {operands[0]}))", nxt]
    if name == "TRY":
        return [f"if len(handler) >= {HANDLER_MAX}: raise RuntimeError('too many nested TRY')",
                f"handler.append(({operands[0]}, len(stack), len(calls)))", nxt]
    if name == "LOAD":
        return [f"stack.append(mem.get({operands[0]}, 0))", nxt]
    if name == "STORE":
        return [f"mem[{operands[0]}] = stack.pop()", nxt]
    if name == "JMP":
        return [f"pc = {operands[0]}"]
    if name == "JZ":
        return [f"pc = {operands[0]} if stack.pop() == 0 else {index + 1}"]
    if name == "JNZ":
        return [f"pc = {operands[0]} if stack.pop() != 0 else {index + 1}"]
    extended = _python_extended(name, index)
    if extended is not None:
        return extended
    if name == "CALL":
        return ["if len(calls) >= max_call_depth: raise RuntimeError('call depth exceeded')",
                f"calls.append({index + 1}); pc = {operands[0]}"]
    if name in REGISTERBEFEHLE:
        platz = operands[0]
        frei = f"if {platz} not in regw: raise RuntimeError('{name} on unallocated slot {platz}')"
        if name == "RALLOC":
            return [f"if {platz} in regw: raise RuntimeError('slot {platz} is already allocated -- RFREE it first')",
                    f"regw[{platz}] = {REGISTERBITS[operands[1]]}; regv[{platz}] = 0", nxt]
        if name == "RFREE":
            return [frei, f"del regw[{platz}]; del regv[{platz}]", nxt]
        bits = REGISTERBITS[operands[1]]
        maske = (1 << bits) - 1
        sicht = f"if {bits} > regw[{platz}]: raise RuntimeError('register pool: view width exceeds allocated register width')"
        if name == "RLOAD":
            return [frei, sicht, f"stack.append(regv[{platz}] & {maske})", nxt]
        return [frei, "a = stack.pop()", sicht,
                f"if not (0 <= a <= {maske}): raise RuntimeError('register pool: value does not fit in the view')",
                f"regv[{platz}] = (regv[{platz}] & ~{maske} & ((1 << regw[{platz}]) - 1)) | a", nxt]
    raise KaizenDecodeError(f"python target: unsupported instruction {name!r}")  # pragma: no cover


def run_python_target(bitcode: bytes, *, inputs: list[int] | tuple[int, ...] = (), dateiwurzel: Any = None) -> dict[str, Any]:
    """Python-Target erzeugen, laden und ausführen (für Tests/Vergleich). `dateiwurzel` nur für Programme mit der
    Fähigkeit datei (sonst kennt die erzeugte Funktion den Parameter nicht)."""
    source = compile_bitcode_to_python(bitcode)
    namespace: dict[str, Any] = {}
    exec(compile(source, "<kaizen-python-target>", "exec"), namespace)  # noqa: S102 -- eigener erzeugter Code
    if dateiwurzel is not None:
        return namespace["kaizen_program"](inputs, dateiwurzel=dateiwurzel)
    return namespace["kaizen_program"](inputs)


TARGETS: dict[str, Callable[..., Any]] = {
    "vm": run_bitcode,
    "python": compile_bitcode_to_python,
}


def _register_extra_targets() -> None:
    """ADR-0263: die Ziele aus `targets.py` dazu. Spaet importiert, weil
    jenes Modul `unpack_bitcode` von hier braucht -- ein Import oben wäre
    ein Zirkel."""
    from .targets import EXTRA_TARGETS

    TARGETS.update(EXTRA_TARGETS)


_register_extra_targets()


def compile_bitcode_to(target: str, bitcode: bytes, **kwargs: Any) -> Any:  # noqa: D401
    """Zielstruktur aus Bitcode: "vm" führt aus, "python" liefert Quelltext.
    Weitere Targets (VCA, nativ, JS) kommen als eigene Einträge hier hinzu."""
    if target not in TARGETS:
        raise KaizenDecodeError(f"unknown target {target!r}; known: {sorted(TARGETS)}")
    bitcode = as_isa(bitcode)
    return TARGETS[target](bitcode, **kwargs)


__all__ = ["BITCODE_ISA_VERSION", "BITCODE_MAGIC", "TARGETS", "as_isa", "bitcode_info", "compile_bitcode_to",
           "compile_bitcode_to_python", "disassemble_bitcode", "pack_bitcode", "reassemble", "run_bitcode",
           "run_python_target", "unpack_bitcode"]
