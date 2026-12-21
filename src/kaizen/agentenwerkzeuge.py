# SPDX-License-Identifier: Apache-2.0
"""Werkzeugschnittstelle für Agenten: Beschreibung mit JSON-Schema und ein stdio-Dienst (Vertrag `kaizen.ki/1`).

Sechs Werkzeuge -- `kiz_kompilieren`, `kiz_pruefen`, `kiz_ausfuehren`, `kiz_ziel`, `isa_beschreiben`, `kiz_naechste` --, jedes mit Schema
für Ein- und Ausgabe (JSON Schema 2020-12, nur der Teil, den `_pruefe` selbst prüfen kann). Dieselbe Beschreibung gibt es
in drei Formen, ohne Umbau und ohne fremde Bibliothek:

* `als_mcp()`        -- `tools/list` eines MCP-Servers (`name`, `description`, `inputSchema`, `outputSchema`);
* `als_anthropic()`  -- Tool-Definitionen mit `input_schema`;
* `als_openai()`     -- Funktionsdefinitionen (`type: function`, `parameters`).

Der Dienst (`dienst()`, Kommandozeile `kaizen dienst`) spricht JSON-RPC 2.0, eine Nachricht je Zeile auf stdin/stdout:
`initialize`, `ping`, `tools/list`, `tools/call`. Das ist der stdio-Transport des Model Context Protocol; jeder Agent,
der Zeilen schreiben und lesen kann, kommt aber auch ohne MCP damit aus. Der Dienst hält keinen Zustand, öffnet keine
Datei und kein Netz und braucht keinen Wirt.
"""
from __future__ import annotations

import json
import sys
from typing import Any, Callable, TextIO

from . import ki

PROTOKOLL = "2025-06-18"
DIENSTNAME = "kaizen"
#: Zeilenlänge, die der Dienst annimmt (Bitcode als Hex und Testfälle passen hinein)
ZEILE_HOECHSTENS = 16 * 1024 * 1024

_ZAHLEN = {"type": "array", "items": {"type": "integer"}, "maxItems": ki.EINGABEN_HOECHSTENS}
_BITCODE = {"type": "string", "pattern": "^([0-9a-fA-F]{2})+$",
            "description": "das Programm: KIZ-Container als Hex-Zeichenkette (Ausgabe von kiz_kompilieren)"}
_FEHLER = {"type": "object", "required": ["art", "text"],
           "properties": {"art": {"type": "string", "enum": sorted(ki.FEHLERARTEN)}, "text": {"type": "string"},
                          "reparatur": {"type": "array", "items": {"type": "object"}}}}


def _ausgabe(felder: dict[str, Any], pflicht: list[str]) -> dict[str, Any]:
    """Jede Antwort: `vertrag`, `ok`; bei `ok: false` nur `fehler`, bei `ok: true` die Pflichtfelder des Werkzeugs."""
    return {"type": "object", "required": ["vertrag", "ok"],
            "properties": {"vertrag": {"type": "string", "const": ki.VERTRAG}, "ok": {"type": "boolean"}, "fehler": _FEHLER, **felder},
            "x-pflicht-bei-ok": pflicht}


_KOPF = {"bitcode_hex": _BITCODE, "sha256": {"type": "string"}, "bytes": {"type": "integer"},
         "instruktionen": {"type": "integer"}, "pruefsumme": {"type": ["string", "null"]}, "isa_version": {"type": "integer"},
         "erweitert": {"type": "boolean"}}
_KOPF_PFLICHT = ["bitcode_hex", "sha256", "bytes", "instruktionen", "erweitert"]

