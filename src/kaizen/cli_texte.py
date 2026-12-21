# SPDX-License-Identifier: Apache-2.0
"""Texte der KAIZEN-Kommandozeile: eine Tabelle je Sprache (Owner 23.11.2026 02:1x: „kaizen autark auch mit englischem cli
befehlssatz“).

Vorgabe ist Englisch -- das SDK ist ein öffentliches Paket unter Apache-2.0, die Befehlsnamen waren schon englisch (run,
asm, target, build); Deutsch bleibt über `--lang de` oder die Umgebungsvariable `KAIZEN_LANG=de` wählbar. Die drei früher
deutschen Befehlsnamen (`ki`, `werkzeuge`, `dienst`) und der Schalter `--kompakt` bleiben in beiden Sprachen als Alias
gültig; in der deutschen Fassung sind sie der Hauptname, in der englischen `ai`, `tools`, `serve` und `--compact`.

`cli.parser_bauen(sprache)` liest nur diese Tabellen; beide müssen dieselben Schlüssel haben (`pruefen`, Test).
"""
from __future__ import annotations

import os
from collections.abc import Mapping, Sequence

SPRACHEN = ("en", "de")
VORGABE = "en"
UMGEBUNG = "KAIZEN_LANG"

#: Befehle mit eigenem Namen je Sprache (Kennung -> Sprache -> Name); alle übrigen heißen in beiden Sprachen gleich
BEFEHLSNAMEN: dict[str, dict[str, str]] = {
    "ai": {"en": "ai", "de": "ki"},
    "tools": {"en": "tools", "de": "werkzeuge"},
    "serve": {"en": "serve", "de": "dienst"},
}
#: Zweitnamen eines Befehls in jeder Sprache
WEITERE_NAMEN: dict[str, tuple[str, ...]] = {"ide": ("web",)}
#: Schalter mit eigenem Namen je Sprache
SCHALTERNAMEN: dict[str, dict[str, str]] = {
    "compact": {"en": "--compact", "de": "--kompakt"},
}

