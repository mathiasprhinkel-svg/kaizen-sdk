# SPDX-License-Identifier: Apache-2.0
"""KAIZen v0.3 (ADR-0104) -- dynamischer Register-Pool.

Owner-Idee (`docs/KAIZEN_LANG_PLAN.md`, 2026-09-13): keine feste Anzahl
benannter Register (kein AX/BX/CX/DX-Limit) -- ein Register wird mit
angeforderter Breite aus einem freien Pool geholt, benutzt, wieder
freigegeben. Reales Vorbild: modernes Register-Renaming in x86-CPUs (die
sichtbaren Namen sind bereits nur Aliase auf einen größeren, dynamisch
zugewiesenen physischen Pool) -- bei einer virtuellen Maschine ohne
Transistor-Zwang ist das die konsequentere Lösung als eine kuenstliche
Obergrenze.

Baugleich zum FREE/BUSY-Respezialisierungs-Prinzip des VCA-Blockpools
(`vca.blocks.BlockPool`) -- aber bewusst KEIN Import von dort:
KAIZen und VCA bleiben unabhängige Module, dieselbe bewaehrte Form wird
zweimal angewendet, nicht einmal gebaut und geteilt."""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from enum import Enum


class RegisterWidth(str, Enum):
    BIT = "BIT"
    BYTE = "BYTE"
    WORD = "WORD"
    DWORD = "DWORD"


# Gestaffelter Breitenzugriff wie x86 (AL/AX/EAX-Prinzip): eine physische
# Speicherzelle, mehrere benannte Sichten unterschiedlicher Breite darauf.
# WIDTH_CODE ist die 2-Bit-Kodierung dieser Breite für die KAIZen-v0.3-
# Opcodes (RALLOC/RLOAD/RSTORE), siehe isa.py OPERAND_FIELDS_V3 -- genau
# 4 Werte für 2 Bit, kein verschwendeter/unbelegter Code.
WIDTH_BITS: dict[RegisterWidth, int] = {
    RegisterWidth.BIT: 1,
    RegisterWidth.BYTE: 8,
    RegisterWidth.WORD: 16,
    RegisterWidth.DWORD: 32,
}
WIDTH_CODE: dict[RegisterWidth, int] = {
    RegisterWidth.BIT: 0,
    RegisterWidth.BYTE: 1,
    RegisterWidth.WORD: 2,
    RegisterWidth.DWORD: 3,
}
CODE_WIDTH: dict[int, RegisterWidth] = {code: width for width, code in WIDTH_CODE.items()}

# Deklarierter Konfigurations-Deckel, KEINE gemessene Hardwaregrenze --
# gleiches Ehrlichkeits-Muster wie `vca.blocks.BlockPool`s GPU-Default (1).
DEFAULT_REGISTER_CAPACITY = 256


class RegisterState(str, Enum):
    FREE = "FREE"
    BUSY = "BUSY"


@dataclass
class Register:
    register_id: str
    width: RegisterWidth
    state: RegisterState
    value: int
    task_id: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "register_id": self.register_id,
            "width": self.width.value,
            "state": self.state.value,
            "value": self.value,
            "task_id": self.task_id,
        }


class RegisterPoolError(RuntimeError):
    """Der Pool kann eine Anfrage nicht real erfüllen (z. B. Kapazität
    erschoepft, eine View-Breite größer als die physische Register-
    breite, ein Wert der nicht in die View passt) -- nie ein stiller
    Fehlwert."""