WERKZEUGE: tuple[dict[str, Any], ...] = (
    {
        "name": "kiz_kompilieren",
        "funktion": "kompilieren",
        "beschreibung": ("Baut aus einer KAIZEN-Instruktionsfolge den KIZ-Bitcode. Der Bitcode ist das Programm; alle "
                         "weiteren Werkzeuge nehmen 'bitcode_hex'. Instruktionen: NAME oder NAME:operand (siehe "
                         "isa_beschreiben); im Feld 'text' setzt 'name:' eine Sprungmarke und '@name' benutzt sie."),
        "eingabe": {"type": "object", "additionalProperties": False,
                    "properties": {
                        "instruktionen": {"type": "array", "items": {"type": "string"}, "minItems": 1,
                                          "description": "eine Instruktion je Eintrag, z. B. [\"IN\", \"IN\", \"ADD\", \"OUT\", \"HALT\"]"},
                        "text": {"type": "string", "description": "dasselbe als Text: Instruktionen durch Leerraum getrennt, "
                                                                   "';' oder '#' beginnt einen Kommentar"}}},
        "ausgabe": _ausgabe(_KOPF, _KOPF_PFLICHT),
    },
    {
        "name": "kiz_pruefen",
        "funktion": "pruefen",
        "beschreibung": ("Prüft einen Bitcode ohne ihn auszuführen: Container und Prüfsumme, Befehle, Sprungziele, "
                         "Stapeltiefe, Erreichbarkeit; mit z3=true zusätzlich Division durch null bis zur Entroll-Schranke. "
                         "'gueltig' heißt: kein Befund widerspricht."),
        "eingabe": {"type": "object", "additionalProperties": False, "required": ["bitcode_hex"],
                    "properties": {"bitcode_hex": _BITCODE,
                                   "z3": {"type": "boolean", "description": "Z3 benutzen, wenn installiert (Vorgabe nein)"},
                                   "entrollen": {"type": "integer", "minimum": 1, "maximum": 4096}}},
        "ausgabe": _ausgabe({**_KOPF, "gueltig": {"type": "boolean"}, "pruefbar": {"type": "boolean"},
                             "befunde": {"type": "array", "items": {"type": "object"}},
                             "reparatur": {"type": "array", "items": {"type": "object"}}}, ["gueltig", "pruefbar", "befunde"]),
    },
    {
        "name": "kiz_ausfuehren",
        "funktion": "ausfuehren",
        "beschreibung": ("Führt einen Bitcode auf der KAIZEN-VM aus, einmal je Testfall. Ein Testfall hat 'eingaben' (Werte "
                         "für IN) und 'erwartet' (die Ausgabeliste von OUT). 'alle_bestanden' ist die Freigabe für den "
                         "Zielschritt. Grenzen: 'max_schritte' und optional 'frist_s' (Wandzeit, eigener Prozess)."),
        "eingabe": {"type": "object", "additionalProperties": False, "required": ["bitcode_hex"],
                    "properties": {
                        "bitcode_hex": _BITCODE,
                        "testfaelle": {"type": "array", "minItems": 1, "maxItems": ki.TESTFAELLE_HOECHSTENS,
                                       "items": {"type": "object", "additionalProperties": False,
                                                 "properties": {"eingaben": _ZAHLEN, "erwartet": _ZAHLEN}}},
                        "eingaben": _ZAHLEN,
                        "max_schritte": {"type": "integer", "minimum": 1, "maximum": ki.SCHRITTE_HOECHSTENS},
                        "frist_s": {"type": "number", "exclusiveMinimum": 0, "maximum": ki.FRIST_HOECHSTENS_S}}},
        "ausgabe": _ausgabe({"sha256": {"type": "string"}, "laeufe": {"type": "array", "items": {"type": "object"}},
                             "testfaelle": {"type": "integer"}, "bestanden": {"type": "integer"},
                             "alle_bestanden": {"type": "boolean"}, "grenzen": {"type": "object"}},
                            ["laeufe", "testfaelle", "bestanden", "alle_bestanden"]),
    },
    {
        "name": "kiz_ziel",
        "funktion": "ziel",
        "beschreibung": ("Der Zielschritt: übersetzt einen Bitcode in Quelltext des Ziels (python, c, javascript, arduino, "
                         "cuda und weitere). Erst hier entsteht lesbarer Text. Ohne 'ziel' kommt die Zielliste mit Sprache, "
                         "Zahlentyp und Abweichung von der VM; mit 'bitcode_hex' dazu, ob das Programm je Ziel darstellbar ist."),
        "eingabe": {"type": "object", "additionalProperties": False,
                    "properties": {"bitcode_hex": _BITCODE,
                                   "ziel": {"type": "string", "description": "Zielname aus der Zielliste"},
                                   "optionen": {"type": "object", "description": "benannte Schalter des Übersetzers, z. B. "
                                                                                 "{\"function_name\": \"summe\"}"}}},
        "ausgabe": _ausgabe({"quelltext": {"type": "string"}, "quelltext_sha256": {"type": "string"}, "ziel": {"type": "string"},
                             "sprache": {"type": ["string", "null"]}, "zahlen": {"type": ["string", "null"]},
                             "abweichung": {"type": ["string", "null"]}, "endung": {"type": ["string", "null"]},
                             "ziele": {"type": "array", "items": {"type": "object"}}}, []),
    },
    {
        "name": "isa_beschreiben",
        "funktion": "isa_beschreiben",
        "beschreibung": ("Beschreibt den KAIZEN-Befehlssatz: 'kompakt' als knapper Text für den Kontext eines Modells "
                         "(Befehle, Kodierung, Grenzen, ausgeführte Beispiele), 'json' als Tabelle, 'zielmatrix' als "
                         "Abdeckung Befehl × Ziel, 'grammatik' als GBNF für grammatikgeführte Ausgabe. Vor dem ersten kiz_kompilieren einmal lesen."),
        "eingabe": {"type": "object", "additionalProperties": False,
                    "properties": {"form": {"type": "string", "enum": ["kompakt", "json", "zielmatrix", "grammatik"]}}},
        "ausgabe": _ausgabe({"form": {"type": "string"}, "text": {"type": "string"}, "isa": {"type": "object"},
                             "zielmatrix": {"type": "object"}, "sha256": {"type": "string"}}, ["form"]),
    },
    {
        "name": "kiz_naechste",
        "funktion": "naechste",
        "beschreibung": ("Geführte Erzeugung: nennt zu einem Programmanfang die Befehle, die als Nächstes stehen dürfen "
                         "(aus Stapeltiefe, Sprungzielen, Aufrufen und Handlern), die gesetzten und offenen Sprungmarken und "
                         "ob das Programm vollständig ist. 'gesperrt' nennt zu jedem Grund die Befehle, die jetzt nicht gehen."),
        "eingabe": {"type": "object", "additionalProperties": False,
                    "properties": {
                        "instruktionen": {"type": "array", "items": {"type": "string"},
                                          "description": "die bisherigen Zeilen, auch leer; 'name:' setzt eine Sprungmarke"},
                        "text": {"type": "string", "description": "dasselbe als Text"}}},
        "ausgabe": _ausgabe({"befehle": {"type": "object"}, "sprungmarken": {"type": "object"},
                             "marken": {"type": "array", "items": {"type": "string"}}, "ende": {"type": "boolean"},
                             "gesperrt": {"type": "array", "items": {"type": "object"}}, "erreichbar": {"type": "boolean"},
                             "tiefe": {"type": ["integer", "null"]}, "instruktionen": {"type": "integer"},
                             "register": {"type": "array", "items": {"type": "integer"}}},
                            ["befehle", "sprungmarken", "marken", "ende", "gesperrt"]),
    },
)

