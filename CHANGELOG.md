# KAIZEN-SDK – Änderungen

Änderungen des KAIZEN-SDK, neueste Version zuerst. Pakete und Dokumentation: https://threadcore.de/kaizen/.

## Fassung vom 23.12.2026 (Modulversion 0.7.0)

Fehlerbehandlung in der Übersetzung aus Python, Zeit und Zufall über den Wirt.

- Neu: Die Übersetzung aus Python bildet `try`/`except`/`else`/`finally`, `with contextlib.suppress(...)`, `raise` und `assert` über `TRY`, `ENDTRY` und `THROW` ab (Modus `ausnahmen`, ohne ihn bleibt jedes Programm bitgleich). Eingebaute Ausnahmeklassen fangen wie in Python auch ihre Unterklassen; `finally` läuft an jedem Ausgang.
- Neu: `time.time_ns() // 1000000`, `time.perf_counter_ns() // 1000` und `secrets.randbits(k)` werden zu den Wirtsdiensten `zeit.unix_ms`, `zeit.monoton_us` und `zufall.wort` (Kennungen 19 bis 21), nur mit Zulassung.
- Abgelehnt mit Grund statt falsch übersetzt: eigene Ausnahmeklassen, `with` außer `suppress`, Fehlerquellen ohne eindeutige Python-Art; Grenzen der Maschine fängt kein `except`.
- Behoben: Die IDE liest vor einer Abweisung den Körper der Anfrage, damit der Client die Antwort sieht (unter Windows brach die Verbindung vorher mit WinError 10053 ab).
- Unverändert: Befehlssatz, Container und vorhandener Bitcode.

## Fassung vom 20.12.2026 (Modulversion 0.6.0)

Vierzehn neue Befehle und geführte Erzeugung.

- Neu: 14 Befehle (113 insgesamt): 16-Bit-Konstanten, oberes Produkt, Bytetausch, Runden, Fehler fangen, Rechnen mit Feldern und Matrizen.
- Neu: Werkzeug `kiz_naechste` nennt die erlaubten nächsten Befehle; `isa_beschreiben` liefert eine GBNF-Grammatik; Fehler tragen `reparatur`.
- Neu: acht weitere mathematische Wirtsfunktionen; Zeit und Zufall nur auf Zulassung.
- Behoben: negative Byteadressen in sechs Zielen, `ALLOC` in PowerShell, falsche Meldung „Stapel leer“ hinter `CALLI`.
- Unverändert: Container, vorhandener Bitcode und bisherige Befehle.

## Fassung vom 19.12.2026 (Modulversion 0.5.2)

Zuverlässigerer Merker beim Dekodieren von Bitcode.

- Geändert: Der Merker für dekodierten Bitcode (`bitcode.unpack_bitcode`) ist ein begrenzter LRU-Speicher (höchstens 8 Container) statt einer Liste, die den ältesten Eintrag verdrängt. Häufig wiederholter Bitcode bleibt dadurch gemerkt, auch wenn dazwischen viele andere Container dekodiert werden.
- Behoben: Die Eingabe wird genau einmal kopiert; geprüft und dekodiert wird diese Kopie, die zugleich der Schlüssel des Merkers ist. Ändert sich ein übergebenes `bytearray` während des Aufrufs, kann der Merker kein Ergebnis mehr unter einem anderen Inhalt ablegen.
- Unverändert: Jeder Aufruf bekommt eine eigene Liste, Fehler werden nicht gemerkt, das Ergebnis ist gleich. Befehlssatz v6, Bitcode-Kodierung und Containerversion bleiben unverändert.

## Fassung vom 16.12.2026 (Modulversion 0.5.1)

Neuer Modus `sammlungen` im strukturierten KAIZEN.

- Neu: Modus `sammlungen` (`struktur.befehle(..., sammlungen=True)`): Folgen (Listen, Tupel), Text, Typprüfungen mit `isinstance` und `type`, Comprehensions, Teilbereiche und die ganzzahligen Eingebauten darüber werden vor der Übersetzung in die Teilmenge des Modus `listen` umgeschrieben (neues Modul `absenken`). Es gibt keine neuen Befehle; ohne den Modus bleibt jedes Programm bytegleich.
- Schneller: Das Dekodieren von Bitcode merkt sich die zuletzt dekodierten Container (höchstens 8); jeder Aufruf bekommt eine eigene Kopie, Fehler werden nicht gemerkt. Das Ergebnis ist unverändert.
- Unverändert: Befehlssatz v6, Bitcode-Kodierung und Containerversion.

