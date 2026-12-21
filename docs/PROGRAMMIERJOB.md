# KAIZEN-Programmierjob

Art: Anleitung (aktuell). Redaktionsstand 01.11.2026 · Kernlinie 0.9.94 · Paket KJ, C780 (ADR-0879, ADR-0880, ADR-0881).


## Grundsatz


KIZ-Bitcode **ist** der Maschinencode; die Zielplattform ist nur das Ausgabeziel. Das ist nicht der eigene PE/ELF-Linker (C64, bleibt
hinten): eine EXE entsteht weiter über den C-Weg von `binaries.py`, aber aus dem Bitcode und ohne Textfassung dazwischen.
Eine Instruktionsfolge als Text ist nur ein Eingabeweg (Owner, Tests, Studio) und wird sofort zu Bitcode.

## Jobweg

1. **KIZ bauen** – Bitcode aus Instruktionen, `bitcode_hex`, `.kiz` oder Beispielname. Programme mit erweiterten Befehlen
   (Gleitkomma, feste Breiten, Heap) tragen den v6-Strom im selben ISA-Container.
2. **VM-Prüfung** gegen die Testfälle (`inputs` → `expected`, Pflicht). Ein roter Testfall bricht ab: kein Ziel, keine `.kiz`,
   nur der Beleg.
3. **Ziel wählen** – das geforderte, oder bei `auto` das erste Programmziel ohne Abweichung (`python_skript`, `python`, `javascript`,
   `powershell`). Ziele: jede Sprache aus `targets.py`/`shell_targets.py`, dazu `exe-windows` und `exe-linux`.
4. **Ziel erzeugen** – hier und nur hier entsteht lesbarer Quelltext (oder die EXE).
5. **Rundreise** – Ausgabe des Ziels gleich der VM-Ausgabe: Python (Funktion und Skript), JavaScript über node, bash, powershell,
   bat (cmd), c (selbst übersetzt mit gcc bzw. zig cc), Windows-EXE und die Linux-EXE unter WSL. Fehlt das Werkzeug (oder antwortet
   WSL nicht), steht das Ziel als **UNVERIFIED** mit Grund im Beleg; arduino bleibt immer UNVERIFIED (keine Platine). Ein
   Linux-Programm unter WSL heißt im Beleg `ausgefuehrt: WSL <Distribution>` mit `linux_nativ: UNVERIFIED`, nie natives Linux.
   Die VM-Prüfung, Zielübersetzung und der Bau laufen seit C804 in einem eigenen Arbeiterprozess mit Zeit- und
   Speichergrenze; auch das Ziel `python` wird für die Rundreise in einem eigenen Prozess ausgeführt.
   Schranken der ausführbaren Rundreise-Prozesse (`_lauf`, seit C780.4): eigener temporärer Laufordner als Arbeitsordner (wird danach
   entfernt), Umgebung nur aus `UMGEBUNG_ERLAUBT` (kein Owner-Token, keine Geheimnisse, auch kein `WSLENV`; Temp und Heim
   zeigen auf den Laufordner; unter WSL zusätzlich `env -i`), Zeitgrenze `LAUF_GRENZE_S` (60 s). Bei Ablauf enden der Prozess
   und alle Nachfahren, auch verwaiste (Windows: Job-Objekt mit KILL_ON_JOB_CLOSE, sonst Prozessgruppe; unter WSL zusätzlich
   `timeout`); auch nach einem normalen Ende bleibt kein Hintergrundprozess des Ziels zurück. **Keine Abschottung:** das Ziel
   läuft mit den Rechten des Windows-Benutzers (unter WSL mit Zugriff auf `/mnt/*`); Laufordner, Umgebung und Zeitgrenze begrenzen
   Spuren, Geheimnisse und Dauer, nicht den Dateizugriff. Das ist vertretbar, weil nur Quelltext aus dem eigenen Übersetzer läuft
   (die Befehle aus `isa_v5` und `isa_v6` kennen als Ein- und Ausgabe nur `IN` und `OUT`, seit 0.2.0 dazu das Lesen
   der Eingabeliste über `INAT`/`INCNT`, keine Datei- oder Netzbefehle; 95 gezählt am 01.11.2026, 98 am 12.11.2026, 113 am 20.12.2026; Dateien, Zeit und Zufall nur über `HOSTCALL` mit Zulassung). PowerShell läuft mit `-NoProfile
   -NonInteractive -File`; die Ausführungsrichtlinie des Systems bleibt unverändert (kein `-ExecutionPolicy`), verbietet sie das
   Skript, ist die Rundreise UNVERIFIED. Ausgeführt wird nur der Quelltext, den der Job im Zielschritt selbst erzeugt hat.
   Ausgaberegel: bash, powershell und Skripte drucken ab zwei Zeichen Text, sonst eine Zahl je Zeile; bat und c immer eine Zahl je
   Zeile. **Ausgabeart** (`ausgabe`: `auto`, `zahlen`, `text`; seit dem Entwurf FOLGE, 01.11.2026): `auto` rät wie eben,
   `zahlen` druckt immer eine Zahl je Zeile, `text` druckt Zeichen, sobald alle Ausgaben Zeichen sind. Sie gilt für python_skript,
   bash, powershell und die EXE (`AUSGABE_ZIELE`; c und bat drucken immer Zahlen, ein Text als C- oder Batch-Ziel erscheint also als
   Zeichencodes); der Entwurf des Kerns setzt sie selbst, weil er weiß, was er erzeugt (unter `auto`
   kam die Folge 50 51 52 als „234“ heraus). `auto` erzeugt bytegleich denselben Quelltext wie vorher.