_NACH_NAME: dict[str, dict[str, Any]] = {w["name"]: w for w in WERKZEUGE}


# ---------------------------------------------------------------------- Schema prüfen (der benutzte Teil von JSON Schema)
_TYPEN: dict[str, Callable[[Any], bool]] = {
    "object": lambda w: isinstance(w, dict), "array": lambda w: isinstance(w, list), "string": lambda w: isinstance(w, str),
    "boolean": lambda w: isinstance(w, bool), "null": lambda w: w is None,
    "integer": lambda w: isinstance(w, int) and not isinstance(w, bool),
    "number": lambda w: isinstance(w, (int, float)) and not isinstance(w, bool),
}


def _pruefe(wert: Any, schema: dict[str, Any], ort: str = "") -> str | None:
    """Erster Verstoß als Text oder `None`. Kennt type, const, enum, pattern, required, properties, additionalProperties,
    items, minItems, maxItems, minimum, maximum, exclusiveMinimum -- mehr benutzen die Werkzeugschemata nicht."""
    import re

    typ = schema.get("type")
    if typ is not None:
        typen = typ if isinstance(typ, list) else [typ]
        if not any(_TYPEN[t](wert) for t in typen):
            return f"{ort or 'Anfrage'}: erwartet {' oder '.join(typen)}"
    if "const" in schema and wert != schema["const"]:
        return f"{ort}: erwartet {schema['const']!r}"
    if "enum" in schema and wert not in schema["enum"]:
        return f"{ort}: erwartet einen von {schema['enum']}"
    if isinstance(wert, str) and "pattern" in schema and not re.search(schema["pattern"], wert):
        return f"{ort}: passt nicht zum Muster {schema['pattern']}"
    if isinstance(wert, (int, float)) and not isinstance(wert, bool):
        if "minimum" in schema and wert < schema["minimum"]:
            return f"{ort}: kleiner als {schema['minimum']}"
        if "maximum" in schema and wert > schema["maximum"]:
            return f"{ort}: größer als {schema['maximum']}"
        if "exclusiveMinimum" in schema and wert <= schema["exclusiveMinimum"]:
            return f"{ort}: muss größer als {schema['exclusiveMinimum']} sein"
    if isinstance(wert, list):
        if len(wert) < schema.get("minItems", 0):
            return f"{ort}: weniger als {schema['minItems']} Einträge"
        if "maxItems" in schema and len(wert) > schema["maxItems"]:
            return f"{ort}: mehr als {schema['maxItems']} Einträge"
        if "items" in schema:
            for n, eintrag in enumerate(wert):
                verstoss = _pruefe(eintrag, schema["items"], f"{ort}[{n}]")
                if verstoss:
                    return verstoss
    if isinstance(wert, dict):
        for name in schema.get("required", ()):
            if name not in wert:
                return f"{ort or 'Anfrage'}: Feld '{name}' fehlt"
        felder = schema.get("properties", {})
        for name, inhalt in wert.items():
            if name in felder:
                verstoss = _pruefe(inhalt, felder[name], f"{ort}.{name}" if ort else name)
                if verstoss:
                    return verstoss
            elif schema.get("additionalProperties") is False:
                return f"{ort or 'Anfrage'}: unbekanntes Feld '{name}'"
    return None


