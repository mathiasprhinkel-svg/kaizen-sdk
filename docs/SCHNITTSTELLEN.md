# KAIZEN – Schnittstellen und Formate

Art: Anleitung (aktuell). Stand 25.11.2026; gilt für die Modulversion 0.3.0 (`modul.kiz`). Neu in 0.3.0: der Vertrag `kaizen.ide/1`
(HTTP der KAIZEN-IDE); alle übrigen Schnittstellen sind unverändert.

KAIZEN ist so geschnitten, dass ein KI-System es als interne Maschinensprache benutzen kann, ohne weitere Abhängigkeit: Bitcode
erzeugen, prüfen, auf der VM gegen Testfälle ausführen, erst am Ende ein Ziel erzeugen. Dafür gibt es vier Zugänge
auf dieselben sechs Funktionen und eine Schnittstelle zum Wirt.

| Zugang | Wo | Für wen |
|---|---|---|
| Bibliothek | `kaizen.ki` | eingebettet in Python |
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
| `isa_beschreiben` | `isa_beschreiben` | `form`: `kompakt`, `json`, `zielmatrix`, `grammatik` | Text, Tabelle, Matrix oder GBNF |
| `naechste` | `kiz_naechste` | `instruktionen` oder `text`: der bisherige Anfang, auch leer | `befehle` (Name → Operandenbreiten), `sprungmarken`, `marken` (offen), `ende`, `tiefe`, `gesperrt` (je Grund die Befehle) |

Zwischen den Schritten ist `bitcode_hex` die einzige Programmform; lesbarer Quelltext entsteht nur in `ziel`.
Grenzen: höchstens 50 000 000 Schritte, 60 s Wandzeit (`frist_s` führt die VM in einem eigenen Prozess aus, der nach der
Frist endet), 256 Testfälle. Fehlerarten: `ANFRAGE`, `BITCODE_UNGUELTIG`, `BEFEHL_UNBEKANNT`, `LAUFZEIT`, `SCHRITTGRENZE`,
`ZEITGRENZE`, `ZIEL_UNBEKANNT`, `ZIEL_NICHT_DARSTELLBAR`, `WERKZEUG_UNBEKANNT`, `INTERN`.

### Geführte Erzeugung

Ein Modell, das KAIZEN Zeile für Zeile schreibt, braucht keinen ungültigen Befehl zu wählen. `kiz_naechste` rechnet über alle
Wege des Anfangs die kleinste Stapeltiefe aus und nennt nur, was dort stehen darf. Beispiel, nach `PUSHI:200`:

```text
befehle:   PUSHI, DUP, OUT, JZ, …      (ADD fehlt)
gesperrt:  „nimmt 2 vom Stapel“: ADD, SUB, MUL, …
ende:      false
```

Wer grammatikgeführt ausgibt (GBNF), lädt einmal `isa_beschreiben` mit `form: "grammatik"`: Sie sichert Namen, Operandenzahl
und Wertebereiche. Stapeltiefe und Sprungziele hängen vom Anfang ab und kommen aus `kiz_naechste`.

Scheitert `kompilieren` oder `pruefen`, steht unter `fehler.reparatur` beziehungsweise `reparatur` je Stelle `zeile` (ab 0, ohne
Kommentare), `inhalt`, `art`, `text` und `vorschlag`, etwa: `300 ist zu groß für PUSHI (höchstens 255)` → `PUSHW (bis 65535),
darüber PUSHW und APPW`.

Grenzen: Geprüft ist der Aufbau, nicht die Aufgabe; Division durch null und falsche Ergebnisse zeigen erst Lauf und Testfälle.
Nach dem Aufruf einer noch nicht gesetzten Marke und nach `CALLI` ist die Tiefe unbekannt, dort sperrt die Führung nichts wegen
der Tiefe. Programme mit mehr als 100 000 Aufrufwegen lehnt sie mit einer Meldung ab.