## Fassung vom 13.12.2026 (Modulversion 0.5.0)

Neuer Befehl HOSTCALL, Gleitkomma und Listen im strukturierten KAIZEN.

- Neu: Befehl `HOSTCALL` (0x80, Befehlssatz v6, jetzt 99 Befehle). Ein Programm ruft damit Funktionen des Wirts aus dem Katalog `kaizen.fremd/1` (`fremd.kiz`, im Paket) auf: 1 sin, 2 cos, 3 tan, 4 log, 5 exp, 6 atan2, 7 pow. Der Verifier prüft vor dem Lauf Kennung (nur Konstante), Stapelwirkung und Fähigkeit; unbekannte Kennungen werden abgewiesen. Python rechnet bitgleich, C99, JavaScript und die native VM innerhalb von 1 ULP; Shell-Ziele lehnen HOSTCALL ab.
- Neu: Modus `listen` (Listen im Heap mit Grenzprüfung) und Modus `gleitkomma` (Gleitkomma-Grundrechnung über die vorhandenen F-Befehle) im strukturierten KAIZEN.
- Neu: Prüfart `abbruch` im Verifier für den gekennzeichneten absichtlichen Abbruch bei ungültiger Eingabe; jedes andere Teilen durch null bleibt ein Fehler.
- Bitcode: Programme ohne erweiterte Befehle bleiben bytegleich v5; mit erweiterten Befehlen v6. Jeder ältere Bitcode bleibt gültig.

## Fassung vom 12.12.2026 (Modulversion 0.4.1)

Paket ohne Nennungen anderer Produkte.

- Das Paket nennt keine anderen Produkte mehr: Quelltext, Kommentare, Beispiele, Weboberfläche, Doku, Herkunftsliste und
  Tests sind neutral gefasst. Der Bau hält an, wenn eine solche Nennung in Baum, Wheel oder sdist steht.
- Nicht mehr enthalten: das Modul der Bibliothek aus den Funktionen eines bestimmten Wirtsprogramms (es las dessen
  Quelltext und lieferte ohne dieses Programm nichts). Die IDE antwortet unter `/v1/kaizen/wirt-bibliothek` mit
  `NICHT_ENTHALTEN` und blendet die Box aus.
- Kennungen in Datensätzen und Antworten tragen den Namensraum `kaizen` (etwa `kaizen.verify/1`, `kaizen.kiz-werkzeug/1`,
  `kaizen.text.hervorhebung/1`); gespeicherte KIZ-Werkzeuge, Entwurfskorpus und Werkzeugbedarf älterer Fassungen werden
  weiter gelesen. Die Schwelle der Werkzeugvorschläge steht in `config/kaizen.json`.
- Beispielspiele: der Gegner heißt „CPU“.
- Funktionen, Befehlssatz, Container und die Schnittstellen `kaizen.ki/1`, `kaizen.host/1` und `kaizen.ide/1` (Wege und
  Felder) sind unverändert; jeder ältere Bitcode bleibt gültig.

## Fassung vom 07.12.2026 (Modulversion 0.4.0)

Native VM.

- Neu: native KAIZEN-VM (`kaizen.vm_nativ`): die Bibliotheken `kaizen/nativ/kaizen_vm.dll` (Windows) und `kaizen/nativ/libkaizen_vm.so` (Linux) liegen fertig gebaut im Paket (C++17, C-ABI `kaizen_ausfuehren`, ohne Ausnahmen, RTTI und Speicheranforderung); `vm_nativ.mitgeliefert()` liefert die passende, `vm_nativ.NativeVm(vm_nativ.mitgeliefert()).ausfuehren(bitcode, eingaben)` führt KIZ-Bitcode aus wie die Python-VM, mit harten Grenzen für Schritte, Stapel, Aufruftiefe, Speicher, Ausgaben und Heap.
- Dieselbe Quelle läuft auch auf Mikrocontrollern (Programm- und Arbeitsspeicher kommen vom Aufrufer).
- Befehlssatz, Container und die Schnittstellen `kaizen.ki/1`, `kaizen.host/1` und `kaizen.ide/1` sind unverändert; jeder ältere Bitcode bleibt gültig.

