# SPDX-License-Identifier: Apache-2.0
"""Kodierung und Ausführung der KAIZEN-ISA v0.6 (Escape-Erweiterung).

Bewusst ein **eigenes Modul** neben `isa_v5.py`/`interpreter_v5.py`: die
v5-Dateien bleiben unverändert, damit ein v5-Programm nachweislich
denselben Weg nimmt wie vorher. v6 baut darauf auf, statt sie zu
ersetzen.

Ein v6-Strom ist ein v5-Strom, in dem zusaetzlich der Escape-Code
`1111111` auftreten darf; danach benennen 8 Bit eine der erweiterten
Instruktionen. Ein Programm ohne erweiterte Instruktionen ist **bitgleich**
mit seiner v5-Kodierung -- ein Test hält das fest.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .isa import BitReader, BitWriter, FormatError, KaizenDecodeError
from .isa_v5 import (
    MAX_PROGRAM_LENGTH_V5,
    OPCODES_V5,
    SPRUNGBEFEHLE,
    split_operand_v5,
)
from .ausnahmen import HANDLER_MAX, fehlercode
from .felder import FELDBEFEHLE, feld_rechnen
from .registers import CODE_WIDTH, DEFAULT_REGISTER_CAPACITY, RegisterPool, RegisterPoolError
from .semantik import (  # ADR-0303 Stufe 1
    KaizenSemantikFehler, TABELLE as SEMANTIK_TABELLE,
    anwenden as semantik_anwenden)
from .isa_v6 import (
    EXT_BY_CODE,
    EXT_OPCODES,
    EXT_OPERAND_BITS,
    EXT_PREFIX,
    MASK32,
    MASK64,
    bits_to_float,
    demote_to_float32,
    float_to_bits,
    operand_fields,
    sign_extend,
    to_signed32,
    to_signed64,
    to_unsigned32,
    to_unsigned64,
)

_CODE_TO_NAME_V5 = {code: name for name, code in OPCODES_V5.items()}
_MAX_CODE_LENGTH_V5 = max(len(code) for code in OPCODES_V5.values())

#: Der Heap liegt unterhalb der Felder und oberhalb der Aufrufrahmen.
#: Ein eigener Bereich, damit `ALLOC` nichts überschreibt, was der
#: Compiler schon vergeben hat.
HEAP_BASE = 16384
HEAP_TOP = 32768


def validate_program_v6(instructions: list[str]) -> list[tuple[str, tuple[int, ...]]]:
    """Wie `validate_program_v5`, aber erweiterte Instruktionen sind erlaubt."""
    if not instructions:
        raise KaizenDecodeError("a KAIZEN program must contain at least one instruction")
    if len(instructions) > MAX_PROGRAM_LENGTH_V5:
        raise KaizenDecodeError(f"a KAIZEN program may contain at most {MAX_PROGRAM_LENGTH_V5} instructions")
    parsed = [split_operand_v5(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenDecodeError("a KAIZEN program must contain at least one HALT")
    for index, (name, operands) in enumerate(parsed):
        known = name in OPCODES_V5 or name in EXT_OPCODES
        if not known:
            raise KaizenDecodeError(f"unknown KAIZEN v0.6 instruction: {name!r}")
        fields = operand_fields(name)
        if len(operands) != len(fields):
            raise KaizenDecodeError(f"instruction {index} ({instructions[index]!r}): expected "
                                    f"{len(fields)} operand(s), got {len(operands)}")
        for value, width in zip(operands, fields):
            if value >= 2 ** width:
                raise KaizenDecodeError(f"operand {value} for {name!r} does not fit in {width} bits")
        if name in SPRUNGBEFEHLE and not (0 <= operands[0] < len(parsed)):
            raise KaizenDecodeError(f"instruction {index} ({instructions[index]!r}): target "
                                    f"{operands[0]} is out of range for a {len(parsed)}-instruction program")
    return parsed


def encode_program_v6(instructions: list[str]) -> bytes:
    parsed = validate_program_v6(instructions)
    writer = BitWriter()
    for bit_char in format(len(parsed), "016b"):
        writer.write_bit(1 if bit_char == "1" else 0)
    for name, operands in parsed:
        if name in EXT_OPCODES:
            bits = EXT_PREFIX + format(EXT_OPCODES[name], f"0{EXT_OPERAND_BITS}b")
        else:
            bits = OPCODES_V5[name]
        for bit_char in bits:
            writer.write_bit(1 if bit_char == "1" else 0)
        for value, width in zip(operands, operand_fields(name)):
            for bit_char in format(value, f"0{width}b"):
                writer.write_bit(1 if bit_char == "1" else 0)
    return writer.finish()


def decode_program_v6(data: bytes) -> list[str]:
    reader = BitReader(data)

    def read_bits(count: int) -> int:
        value = 0
        for _ in range(count):
            try:
                bit = reader.read_bit()
            except FormatError as error:
                raise KaizenDecodeError(f"truncated KAIZEN v0.6 bitstream: {error}") from error
            value = (value << 1) | bit
        return value

    count = read_bits(16)
    out: list[str] = []
    for _ in range(count):
        candidate = ""
        name: str | None = None
        while name is None:
            candidate += "1" if read_bits(1) else "0"
            if candidate == EXT_PREFIX:
                code = read_bits(EXT_OPERAND_BITS)
                name = EXT_BY_CODE.get(code)
                if name is None:
                    raise KaizenDecodeError(
                        f"unknown KAIZEN v0.6 extended instruction 0x{code:02X} "
                        f"(the escape prefix was read, so the stream is v6)")
                break
            name = _CODE_TO_NAME_V5.get(candidate)
            if name is None and len(candidate) > _MAX_CODE_LENGTH_V5:
                raise KaizenDecodeError(f"no known KAIZEN instruction matches bit pattern {candidate!r}")
        fields = operand_fields(name)
        out.append(name if not fields else name + ":" + ":".join(str(read_bits(w)) for w in fields))
    return out


def program_uses_extensions(instructions: list[str]) -> bool:
    return any(split_operand_v5(entry)[0] in EXT_OPCODES for entry in instructions)


# --------------------------------------------------------------------------- #
# Ausführung
# --------------------------------------------------------------------------- #
@dataclass
class RunResultV6:
    output: list[int] = field(default_factory=list)
    result: int | None = None
    steps: int = 0
    halted: bool = False
    stack: list[int] = field(default_factory=list)


class KaizenRuntimeErrorV6(RuntimeError):
    """Laufzeitfehler mit Angabe der Stelle."""


class _Heap:
    """Der einfachste Belegungsplan, der seinen Zweck erfüllt.

    Bewusst **kein** Verschmelzen freier Bloecke und keine Suche nach der
    besten Luecke: ein KAIZEN-Programm ist eine Berechnung, kein
    Dauerlaeufer. Ein Belegungsplan, der Bloecke wiederverwendet, aber
    nicht verschmilzt, ist für diesen Zweck ehrlicher als einer, der
    Allgemeinheit vortaeuscht, die niemand prüft.
    """

    def __init__(self) -> None:
        self.next_free = HEAP_BASE
        self.blocks: dict[int, int] = {}      # Adresse -> Größe
        self.freed: dict[int, int] = {}       # Adresse -> Größe

    def alloc(self, size: int) -> int:
        if size <= 0:
            return 0
        for addr, block in list(self.freed.items()):
            if block >= size:
                del self.freed[addr]
                self.blocks[addr] = block
                return addr
        if self.next_free + size > HEAP_TOP:
            return 0                           # kein Platz -- 0 statt Absturz
        addr = self.next_free
        self.next_free += size
        self.blocks[addr] = size
        return addr

    def free(self, addr: int) -> bool:
        size = self.blocks.pop(addr, None)
        if size is None:
            return False
        self.freed[addr] = size
        return True


def run_v6(instructions: list[str], *, inputs: list[int] | tuple[int, ...] = (),
           max_steps: int = 1_000_000, memory_cells: int = 65536,
           max_call_depth: int = 4096, dateiwurzel: Any = None, dienste: Any = None) -> RunResultV6:
    """Die v6-VM. Für ein Programm ohne erweiterte Instruktionen verhält
    sie sich wie `run_v5` -- ein Test vergleicht beide Ausgaben."""
    parsed = validate_program_v6(instructions)
    stack: list[int] = []
    calls: list[int] = []
    mem: dict[int, int] = {}
    out: list[int] = []
    heap = _Heap()
    pool = RegisterPool(capacity=DEFAULT_REGISTER_CAPACITY)
    plaetze: dict[int, str] = {}
    #: Handler-Keller: (Ziel, Stapeltiefe, Aufruftiefe), siehe `ausnahmen.py`
    handler: list[tuple[int, int, int]] = []
    pc = steps = ip = 0
    halted = False

    def fail(message: str) -> None:
        raise KaizenRuntimeErrorV6(f"{message} (pc={pc})")

    def pop() -> int:
        if not stack:
            fail("stack underflow")
        return stack.pop()

    def tdiv(a: int, b: int) -> int:
        q = abs(a) // abs(b)
        return q if (a >= 0) == (b >= 0) else -q

    def cell(addr: int) -> int:
        if not 0 <= addr < memory_cells:
            fail("address outside memory")
        return mem.get(addr, 0)

    def zum_handler(code: int, tiefe: int) -> int:
        """Den obersten Handler verbrauchen; liefert das Ziel. `tiefe`: Stapeltiefe vor dem auslösenden Befehl, bei THROW nach dem Code."""
        if not handler:
            fail(f"uncaught THROW {code}")
        ziel, stapeltiefe, aufruftiefe = handler.pop()
        if tiefe < stapeltiefe:
            fail("stack is below the TRY level")
        del stack[stapeltiefe:]
        del calls[aufruftiefe:]
        stack.append(code)
        return ziel

    def fangen(meldung: str, oben: list[int], tiefe: int) -> int | None:
        """Ein Fehler der Maschine: Ziel des Handlers oder None. `oben`: die obersten Werte vor dem Befehl."""
        code = fehlercode(meldung)
        if not code or not handler or tiefe < handler[-1][1]:
            return None
        stack[tiefe - len(oben):] = oben
        return zum_handler(code, tiefe)

    while True:
        steps += 1
        if steps > max_steps:
            fail("exceeded max_steps")
        if not 0 <= pc < len(parsed):
            fail("program ran past its last instruction without HALT")
        name, operands = parsed[pc]

        if handler:
            # nur unter einem Handler: kein Befehl nimmt mehr als acht Werte, der Rest des Stapels bleibt unberührt
            oben, tiefe = stack[-8:], len(stack)

        try:
            if name == "TRY":
                if len(handler) >= HANDLER_MAX:
                    fail("too many nested TRY")
                handler.append((operands[0], len(stack), len(calls)))
                pc += 1
                continue
            if name == "ENDTRY":
                if not handler:
                    fail("ENDTRY without TRY")
                handler.pop()
                pc += 1
                continue
            if name == "THROW":
                code = to_signed64(pop())
                pc = zum_handler(code, len(stack))
                continue
            if name in FELDBEFEHLE:
                anzahl = FELDBEFEHLE[name]
                if len(stack) < anzahl:
                    fail("stack underflow")
                argumente = [to_signed64(wert) for wert in stack[-anzahl:]]
                del stack[-anzahl:]
                steps += feld_rechnen(name, argumente, stack, mem, memory_cells, fail)
                pc += 1
                continue
            if name in EXT_OPCODES:
                # Der Zustand wird **ausdrücklich** übergeben, nicht über
                # `locals()`: das gäbe eine Kopie, in der Zuweisungen still
                # verpuffen, und wäre genau die Art Fehler, die erst bei der
                # zehnten Instruktion auffällt.
                pc = _run_extended(name, operands, stack=stack, calls=calls, mem=mem, heap=heap,
                                   pc=pc, fail=fail, memory_cells=memory_cells,
                                   max_call_depth=max_call_depth, program_length=len(parsed), inputs=inputs,
                                   dateiwurzel=dateiwurzel, dienste=dienste)
                continue

            # --- Basisbefehle (Semantik identisch zu v5) -----------------------
            if name == "HALT":
                halted = True
                break
            if name == "PUSHI":
                stack.append(operands[0])
            elif name in SEMANTIK_TABELLE:
                # ADR-0303 Stufe 1: 46 Instruktionen haben eine normative
                # Semantik (semantik.py). Die VM setzt sie nicht selbst um,
                # sondern führt sie aus -- sonst gaebe es wieder zwei
                # Fassungen, die auseinanderlaufen können.
                #
                # Genau das war der Befund: `1 << 64` ergab hier 2**64,
                # weil Python unbegrenzt rechnet, während das C-Backend auf
                # int64_t arbeitet. Jetzt rechnet auch die VM mit 64 Bit
                # und definiertem Umlauf.
                stelligkeit = SEMANTIK_TABELLE[name][0]
                if len(stack) < stelligkeit:
                    fail(f"{name} requires {stelligkeit} value(s) on the stack")
                if stelligkeit == 2:
                    b, a = pop(), pop()
                    argumente = (a, b)
                else:
                    argumente = (pop(),)
                try:
                    stack.append(semantik_anwenden(name, *argumente))
                except KaizenSemantikFehler as fehler:
                    fail(str(fehler))
            elif name == "ADD":
                b, a = pop(), pop(); stack.append(a + b)
            elif name == "SUB":
                b, a = pop(), pop(); stack.append(a - b)
            elif name == "MUL":
                b, a = pop(), pop(); stack.append(a * b)
            elif name == "DIV":
                b, a = pop(), pop()
                if b == 0:
                    fail("DIV by zero")
                stack.append(tdiv(a, b))
            elif name == "MOD":
                b, a = pop(), pop()
                if b == 0:
                    fail("MOD by zero")
                stack.append(a - b * tdiv(a, b))
            elif name == "NEG":
                stack.append(-pop())
            elif name == "AND":
                b, a = pop(), pop(); stack.append(a & b)
            elif name == "OR":
                b, a = pop(), pop(); stack.append(a | b)
            elif name == "XOR":
                b, a = pop(), pop(); stack.append(a ^ b)
            elif name == "NOT":
                stack.append(~pop())
            elif name == "SHL":
                b, a = pop(), pop(); stack.append(a << b)
            elif name == "SHR":
                b, a = pop(), pop(); stack.append(a >> b)
            elif name in ("EQ", "NE", "LT", "LE", "GT", "GE"):
                b, a = pop(), pop()
                stack.append(1 if {"EQ": a == b, "NE": a != b, "LT": a < b,
                                   "LE": a <= b, "GT": a > b, "GE": a >= b}[name] else 0)
            elif name == "DUP":
                if not stack:
                    fail("stack underflow")
                stack.append(stack[-1])
            elif name == "POP":
                pop()
            elif name == "SWAP":
                b, a = pop(), pop(); stack.extend((b, a))
            elif name == "OVER":
                if len(stack) < 2:
                    fail("stack underflow")
                stack.append(stack[-2])
            elif name == "ROT":
                if len(stack) < 3:
                    fail("stack underflow")
                a, b, c = stack[-3], stack[-2], stack[-1]
                stack[-3:] = [b, c, a]
            elif name == "NOP":
                pass
            elif name == "OUT":
                out.append(pop())
            elif name == "IN":
                if ip >= len(inputs):
                    fail("IN: no more input values")
                stack.append(int(inputs[ip])); ip += 1
            elif name == "LOAD":
                stack.append(mem.get(operands[0], 0))
            elif name == "STORE":
                mem[operands[0]] = pop()
            elif name == "LOADI":
                stack.append(cell(pop()))
            elif name == "STOREI":
                addr = pop()
                if not 0 <= addr < memory_cells:
                    fail("address outside memory")
                mem[addr] = pop()
            elif name == "JMP":
                pc = operands[0]; continue
            elif name == "JZ":
                target = operands[0]
                if pop() == 0:
                    pc = target; continue
            elif name == "JNZ":
                target = operands[0]
                if pop() != 0:
                    pc = target; continue
            elif name == "CALL":
                if len(calls) >= max_call_depth:
                    fail("call depth exceeded")
                calls.append(pc + 1); pc = operands[0]; continue
            elif name == "RET":
                if not calls:
                    fail("RET without CALL")
                pc = calls.pop()
                while handler and handler[-1][2] > len(calls):
                    handler.pop()      # das TRY der verlassenen Funktion
                continue
            elif name in ("RALLOC", "RFREE", "RLOAD", "RSTORE"):
                # dieselben Regeln wie run_v5 (Registerpool mit Breite und Sicht)
                platz = operands[0]
                try:
                    if name == "RALLOC":
                        if platz in plaetze:
                            fail(f"RALLOC: slot {platz} is already allocated -- RFREE it first")
                        plaetze[platz] = pool.acquire(width=CODE_WIDTH[operands[1]], task_id="kaizen").register_id
                    elif platz not in plaetze:
                        fail(f"{name} on unallocated slot {platz}")
                    elif name == "RFREE":
                        pool.release(plaetze.pop(platz))
                    elif name == "RLOAD":
                        stack.append(pool.read(plaetze[platz], view_width=CODE_WIDTH[operands[1]]))
                    else:
                        pool.write(plaetze[platz], pop(), view_width=CODE_WIDTH[operands[1]])
                except RegisterPoolError as fehler:
                    fail(f"register pool: {fehler}")
            else:                                                   # pragma: no cover
                fail(f"unhandled instruction {name!r}")
            pc += 1
        except KaizenRuntimeErrorV6 as fehler:
            ziel = fangen(str(fehler), oben, tiefe) if handler else None
            if ziel is None:
                raise
            pc = ziel

    return RunResultV6(output=out, result=stack[-1] if stack else None,
                       steps=steps, halted=halted, stack=list(stack))


def _run_extended(name: str, operands: tuple[int, ...] = (), *, stack: list[int], calls: list[int],
                  mem: dict[int, int], heap: "_Heap", pc: int, fail: Any,
                  memory_cells: int, max_call_depth: int, program_length: int,
                  inputs: Any = (), dateiwurzel: Any = None, dienste: Any = None) -> int:
    """Eine erweiterte Instruktion ausführen; gibt den neuen `pc` zurück.

    Der Zustand kommt **ausdrücklich** herein, nicht über `locals()`:
    das wäre eine Kopie, in der Zuweisungen still verpuffen.
    """

    def pop() -> int:
        if not stack:
            fail("stack underflow")
        return stack.pop()

    def fpop() -> float:
        return bits_to_float(pop())

    def fpush(value: float) -> None:
        stack.append(float_to_bits(value))

    # ADR-0303 Stufe 1: die normative Semantik zuerst. Hier stand der
    # Fehler, den die Differenztests gefunden haben: der Einstieg in
    # `run_v6()` deckt nur die Basisinstruktionen ab; die erweiterten
    # laufen durch diese Funktion und rechneten weiter mit Pythons
    # unbegrenzten Ganzzahlen. `ABS(INT64_MIN)` ergab 2**63 statt des
    # Umlaufs, `SHRU um 64` einen Wert statt 0.
    #
    # Elf Instruktionen waren betroffen: ABS, DIVU, DIVU32, MODU, ROL,
    # ROL32, ROR, ROR32, SAR, SHRU, SHRU32.
    if name in SEMANTIK_TABELLE:
        stelligkeit = SEMANTIK_TABELLE[name][0]
        if len(stack) < stelligkeit:
            fail(f"{name} requires {stelligkeit} value(s) on the stack")
        if stelligkeit == 2:
            b = stack.pop()
            a = stack.pop()
            argumente = (a, b)
        else:
            argumente = (stack.pop(),)
        try:
            stack.append(semantik_anwenden(name, *argumente))
        except KaizenSemantikFehler as fehler:
            fail(str(fehler))
        return pc + 1

    def check(addr: int) -> int:
        if not 0 <= addr < memory_cells:
            fail("address outside memory")
        return addr

    # -- Aufrufe und Stapel ---------------------------------------------------
    if name == "PUSHW":
        stack.append(operands[0])
    elif name == "APPW":
        stack.append(to_signed64((pop() << 16) | operands[0]))
    elif name == "CALLI":
        target = pop()
        if len(calls) >= max_call_depth:
            fail("call depth exceeded")
        if not 0 <= target < program_length:
            fail(f"CALLI target {target} is outside the program")
        calls.append(pc + 1)
        return target
    elif name == "PICK":
        n = pop()
        if not 0 <= n < len(stack):
            fail(f"PICK {n} is outside the stack of {len(stack)}")
        stack.append(stack[-1 - n])
    elif name == "DEPTH":
        stack.append(len(stack))
    elif name == "NIP":
        b, _a = pop(), pop(); stack.append(b)
    elif name == "TUCK":
        b, a = pop(), pop(); stack.extend((b, a, b))

    # -- Ganzzahl-Ergänzungen ------------------------------------------------
    elif name == "ABS":
        stack.append(abs(pop()))
    elif name == "MIN":
        b, a = pop(), pop(); stack.append(min(a, b))
    elif name == "MAX":
        b, a = pop(), pop(); stack.append(max(a, b))
    elif name == "SAR":
        b, a = pop(), pop(); stack.append(a >> b)
    elif name == "SHRU":
        b, a = pop(), pop(); stack.append(to_unsigned64(a) >> (b & 63))
    elif name in ("ROL", "ROR"):
        b, a = pop(), pop()
        n = b & 63
        u = to_unsigned64(a)
        if name == "ROR":
            n = (64 - n) & 63
        stack.append(((u << n) | (u >> (64 - n))) & MASK64 if n else u)
    elif name in ("DIVU", "MODU"):
        b, a = to_unsigned64(pop()), to_unsigned64(pop())
        if b == 0:
            fail(f"{name} by zero")
        stack.append(a // b if name == "DIVU" else a % b)
    elif name in ("LTU", "GTU"):
        b, a = to_unsigned64(pop()), to_unsigned64(pop())
        stack.append(1 if (a < b if name == "LTU" else a > b) else 0)
    elif name == "CLZ":
        u = to_unsigned64(pop())
        stack.append(64 if u == 0 else 64 - u.bit_length())
    elif name == "POPCNT":
        stack.append(bin(to_unsigned64(pop())).count("1"))

    # -- Gleitkomma -----------------------------------------------------------
    elif name == "ITOF":
        fpush(float(to_signed64(pop())))
    elif name == "FTOI":
        value = fpop()
        if math.isnan(value) or math.isinf(value):
            fail("FTOI on NaN or infinity")
        stack.append(int(value))
    elif name in ("FADD", "FSUB", "FMUL", "FDIV"):
        b, a = fpop(), fpop()
        if name == "FDIV" and b == 0.0:
            fail("FDIV by zero")
        fpush({"FADD": a + b, "FSUB": a - b, "FMUL": a * b,
               "FDIV": a / b if b else 0.0}[name])
    elif name == "FNEG":
        fpush(-fpop())
    elif name in ("FLT", "FEQ"):
        b, a = fpop(), fpop()
        stack.append(1 if (a < b if name == "FLT" else a == b) else 0)
    elif name == "FSQRT":
        value = fpop()
        if value < 0:
            fail("FSQRT of a negative number")
        fpush(math.sqrt(value))
    elif name in ("FFLOOR", "FRINT"):
        value = fpop()
        if math.isnan(value) or math.isinf(value):
            fail(f"{name} on NaN or infinity")
        ganz = float(math.floor(value) if name == "FFLOOR" else round(value))
        # das Vorzeichen der Null bleibt wie bei floor und rint in C (FFLOOR(-0.0) ergab hier bis 0.6.0 +0.0)
        fpush(math.copysign(ganz, value) if ganz == 0.0 else ganz)
    elif name == "FABS":
        fpush(abs(fpop()))

    # -- Speicher -------------------------------------------------------------
    elif name == "ALLOC":
        stack.append(heap.alloc(pop()))
    elif name == "FREE":
        heap.free(pop())
    elif name == "MEMCPY":
        length, source, dest = pop(), pop(), pop()
        if length < 0:
            fail("MEMCPY with a negative length")
        for i in range(length):
            mem[check(dest + i)] = mem.get(check(source + i), 0)
    elif name == "MEMSET":
        length, value, dest = pop(), pop(), pop()
        if length < 0:
            fail("MEMSET with a negative length")
        for i in range(length):
            mem[check(dest + i)] = value
    elif name == "MEMCMP":
        length, b, a = pop(), pop(), pop()
        verdict = 0
        for i in range(max(0, length)):
            x, y = mem.get(check(a + i), 0), mem.get(check(b + i), 0)
            if x != y:
                verdict = -1 if x < y else 1
                break
        stack.append(verdict)

    # -- Byte-Zugriff ---------------------------------------------------------
    elif name == "LOADB":
        addr = pop()
        word = mem.get(check(addr // 8), 0)
        stack.append((to_unsigned64(word) >> ((addr % 8) * 8)) & 0xFF)
    elif name == "STOREB":
        addr, value = pop(), pop()
        index = check(addr // 8)
        shift = (addr % 8) * 8
        word = to_unsigned64(mem.get(index, 0))
        mem[index] = (word & ~(0xFF << shift)) | ((value & 0xFF) << shift)

    # -- feste Breiten --------------------------------------------------------
    elif name == "WRAP32":
        stack.append(to_signed32(pop()))
    elif name == "WRAP64":
        stack.append(to_signed64(pop()))
    elif name == "SEXT8":
        stack.append(sign_extend(pop(), 8))
    elif name == "SEXT16":
        stack.append(sign_extend(pop(), 16))
    elif name == "SEXT32":
        stack.append(sign_extend(pop(), 32))
    elif name == "ZEXT32":
        stack.append(to_unsigned32(pop()))
    elif name == "SHRU32":
        b, a = pop(), pop(); stack.append(to_unsigned32(a) >> (b & 31))
    elif name in ("ROL32", "ROR32"):
        b, a = pop(), pop()
        n = b & 31
        u = to_unsigned32(a)
        if name == "ROR32":
            n = (32 - n) & 31
        stack.append(((u << n) | (u >> (32 - n))) & MASK32 if n else u)
    elif name in ("DIVU32", "MODU32"):
        b, a = to_unsigned32(pop()), to_unsigned32(pop())
        if b == 0:
            fail(f"{name} by zero")
        stack.append(a // b if name == "DIVU32" else a % b)
    elif name in ("LTU32", "GTU32"):
        b, a = to_unsigned32(pop()), to_unsigned32(pop())
        stack.append(1 if (a < b if name == "LTU32" else a > b) else 0)
    elif name == "CLZ32":
        u = to_unsigned32(pop())
        stack.append(32 if u == 0 else 32 - u.bit_length())
    elif name == "POPCNT32":
        stack.append(bin(to_unsigned32(pop())).count("1"))

    # -- Datenparallel (Owner-Freigabe 12.11.2026): die VM ist ein Thread, das gemeinsame Feld ist die Eingabeliste --
    elif name == "TID":
        stack.append(0)
    elif name == "INCNT":
        stack.append(len(inputs))
    elif name == "INAT":
        index = pop()
        if not 0 <= index < len(inputs):
            fail("INAT outside the field")
        stack.append(int(inputs[index]))

    # -- Wirt (Owner-Freigabe 13.12.2026 12:08 MEZ, „3 hostcall freigeben“): Katalog kaizen.fremd/1 ---------------------
    elif name == "HOSTCALL":
        from .fremd import FremdFehler, aufrufen, eintrag, wirkung

        kennung = pop()
        stelle = wirkung(kennung)
        if stelle is None:
            fail(f"HOSTCALL: unknown id {kennung}")
        argumente = [pop() for _ in range(stelle[0])][::-1]
        if eintrag(kennung)["faehigkeit"] == "datei":
            # Fähigkeit datei (Owner 19.12.2026): Pfad und Daten sind Bytefolgen im Speicher; ohne `dateiwurzel` liefert
            # jeder Aufruf -1. Regeln und Reihenfolge an einer Stelle: dateizugang.datei_aufruf.
            from .dateizugang import datei_aufruf

            def bytes_lesen(adresse: int, anzahl: int) -> bytes:
                roh = bytearray()
                for a in range(adresse, adresse + anzahl):
                    roh.append((to_unsigned64(mem.get(check(a // 8), 0)) >> ((a % 8) * 8)) & 0xFF)
                return bytes(roh)

            def bytes_schreiben(adresse: int, daten: bytes) -> None:
                for a, byte in enumerate(daten, adresse):
                    index = check(a // 8)
                    shift = (a % 8) * 8
                    mem[index] = (to_unsigned64(mem.get(index, 0)) & ~(0xFF << shift)) | (byte << shift)

            stack.append(datei_aufruf(eintrag(kennung)["name"], argumente, dateiwurzel, bytes_lesen, bytes_schreiben,
                                      lambda adresse: check(adresse // 8), fail))
            return pc + 1
        if eintrag(kennung)["faehigkeit"] in ("zeit", "zufall"):
            # nur, was der Aufrufer stellt (fremd.wirtsdienste); der Fehler steht nicht in ausnahmen.FANGBAR
            if not dienste or kennung not in dienste:
                fail(f"HOSTCALL {kennung} ({eintrag(kennung)['name']}): the host does not provide this capability")
            stack.append(to_signed64(int(dienste[kennung]())))
            return pc + 1
        try:
            stack.append(aufrufen(kennung, argumente))
        except FremdFehler as fehler:
            fail(str(fehler))

    # -- Gleitkomma einfacher Genauigkeit ------------------------------------
    elif name == "F32DEMOTE":
        try:
            fpush(demote_to_float32(fpop()))
        except OverflowError:
            fail("F32DEMOTE: value too large for float")
    elif name == "F32PROMOTE":
        # Verlustfrei: ein auf float gerundeter Wert ist bereits als double
        # darstellbar. Der Befehl steht für die Absicht, nicht für eine
        # Rechnung -- und hält den Weg float->double im Programm sichtbar.
        fpush(fpop())
    else:                                                        # pragma: no cover
        fail(f"unhandled extended instruction {name!r}")
    return pc + 1


__all__ = ["HEAP_BASE", "HEAP_TOP", "KaizenRuntimeErrorV6", "RunResultV6",
           "decode_program_v6", "encode_program_v6", "program_uses_extensions",
           "run_v6", "validate_program_v6"]
