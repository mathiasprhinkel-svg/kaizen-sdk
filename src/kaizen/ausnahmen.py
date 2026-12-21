# SPDX-License-Identifier: Apache-2.0
"""Ausnahmen der ISA v6: `TRY`, `ENDTRY`, `THROW` und die fangbaren Fehler der Maschine.

Owner-Freigabe 20.12.2026 19:36 MEZ (Bedarf: `docs/BEFEHLSSATZ-LUECKEN.md`). Die Regeln gelten in jedem Ziel gleich:

* Ein Handler merkt Ziel, Stapeltiefe und Aufruftiefe. Höchstens `HANDLER_MAX` liegen übereinander.
* Beim Fangen liegt der Stapel auf der gemerkten Tiefe, darüber der Code; der Handler ist verbraucht.
* Fangbar sind nur Fehler, die in jedem Ziel an derselben Stelle eintreten (`fehlercode`). Grenzen der Maschine
  (Schritte, Stapel, Aufruftiefe, Ausgabepuffer) und Programmfehler (leerer Stapel, `RET` ohne `CALL`) bleiben
  Laufzeitfehler.
* Hat der geschützte Teil Werte unterhalb der gemerkten Tiefe verbraucht, ist der Zustand nicht wiederherstellbar: der
  Fehler bleibt ein Laufzeitfehler.
* `RET` aus der Funktion, die das `TRY` gesetzt hat, nimmt den Handler mit.
"""
from __future__ import annotations

#: so viele Handler liegen höchstens übereinander (die native VM hält sie ohne Speicheranforderung)
HANDLER_MAX = 32
CODE_DIVISION = -1
CODE_ADRESSE = -2
CODE_WERT = -3
#: Textteile der Laufzeitmeldungen -> Code. Jedes Ziel trägt dieselbe Liste; alles andere ist nicht fangbar.
FANGBAR: tuple[tuple[str, int], ...] = (
    ("by zero", CODE_DIVISION),
    ("outside memory", CODE_ADRESSE), ("outside the stack", CODE_ADRESSE), ("outside the field", CODE_ADRESSE),
    ("NaN or infinity", CODE_WERT), ("negative", CODE_WERT), ("invalid argument", CODE_WERT),
    ("too large for float", CODE_WERT), ("no more input", CODE_WERT),
)
#: Befehle, die einen fangbaren Fehler auslösen können (Verifier: Kante zum Handler)
FANGBARE_BEFEHLE = frozenset({
    "DIV", "MOD", "DIVU", "MODU", "DIVU32", "MODU32", "FDIV", "LOADI", "STOREI", "LOADB", "STOREB", "MEMCPY", "MEMSET",
    "MEMCMP", "PICK", "INAT", "IN", "FTOI", "FSQRT", "FFLOOR", "FRINT", "F32DEMOTE", "HOSTCALL", "VFADD", "VFMUL",
    "VFSCALE", "VFSUM", "VFDOT", "VFMATMUL"})


def fehlercode(meldung: str) -> int:
    """Code eines fangbaren Fehlers oder 0."""
    for teil, code in FANGBAR:
        if teil in meldung:
            return code
    return 0


__all__ = ["CODE_ADRESSE", "CODE_DIVISION", "CODE_WERT", "FANGBAR", "FANGBARE_BEFEHLE", "HANDLER_MAX", "fehlercode"]
