# KAIZEN — Befehlsreferenz

KAIZEN hat eine **eigene** Befehlszeile, getrennt von der eines Wirtsprogramms.

Seit ADR-0284 ist ein Programm sein Bitcode: Agenten schreiben direkt `.kiz` (es gibt kein `.kis`, kein `pack`
und kein `compile`). Die Klartextform ist nur ein Kontrollweg über `asm`/`disasm`, kein eigener Schreibweg.

```
asm (Klartext)  ⇄  disasm            .kiz (Bitcode, kanonische Form)
                                           │
                                           ├──▶ run       ──▶ VM
                                           ├──▶ target    ──▶ Zielsprachen und Binärformate
                                           ├──▶ build     ──▶ ausführbares Ziel
                                           └──▶ verify    ──▶ Prüfung
```

Weitere Befehle: `toolchains`, `info`, `isa`, `tool` -- siehe `CLI-REFERENZ-KAIZEN.md`.

Sprache: die Kommandozeile spricht ohne Angabe Englisch; `--lang de` oder `KAIZEN_LANG=de` schaltet auf Deutsch. Diese
Seite zeigt die deutsche Fassung, `CLI.en.md` die englische (beide aus `kaizen/cli_texte.py`).

**Umfang:** 14 Befehle in 14 Gruppen. 14 tragen einen Hilfetext, für 6 ist ein real dokumentierter Aufruf hinterlegt.

> Diese Seite wird mit `tools/build_cli_reference.py` aus dem laufenden Befehlsbaum erzeugt. Die Beispiele stammen aus der Projektdokumentation und sind mit ihrer Fundstelle ausgewiesen — kein Beispiel ist erfunden. Wo keines hinterlegt ist, steht das ausdrücklich da.

## Übersicht