## Fassung vom 25.11.2026 (Modulversion 0.3.0)

KAIZEN-IDE als eigenes Programm.

- Neu: KAIZEN-IDE (`kaizen ide`, unter Windows auch `kaizen-ide.exe`): eine eigene Weboberfläche auf dem eigenen Rechner, ohne Anmeldung, ohne Verbindung nach außen; Programme bauen, Schritt für Schritt verfolgen, prüfen und in ein Ziel übersetzen. Ein eigenes Modell ist optional (`--model-url`, `--model`).
- Neu: Windows-Programme mit eigener Laufzeit (keine Python-Installation nötig) und Setups für Windows und Linux (Linux: python3 ab 3.11).
- Neu: Vertrag `kaizen.ide/1` (HTTP der IDE).
- Befehlssatz, Container und die Schnittstellen `kaizen.ki/1` und `kaizen.host/1` sind unverändert; jeder ältere Bitcode bleibt gültig.

## Freigabe vom 24.11.2026 (Modulversion 0.2.6)

C#-Fassung ohne Eintrag im Benutzer-PATH.

- `kaizen`: die Rundreise der lesbaren C#-Fassung schreibt keinen Ordner mehr in den Benutzer-PATH (Windows).
- Befehlssatz, Container und Schnittstellen `kaizen.ki/1` und `kaizen.host/1` sind unverändert; jeder ältere Bitcode bleibt gültig.

## Freigabe vom 23.11.2026 (Modulversion 0.2.5)

Kommandozeile auf Englisch.

- `kaizen` spricht Englisch als Vorgabe: Hilfe, Befehle, Meldungen, Werkzeugbeschreibungen und Dienst; Deutsch mit `--lang de` oder `KAIZEN_LANG=de`.
- Die Python-Schnittstelle und die deutschen Meldungen der Bibliothek sind unverändert.
- Das Paket ist in sich geschlossen: die Anbindung an einen Wirt liegt außerhalb des Pakets und wird über `kaizen.host/1` übergeben.
- Kommentare im erzeugten Zielquelltext der Kommandozeile stehen in der gewählten Sprache.
- Befehlssatz, Container und Schnittstellen `kaizen.ki/1` und `kaizen.host/1` sind unverändert; jeder ältere Bitcode bleibt gültig.

## Freigabe vom 22.11.2026 (Modulversion 0.2.4)

Lesbare Fassung im Programmierjob.

- Neues Modul `kaizen.lesbar`: erkennt aus dem geprüften Bitcode, welchem bekannten Baustein ein Programm Befehl für Befehl entspricht (sonst gibt es keine lesbare Fassung, es wird nichts geraten), baut daraus eine sprachneutrale Zwischenform (Funktionen, Schleifen, Bedingungen, Kommentare) und schreibt sie als kurzen, kommentierten Quelltext in Python, JavaScript, TypeScript, C, C++, Rust, Go, Java oder C#.
- Gleichwertigkeit wird gemessen: `lesbar.rundreise` übersetzt bzw. startet den Quelltext mit dem Werkzeug der Sprache und vergleicht jede Ausgabe mit der VM (Testfälle plus Grenz- und Zufallsfälle aus `lesbar.pruefeingaben`); fehlt das Werkzeug, heißt das Ergebnis UNVERIFIED.
- Programmierjob: für die Ziele `python`, `python_skript`, `javascript` und `c` entsteht neben der 1:1-Übersetzung eine lesbare Fassung mit eigener SHA-256 und eigener Rundreise; die Datei wird nur bei grüner Rundreise abgelegt, der Beleg nennt Form, Testfälle, Grenzfälle und das Ergebnis.
- Programmierjob: die Rundreise des JavaScript-Ziels unter node entfernt jedes `export`, nicht nur das erste.
- Befehlssatz, Container und Schnittstellen `kaizen.ki/1` und `kaizen.host/1` sind unverändert; jeder ältere Bitcode bleibt gültig.

