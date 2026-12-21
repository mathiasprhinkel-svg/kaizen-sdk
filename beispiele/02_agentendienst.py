# SPDX-License-Identifier: Apache-2.0
"""Der stdio-Dienst, wie ihn ein beliebiger Agent anspricht: JSON-RPC 2.0, eine Nachricht je Zeile.

Aufruf: `python 02_agentendienst.py`. Startet `python -m kaizen dienst` als Kindprozess; dasselbe Protokoll spricht ein
MCP-Client (stdio-Transport), eine fremde Bibliothek braucht es dafür nicht.
"""
import json
import os
import subprocess
import sys

import kaizen

umgebung = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(os.path.abspath(kaizen.__file__))))
dienst = subprocess.Popen([sys.executable, "-m", "kaizen", "dienst"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8", env=umgebung)
nummer = 0


def rufen(methode: str, parameter: dict | None = None) -> dict:
    global nummer
    nummer += 1
    dienst.stdin.write(json.dumps({"jsonrpc": "2.0", "id": nummer, "method": methode, "params": parameter or {}}) + "\n")
    dienst.stdin.flush()
    antwort = json.loads(dienst.stdout.readline())
    assert antwort["id"] == nummer, antwort
    return antwort


def werkzeug(name: str, argumente: dict) -> dict:
    return rufen("tools/call", {"name": name, "arguments": argumente})["result"]["structuredContent"]


try:
    start = rufen("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "beispiel", "version": "1"}})
    namen = [w["name"] for w in rufen("tools/list")["result"]["tools"]]
    assert namen == ["kiz_kompilieren", "kiz_pruefen", "kiz_ausfuehren", "kiz_ziel", "isa_beschreiben", "kiz_naechste"], namen

    isa = werkzeug("isa_beschreiben", {"form": "kompakt"})["text"]            # das liest ein Modell einmal
    programm = werkzeug("kiz_kompilieren", {"instruktionen": ["IN", "IN", "ADD", "OUT", "HALT"]})
    geprueft = werkzeug("kiz_pruefen", {"bitcode_hex": programm["bitcode_hex"]})
    lauf = werkzeug("kiz_ausfuehren", {"bitcode_hex": programm["bitcode_hex"],
                                       "testfaelle": [{"eingaben": [20, 22], "erwartet": [42]}]})
    assert geprueft["gueltig"] and lauf["alle_bestanden"]
    quelltext = werkzeug("kiz_ziel", {"bitcode_hex": programm["bitcode_hex"], "ziel": "c"})["quelltext"]

    # Fehler kommen als Daten zurück, nie als Abbruch des Dienstes
    kaputt = werkzeug("kiz_ausfuehren", {"bitcode_hex": "4b49ff"})
    assert kaputt["ok"] is False and kaputt["fehler"]["art"] == "BITCODE_UNGUELTIG", kaputt
finally:
    dienst.stdin.close()
    dienst.wait(timeout=30)

print(f"Dienst {start['result']['serverInfo']['name']} {start['result']['serverInfo']['version']}, Werkzeuge: {', '.join(namen)}")
print(f"ISA-Beschreibung: {len(isa.splitlines())} Zeilen; Bitcode {programm['bitcode_hex']}; C-Ziel: {len(quelltext.splitlines())} Zeilen")
print(f"Fehlerfall: {kaputt['fehler']['art']}")
