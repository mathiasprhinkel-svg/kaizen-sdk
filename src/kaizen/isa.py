# SPDX-License-Identifier: Apache-2.0
"""KAIZen v0.1 -- Instruktionstabelle + bitebenen-Kodierung.

Owner-Idee (2026-09-13): "in einem byte 256 befehle hinterlegen die
theoretisch je 1 bit breit sind" -- ein Byte spannt den theoretischen
Adressraum auf (256 mögliche Opcodes), aber die tatsächliche Bitbreite
pro Instruktion ist variabel (Präfix-Code, wie Huffman): häufige
Instruktionen sind kürzer, seltene länger. v0.1 nutzt 6 der bis zu 256
möglichen Opcode-Plätze -- die Codetabelle wächst mit jeder neuen
Instruktion, muss aber bei jeder Erweiterung wieder präfixfrei sein
(siehe `is_prefix_free`).

Bit-I/O nutzt bewusst `zenith.udisco._bits.BitWriter/BitReader` --
dieselbe, bereits real getestete Bit-Packing-Grundlage wie UDS7s eigene
Entropie-Codecs (`udisco/entropy/rice.py` u. a.), statt einer neuen
Implementierung derselben Sache."""
from __future__ import annotations

from ._basis import BitReader, BitWriter, FormatError


class KaizenDecodeError(ValueError):
    """Ein Bitmuster/eine Instruktionsliste ist kein gültiges KAIZen-Programm."""


# Kanonische v0.1-Codetabelle, von Hand zugewiesen (noch keine reale
# Häufigkeitsstatistik über echte KAIZen-Programme, siehe ADR-0085) --
# ADD bekommt bewusst den 1-Bit-Code, da Arithmetik im Rechenkern am
# häufigsten erwartet wird. Kraft-Summe: 1/2 + 1/4 + 4*(1/16) = 1.0
# (vollständig, kein verschwendeter Codeplatz, keine Mehrdeutigkeit).
OPCODES: dict[str, str] = {
    "ADD": "0",
    "PUSH1": "10",
    "PUSH0": "1100",
    "DUP": "1101",
    "POP": "1110",
    "HALT": "1111",
}


def is_prefix_free(codes: dict[str, str]) -> bool:
    """Kein Code darf ein Präfix eines anderen sein -- sonst wäre die
    Bitfolge nicht eindeutig dekodierbar. Real geprüft, nicht angenommen."""
    values = list(codes.values())
    for index, code_a in enumerate(values):
        for code_b in values[index + 1 :]:
            if code_a == code_b:
                return False
            shorter, longer = (code_a, code_b) if len(code_a) <= len(code_b) else (code_b, code_a)
            if longer.startswith(shorter):
                return False
    return True


if not is_prefix_free(OPCODES):
    raise ValueError("zenith.kaizen.OPCODES is not a valid prefix-free code table")

INSTRUCTIONS: tuple[str, ...] = tuple(OPCODES)
_CODE_TO_NAME: dict[str, str] = {code: name for name, code in OPCODES.items()}
_MAX_CODE_LENGTH = max(len(code) for code in OPCODES.values())

# -- KAIZen v0.2: Kontrollfluss (ADR-0103) ----------------------------------
#
# Owner-Auftrag "stetig weiter aufbauen" -- v0.1s Tabelle war mit Kraft-Summe
# 1.0 vollstaendig gesaettigt (kein Platz für neue Opcodes ohne Neubau).
# v0.2 baut die Tabelle deshalb neu auf: ADD/PUSH1 bleiben kurz (weiterhin
# die im Rechenkern erwartet häufigsten Operationen), alle 6 übrigen
# Symbole (die 4 bestehenden strukturellen Befehle + die 2 neuen
# Sprungbefehle) bekommen einheitlich 5-Bit-Codes -- wieder ohne echte
# Häufigkeitsstatistik über echte KAIZen-Programme, deshalb bewusst
# gleich behandelt statt geraten. Kraft-Summe 1/2 + 1/4 + 6*(1/32) =
# 0.9375 < 1 -- diesmal ABSICHTLICH nicht gesaettigt: 2 Bitmuster
# ("11110", "11111") bleiben frei für kuenftiges Wachstum, statt bei der
# nächsten Erweiterung wieder die ganze Tabelle umbauen zu müssen.
OPCODES_V2: dict[str, str] = {
    "ADD": "0",
    "PUSH1": "10",
    "PUSH0": "11000",
    "DUP": "11001",
    "POP": "11010",
    "HALT": "11011",
    "JMP": "11100",
    "JZ": "11101",
}
if not is_prefix_free(OPCODES_V2):
    raise ValueError("zenith.kaizen.OPCODES_V2 is not a valid prefix-free code table")

