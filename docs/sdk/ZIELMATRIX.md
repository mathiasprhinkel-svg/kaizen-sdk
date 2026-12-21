# KAIZEN – Zielmatrix Befehl × Ziel

<!-- erzeugt von module/kaizen/tools/sdk_bauen.py --doku-schreiben; nicht von Hand ändern -->

Art: erzeugt. Für jeden Befehl wird der Übersetzer des Ziels mit einem kleinsten Programm wirklich aufgerufen
(`zielmatrix.matrix`); „ja“ heißt, er nimmt den Befehl an. Dass das Ergebnis dem der VM gleicht, belegt die
Rundreise je Ziel (alle Befehle, Randwerte, Fehlerfälle).

| Ziel | Sprache | Zahlen | benannte Abweichung von der VM | darstellbar |
|---|---|---|---|---|
| `python` | Python 3 | int (unbegrenzt) | keine | 113 von 113 |
| `c` | C99 | int64_t | Überlauf ab \|x\| >= 2^63; HOSTCALL: Mathebibliothek des Ziels, bis 1 ULP neben der VM (Katalog kaizen.fremd/1) | 113 von 113 |
| `javascript` | ECMAScript (ES2020+) | BigInt | HOSTCALL: Mathebibliothek des Ziels, bis 1 ULP neben der VM (Katalog kaizen.fremd/1) | 113 von 113 |
| `arduino` | Arduino C++ | int64_t | Überlauf ab \|x\| >= 2^63; `IN` liest von Serial und blockiert, bis eine Zahl anliegt; Speicher für Mikrocontroller: 4096 Zellen (mit Heap 32768), 256 Stapelwerte, Aufrufe und Ausgaben (wählbar) statt 65536 und 4096; HOSTCALL: libm des Boards, ohne Toleranzzusage (AVR: double hat 32 Bit) | 113 von 113 |
| `cuda` | CUDA C++ | int64_t | Überlauf ab \|x\| >= 2^63; ein Programm je Thread mit festem Zustand (64 Stapelwerte, 256 Zellen, 16 Ausgaben, 100000 Schritte); kein Heap, keine Register; HOSTCALL: Gerätefunktionen mit der Fehlerschranke des CUDA-Handbuchs (nicht gemessen) | 107 von 113; fehlt: RALLOC, RFREE, RLOAD, RSTORE, ALLOC, FREE |

