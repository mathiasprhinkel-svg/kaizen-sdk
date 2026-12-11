# SPDX-License-Identifier: Apache-2.0
"""Optionaler Modellanschluss der KAIZEN-IDE: ein Sprachmodell schlägt eine KIZ-Instruktionsfolge vor.

Der Anschluss ist freiwillig und standardmäßig aus. Ohne ihn arbeitet die IDE vollständig: KAIZEN baut mit seinem eigenen
Entwurf (`entwurf`), der kein Modell braucht. Mit Anschluss fragt die IDE ein Modell erst, wenn der eigene Entwurf keinen Weg
findet, und nimmt nur eine Instruktionsfolge an -- übersetzt und geprüft wird auf der VM, Zielquelltext vom Modell wird
abgelehnt (`programmierjob.agent73_job`). Angesprochen wird eine Adresse, die der Nutzer selbst nennt, in der verbreiteten Form
`POST <adresse>/chat/completions` (die Form lokaler Modellserver). Ein Zugangsschlüssel kommt nur aus der Umgebungsvariablen
`KAIZEN_MODELL_KEY` und wird nie gespeichert oder angezeigt.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

UMGEBUNG_KEY = "KAIZEN_MODELL_KEY"
FRIST_S = 120.0
ANTWORT_HOECHSTENS = 1024 * 1024
_BEFEHL = re.compile(r"[A-Z][A-Z0-9_]*(?::-?[0-9A-Za-z_@.]+)*")
GRUND_AUS = ("kein Modell angeschlossen: der Auftrag läuft nur über den eigenen Entwurf von KAIZEN. Ein eigenes, lokales Modell "
             "schließt man beim Start an (kaizen ide --model-url ADRESSE --model NAME).")


class ModellFehler(RuntimeError):
    """Das angeschlossene Modell lieferte keine verwertbare Instruktionsfolge (Grund im Text)."""


@dataclass(frozen=True)
class Modell:
    adresse: str
    name: str

    def __post_init__(self) -> None:
        teile = urlsplit(self.adresse)
        if teile.scheme not in ("http", "https") or not teile.hostname or teile.username or teile.password:
            raise ValueError("--model-url braucht eine Adresse der Form http://rechner:port/v1 (ohne Zugangsdaten darin)")
        if not self.name.strip():
            raise ValueError("--model fehlt: der Name des Modells am angegebenen Server")

    def stand(self) -> dict[str, Any]:
        return {"angeschlossen": True, "adresse": self.adresse, "modell": self.name,
                "schluessel": bool(os.environ.get(UMGEBUNG_KEY)),
                "hinweis": "optional; das Modell liefert nur eine Instruktionsfolge, geprüft wird auf der VM"}

    def vorschlag(self, zweck: str, testfaelle: list[dict[str, Any]], *, grund: str = "") -> list[str]:
        """Eine Instruktionsfolge zum Zweck; wirft `ModellFehler` mit dem Grund, wenn keine verwertbare kam."""
        from .isa_text import kompakt

        auftrag = (f"Zweck: {zweck}\nTestfälle (JSON): {json.dumps(testfaelle, ensure_ascii=False)}\n"
                   + (f"Der eigene Entwurf fand keinen Weg: {grund}\n" if grund else "")
                   + "Antworte nur mit der KAIZEN-Instruktionsfolge, Instruktionen durch Leerzeichen getrennt, letzte HALT.")
        rumpf = json.dumps({"model": self.name, "temperature": 0, "stream": False,
                            "messages": [{"role": "system", "content": kompakt("de")}, {"role": "user", "content": auftrag}]})
        kopf = {"Content-Type": "application/json"}
        if os.environ.get(UMGEBUNG_KEY):
            kopf["Authorization"] = "Bearer " + os.environ[UMGEBUNG_KEY]
        anfrage = urllib.request.Request(self.adresse.rstrip("/") + "/chat/completions", data=rumpf.encode("utf-8"), headers=kopf)
        try:
            with urllib.request.urlopen(anfrage, timeout=FRIST_S) as antwort:
                daten = json.loads(antwort.read(ANTWORT_HOECHSTENS).decode("utf-8"))
            text = str(daten["choices"][0]["message"]["content"])
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as fehler:
            raise ModellFehler(f"Modell {self.name!r} unter {self.adresse}: {type(fehler).__name__}: {fehler}") from fehler
        folge = folge_aus_text(text)
        if not folge:
            raise ModellFehler(f"Modell {self.name!r} lieferte keine Instruktionsfolge")
        return folge


def folge_aus_text(text: str) -> list[str]:
    """Die Instruktionsfolge aus einer Modellantwort: nur bekannte Befehlsnamen, alles andere fällt weg."""
    from .isa_v5 import OPCODES_V5
    from .isa_v6 import EXT_OPCODES

    bekannt = set(OPCODES_V5) | set(EXT_OPCODES)
    text = re.sub(r"<think>[\s\S]*?</think>", " ", text)
    return [t for t in _BEFEHL.findall(text) if t.split(":", 1)[0] in bekannt]


__all__ = ["GRUND_AUS", "Modell", "ModellFehler", "UMGEBUNG_KEY", "folge_aus_text"]