6. **Ablage** – `<name>.kiz`, Zieldatei und Beleg `<name>-beleg.kiz` (KIZ Teil T) unter der Speicherwurzel des Wirts (`speicherwurzel()/kaizen/programmierjob`, siehe Hostschnittstelle);
   ohne Owner-Token nur neue Dateien, ein Beleg kommt als neuer mit Zeitstempel dazu.

Ohne Zielschritt bleiben genau zwei Dateien, beide KIZ. Lesbares gibt es sonst nur auf ausdrücklichen Wunsch (`anzeigen`).

## Befehlssätze und Ziele

`befehlssaetze(bitcode)` nennt die wirklich benutzten Befehle mit Gruppen: erweiterte nach dem oberen Halbbyte ihres Codes in
`isa_v6.EXT_OPCODES`, Grundbefehle nach der Werkstatt-Gruppentafel. `ziele(bitcode)` ruft jeden Übersetzer wirklich auf; seine
Ablehnung (`KaizenDecodeError`) ist der Grund. Dazu die Abweichung aus `TARGET_NOTES` (etwa Überlauf ab 2^63 bei C) und bei einer EXE,
ob gcc bzw. zig vorhanden ist.

| Programm benutzt | geht nicht |
|---|---|
| Registerbefehle | bash, powershell, bat (Ersatzfolge siehe unten), cuda |
| Heap (`ALLOC`, `FREE`) | cuda (kein Platz im festen Thread-Zustand) |
| `F32DEMOTE`/`F32PROMOTE` | bash, bat |
| Ausnahmen (`TRY`, `ENDTRY`, `THROW`), Felder (`VFADD` bis `VFMATMUL`) | bash, bat |
| `HOSTCALL` | bash, powershell, bat |
| Gleitkomma, feste 64-Bit-Befehle | bat (kein Gleitkomma, kein 64-Bit-Typ) |

Seit dem 12.11.2026 stellen Python, C99, JavaScript und Arduino (und alle Rahmen auf diesen Erzeugern) jeden der 113
Befehle dar, auch die Registerbefehle mit ihren Fehlerfällen (doppelte Belegung, Sicht breiter als das Register, Wert
passt nicht in die Sicht). Die vollständige Matrix Befehl × Ziel ist erzeugt: [sdk/ZIELMATRIX.md](sdk/ZIELMATRIX.md);
jeder Befehl wird in jedem dieser Ziele gegen die VM geprüft.