TEXTE: dict[str, dict[str, str]] = {
    "en": {
        "beschreibung": """kaizen -- the command line of the KAIZEN SDK.

A KAIZEN program is its bitcode (file `.kiz`). This is how you work with it:

  kaizen asm program.txt -o program.kiz     translate instructions (one per line) into bitcode
  kaizen run program.kiz --input 20 22      run on the VM
  kaizen verify program.kiz                 verify formally (jump targets, stack depth, memory)
  kaizen disasm program.kiz                 print the readable plain-text form for checking
  kaizen target program.kiz --to python     translate into a target language (python, c, javascript, ...)
  kaizen build program.kiz --for windows    build an executable program (needs a C compiler)
  kaizen ide                                start the IDE in the browser (local, own program)

For agents and tool chains there are `kaizen ai`, `kaizen tools`, `kaizen serve` (JSON-RPC 2.0 over stdio,
usable as an MCP server) and `kaizen isa --compact`. Output is deterministic; errors come as JSON with "error"
and exit code 1.

Language: English by default; `--lang de` or the environment variable KAIZEN_LANG=de switches to German.
The German command names `ki`, `werkzeuge`, `dienst` and `--kompakt` work in both languages.""",
        "lang": "language of help texts and messages: en (default) or de; also via KAIZEN_LANG",
        "programm": "path to the bitcode (.kiz)",
        "run": "run bitcode on the VM",
        "run.input": "input values for the program, separated by spaces",
        "run.json": "result as JSON instead of plain text",
        "run.max_steps": "stop after this many steps (protection against endless loops)",
        "disasm": "translate bitcode into the readable plain-text form",
        "asm": "translate the plain-text form back into bitcode (lossless)",
        "asm.text": "path to the plain-text file",
        "asm.out": "output file; default: source name with .kiz",
        "target": "translate bitcode into a target language",
        "target.to": "target language",
        "target.out": "output file; default: matching the target language",
        "build": "compile bitcode into an executable program",
        "build.for": "target system of the executable",
        "build.out": "output file of the executable",
        "build.keep_c": "keep the generated C source",
        "toolchains": "list the C compilers and Zig installations found",
        "verify": "verify a program formally (bounds, memory, Z3)",
        "verify.unroll": "bound up to which loops are unrolled",
        "verify.no_z3": "verify without Z3; only the checks that need no solver",
        "info": "show the header of a container (part, version, checksum)",
        "isa": "list the instruction set with its bit encoding",
        "isa.compact": "short text for the context of a model (basic and extended instructions, examples)",
        "tool": "JSON tool mode for agents: reads a request from stdin and answers with JSON",
        "ai": "call a tool of the contract kaizen.ki/1 (JSON in, JSON out)",
        "ai.tool": "kiz_kompilieren, kiz_pruefen, kiz_ausfuehren, kiz_ziel, kiz_naechste or isa_beschreiben",
        "ai.json": "the request as a JSON object; without this option it is read from stdin",
        "tools": "print the tool description for agents with JSON schema",
        "tools.form": "own form, MCP tools/list or tool definitions for models",
        "serve": "stdio service for agents: JSON-RPC 2.0, one message per line",
        "ide": "start the KAIZEN IDE: web interface on this computer (127.0.0.1), without any other server",
        "ide.port": "port on 127.0.0.1 (default 8797; 0 picks a free one)",
        "ide.no_browser": "do not open the browser",
        "ide.data": "folder for saved programs; default: user profile (or KAIZEN_ABLAGE)",
        "ide.model_url": "optional: address of your own model server (form http://host:port/v1); off by default",
        "ide.model": "optional: model name at that server",
        "ide.gestartet": "KAIZEN IDE: {url}  (programs: {ablage}; stop with Ctrl+C or with the button in the page)",
        "ide.laeuft_schon": "KAIZEN IDE {version} is already running: {url}",
        "ide.belegt": "port {port} is taken by another program -- choose another one with --port",
        "ide.start_fehler": "KAIZEN IDE could not start on port {port}: {fehler}",
        "ide.beendet": "KAIZEN IDE stopped.",
        "meldung.kein_container": "{pfad}: not a KAIZEN container. A program is its bitcode; "
                                  "`kaizen asm` turns instructions in plain-text form into one.",
        "meldung.kein_json": "not JSON: {fehler}",
        "metavar.werkzeug": "TOOL",
        "metavar.anfrage": "REQUEST",
    },
    "de": {
        "beschreibung": """kaizen -- die Kommandozeile des KAIZEN-SDK.

Ein KAIZEN-Programm ist sein Bitcode (Datei `.kiz`). So arbeitest du damit:

  kaizen asm programm.txt -o programm.kiz     Instruktionen (eine je Zeile) in Bitcode übersetzen
  kaizen run programm.kiz --input 20 22       auf der VM ausführen
  kaizen verify programm.kiz                  formal prüfen (Sprungziele, Stapeltiefe, Speicher)
  kaizen disasm programm.kiz                  die lesbare Klartextform zur Kontrolle ausgeben
  kaizen target programm.kiz --to python      in eine Zielsprache übersetzen (python, c, javascript, ...)
  kaizen build programm.kiz --for windows     ein ausführbares Programm bauen (braucht einen C-Compiler)
  kaizen ide                                  die IDE im Browser starten (lokal, eigenes Programm)

Für Agenten und Werkzeugketten gibt es `kaizen ki`, `kaizen werkzeuge`, `kaizen dienst` (JSON-RPC 2.0 über stdio,
als MCP-Server nutzbar) und `kaizen isa --kompakt`. Ausgaben sind deterministisch; Fehler kommen als JSON mit "error"
und Exit-Code 1.

Sprache: Vorgabe ist Englisch; `--lang de` oder die Umgebungsvariable KAIZEN_LANG=de schaltet auf Deutsch.
Die englischen Befehlsnamen `ai`, `tools`, `serve` und `--compact` gelten in beiden Sprachen.""",
        "lang": "Sprache der Hilfetexte und Meldungen: en (Vorgabe) oder de; auch über KAIZEN_LANG",
        "programm": "Pfad zum Bitcode (.kiz)",
        "run": "Bitcode in der VM ausführen",
        "run.input": "Eingabewerte für das Programm, durch Leerzeichen getrennt",
        "run.json": "Ergebnis als JSON statt als Klartext",
        "run.max_steps": "Abbruch nach so vielen Schritten (Schutz vor Endlosschleifen)",
        "disasm": "Bitcode in die lesbare Klartextform übersetzen",
        "asm": "Klartextform zurück in Bitcode übersetzen (verlustfrei)",
        "asm.text": "Pfad zur Klartextdatei",
        "asm.out": "Zieldatei; Vorgabe: Quellname mit .kiz",
        "target": "Bitcode in eine Zielsprache übersetzen",
        "target.to": "Zielsprache",
        "target.out": "Zieldatei; Vorgabe: passend zur Zielsprache",
        "build": "Bitcode zu einem ausführbaren Programm kompilieren",
        "build.for": "Zielsystem des Binärprogramms",
        "build.out": "Zieldatei des Binärprogramms",
        "build.keep_c": "den erzeugten C-Quelltext behalten",
        "toolchains": "gefundene C-Compiler und Zig-Installationen auflisten",
        "verify": "Programm formal prüfen (Schranken, Speicher, Z3)",
        "verify.unroll": "Schranke, bis zu der Schleifen entrollt werden",
        "verify.no_z3": "ohne Z3 prüfen; nur die Prüfungen, die ohne Löser auskommen",
        "info": "Kopfdaten eines Containers zeigen (Teil, Version, Prüfsumme)",
        "isa": "den Befehlssatz mit Bitkodierung auflisten",
        "isa.compact": "knapper Text für den Kontext eines Modells (Grund- und erweiterte Befehle, Beispiele)",
        "tool": "JSON-Werkzeugmodus für Agenten: liest eine Anfrage von stdin und antwortet mit JSON",
        "ai": "ein Werkzeug des Vertrags kaizen.ki/1 aufrufen (JSON hinein, JSON heraus)",
        "ai.tool": "kiz_kompilieren, kiz_pruefen, kiz_ausfuehren, kiz_ziel, kiz_naechste oder isa_beschreiben",
        "ai.json": "die Anfrage als JSON-Objekt; ohne den Schalter wird sie von stdin gelesen",
        "tools": "Werkzeugbeschreibung für Agenten mit JSON-Schema ausgeben",
        "tools.form": "eigene Form, MCP tools/list oder Tool-Definitionen für Modelle",
        "serve": "stdio-Dienst für Agenten: JSON-RPC 2.0, eine Nachricht je Zeile",
        "ide": "die KAIZEN-IDE starten: Weboberfläche auf diesem Rechner (127.0.0.1), ohne weiteren Server",
        "ide.port": "Port auf 127.0.0.1 (Vorgabe 8797; 0 wählt einen freien)",
        "ide.no_browser": "den Browser nicht öffnen",
        "ide.data": "Ordner für gespeicherte Programme; Vorgabe: Benutzerprofil (oder KAIZEN_ABLAGE)",
        "ide.model_url": "optional: Adresse eines eigenen Modellservers (Form http://rechner:port/v1); Vorgabe aus",
        "ide.model": "optional: Name des Modells an diesem Server",
        "ide.gestartet": "KAIZEN-IDE: {url}  (Programme: {ablage}; beenden mit Strg+C oder mit dem Knopf in der Seite)",
        "ide.laeuft_schon": "KAIZEN-IDE {version} läuft schon: {url}",
        "ide.belegt": "Port {port} belegt ein anderes Programm -- mit --port einen anderen wählen",
        "ide.start_fehler": "KAIZEN-IDE ließ sich auf Port {port} nicht starten: {fehler}",
        "ide.beendet": "KAIZEN-IDE beendet.",
        "meldung.kein_container": "{pfad}: kein KAIZEN-Container. Ein Programm ist sein Bitcode; "
                                  "Instruktionen in Klartextform macht `kaizen asm` zu einem.",
        "meldung.kein_json": "kein JSON: {fehler}",
        "metavar.werkzeug": "WERKZEUG",
        "metavar.anfrage": "ANFRAGE",
    },
}