Der Vertrag ist versioniert: Felder kommen dazu, vorhandene ändern ihre Bedeutung nicht; ein Bruch bekommt eine neue
Nummer. Der Programmierjob (`programmierjob.job`) bleibt daneben der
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

`kaizen`; Referenz aus dem Argumentparser erzeugt: [sdk/CLI.md](sdk/CLI.md).
Maschinenlesbar sind `kaizen ai <werkzeug> [--json '{…}']` (Anfrage als Schalter oder von stdin, Antwort als eine Zeile
JSON, Exit 0 bei `ok`, sonst 1), `kaizen tools`, `kaizen serve`, `kaizen isa` und die bisherigen Befehle
(`run --json`, `verify`, `info`, `tool`).

Sprache: Hilfe, Meldungen und Textwerte der Antworten sind ohne Angabe englisch; `--lang de` oder `KAIZEN_LANG=de` schaltet
auf Deutsch. Feldnamen, Fehlerarten und Werkzeugnamen gehören zum Vertrag und sind in beiden Sprachen gleich. Die deutschen
Befehlsnamen `ki`, `werkzeuge`, `dienst` und der Schalter `--kompakt` gelten weiter.

## Hostschnittstelle `kaizen.host/1`

Quelle: `host.py`. Alles, was KAIZEN von seiner Umgebung braucht, steht an einer Stelle. Der Sprachkern (ISA, Container,
VM, Prüfer, Zielübersetzer, `ki`) braucht keinen Wirt.

| Methode des Wirts | Standardwirt | Wirt eines Wirtsprogramms (Beispiel) |
|---|---|---|
| `version()` | `kaizen-<Modulversion>` | Version des Wirtsprogramms |
| `jetzt()` | Systemzeit mit Zeitzone | Zeit in der Zeitzone des Wirtsprogramms |
| `prozess_zusatz()` | kein Konsolenfenster unter Windows | eigene Prozessschalter |
| `speicherwurzel(root)` | `<root>/.kaizen/storage` | Speicherwurzel des Wirtsprogramms |
| `datensatz_lesen`, `datensatz_schreiben`, `datensatz_vorhanden` | JSON im KIZ-Textteil (zlib), atomar | eigene Ablage in derselben Form |
| `fehlercode(fehler, phase, ordner)` | `KAIZEN-<Fehlerart>` | Fehlercodes und Fehlerprotokoll des Wirtsprogramms |
| `owner_pruefen`, `faehigkeit_freigeben` | `HostFehlt` | Freigabe und Fähigkeitsregister des Wirtsprogramms |
| `messdekorator()` | `None` (keine Laufzeitmessung) | Laufzeitmessung des Wirtsprogramms |
| `dienst(name)` | `None` | `knoten_kiz`, `pruefbild`, `code_aufgaben`, `quellpfade` |

Ohne Registrierung gilt der Standardwirt. Bietet das Paket, in dem KAIZEN liegt, eine Fabrik
`kaizen_wirt` an, wird deren Wirt beim Import registriert; ein anderes System leitet von
`StandardHost` ab und ruft `host.registrieren`. KAIZEN importiert nichts außerhalb der eigenen Quelle und der
Standardbibliothek; Bit-I/O und Formatfehler sind die eigene Fassung `_bitstrom.py`.

## Ziele

Jedes Ziel ist ein Übersetzer aus dem Bitcode (`bitcode.TARGETS`). Vollständig geführt werden Python, C99, JavaScript
und Arduino (alle 113 Befehle); CUDA erzeugt einen Kernel mit einem Programm je Thread samt Wirtsrahmen und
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

## Befehl HOSTCALL: Fremdfunktionen des Wirts

Ein Befehl in der Escape-Gruppe `0x80` (15 Bit, ohne Operand).
Jeder ältere Bitcode bleibt bytegleich gültig, die Containerversion bleibt 5.

| Befehl | Nummer | Stapel | Bedeutung |
|---|---|---|---|
| `HOSTCALL` | `0x80` | `a1 … an kennung` → `r1 … rm` | ruft die Fremdfunktion mit dieser Kennung aus dem Katalog `kaizen.fremd/1` |