### Ziel cuda

`cuda` (`cuda_target.py`) erzeugt CUDA C++ mit einem `__global__`-Kernel: **ein Programm je Thread**. Thread t liest
seine Eingaben (`IN`) aus Zeile t des Eingabefelds, schreibt seine Ausgaben (`OUT`) in Zeile t des Ausgabefelds und
meldet Zahl der Ausgaben und Status (0 gut, 1 Laufzeitfehler, 2 Schrittgrenze, 3 Ende ohne HALT). Jeder Thread hat
einen festen eigenen Zustand (Vorgabe 64 Stapelwerte, 32 Aufrufe, 256 Zellen, 16 Ausgaben, 100 000 Schritte; wählbar),
die Threads teilen nichts. Dazu gehören ein Wirtsrahmen (Speicher, Start, Rücklesen), die Form ohne Kopfdateien für
NVRTC und cupy `RawKernel` (`nvrtc=True`) und die Startparameter als Daten (`cuda_parameter`, Schema
`kaizen.cuda-start/1`: Kernelname und Signatur, Block und Grid für eine Thread-Zahl, Form und Größe der Puffer).
Dieselbe Quelle übersetzt ohne CUDA als C++; dann läuft die Thread-Schleife auf der CPU. Belegt sind der CPU-Rückfall
gegen die VM und die Übersetzung nach PTX mit NVRTC; die Übersetzung mit `nvcc` und ein Lauf auf einer Karte sind
UNVERIFIED (Kartenprobe beim nächsten Halt). Im Programmierjob hat `cuda` keine Rundreise und bleibt dort UNVERIFIED.

## Alternative oder Bedarf

Geht ein gefordertes Ziel nicht, endet der Job nie nur mit einem Fehler (Owner: „gleichwertige alternative anbieten“):

- **Ersatzfolge Register über Speicherzellen** (`register_ersatzfolge`; seit dem 12.11.2026 nur noch für bash, powershell und
  bat nötig, die übrigen Ziele bilden die Registerbefehle selbst ab): RALLOC/RFREE/RLOAD/RSTORE werden auf feste Zellen
  umgeschrieben (von 255 abwärts, nie eine vom Programm benutzte); nur vorhandene Befehle, Sprungziele werden umgerechnet. Die Folge
  gilt nur, wenn die VM sie gegen die Ausgabe des Originals belegt. Nicht umgeschrieben werden Programme mit LOADI/STOREI oder CALLI
  (dynamische Adressen bzw. Sprungziele). Fehlerfälle des Originals (doppeltes RALLOC, Sicht breiter als das Register) bleiben nicht erhalten.
- **Anderes Ziel ohne Abweichung** mit bestandener Rundreise.
- Mit `alternative: annehmen` nimmt der Job die erste bestandene Alternative; ohne Zusage wird nichts ersetzt.
- Gibt es keine Alternative, entsteht ein **Bedarf** (Regel BEFEHLSSATZ in `werkzeugbedarf.py`, Vorschlag „erweitern“): Befehl, Ziel, Anlass,
  Belegstelle. Dasselbe gilt für einen Befehl, den KAIZEN nicht hat, und für ein unbekanntes Ziel. Gezählt wird: erkannt, Alternative
  angeboten, erweitert. **Die Aufnahme in `isa_v6`/SPEC gibt nur der Owner frei**, nie ein Automatismus.

<!-- web:ende -->
## Lesbare Fassung und Chat