def pruefen() -> list[str]:
    """Befunde der Tabellen (leer = gut): gleiche Schlüssel in jeder Sprache, kein leerer Text, Namen für jede Sprache."""
    befunde = []
    schluessel = set(TEXTE[VORGABE])
    for sprache in SPRACHEN:
        fehlend, zuviel = schluessel - set(TEXTE[sprache]), set(TEXTE[sprache]) - schluessel
        befunde += [f"{sprache}: fehlt {k}" for k in sorted(fehlend)] + [f"{sprache}: zu viel {k}" for k in sorted(zuviel)]
        befunde += [f"{sprache}: leer {k}" for k, v in TEXTE[sprache].items() if not v.strip()]
    for tabelle in (BEFEHLSNAMEN, SCHALTERNAMEN):
        befunde += [f"{k}: Name für {s} fehlt" for k, namen in tabelle.items() for s in SPRACHEN if not namen.get(s)]
    return befunde


def sprache_waehlen(argv: Sequence[str], umgebung: Mapping[str, str] | None = None) -> tuple[str, list[str]]:
    """(Sprache, argv ohne `--lang`): `--lang X`/`--lang=X` vor `KAIZEN_LANG` vor der Vorgabe Englisch.

    Ein unbekannter Wert hinter `--lang` bleibt in argv stehen -- dann meldet der Parser die erlaubten Werte."""
    umgebung = os.environ if umgebung is None else umgebung
    wahl = str(umgebung.get(UMGEBUNG, "")).strip().lower()
    sprache = wahl if wahl in SPRACHEN else VORGABE
    rest: list[str] = []
    i = 0
    argv = list(argv)
    while i < len(argv):
        arg = argv[i]
        if arg == "--lang" and i + 1 < len(argv) and argv[i + 1].lower() in SPRACHEN:
            sprache = argv[i + 1].lower()
            i += 2
            continue
        if arg.startswith("--lang=") and arg.split("=", 1)[1].lower() in SPRACHEN:
            sprache = arg.split("=", 1)[1].lower()
            i += 1
            continue
        rest.append(arg)
        i += 1
    return sprache, rest


