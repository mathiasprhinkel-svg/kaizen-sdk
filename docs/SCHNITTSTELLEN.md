# KAIZEN – Schnittstellen und Formate

Art: Anleitung (aktuell). Stand 25.11.2026; gilt für die Modulversion 0.3.0 (`modul.kiz`). Neu in 0.3.0: der Vertrag `kaizen.ide/1`
(HTTP der KAIZEN-IDE); alle übrigen Schnittstellen sind unverändert.

KAIZEN ist so geschnitten, dass ein KI-System es als interne Maschinensprache benutzen kann, ohne ZENITH: Bitcode
erzeugen, prüfen, auf der VM gegen Testfälle ausführen, erst am Ende ein Ziel erzeugen. Dafür gibt es vier Zugänge
auf dieselben fünf Funktionen und eine Schnittstelle zum Wirt.

| Zugang | Wo | Für wen |
|---|---|---|
| Bibliothek | `kaizen.ki` (im Kern `zenith.kaizen.ki`) | eingebettet in Python |
| Kommandozeile | `kaizen ai <werkzeug>`, `kaizen isa --compact` | Skripte, andere Sprachen |
| Werkzeugschnittstelle | `kaizen tools`, `kaizen serve` | Agenten und Modelle (auch als MCP-Server) |
| IDE | `kaizen ide`, HTTP auf 127.0.0.1 | Menschen, und Programme auf demselben Rechner |
| ISA-Beschreibung | `isa_beschreiben`, [sdk/ISA.md](sdk/ISA.md) | Kontext eines Modells |

## Vertrag `kaizen.ki/1`

Jede Funktion nimmt ein JSON-fähiges Wörterbuch und liefert eines. Jede Antwort
trägt `vertrag` und `ok`; ein Fehler kommt als `{"ok": false, "fehler": {"art", "text"}}`, nie als Ausnahme.

| Funktion | Werkzeug | Eingabe | Ergebnis |
|---|---|---|---|
| `kompilieren` | `kiz_kompilieren` | `instruktionen` (Liste) oder `text` (mit Marken `name:` und `@name`) | `bitcode_hex`, SHA-256, Größe, Zahl der Instruktionen, `erweitert` |
| `pruefen` | `kiz_pruefen` | `bitcode_hex`, optional `z3`, `entrollen` | `gueltig`, `befunde` (Sprungziele, Stapeltiefe, Erreichbarkeit, Division durch null), `bewiesen` |
| `ausfuehren` | `kiz_ausfuehren` | `bitcode_hex`, `testfaelle` (`eingaben`, `erwartet`) oder `eingaben`; `max_schritte`, `frist_s` | je Lauf Ausgabe, Schritte, `bestanden`; `alle_bestanden` |
| `ziel` | `kiz_ziel` | `bitcode_hex`, `ziel`, `optionen`; ohne `ziel` die Zielliste | `quelltext` mit Sprache, Zahlentyp, Abweichung; oder `ziele` mit `darstellbar` und Grund |
| `isa_beschreiben` | `isa_beschreiben` | `form`: `kompakt`, `json`, `zielmatrix` | Text, Tabelle oder Matrix |

Zwischen den Schritten ist `bitcode_hex` die einzige Programmform; lesbarer Quelltext entsteht nur in `ziel`.
Grenzen: höchstens 50 000 000 Schritte, 60 s Wandzeit (`frist_s` führt die VM in einem eigenen Prozess aus, der nach der
Frist endet), 256 Testfälle. Fehlerarten: `ANFRAGE`, `BITCODE_UNGUELTIG`, `BEFEHL_UNBEKANNT`, `LAUFZEIT`, `SCHRITTGRENZE`,
`ZEITGRENZE`, `ZIEL_UNBEKANNT`, `ZIEL_NICHT_DARSTELLBAR`, `WERKZEUG_UNBEKANNT`, `INTERN`.

Der Vertrag ist versioniert: Felder kommen dazu, vorhandene ändern ihre Bedeutung nicht; ein Bruch bekommt eine neue
Nummer. Der Programmierjob des Kerns (`programmierjob.job`, Schema `zenith.kaizen.programmierjob/1`) bleibt daneben der
Weg mit Rundreise, Ablage und Beleg; siehe [PROGRAMMIERJOB.md](PROGRAMMIERJOB.md).

## Werkzeugschnittstelle für Agenten

Quelle: `agentenwerkzeuge.py`; erzeugte Beschreibung: [sdk/WERKZEUGE.md](sdk/WERKZEUGE.md). Jedes Werkzeug hat ein
JSON-Schema für die Eingabe und eines für die Ausgabe. Dieselbe Beschreibung gibt es ohne Umbau in vier Formen:

```text
kaizen tools --form kaizen      eigene Form: Vertrag, Werkzeuge, Fehlerarten, Arbeitsweg
kaizen tools --form mcp         tools/list eines MCP-Servers (inputSchema, outputSchema)
kaizen tools --form anthropic   Tool-Definitionen mit input_schema
kaizen tools --form openai      Funktionsdefinitionen (type: function, parameters)
```