def ausgabe_pruefen(name: str, antwort: dict[str, Any]) -> str | None:
    """Eine Antwort gegen das Ausgabeschema ihres Werkzeugs prüfen (für Tests und für misstrauische Verbraucher)."""
    schema = _NACH_NAME[name]["ausgabe"]
    verstoss = _pruefe(antwort, schema)
    if verstoss:
        return verstoss
    if antwort.get("ok"):
        fehlend = [f for f in schema["x-pflicht-bei-ok"] if f not in antwort]
        return f"Feld '{fehlend[0]}' fehlt" if fehlend else None
    return None if "fehler" in antwort else "Feld 'fehler' fehlt"


# ---------------------------------------------------------------------- aufrufen
def aufrufen(name: str, argumente: dict[str, Any] | None = None, *, sprache: str = "de") -> dict[str, Any]:
    """Ein Werkzeug beim Namen rufen. Antwortet immer mit einem Wörterbuch des Vertrags, nie mit einer Ausnahme. `sprache`
    betrifft nur die Textwerte (Kommandozeile und Dienst); Feldnamen und Fehlerarten gehören zum Vertrag."""
    antwort = _aufrufen(name, argumente)
    if sprache != "en":
        return antwort
    from . import isa_text
    from .meldungen_en import antwort_englisch

    if name == "isa_beschreiben" and antwort.get("ok"):
        if "text" in antwort:
            return {**antwort, "text": isa_text.kompakt("en")}
        if "isa" in antwort:
            return {**antwort, "isa": isa_text.tabelle("en")}
    if name == "kiz_ziel" and antwort.get("ok") and isinstance(antwort.get("quelltext"), str):
        import hashlib

        from .zieltext_en import englisch as zieltext_englisch

        quelltext = zieltext_englisch(str(antwort["ziel"]), antwort["quelltext"])
        antwort = {**antwort, "quelltext": quelltext, "quelltext_sha256": hashlib.sha256(quelltext.encode("utf-8")).hexdigest()}
    return antwort_englisch(antwort)