- **Kennung:** eine Konstante. Der Befehl unmittelbar davor ist ein `PUSHI`. Kein Sprung führt direkt auf den
  `HOSTCALL`, und im Programm steht kein `CALLI`. Sonst weist der Verifier das Programm vor dem Lauf ab (Prüfart
  `hostcall`). Dasselbe tut er bei einer Kennung, die nicht im Katalog steht. Die Zielerzeuger lehnen solche Programme
  mit derselben Begründung ab.
- **Katalog** `kaizen.fremd/1`: ein KIZ-Datensatz (`fremd.kiz`, aus `fremd.katalog_bauen()`). Je Eintrag:
  - Kennung und Name,
  - Signatur und Stapelwirkung,
  - Fähigkeit (`rein` oder `datei`, siehe unten),
  - Determinismus je Ziel mit Toleranz in ULP,
  - Fehlerfälle und Umsetzung je Ziel,
  - Prüffälle, die Python rechnet.

  Eine Kennung wird nie neu vergeben. Fassung 1 hat die Einträge 1 bis 7, Fassung 2 dazu 16 bis 18 (Fähigkeit `datei`),
  Fassung 3 dazu 8 bis 15 und die Fähigkeiten `zeit` (19, 20) und `zufall` (21):

  | Kennung | Name |
  |---|---|
  | 1 | `math.sin` |
  | 2 | `math.cos` |
  | 3 | `math.tan` |
  | 4 | `math.log` |
  | 5 | `math.exp` |
  | 6 | `math.atan2` |
  | 7 | `math.pow` |
  | 8 bis 12 | `math.asin`, `math.acos`, `math.sinh`, `math.cosh`, `math.tanh` |
  | 13 bis 15 | `math.log2`, `math.log10`, `math.fmod` |
  | 16 bis 18 | `datei.groesse`, `datei.lesen`, `datei.schreiben` |
  | 19, 20 | `zeit.unix_ms`, `zeit.monoton_us` (ohne Argumente) |
  | 21 | `zufall.wort` (64 zufällige Bit) |

  Die `math`-Einträge haben die Signatur f64 → f64 bzw. (f64, f64) → f64. Zeit und Zufall laufen nur, wenn der Aufrufer sie
  zulässt. Gleitkomma liegt als IEEE-754-Bitmuster in der Zelle.
  `sqrt`, `floor`, `ceil` und `fabs` bleiben bei den F-Befehlen.
- **Fehler:** In jedem Ziel gilt dieselbe Regel wie bei Pythons `math`. Ein Laufzeitfehler entsteht bei NaN aus
  Argumenten, die nicht NaN sind, und bei unendlich aus lauter endlichen Argumenten. Beispiele: `log(0)`, `sin(inf)`,
  `exp(710)`, `pow(0, -1)`.
- **Ziele:**
  - VM (Python): `math`, der Maßstab.
  - Python-Ziel: bitgleich.
  - C99, Arduino und CUDA: `<math.h>` bzw. Gerätefunktionen.
  - JavaScript: `Math`, für `pow` mit den C99-Sonderfällen.
  - Native VM (`kaizen_vm.cpp`): `std::sin` usw.
  - bash, powershell und bat: nicht verfügbar. Der Übersetzer lehnt mit Begründung ab.
- **Determinismus der Einträge 1 bis 7** (die Werte für 8 bis 15 stehen je Eintrag im Katalog): gemessen am 13.12.2026 auf Windows x86-64, 700 Zufallseingaben je Funktion, ULP-Abstand zur VM:

  | Ziel | höchstens |
  |---|---|
  | gcc (mingw-w64 UCRT) | 0 ULP |
  | zig cc | 1 ULP |
  | node (V8) | 1 ULP |

  Toleranz im Katalog: C, JavaScript und native VM je 1 ULP. CUDA folgt den Schranken des CUDA-Handbuchs (nicht gemessen,
  keine Karte). Linux ist UNVERIFIED.