- Lesbare Fassung (`kaizen.lesbar`, seit SDK 0.2.4): Kernform aus dem Bitcode erkennen → Zwischenform → Ausgeber Python, JavaScript, TypeScript, C, C++, Rust, Go, Java, C#; im Job für python, python_skript, javascript, c mit eigener SHA-256 und Rundreise. Quicksort in JavaScript: 1:1-Fassung 1470 Zeilen (33120 B), lesbare Fassung 36 Zeilen (Funktion 19, 1587 B); Rundreise PASS 22/22 (10 Testfälle des Jobs + 12 Grenz-/Zufallsfälle) für Python, JavaScript, TypeScript (ohne tsc), C, C++, C#; Rust, Go, Java UNVERIFIED (Werkzeuge fehlen auf dem Rechner).

## Offen (C780)

| Punkt | Stand |
|---|---|
| Datenparallele Befehle für CUDA | erledigt 12.11.2026 (Owner-Freigabe für genau drei Befehle): `TID`, `INAT`, `INCNT` in `isa_v6` (Gruppe `0x70`), VM, Python, C99, JavaScript, Arduino (benannter Rückfall) und CUDA; siehe [SCHNITTSTELLEN.md](SCHNITTSTELLEN.md). Offen: Schreiben in ein gemeinsames Feld (nicht freigegeben, kein Bedarf gemeldet); die Entwurfsregeln des Programmierjobs benutzen `INCNT` noch nicht |
| Rundreise des Ziels cuda im Programmierjob, `nvcc`, Lauf auf einer Karte | offen, UNVERIFIED: belegt sind CPU-Rückfall und NVRTC-Übersetzung in `tests/test_kaizen_zielmatrix.py`; Kartenprobe beim nächsten Halt |
| Arduino auf einer Platine | offen, UNVERIFIED: belegt sind die Emulation auf dem Wirt und die Übersetzung für `arduino:mbed_giga:giga`; geflasht wurde nichts |
| v5-VM und Semantik bei `SHL`/`SHR` | erledigt 12.11.2026 (Owner): die v5-VM rechnet jede Schiebeweite wie `semantik.py` und die v6-VM; Test `test_v5_vm_schiebt_wie_die_semantik_und_die_v6_vm` |
| Gleitkomma über Festkomma | offen: Gleichwertigkeit nicht bitgleich belegbar |
| Agent73-Anbindung (TypeScript-Erweiterung) | erledigt 0.9.87 (C780.2); offen: Zähler „ohne KIZ-Weg“ nur in der Erweiterungssitzung, kein Editor-Lauf gegen einen laufenden Kern belegt |
| Native Fassung (`befehlssaetze`, `ziele`, VM-Prüfschritt im nativen KAIZEN-Modul, C131/C132) | offen, eigene Spur, UNVERIFIED |
| Rundreise für bash, powershell, bat, c, Linux-EXE (C780.4) | erledigt 0.9.92 (ADR-0881): ausgeführt mit Schranken, Linux-EXE unter WSL (kein natives Linux, UNVERIFIED); arduino bleibt UNVERIFIED; die Rundreise unter Linux selbst (bash, c, Linux-EXE nativ) ist nicht belegt |
| Entwurf: Text mit Eingaben | teilweise erledigt 03.11.2026 (Regel TEXT_EINGABE): die enge Form „Vorsilbe + Dezimalziffern der einzigen Eingabe“ (Beispiel „Begrüße n“); FizzBuzz selbst erledigt 03.11.2026: `_fizzbuzz`/`_fizzbuzz_text` in `entwurf_folge.py`, belegt in `tests/test_kiz_entwurf_folge.py::test_fizzbuzz_wird_entworfen` und `::test_fizzbuzz_variante_wird_nicht_erfunden` |
| weitere Folgen (Primfaktoren, Binärdarstellung, Tribonacci, Wiederholungen) | erledigt 03.11.2026: alle vier als Bausteine in `entwurf_folge.py` |
| Listen außer den Formen der Regel LISTE | teilweise erledigt 03.11.2026: elementweise Formen (plus_eins, minus_eins, verdoppeln_liste) und ein Filter (filter_gerade/filter_ungerade/filter_positiv/filter_negativ, mit zwingendem Wortbezug, `_code_filter` in `entwurf_liste.py`, belegt in `tests/test_kiz_entwurf_liste.py::test_weitere_formen` und `::test_filter_ohne_wortbezug_erfindet_kein_programm`); offen: eine Operation mit einem variablen Faktor aus dem Zweck -- liegt außerhalb des Suchraums, der Entwurf meldet „keine Listenform“ und schreibt keinen Code |
| Regel ZAEHLER (RECHNUNG): bedingter Zähler über [1..x] | erledigt 03.11.2026: `teileranzahl(n)`, `primzahlanzahl(n)` über den gemeinsamen Baustein `_zaehler_code`/`_zaehler_ref` in `entwurf_rechnung.py`, nur vorhandene isa_v6-Befehle; belegt in `tests/test_kiz_entwurf_rechnung_matrix.py` (Zeilen N4-teileranzahl, P3-primzahlen-bis-n, Gegenproben Q1/Q2 außerhalb) |
| Zeitgrenze der Ausdruckssuche (RECHNUNG) als Kandidatenbudget statt Wanduhr | offen: `ZEIT_S`/`frist` in `entwurf_rechnung.py` ist maschinenabhängige Wanduhrzeit (Befund siehe Lieferung 015); ein Schritt-/Kandidatenbudget analog `MAX_SCHRITTE`/`_schritte()` wäre möglich, ändert aber das heutige Verhalten (reproduzierbar statt maschinenabhängig) und braucht eine Kalibrierung an einer Referenzmaschine -- Entscheidung steht aus |
| Variable Zahl von Eingaben („Summe aller Eingaben“) | Befehl vorhanden seit 12.11.2026: `INCNT` (Zahl der Eingaben) und `INAT` (Eingabe an einer Stelle), Owner-Freigabe; ein Programm dafür steht als Beispiel in [sdk/ISA.md](sdk/ISA.md). Offen: die Entwurfsregeln (`entwurf_*`) erzeugen es noch nicht selbst, dort gilt weiter „Anzahl als erste Eingabe“ |
| Webseite (Rahmen webseite, C786/C787) | erledigt 0.9.97: ein Programm ohne Eingaben darf den Rahmen webseite erzeugen (`RAHMEN_JOBZIELE`, `titel`), Rundreise des Seitenskripts unter node; `nur_vm` (öffentlicher Chat): nur die VM, keine Zielübersicht, keine Ersatzziele; offen: Seitenstruktur aus dem Entwurf, Ziele html und html+js, Vorschau, DOM-Rundreise (C794); 0.9.98: Strukturstrom und Ziele seite/seite_js mit Rundreise (node bzw. DOM-Vergleich im Edge), Reiter, Vorschau (ADR-0882) |
| Lesbare Fassung weiterer Sprachen (C957) | offen: Rust, Go, Java, C# als Job-Ziele anbinden (Ausgeber vorhanden, Rundreise UNVERIFIED ohne Werkzeug); Kotlin, Swift, Scala, Ruby, PHP, Lua, PowerShell, Bash ohne Ausgeber; Lernplan Zwischenform → Zielcode mit Gate Rundreise |
| Chat-Programmierauftrag im Hauptkern (C956) | offen: Abnahme nach Kernneustart und Owner-Test „ohne Rückfrage“ |
| Werkstatt-Weg v6 im laufenden Kern | C780.1 erledigt 0.9.87: `werkstatt.packen`/`ausfuehren`/`klartext`, der Job nutzt dieselben Funktionen; offen: Studio- und Endpunktweg im laufenden Kern (nur auf Funktionsebene geprüft) |



## Zahlen in Testfällen

`inputs` ist eine Liste. Eingaben und Sollwerte müssen ganze Zahlen darstellen. Wahrheitswerte und Nachkommastellen ungleich null führen zu einem Fehler. Für JavaScript werden große Eingaben als Dezimaltext an BigInt übergeben.