`kaizen serve` ist der stdio-Dienst: JSON-RPC 2.0, eine Nachricht je Zeile, Methoden `initialize`, `ping`,
`tools/list`, `tools/call`. Das ist der stdio-Transport des Model Context Protocol; eine fremde Bibliothek ist nicht
nötig. Der Dienst hält keinen Zustand, öffnet keine Datei und kein Netz und endet nie an einer fehlerhaften Anfrage.
Ein Werkzeugfehler steht im Ergebnis (`isError: true`, `structuredContent.fehler`); ein Protokollfehler ist ein
JSON-RPC-Fehler (`-32700` kein JSON, `-32600` keine Anfrage, `-32601` Methode, `-32602` Parameter oder Werkzeug).

## Kommandozeile

`kaizen` (im Kern `python -m zenith.kaizen`); Referenz aus dem Argumentparser erzeugt: [sdk/CLI.md](sdk/CLI.md).
Maschinenlesbar sind `kaizen ai <werkzeug> [--json '{…}']` (Anfrage als Schalter oder von stdin, Antwort als eine Zeile
JSON, Exit 0 bei `ok`, sonst 1), `kaizen tools`, `kaizen serve`, `kaizen isa` und die bisherigen Befehle
(`run --json`, `verify`, `info`, `tool`).

Sprache: Hilfe, Meldungen und Textwerte der Antworten sind ohne Angabe englisch; `--lang de` oder `KAIZEN_LANG=de` schaltet
auf Deutsch. Feldnamen, Fehlerarten und Werkzeugnamen gehören zum Vertrag und sind in beiden Sprachen gleich. Die deutschen
Befehlsnamen `ki`, `werkzeuge`, `dienst` und der Schalter `--kompakt` gelten weiter.

## Hostschnittstelle `kaizen.host/1`

Quelle: `host.py`. Alles, was KAIZEN von seiner Umgebung braucht, steht an einer Stelle. Der Sprachkern (ISA, Container,
VM, Prüfer, Zielübersetzer, `ki`) braucht keinen Wirt.

| Methode des Wirts | Standardwirt (ohne ZENITH) | ZENITH (`zenith.kaizen_anbindung.ZenithHost`) |
|---|---|---|
| `version()` | `kaizen-<Modulversion>` | Kernversion |
| `jetzt()` | Systemzeit mit Zeitzone | Heimatzeit des Kerns |
| `prozess_zusatz()` | kein Konsolenfenster unter Windows | `zenith.util.ohne_fenster` |
| `speicherwurzel(root)` | `<root>/.kaizen/storage` | Speicherwurzel des Kerns |
| `datensatz_lesen`, `datensatz_schreiben`, `datensatz_vorhanden` | JSON im KIZ-Textteil (zlib), atomar | `zenith.core.json_ablage` (dieselbe Form) |
| `fehlercode(fehler, phase, ordner)` | `KAIZEN-<Fehlerart>` | Fehlercodes und Fehlerprotokoll des Kerns |
| `owner_pruefen`, `faehigkeit_freigeben` | `HostFehlt` | Owner-Token und Fähigkeitsledger |
| `messdekorator()` | `None` (keine Laufzeitmessung) | Messzeiten des Kerns |
| `dienst(name)` | `None` | `knoten_kiz`, `pruefbild`, `code_aufgaben`, `quellpfade` |

Ohne Registrierung gilt der Standardwirt. Bietet das Paket, in dem KAIZEN liegt, eine Fabrik
`kaizen_wirt` an (so der ZENITH-Kern), wird deren Wirt beim Import registriert; ein anderes System leitet von
`StandardHost` ab und ruft `host.registrieren`. KAIZEN importiert nichts außerhalb der eigenen Quelle und der
Standardbibliothek; Bit-I/O und Formatfehler sind die eigene Fassung `_bitstrom.py`.

## Ziele

Jedes Ziel ist ein Übersetzer aus dem Bitcode (`bitcode.TARGETS`). Vollständig geführt werden Python, C99, JavaScript
und Arduino (alle 98 Befehle); CUDA erzeugt einen Kernel mit einem Programm je Thread samt Wirtsrahmen und
Startparametern (`cuda_target.cuda_parameter`, Schema `kaizen.cuda-start/1`), ohne Heap und Register. Die Matrix
Befehl × Ziel mit benannter Abweichung je Ziel ist erzeugt: [sdk/ZIELMATRIX.md](sdk/ZIELMATRIX.md). Die Skriptziele
bash, powershell und bat sowie die Rahmenziele stehen in [PROGRAMMIERJOB.md](PROGRAMMIERJOB.md).

## Befehlssatz 0.2.0: datenparallele Befehle

Owner-Freigabe 12.11.2026, genau drei Befehle in der Escape-Gruppe `0x70` (je 15 Bit, ohne Operanden); jeder ältere
Bitcode bleibt bytegleich gültig, die Containerversion bleibt 5.

