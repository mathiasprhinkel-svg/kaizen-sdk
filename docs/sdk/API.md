# KAIZEN – Python-API

Erzeugt aus `kaizen.__all__` und den Signaturen der Referenz.

## `kiz_kompilieren(anfrage: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'`

Instruktionsfolge -> KIZ-Bitcode. Eingabe `instruktionen` (Liste) oder `text`; Ausgabe `bitcode_hex`, SHA-256,

## `kiz_pruefen(anfrage: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'`

Bitcode prüfen: Container und Prüfsumme, Befehle und Operanden, Sprungziele, Stapeltiefe, Erreichbarkeit; mit

## `kiz_ausfuehren(anfrage: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'`

Bitcode auf der VM ausführen. `testfaelle` ist eine Liste aus `{eingaben, erwartet}`; ohne sie läuft ein Lauf mit

## `kiz_ziel(anfrage: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'`

Den Zielschritt ausführen: aus Bitcode entsteht Quelltext des Ziels (`ziel`: python, c, javascript, arduino, cuda …).

## `kiz_naechste(anfrage: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'`

Geführte Erzeugung: zu einem Anfang (`instruktionen` oder `text`, auch leer) die Befehle, die als Nächstes stehen dürfen,

## `isa_beschreiben(anfrage: 'dict[str, Any] | None' = None) -> 'dict[str, Any]'`

Der Befehlssatz für Modelle: `form` = `kompakt` (Text für den Kontext eines Modells), `json` (Tabelle),

## `compile_bitcode_to_cuda(bitcode: 'bytes', *, function_name: 'str' = 'kaizen_kernel', with_host: 'bool' = True, nvrtc: 'bool' = False, stapel: 'int' = 64, aufrufe: 'int' = 32, zellen: 'int' = 256, ausgaben: 'int' = 16, schritte: 'int' = 100000, block: 'int' = 256) -> 'str'`

Bitcode -> CUDA C++ (ein Programm je Thread). `with_host` hängt den Wirtsrahmen an (Speicher, Start, Rücklesen);

## `cuda_parameter(bitcode: 'bytes', *, threads: 'int', eingaben_je_thread: 'int', function_name: 'str' = 'kaizen_kernel', stapel: 'int' = 64, aufrufe: 'int' = 32, zellen: 'int' = 256, ausgaben: 'int' = 16, schritte: 'int' = 100000, block: 'int' = 256) -> 'dict[str, Any]'`

Startparameter und Datenlayout für `threads` Threads: was ein Wirt braucht, um den Kernel selbst zu starten.

## `INSTRUCTIONS`

Konstante vom Typ `tuple`.

## `INSTRUCTIONS_V2`

Konstante vom Typ `tuple`.

## `INSTRUCTIONS_V3`

Konstante vom Typ `tuple`.

## `INSTRUCTIONS_V4`

Konstante vom Typ `tuple`.

## `OPCODES`

Konstante vom Typ `dict`.

## `OPCODES_V2`

Konstante vom Typ `dict`.

## `OPCODES_V3`

Konstante vom Typ `dict`.

## `OPCODES_V4`

Konstante vom Typ `dict`.

## `OPERAND_BITS`

Konstante vom Typ `dict`.

## `OPERAND_FIELDS_V3`

Konstante vom Typ `dict`.

## `OPERAND_FIELDS_V4`

Konstante vom Typ `dict`.

## `DEFAULT_MAX_STEPS`

Konstante vom Typ `int`.

## `DEFAULT_REGISTER_CAPACITY`

Konstante vom Typ `int`.

## `CODE_WIDTH`

Konstante vom Typ `dict`.

## `WIDTH_BITS`

Konstante vom Typ `dict`.

## `WIDTH_CODE`

Konstante vom Typ `dict`.

## `KaizenDecodeError (Signatur nicht verfügbar)`

Ein Bitmuster/eine Instruktionsliste ist kein gültiges KAIZen-Programm.

## `KaizenRuntimeError (Signatur nicht verfügbar)`

Ein dekodiertes KAIZen-Programm kann real nicht ausgeführt werden

## `Register(register_id: 'str', width: 'RegisterWidth', state: 'RegisterState', value: 'int', task_id: 'str | None' = None) -> None`

Register(register_id: 'str', width: 'RegisterWidth', state: 'RegisterState', value: 'int', task_id: 'str | None' = None)

## `RegisterPool(*, capacity: 'int' = 256) -> 'None'`

Verwaltet Register mit einem realen FREE/BUSY-Lebenszyklus.

## `RegisterPoolError (Signatur nicht verfügbar)`

