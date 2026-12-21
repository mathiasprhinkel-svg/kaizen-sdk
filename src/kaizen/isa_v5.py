# SPDX-License-Identifier: Apache-2.0
"""KAIZEN v0.5 -- erweiterter Befehlssatz aus den wichtigsten Instruktionen
realer Prozessor- und Stackmaschinen-ISAs (x86/ARM/RISC-V-Grundoperationen,
WebAssembly-/Forth-artige Stackbefehle), plus Assembler mit Sprungmarken.

Die v0.4-Tabelle war vollstaendig gesaettigt (Kraft-Summe 1,0); v0.5 baut
den Präfixbaum neu, in drei Stufen nach ERWARTETER Häufigkeit in
Programmen (die Messung über reale Programme liefert
`instruction_histogram()`):

  3 Bit  "0xx"   : ADD, PUSHI, LOAD, STORE            (4 Codes)
  5 Bit  "10xxx" : SUB, JZ, JMP, CALL, RET, EQ, LT, DUP (8 Codes)
  7 Bit  "11xxxxx": alle übrigen                      (29 von 32 Codes,
                                                        3 frei für Wachstum)

Kraft-Summe 4/8 + 8/32 + 29/128 = 0,9766 < 1 (absichtlich nicht gesaettigt).

Operanden (feste Bitbreiten, in Reihenfolge nach dem Opcode):
  PUSHI:n     8 Bit Immediate 0..255 (größere Werte baut der Compiler
              aus PUSHI/SHL/OR zusammen, negative über NEG)
  LOAD:a / STORE:a      8 Bit absolute Speicheradresse (globale Zellen)
  JMP:t / JZ:t / JNZ:t / CALL:t   16 Bit Instruktionsindex (bis 65535)
  RALLOC:s:w, RLOAD:s:w, RSTORE:s:w, RFREE:s   wie v0.3

Semantik (Stack waechst nach oben, "links" = zuerst gepusht):
  Arithmetik: ADD SUB MUL DIV MOD NEG -- DIV/MOD ganzzahlig, Rundung zur Null
              (C/RISC-V-Semantik), Division durch 0 ist ein Laufzeitfehler
  Bitweise:   AND OR XOR NOT SHL SHR (Ganzzahlen unbegrenzter Breite,
              NOT = bitweises Komplement, SHR arithmetisch)
  Vergleich:  EQ NE LT LE GT GE -> 1/0
  Stack:      DUP POP SWAP OVER ROT (ROT: a b c -> b c a)
  Speicher:   LOAD/STORE absolute Adresse; LOADI/STOREI Adresse vom Stack
              (STOREI: ... wert adresse -> speichert wert)
  Kontrolle:  JMP JZ JNZ (JZ/JNZ verbrauchen den Testwert) CALL RET NOP HALT
  E/A:        IN (nächsten Eingabewert pushen) OUT (Top ausgeben)
"""
from __future__ import annotations

from .isa import BitReader, BitWriter, FormatError, KaizenDecodeError, is_prefix_free, split_operand_v3

OPCODES_V5: dict[str, str] = {
    # 3 Bit
    "ADD": "000", "PUSHI": "001", "LOAD": "010", "STORE": "011",
    # 5 Bit
    "SUB": "10000", "JZ": "10001", "JMP": "10010", "CALL": "10011",
    "RET": "10100", "EQ": "10101", "LT": "10110", "DUP": "10111",
    # 7 Bit
    "POP": "1100000", "SWAP": "1100001", "OVER": "1100010", "ROT": "1100011",
    "MUL": "1100100", "DIV": "1100101", "MOD": "1100110", "NEG": "1100111",
    "AND": "1101000", "OR": "1101001", "XOR": "1101010", "NOT": "1101011",
    "SHL": "1101100", "SHR": "1101101", "NE": "1101110", "LE": "1101111",
    "GT": "1110000", "GE": "1110001", "JNZ": "1110010", "LOADI": "1110011",
    "STOREI": "1110100", "NOP": "1110101", "OUT": "1110110", "IN": "1110111",
    "HALT": "1111000", "RALLOC": "1111001", "RFREE": "1111010", "RLOAD": "1111011",
    "RSTORE": "1111100",
    # "1111101", "1111110", "1111111" bleiben frei
}
if not is_prefix_free(OPCODES_V5):
    raise ValueError("kaizen.OPCODES_V5 is not a valid prefix-free code table")

OPERAND_FIELDS_V5: dict[str, tuple[int, ...]] = {
    "PUSHI": (8,), "LOAD": (8,), "STORE": (8,),
    "JMP": (16,), "JZ": (16,), "JNZ": (16,), "CALL": (16,),
    "RALLOC": (8, 2), "RFREE": (8,), "RLOAD": (8, 2), "RSTORE": (8, 2),
}
JUMP_INSTRUCTIONS_V5: frozenset[str] = frozenset({"JMP", "JZ", "JNZ", "CALL"})
#: alle Befehle mit einem Sprungziel als erstem Operanden, auch der erweiterte `TRY` (Ziel = Fehlerbehandlung, isa_v6)
SPRUNGBEFEHLE: frozenset[str] = JUMP_INSTRUCTIONS_V5 | {"TRY"}
INSTRUCTIONS_V5: tuple[str, ...] = tuple(OPCODES_V5)
_CODE_TO_NAME_V5: dict[str, str] = {code: name for name, code in OPCODES_V5.items()}
_MAX_CODE_LENGTH_V5 = max(len(code) for code in OPCODES_V5.values())
MAX_PROGRAM_LENGTH_V5 = 0xFFFF