# JMP/JZ tragen ein echtes Sprungziel als vorzeichenlose 8-Bit-Ganzzahl
# (absoluter Instruktionsindex, 0..255) direkt im Bitstrom NACH dem
# Präfix-Code -- kein Symbol im Sinn des Präfix-Codes selbst, sondern
# rohe, feste Nutzlast-Bits (dieselbe Idee wie ein Opcode mit Operand in
# jeder realen ISA). 8 Bit erlauben Programme bis 256 Instruktionen,
# großzuegig genug für diese frühe Ausbaustufe.
OPERAND_BITS: dict[str, int] = {"JMP": 8, "JZ": 8}

INSTRUCTIONS_V2: tuple[str, ...] = tuple(OPCODES_V2)
_CODE_TO_NAME_V2: dict[str, str] = {code: name for name, code in OPCODES_V2.items()}
_MAX_CODE_LENGTH_V2 = max(len(code) for code in OPCODES_V2.values())


def split_operand(entry: str) -> tuple[str, int | None]:
    """Zerlegt ein v0.2-Instruktions-Element in (Name, Operand). Reine
    Symbole ("ADD") liefern `(name, None)`; Operand-Instruktionen im
    Format "JMP:5" liefern `("JMP", 5)`. Ein ungültiges Format ist ein
    echter Fehler, kein stiller Rateversuch."""
    if ":" not in entry:
        return entry, None
    name, _, raw_operand = entry.partition(":")
    try:
        operand = int(raw_operand, 10)
    except ValueError as error:
        raise KaizenDecodeError(f"invalid operand in {entry!r}: {error}") from error
    if operand < 0:
        raise KaizenDecodeError(f"operand must be non-negative: {entry!r}")
    return name, operand


