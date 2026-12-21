# KAIZEN – Werkzeuge für Agenten

<!-- erzeugt von module/kaizen/tools/sdk_bauen.py --doku-schreiben; nicht von Hand ändern -->

Art: erzeugt. Vertrag `kaizen.ki/1`. Quelle: `agentenwerkzeuge.WERKZEUGE`. Dieselbe Beschreibung liefert
`kaizen werkzeuge --form kaizen|mcp|anthropic|openai`; der Dienst `kaizen dienst` spricht JSON-RPC 2.0, eine
Nachricht je Zeile (`initialize`, `ping`, `tools/list`, `tools/call`; MCP-Protokollstand 2025-06-18).

Arbeitsweg: `isa_beschreiben` → `kiz_kompilieren` → `kiz_pruefen` → `kiz_ausfuehren` → `kiz_ziel`.

Jede Antwort trägt `vertrag` und `ok`. Bei `ok: false` steht in `fehler` die Art und ein Text; eine Ausnahme
verlässt die Schnittstelle nie.

## `kiz_kompilieren`

Baut aus einer KAIZEN-Instruktionsfolge den KIZ-Bitcode. Der Bitcode ist das Programm; alle weiteren Werkzeuge nehmen 'bitcode_hex'. Instruktionen: NAME oder NAME:operand (siehe isa_beschreiben); im Feld 'text' setzt 'name:' eine Sprungmarke und '@name' benutzt sie.

Eingabe:

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "instruktionen": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "minItems": 1,
      "description": "eine Instruktion je Eintrag, z. B. [\"IN\", \"IN\", \"ADD\", \"OUT\", \"HALT\"]"
    },
    "text": {
      "type": "string",
      "description": "dasselbe als Text: Instruktionen durch Leerraum getrennt, ';' oder '#' beginnt einen Kommentar"
    }
  }
}
```

Felder der Antwort bei `ok: true`: `bitcode_hex`, `sha256`, `bytes`, `instruktionen`, `pruefsumme`, `isa_version`, `erweitert`. Pflicht: `bitcode_hex`, `sha256`, `bytes`, `instruktionen`, `erweitert`.

## `kiz_pruefen`

Prüft einen Bitcode ohne ihn auszuführen: Container und Prüfsumme, Befehle, Sprungziele, Stapeltiefe, Erreichbarkeit; mit z3=true zusätzlich Division durch null bis zur Entroll-Schranke. 'gueltig' heißt: kein Befund widerspricht.

Eingabe:

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "bitcode_hex"
  ],
  "properties": {
    "bitcode_hex": {
      "type": "string",
      "pattern": "^([0-9a-fA-F]{2})+$",
      "description": "das Programm: KIZ-Container als Hex-Zeichenkette (Ausgabe von kiz_kompilieren)"
    },
    "z3": {
      "type": "boolean",
      "description": "Z3 benutzen, wenn installiert (Vorgabe nein)"
    },
    "entrollen": {
      "type": "integer",
      "minimum": 1,
      "maximum": 4096
    }
  }
}
```

Felder der Antwort bei `ok: true`: `bitcode_hex`, `sha256`, `bytes`, `instruktionen`, `pruefsumme`, `isa_version`, `erweitert`, `gueltig`, `pruefbar`, `befunde`, `reparatur`. Pflicht: `gueltig`, `pruefbar`, `befunde`.

## `kiz_ausfuehren`

Führt einen Bitcode auf der KAIZEN-VM aus, einmal je Testfall. Ein Testfall hat 'eingaben' (Werte für IN) und 'erwartet' (die Ausgabeliste von OUT). 'alle_bestanden' ist die Freigabe für den Zielschritt. Grenzen: 'max_schritte' und optional 'frist_s' (Wandzeit, eigener Prozess).

