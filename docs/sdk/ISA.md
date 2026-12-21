# KAIZEN – Befehlssatz für Modelle

<!-- erzeugt von module/kaizen/tools/sdk_bauen.py --doku-schreiben; nicht von Hand ändern -->

Art: erzeugt. Quelle sind die Tabellen der ISA (`isa_v5.py`, `isa_v6.py`), die Stapelwirkung aus dem Prüfer und die
Grenzen der VM; die Beispiele sind beim Erzeugen gepackt und auf der VM ausgeführt. Derselbe Text kommt aus
`kaizen isa --compact` und aus dem Werkzeug `isa_beschreiben` (Form `kompakt`); als Daten: Form `json`.

Fingerabdruck der Tabelle (SHA-256): `3040cc211a529d704606f1b7e46e0cea1ce7d3c881e658427726f0ea7853e7fd`

```text
KAIZEN -- Maschinensprache als Bitcode (Vertrag kaizen.ki/1, ISA v5 mit Escape-Erweiterung v6)

MODELL: Stapelmaschine. Werte sind ganze Zahlen; gerechnet wird mit 64 Bit im Zweierkomplement mit Umlauf (Division zur Null gerundet, Division durch null ist ein Laufzeitfehler). Gleitkomma liegt als IEEE-754-Bitmuster in einer Zelle (ITOF/FTOI, F…-Befehle). Eingaben nur über IN (nächster Wert der Eingabeliste; ohne weiteren Wert Laufzeitfehler), Ausgaben nur über OUT (hängt an die Ausgabeliste an). Keine Datei-, Netz- oder Systembefehle. Jedes Programm braucht HALT. Datenparallel: TID ist die Thread-Nummer (VM: 0), INCNT die Zahl der Eingaben, INAT liest das gemeinsame Feld an einer Stelle (VM: die Eingabeliste; im CUDA-Ziel das ganze Eingabefeld aller Threads, Zeile t beginnt bei TID*INCNT). HOSTCALL ruft eine Fremdfunktion des Wirts (Katalog kaizen.fremd/1): Stapel a1..an kennung -> ergebnis, die Kennung als PUSHI unmittelbar davor (1 sin, 2 cos, 3 tan, 4 log, 5 exp, 6 atan2, 7 pow, 8 asin, 9 acos, 10 sinh, 11 cosh, 12 tanh, 13 log2, 14 log10, 15 fmod; Gleitkomma als Bitmuster; NaN aus Nicht-NaN oder unendlich aus Endlichem ist ein Laufzeitfehler). Diese fünfzehn sind reine Funktionen. Die Fähigkeit datei gibt es nur, wo der Aufrufer sie zulässt und der Wirt eine Dateiwurzel setzt: 16 datei.groesse (pfad_adresse pfad_laenge -> Größe), 17 datei.lesen (pfad_adresse pfad_laenge puffer_adresse höchstens -> Anzahl), 18 datei.schreiben (pfad_adresse pfad_laenge puffer_adresse anzahl -> 0); Pfad und Daten sind Bytes im Speicher (LOADB/STOREB), der Pfad ist relativ aus [A-Za-z0-9._-] und /, jeder Dateifehler ergibt -1. Ebenso nur auf Zulassung die Fähigkeiten zeit (19 zeit.unix_ms, 20 zeit.monoton_us, ohne Argumente) und zufall (21 zufall.wort: 64 zufällige Bit).
AUSNAHMEN: TRY:ziel merkt Stapel- und Aufruftiefe; tritt danach ein fangbarer Fehler ein oder kommt THROW (nimmt den Code vom Stapel), geht es bei ziel weiter, der Stapel auf der gemerkten Tiefe und darüber der Code: -1 Division durch null, -2 Adresse oder Stelle außerhalb, -3 ungültiger Wert oder keine Eingabe mehr, sonst der Code des THROW. ENDTRY hebt den innersten Handler auf (am Ende des geschützten Teils, vor dem Sprung über den Handler). Nie fangbar: leerer oder voller Stapel, RET ohne CALL, Aufruftiefe, Schrittgrenze.
FELDER: VF-Befehle rechnen über n aufeinanderfolgende Zellen mit double-Bitmustern: VFADD und VFMUL (ziel a b n), VFSCALE (ziel a faktor n), VFSUM (a n), VFDOT (a b n), VFMATMUL (ziel a b m k n: ziel m*n = a m*k mal b k*n, zeilenweise); ein Schritt je 16 Rechnungen zählt zusätzlich.
SPEICHER: Zellen 0..65535; LOAD/STORE mit fester Adresse 0..255, LOADI/STOREI mit Adresse vom Stapel (STOREI nimmt zuerst die Adresse, dann den Wert); Heap (ALLOC/FREE) in 16384..32767; Aufruftiefe höchstens 4096; höchstens 65535 Instruktionen.
SCHREIBWEISE: NAME oder NAME:operand[:operand], Operanden dezimal und nicht negativ (negative Zahl: PUSHI:n, NEG; bis 65535: PUSHW:n; jede 64-Bit-Zahl: PUSHW:w3, APPW:w2, APPW:w1, APPW:w0, höchstwertiges Wort zuerst). Sprungziele sind Instruktionsnummern ab 0; beim Kompilieren setzt eine Zeile 'name:' eine Marke und '@name' benutzt sie, auch als PUSHW:@name für CALLI.
KODIERUNG: Datei .kiz = Kopf 7 Bytes (0x4B, Teil 0x49, Version 5, CRC32 des Nutzteils, 4 Bytes, höchstwertiges zuerst) + Bitstrom: 16 Bit Instruktionszahl, dann je Instruktion Präfixcode + Operandenfelder, höchstwertiges Bit zuerst, am Ende mit Nullbits auf ein Byte gefüllt. Erweiterte Befehle: Escape 1111111 + 8 Bit Nummer. Den Bitstrom baut `kiz_kompilieren`; von Hand packen ist nicht nötig.

GRUNDBEFEHLE  Name[:Operandenbits]  Code  Stapel(nimmt>gibt)  Bedeutung
  ADD          000      2>1  a + b
  PUSHI:8      001      0>1  Konstante n auf den Stapel
  LOAD:8       010      0>1  Speicher[n] auf den Stapel
  STORE:8      011      1>0  Top nach Speicher[n]
  SUB          10000    2>1  a - b
  JZ:16        10001    1>0  springe zu n, wenn Top == 0
  JMP:16       10010    0>0  springe zu Instruktion n
  CALL:16      10011    0>0  Unterprogramm bei n aufrufen
  RET          10100    0>0  Rücksprung
  EQ           10101    2>1  a == b -> 1/0
  LT           10110    2>1  a < b -> 1/0
  DUP          10111    1>2  Top verdoppeln
  POP          1100000  1>0  Top verwerfen
  SWAP         1100001  2>2  oberste zwei tauschen
  OVER         1100010  2>3  zweitoberstes kopieren
  ROT          1100011  3>3  a b c -> b c a
  MUL          1100100  2>1  a * b
  DIV          1100101  2>1  a / b (zur Null gerundet)
  MOD          1100110  2>1  a mod b
  NEG          1100111  1>1  Vorzeichen umkehren
  AND          1101000  2>1  bitweises UND
  OR           1101001  2>1  bitweises ODER
  XOR          1101010  2>1  bitweises XOR
  NOT          1101011  1>1  bitweises Komplement
  SHL          1101100  2>1  a << b
  SHR          1101101  2>1  a >> b
  NE           1101110  2>1  a != b -> 1/0
  LE           1101111  2>1  a <= b -> 1/0
  GT           1110000  2>1  a > b -> 1/0
  GE           1110001  2>1  a >= b -> 1/0
  JNZ:16       1110010  1>0  springe zu n, wenn Top != 0
  LOADI        1110011  1>1  Speicher[Adresse vom Stack] laden
  STOREI       1110100  2>0  Wert nach Speicher[Adresse vom Stack]
  NOP          1110101  0>0  nichts
  OUT          1110110  1>0  Top ausgeben
  IN           1110111  0>1  nächste Eingabe lesen
  HALT         1111000  0>0  Ende
  RALLOC:8:2   1111001  0>0  Register r mit Breitencode w belegen
  RFREE:8      1111010  0>0  Register r freigeben
  RLOAD:8:2    1111011  0>1  Register r in Sicht w auf den Stapel
  RSTORE:8:2   1111100  1>0  Top in Register r mit Sicht w

ERWEITERT (je 15 Bit, dazu Operandenbits)  Name[:Operandenbits]=Nummer(nimmt>gibt)
  Stapel und Aufrufe (erweitert): CALLI=0x00(1>0) PICK=0x01(1>1) DEPTH=0x02(0>1) NIP=0x03(2>1) TUCK=0x04(2>3) PUSHW:16=0x05(0>1) APPW:16=0x06(1>1)
  Ganzzahl (erweitert, 64 Bit): ABS=0x10(1>1) MIN=0x11(2>1) MAX=0x12(2>1) SAR=0x13(2>1) SHRU=0x14(2>1) ROL=0x15(2>1) ROR=0x16(2>1) DIVU=0x17(2>1) MODU=0x18(2>1) LTU=0x19(2>1) GTU=0x1A(2>1) CLZ=0x1B(1>1) POPCNT=0x1C(1>1) MULHU=0x1D(2>1) BSWAP=0x1E(1>1)
  Gleitkomma (double): ITOF=0x20(1>1) FTOI=0x21(1>1) FADD=0x22(2>1) FSUB=0x23(2>1) FMUL=0x24(2>1) FDIV=0x25(2>1) FNEG=0x26(1>1) FLT=0x27(2>1) FEQ=0x28(2>1) FSQRT=0x29(1>1) FFLOOR=0x2A(1>1) FABS=0x2B(1>1) FRINT=0x2C(1>1)
  Heap und Speicherblöcke: ALLOC=0x30(1>1) FREE=0x31(1>0) MEMCPY=0x32(3>0) MEMSET=0x33(3>0) MEMCMP=0x34(3>1)
  Byte-Zugriff: LOADB=0x40(1>1) STOREB=0x41(2>0)
  Feste Breiten (32/64 Bit): WRAP32=0x50(1>1) WRAP64=0x51(1>1) SEXT8=0x52(1>1) SEXT16=0x53(1>1) SEXT32=0x54(1>1) ZEXT32=0x55(1>1) SHRU32=0x56(2>1) ROL32=0x57(2>1) ROR32=0x58(2>1) DIVU32=0x59(2>1) MODU32=0x5A(2>1) LTU32=0x5B(2>1) GTU32=0x5C(2>1) CLZ32=0x5D(1>1) POPCNT32=0x5E(1>1)
  Gleitkomma einfacher Genauigkeit (f32): F32DEMOTE=0x60(1>1) F32PROMOTE=0x61(1>1)
  Datenparallel (Thread, Feld, Eingaben): TID=0x70(0>1) INAT=0x71(1>1) INCNT=0x72(0>1)
  Wirt (Fremdfunktionen, Katalog kaizen.fremd/1): HOSTCALL=0x80(1>0)
  Ausnahmen (Fehler fangen): TRY:16=0x90(0>0) ENDTRY=0x91(0>0) THROW=0x92(1>0)
  Felder aus double im Speicher: VFADD=0xA0(4>0) VFMUL=0xA1(4>0) VFSCALE=0xA2(4>0) VFSUM=0xA3(2>1) VFDOT=0xA4(3>1) VFMATMUL=0xA5(6>0)

BEISPIELE (gepackt und auf der VM ausgeführt)
  6 mal 7 ausgeben: PUSHI:6 PUSHI:7 MUL OUT HALT
    Eingaben [] -> Ausgabe [42] in 5 Schritten; Bitcode 4b4905fb3edb27000520c41f276f00
  zwei Eingaben addieren: IN IN ADD OUT HALT
    Eingaben [20, 22] -> Ausgabe [42] in 5 Schritten; Bitcode 4b4905b7759f850005efdc76f0
  von n herunter bis 1 zählen (Schleife mit Marke): IN schleife: DUP OUT PUSHI:1 SUB DUP JNZ:@schleife HALT
    Eingaben [3] -> Ausgabe [3, 2, 1] in 20 Schritten; Bitcode 4b4905caf448430008ef7ec40617e40003e0
  Unterprogramm: Quadrat der Eingabe: IN CALL:@quadrat OUT HALT quadrat: DUP MUL RET
    Eingaben [9] -> Ausgabe [81] in 7 Schritten; Bitcode 4b4905c9eed5c70007ef30004ede2f9280
  Speicherzelle als Variable: Summe 1..n: IN STORE:10 PUSHI:0 STORE:11 weiter: LOAD:10 JZ:@fertig LOAD:11 LOAD:10 ADD STORE:11 LOAD:10 PUSHI:1 SUB STORE:10 JMP:@weiter fertig: LOAD:11 OUT HALT
    Eingaben [10] -> Ausgabe [55] in 119 Schritten; Bitcode 4b49050a4adc6e0012eec288030b4151000f41682830b4144060c2a4000882fb78
  erweiterter Befehl (Escape): Maximum zweier Eingaben: IN IN MAX OUT HALT
    Eingaben [3, 8] -> Ausgabe [8] in 5 Schritten; Bitcode 4b4905824656440005efdff8976f00
  Summe aller Eingaben, gleich wie viele (INCNT = Zahl der Eingaben, INAT = Eingabe an einer Stelle): PUSHI:0 STORE:10 PUSHI:0 STORE:11 weiter: LOAD:11 INCNT LT JZ:@fertig LOAD:11 INAT LOAD:10 ADD STORE:10 LOAD:11 PUSHI:1 ADD STORE:11 JMP:@weiter fertig: LOAD:10 OUT HALT
    Eingaben [4, 8, 15, 16, 23, 42] -> Ausgabe [108] in 95 Schritten; Bitcode 4b4905b58685ee0015200c288030b417fdcad10012417fdc505061482c80861720004415dbc0
  Fehler fangen: Quotient, bei Division durch null 0 ausgeben: TRY:@fehler IN IN DIV ENDTRY JMP:@ende fehler: POP PUSHI:0 ende: OUT HALT
    Eingaben [7, 0] -> Ausgabe [0] in 8 Schritten; Bitcode 4b490505ce6b00000aff20000ddfbe5ff2320008c0403b78

ARBEITSWEG: kiz_kompilieren -> kiz_pruefen -> kiz_ausfuehren mit Testfällen (alle bestanden) -> kiz_ziel. Zwischen den Schritten ist bitcode_hex die einzige Programmform; lesbarer Quelltext entsteht erst in kiz_ziel.
```