def kraft_sum(opcodes: dict[str, str]) -> float:
    return sum(2.0 ** -len(code) for code in opcodes.values())


def split_operand_v5(entry: str) -> tuple[str, tuple[int, ...]]:
    return split_operand_v3(entry)


def assemble_v5(lines: list[str]) -> list[str]:
    """Assembler mit Sprungmarken: eine Zeile "name:" definiert die Marke
    `name` für den Index der NAECHSTEN echten Instruktion; Sprungoperanden
    und `PUSHW` dürfen "@name" statt einer Zahl tragen. Rückgabe: reine v0.5-
    Instruktionsliste (numerische Ziele), wie sie encode/run erwarten."""
    labels: dict[str, int] = {}
    body: list[str] = []
    for raw in lines:
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        if text.endswith(":") and ":" not in text[:-1]:
            name = text[:-1].strip()
            if not name or not (name[0].isalpha() or name[0] == "_"):
                raise KaizenDecodeError(f"invalid label: {raw!r}")
            if name in labels:
                raise KaizenDecodeError(f"duplicate label: {name}")
            labels[name] = len(body)
            continue
        body.append(text)
    out: list[str] = []
    for entry in body:
        name, _, rest = entry.partition(":")
        if (name in SPRUNGBEFEHLE or name == "PUSHW") and rest.startswith("@"):   # PUSHW:@marke: Adresse für CALLI und Sprungtabellen
            target = labels.get(rest[1:])
            if target is None:
                raise KaizenDecodeError(f"unknown label in {entry!r}")
            out.append(f"{name}:{target}")
        else:
            out.append(entry)
    return out


def validate_program_v5(instructions: list[str]) -> list[tuple[str, tuple[int, ...]]]:
    if not instructions:
        raise KaizenDecodeError("a KAIZEN program must contain at least one instruction")
    if len(instructions) > MAX_PROGRAM_LENGTH_V5:
        raise KaizenDecodeError(f"a v0.5 KAIZEN program may contain at most {MAX_PROGRAM_LENGTH_V5} instructions")
    parsed = [split_operand_v5(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenDecodeError("a KAIZEN program must contain at least one HALT")
    for index, (name, operands) in enumerate(parsed):
        if name not in OPCODES_V5:
            raise KaizenDecodeError(f"unknown KAIZEN v0.5 instruction: {name!r}")
        fields = OPERAND_FIELDS_V5.get(name, ())
        if len(operands) != len(fields):
            raise KaizenDecodeError(f"instruction {index} ({instructions[index]!r}): expected {len(fields)} "
                                    f"operand(s), got {len(operands)}")
        for value, width in zip(operands, fields):
            if value >= 2 ** width:
                raise KaizenDecodeError(f"operand {value} for {name!r} does not fit in {width} bits")
        if name in JUMP_INSTRUCTIONS_V5 and not (0 <= operands[0] < len(parsed)):
            raise KaizenDecodeError(f"instruction {index} ({instructions[index]!r}): target {operands[0]} "
                                    f"is out of range for a {len(parsed)}-instruction program")
    return parsed


def encode_program_v5(instructions: list[str]) -> bytes:
    """Bit-Packing der v0.5-ISA: 16-Bit-Instruktionszahl, dann je
    Instruktion Präfixcode + Operandenfelder (siehe OPERAND_FIELDS_V5)."""
    parsed = validate_program_v5(instructions)
    writer = BitWriter()
    for bit_char in format(len(parsed), "016b"):
        writer.write_bit(1 if bit_char == "1" else 0)
    for name, operands in parsed:
        for bit_char in OPCODES_V5[name]:
            writer.write_bit(1 if bit_char == "1" else 0)
        for value, width in zip(operands, OPERAND_FIELDS_V5.get(name, ())):
            for bit_char in format(value, f"0{width}b"):
                writer.write_bit(1 if bit_char == "1" else 0)
    return writer.finish()


def decode_program_v5(data: bytes) -> list[str]:
    reader = BitReader(data)

    def read_bits(count: int) -> int:
        value = 0
        for _ in range(count):
            try:
                bit = reader.read_bit()
            except FormatError as error:
                raise KaizenDecodeError(f"truncated KAIZEN v0.5 bitstream: {error}") from error
            value = (value << 1) | bit
        return value

    count = read_bits(16)
    instructions: list[str] = []
    for _ in range(count):
        candidate = ""
        name = None
        while name is None:
            candidate += "1" if read_bits(1) else "0"
            name = _CODE_TO_NAME_V5.get(candidate)
            if name is None and len(candidate) > _MAX_CODE_LENGTH_V5:
                raise KaizenDecodeError(f"no known KAIZEN v0.5 instruction matches bit pattern {candidate!r}")
        fields = OPERAND_FIELDS_V5.get(name, ())
        if not fields:
            instructions.append(name)
        else:
            instructions.append(name + ":" + ":".join(str(read_bits(width)) for width in fields))
    return instructions


def program_bits_v5(instructions: list[str]) -> int:
    """Exakte Bitlänge eines Programms (ohne Byte-Padding) -- für Messungen."""
    parsed = validate_program_v5(instructions)
    return 16 + sum(len(OPCODES_V5[name]) + sum(OPERAND_FIELDS_V5.get(name, ())) for name, _ in parsed)


def instruction_histogram(instructions: list[str]) -> dict[str, int]:
    """Häufigkeit je Opcode -- die Datengrundlage, mit der die Codelängen
    später aus REALEN Programmen statt aus Annahmen abgeleitet werden."""
    counts: dict[str, int] = {}
    for name, _ in validate_program_v5(instructions):
        counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
