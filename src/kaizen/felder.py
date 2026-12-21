# SPDX-License-Identifier: Apache-2.0
"""Feldbefehle der ISA v6 (`VFADD` bis `VFMATMUL`): double als Bitmuster, ein Wert je Speicherzelle.

Owner-Freigabe 20.12.2026 19:36/19:38 MEZ (Bedarf: `docs/BEFEHLSSATZ-LUECKEN.md`). Maßstab für alle Ziele:

* Reihenfolge der Prüfungen: negative Länge, dann jeder Bereich ganz (erst das Ziel, dann a, dann b), dann rechnen --
  ein Fehler hinterlässt den Speicher unverändert. Länge 0 prüft keine Adresse und ändert nichts.
* Gerechnet wird elementweise aufsteigend, Summen beginnen bei 0.0, jedes Produkt wird einzeln gerundet (kein
  verschmolzenes Multiplizieren-Addieren). Überlappende Bereiche sind damit festgelegt.
* Die Arbeit zählt auf das Schrittbudget: `arbeit // 16` zusätzliche Schritte.
"""
from __future__ import annotations

import inspect
from typing import Any

from .isa_v6 import bits_to_float as b2f
from .isa_v6 import float_to_bits as f2b

#: Befehl -> Zahl der Werte, die er vom Stapel nimmt
FELDBEFEHLE = {"VFADD": 4, "VFMUL": 4, "VFSCALE": 4, "VFSUM": 2, "VFDOT": 3, "VFMATMUL": 6}
ARBEIT_JE_SCHRITT = 16


def feld_rechnen(name: str, args: list[int], stack: list[int], mem: dict[int, int], zellen: int, fehler: Any) -> int:
    """Einen Feldbefehl ausführen; `args` in Stapelreihenfolge (unterstes zuerst). Liefert die zusätzlichen Schritte."""
    def bereich(adresse: int, anzahl: int) -> None:
        if anzahl > 0 and not (0 <= adresse < zellen and anzahl <= zellen - adresse):
            fehler("address outside memory")

    def werte(adresse: int, anzahl: int) -> list[float]:
        return [b2f(mem.get(i, 0)) for i in range(adresse, adresse + anzahl)]

    if name == "VFMATMUL":
        ziel, a, b, m, k, n = args
        if m < 0 or k < 0 or n < 0:
            fehler("VFMATMUL with a negative length")
        if m == 0 or n == 0:
            return 0
        if m > zellen or k > zellen or n > zellen:
            fehler("address outside memory")
        bereich(ziel, m * n)
        bereich(a, m * k)
        bereich(b, k * n)
        for i in range(m):
            for j in range(n):
                summe = 0.0
                for q in range(k):
                    summe += b2f(mem.get(a + i * k + q, 0)) * b2f(mem.get(b + q * n + j, 0))
                mem[ziel + i * n + j] = f2b(summe)
        return m * k * n // 16
    n = args[-1]
    if n < 0:
        fehler(f"{name} with a negative length")
    if name == "VFSUM":
        bereich(args[0], n)
        summe = 0.0
        for x in werte(args[0], n):
            summe += x
        stack.append(f2b(summe))
    elif name == "VFDOT":
        bereich(args[0], n)
        bereich(args[1], n)
        summe = 0.0
        for x, y in zip(werte(args[0], n), werte(args[1], n)):
            summe += x * y
        stack.append(f2b(summe))
    else:
        ziel, a, b = args[0], args[1], args[2]
        bereich(ziel, n)
        bereich(a, n)
        if name != "VFSCALE":
            bereich(b, n)
        for i in range(n):
            x = b2f(mem.get(a + i, 0))
            y = b2f(b) if name == "VFSCALE" else b2f(mem.get(b + i, 0))
            mem[ziel + i] = f2b(x + y if name == "VFADD" else x * y)
    return n // 16


def als_python_quelltext(einrueckung: str = "    ") -> str:
    """`feld_rechnen` zum Einbetten ins Python-Ziel (dort heißen die Wandler ebenso `b2f` und `f2b`)."""
    quelle = inspect.getsource(feld_rechnen).replace(", fehler: Any)", ", fehler)")
    return "\n".join(einrueckung + z if z.strip() else "" for z in quelle.splitlines())


__all__ = ["ARBEIT_JE_SCHRITT", "FELDBEFEHLE", "als_python_quelltext", "feld_rechnen"]
