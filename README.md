# KAIZEN-SDK

![KAIZEN-SDK: A machine language for AI agents. From AI intent to verified executable code.](docs/titelbild.jpg)

KAIZEN ist eine Maschinensprache als Bitcode: für Maschinen geschrieben, nicht für Menschen. Ein Programm **ist** sein
Bitcode (`.kiz`). Dieses SDK gibt KI-Systemen – Agenten, lokalen Modellen, eigenen Werkzeugketten – alles, um intern in
KIZ zu arbeiten: Bitcode erzeugen, prüfen, auf der VM gegen Testfälle ausführen und erst am Ende in ein Ziel übersetzen
(Python, C99, JavaScript, Arduino, CUDA und weitere). Lesbarer Quelltext entsteht nur im Zielschritt.

Das Paket braucht nur die Python-Standardbibliothek (ab Python 3.11).

## KAIZEN-IDE

`kaizen ide` startet die eigene Weboberfläche auf dem eigenen Rechner (`http://127.0.0.1:8797/`): Programme bauen, ausführen, Schritt für
Schritt verfolgen, prüfen, in ein Ziel übersetzen, Aufträge in Worten. Keine Anmeldung, keine Verbindung nach außen; ein eigenes Modell ist
optional (`--model-url`, `--model`). Für Windows gibt es sie auch als Programm ohne Python-Installation.

## In fünf Minuten

```text
python -m pip install kaizen_sdk-<version>-py3-none-any.whl
```

**1 – Bitcode erzeugen.** Die Instruktionsfolge ist nur der Eingabeweg; danach gibt es nur noch `bitcode_hex`.

```python
from kaizen import ki

programm = ki.kompilieren({"instruktionen": ["IN", "IN", "ADD", "OUT", "HALT"]})
bitcode = programm["bitcode_hex"]          # '4b4905b7759f850005efdc76f0'
```

**2 – Prüfen**, ohne auszuführen: Container und Prüfsumme, Befehle, Sprungziele, Stapeltiefe, Erreichbarkeit.

```python
assert ki.pruefen({"bitcode_hex": bitcode})["gueltig"]
```

**3 – Ausführen** auf der VM gegen Testfälle, mit Schrittgrenze und auf Wunsch Wandzeitgrenze (eigener Prozess).

```python
lauf = ki.ausfuehren({"bitcode_hex": bitcode, "max_schritte": 10_000, "frist_s": 5,
                      "testfaelle": [{"eingaben": [20, 22], "erwartet": [42]}]})
assert lauf["alle_bestanden"]
```

**4 – Ziel.** Erst hier entsteht Quelltext.

```python
c99 = ki.ziel({"bitcode_hex": bitcode, "ziel": "c"})["quelltext"]
ziele = ki.ziel({"bitcode_hex": bitcode})["ziele"]     # alle Ziele, je Ziel: darstellbar oder der Grund
```

Jede Funktion nimmt ein Wörterbuch und liefert eines; ein Fehler kommt als `{"ok": false, "fehler": {"art", "text"}}`
zurück, nie als Ausnahme. Den Befehlssatz liefert `ki.isa_beschreiben({"form": "kompakt"})` als knappen Text für den
Kontext eines Modells (auch als Datei: `werkzeuge/isa-kompakt.txt`).

## Für Agenten

Dieselben sechs Werkzeuge gibt es als Dienst und als Kommandozeile:

```text
kaizen serve                          # stdio, JSON-RPC 2.0 je Zeile: initialize, tools/list, tools/call
kaizen tools --form mcp               # Werkzeugbeschreibung mit JSON-Schema (auch: kaizen, anthropic, openai)
kaizen ai kiz_kompilieren --json '{"text": "PUSHI:6 PUSHI:7 MUL OUT HALT"}'
kaizen isa --compact
```

`kaizen serve` ist ohne Umbau ein MCP-Server (stdio-Transport), z. B. als Eintrag
`{"command": "kaizen", "args": ["serve"]}`; eine fremde Bibliothek braucht er nicht. Die Dateien unter `werkzeuge/`
sind dieselben Beschreibungen als fertige Tool-Definitionen. Der Arbeitsweg für ein Modell: `isa_beschreiben` →
`kiz_kompilieren` → `kiz_pruefen` → `kiz_ausfuehren` (alle Testfälle bestanden) → `kiz_ziel`. Beim Schreiben nennt
`kiz_naechste` zu jedem Programmanfang die erlaubten nächsten Befehle; Fehler tragen unter `reparatur` Stelle und Vorschlag.

## Ziele

`python`, `c` (C99), `javascript` und `arduino` stellen alle 113 Befehle dar; `cuda` erzeugt einen Kernel mit einem
Programm je Thread (ohne Heap und Register) samt Wirtsrahmen und CPU-Rückfall. Für datenparallele Programme gibt es
`TID` (Thread-Nummer), `INCNT` (Zahl der Eingaben) und `INAT` (das gemeinsame Eingabefeld an einer Stelle lesen). Die Matrix Befehl × Ziel steht in
der Zielmatrix der Dokumentation und kommt als Daten aus `ki.isa_beschreiben({"form": "zielmatrix"})`. Was je Ziel wirklich
ausgeführt und was nur übersetzt geprüft ist, steht dort mit Beleg; ohne Beleg heißt es UNVERIFIED.

## Eigener Wirt

Zeit, Ablage, Fehlercodes und Freigaben gehören dem Wirt. Ohne Registrierung gilt ein Standardwirt aus der
Standardbibliothek; ein eigenes System leitet von `kaizen.host.StandardHost` ab und ruft `kaizen.host.registrieren`
(Beispiel `beispiele/03_eigener_wirt.py`).

## Inhalt

| Ordner | Inhalt |
|---|---|
| `src/kaizen` | das Paket: ISA, KIZ-Container, VM, Prüfer, Zielübersetzer, Vertrag `kaizen.ki/1`, Werkzeugdienst, Hostschnittstelle |
| `beispiele` | lauffähige Beispiele (Bibliothek, Dienst, eigener Wirt) |
| `werkzeuge` | Werkzeugbeschreibungen mit JSON-Schema und die ISA-Beschreibung, erzeugt |
| `docs` | Schnittstellen, Architektur, Programmierjob, API- und CLI-Referenz, Zielmatrix |
| `tests` | Tests des Vertrags; laufen mit `python -m unittest discover -s tests` |

## Lizenz

Das KAIZEN-SDK steht unter der **Apache License 2.0** (`LICENSE`, SPDX `Apache-2.0`); `NOTICE` nennt Urheber und
Herkunft. Jede Quelldatei trägt die Kennung `SPDX-License-Identifier: Apache-2.0`. Das Paket enthält keine Dateien
fremder Herkunft; Quelle und Prüfsumme jeder Datei stehen in `HERKUNFT.md`.