def _aufrufen(name: str, argumente: dict[str, Any] | None = None) -> dict[str, Any]:
    werkzeug = _NACH_NAME.get(name)
    if werkzeug is None:
        return {"vertrag": ki.VERTRAG, "ok": False,
                "fehler": {"art": "WERKZEUG_UNBEKANNT", "text": f"unbekanntes Werkzeug {name!r}; bekannt: {sorted(_NACH_NAME)}"}}
    argumente = {} if argumente is None else argumente
    verstoss = _pruefe(argumente, werkzeug["eingabe"])
    if verstoss:
        return {"vertrag": ki.VERTRAG, "ok": False, "fehler": {"art": "ANFRAGE", "text": verstoss}}
    return ki.FUNKTIONEN[werkzeug["funktion"]](argumente)


# ---------------------------------------------------------------------- Beschreibungen
def beschreibung() -> dict[str, Any]:
    """Die eigene, neutrale Form: Vertrag, Werkzeuge mit Ein- und Ausgabeschema, Fehlerarten, Arbeitsweg."""
    return {"vertrag": ki.VERTRAG, "dienst": DIENSTNAME,
            "arbeitsweg": ["isa_beschreiben", "kiz_kompilieren", "kiz_pruefen", "kiz_ausfuehren", "kiz_ziel"],
            "fehlerarten": dict(ki.FEHLERARTEN),
            "werkzeuge": [{"name": w["name"], "beschreibung": w["beschreibung"], "eingabe": w["eingabe"], "ausgabe": w["ausgabe"]}
                          for w in WERKZEUGE]}


def als_mcp() -> list[dict[str, Any]]:
    return [{"name": w["name"], "description": w["beschreibung"], "inputSchema": w["eingabe"], "outputSchema": w["ausgabe"]}
            for w in WERKZEUGE]


def als_anthropic() -> list[dict[str, Any]]:
    return [{"name": w["name"], "description": w["beschreibung"], "input_schema": w["eingabe"]} for w in WERKZEUGE]


def als_openai() -> list[dict[str, Any]]:
    return [{"type": "function", "function": {"name": w["name"], "description": w["beschreibung"], "parameters": w["eingabe"]}}
            for w in WERKZEUGE]


FORMEN: dict[str, Callable[[], Any]] = {"kaizen": beschreibung, "mcp": als_mcp, "anthropic": als_anthropic, "openai": als_openai}


# ---------------------------------------------------------------------- stdio-Dienst (JSON-RPC 2.0, eine Nachricht je Zeile)
def _meldung(text: str, sprache: str) -> str:
    if sprache != "en":
        return text
    from .meldungen_en import englisch

    return englisch(text)


