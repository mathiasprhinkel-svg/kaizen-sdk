# Mitarbeit am KAIZEN-SDK

## Woher das Paket kommt

Dieser Baum wird erzeugt (`module/kaizen/tools/sdk_bauen.py` im Quellprojekt). Änderungen gehören in die kanonischen
Quellen, nicht in den erzeugten Baum; `HERKUNFT.md` nennt zu jeder Datei ihre Quelle und Prüfsumme.

## Prüfen

```text
python -m pip install .
python -m unittest discover -s tests
python beispiele/01_bitcode_weg.py
```

Die Tests brauchen nur die Standardbibliothek. Z3 ist optional (`pip install ".[verifier]"`); ohne Z3 meldet
`kiz_pruefen` die Division durch null als nicht geprüft, nie als bestanden.

## Regeln

- **Der Befehlssatz ändert sich nicht durch einen Beitrag.** Neue Befehle, geänderte Kodierung oder geänderte Bedeutung
  eines Befehls gibt nur der Rechteinhaber frei. Ein fehlender Befehl ist ein Bedarf: bitte mit Anlass, Ziel und
  Beispielprogramm melden.
- **Die VM und `semantik.py` sind der Maßstab.** Ein Zielübersetzer ist richtig, wenn sein Ergebnis für jede Eingabe dem
  der VM gleicht; jede benannte Abweichung steht in `TARGET_NOTES` und in der Zielmatrix. Ein neuer oder geänderter
  Übersetzer bringt seine Rundreise gegen die VM mit, an Randwerten, positiv und negativ.
- **Kein lesbarer Zwischenstand.** Zwischen Kompilieren und Zielschritt ist der Bitcode die einzige Programmform.
- **Der Vertrag `kaizen.ki/1` ist stabil.** Felder kommen dazu, vorhandene ändern ihre Bedeutung nicht; ein Bruch ist
  eine neue Vertragsnummer.
- **Keine Abhängigkeit zur Laufzeit** außer der Python-Standardbibliothek. Kein Import außerhalb des Pakets und der Standardbibliothek.
- Belege statt Behauptungen: was nicht ausgeführt wurde, heißt UNVERIFIED.

## Lizenz der Beiträge

Das SDK steht unter Apache-2.0. Für Beiträge gilt Abschnitt 5 der Lizenz (`LICENSE`): ein eingereichter Beitrag steht
ohne weitere Abrede unter denselben Bedingungen. Neue Quelldateien tragen die Kennung
`SPDX-License-Identifier: Apache-2.0` im Dateikopf. Bitte keine Dateien fremder Herkunft beilegen; was das Paket braucht,
wird als eigene Fassung geschrieben und gegen das Vorbild getestet.
