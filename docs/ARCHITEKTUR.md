# KAIZEN – Architektur

Art: Anleitung (aktuell). Stand 25.11.2026; gilt für die Modulversion 0.3.0 (`modul.kiz`). 0.3.0 ergänzt gegenüber 0.2.6 die KAIZEN-IDE
als eigenes Programm und die Setups; Befehlssatz, Container und die Verträge `kaizen.ki/1` und `kaizen.host/1` sind unverändert.

<!-- web:nur
Die Bibliothek heißt `kaizen`; dieselbe Quelle läuft unverändert auch eingebettet in ein anderes System (alle Importe
innerhalb des Pakets sind relativ).
-->

## Schichten

| Schicht | Module | braucht |
|---|---|---|
| Sprachkern | `isa`, `isa_v5`, `isa_v6`, `codec_v6`, `semantik`, `container`, `bitcode`, `interpreter*`, `registers`, `verifier`, `targets`, `shell_targets`, `cuda_target`, `zielmatrix` | nur die Standardbibliothek (Z3 optional) |
| KI-Vertrag | `ki`, `agentenwerkzeuge`, `isa_text`, `cli`, `cli_texte`, `meldungen_en` | den Sprachkern |
| Werkstatt und Job | `werkstatt`, `programmierjob`, `lesbar`, `binaries`, `entwurf*`, `werkzeuge`, `werkzeugbedarf`, `rahmen`, `struktur`, `beispiele*` | die Hostschnittstelle |
| IDE | `ide` (Programm, HTTP auf 127.0.0.1), `ide_text`, `ide_modell`, `webinterface/` | Werkstatt und Job; ein Modell ist optional |
| Wirt | `host` (Vertrag `kaizen.host/1`, Standardwirt) | nur die Standardbibliothek |
| ZENITH-eigene Bestände | `bibliothek`, `zenith_bibliothek` | Dienste des Wirts (`code_aufgaben`, `quellpfade`) |


## Programmierjob und Wirt

Programmierjobs arbeiten in einem separaten Python-Prozess; KIZ bleibt die interne Programmform. Was der Job von seiner
Umgebung braucht (Zeit, Stand, Ablage, Fehlercodes, Prozessflags), fragt er über die Hostschnittstelle. Governance,
Ledger, Mesh und Agent73 gehören dem ZENITH-Wirt; ohne ihn melden die betroffenen Funktionen `HostFehlt` bzw.
den fehlenden Dienst, sie raten nichts.

## Eigenes Programm

Unter Windows starten `kaizen.exe` (Kommandozeile) und `kaizen-ide.exe` (IDE ohne Konsolenfenster) das Paket neben sich (`lib/`) mit einer
mitgelieferten, abgeschotteten Laufzeit (`laufzeit/`); eine Python-Installation ist nicht nötig. Der Starter ist ein kleines natives Programm:
er rechnet nichts, findet seine Teile über den eigenen Ort und nimmt die Laufzeit mit, wenn er endet. Unter Linux läuft dasselbe Paket mit
dem Python des Systems (3.11 oder neuer). Eine Laufzeit für Linux liegt nicht bei; das ist offen.

## Native Teile

Die native C-API prüft und liest den KIZ-Container. Sie ist weder eine native VM noch ein Decoder für den Inhalt
komprimierter KIZ-Textdatensätze. Eine native VM ist geplant, nicht gebaut (siehe
[STATUS-UND-RELEASES.md](STATUS-UND-RELEASES.md)).
