# SPDX-License-Identifier: Apache-2.0
"""Abdeckungsmatrix Befehl × Ziel -- gemessen am Übersetzer, keine Handliste.

Für jeden Befehl der ISA (Grundbefehle und Escape-Erweiterung) entsteht ein kleinstes Programm `[Befehl, HALT]`; jeder
Zielübersetzer wird damit wirklich aufgerufen. Nimmt er es an, ist der Befehl im Ziel darstellbar, sonst steht seine
Ablehnung als Grund da. Das belegt die Übersetzung, nicht die Gleichheit der Ergebnisse: die prüft die Rundreise je Ziel
gegen die VM (`tests/test_kaizen_zielmatrix.py`, `programmierjob`).
"""
from __future__ import annotations

from typing import Any

from .bitcode import TARGETS, compile_bitcode_to
from .isa import KaizenDecodeError
from .isa_v5 import OPERAND_FIELDS_V5
from .isa_v6 import all_instructions

#: die Ziele, die der Vertrag `kaizen.ki/1` als vollständig führt (Owner 12.11.2026: Python, C99, JavaScript, Arduino, CUDA)
HAUPTZIELE = ("python", "c", "javascript", "arduino", "cuda")
#: Ziele, die das Programm beim Übersetzen ausführen (Seitenstruktur) -- kein Übersetzer je Befehl, nicht in der Matrix
AUSFUEHRENDE_ZIELE = frozenset({"seite", "seite_js"})

_zwischen: dict[tuple[str, ...], dict[str, Any]] = {}


def kleinstes_programm(befehl: str) -> list[str]:
    if befehl == "HOSTCALL":
        return ["PUSHI:1", "HOSTCALL", "HALT"]   # die Kennung muss eine Konstante sein (Katalog kaizen.fremd/1)
    return [befehl + "".join(":0" for _ in OPERAND_FIELDS_V5.get(befehl, ())), "HALT"]


def matrix(ziele: tuple[str, ...] | None = None) -> dict[str, Any]:
    """`{ziele, befehle, zeilen: {Befehl: {Ziel: true | Grund}}, abdeckung: {Ziel: {darstellbar, fehlt: [...]}}}`."""
    from .ki import packen

    gewaehlt = tuple(z for z in (ziele or HAUPTZIELE) if z in TARGETS and z not in AUSFUEHRENDE_ZIELE and z != "vm")
    if gewaehlt in _zwischen:
        return _zwischen[gewaehlt]
    befehle = list(all_instructions())
    zeilen: dict[str, dict[str, Any]] = {}
    for befehl in befehle:
        bitcode = packen(kleinstes_programm(befehl))
        zeile: dict[str, Any] = {}
        for name in gewaehlt:
            try:
                compile_bitcode_to(name, bitcode)
                zeile[name] = True
            except KaizenDecodeError as fehler:
                zeile[name] = str(fehler)
        zeilen[befehl] = zeile
    abdeckung = {name: {"darstellbar": sum(1 for b in befehle if zeilen[b][name] is True),
                        "fehlt": [b for b in befehle if zeilen[b][name] is not True]} for name in gewaehlt}
    aus = {"ziele": list(gewaehlt), "befehle": len(befehle), "zeilen": zeilen, "abdeckung": abdeckung,
           "bedeutung": "darstellbar = der Übersetzer nimmt den Befehl an; die Ergebnisgleichheit belegt die Rundreise je Ziel"}
    _zwischen[gewaehlt] = aus
    return aus


def als_markdown(ziele: tuple[str, ...] | None = None) -> str:
    """Die Matrix als Tabelle für die Doku (erzeugt)."""
    m = matrix(ziele)
    kopf = "| Befehl | " + " | ".join(m["ziele"]) + " |"
    z = [kopf, "|---|" + "---|" * len(m["ziele"])]
    for befehl, zeile in m["zeilen"].items():
        z.append(f"| `{befehl}` | " + " | ".join("ja" if zeile[n] is True else "nein" for n in m["ziele"]) + " |")
    z.append("| **darstellbar** | " + " | ".join(f"{m['abdeckung'][n]['darstellbar']} von {m['befehle']}" for n in m["ziele"]) + " |")
    return "\n".join(z) + "\n"


__all__ = ["AUSFUEHRENDE_ZIELE", "HAUPTZIELE", "als_markdown", "kleinstes_programm", "matrix"]
