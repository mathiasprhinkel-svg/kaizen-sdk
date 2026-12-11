# SPDX-License-Identifier: Apache-2.0
"""Beispielprogramme in KAIZEN (ADR-0424).

Owner 2026-09-25: 'paar beispiel programme in kiz zb idealerweise eine kleine
website, in javascript game, noch ein snake, paar andere sachen'.

Jedes Beispiel ist ein echtes KAIZEN-Programm, geschrieben in der Assembler-
Schreibweise mit Sprungmarken (`assemble_v5`) und drei Hilfen dieser Datei:

* `# …`             Kommentar bis Zeilenende;
* `PUSHN:<Zahl>`    beliebige Ganzzahl (PUSHI trägt nur 8 Bit) -- wird zu
                    PUSHI/SHL/OR, negative Zahlen mit NEG;
* `TEXT <Rest>`     der Rest der Zeile als Zeichen ausgeben (je Zeichen
                    sein Unicode-Wert, dann OUT);
* `NL`              einen Zeilenumbruch ausgeben.

Die Ziele `webseite` und `spiel` (`zenith.kaizen.rahmen`) machen aus den
Ausgaben etwas Sichtbares: eine Seite aus den ausgegebenen Zeichen, ein
Rasterspiel, dessen Logik je Takt das KAIZEN-Programm rechnet.

Spielprotokoll (Ziel `spiel`): Eingaben je Takt `taste, takt, zufall, n,
zustand[n]` (taste 0 keine, 1 hoch, 2 rechts, 3 runter, 4 links, 5
Leertaste); Ausgaben `breite, hoehe, zellen[breite*hoehe] (Farbe 0..7),
punkte, status (0 läuft, 1 vorbei), n, zustand[n]` -- der Zustand kommt im
nächsten Takt wieder herein.

Konsolenprotokoll (Ziel `konsole`, im Browser oder als native EXE, ADR-0425):
Eingaben je Runde `eingabe, runde, zufall, n, zustand[n]` (eingabe = die Zahl,
die der Mensch eintippt); Ausgaben `zeichen…, -1, status (0 weiter, 1 Ende),
n, zustand[n]`.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import beispiele_struktur as _S
from .isa_v5 import assemble_v5


def pushn(wert: int) -> list[str]:
    """Eine beliebige Ganzzahl auf den Stapel -- PUSHI trägt nur 0..255."""
    if wert < 0:
        return pushn(-wert) + ["NEG"]
    if wert <= 255:
        return [f"PUSHI:{wert}"]
    teile = wert.to_bytes((wert.bit_length() + 7) // 8, "big")
    aus = [f"PUSHI:{teile[0]}"]
    for byte in teile[1:]:
        aus += ["PUSHI:8", "SHL", f"PUSHI:{byte}", "OR"]
    return aus


def uebersetzen(quelle: str) -> list[str]:
    """Quelltext (Assembler mit Marken, `PUSHN`, `TEXT`, Kommentaren) -> Instruktionen."""
    zeilen: list[str] = []
    for roh in quelle.splitlines():
        text = roh.strip()
        if text.startswith("TEXT "):
            for zeichen in roh[roh.index("TEXT ") + 5:]:
                zeilen += pushn(ord(zeichen)) + ["OUT"]
            continue
        text = text.split("#", 1)[0]
        for wort in text.split():
            if wort.startswith("PUSHN:"):
                zeilen += pushn(int(wort[6:]))
            elif wort == "NL":
                zeilen += ["PUSHI:10", "OUT"]
            else:
                zeilen.append(wort)
    return assemble_v5(zeilen)


@dataclass(frozen=True)
class Beispiel:
    name: str
    titel: str
    ziel: str                 # vm | text | python | webseite | spiel | konsole
    beschreibung: str
    quelle: str
    eingaben: tuple[int, ...] = ()
    takt_ms: int = 150          # Ziele spiel und leinwand: Zeit je Takt
    sprache: str = "asm"        # ADR-0443: 'struktur' -- Python-Teilmenge, übersetzt von zenith.kaizen.struktur

    def programm(self) -> list[str]:
        if self.sprache == "struktur":
            return _struktur_befehle(self.quelle, _MODUS.get(self.ziel, "programm"))
        return uebersetzen(self.quelle)


#: ADR-0443: welcher Übersetzungsmodus zu welchem Ziel gehört
_MODUS = {"konsole": "konsole", "dialog": "dialog", "leinwand": "leinwand"}
_GEBAUT: dict[tuple[str, str], list[str]] = {}


def _struktur_befehle(quelle: str, modus: str) -> list[str]:
    """Strukturierte Quelle -> Instruktionen, einmal je Quelle und Modus (die Werkstatt fragt oft)."""
    schluessel = (quelle, modus)
    if schluessel not in _GEBAUT:
        from .struktur import befehle

        _GEBAUT[schluessel] = befehle(quelle, modus)
    return list(_GEBAUT[schluessel])


TTT_QUELLE = '''
# Tic-Tac-Toe Infinite -- du (X) gegen ZENITH (O). Jede Seite hat höchstens drei Zeichen; das vierte
# löscht das älteste eigene. Klein geschrieben (x, o) = verschwindet beim nächsten eigenen Zug.
# Konsolenprotokoll: Eingaben eingabe, runde, zufall, n, zustand[n]; Ausgaben Zeichen..., -1, status, n, zustand[n]
# Speicher: 0 eingabe, 1 runde, 2 zufall, 3 n; Brett 100..108 (0 frei, 1 X, 2 O), Probebrett 110..118,
#           X-Reihe 20..22 + Anzahl 23, O-Reihe 24..26 + Anzahl 27, 28 Sieger, 29/30 Punkte, Linien 200..223
  CALL:@linien_laden
  IN STORE:0 IN STORE:1 IN STORE:2 IN STORE:3
  LOAD:3 JZ:@erststart
  PUSHI:0 STORE:42
z_brett:
  LOAD:42 PUSHI:9 LT JZ:@z_rest
  IN LOAD:42 PUSHI:100 ADD STOREI
  LOAD:42 PUSHI:1 ADD STORE:42
  JMP:@z_brett
z_rest:
  IN STORE:20 IN STORE:21 IN STORE:22 IN STORE:23 IN STORE:24 IN STORE:25 IN STORE:26 IN STORE:27
  IN STORE:28 IN STORE:29 IN STORE:30
  JMP:@zug
erststart:
  PUSHI:0 STORE:29 PUSHI:0 STORE:30
  CALL:@neues_spiel
TEXT TIC-TAC-TOE INFINITE -- du spielst X, ZENITH spielt O.
  NL
TEXT Jede Seite hat höchstens drei Zeichen: das vierte löscht das älteste eigene.
  NL
TEXT Klein geschrieben (x, o) = verschwindet beim nächsten eigenen Zug. 99 beendet.
  NL NL
  JMP:@anzeigen
zug:
  LOAD:0 PUSHI:99 EQ JNZ:@ende_spiel
  LOAD:28 JZ:@laeuft
  LOAD:0 JNZ:@hinweis_neu
  CALL:@neues_spiel
TEXT Neues Spiel.
  NL
  JMP:@anzeigen
hinweis_neu:
TEXT 0 = neues Spiel, 99 = beenden.
  NL
  JMP:@anzeigen
laeuft:
  LOAD:0 PUSHI:1 LT LOAD:0 PUSHI:9 GT OR JNZ:@ungueltig
  LOAD:0 PUSHI:99 ADD LOADI JNZ:@belegt
  LOAD:0 PUSHI:1 SUB STORE:45
  PUSHI:1 STORE:41 CALL:@setzen
  PUSHI:100 STORE:40 PUSHI:1 STORE:41 CALL:@gewinn
  LOAD:44 JZ:@zenith_zieht
  PUSHI:1 STORE:28 LOAD:29 PUSHI:1 ADD STORE:29
TEXT Drei in einer Reihe -- du gewinnst!
  NL
  JMP:@anzeigen
zenith_zieht:
  CALL:@wahl
  PUSHI:2 STORE:41 CALL:@setzen
TEXT ZENITH setzt auf
  PUSHI:32 OUT LOAD:45 PUSHI:49 ADD OUT PUSHI:46 OUT NL
  PUSHI:100 STORE:40 PUSHI:2 STORE:41 CALL:@gewinn
  LOAD:44 JZ:@anzeigen
  PUSHI:2 STORE:28 LOAD:30 PUSHI:1 ADD STORE:30
TEXT Drei in einer Reihe -- ZENITH gewinnt.
  NL
  JMP:@anzeigen
ungueltig:
TEXT Bitte ein Feld von 1 bis 9 (99 = beenden).
  NL
  JMP:@anzeigen
belegt:
TEXT Das Feld ist besetzt.
  NL
anzeigen:
  NL CALL:@brett NL
TEXT Stand: du
  PUSHI:32 OUT LOAD:29 CALL:@zahl
TEXT , ZENITH
  PUSHI:32 OUT LOAD:30 CALL:@zahl NL
  LOAD:28 JZ:@frage
TEXT 0 = neues Spiel, 99 = beenden
  JMP:@frage_ende
frage:
TEXT Dein Zug (1-9):
frage_ende:
  PUSHI:32 OUT
  PUSHN:-1 OUT PUSHI:0 OUT
  CALL:@zustand_aus
  HALT
ende_spiel:
TEXT Danke fürs Spielen. Endstand: du
  PUSHI:32 OUT LOAD:29 CALL:@zahl
TEXT , ZENITH
  PUSHI:32 OUT LOAD:30 CALL:@zahl NL
  PUSHN:-1 OUT PUSHI:1 OUT
  CALL:@zustand_aus
  HALT

neues_spiel:
  PUSHI:0 STORE:42
ns_feld:
  LOAD:42 PUSHI:9 LT JZ:@ns_rest
  PUSHI:0 LOAD:42 PUSHI:100 ADD STOREI
  LOAD:42 PUSHI:1 ADD STORE:42
  JMP:@ns_feld
ns_rest:
  PUSHI:0 STORE:23 PUSHI:0 STORE:27 PUSHI:0 STORE:28
  RET

setzen:
  # Spieler 41 setzt Feld 45; hat er schon drei, verschwindet sein ältestes
  LOAD:41 PUSHI:1 SUB PUSHI:4 MUL PUSHI:20 ADD STORE:46
  LOAD:46 PUSHI:3 ADD LOADI PUSHI:3 LT JNZ:@s_platz
  PUSHI:0 LOAD:46 LOADI PUSHI:100 ADD STOREI
  LOAD:46 PUSHI:1 ADD LOADI LOAD:46 STOREI
  LOAD:46 PUSHI:2 ADD LOADI LOAD:46 PUSHI:1 ADD STOREI
  LOAD:46 PUSHI:3 ADD LOADI PUSHI:1 SUB LOAD:46 PUSHI:3 ADD STOREI
s_platz:
  LOAD:45 LOAD:46 LOAD:46 PUSHI:3 ADD LOADI ADD STOREI
  LOAD:46 PUSHI:3 ADD LOADI PUSHI:1 ADD LOAD:46 PUSHI:3 ADD STOREI
  LOAD:41 LOAD:45 PUSHI:100 ADD STOREI
  RET

gewinn:
  # drei gleiche von Spieler 41 auf dem Brett ab Adresse 40? -> 44 = 1/0
  PUSHI:0 STORE:44 PUSHI:0 STORE:60
g_linie:
  LOAD:60 PUSHI:8 LT JZ:@g_ende
  LOAD:60 PUSHI:3 MUL PUSHI:200 ADD STORE:61
  LOAD:61 LOADI LOAD:40 ADD LOADI LOAD:41 EQ
  LOAD:61 PUSHI:1 ADD LOADI LOAD:40 ADD LOADI LOAD:41 EQ AND
  LOAD:61 PUSHI:2 ADD LOADI LOAD:40 ADD LOADI LOAD:41 EQ AND
  JZ:@g_weiter
  PUSHI:1 STORE:44 RET
g_weiter:
  LOAD:60 PUSHI:1 ADD STORE:60
  JMP:@g_linie
g_ende:
  RET

wahl:
  # ZENITHs Zug nach 45: gewinnen, sonst blocken, sonst Mitte, sonst ein zufälliges freies Feld
  PUSHI:2 STORE:71 CALL:@suche_gewinn LOAD:72 PUSHI:0 GE JNZ:@w_fertig
  PUSHI:1 STORE:71 CALL:@suche_gewinn LOAD:72 PUSHI:0 GE JNZ:@w_fertig
  PUSHI:104 LOADI JNZ:@w_zufall
  PUSHI:4 STORE:72
  JMP:@w_fertig
w_zufall:
  LOAD:2 PUSHI:9 MOD STORE:72
w_frei:
  LOAD:72 PUSHI:100 ADD LOADI JZ:@w_fertig
  LOAD:72 PUSHI:1 ADD PUSHI:9 MOD STORE:72
  JMP:@w_frei
w_fertig:
  LOAD:72 STORE:45
  RET

suche_gewinn:
  # Feld, auf dem Spieler 71 sofort gewönne (sein ältestes Zeichen verschwindet dabei mit) -> 72, sonst -1
  PUSHI:0 STORE:70
sg_feld:
  LOAD:70 PUSHI:9 LT JZ:@sg_keins
  LOAD:70 PUSHI:100 ADD LOADI JNZ:@sg_weiter
  PUSHI:0 STORE:73
sg_kopie:
  LOAD:73 PUSHI:9 LT JZ:@sg_kopiert
  LOAD:73 PUSHI:100 ADD LOADI LOAD:73 PUSHI:110 ADD STOREI
  LOAD:73 PUSHI:1 ADD STORE:73
  JMP:@sg_kopie
sg_kopiert:
  LOAD:71 PUSHI:1 SUB PUSHI:4 MUL PUSHI:20 ADD STORE:74
  LOAD:74 PUSHI:3 ADD LOADI PUSHI:3 LT JNZ:@sg_setzen
  PUSHI:0 LOAD:74 LOADI PUSHI:110 ADD STOREI
sg_setzen:
  LOAD:71 LOAD:70 PUSHI:110 ADD STOREI
  PUSHI:110 STORE:40 LOAD:71 STORE:41 CALL:@gewinn
  LOAD:44 JZ:@sg_weiter
  LOAD:70 STORE:72 RET
sg_weiter:
  LOAD:70 PUSHI:1 ADD STORE:70
  JMP:@sg_feld
sg_keins:
  PUSHN:-1 STORE:72 RET

brett:
  PUSHI:0 STORE:50
b_zeile:
  LOAD:50 PUSHI:3 LT JZ:@b_ende
  PUSHI:0 STORE:51
b_feld:
  LOAD:51 PUSHI:3 LT JZ:@b_zeile_ende
  PUSHI:32 OUT
  LOAD:50 PUSHI:3 MUL LOAD:51 ADD STORE:52
  CALL:@zeichen
  PUSHI:32 OUT
  LOAD:51 PUSHI:2 LT JZ:@b_kein_strich
  PUSHI:124 OUT
b_kein_strich:
  LOAD:51 PUSHI:1 ADD STORE:51
  JMP:@b_feld
b_zeile_ende:
  NL
  LOAD:50 PUSHI:2 LT JZ:@b_keine_linie
TEXT ---+---+---
  NL
b_keine_linie:
  LOAD:50 PUSHI:1 ADD STORE:50
  JMP:@b_zeile
b_ende:
  RET

zeichen:
  # Feld 52: Ziffer, wenn frei; X/O, klein wenn es beim nächsten Zug des Besitzers verschwindet
  LOAD:52 PUSHI:100 ADD LOADI STORE:53
  LOAD:53 JNZ:@z_besetzt
  LOAD:52 PUSHI:49 ADD OUT RET
z_besetzt:
  LOAD:53 PUSHI:1 SUB PUSHI:4 MUL PUSHI:20 ADD STORE:54
  LOAD:54 PUSHI:3 ADD LOADI PUSHI:3 EQ LOAD:54 LOADI LOAD:52 EQ AND STORE:55
  LOAD:53 PUSHI:1 EQ JZ:@z_o
  PUSHI:88 LOAD:55 PUSHI:32 MUL ADD OUT RET
z_o:
  PUSHI:79 LOAD:55 PUSHI:32 MUL ADD OUT RET

zustand_aus:
  PUSHI:20 OUT
  PUSHI:0 STORE:56
za_brett:
  LOAD:56 PUSHI:9 LT JZ:@za_rest
  LOAD:56 PUSHI:100 ADD LOADI OUT
  LOAD:56 PUSHI:1 ADD STORE:56
  JMP:@za_brett
za_rest:
  LOAD:20 OUT LOAD:21 OUT LOAD:22 OUT LOAD:23 OUT LOAD:24 OUT LOAD:25 OUT LOAD:26 OUT LOAD:27 OUT
  LOAD:28 OUT LOAD:29 OUT LOAD:30 OUT
  RET

linien_laden:
  PUSHI:0 PUSHI:200 STOREI PUSHI:1 PUSHI:201 STOREI PUSHI:2 PUSHI:202 STOREI
  PUSHI:3 PUSHI:203 STOREI PUSHI:4 PUSHI:204 STOREI PUSHI:5 PUSHI:205 STOREI
  PUSHI:6 PUSHI:206 STOREI PUSHI:7 PUSHI:207 STOREI PUSHI:8 PUSHI:208 STOREI
  PUSHI:0 PUSHI:209 STOREI PUSHI:3 PUSHI:210 STOREI PUSHI:6 PUSHI:211 STOREI
  PUSHI:1 PUSHI:212 STOREI PUSHI:4 PUSHI:213 STOREI PUSHI:7 PUSHI:214 STOREI
  PUSHI:2 PUSHI:215 STOREI PUSHI:5 PUSHI:216 STOREI PUSHI:8 PUSHI:217 STOREI
  PUSHI:0 PUSHI:218 STOREI PUSHI:4 PUSHI:219 STOREI PUSHI:8 PUSHI:220 STOREI
  PUSHI:2 PUSHI:221 STOREI PUSHI:4 PUSHI:222 STOREI PUSHI:6 PUSHI:223 STOREI
  RET
'''

LABYRINTH = '''
# Labyrinth: Tiefensuche mit Rücksprung. Eingaben: Startwert, Breite, Höhe (Zellen; 0 = 19 x 9)
# Speicher: 0 Zufall, 1 Breite, 2 Höhe, 3/4 Gitterbreite/-höhe; Gitter ab 1000 (1 Wand, 0 frei), Stapel ab 20000
  IN STORE:0 IN STORE:1 IN STORE:2
  LOAD:1 PUSHI:2 LT JZ:@b_ok
  PUSHI:19 STORE:1
b_ok:
  LOAD:2 PUSHI:2 LT JZ:@h_ok
  PUSHI:9 STORE:2
h_ok:
  LOAD:1 PUSHI:60 GT JZ:@b_klein
  PUSHI:60 STORE:1
b_klein:
  LOAD:2 PUSHI:40 GT JZ:@h_klein
  PUSHI:40 STORE:2
h_klein:
  LOAD:1 PUSHI:2 MUL PUSHI:1 ADD STORE:3
  LOAD:2 PUSHI:2 MUL PUSHI:1 ADD STORE:4
  PUSHI:0 STORE:10
fuellen:
  LOAD:10 LOAD:3 LOAD:4 MUL LT JZ:@gefuellt
  PUSHI:1 LOAD:10 PUSHN:1000 ADD STOREI
  LOAD:10 PUSHI:1 ADD STORE:10
  JMP:@fuellen
gefuellt:
  PUSHI:0 LOAD:3 PUSHI:1 ADD PUSHN:1000 ADD STOREI
  PUSHI:0 PUSHN:20000 STOREI PUSHI:1 STORE:11
schleife:
  LOAD:11 JZ:@fertig
  LOAD:11 PUSHI:1 SUB PUSHN:20000 ADD LOADI STORE:12
  LOAD:12 LOAD:1 MOD STORE:13 LOAD:12 LOAD:1 DIV STORE:14
  PUSHI:0 STORE:15
  LOAD:14 PUSHI:0 GT JZ:@n_rechts
  LOAD:13 LOAD:14 PUSHI:1 SUB CALL:@zu LOAD:16 JZ:@n_rechts
  PUSHI:1 LOAD:15 PUSHI:60 ADD STOREI LOAD:15 PUSHI:1 ADD STORE:15
n_rechts:
  LOAD:13 LOAD:1 PUSHI:1 SUB LT JZ:@n_runter
  LOAD:13 PUSHI:1 ADD LOAD:14 CALL:@zu LOAD:16 JZ:@n_runter
  PUSHI:2 LOAD:15 PUSHI:60 ADD STOREI LOAD:15 PUSHI:1 ADD STORE:15
n_runter:
  LOAD:14 LOAD:2 PUSHI:1 SUB LT JZ:@n_links
  LOAD:13 LOAD:14 PUSHI:1 ADD CALL:@zu LOAD:16 JZ:@n_links
  PUSHI:3 LOAD:15 PUSHI:60 ADD STOREI LOAD:15 PUSHI:1 ADD STORE:15
n_links:
  LOAD:13 PUSHI:0 GT JZ:@gezaehlt
  LOAD:13 PUSHI:1 SUB LOAD:14 CALL:@zu LOAD:16 JZ:@gezaehlt
  PUSHI:4 LOAD:15 PUSHI:60 ADD STOREI LOAD:15 PUSHI:1 ADD STORE:15
gezaehlt:
  LOAD:15 JNZ:@graben
  LOAD:11 PUSHI:1 SUB STORE:11
  JMP:@schleife
graben:
  CALL:@zufall
  LOAD:17 LOAD:15 MOD PUSHI:60 ADD LOADI STORE:18
  PUSHI:0 STORE:19 PUSHI:0 STORE:20
  LOAD:18 PUSHI:1 EQ JZ:@d2
  PUSHN:-1 STORE:20
d2:
  LOAD:18 PUSHI:2 EQ JZ:@d3
  PUSHI:1 STORE:19
d3:
  LOAD:18 PUSHI:3 EQ JZ:@d4
  PUSHI:1 STORE:20
d4:
  LOAD:18 PUSHI:4 EQ JZ:@d5
  PUSHN:-1 STORE:19
d5:
  PUSHI:0
  LOAD:14 PUSHI:2 MUL PUSHI:1 ADD LOAD:20 ADD LOAD:3 MUL
  LOAD:13 PUSHI:2 MUL PUSHI:1 ADD LOAD:19 ADD ADD PUSHN:1000 ADD STOREI
  LOAD:13 LOAD:19 ADD STORE:21 LOAD:14 LOAD:20 ADD STORE:22
  PUSHI:0
  LOAD:22 PUSHI:2 MUL PUSHI:1 ADD LOAD:3 MUL
  LOAD:21 PUSHI:2 MUL PUSHI:1 ADD ADD PUSHN:1000 ADD STOREI
  LOAD:22 LOAD:1 MUL LOAD:21 ADD LOAD:11 PUSHN:20000 ADD STOREI
  LOAD:11 PUSHI:1 ADD STORE:11
  JMP:@schleife
fertig:
  PUSHI:2 LOAD:3 PUSHI:1 ADD PUSHN:1000 ADD STOREI
  PUSHI:3 LOAD:4 PUSHI:2 SUB LOAD:3 MUL LOAD:3 PUSHI:2 SUB ADD PUSHN:1000 ADD STOREI
  PUSHI:0 STORE:23
zeile:
  LOAD:23 LOAD:4 LT JZ:@ende
  PUSHI:0 STORE:24
spalte:
  LOAD:24 LOAD:3 LT JZ:@zeile_ende
  LOAD:23 LOAD:3 MUL LOAD:24 ADD PUSHN:1000 ADD LOADI STORE:25
  LOAD:25 PUSHI:1 EQ JZ:@nicht_wand
  PUSHN:9608 DUP OUT OUT
  JMP:@zelle_fertig
nicht_wand:
  LOAD:25 PUSHI:2 EQ JZ:@nicht_start
  PUSHI:83 OUT PUSHI:32 OUT
  JMP:@zelle_fertig
nicht_start:
  LOAD:25 PUSHI:3 EQ JZ:@frei
  PUSHI:32 OUT PUSHI:90 OUT
  JMP:@zelle_fertig
frei:
  PUSHI:32 DUP OUT OUT
zelle_fertig:
  LOAD:24 PUSHI:1 ADD STORE:24
  JMP:@spalte
zeile_ende:
  NL
  LOAD:23 PUSHI:1 ADD STORE:23
  JMP:@zeile
ende:
  HALT
zu:
  # Zelle (x, y) vom Stapel -> 16 = 1, wenn sie noch zu ist
  PUSHI:2 MUL PUSHI:1 ADD LOAD:3 MUL
  SWAP PUSHI:2 MUL PUSHI:1 ADD ADD PUSHN:1000 ADD LOADI STORE:16
  RET
zufall:
  LOAD:0 PUSHN:1103515245 MUL PUSHN:12345 ADD PUSHN:2147483648 MOD DUP STORE:0
  PUSHI:16 SHR STORE:17
  RET
'''

ZAHLENRATEN_QUELLE = '''
# Zahlenraten 1..100 nach dem Konsolenprotokoll; Zustand: Geheimzahl, Versuche, gefunden
  IN STORE:0 IN STORE:1 IN STORE:2 IN STORE:3
  LOAD:3 JZ:@neu
  IN STORE:10 IN STORE:11 IN STORE:12
  LOAD:0 PUSHI:100 GT JNZ:@ende
  LOAD:12 JZ:@raten
  LOAD:0 JNZ:@nachfrage
neu:
  LOAD:2 PUSHI:100 MOD PUSHI:1 ADD STORE:10 PUSHI:0 STORE:11 PUSHI:0 STORE:12
TEXT Ich denke mir eine Zahl von 1 bis 100. Rate! (über 100 beendet)
  NL
  JMP:@frage
nachfrage:
TEXT 0 = neue Runde, über 100 = beenden.
  NL
  JMP:@frage
raten:
  LOAD:11 PUSHI:1 ADD STORE:11
  LOAD:0 LOAD:10 LT JZ:@nicht_klein
TEXT Zu klein.
  NL
  JMP:@frage
nicht_klein:
  LOAD:0 LOAD:10 GT JZ:@getroffen
TEXT Zu groß.
  NL
  JMP:@frage
getroffen:
  PUSHI:1 STORE:12
TEXT Richtig nach
  PUSHI:32 OUT LOAD:11 CALL:@zahl
TEXT  Versuchen! 0 = neue Runde, über 100 = beenden.
  NL
frage:
TEXT >
  PUSHI:32 OUT
  PUSHN:-1 OUT PUSHI:0 OUT PUSHI:3 OUT LOAD:10 OUT LOAD:11 OUT LOAD:12 OUT
  HALT
ende:
TEXT Tschüss!
  NL
  PUSHN:-1 OUT PUSHI:1 OUT PUSHI:3 OUT LOAD:10 OUT LOAD:11 OUT LOAD:12 OUT
  HALT
'''

MANDELBROT = '''
# Mandelbrot-Menge als Text, Festkomma mit 4096 = 1,0; 56 x 22 Zeichen, höchstens 18 Iterationen
  PUSHI:32 PUSHN:300 STOREI PUSHI:46 PUSHN:301 STOREI PUSHI:58 PUSHN:302 STOREI
  PUSHI:45 PUSHN:303 STOREI PUSHI:61 PUSHN:304 STOREI PUSHI:43 PUSHN:305 STOREI
  PUSHI:42 PUSHN:306 STOREI PUSHI:35 PUSHN:307 STOREI PUSHI:37 PUSHN:308 STOREI PUSHI:64 PUSHN:309 STOREI
  PUSHI:0 STORE:1
zeile:
  LOAD:1 PUSHI:22 LT JZ:@ende
  PUSHI:0 STORE:0
spalte:
  LOAD:0 PUSHI:56 LT JZ:@zeile_ende
  LOAD:0 PUSHI:234 MUL PUSHN:-9011 ADD STORE:2
  LOAD:1 PUSHN:447 MUL PUSHN:-4915 ADD STORE:3
  PUSHI:0 STORE:4 PUSHI:0 STORE:5 PUSHI:0 STORE:6
iteration:
  LOAD:6 PUSHI:18 LT JZ:@zeichen
  LOAD:4 LOAD:4 MUL PUSHN:4096 DIV STORE:7
  LOAD:5 LOAD:5 MUL PUSHN:4096 DIV STORE:8
  LOAD:7 LOAD:8 ADD PUSHN:16384 GT JNZ:@zeichen
  PUSHI:2 LOAD:4 MUL LOAD:5 MUL PUSHN:4096 DIV LOAD:3 ADD STORE:5
  LOAD:7 LOAD:8 SUB LOAD:2 ADD STORE:4
  LOAD:6 PUSHI:1 ADD STORE:6
  JMP:@iteration
zeichen:
  LOAD:6 PUSHI:9 MUL PUSHI:18 DIV PUSHN:300 ADD LOADI OUT
  LOAD:0 PUSHI:1 ADD STORE:0
  JMP:@spalte
zeile_ende:
  NL
  LOAD:1 PUSHI:1 ADD STORE:1
  JMP:@zeile
ende:
  HALT
'''

COLLATZ = '''
# Collatz-Folge ab n bis 1 -- halbieren, wenn gerade, sonst 3n + 1
  IN STORE:0
  LOAD:0 PUSHI:1 LT JZ:@schleife
  PUSHI:27 STORE:0
schleife:
  LOAD:0 OUT
  LOAD:0 PUSHI:1 EQ JNZ:@ende
  LOAD:0 PUSHI:2 MOD JZ:@gerade
  LOAD:0 PUSHI:3 MUL PUSHI:1 ADD STORE:0
  JMP:@schleife
gerade:
  LOAD:0 PUSHI:2 DIV STORE:0
  JMP:@schleife
ende:
  HALT
'''

# Unterprogramm: Zahl oben auf dem Stapel als Dezimalziffern ausgeben (rekursiv)
_ZAHL = """
zahl:
  DUP PUSHI:0 LT JZ:@zahl_positiv
  PUSHI:45 OUT NEG                # Minuszeichen