| Befehl | python | c | javascript | arduino | cuda |
|---|---|---|---|---|---|
| `ADD` | ja | ja | ja | ja | ja |
| `PUSHI` | ja | ja | ja | ja | ja |
| `LOAD` | ja | ja | ja | ja | ja |
| `STORE` | ja | ja | ja | ja | ja |
| `SUB` | ja | ja | ja | ja | ja |
| `JZ` | ja | ja | ja | ja | ja |
| `JMP` | ja | ja | ja | ja | ja |
| `CALL` | ja | ja | ja | ja | ja |
| `RET` | ja | ja | ja | ja | ja |
| `EQ` | ja | ja | ja | ja | ja |
| `LT` | ja | ja | ja | ja | ja |
| `DUP` | ja | ja | ja | ja | ja |
| `POP` | ja | ja | ja | ja | ja |
| `SWAP` | ja | ja | ja | ja | ja |
| `OVER` | ja | ja | ja | ja | ja |
| `ROT` | ja | ja | ja | ja | ja |
| `MUL` | ja | ja | ja | ja | ja |
| `DIV` | ja | ja | ja | ja | ja |
| `MOD` | ja | ja | ja | ja | ja |
| `NEG` | ja | ja | ja | ja | ja |
| `AND` | ja | ja | ja | ja | ja |
| `OR` | ja | ja | ja | ja | ja |
| `XOR` | ja | ja | ja | ja | ja |
| `NOT` | ja | ja | ja | ja | ja |
| `SHL` | ja | ja | ja | ja | ja |
| `SHR` | ja | ja | ja | ja | ja |
| `NE` | ja | ja | ja | ja | ja |
| `LE` | ja | ja | ja | ja | ja |
| `GT` | ja | ja | ja | ja | ja |
| `GE` | ja | ja | ja | ja | ja |
| `JNZ` | ja | ja | ja | ja | ja |
| `LOADI` | ja | ja | ja | ja | ja |
| `STOREI` | ja | ja | ja | ja | ja |
| `NOP` | ja | ja | ja | ja | ja |
| `OUT` | ja | ja | ja | ja | ja |
| `IN` | ja | ja | ja | ja | ja |
| `HALT` | ja | ja | ja | ja | ja |
| `RALLOC` | ja | ja | ja | ja | nein |
| `RFREE` | ja | ja | ja | ja | nein |
| `RLOAD` | ja | ja | ja | ja | nein |
| `RSTORE` | ja | ja | ja | ja | nein |
| `CALLI` | ja | ja | ja | ja | ja |
| `PICK` | ja | ja | ja | ja | ja |
| `DEPTH` | ja | ja | ja | ja | ja |
| `NIP` | ja | ja | ja | ja | ja |
| `TUCK` | ja | ja | ja | ja | ja |
| `PUSHW` | ja | ja | ja | ja | ja |
| `APPW` | ja | ja | ja | ja | ja |
| `ABS` | ja | ja | ja | ja | ja |
| `MIN` | ja | ja | ja | ja | ja |
| `MAX` | ja | ja | ja | ja | ja |
| `SAR` | ja | ja | ja | ja | ja |
| `SHRU` | ja | ja | ja | ja | ja |
| `ROL` | ja | ja | ja | ja | ja |
| `ROR` | ja | ja | ja | ja | ja |
| `DIVU` | ja | ja | ja | ja | ja |
| `MODU` | ja | ja | ja | ja | ja |
| `LTU` | ja | ja | ja | ja | ja |
| `GTU` | ja | ja | ja | ja | ja |
| `CLZ` | ja | ja | ja | ja | ja |
| `POPCNT` | ja | ja | ja | ja | ja |
| `MULHU` | ja | ja | ja | ja | ja |
| `BSWAP` | ja | ja | ja | ja | ja |
| `ITOF` | ja | ja | ja | ja | ja |
| `FTOI` | ja | ja | ja | ja | ja |
| `FADD` | ja | ja | ja | ja | ja |
| `FSUB` | ja | ja | ja | ja | ja |
| `FMUL` | ja | ja | ja | ja | ja |
| `FDIV` | ja | ja | ja | ja | ja |
| `FNEG` | ja | ja | ja | ja | ja |
| `FLT` | ja | ja | ja | ja | ja |
| `FEQ` | ja | ja | ja | ja | ja |
| `FSQRT` | ja | ja | ja | ja | ja |
| `FFLOOR` | ja | ja | ja | ja | ja |
| `FABS` | ja | ja | ja | ja | ja |
| `FRINT` | ja | ja | ja | ja | ja |
| `ALLOC` | ja | ja | ja | ja | nein |
| `FREE` | ja | ja | ja | ja | nein |
| `MEMCPY` | ja | ja | ja | ja | ja |
| `MEMSET` | ja | ja | ja | ja | ja |
| `MEMCMP` | ja | ja | ja | ja | ja |
| `LOADB` | ja | ja | ja | ja | ja |
| `STOREB` | ja | ja | ja | ja | ja |
| `WRAP32` | ja | ja | ja | ja | ja |
| `WRAP64` | ja | ja | ja | ja | ja |
| `SEXT8` | ja | ja | ja | ja | ja |
| `SEXT16` | ja | ja | ja | ja | ja |
| `SEXT32` | ja | ja | ja | ja | ja |
| `ZEXT32` | ja | ja | ja | ja | ja |
| `SHRU32` | ja | ja | ja | ja | ja |
| `ROL32` | ja | ja | ja | ja | ja |
| `ROR32` | ja | ja | ja | ja | ja |
| `DIVU32` | ja | ja | ja | ja | ja |
| `MODU32` | ja | ja | ja | ja | ja |
| `LTU32` | ja | ja | ja | ja | ja |
| `GTU32` | ja | ja | ja | ja | ja |
| `CLZ32` | ja | ja | ja | ja | ja |
| `POPCNT32` | ja | ja | ja | ja | ja |
| `F32DEMOTE` | ja | ja | ja | ja | ja |
| `F32PROMOTE` | ja | ja | ja | ja | ja |
| `TID` | ja | ja | ja | ja | ja |
| `INAT` | ja | ja | ja | ja | ja |
| `INCNT` | ja | ja | ja | ja | ja |
| `HOSTCALL` | ja | ja | ja | ja | ja |
| `TRY` | ja | ja | ja | ja | ja |
| `ENDTRY` | ja | ja | ja | ja | ja |
| `THROW` | ja | ja | ja | ja | ja |
| `VFADD` | ja | ja | ja | ja | ja |
| `VFMUL` | ja | ja | ja | ja | ja |
| `VFSCALE` | ja | ja | ja | ja | ja |
| `VFSUM` | ja | ja | ja | ja | ja |
| `VFDOT` | ja | ja | ja | ja | ja |
| `VFMATMUL` | ja | ja | ja | ja | ja |
| **darstellbar** | 113 von 113 | 113 von 113 | 113 von 113 | 113 von 113 | 107 von 113 |