## Freigabe vom 16.11.2026 (Modulversion 0.2.3)

Kommandozeile mit vollständiger deutscher Hilfe.

- `kaizen --help` beschreibt den Arbeitsweg (übersetzen, ausführen, prüfen, Zielsprache) und jeden Befehl mit Optionen; alle Hilfetexte mit richtigen Umlauten.
- Hilfetexte und Kommentare der Bibliothek mit richtigen Umlauten.
- `kaizen isa` nennt nur noch die belegte Teilkennung des Containers (ISA).
- Die Kommandozeile ist als Funktion `kaizen.cli.parser_bauen` abrufbar.

## Freigabe vom 16.11.2026 (Modulversion 0.2.2)

Quelltexte ohne interne Angaben.

- Kommentare und Dokumente im Paket ohne interne Arbeitsangaben; Verhalten und Schnittstellen unverändert.
- Die Dokumentation im Paket enthält nur die öffentlichen Abschnitte.

## Freigabe vom 15.11.2026 (Modulversion 0.2.1)

Kommandozeile nur noch mit .kiz, Versionskopf im Disassembler korrigiert.

- Die Kommandozeile nimmt und schreibt Programme nur noch als `.kiz`.
- `kaizen disasm` nennt im Kopf die Containerversion (5) statt der Teilkennung (73).

## Freigabe vom 15.11.2026 (Modulversion 0.2.0)

Erster Stand des SDK, Lizenz Apache-2.0, Paketname `kaizen-sdk`.

- Befehlssatz 0.2.0: drei neue erweiterte Befehle für datenparallele Programme – `TID` (Thread-Nummer; in der VM und im
  Einzelprogramm 0), `INAT` (das gemeinsame Eingabefeld an einer Stelle lesen) und `INCNT` (Zahl der Eingaben). In
  Python, C99 und JavaScript ist das Feld die Eingabeliste; im CUDA-Ziel ist `TID` die Nummer des Threads und das Feld
  das ganze Eingabefeld aller Threads; Arduino hat keine Eingabeliste (`INCNT` 0, `INAT` Laufzeitfehler). Jeder ältere
  Bitcode bleibt unverändert gültig.
- Die v5-VM rechnet `SHL`/`SHR` für jede Schiebeweite wie die Semantik und die v6-VM (vorher Laufzeitfehler unter 0 und
  über 4096).
- Das Paket enthält nur eigene Dateien, keine fremder Herkunft.

- Vertrag `kaizen.ki/1`: `kompilieren`, `pruefen`, `ausfuehren`, `ziel`, `isa_beschreiben` – Wörterbuch hinein,
  Wörterbuch heraus, Fehler als Daten.
- Werkzeugschnittstelle für Agenten mit JSON-Schema für Ein- und Ausgabe; stdio-Dienst `kaizen dienst` (JSON-RPC 2.0,
  als MCP-Server verwendbar); Beschreibungen in den Formen `kaizen`, `mcp`, `anthropic`, `openai`.
- ISA-Beschreibung für Modelle, erzeugt aus den Tabellen der ISA; die Beispiele darin sind ausgeführt.
- Hostschnittstelle `kaizen.host/1` mit Standardwirt; das Paket läuft nur mit der Standardbibliothek.
- Ziele Python, C99, JavaScript und Arduino stellen alle 98 Befehle dar, auch die Registerbefehle. C99 und JavaScript
  rechnen an den Randwerten wie die normative Semantik (gemessen: 0 von 46 Befehlen weichen ab, vorher 8 bzw. 29).
- Arduino: `IN` liest von Serial, Ausgabe mit vollen 64 Bit, Speichergrößen für Mikrocontroller wählbar.
- CUDA: Kernel mit einem Programm je Thread, Wirtsrahmen, CPU-Rückfall, Startparameter als Daten
  (`kaizen.cuda-start/1`). Übersetzung mit nvcc und Lauf auf einer Karte sind in diesem Stand nicht belegt.