def encode_program_v2(instructions: list[str]) -> bytes:
    """Bit-Packing für die v0.2-ISA (Kontrollfluss). Anders als v0.1 MUSS
    `HALT` nicht mehr die letzte Instruktion sein -- echte Sprungziele
    können `HALT` an beliebiger Stelle erreichbar machen, während
    Instruktionen danach im Programmtext trotzdem noch real ausgeführt
    werden können (z. B. ein Rückwärtssprung-Ziel). Mindestens EIN
    `HALT` muss trotzdem irgendwo vorkommen -- ein Programm ohne jeden
    Halt wäre unehrlich (nie plant es, anzuhalten). Format: 16-Bit
    Instruktionszahl, dann je Instruktion Präfix-Code + optionale
    Operanden-Bits."""
    if not instructions:
        raise KaizenDecodeError("a KAIZen program must contain at least one instruction")
    if len(instructions) > 0xFFFF:
        raise KaizenDecodeError("a v0.2 KAIZen program may contain at most 65535 instructions")

    parsed = [split_operand(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenDecodeError("a KAIZen program must contain at least one HALT")
    for index, (name, operand) in enumerate(parsed):
        if name in OPERAND_BITS and operand is not None and not (0 <= operand < len(parsed)):
            raise KaizenDecodeError(
                f"instruction {index} ({instructions[index]!r}): jump target {operand} "
                f"is out of range for a {len(parsed)}-instruction program"
            )

    writer = BitWriter()
    for bit_char in format(len(instructions), "016b"):
        writer.write_bit(1 if bit_char == "1" else 0)
    for index, (name, operand) in enumerate(parsed):
        code = OPCODES_V2.get(name)
        if code is None:
            raise KaizenDecodeError(f"unknown KAIZen v0.2 instruction: {name!r}")
        operand_width = OPERAND_BITS.get(name)
        if operand_width is None:
            if operand is not None:
                raise KaizenDecodeError(f"instruction {name!r} does not take an operand: {instructions[index]!r}")
        else:
            if operand is None:
                raise KaizenDecodeError(f"instruction {name!r} requires an operand, e.g. {name}:0")
            if operand >= 2**operand_width:
                raise KaizenDecodeError(
                    f"operand {operand} for {name!r} does not fit in {operand_width} bits"
                )
        for bit_char in code:
            writer.write_bit(1 if bit_char == "1" else 0)
        if operand_width is not None:
            for bit_char in format(operand, f"0{operand_width}b"):
                writer.write_bit(1 if bit_char == "1" else 0)
    return writer.finish()


def decode_program_v2(data: bytes) -> list[str]:
    """Gegenstück zu `encode_program_v2`: liest zuerst die reale
    Instruktionszahl (16 Bit), dann genau so viele Instruktionen --
    KEIN HALT-als-Terminator-Stopp wie in v0.1 (bei Kontrollfluss kann
    echter Programmtext nach einem textuell frühen HALT stehen, z. B.
    ein Rückwärtssprung-Ziel)."""
    reader = BitReader(data)

    def read_bits(count: int) -> int:
        value = 0
        for _ in range(count):
            try:
                bit = reader.read_bit()
            except FormatError as error:
                raise KaizenDecodeError(f"truncated KAIZen v0.2 bitstream: {error}") from error
            value = (value << 1) | bit
        return value

    count = read_bits(16)
    instructions: list[str] = []
    for _ in range(count):
        candidate = ""
        name = None
        while name is None:
            bit = read_bits(1)
            candidate += "1" if bit else "0"
            name = _CODE_TO_NAME_V2.get(candidate)
            if name is None and len(candidate) > _MAX_CODE_LENGTH_V2:
                raise KaizenDecodeError(f"no known KAIZen v0.2 instruction matches bit pattern {candidate!r}")
        operand_width = OPERAND_BITS.get(name)
        if operand_width is None:
            instructions.append(name)
        else:
            operand = read_bits(operand_width)
            instructions.append(f"{name}:{operand}")
    return instructions


# -- KAIZen v0.3: Speicherzellen/Register (ADR-0104) ------------------------
#
# Owner-Plan (`docs/KAIZEN_LANG_PLAN.md`): gestaffelter Breitenzugriff wie
# x86 (AL/AX/EAX-Prinzip) -- eine physische Speicherzelle, mehrere benannte
# Sichten unterschiedlicher Breite darauf, statt einer eigenen Opcode-
# Familie pro Breite. Register selbst sind dynamisch (siehe
# `zenith.kaizen.registers.RegisterPool`, FREE/BUSY wie `vca.blocks.
# BlockPool`) -- isa.py kennt den Pool NICHT, nur rohe Bits (Slot-Index +
# 2-Bit-Breitencode); die Poolsemantik lebt allein in interpreter.py.
#
# v0.2s beide freien 5-Bit-Codes ("11110"/"11111") reichten für 4 neue
# Opcodes (RALLOC/RFREE/RLOAD/RSTORE) nicht aus -- echte, minimale
# Präfixbaum-Erweiterung: "11110" wird selbst zum neuen 5-Bit-Präfix,
# darunter 4 gleich lange 7-Bit-Codes (2 zusaetzliche Bits = 4 Blaetter,
# vollstaendig genutzt, kein Rest). "11111" bleibt UNVERAENDERT als
# einziger noch freier 5-Bit-Code für kuenftiges Wachstum. Kraft-Summe:
# 1/2 + 1/4 + 6*(1/32) + 4*(1/128) = 31/32 = 0.96875 < 1.
OPCODES_V3: dict[str, str] = {
    "ADD": "0",
    "PUSH1": "10",
    "PUSH0": "11000",
    "DUP": "11001",
    "POP": "11010",
    "HALT": "11011",
    "JMP": "11100",
    "JZ": "11101",
    "RALLOC": "1111000",
    "RFREE": "1111001",
    "RLOAD": "1111010",
    "RSTORE": "1111011",
}
if not is_prefix_free(OPCODES_V3):
    raise ValueError("zenith.kaizen.OPCODES_V3 is not a valid prefix-free code table")

# Jedes Feld ist ein eigenes Bit-Segment im Bitstrom, in Reihenfolge.
# RALLOC/RLOAD/RSTORE tragen (Slot, Breite): 8 Bit Slot-Index (bis zu 256
# gleichzeitig belegte logische Slots, siehe interpreter.py), 2 Bit
# Breitencode (BIT/BYTE/WORD/DWORD, siehe registers.WIDTH_CODE). RFREE
# braucht nur den Slot. JMP/JZ bleiben wie in v0.2 (ein 8-Bit-Feld).
OPERAND_FIELDS_V3: dict[str, tuple[int, ...]] = {
    "JMP": (8,),
    "JZ": (8,),
    "RALLOC": (8, 2),
    "RFREE": (8,),
    "RLOAD": (8, 2),
    "RSTORE": (8, 2),
}

INSTRUCTIONS_V3: tuple[str, ...] = tuple(OPCODES_V3)
_CODE_TO_NAME_V3: dict[str, str] = {code: name for name, code in OPCODES_V3.items()}
_MAX_CODE_LENGTH_V3 = max(len(code) for code in OPCODES_V3.values())


def split_operand_v3(entry: str) -> tuple[str, tuple[int, ...]]:
    """Verallgemeinerung von `split_operand()` für mehrere Operanden-
    Felder ("RALLOC:3:2" -> ("RALLOC", (3, 2))). Ein reines Symbol ohne
    ":" liefert ein leeres Tupel."""
    if ":" not in entry:
        return entry, ()
    parts = entry.split(":")
    name = parts[0]
    values: list[int] = []
    for raw in parts[1:]:
        try:
            value = int(raw, 10)
        except ValueError as error:
            raise KaizenDecodeError(f"invalid operand in {entry!r}: {error}") from error
        if value < 0:
            raise KaizenDecodeError(f"operand must be non-negative: {entry!r}")
        values.append(value)
    return name, tuple(values)


def encode_program_v3(instructions: list[str]) -> bytes:
    """Bit-Packing für die v0.3-ISA (Speicherzellen/Register). Gleiches
    Rahmenformat wie v0.2 (16-Bit-Instruktionszahl-Header, kein HALT-als-
    Terminator), aber Instruktionen können jetzt MEHRERE Operandenfelder
    hintereinander tragen (siehe `OPERAND_FIELDS_V3`)."""
    if not instructions:
        raise KaizenDecodeError("a KAIZen program must contain at least one instruction")
    if len(instructions) > 0xFFFF:
        raise KaizenDecodeError("a v0.3 KAIZen program may contain at most 65535 instructions")

    parsed = [split_operand_v3(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenDecodeError("a KAIZen program must contain at least one HALT")
    for index, (name, operands) in enumerate(parsed):
        if name in ("JMP", "JZ") and operands and not (0 <= operands[0] < len(parsed)):
            raise KaizenDecodeError(
                f"instruction {index} ({instructions[index]!r}): jump target {operands[0]} "
                f"is out of range for a {len(parsed)}-instruction program"
            )

    writer = BitWriter()
    for bit_char in format(len(instructions), "016b"):
        writer.write_bit(1 if bit_char == "1" else 0)
    for index, (name, operands) in enumerate(parsed):
        code = OPCODES_V3.get(name)
        if code is None:
            raise KaizenDecodeError(f"unknown KAIZen v0.3 instruction: {name!r}")
        fields = OPERAND_FIELDS_V3.get(name, ())
        if len(operands) != len(fields):
            raise KaizenDecodeError(
                f"instruction {index} ({instructions[index]!r}): expected {len(fields)} "
                f"operand(s), got {len(operands)}"
            )
        for bit_char in code:
            writer.write_bit(1 if bit_char == "1" else 0)
        for value, field_width in zip(operands, fields):
            if value >= 2**field_width:
                raise KaizenDecodeError(
                    f"operand {value} for {name!r} does not fit in {field_width} bits"
                )
            for bit_char in format(value, f"0{field_width}b"):
                writer.write_bit(1 if bit_char == "1" else 0)
    return writer.finish()


def decode_program_v3(data: bytes) -> list[str]:
    """Gegenstück zu `encode_program_v3`: liest die Instruktionszahl (16
    Bit), dann je Instruktion ihren Präfix-Code und -- falls vorhanden --
    ihre Operandenfelder in derselben Reihenfolge wie beim Encoding."""
    reader = BitReader(data)

    def read_bits(count: int) -> int:
        value = 0
        for _ in range(count):
            try:
                bit = reader.read_bit()
            except FormatError as error:
                raise KaizenDecodeError(f"truncated KAIZen v0.3 bitstream: {error}") from error
            value = (value << 1) | bit
        return value

    count = read_bits(16)
    instructions: list[str] = []
    for _ in range(count):
        candidate = ""
        name = None
        while name is None:
            bit = read_bits(1)
            candidate += "1" if bit else "0"
            name = _CODE_TO_NAME_V3.get(candidate)
            if name is None and len(candidate) > _MAX_CODE_LENGTH_V3:
                raise KaizenDecodeError(f"no known KAIZen v0.3 instruction matches bit pattern {candidate!r}")
        fields = OPERAND_FIELDS_V3.get(name, ())
        if not fields:
            instructions.append(name)
        else:
            values = [str(read_bits(width)) for width in fields]
            instructions.append(name + ":" + ":".join(values))
    return instructions


def encode_program(instructions: list[str], *, opcodes: dict[str, str] = OPCODES) -> bytes:
    """Reales Bit-Packing über `BitWriter` -- jede Instruktion nur so
    breit wie ihr Präfix-Code, nicht byte-ausgerichtet. Jedes Programm
    muss mit genau einem abschließenden `HALT` enden (Terminator, siehe
    `decode_program`). `opcodes` ist überschreibbar für Tests/spätere
    ISA-Erweiterungsstufen, die (noch) nicht die Standardtabelle nutzen."""
    if not instructions:
        raise KaizenDecodeError("a KAIZen program must contain at least one instruction")
    if instructions[-1] != "HALT":
        raise KaizenDecodeError("a KAIZen program must end with HALT")
    if "HALT" in instructions[:-1]:
        raise KaizenDecodeError("HALT may only appear as the final instruction")

    writer = BitWriter()
    for name in instructions:
        code = opcodes.get(name)
        if code is None:
            raise KaizenDecodeError(f"unknown KAIZen instruction: {name!r}")
        for bit_char in code:
            writer.write_bit(1 if bit_char == "1" else 0)
    return writer.finish()


# -- KAIZen v0.4: Subtraktion (ADR-0215, Owner-Auftrag "4.4 erledigen") -----
#
# Reale, bereits vom Projekt selbst dokumentierte Luecke (interpreter.py,
# `run_v2`s Docstring; `KAIZEN_LANG_PLAN.md`, Schritt 2): v0.1-v0.3 haben
# keine Subtraktion/keinen Vergleichsoperator ausser "== 0" -- ein echter,
# herunterzählender Schleifenzähler ist mit reiner Addition nicht baubar,
# obwohl v0.2 bereits Kontrollfluss (JMP/JZ) und v0.3 bereits Register hat.
# "11111" ist der letzte noch freie 5-Bit-Code aus v0.3 (siehe dortigen
# Kommentar) -- SUB bekommt ihn direkt als eigenen Opcode, keine weitere
# Baumteilung noetig (nur EIN neuer Opcode, kein Operand, wie ADD). Kraft-
# Summe: 1/2 + 1/4 + 6*(1/32) + 4*(1/128) + 1/32 = 32/32 = 1.0 -- die
# Tabelle ist damit VOLLSTAENDIG gesaettigt (kein Platz mehr in dieser
# Baumtiefe für kuenftiges Wachstum ohne erneuten Tabellenumbau, gleiche
# Lage wie v0.1 vor v0.2).
OPCODES_V4: dict[str, str] = {**OPCODES_V3, "SUB": "11111"}
if not is_prefix_free(OPCODES_V4):
    raise ValueError("zenith.kaizen.OPCODES_V4 is not a valid prefix-free code table")

# SUB braucht wie ADD keinen Operanden -- nur zwei Stack-Werte.
OPERAND_FIELDS_V4: dict[str, tuple[int, ...]] = dict(OPERAND_FIELDS_V3)

INSTRUCTIONS_V4: tuple[str, ...] = tuple(OPCODES_V4)
_CODE_TO_NAME_V4: dict[str, str] = {code: name for name, code in OPCODES_V4.items()}
_MAX_CODE_LENGTH_V4 = max(len(code) for code in OPCODES_V4.values())


def split_operand_v4(entry: str) -> tuple[str, tuple[int, ...]]:
    """Identisches Format zu `split_operand_v3` (kein neues Operanden-
    Schema in v0.4) -- eigene Funktion nur zur Konsistenz mit dem
    Namensmuster der anderen Ausbaustufen."""
    return split_operand_v3(entry)


def encode_program_v4(instructions: list[str]) -> bytes:
    """Bit-Packing für die v0.4-ISA (Subtraktion). Gleiches Rahmenformat
    wie v0.3 (16-Bit-Instruktionszahl-Header, kein HALT-als-Terminator,
    mehrere Operandenfelder pro Instruktion möglich)."""
    if not instructions:
        raise KaizenDecodeError("a KAIZen program must contain at least one instruction")
    if len(instructions) > 0xFFFF:
        raise KaizenDecodeError("a v0.4 KAIZen program may contain at most 65535 instructions")

    parsed = [split_operand_v4(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenDecodeError("a KAIZen program must contain at least one HALT")
    for index, (name, operands) in enumerate(parsed):
        if name in ("JMP", "JZ") and operands and not (0 <= operands[0] < len(parsed)):
            raise KaizenDecodeError(
                f"instruction {index} ({instructions[index]!r}): jump target {operands[0]} "
                f"is out of range for a {len(parsed)}-instruction program"
            )

    writer = BitWriter()
    for bit_char in format(len(instructions), "016b"):
        writer.write_bit(1 if bit_char == "1" else 0)
    for index, (name, operands) in enumerate(parsed):
        code = OPCODES_V4.get(name)
        if code is None:
            raise KaizenDecodeError(f"unknown KAIZen v0.4 instruction: {name!r}")
        fields = OPERAND_FIELDS_V4.get(name, ())
        if len(operands) != len(fields):
            raise KaizenDecodeError(
                f"instruction {index} ({instructions[index]!r}): expected {len(fields)} "
                f"operand(s), got {len(operands)}"
            )
        for bit_char in code:
            writer.write_bit(1 if bit_char == "1" else 0)
        for value, field_width in zip(operands, fields):
            if value >= 2**field_width:
                raise KaizenDecodeError(
                    f"operand {value} for {name!r} does not fit in {field_width} bits"
                )
            for bit_char in format(value, f"0{field_width}b"):
                writer.write_bit(1 if bit_char == "1" else 0)
    return writer.finish()


def decode_program_v4(data: bytes) -> list[str]:
    """Gegenstück zu `encode_program_v4`: liest die Instruktionszahl (16
    Bit), dann je Instruktion ihren Präfix-Code und -- falls vorhanden --
    ihre Operandenfelder in derselben Reihenfolge wie beim Encoding."""
    reader = BitReader(data)

    def read_bits(count: int) -> int:
        value = 0
        for _ in range(count):
            try:
                bit = reader.read_bit()
            except FormatError as error:
                raise KaizenDecodeError(f"truncated KAIZen v0.4 bitstream: {error}") from error
            value = (value << 1) | bit
        return value

    count = read_bits(16)
    instructions: list[str] = []
    for _ in range(count):
        candidate = ""
        name = None
        while name is None:
            bit = read_bits(1)
            candidate += "1" if bit else "0"
            name = _CODE_TO_NAME_V4.get(candidate)
            if name is None and len(candidate) > _MAX_CODE_LENGTH_V4:
                raise KaizenDecodeError(f"no known KAIZen v0.4 instruction matches bit pattern {candidate!r}")
        fields = OPERAND_FIELDS_V4.get(name, ())
        if not fields:
            instructions.append(name)
        else:
            values = [str(read_bits(width)) for width in fields]
            instructions.append(name + ":" + ":".join(values))
    return instructions


def decode_program(data: bytes, *, opcodes: dict[str, str] = OPCODES) -> list[str]:
    """Greedy Präfix-Dekodierung, korrekt und eindeutig, solange `opcodes`
    präfixfrei ist (siehe `is_prefix_free`). Stoppt beim ersten dekodierten
    `HALT` -- Padding-Nullbits aus `BitWriter.finish()` danach werden nie
    gelesen, müssen also nicht gesondert behandelt werden. Ein
    unvollständiges (aber präfixfreies) `opcodes` kann echte, unbelegte
    Bitmuster enthalten -- das wird real erkannt, nicht geraten."""
    code_to_name = _CODE_TO_NAME if opcodes is OPCODES else {code: name for name, code in opcodes.items()}
    max_length = _MAX_CODE_LENGTH if opcodes is OPCODES else max(len(code) for code in opcodes.values())

    reader = BitReader(data)
    instructions: list[str] = []
    candidate = ""
    while True:
        try:
            bit = reader.read_bit()
        except FormatError as error:
            raise KaizenDecodeError(f"truncated KAIZen bitstream: {error}") from error
        candidate += "1" if bit else "0"

        name = code_to_name.get(candidate)
        if name is not None:
            instructions.append(name)
            if name == "HALT":
                return instructions
            candidate = ""
            continue

        if len(candidate) > max_length:
            raise KaizenDecodeError(f"no known KAIZen instruction matches bit pattern {candidate!r}")