- **Übersetzer** (`struktur`, Modus `gleitkomma`): `math.sin(x)` usw. werden zu `x`, `PUSHI kennung`, `HOSTCALL`.

### Fähigkeit `datei`: Dateien unter einer Dateiwurzel

Kein neuer Befehl: drei Einträge im Katalog (Fassung 2, Schema weiter
`kaizen.fremd/1`). `isa_v6.py` und die Kodierung sind unverändert, jeder ältere Bitcode bleibt bytegleich gültig.

| Kennung | Name | Stapel | Ergebnis |
|---|---|---|---|
| 16 | `datei.groesse` | `pfad_adresse pfad_laenge 16` | Größe in Bytes oder −1 |
| 17 | `datei.lesen` | `pfad_adresse pfad_laenge puffer_adresse hoechstens 17` | gelesene Bytes oder −1 |
| 18 | `datei.schreiben` | `pfad_adresse pfad_laenge puffer_adresse anzahl 18` | 0 oder −1 |

- **Speicher:** Pfad und Daten sind Bytefolgen im Speicher. Die Byteadresse ist Zelle·8 + Stelle, wie bei
  `LOADB`/`STOREB`. Alle Werte sind i64.
- **Dateiwurzel:** Der Wirt setzt sie beim Start. Ohne Dateiwurzel liefert jeder Aufruf −1.
  - VM: `run_v6(..., dateiwurzel=...)`, `run_bitcode(..., dateiwurzel=...)`.
  - Python-Ziel: Parameter `dateiwurzel` der erzeugten Funktion.
  - C: `kz_dateiwurzel`; das erzeugte `main()` liest die Umgebungsvariable `KAIZEN_DATEIWURZEL`.
  - Native VM: `kaizen_lauf_wirt` und `kaizen_ausfuehren_wirt` mit `kaizen_wirt.dateiwurzel` (UTF-8, bis 1024 Zeichen);
    in Python `vm_nativ.NativeVm.ausfuehren(..., dateiwurzel=...)`. `kaizen_lauf` und `kaizen_ausfuehren` bleiben wie
    bisher und laufen ohne Dateiwurzel.
  - JavaScript: fünfter Parameter `dateien`, ein Wirtsobjekt. `kaizenNodeDateien(fs, path, wurzel)` für Node,
    `kaizenBrowserDateien()` für den Browser (flache virtuelle Ablage). Das HTML-Ziel füllt die Ablage durch Hochladen
    und bietet nach dem Lauf jede Datei der Ablage zum Herunterladen an.
- **Pfadregel:** 1 bis 255 Bytes; Segmente aus `A-Z a-z 0-9 . _ -`, mit `/` getrennt. Abgelehnt werden ein leeres
  Segment (damit auch ein führender oder abschließender `/`), ein Segment, das mit einem Punkt endet (damit `.` und
  `..`), und die Windows-Gerätenamen `CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9` vor dem ersten Punkt eines
  Segments (ohne Rücksicht auf Groß und Klein, auf jedem Betriebssystem).
- **Verknüpfungen:** Ist die Wurzel oder ein Teil des Wegs eine Verknüpfung (Symlink; unter Windows jeder
  Analysepunkt, also auch eine Junction), ist das Ergebnis −1.
- **Grenze:** höchstens 64 MiB je Datei, beim Lesen wie beim Schreiben. Kein Netz, kein Löschen, kein Auflisten, kein
  Ausführen. Schreiben legt keine Ordner an und ersetzt eine vorhandene Datei über eine Zwischendatei im selben Ordner
  (`<name>.<pid>.kztmp`).
- **Fehler:** Jeder Dateifehler ist der Rückgabewert −1. Ein Laufzeitfehler entsteht nur bei einer Speicheradresse
  außerhalb des Speichers (`address outside memory`) und bei negativer Pfadlänge oder negativer Schreibanzahl
  (`negative length`). Die Speicherprüfung geht der Dateiprüfung vor.