| Befehl | Nummer | Stapel | VM, Python, C99, JavaScript | Arduino | CUDA |
|---|---|---|---|---|---|
| `TID` | `0x70` | 0 → 1 | 0 (ein Programm, ein Thread) | 0 | Nummer des Threads (`blockIdx.x * blockDim.x + threadIdx.x`) |
| `INAT` | `0x71` | 1 → 1 | Eingabeliste an der Stelle; außerhalb Laufzeitfehler | Laufzeitfehler (keine Eingabeliste) | das ganze Eingabefeld aller Threads an der Stelle; Zeile t beginnt bei `TID * INCNT` |
| `INCNT` | `0x72` | 0 → 1 | Zahl der Eingaben | 0 (`IN` liest von Serial) | Zahl der Eingaben je Thread |

Das gemeinsame Feld wird nur gelesen; Ausgaben bleiben je Programm bzw. je Thread getrennt (`OUT`). `INCNT` und `INAT`
erlauben Programme mit beliebig vielen Eingaben („Summe aller Eingaben“). In bash, powershell und bat ist das Feld
die Argumentliste des Skripts (`TID` 0). Die Modulversion (`modul.kiz`, `kaizen.__version__`) war damit 0.2.0; seit 15.11.2026 ist sie 0.2.1 (siehe
[STATUS-UND-RELEASES.md](STATUS-UND-RELEASES.md)).

Die v5-VM rechnet `SHL` und `SHR` seit demselben Tag für jede Schiebeweite wie `semantik.py` und die v6-VM (unter 0 oder
ab 64: 0 bzw. 0/-1); vorher meldete sie unter 0 und über 4096 einen Laufzeitfehler.

## Formate

- KIZ: Container mit Magic `0x4B`, Teil (`0x49` ISA, `0x54` Text, `0x57` Wasserzeichen), Version, CRC32 und optionalem
  Klartextanhang; bestehende Formate und Schemata bleiben erhalten. Der ISA-Teil trägt den Bitstrom: 16 Bit
  Instruktionszahl, je Instruktion Präfixcode und Operandenfelder; erweiterte Befehle hinter dem Escape `1111111`.
- Datensätze des Wirts: JSON, zlib, KIZ-Textteil – Standardwirt und Kern lesen einander.

## Native C-API

`zenith_kiz_pruefen` und `zenith_kiz_lesen` aus `zenith/udisco/kiz_c_api.h`. Der Leser verarbeitet den Container,
nicht die VM-Instruktionen; eine native VM gibt es nicht (Plan: [STATUS-UND-RELEASES.md](STATUS-UND-RELEASES.md)).

<!-- web:ende -->
## Kernanbindung in ZENITH

Unverändert: Werkzeug `kaizen.programmierjob`, `POST /v1/kaizen/job`, `GET /v1/kaizen/ziele`, `zenith kaizen job|ziele`,
Chat `/kiz-job`. ZENITH-API, Agent73, Studio und Mesh bleiben Host-Integrationen; ihre Verfügbarkeit setzt den jeweiligen
ZENITH-Dienst voraus.

Die erzeugte [API-Referenz](sdk/API.md) führt die öffentlichen Python-Exports auf. Lauffähige Beispiele liegen unter
`sdk/beispiele/` und laufen als Test (`tests/test_kaizen_ki_vertrag.py`).

## HTTP der KAIZEN-IDE (`kaizen.ide/1`)

`kaizen ide` antwortet nur auf `127.0.0.1` (Vorgabe Port 8797). Der Host-Kopf muss der eigene sein, ein fremder Ursprung wird abgewiesen;
Änderungen sind JSON (höchstens 1 MiB). Fehler kommen als JSON mit `error` und `message`. Ein Überschreiben antwortet mit 409 und
`bestaetigung: true`; mit `ueberschreiben: true` in der Anfrage gilt es.

| Methode | Weg | Antwort |
|---|---|---|
| GET | `/v1/kaizen/stand` | Programm, Version, Zeit, Ablage, Ziele, Anschlüsse mit Grund |
| POST | `/v1/kaizen/werkstatt` | Auftragszeile (`auftrag`, `programm`) oder strukturiert (`instructions` …): Antwort, Programm, Aufschlüsselung |
| POST | `/v1/kaizen/job` | Programmierauftrag (`zweck`, `testfaelle` als Liste oder Text, `ziel`, `name`) |
| POST | `/v1/kaizen/pruefen` | Befunde des Prüfers zu `programm` |
| GET | `/v1/kaizen/ziele`, `/zielformat`, `/zielmatrix`, `/isa` | Ziele eines Programms, Beispiel im Zielformat, Matrix, Befehlssatz |
| GET | `/v1/kaizen/beispiele`, `/seite`, `/ablage`, `/datei`, `/jobdatei`, `/lauf` | Beispiele, erzeugte Seite (Sandbox), gespeicherte Programme, Dateien, Stand eines EXE-Baus |
| POST | `/v1/kaizen/exe-abbrechen`, `/v1/kaizen/beenden` | EXE-Bau abbrechen, Programm beenden |
| GET | `/v1/kaizen/hilfe`, `/v1/kaizen/zenith-bibliothek`, `/v1/kiz/werkzeuge` | Hilfe aus den Quellen, Bibliothek (oder Grund), eigene Werkzeuge |
| GET, POST | `/v1/text/hervorhebung` | Sprachen; Zerlegung eines Textes für die Anzeige |