def _rpc_fehler(kennung: Any, code: int, text: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": kennung, "error": {"code": code, "message": text}}


def bearbeiten(nachricht: Any, *, sprache: str = "de") -> dict[str, Any] | None:
    """Eine JSON-RPC-Nachricht bearbeiten; `None` bei einer Mitteilung ohne `id` (darauf folgt keine Antwort)."""
    antwort = _bearbeiten(nachricht, sprache)
    # das Ergebnis eines Werkzeugs ist schon in der Sprache (`aufrufen`); hier bleiben Fehler, Werkzeugliste und Begrüßung
    fertig = isinstance(nachricht, dict) and nachricht.get("method") == "tools/call"
    if sprache == "en" and antwort is not None and not (fertig and "result" in antwort):
        from .meldungen_en import antwort_englisch

        return antwort_englisch(antwort)
    return antwort


def _bearbeiten(nachricht: Any, sprache: str) -> dict[str, Any] | None:
    from . import __version__

    if not isinstance(nachricht, dict) or nachricht.get("jsonrpc") != "2.0" or not isinstance(nachricht.get("method"), str):
        return _rpc_fehler(nachricht.get("id") if isinstance(nachricht, dict) else None, -32600, "keine JSON-RPC-2.0-Anfrage")
    kennung, methode, parameter = nachricht.get("id"), nachricht["method"], nachricht.get("params") or {}
    if "id" not in nachricht:
        return None
    if not isinstance(parameter, dict):
        return _rpc_fehler(kennung, -32602, "'params' muss ein Objekt sein")
    if methode == "initialize":
        ergebnis: Any = {"protocolVersion": PROTOKOLL, "capabilities": {"tools": {"listChanged": False}},
                         "serverInfo": {"name": DIENSTNAME, "version": __version__},
                         "instructions": ("KAIZEN ist eine Maschinensprache als Bitcode. Arbeitsweg: isa_beschreiben, "
                                          "kiz_kompilieren, kiz_pruefen, kiz_ausfuehren mit Testfällen, kiz_ziel. "
                                          f"Vertrag {ki.VERTRAG}.")}
    elif methode == "ping":
        ergebnis = {}
    elif methode == "tools/list":
        ergebnis = {"tools": als_mcp()}
    elif methode == "tools/call":
        name = parameter.get("name")
        if not isinstance(name, str) or name not in _NACH_NAME:
            return _rpc_fehler(kennung, -32602, f"unbekanntes Werkzeug {name!r}")
        argumente = parameter.get("arguments")
        if argumente is not None and not isinstance(argumente, dict):
            return _rpc_fehler(kennung, -32602, "'arguments' muss ein Objekt sein")
        antwort = aufrufen(name, argumente, sprache=sprache)
        ergebnis = {"content": [{"type": "text", "text": json.dumps(antwort, ensure_ascii=False)}],
                    "structuredContent": antwort, "isError": not antwort.get("ok", False)}
    else:
        return _rpc_fehler(kennung, -32601, f"unbekannte Methode {methode!r}")
    return {"jsonrpc": "2.0", "id": kennung, "result": ergebnis}


def dienst(eingang: TextIO | None = None, ausgang: TextIO | None = None, *, sprache: str = "de") -> int:
    """Zeilenweise lesen und antworten, bis der Eingang endet. Auf stdout steht nichts außer Antworten."""
    eingang = sys.stdin if eingang is None else eingang
    ausgang = sys.stdout if ausgang is None else ausgang
    for zeile in eingang:
        zeile = zeile.strip()
        if not zeile:
            continue
        if len(zeile) > ZEILE_HOECHSTENS:
            antwort: dict[str, Any] | None = _rpc_fehler(None, -32600, _meldung("Zeile zu lang", sprache))
        else:
            try:
                nachricht = json.loads(zeile)
            except ValueError:
                antwort = _rpc_fehler(None, -32700, _meldung("kein JSON", sprache))
            else:
                try:
                    antwort = bearbeiten(nachricht, sprache=sprache)
                except Exception as fehler:  # noqa: BLE001 -- der Dienst endet nie an einer Anfrage
                    antwort = _rpc_fehler(nachricht.get("id") if isinstance(nachricht, dict) else None, -32603,
                                          _meldung(f"{type(fehler).__name__}: {fehler}", sprache))
        if antwort is not None:
            ausgang.write(json.dumps(antwort, ensure_ascii=False) + "\n")
            ausgang.flush()
    return 0


__all__ = ["DIENSTNAME", "FORMEN", "PROTOKOLL", "WERKZEUGE", "als_anthropic", "als_mcp", "als_openai", "aufrufen",
           "ausgabe_pruefen", "bearbeiten", "beschreibung", "dienst"]