class RegisterPool:
    """Verwaltet Register mit einem realen FREE/BUSY-Lebenszyklus.
    `acquire()` respezialisiert ein freies Register BELIEBIGER vorheriger
    Breite (nicht nur gleichbreite) -- die reale Umsetzung von "ein
    Register kann BYTE -> DWORD -> WORD sein, dann zurück in den Pool",
    genau wie `vca.blocks.BlockPool` es für `BlockType` tut."""

    def __init__(self, *, capacity: int = DEFAULT_REGISTER_CAPACITY) -> None:
        self._capacity = capacity
        self._registers: dict[str, Register] = {}
        self._lock = threading.Lock()

    def acquire(self, *, width: RegisterWidth, task_id: str) -> Register:
        with self._lock:
            for register in self._registers.values():
                if register.state is RegisterState.FREE:
                    register.width = width
                    register.state = RegisterState.BUSY
                    register.value = 0
                    register.task_id = task_id
                    return register

            if len(self._registers) >= self._capacity:
                raise RegisterPoolError(
                    f"no FREE register available and capacity ceiling reached "
                    f"({len(self._registers)}/{self._capacity})"
                )

            register = Register(
                register_id=uuid.uuid4().hex,
                width=width,
                state=RegisterState.BUSY,
                value=0,
                task_id=task_id,
            )
            self._registers[register.register_id] = register
            return register

    def release(self, register_id: str) -> None:
        with self._lock:
            register = self._registers.get(register_id)
            if register is None:
                raise KeyError(f"unknown register_id: {register_id}")
            register.state = RegisterState.FREE
            register.task_id = None

    def read(self, register_id: str, *, view_width: RegisterWidth) -> int:
        """Liest den Registerwert durch eine Sicht der Breite `view_width`.
        Eine Sicht breiter als die tatsaechlich allozierte physische
        Breite wäre erfundener Inhalt -- echter Fehler statt geraten."""
        with self._lock:
            register = self._require_busy(register_id)
            if WIDTH_BITS[view_width] > WIDTH_BITS[register.width]:
                raise RegisterPoolError(
                    f"view width {view_width.value} exceeds allocated register "
                    f"width {register.width.value}"
                )
            mask = (1 << WIDTH_BITS[view_width]) - 1
            return register.value & mask

    def write(self, register_id: str, value: int, *, view_width: RegisterWidth) -> None:
        """Schreibt in die unteren `view_width`-Bits der physischen Zelle
        (wie x86 AL-in-AX) -- die Bits OBERHALB der Sicht bleiben
        unverändert stehen, es wird nie stillschweigend abgeschnitten:
        ein Wert, der nicht in die Sicht passt, ist ein echter Fehler."""
        with self._lock:
            register = self._require_busy(register_id)
            if WIDTH_BITS[view_width] > WIDTH_BITS[register.width]:
                raise RegisterPoolError(
                    f"view width {view_width.value} exceeds allocated register "
                    f"width {register.width.value}"
                )
            view_bits = WIDTH_BITS[view_width]
            if not (0 <= value < (1 << view_bits)):
                raise RegisterPoolError(
                    f"value {value} does not fit in a {view_width.value} view ({view_bits} bits)"
                )
            full_mask = (1 << WIDTH_BITS[register.width]) - 1
            view_mask = (1 << view_bits) - 1
            register.value = (register.value & ~view_mask & full_mask) | value

    def _require_busy(self, register_id: str) -> Register:
        register = self._registers.get(register_id)
        if register is None:
            raise KeyError(f"unknown register_id: {register_id}")
        if register.state is not RegisterState.BUSY:
            raise RegisterPoolError(f"register {register_id} is not BUSY")
        return register

    def free_all(self) -> int:
        with self._lock:
            freed = 0
            for register in self._registers.values():
                if register.state is RegisterState.BUSY:
                    register.state = RegisterState.FREE
                    register.task_id = None
                    freed += 1
            return freed

    def counts_by_state(self) -> dict[str, int]:
        with self._lock:
            counts = {RegisterState.FREE.value: 0, RegisterState.BUSY.value: 0}
            for register in self._registers.values():
                counts[register.state.value] += 1
            return counts

    def snapshot(self) -> list[dict[str, object]]:
        with self._lock:
            return [register.as_dict() for register in self._registers.values()]