| Gruppe | Befehle | Wozu |
|---|--:|---|
| [`asm`](#asm) | 1 | Klartextform zurück in Bitcode übersetzen (verlustfrei) |
| [`build`](#build) | 1 | Bitcode zu einem ausführbaren Programm kompilieren |
| [`dienst`](#dienst) | 1 | stdio-Dienst für Agenten: JSON-RPC 2.0, eine Nachricht je Zeile |
| [`disasm`](#disasm) | 1 | Bitcode in die lesbare Klartextform übersetzen |
| [`ide`](#ide) | 1 | die KAIZEN-IDE starten: Weboberfläche auf diesem Rechner (127.0.0.1), ohne weiteren Server |
| [`info`](#info) | 1 | Kopfdaten eines Containers zeigen (Teil, Version, Prüfsumme) |
| [`isa`](#isa) | 1 | den Befehlssatz mit Bitkodierung auflisten |
| [`ki`](#ki) | 1 | ein Werkzeug des Vertrags kaizen.ki/1 aufrufen (JSON hinein, JSON heraus) |
| [`run`](#run) | 1 | Bitcode in der VM ausführen |
| [`target`](#target) | 1 | Bitcode in eine Zielsprache übersetzen |
| [`tool`](#tool) | 1 | JSON-Werkzeugmodus für Agenten: liest eine Anfrage von stdin und antwortet mit JSON |
| [`toolchains`](#toolchains) | 1 | gefundene C-Compiler und Zig-Installationen auflisten |
| [`verify`](#verify) | 1 | Programm formal prüfen (Schranken, Speicher, Z3) |
| [`werkzeuge`](#werkzeuge) | 1 | Werkzeugbeschreibung für Agenten mit JSON-Schema ausgeben |

## asm

### `kaizen asm`

Klartextform zurück in Bitcode übersetzen (verlustfrei)

| Angabe | Bedeutung |
|---|---|
| `text` | Pfad zur Klartextdatei |

| Option | Bedeutung |
|---|---|
| `-o`, `--out` | Zieldatei; Vorgabe: Quellname mit .kiz |

*Kein dokumentierter Aufruf hinterlegt.*

## build

### `kaizen build`

Bitcode zu einem ausführbaren Programm kompilieren

| Angabe | Bedeutung |
|---|---|
| `program` | Pfad zum Bitcode (.kiz) |

| Option | Bedeutung |
|---|---|
| `--for` | Zielsystem des Binärprogramms; eines von `windows`, `linux` |
| `-o`, `--out` | Zieldatei des Binärprogramms |
| `--keep-c` | den erzeugten C-Quelltext behalten |

**Beispiele** (aus der Projektdokumentation):

```
kaizen build --for windows
```
<sub>belegt in `CHANGELOG.md`</sub>

## dienst

### `kaizen dienst`

stdio-Dienst für Agenten: JSON-RPC 2.0, eine Nachricht je Zeile

Alias: `kaizen serve`

**Beispiele** (aus der Projektdokumentation):

```
kaizen dienst
```
<sub>belegt in `CHANGELOG.md`</sub>

## disasm

### `kaizen disasm`

Bitcode in die lesbare Klartextform übersetzen

| Angabe | Bedeutung |
|---|---|
| `program` | Pfad zum Bitcode (.kiz) |

*Kein dokumentierter Aufruf hinterlegt.*

## ide

### `kaizen ide`

die KAIZEN-IDE starten: Weboberfläche auf diesem Rechner (127.0.0.1), ohne weiteren Server

Alias: `kaizen web`

| Option | Bedeutung |
|---|---|
| `--port` | Port auf 127.0.0.1 (Vorgabe 8797; 0 wählt einen freien) |
| `--no-browser` | den Browser nicht öffnen |
| `--data` | Ordner für gespeicherte Programme; Vorgabe: Benutzerprofil (oder KAIZEN_ABLAGE) |
| `--model-url` | optional: Adresse eines eigenen Modellservers (Form http://rechner:port/v1); Vorgabe aus |
| `--model` | optional: Name des Modells an diesem Server |

**Beispiele** (aus der Projektdokumentation):

```
kaizen ide
```
<sub>belegt in `CHANGELOG.md`</sub>

## info

### `kaizen info`

Kopfdaten eines Containers zeigen (Teil, Version, Prüfsumme)

| Angabe | Bedeutung |
|---|---|
| `program` | Pfad zum Bitcode (.kiz) |

*Kein dokumentierter Aufruf hinterlegt.*

## isa

### `kaizen isa`

den Befehlssatz mit Bitkodierung auflisten

| Option | Bedeutung |
|---|---|
| `--kompakt`, `--compact` | knapper Text für den Kontext eines Modells (Grund- und erweiterte Befehle, Beispiele) |

**Beispiele** (aus der Projektdokumentation):

```
kaizen isa
```
<sub>belegt in `docs/hilfe/faq.md`</sub>

## ki

### `kaizen ki`

ein Werkzeug des Vertrags kaizen.ki/1 aufrufen (JSON hinein, JSON heraus)

Alias: `kaizen ai`

| Angabe | Bedeutung |
|---|---|
| `werkzeug` | kiz_kompilieren, kiz_pruefen, kiz_ausfuehren, kiz_ziel, kiz_naechste oder isa_beschreiben |

| Option | Bedeutung |
|---|---|
| `--json` | die Anfrage als JSON-Objekt; ohne den Schalter wird sie von stdin gelesen |

*Kein dokumentierter Aufruf hinterlegt.*

## run

### `kaizen run`

Bitcode in der VM ausführen

| Angabe | Bedeutung |
|---|---|
| `program` | Pfad zum Bitcode (.kiz) |

| Option | Bedeutung |
|---|---|
| `--input` | Eingabewerte für das Programm, durch Leerzeichen getrennt; Vorgabe `[]` |
| `--json` | Ergebnis als JSON statt als Klartext |
| `--max-steps` | Abbruch nach so vielen Schritten (Schutz vor Endlosschleifen); Vorgabe `1000000` |

*Kein dokumentierter Aufruf hinterlegt.*

## target

### `kaizen target`

Bitcode in eine Zielsprache übersetzen

| Angabe | Bedeutung |
|---|---|
| `program` | Pfad zum Bitcode (.kiz) |

| Option | Bedeutung |
|---|---|
| `--to` | Zielsprache; eines von `arduino`, `bash`, `bat`, `c`, `cuda`, `dialog`, `dialog_c`, `dialog_python`, `html`, `javascript`, `konsole`, `konsole_c`, `leinwand`, `powershell`, `python`, `python_skript`, `seite`, `seite_js`, `spiel`, `vm`, `webseite` |
| `-o`, `--out` | Zieldatei; Vorgabe: passend zur Zielsprache |

*Kein dokumentierter Aufruf hinterlegt.*

## tool

### `kaizen tool`

JSON-Werkzeugmodus für Agenten: liest eine Anfrage von stdin und antwortet mit JSON

**Beispiele** (aus der Projektdokumentation):

```
kaizen tool
```
<sub>belegt in `docs/decisions/ADR-0303-kaizen-ausbaustufe-semantik-schnittstelle-spur-hostcalls.md`</sub>

## toolchains

### `kaizen toolchains`

gefundene C-Compiler und Zig-Installationen auflisten

**Beispiele** (aus der Projektdokumentation):

```
kaizen toolchains
```
<sub>belegt in `CHANGELOG.md`</sub>

## verify

### `kaizen verify`

Programm formal prüfen (Schranken, Speicher, Z3)

| Angabe | Bedeutung |
|---|---|
| `program` | Pfad zum Bitcode (.kiz) |

| Option | Bedeutung |
|---|---|
| `--unroll` | Schranke, bis zu der Schleifen entrollt werden; Vorgabe `32` |
| `--no-z3` | ohne Z3 prüfen; nur die Prüfungen, die ohne Löser auskommen |

*Kein dokumentierter Aufruf hinterlegt.*

## werkzeuge

### `kaizen werkzeuge`

Werkzeugbeschreibung für Agenten mit JSON-Schema ausgeben

Alias: `kaizen tools`

| Option | Bedeutung |
|---|---|
| `--form` | eigene Form, MCP tools/list oder Tool-Definitionen für Modelle; eines von `kaizen`, `mcp`, `anthropic`, `openai` |

*Kein dokumentierter Aufruf hinterlegt.*