Eingabe:

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "bitcode_hex"
  ],
  "properties": {
    "bitcode_hex": {
      "type": "string",
      "pattern": "^([0-9a-fA-F]{2})+$",
      "description": "das Programm: KIZ-Container als Hex-Zeichenkette (Ausgabe von kiz_kompilieren)"
    },
    "testfaelle": {
      "type": "array",
      "minItems": 1,
      "maxItems": 256,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "properties": {
          "eingaben": {
            "type": "array",
            "items": {
              "type": "integer"
            },
            "maxItems": 100000
          },
          "erwartet": {
            "type": "array",
            "items": {
              "type": "integer"
            },
            "maxItems": 100000
          }
        }
      }
    },
    "eingaben": {
      "type": "array",
      "items": {
        "type": "integer"
      },
      "maxItems": 100000
    },
    "max_schritte": {
      "type": "integer",
      "minimum": 1,
      "maximum": 50000000
    },
    "frist_s": {
      "type": "number",
      "exclusiveMinimum": 0,
      "maximum": 60.0
    }
  }
}
```

Felder der Antwort bei `ok: true`: `sha256`, `laeufe`, `testfaelle`, `bestanden`, `alle_bestanden`, `grenzen`. Pflicht: `laeufe`, `testfaelle`, `bestanden`, `alle_bestanden`.

## `kiz_ziel`

Der Zielschritt: übersetzt einen Bitcode in Quelltext des Ziels (python, c, javascript, arduino, cuda und weitere). Erst hier entsteht lesbarer Text. Ohne 'ziel' kommt die Zielliste mit Sprache, Zahlentyp und Abweichung von der VM; mit 'bitcode_hex' dazu, ob das Programm je Ziel darstellbar ist.

Eingabe:

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "bitcode_hex": {
      "type": "string",
      "pattern": "^([0-9a-fA-F]{2})+$",
      "description": "das Programm: KIZ-Container als Hex-Zeichenkette (Ausgabe von kiz_kompilieren)"
    },
    "ziel": {
      "type": "string",
      "description": "Zielname aus der Zielliste"
    },
    "optionen": {
      "type": "object",
      "description": "benannte Schalter des Übersetzers, z. B. {\"function_name\": \"summe\"}"
    }
  }
}
```

Felder der Antwort bei `ok: true`: `quelltext`, `quelltext_sha256`, `ziel`, `sprache`, `zahlen`, `abweichung`, `endung`, `ziele`.

## `isa_beschreiben`

Beschreibt den KAIZEN-Befehlssatz: 'kompakt' als knapper Text für den Kontext eines Modells (Befehle, Kodierung, Grenzen, ausgeführte Beispiele), 'json' als Tabelle, 'zielmatrix' als Abdeckung Befehl × Ziel, 'grammatik' als GBNF für grammatikgeführte Ausgabe. Vor dem ersten kiz_kompilieren einmal lesen.

Eingabe:

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "form": {
      "type": "string",
      "enum": [
        "kompakt",
        "json",
        "zielmatrix",
        "grammatik"
      ]
    }
  }
}
```

Felder der Antwort bei `ok: true`: `form`, `text`, `isa`, `zielmatrix`, `sha256`. Pflicht: `form`.

## `kiz_naechste`

Geführte Erzeugung: nennt zu einem Programmanfang die Befehle, die als Nächstes stehen dürfen (aus Stapeltiefe, Sprungzielen, Aufrufen und Handlern), die gesetzten und offenen Sprungmarken und ob das Programm vollständig ist. 'gesperrt' nennt zu jedem Grund die Befehle, die jetzt nicht gehen.

Eingabe:

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "instruktionen": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "description": "die bisherigen Zeilen, auch leer; 'name:' setzt eine Sprungmarke"
    },
    "text": {
      "type": "string",
      "description": "dasselbe als Text"
    }
  }
}
```

Felder der Antwort bei `ok: true`: `befehle`, `sprungmarken`, `marken`, `ende`, `gesperrt`, `erreichbar`, `tiefe`, `instruktionen`, `register`. Pflicht: `befehle`, `sprungmarken`, `marken`, `ende`, `gesperrt`.

## Fehlerarten

| Art | Bedeutung |
|---|---|
| `ANFRAGE` | die Anfrage hat die falsche Form (Feld fehlt, falscher Typ, Grenze überschritten) |
| `BEFEHL_UNBEKANNT` | eine Instruktion gehört nicht zum Befehlssatz oder hat falsche Operanden |
| `BITCODE_UNGUELTIG` | kein gültiger KIZ-Container oder nicht dekodierbarer Bitstrom |
| `INTERN` | unerwarteter Fehler in KAIZEN |
| `LAUFZEIT` | die VM hat das Programm abgebrochen (Stapel, Division durch null, fehlende Eingabe …) |
| `SCHRITTGRENZE` | das Programm hat die Schrittgrenze der VM erreicht |
| `WERKZEUG_UNBEKANNT` | das Werkzeug gibt es nicht |
| `ZEITGRENZE` | der Lauf hat die Wandzeitgrenze überschritten und wurde beendet |
| `ZIEL_NICHT_DARSTELLBAR` | das Ziel kann einen benutzten Befehl nicht darstellen |
| `ZIEL_UNBEKANNT` | das Ziel gibt es nicht |
