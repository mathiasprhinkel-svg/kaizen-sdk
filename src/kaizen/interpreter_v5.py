# SPDX-License-Identifier: Apache-2.0
"""KAIZEN v0.5 -- Interpreter für den erweiterten Befehlssatz (isa_v5).

Deterministisch, mit hartem Schrittbudget, eigenem Rückkehr-Stack für
CALL/RET (begrenzte Tiefe), linearem Speicher (Standard 65536 Zellen mit
unbegrenzt breiten Ganzzahlen), expliziter Ein-/Ausgabe (IN liest aus der
übergebenen Eingabeliste, OUT schreibt in die Ausgabeliste des Laufs --
keine impliziten Effekte nach aussen) und dem Registerpool aus v0.3.
Jeder Fehler ist eine `KaizenRuntimeError`, nie ein stiller Fehlwert."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import semantik
from .interpreter import DEFAULT_MAX_STEPS, KaizenRuntimeError
from .isa_v5 import validate_program_v5
from .registers import CODE_WIDTH, DEFAULT_REGISTER_CAPACITY, RegisterPool, RegisterPoolError

DEFAULT_MEMORY_CELLS = 65536
DEFAULT_MAX_CALL_DEPTH = 4096


@dataclass
class RunResultV5:
    result: int | None          # Top des Stacks bei HALT (None bei leerem Stack)
    output: list[int] = field(default_factory=list)
    steps: int = 0
    halted: bool = False
    stack: list[int] = field(default_factory=list)


def run_v5(instructions: list[str], *, inputs: list[int] | tuple[int, ...] = (),
           max_steps: int = DEFAULT_MAX_STEPS, memory_cells: int = DEFAULT_MEMORY_CELLS,
           register_capacity: int = DEFAULT_REGISTER_CAPACITY,
           max_call_depth: int = DEFAULT_MAX_CALL_DEPTH,
           spur: list[dict] | None = None, spur_max: int = 500) -> RunResultV5:
    """`spur`: wird eine Liste übergeben, kommt je Schritt
    Befehl, Programmzähler und die obersten acht Stapelwerte hinein -- höchstens
    `spur_max` Einträge. Ohne Liste läuft alles wie bisher."""
    try:
        parsed = validate_program_v5(instructions)
    except Exception as error:  # KaizenDecodeError -> Laufzeitfehler mit gleicher Aussage
        raise KaizenRuntimeError(str(error)) from error
    stack: list[int] = []
    calls: list[int] = []
    memory: dict[int, int] = {}
    output: list[int] = []
    pool = RegisterPool(capacity=register_capacity)
    slots: dict[int, str] = {}
    input_pos = 0
    pc = 0
    steps = 0
    halted = False

    def pop(name: str) -> int:
        if not stack:
            raise KaizenRuntimeError(f"{name} requires a value on the stack (pc={pc})")
        return stack.pop()

    def pop2(name: str) -> tuple[int, int]:
        if len(stack) < 2:
            raise KaizenRuntimeError(f"{name} requires two values on the stack (pc={pc})")
        right = stack.pop()
        left = stack.pop()
        return left, right

    def addr(value: int, name: str) -> int:
        if not (0 <= value < memory_cells):
            raise KaizenRuntimeError(f"{name}: address {value} outside memory (0..{memory_cells - 1}, pc={pc})")
        return value

    try:
        while pc < len(parsed):
            steps += 1
            if steps > max_steps:
                raise KaizenRuntimeError(f"exceeded max_steps={max_steps} -- likely an infinite loop")
            name, operand = parsed[pc]
            if spur is not None and len(spur) < spur_max:
                spur.append({"schritt": steps, "pc": pc,
                             "befehl": name + "".join(f":{o}" for o in operand or ()), "stapel": stack[-8:]})
            next_pc = pc + 1
            if name == "HALT":
                halted = True
                break
            elif name == "NOP":
                pass
            elif name == "PUSHI":
                stack.append(operand[0])
            elif name == "ADD":
                a, b = pop2(name); stack.append(semantik.add(a, b))
            elif name == "SUB":
                a, b = pop2(name); stack.append(semantik.sub(a, b))
            elif name == "MUL":
                a, b = pop2(name); stack.append(semantik.mul(a, b))
            elif name == "DIV":
                a, b = pop2(name)
                if b == 0:
                    raise KaizenRuntimeError(f"DIV by zero (pc={pc})")
                # C438 (ADR-0303 Stufe 1, Owner 10.10.): zur Null hin schneiden, aber
                # INT64_MIN durch -1 läuft wohldefiniert auf INT64_MIN zurück (der wahre
                # Quotient, 2^63, passt nicht in 64 Bit) -- `semantik.div` wie `semantik.mod`
                # unten.
                stack.append(semantik.div(a, b))
            elif name == "MOD":
                a, b = pop2(name)
                if b == 0:
                    raise KaizenRuntimeError(f"MOD by zero (pc={pc})")
                stack.append(semantik.mod(a, b))
            elif name == "NEG":
                stack.append(semantik.neg(pop(name)))
            elif name == "AND":
                a, b = pop2(name); stack.append(semantik.und(a, b))
            elif name == "OR":
                a, b = pop2(name); stack.append(semantik.oder(a, b))
            elif name == "XOR":
                a, b = pop2(name); stack.append(semantik.xor(a, b))
            elif name == "NOT":
                stack.append(semantik.nicht(pop(name)))
            elif name == "SHL":
                # Owner 12.11.2026: jede Schiebeweite ist definiert (semantik.py, wie die v6-VM) -- unter 0 oder ab 64
                # ergibt SHL 0; vorher meldete diese VM unter 0 und über 4096 einen Laufzeitfehler
                a, b = pop2(name)
                stack.append(semantik.shl(a, b))
            elif name == "SHR":
                a, b = pop2(name)
                stack.append(semantik.sar(a, b))
            elif name == "EQ":
                a, b = pop2(name); stack.append(1 if a == b else 0)
            elif name == "NE":
                a, b = pop2(name); stack.append(1 if a != b else 0)
            elif name == "LT":
                a, b = pop2(name); stack.append(1 if a < b else 0)
            elif name == "LE":
                a, b = pop2(name); stack.append(1 if a <= b else 0)
            elif name == "GT":
                a, b = pop2(name); stack.append(1 if a > b else 0)
            elif name == "GE":
                a, b = pop2(name); stack.append(1 if a >= b else 0)
            elif name == "DUP":
                stack.append(stack[-1] if stack else pop(name))
            elif name == "POP":
                pop(name)
            elif name == "SWAP":
                a, b = pop2(name); stack.extend((b, a))
            elif name == "OVER":
                if len(stack) < 2:
                    raise KaizenRuntimeError(f"OVER requires two values on the stack (pc={pc})")
                stack.append(stack[-2])
            elif name == "ROT":
                if len(stack) < 3:
                    raise KaizenRuntimeError(f"ROT requires three values on the stack (pc={pc})")
                a, b, c = stack[-3], stack[-2], stack[-1]
                stack[-3:] = [b, c, a]
            elif name == "LOAD":
                stack.append(memory.get(addr(operand[0], name), 0))
            elif name == "STORE":
                memory[addr(operand[0], name)] = pop(name)
            elif name == "LOADI":
                stack.append(memory.get(addr(pop(name), name), 0))
            elif name == "STOREI":
                address = addr(pop(name), name)
                memory[address] = pop(name)
            elif name == "JMP":
                next_pc = operand[0]
            elif name == "JZ":
                next_pc = operand[0] if pop(name) == 0 else pc + 1
            elif name == "JNZ":
                next_pc = operand[0] if pop(name) != 0 else pc + 1
            elif name == "CALL":
                if len(calls) >= max_call_depth:
                    raise KaizenRuntimeError(f"call depth exceeds {max_call_depth} (pc={pc})")
                calls.append(pc + 1)
                next_pc = operand[0]
            elif name == "RET":
                if not calls:
                    raise KaizenRuntimeError(f"RET without CALL (pc={pc})")
                next_pc = calls.pop()
            elif name == "IN":
                if input_pos >= len(inputs):
                    raise KaizenRuntimeError(f"IN: no more input values (pc={pc})")
                stack.append(int(inputs[input_pos]))
                input_pos += 1
            elif name == "OUT":
                output.append(pop(name))
            elif name == "RALLOC":
                slot, width_code = operand
                if slot in slots:
                    raise KaizenRuntimeError(f"slot {slot} is already allocated -- RFREE it first")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                slots[slot] = pool.acquire(width=width, task_id="kaizen").register_id
            elif name == "RFREE":
                register_id = slots.pop(operand[0], None)
                if register_id is None:
                    raise KaizenRuntimeError(f"RFREE on unallocated slot {operand[0]}")
                pool.release(register_id)
            elif name == "RLOAD":
                slot, width_code = operand
                register_id = slots.get(slot)
                width = CODE_WIDTH.get(width_code)
                if register_id is None or width is None:
                    raise KaizenRuntimeError(f"RLOAD on unallocated slot or bad width: {operand}")
                stack.append(pool.read(register_id, view_width=width))
            elif name == "RSTORE":
                slot, width_code = operand
                register_id = slots.get(slot)
                width = CODE_WIDTH.get(width_code)
                if register_id is None or width is None:
                    raise KaizenRuntimeError(f"RSTORE on unallocated slot or bad width: {operand}")
                pool.write(register_id, pop(name), view_width=width)
            else:  # pragma: no cover -- validate_program_v5 lässt nichts anderes durch
                raise KaizenRuntimeError(f"unknown instruction {name!r}")
            pc = next_pc
    except RegisterPoolError as error:
        raise KaizenRuntimeError(f"register pool: {error}") from error
    if not halted:
        raise KaizenRuntimeError("program ran past its last instruction without HALT")
    return RunResultV5(result=stack[-1] if stack else None, output=output, steps=steps, halted=True, stack=list(stack))
