# SPDX-License-Identifier: Apache-2.0
"""KAIZen v0.1 -- Interpreter für die geradlinige (kontrollflussfreie)
Rechenkern-ISA. Bewusst ehrlich begrenzt: keine Sprünge, keine Bedingungen
-- das ist der erste kleine, real lauffähige Baustein (Owner: "den ersten
kleinen teil anlegen und stetig weiter aufbauen"), Kontrollfluss ist ein
klar benannter, noch nicht gebauter nächster Schritt (siehe ADR-0085)."""
from __future__ import annotations


class KaizenRuntimeError(RuntimeError):
    """Ein dekodiertes KAIZen-Programm kann real nicht ausgeführt werden
    (z. B. Stack-Unterlauf) -- nie ein stiller Fehlwert."""


def run(instructions: list[str]) -> int:
    """Führt ein geradliniges KAIZen-Programm auf einem Ganzzahl-Stack
    aus und liefert den Wert an der Stackspitze bei `HALT`."""
    if not instructions or instructions[-1] != "HALT":
        raise KaizenRuntimeError("a KAIZen program must end with HALT")

    stack: list[int] = []
    for name in instructions[:-1]:
        if name == "PUSH0":
            stack.append(0)
        elif name == "PUSH1":
            stack.append(1)
        elif name == "ADD":
            if len(stack) < 2:
                raise KaizenRuntimeError("ADD requires two values on the stack")
            right = stack.pop()
            left = stack.pop()
            stack.append(left + right)
        elif name == "DUP":
            if not stack:
                raise KaizenRuntimeError("DUP requires a value on the stack")
            stack.append(stack[-1])
        elif name == "POP":
            if not stack:
                raise KaizenRuntimeError("POP requires a value on the stack")
            stack.pop()
        else:
            raise KaizenRuntimeError(f"unknown KAIZen instruction: {name!r}")

    if not stack:
        raise KaizenRuntimeError("program halted with an empty stack, no result")
    return stack[-1]


# -- KAIZen v0.2: Kontrollfluss-Interpreter (ADR-0103) -----------------------
#
# Owner: "stetig weiter aufbauen". Anders als `run()` oben ist die
# Ausführung hier NICHT mehr linear -- ein echter Programmzähler (PC)
# steuert, welche Instruktion als nächstes drankommt, JMP/JZ können ihn
# auf einen beliebigen gültigen Index setzen. Das macht die Sprache
# strukturell Turing-vollstaendig (Bedingung + Sprung), ABER: v0.1 hat
# noch keine Subtraktion/keinen Vergleichsoperator ausser "== 0" -- ein
# echter, herunterzählender Schleifenzähler ist mit der aktuellen
# Arithmetik (nur ADD) noch nicht baubar. Das ist eine ehrliche Grenze
# von v0.2, keine verschwiegene Luecke (siehe ADR-0103 "Verworfen/später").
from .isa import split_operand

DEFAULT_MAX_STEPS = 1_000_000