- **Verifier:** `verify_program(..., faehigkeiten={"datei"})` lässt die Fähigkeit zu. Ohne die Angabe weist die Prüfart
  `hostcall` das Programm wie bisher ab.
- **Erzeugter Code:** Nur Programme, die einen der drei Einträge benutzen, bekommen den Parameter und den Hilfscode.
  Jedes andere Programm wird zeichengleich wie vorher erzeugt.
- **Ziele:** VM, Python-Ziel, C, JavaScript (Node, Browser, HTML) und die native VM. Arduino, CUDA, bash, powershell
  und bat: nicht verfügbar, mit Begründung im Katalog.
- **Native VM:** Der Dateizugang ist nur eingebaut, wenn die Quelle mit `-DKAIZEN_VM_DATEI` übersetzt wird; so bauen
  `vm_nativ.bauen` und CMake die Bibliothek für den Wirt. `kaizen_vm_datei()` sagt, ob er eingebaut ist. Ohne das
  Makro (Firmware) wirkt keine Dateiwurzel: die Speicherprüfung ist dieselbe, jeder Aufruf liefert −1. Benannte
  Abweichungen von der Python-VM: Die Dateiwurzel ist auf 1024 Zeichen begrenzt. Gelesen wird blockweise direkt in den
  Speicher; bei einem Lesefehler mitten in der Datei ist das Ergebnis −1, der Puffer kann dann schon Bytes tragen. Der
  aufgelöste Pfad wird nicht zusätzlich mit `realpath` geprüft. Unter Windows ruft die native VM die Win32-Funktionen
  ohne das Langpfad-Präfix `\\?\` auf: ein Gesamtpfad über 260 Zeichen ergibt −1. Die Python-VM kann dort Erfolg
  melden, wenn lange Pfade im System eingeschaltet sind; das ist nicht gemessen (ohne eingeschaltete lange Pfade liefern
  beide −1, gemessen am 19.12.2026 mit 264 Zeichen).
- **Determinismus:** Klasse `wirt_zustand` – das Ergebnis hängt vom Dateisystem des Wirts ab. Geprüft am 19.12.2026 auf
  Windows 10 x86-64: Python-Ziel, C (MSVC 2019, zig cc) und Node 24 gegen die VM. C für Linux und macOS ist nur
  übersetzt, nicht gelaufen (UNVERIFIED), ebenso der Fall „Symlink auf eine Datei“ unter Windows.
- **Regeln an einer Stelle:** `dateizugang.py`. Das Python-Ziel bettet dessen Quelltext ein; C und JavaScript bauen
  die Regeln nach und werden gegen die VM geprüft.

## Formate

- KIZ: Container mit Magic `0x4B`, Teil (`0x49` ISA, `0x54` Text, `0x57` Wasserzeichen), Version, CRC32 und optionalem
  Klartextanhang; bestehende Formate und Schemata bleiben erhalten. Der ISA-Teil trägt den Bitstrom: 16 Bit
  Instruktionszahl, je Instruktion Präfixcode und Operandenfelder; erweiterte Befehle hinter dem Escape `1111111`.
- Datensätze des Wirts: JSON, zlib, KIZ-Textteil – Standardwirt und Kern lesen einander.

## Native C-API

`udisco_kiz_pruefen` und `udisco_kiz_lesen` aus `udisco/kiz_c_api.h` (seit UDiSCo 1.43.0, C1187). Der Leser verarbeitet den Container,
nicht die VM-Instruktionen; eine native VM gibt es nicht (Plan: [STATUS-UND-RELEASES.md](STATUS-UND-RELEASES.md)).

<!-- web:ende -->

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
| GET | `/v1/kaizen/hilfe`, `/v1/kiz/werkzeuge`, Bibliothek des Wirts | Hilfe aus den Quellen, eigene Werkzeuge, Bibliothek (oder Grund; im eigenständigen Paket `/v1/kaizen/wirt-bibliothek` mit Zustand `NICHT_ENTHALTEN`) |
| GET, POST | `/v1/text/hervorhebung` | Sprachen; Zerlegung eines Textes für die Anzeige |