zahl_positiv:
  DUP PUSHI:10 LT JNZ:@zahl_einstellig
  DUP PUSHI:10 DIV CALL:@zahl     # erst die höheren Stellen
  PUSHI:10 MOD PUSHI:48 ADD OUT RET
zahl_einstellig:
  PUSHI:48 ADD OUT RET
"""

FAKULTAET = """
# n! -- eine Eingabe n, eine Ausgabe
IN STORE:0 PUSHI:1 STORE:1
schleife:
  LOAD:0 PUSHI:1 GT JZ:@fertig
  LOAD:1 LOAD:0 MUL STORE:1
  LOAD:0 PUSHI:1 SUB STORE:0
  JMP:@schleife
fertig:
  LOAD:1 OUT HALT
"""

PRIMZAHLEN = """
# Sieb des Eratosthenes bis n -- gibt jede Primzahl aus; gestrichen wird ab Zelle 1000
IN STORE:0 PUSHI:2 STORE:1
aussen:
  LOAD:1 LOAD:0 LE JZ:@ende
  LOAD:1 PUSHN:1000 ADD LOADI JNZ:@weiter
  LOAD:1 OUT
  LOAD:1 LOAD:1 MUL STORE:2
innen:
  LOAD:2 LOAD:0 LE JZ:@weiter
  PUSHI:1 LOAD:2 PUSHN:1000 ADD STOREI
  LOAD:2 LOAD:1 ADD STORE:2
  JMP:@innen