def run_v2(instructions: list[str], *, max_steps: int = DEFAULT_MAX_STEPS) -> int:
    """Führt ein KAIZen-v0.2-Programm (mit Kontrollfluss) aus. Ein echtes
    Schritt-Budget (`max_steps`) ist zwingend -- ohne eine Subtraktion/
    einen Herunterzähler kann eine falsch gebaute Bedingung real in eine
    Endlosschleife laufen; ein KAIZen-Interpreter darf dabei nie einfach
    hängen bleiben, sondern muss das als echten Fehler melden."""
    if not instructions:
        raise KaizenRuntimeError("a KAIZen program must contain at least one instruction")
    parsed = [split_operand(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenRuntimeError("a KAIZen program must contain at least one HALT")

    stack: list[int] = []
    pc = 0
    steps = 0
    halted = False
    while pc < len(parsed):
        steps += 1
        if steps > max_steps:
            raise KaizenRuntimeError(f"exceeded max_steps={max_steps} -- likely an infinite loop")
        name, operand = parsed[pc]
        if name == "HALT":
            halted = True
            break
        if name == "PUSH0":
            stack.append(0)
            pc += 1
        elif name == "PUSH1":
            stack.append(1)
            pc += 1
        elif name == "ADD":
            if len(stack) < 2:
                raise KaizenRuntimeError("ADD requires two values on the stack")
            right = stack.pop()
            left = stack.pop()
            stack.append(left + right)
            pc += 1
        elif name == "DUP":
            if not stack:
                raise KaizenRuntimeError("DUP requires a value on the stack")
            stack.append(stack[-1])
            pc += 1
        elif name == "POP":
            if not stack:
                raise KaizenRuntimeError("POP requires a value on the stack")
            stack.pop()
            pc += 1
        elif name == "JMP":
            if operand is None or not (0 <= operand < len(parsed)):
                raise KaizenRuntimeError(f"JMP target out of range: {operand}")
            pc = operand
        elif name == "JZ":
            if not stack:
                raise KaizenRuntimeError("JZ requires a value on the stack")
            if operand is None or not (0 <= operand < len(parsed)):
                raise KaizenRuntimeError(f"JZ target out of range: {operand}")
            value = stack.pop()
            pc = operand if value == 0 else pc + 1
        else:
            raise KaizenRuntimeError(f"unknown KAIZen instruction: {name!r}")

    if not halted:
        raise KaizenRuntimeError("program ran off the end of its instructions without reaching HALT")
    if not stack:
        raise KaizenRuntimeError("program halted with an empty stack, no result")
    return stack[-1]


# -- KAIZen v0.3: Speicherzellen/Register-Interpreter (ADR-0104) -------------
#
# `run_v3` hält einen eigenen `RegisterPool` (FREE/BUSY, siehe
# `zenith.kaizen.registers`) und bildet logische Slot-Nummern (aus dem
# Instruktionstext, z. B. "RALLOC:0:1") auf reale, dynamisch respezia-
# lisierte physische Register ab -- die ISA-Ebene (isa.py) kennt den Pool
# selbst nicht, nur die rohen Slot-/Breiten-Bits.
from .isa import split_operand_v3
from .registers import CODE_WIDTH, DEFAULT_REGISTER_CAPACITY, RegisterPool, RegisterPoolError


def run_v3(
    instructions: list[str],
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    register_capacity: int = DEFAULT_REGISTER_CAPACITY,
) -> int:
    """Führt ein KAIZen-v0.3-Programm (Kontrollfluss + Register) aus.
    Jeder Aufruf bekommt seinen eigenen, frischen `RegisterPool` -- ein
    Programm kann also nie Register aus einem fremden vorherigen Lauf
    sehen."""
    if not instructions:
        raise KaizenRuntimeError("a KAIZen program must contain at least one instruction")
    parsed = [split_operand_v3(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenRuntimeError("a KAIZen program must contain at least one HALT")

    stack: list[int] = []
    pool = RegisterPool(capacity=register_capacity)
    slots: dict[int, str] = {}
    pc = 0
    steps = 0
    halted = False
    try:
        while pc < len(parsed):
            steps += 1
            if steps > max_steps:
                raise KaizenRuntimeError(f"exceeded max_steps={max_steps} -- likely an infinite loop")
            name, operand = parsed[pc]
            if name == "HALT":
                halted = True
                break
            if name == "PUSH0":
                stack.append(0)
                pc += 1
            elif name == "PUSH1":
                stack.append(1)
                pc += 1
            elif name == "ADD":
                if len(stack) < 2:
                    raise KaizenRuntimeError("ADD requires two values on the stack")
                right = stack.pop()
                left = stack.pop()
                stack.append(left + right)
                pc += 1
            elif name == "DUP":
                if not stack:
                    raise KaizenRuntimeError("DUP requires a value on the stack")
                stack.append(stack[-1])
                pc += 1
            elif name == "POP":
                if not stack:
                    raise KaizenRuntimeError("POP requires a value on the stack")
                stack.pop()
                pc += 1
            elif name == "JMP":
                if len(operand) != 1 or not (0 <= operand[0] < len(parsed)):
                    raise KaizenRuntimeError(f"JMP target out of range: {operand}")
                pc = operand[0]
            elif name == "JZ":
                if not stack:
                    raise KaizenRuntimeError("JZ requires a value on the stack")
                if len(operand) != 1 or not (0 <= operand[0] < len(parsed)):
                    raise KaizenRuntimeError(f"JZ target out of range: {operand}")
                value = stack.pop()
                pc = operand[0] if value == 0 else pc + 1
            elif name == "RALLOC":
                if len(operand) != 2:
                    raise KaizenRuntimeError(f"RALLOC requires (slot, width) operands, got {operand}")
                slot, width_code = operand
                if slot in slots:
                    raise KaizenRuntimeError(f"slot {slot} is already allocated -- RFREE it first")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                register = pool.acquire(width=width, task_id="kaizen")
                slots[slot] = register.register_id
                pc += 1
            elif name == "RFREE":
                if len(operand) != 1:
                    raise KaizenRuntimeError(f"RFREE requires a (slot,) operand, got {operand}")
                register_id = slots.pop(operand[0], None)
                if register_id is None:
                    raise KaizenRuntimeError(f"RFREE on unallocated slot {operand[0]}")
                pool.release(register_id)
                pc += 1
            elif name == "RLOAD":
                if len(operand) != 2:
                    raise KaizenRuntimeError(f"RLOAD requires (slot, width) operands, got {operand}")
                slot, width_code = operand
                register_id = slots.get(slot)
                if register_id is None:
                    raise KaizenRuntimeError(f"RLOAD on unallocated slot {slot}")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                stack.append(pool.read(register_id, view_width=width))
                pc += 1
            elif name == "RSTORE":
                if len(operand) != 2:
                    raise KaizenRuntimeError(f"RSTORE requires (slot, width) operands, got {operand}")
                slot, width_code = operand
                register_id = slots.get(slot)
                if register_id is None:
                    raise KaizenRuntimeError(f"RSTORE on unallocated slot {slot}")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                if not stack:
                    raise KaizenRuntimeError("RSTORE requires a value on the stack")
                value = stack.pop()
                pool.write(register_id, value, view_width=width)
                pc += 1
            else:
                raise KaizenRuntimeError(f"unknown KAIZen instruction: {name!r}")
    except RegisterPoolError as error:
        raise KaizenRuntimeError(str(error)) from error
    finally:
        pool.free_all()

    if not halted:
        raise KaizenRuntimeError("program ran off the end of its instructions without reaching HALT")
    if not stack:
        raise KaizenRuntimeError("program halted with an empty stack, no result")
    return stack[-1]


# -- KAIZen v0.4: Subtraktion (ADR-0215, Owner-Auftrag "4.4 erledigen") ------
#
# `run_v4` ist `run_v3` plus einem einzigen neuen Fall (`SUB`) -- die
# fehlende Zutat für einen echten, herunterzählenden Schleifenzähler
# (v0.2/v0.3 hatten bereits JMP/JZ und Register, aber nur ADD). Keine
# Saettigungs-/Bereichslogik wie `formula_vm.py`s `_sat_u8()` -- der
# KAIZen-Stack arbeitet wie schon bei ADD mit beliebig großen Python-
# Ganzzahlen, ein negatives Ergebnis ist ein gültiger Wert, kein Fehler.
from .isa import split_operand_v4


def run_v4(
    instructions: list[str],
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    register_capacity: int = DEFAULT_REGISTER_CAPACITY,
) -> int:
    """Führt ein KAIZen-v0.4-Programm (Kontrollfluss + Register +
    Subtraktion) aus. Identisch zu `run_v3`, nur mit einem zusaetzlichen
    `SUB`-Fall: `right = stack.pop(); left = stack.pop(); stack.append(
    left - right)` -- dieselbe Operanden-Reihenfolge wie bei `ADD`."""
    if not instructions:
        raise KaizenRuntimeError("a KAIZen program must contain at least one instruction")
    parsed = [split_operand_v4(entry) for entry in instructions]
    if not any(name == "HALT" for name, _ in parsed):
        raise KaizenRuntimeError("a KAIZen program must contain at least one HALT")

    stack: list[int] = []
    pool = RegisterPool(capacity=register_capacity)
    slots: dict[int, str] = {}
    pc = 0
    steps = 0
    halted = False
    try:
        while pc < len(parsed):
            steps += 1
            if steps > max_steps:
                raise KaizenRuntimeError(f"exceeded max_steps={max_steps} -- likely an infinite loop")
            name, operand = parsed[pc]
            if name == "HALT":
                halted = True
                break
            if name == "PUSH0":
                stack.append(0)
                pc += 1
            elif name == "PUSH1":
                stack.append(1)
                pc += 1
            elif name == "ADD":
                if len(stack) < 2:
                    raise KaizenRuntimeError("ADD requires two values on the stack")
                right = stack.pop()
                left = stack.pop()
                stack.append(left + right)
                pc += 1
            elif name == "SUB":
                if len(stack) < 2:
                    raise KaizenRuntimeError("SUB requires two values on the stack")
                right = stack.pop()
                left = stack.pop()
                stack.append(left - right)
                pc += 1
            elif name == "DUP":
                if not stack:
                    raise KaizenRuntimeError("DUP requires a value on the stack")
                stack.append(stack[-1])
                pc += 1
            elif name == "POP":
                if not stack:
                    raise KaizenRuntimeError("POP requires a value on the stack")
                stack.pop()
                pc += 1
            elif name == "JMP":
                if len(operand) != 1 or not (0 <= operand[0] < len(parsed)):
                    raise KaizenRuntimeError(f"JMP target out of range: {operand}")
                pc = operand[0]
            elif name == "JZ":
                if not stack:
                    raise KaizenRuntimeError("JZ requires a value on the stack")
                if len(operand) != 1 or not (0 <= operand[0] < len(parsed)):
                    raise KaizenRuntimeError(f"JZ target out of range: {operand}")
                value = stack.pop()
                pc = operand[0] if value == 0 else pc + 1
            elif name == "RALLOC":
                if len(operand) != 2:
                    raise KaizenRuntimeError(f"RALLOC requires (slot, width) operands, got {operand}")
                slot, width_code = operand
                if slot in slots:
                    raise KaizenRuntimeError(f"slot {slot} is already allocated -- RFREE it first")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                register = pool.acquire(width=width, task_id="kaizen")
                slots[slot] = register.register_id
                pc += 1
            elif name == "RFREE":
                if len(operand) != 1:
                    raise KaizenRuntimeError(f"RFREE requires a (slot,) operand, got {operand}")
                register_id = slots.pop(operand[0], None)
                if register_id is None:
                    raise KaizenRuntimeError(f"RFREE on unallocated slot {operand[0]}")
                pool.release(register_id)
                pc += 1
            elif name == "RLOAD":
                if len(operand) != 2:
                    raise KaizenRuntimeError(f"RLOAD requires (slot, width) operands, got {operand}")
                slot, width_code = operand
                register_id = slots.get(slot)
                if register_id is None:
                    raise KaizenRuntimeError(f"RLOAD on unallocated slot {slot}")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                stack.append(pool.read(register_id, view_width=width))
                pc += 1
            elif name == "RSTORE":
                if len(operand) != 2:
                    raise KaizenRuntimeError(f"RSTORE requires (slot, width) operands, got {operand}")
                slot, width_code = operand
                register_id = slots.get(slot)
                if register_id is None:
                    raise KaizenRuntimeError(f"RSTORE on unallocated slot {slot}")
                width = CODE_WIDTH.get(width_code)
                if width is None:
                    raise KaizenRuntimeError(f"unknown register width code: {width_code}")
                if not stack:
                    raise KaizenRuntimeError("RSTORE requires a value on the stack")
                value = stack.pop()
                pool.write(register_id, value, view_width=width)
                pc += 1
            else:
                raise KaizenRuntimeError(f"unknown KAIZen instruction: {name!r}")
    except RegisterPoolError as error:
        raise KaizenRuntimeError(str(error)) from error
    finally:
        pool.free_all()

    if not halted:
        raise KaizenRuntimeError("program ran off the end of its instructions without reaching HALT")
    if not stack:
        raise KaizenRuntimeError("program halted with an empty stack, no result")
    return stack[-1]