Der Pool kann eine Anfrage nicht real erfüllen (z. B. Kapazität

## `RegisterState(*values)`

str(object='') -> str

## `RegisterWidth(*values)`

str(object='') -> str

## `decode_program(data: 'bytes', *, opcodes: 'dict[str, str]' = {'ADD': '0', 'PUSH1': '10', 'PUSH0': '1100', 'DUP': '1101', 'POP': '1110', 'HALT': '1111'}) -> 'list[str]'`

Greedy Präfix-Dekodierung, korrekt und eindeutig, solange `opcodes`

## `decode_program_v2(data: 'bytes') -> 'list[str]'`

Gegenstück zu `encode_program_v2`: liest zuerst die reale

## `decode_program_v3(data: 'bytes') -> 'list[str]'`

Gegenstück zu `encode_program_v3`: liest die Instruktionszahl (16

## `decode_program_v4(data: 'bytes') -> 'list[str]'`

Gegenstück zu `encode_program_v4`: liest die Instruktionszahl (16

## `encode_program(instructions: 'list[str]', *, opcodes: 'dict[str, str]' = {'ADD': '0', 'PUSH1': '10', 'PUSH0': '1100', 'DUP': '1101', 'POP': '1110', 'HALT': '1111'}) -> 'bytes'`

Reales Bit-Packing über `BitWriter` -- jede Instruktion nur so

## `encode_program_v2(instructions: 'list[str]') -> 'bytes'`

Bit-Packing für die v0.2-ISA (Kontrollfluss). Anders als v0.1 MUSS

## `encode_program_v3(instructions: 'list[str]') -> 'bytes'`

Bit-Packing für die v0.3-ISA (Speicherzellen/Register). Gleiches

## `encode_program_v4(instructions: 'list[str]') -> 'bytes'`

Bit-Packing für die v0.4-ISA (Subtraktion). Gleiches Rahmenformat

## `is_prefix_free(codes: 'dict[str, str]') -> 'bool'`

Kein Code darf ein Präfix eines anderen sein -- sonst wäre die

## `split_operand(entry: 'str') -> 'tuple[str, int | None]'`

Zerlegt ein v0.2-Instruktions-Element in (Name, Operand). Reine

## `split_operand_v3(entry: 'str') -> 'tuple[str, tuple[int, ...]]'`

Verallgemeinerung von `split_operand()` für mehrere Operanden-

## `split_operand_v4(entry: 'str') -> 'tuple[str, tuple[int, ...]]'`

Identisches Format zu `split_operand_v3` (kein neues Operanden-

## `run(instructions: 'list[str]') -> 'int'`

Führt ein geradliniges KAIZen-Programm auf einem Ganzzahl-Stack

## `run_v2(instructions: 'list[str]', *, max_steps: 'int' = 1000000) -> 'int'`

Führt ein KAIZen-v0.2-Programm (mit Kontrollfluss) aus. Ein echtes

## `run_v3(instructions: 'list[str]', *, max_steps: 'int' = 1000000, register_capacity: 'int' = 256) -> 'int'`

Führt ein KAIZen-v0.3-Programm (Kontrollfluss + Register) aus.

## `run_v4(instructions: 'list[str]', *, max_steps: 'int' = 1000000, register_capacity: 'int' = 256) -> 'int'`

Führt ein KAIZen-v0.4-Programm (Kontrollfluss + Register +

## `BITCODE_ISA_VERSION`

Konstante vom Typ `int`.

## `BITCODE_MAGIC`

Konstante vom Typ `int`.

## `Container(part: ForwardRef('int'), version: ForwardRef('int'), payload: ForwardRef('bytes'), legacy: ForwardRef('bool'), klartext: ForwardRef('dict[str, str] | None') = None)`

Ein gelesener `.kiz`-Container.

## `PART_ISA`

Konstante vom Typ `int`.

## `SUFFIX`

Konstante vom Typ `str`.

## `TARGET_NOTES`

Konstante vom Typ `dict`.

## `TARGETS`

Konstante vom Typ `dict`.

## `compile_bitcode_to_arduino(bitcode: 'bytes', *, baud: 'int' = 9600, zellen: 'int | None' = None, stapel: 'int' = 256) -> 'str'`

Bitcode -> Arduino-Sketch (C++).

## `compile_bitcode_to_c(bitcode: 'bytes', *, function_name: 'str' = 'kaizen_program', with_main: 'bool' = True) -> 'str'`

Bitcode -> C99-Quelltext.

## `compile_bitcode_to_html(bitcode: 'bytes', *, title: 'str' = 'KAIZEN-Programm') -> 'str'`

Bitcode -> eine Seite, die das Programm im Browser ausführt.

## `compile_bitcode_to_javascript(bitcode: 'bytes', *, function_name: 'str' = 'kaizenProgram', export: 'bool' = True) -> 'str'`

Bitcode -> JavaScript.

## `container_info(data: 'bytes') -> 'dict[str, Any]'`

Was in einem `.kiz` steckt, ohne es auszuführen.

## `looks_like_container(data: 'bytes') -> 'bool'`

Erkennt einen `.kiz`-Container am Kopf -- ohne ihn zu lesen.

## `pack_container(part: 'int', version: 'int', payload: 'bytes', *, klartext: 'dict[str, str] | None' = None) -> 'bytes'`

Kopf + Prüfsumme + Nutzteil, auf Wunsch mit Klartext-Anhang am Ende (Titel, Zielplattform, Beschreibung).

## `target_notes() -> 'dict[str, dict[str, Any]]'`

Was jedes Ziel kann und wo es von der VM abweicht.

## `unpack_container(data: 'bytes', *, expect: 'int | None' = None) -> 'Container'`

Container lesen und die Prüfsumme **immer** verifizieren.

## `bitcode_info(bitcode: 'bytes') -> 'dict[str, Any]'`

Keine Kurzbeschreibung hinterlegt.

## `compile_bitcode_to(target: 'str', bitcode: 'bytes', **kwargs: 'Any') -> 'Any'`

Zielstruktur aus Bitcode: "vm" führt aus, "python" liefert Quelltext.

## `compile_bitcode_to_python(bitcode: 'bytes', *, function_name: 'str' = 'kaizen_program') -> 'str'`

Bitcode -> Python-Quelltext. Erzeugt eine Funktion, die das Programm

## `disassemble_bitcode(bitcode: 'bytes', *, sprache: 'str' = 'de') -> 'list[str]'`

Bitcode -> Klartext zur Kontrolle: Marken für Sprungziele (L<idx>) und

## `reassemble(lines: 'list[str]') -> 'bytes'`

Klartextform (Ausgabe von `disassemble_bitcode`, auch von Hand

## `pack_bitcode(instructions: 'list[str]', *, klartext: 'dict[str, str] | None' = None) -> 'bytes'`

Instruktionsliste -> Bitcode-Container (ISA-Teil, mit Prüfsumme); `klartext` hängt Titel, Zielplattform

## `run_bitcode(bitcode: 'bytes', *, inputs: 'list[int] | tuple[int, ...]' = (), **run_kwargs: 'Any') -> 'RunResultV5'`

Programm (ISA-Teil) in der VM ausführen. Mit erweiterten Befehlen über `codec_v6.run_v6` (Owner 13.12.2026

## `run_python_target(bitcode: 'bytes', *, inputs: 'list[int] | tuple[int, ...]' = (), dateiwurzel: 'Any' = None) -> 'dict[str, Any]'`

Python-Target erzeugen, laden und ausführen (für Tests/Vergleich). `dateiwurzel` nur für Programme mit der

## `unpack_bitcode(bitcode: 'bytes') -> 'list[str]'`

Bitcode-Container -> Instruktionsliste.

## `DEFAULT_MAX_CALL_DEPTH`

Konstante vom Typ `int`.

## `DEFAULT_MEMORY_CELLS`

Konstante vom Typ `int`.

## `INSTRUCTIONS_V5`

Konstante vom Typ `tuple`.

## `JUMP_INSTRUCTIONS_V5`

Konstante vom Typ `frozenset`.

## `OPCODES_V5`

Konstante vom Typ `dict`.

## `OPERAND_FIELDS_V5`

Konstante vom Typ `dict`.

## `RunResultV5(result: 'int | None', output: 'list[int]' = <factory>, steps: 'int' = 0, halted: 'bool' = False, stack: 'list[int]' = <factory>) -> None`

RunResultV5(result: 'int | None', output: 'list[int]' = <factory>, steps: 'int' = 0, halted: 'bool' = False, stack: 'list[int]' = <factory>)

## `assemble_v5(lines: 'list[str]') -> 'list[str]'`

Assembler mit Sprungmarken: eine Zeile "name:" definiert die Marke

## `decode_program_v5(data: 'bytes') -> 'list[str]'`

Keine Kurzbeschreibung hinterlegt.

## `encode_program_v5(instructions: 'list[str]') -> 'bytes'`

Bit-Packing der v0.5-ISA: 16-Bit-Instruktionszahl, dann je

## `instruction_histogram(instructions: 'list[str]') -> 'dict[str, int]'`

Häufigkeit je Opcode -- die Datengrundlage, mit der die Codelängen

## `kraft_sum(opcodes: 'dict[str, str]') -> 'float'`

Keine Kurzbeschreibung hinterlegt.

## `program_bits_v5(instructions: 'list[str]') -> 'int'`

Exakte Bitlänge eines Programms (ohne Byte-Padding) -- für Messungen.

## `run_v5(instructions: 'list[str]', *, inputs: 'list[int] | tuple[int, ...]' = (), max_steps: 'int' = 1000000, memory_cells: 'int' = 65536, register_capacity: 'int' = 256, max_call_depth: 'int' = 4096, spur: 'list[dict] | None' = None, spur_max: 'int' = 500) -> 'RunResultV5'`

`spur`: wird eine Liste übergeben, kommt je Schritt

## `split_operand_v5(entry: 'str') -> 'tuple[str, tuple[int, ...]]'`

Keine Kurzbeschreibung hinterlegt.

## `validate_program_v5(instructions: 'list[str]') -> 'list[tuple[str, tuple[int, ...]]]'`

Keine Kurzbeschreibung hinterlegt.