weiter:
  LOAD:1 PUSHI:1 ADD STORE:1
  JMP:@aussen
ende:
  HALT
"""

FIZZBUZZ = """
# FizzBuzz bis n als Text: jede Ausgabe ist ein Zeichen
IN STORE:0 PUSHI:1 STORE:1
schleife:
  LOAD:1 LOAD:0 LE JZ:@ende
  LOAD:1 PUSHI:15 MOD JNZ:@nicht15
TEXT FizzBuzz
  JMP:@zeile
nicht15:
  LOAD:1 PUSHI:3 MOD JNZ:@nicht3
TEXT Fizz
  JMP:@zeile
nicht3:
  LOAD:1 PUSHI:5 MOD JNZ:@als_zahl
TEXT Buzz
  JMP:@zeile
als_zahl:
  LOAD:1 CALL:@zahl
zeile:
  PUSHI:10 OUT
  LOAD:1 PUSHI:1 ADD STORE:1
  JMP:@schleife
ende:
  HALT
""" + _ZAHL

WEBSEITE = """
# Eine kleine Website: das Programm gibt die Seite Zeichen für Zeichen aus
TEXT <!doctype html><html lang="de"><meta charset="utf-8"><title>Von KAIZEN gebaut</title>
TEXT <style>body{font-family:system-ui,sans-serif;background:#0b1020;color:#e8f0ff;margin:2rem;line-height:1.5}
TEXT h1{color:#ff4fb8;margin-top:0}h2{color:#3fd4ff;font-size:1.1rem}table{border-collapse:collapse}
TEXT td,th{border:1px solid #2a3a5a;padding:.2rem .55rem;text-align:right}th{color:#3fd4ff}
TEXT .p{color:#50e6a0;word-spacing:.4rem}footer{margin-top:2rem;opacity:.6;font-size:.85rem}</style>
TEXT <h1>Diese Seite hat ein KAIZEN-Programm gebaut</h1>
TEXT <p>Jedes Zeichen hier ist eine Ausgabe eines .kiz-Programms – auch die Zahlen sind in KAIZEN gerechnet.</p>
TEXT <h2>Einmaleins</h2><table><tr><th>×</th>
  PUSHI:1 STORE:1
kopf:
  LOAD:1 PUSHI:10 LE JZ:@kopf_ende
TEXT <th>
  LOAD:1 CALL:@zahl
TEXT </th>
  LOAD:1 PUSHI:1 ADD STORE:1
  JMP:@kopf
kopf_ende:
TEXT </tr>
  PUSHI:1 STORE:1
zeile:
  LOAD:1 PUSHI:10 LE JZ:@tabelle_ende
TEXT <tr><th>
  LOAD:1 CALL:@zahl
TEXT </th>
  PUSHI:1 STORE:2
spalte:
  LOAD:2 PUSHI:10 LE JZ:@zeile_ende
TEXT <td>
  LOAD:1 LOAD:2 MUL CALL:@zahl
TEXT </td>
  LOAD:2 PUSHI:1 ADD STORE:2
  JMP:@spalte
zeile_ende:
TEXT </tr>
  LOAD:1 PUSHI:1 ADD STORE:1
  JMP:@zeile
tabelle_ende:
TEXT </table><h2>Primzahlen bis 100</h2><p class="p">
  PUSHI:2 STORE:1
p_aussen:
  LOAD:1 PUSHI:100 LE JZ:@p_ende
  LOAD:1 PUSHN:1000 ADD LOADI JNZ:@p_weiter
  LOAD:1 CALL:@zahl PUSHI:32 OUT
  LOAD:1 LOAD:1 MUL STORE:2
p_innen:
  LOAD:2 PUSHI:100 LE JZ:@p_weiter
  PUSHI:1 LOAD:2 PUSHN:1000 ADD STOREI
  LOAD:2 LOAD:1 ADD STORE:2
  JMP:@p_innen
p_weiter:
  LOAD:1 PUSHI:1 ADD STORE:1
  JMP:@p_aussen
p_ende:
TEXT </p><footer>Erzeugt in der KIZ-Werkstatt von ZENITH.</footer></html>
  HALT
""" + _ZAHL

# Snake: 16 x 16, Zustand = Richtung, Länge, Futter, Punkte, Status, Körper[Länge]
# Speicher: 0 taste, 1 takt, 2 zufall, 3 n, 10 richtung, 11 länge, 12 futter, 13 punkte, 14 status,
#           20/21 Zähler, 22 x, 23 y, 24 neuer Kopf, 25 gefressen, 26 Suchstelle, 27 Versuche;
#           Körper ab 1000 (Kopf zuerst), Raster ab 2000
SNAKE = """
IN STORE:0 IN STORE:1 IN STORE:2 IN STORE:3
  LOAD:3 JZ:@neu
  IN STORE:10 IN STORE:11 IN STORE:12 IN STORE:13 IN STORE:14
  PUSHI:0 STORE:20
lesen:
  LOAD:20 LOAD:11 LT JZ:@gelesen
  IN LOAD:20 PUSHN:1000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@lesen
gelesen:
  LOAD:14 JZ:@lebt
  LOAD:0 PUSHI:5 EQ JNZ:@neu        # vorbei: Leertaste startet neu
  JMP:@zeichnen
neu:
  PUSHI:2 STORE:10 PUSHI:3 STORE:11 PUSHI:0 STORE:13 PUSHI:0 STORE:14
  PUSHI:136 PUSHN:1000 STOREI
  PUSHI:135 PUSHN:1001 STOREI
  PUSHI:134 PUSHN:1002 STOREI
  CALL:@futter
  JMP:@zeichnen
lebt:
  # neue Richtung: Taste 1..4, aber nicht umkehren
  LOAD:0 PUSHI:1 GE LOAD:0 PUSHI:4 LE AND JZ:@bewegen
  LOAD:10 PUSHI:1 ADD PUSHI:4 MOD PUSHI:1 ADD LOAD:0 EQ JNZ:@bewegen
  LOAD:0 STORE:10
bewegen:
  PUSHN:1000 LOADI DUP PUSHI:16 MOD STORE:22 PUSHI:16 DIV STORE:23
  LOAD:10 PUSHI:1 EQ JZ:@nicht_hoch
  LOAD:23 PUSHI:1 SUB STORE:23
nicht_hoch:
  LOAD:10 PUSHI:2 EQ JZ:@nicht_rechts
  LOAD:22 PUSHI:1 ADD STORE:22
nicht_rechts:
  LOAD:10 PUSHI:3 EQ JZ:@nicht_runter
  LOAD:23 PUSHI:1 ADD STORE:23
nicht_runter:
  LOAD:10 PUSHI:4 EQ JZ:@nicht_links
  LOAD:22 PUSHI:1 SUB STORE:22
nicht_links:
  # Wand?
  LOAD:22 PUSHI:0 LT LOAD:22 PUSHI:15 GT OR LOAD:23 PUSHI:0 LT OR LOAD:23 PUSHI:15 GT OR
  JNZ:@tot
  LOAD:23 PUSHI:16 MUL LOAD:22 ADD STORE:24
  # in sich selbst? (das Schwanzende rückt weiter und zählt nicht)
  PUSHI:0 STORE:20
selbst:
  LOAD:20 LOAD:11 PUSHI:1 SUB LT JZ:@frei
  LOAD:20 PUSHN:1000 ADD LOADI LOAD:24 EQ JNZ:@tot
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@selbst
frei:
  LOAD:24 LOAD:12 EQ STORE:25
  LOAD:11 PUSHI:1 SUB STORE:20
schieben:
  LOAD:20 PUSHI:0 LT JNZ:@geschoben
  LOAD:20 PUSHN:1000 ADD LOADI LOAD:20 PUSHN:1001 ADD STOREI
  LOAD:20 PUSHI:1 SUB STORE:20
  JMP:@schieben
geschoben:
  LOAD:24 PUSHN:1000 STOREI
  LOAD:25 JZ:@zeichnen
  LOAD:11 PUSHI:1 ADD STORE:11
  LOAD:13 PUSHI:1 ADD STORE:13
  CALL:@futter
  JMP:@zeichnen
tot:
  PUSHI:1 STORE:14
zeichnen:
  PUSHI:0 STORE:20
leeren:
  LOAD:20 PUSHN:256 LT JZ:@geleert
  PUSHI:0 LOAD:20 PUSHN:2000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@leeren
geleert:
  PUSHI:3 LOAD:12 PUSHN:2000 ADD STOREI
  PUSHI:0 STORE:20
koerper:
  LOAD:20 LOAD:11 LT JZ:@kopf
  PUSHI:2 LOAD:20 PUSHN:1000 ADD LOADI PUSHN:2000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@koerper
kopf:
  PUSHI:1 LOAD:14 PUSHI:3 MUL ADD PUSHN:1000 LOADI PUSHN:2000 ADD STOREI
  PUSHI:16 OUT PUSHI:16 OUT
  PUSHI:0 STORE:20
ausgeben:
  LOAD:20 PUSHN:256 LT JZ:@ausgegeben
  LOAD:20 PUSHN:2000 ADD LOADI OUT
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@ausgeben
ausgegeben:
  LOAD:13 OUT LOAD:14 OUT
  LOAD:11 PUSHI:5 ADD OUT
  LOAD:10 OUT LOAD:11 OUT LOAD:12 OUT LOAD:13 OUT LOAD:14 OUT
  PUSHI:0 STORE:20
zustand:
  LOAD:20 LOAD:11 LT JZ:@ende
  LOAD:20 PUSHN:1000 ADD LOADI OUT
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@zustand
ende:
  HALT
futter:
  # Zufallsstelle, dann weiter, solange die Schlange dort liegt
  LOAD:2 PUSHN:256 MOD STORE:26 PUSHI:0 STORE:27
f_suche:
  PUSHI:0 STORE:21
f_pruefen:
  LOAD:21 LOAD:11 LT JZ:@f_gefunden
  LOAD:21 PUSHN:1000 ADD LOADI LOAD:26 EQ JNZ:@f_belegt
  LOAD:21 PUSHI:1 ADD STORE:21
  JMP:@f_pruefen
f_belegt:
  LOAD:26 PUSHI:1 ADD PUSHN:256 MOD STORE:26
  LOAD:27 PUSHI:1 ADD DUP STORE:27 PUSHN:256 LT JNZ:@f_suche
f_gefunden:
  LOAD:26 STORE:12
  RET
"""

# Fänger: 12 x 16, ein Block fällt, die Schale (3 breit) fängt ihn -- Zustand: Schale, Block x/y, Punkte, Status
FAENGER = """
IN STORE:0 IN STORE:1 IN STORE:2 IN STORE:3
  LOAD:3 JZ:@neu
  IN STORE:10 IN STORE:11 IN STORE:12 IN STORE:13 IN STORE:14
  LOAD:14 JZ:@lebt
  LOAD:0 PUSHI:5 EQ JNZ:@neu
  JMP:@zeichnen
neu:
  PUSHI:4 STORE:10 LOAD:2 PUSHI:12 MOD STORE:11 PUSHI:0 STORE:12 PUSHI:0 STORE:13 PUSHI:0 STORE:14
  JMP:@zeichnen
lebt:
  LOAD:0 PUSHI:4 EQ LOAD:10 PUSHI:0 GT AND JZ:@nicht_links
  LOAD:10 PUSHI:1 SUB STORE:10
nicht_links:
  LOAD:0 PUSHI:2 EQ LOAD:10 PUSHI:9 LT AND JZ:@nicht_rechts
  LOAD:10 PUSHI:1 ADD STORE:10
nicht_rechts:
  LOAD:12 PUSHI:1 ADD STORE:12
  LOAD:12 PUSHI:15 LT JNZ:@zeichnen
  # unten angekommen: in der Schale?
  LOAD:11 LOAD:10 GE LOAD:11 LOAD:10 PUSHI:2 ADD LE AND JZ:@verfehlt
  LOAD:13 PUSHI:1 ADD STORE:13
  PUSHI:0 STORE:12 LOAD:2 PUSHI:12 MOD STORE:11
  JMP:@zeichnen
verfehlt:
  PUSHI:1 STORE:14
zeichnen:
  PUSHI:12 OUT PUSHI:16 OUT
  PUSHI:0 STORE:20
zelle:
  LOAD:20 PUSHI:192 LT JZ:@fertig
  LOAD:20 PUSHI:12 MOD STORE:21 LOAD:20 PUSHI:12 DIV STORE:22
  # Block?
  LOAD:21 LOAD:11 EQ LOAD:22 LOAD:12 EQ AND JZ:@kein_block
  PUSHI:4 LOAD:14 SUB OUT
  JMP:@naechste
kein_block:
  # Schale in der untersten Zeile?
  LOAD:22 PUSHI:15 EQ LOAD:21 LOAD:10 GE AND LOAD:21 LOAD:10 PUSHI:2 ADD LE AND JZ:@leer
  PUSHI:5 OUT
  JMP:@naechste
leer:
  PUSHI:0 OUT
naechste:
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@zelle
fertig:
  LOAD:13 OUT LOAD:14 OUT PUSHI:5 OUT
  LOAD:10 OUT LOAD:11 OUT LOAD:12 OUT LOAD:13 OUT LOAD:14 OUT
  HALT
"""

# Conways Spiel des Lebens: 16 x 16, Ränder verbunden; Zustand = Generation, Zellen[256]
LEBEN = """
IN STORE:0 IN STORE:1 IN STORE:2 IN STORE:3
  LOAD:3 JZ:@neu
  IN STORE:10
  PUSHI:0 STORE:20
lesen:
  LOAD:20 PUSHN:256 LT JZ:@gelesen
  IN LOAD:20 PUSHN:1000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@lesen
gelesen:
  LOAD:0 PUSHI:5 EQ JNZ:@neu
  JMP:@rechnen
neu:
  # zufällige Belegung aus einem linearen Kongruenzgenerator, etwa ein Drittel lebt
  PUSHI:0 STORE:10 LOAD:2 STORE:24 PUSHI:0 STORE:20
fuellen:
  LOAD:20 PUSHN:256 LT JZ:@ausgabe
  LOAD:24 PUSHN:1103515245 MUL PUSHN:12345 ADD PUSHN:2147483648 MOD STORE:24
  LOAD:24 PUSHI:16 SHR PUSHI:3 MOD PUSHI:0 EQ
  LOAD:20 PUSHN:1000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@fuellen
rechnen:
  PUSHI:0 STORE:20
zelle:
  LOAD:20 PUSHN:256 LT JZ:@kopieren
  LOAD:20 PUSHI:16 MOD STORE:21 LOAD:20 PUSHI:16 DIV STORE:22 PUSHI:0 STORE:23
  PUSHN:-1 STORE:30 PUSHN:-1 STORE:31 CALL:@nachbar
  PUSHI:0 STORE:30 PUSHN:-1 STORE:31 CALL:@nachbar
  PUSHI:1 STORE:30 PUSHN:-1 STORE:31 CALL:@nachbar
  PUSHN:-1 STORE:30 PUSHI:0 STORE:31 CALL:@nachbar
  PUSHI:1 STORE:30 PUSHI:0 STORE:31 CALL:@nachbar
  PUSHN:-1 STORE:30 PUSHI:1 STORE:31 CALL:@nachbar
  PUSHI:0 STORE:30 PUSHI:1 STORE:31 CALL:@nachbar
  PUSHI:1 STORE:30 PUSHI:1 STORE:31 CALL:@nachbar
  # lebt weiter bei 2 oder 3 Nachbarn, entsteht bei genau 3
  LOAD:23 PUSHI:3 EQ
  LOAD:20 PUSHN:1000 ADD LOADI LOAD:23 PUSHI:2 EQ AND
  OR LOAD:20 PUSHN:2000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@zelle
kopieren:
  PUSHI:0 STORE:20
kopie:
  LOAD:20 PUSHN:256 LT JZ:@kopiert
  LOAD:20 PUSHN:2000 ADD LOADI LOAD:20 PUSHN:1000 ADD STOREI
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@kopie
kopiert:
  LOAD:10 PUSHI:1 ADD STORE:10
ausgabe:
  PUSHI:16 OUT PUSHI:16 OUT
  PUSHI:0 STORE:20
aus:
  LOAD:20 PUSHN:256 LT JZ:@aus_ende
  LOAD:20 PUSHN:1000 ADD LOADI PUSHI:5 MUL OUT
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@aus
aus_ende:
  LOAD:10 OUT PUSHI:0 OUT PUSHN:257 OUT LOAD:10 OUT
  PUSHI:0 STORE:20
zustand:
  LOAD:20 PUSHN:256 LT JZ:@ende
  LOAD:20 PUSHN:1000 ADD LOADI OUT
  LOAD:20 PUSHI:1 ADD STORE:20
  JMP:@zustand
ende:
  HALT
nachbar:
  LOAD:21 LOAD:30 ADD PUSHI:16 ADD PUSHI:16 MOD
  LOAD:22 LOAD:31 ADD PUSHI:16 ADD PUSHI:16 MOD
  PUSHI:16 MUL ADD PUSHN:1000 ADD LOADI
  LOAD:23 ADD STORE:23
  RET
"""

# ADR-0425 (Owner 2026-09-25: 'im VCA ein kiz das in natives exe tictactoeinfinite')
TICTACTOE = TTT_QUELLE + _ZAHL
ZAHLENRATEN = ZAHLENRATEN_QUELLE + _ZAHL

BEISPIELE: dict[str, Beispiel] = {b.name: b for b in (
    Beispiel("fakultaet", "Fakultät", "vm", "n! für eine Eingabe n -- Schleife, Multiplikation", FAKULTAET, (20,)),
    Beispiel("primzahlen", "Primzahlen", "vm", "Sieb des Eratosthenes bis n -- indirekter Speicher", PRIMZAHLEN,
             (100,)),
    Beispiel("fizzbuzz", "FizzBuzz", "text", "Text als Ausgabe, Zahlen per rekursivem Unterprogramm", FIZZBUZZ,
             (30,)),
    Beispiel("webseite", "Kleine Website", "webseite",
             "das Programm schreibt die Seite selbst: Einmaleins und Primzahlen, in KAIZEN gerechnet", WEBSEITE),
    Beispiel("snake", "Snake", "spiel", "Pfeiltasten oder WASD, Leertaste startet neu -- 16 x 16", SNAKE),
    Beispiel("faenger", "Fänger", "spiel", "Block fällt, die Schale fängt ihn -- links/rechts, Leertaste neu",
             FAENGER, takt_ms=110),
    Beispiel("leben", "Spiel des Lebens", "spiel", "Conways Zellautomat, Ränder verbunden -- Leertaste würfelt neu",
             LEBEN, takt_ms=300),
    Beispiel("tictactoe", "Tic-Tac-Toe Infinite", "konsole",
             "du gegen ZENITH, je höchstens drei Zeichen -- im Browser oder als native EXE (exe tictactoe)", TICTACTOE),
    # Owner 2026-09-25: 'dann noch paar simple beispiele ein python labyrinth, ...'
    Beispiel("labyrinth", "Labyrinth", "python", "Tiefensuche mit Rücksprung; Startwert, Breite, Höhe als Eingaben "
             "-- als Python-Skript: python labyrinth.py 42 25 12", LABYRINTH, (2026, 19, 9)),
    Beispiel("zahlenraten", "Zahlenraten", "konsole", "eine Zahl von 1 bis 100 raten -- im Browser oder als EXE",
             ZAHLENRATEN),
    Beispiel("mandelbrot", "Mandelbrot", "text", "die Mandelbrot-Menge als Text, Festkomma-Rechnung", MANDELBROT),
    Beispiel("collatz", "Collatz", "vm", "die Collatz-Folge von n bis 1", COLLATZ, (27,)),

    # ADR-0443 (Paket VB): in strukturiertem KAIZEN geschrieben -- Owner 2026-09-26: 'interessante, sinnvolle,
    # lustige und beeindruckende' Beispiele, 'Tower defense', 'Arkanoid ... im neuen Format', 'Eingabeformular das
    # multitarget fähig ist', 'paar einfache Beispiele'
    Beispiel("ttt_extended", "Tic-Tac-Toe Extended", "konsole",
             "5 x 5, vier in einer Reihe -- ZENITH bewertet alle 28 Viererreihen; Browser oder native EXE",
             _S.TTT_EXTENDED, sprache="struktur"),
    Beispiel("kern_breakout", "Kern-Breakout", "leinwand",
             "Arkanoid im neuen Format: Steinringe um ZENITHs Kern, der Schläger kreist, der Kern zieht den Ball an",
             _S.KERN_BREAKOUT, takt_ms=33, sprache="struktur"),
    Beispiel("tower_defense", "Tower Defense", "leinwand",
             "Wellen auf dem Pfad, Türme bauen, verbessern, verkaufen -- Klick, Rechtsklick, Leertaste",
             _S.TOWER_DEFENSE, takt_ms=40, sprache="struktur"),
    Beispiel("formular", "Eingabeformular", "dialog",
             "Name, E-Mail, PLZ, Datum, IBAN mit Prüfziffer -- dasselbe Programm im Browser, als EXE und als Python",
             _S.FORMULAR, sprache="struktur"),
    Beispiel("ostern", "Ostern und Feiertage", "text",
             "Gaußsche Osterformel: Karfreitag, Ostern, Himmelfahrt, Pfingsten für eine Jahresspanne",
             _S.OSTERN, (2026, 2035), sprache="struktur"),
    Beispiel("hanoi", "Türme von Hanoi", "text", "Rekursion: jeder Zug für n Scheiben (1 bis 10)",
             _S.HANOI, (4,), sprache="struktur"),
)}


def beispiel(name: str) -> Beispiel:
    if name not in BEISPIELE:
        raise ValueError(f"kein Beispiel {name!r}; da sind: {', '.join(BEISPIELE)}")
    return BEISPIELE[name]


__all__ = ["BEISPIELE", "Beispiel", "beispiel", "pushn", "uebersetzen"]