def text(sprache: str, schluessel: str, **werte: object) -> str:
    vorlage = TEXTE[sprache if sprache in TEXTE else VORGABE][schluessel]
    return vorlage.format(**werte) if werte else vorlage


def befehlsname(kennung: str, sprache: str) -> tuple[str, list[str]]:
    """(Hauptname, Aliase) eines Befehls in einer Sprache; die Namen der anderen Sprachen sind Aliase."""
    namen = BEFEHLSNAMEN.get(kennung)
    if not namen:
        return kennung, list(WEITERE_NAMEN.get(kennung, ()))
    haupt = namen[sprache]
    return haupt, [n for s, n in namen.items() if n != haupt and s != sprache]


def schalternamen(kennung: str, sprache: str) -> list[str]:
    """Alle Schreibweisen eines Schalters, die der gewählten Sprache zuerst (die erste zeigt die Hilfe vorn)."""
    namen = SCHALTERNAMEN[kennung]
    return [namen[sprache], *(n for s, n in namen.items() if s != sprache and n != namen[sprache])]


__all__ = ["BEFEHLSNAMEN", "SCHALTERNAMEN", "SPRACHEN", "TEXTE", "UMGEBUNG", "VORGABE", "WEITERE_NAMEN", "befehlsname", "pruefen",
           "schalternamen", "sprache_waehlen", "text"]
