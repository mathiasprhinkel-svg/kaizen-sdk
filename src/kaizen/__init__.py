# SPDX-License-Identifier: Apache-2.0
"""KAIZen (Arbeitsname, Owner-Auftrag 2026-09-13): eine radikal minimale,
bitebenen-kodierte Maschinensprache -- für Maschinen geschrieben, nicht
für Menschen lesbar. v0.1 ist bewusst eine geradlinige (kontrollfluss-
freie) Rechenkern-ISA mit 6 Instruktionen; wird schrittweise erweitert
(Owner: "den ersten kleinen teil anlegen und stetig weiter aufbauen").

Kein `ADR`-pflichtiger Kernbestandteil von ZENITH selbst -- eigenstaendiges,
neu angelegtes Modul, dokumentiert in ADR-0085 mit demselben Umfang wie
jede andere reale Änderung (Tests, Version, Docs)."""
#: Modulversion; Quelle ist `module/kaizen/modul.kiz` (Gleichheit prüft `tests/test_kaizen_ki_vertrag.py`)
__version__ = "0.4.0"

from .isa import (
    INSTRUCTIONS,
    INSTRUCTIONS_V2,
    INSTRUCTIONS_V3,
    INSTRUCTIONS_V4,
    OPCODES,
    OPCODES_V2,
    OPCODES_V3,
    OPCODES_V4,
    OPERAND_BITS,
    OPERAND_FIELDS_V3,
    OPERAND_FIELDS_V4,
    KaizenDecodeError,
    decode_program,
    decode_program_v2,
    decode_program_v3,
    decode_program_v4,
    encode_program,
    encode_program_v2,
    encode_program_v3,
    encode_program_v4,
    is_prefix_free,
    split_operand,
    split_operand_v3,
    split_operand_v4,
)
from .bitcode import (
    BITCODE_ISA_VERSION,
    BITCODE_MAGIC,
    TARGETS,
    bitcode_info,
    compile_bitcode_to,
    compile_bitcode_to_python,
    disassemble_bitcode,
    pack_bitcode,
    reassemble,
    run_bitcode,
    run_python_target,
    unpack_bitcode,
)
from .container import (
    PART_ISA,
    SUFFIX,
    Container,
    container_info,
    looks_like_container,
    pack_container,
    unpack_container,
)
from .targets import (
    TARGET_NOTES,
    compile_bitcode_to_arduino,
    compile_bitcode_to_c,
    compile_bitcode_to_html,
    compile_bitcode_to_javascript,
    target_notes,
)
from .interpreter import DEFAULT_MAX_STEPS, KaizenRuntimeError, run, run_v2, run_v3, run_v4
from .interpreter_v5 import DEFAULT_MAX_CALL_DEPTH, DEFAULT_MEMORY_CELLS, RunResultV5, run_v5
from .isa_v5 import (
    INSTRUCTIONS_V5,
    JUMP_INSTRUCTIONS_V5,
    OPCODES_V5,
    OPERAND_FIELDS_V5,
    assemble_v5,
    decode_program_v5,
    encode_program_v5,
    instruction_histogram,
    kraft_sum,
    program_bits_v5,
    split_operand_v5,
    validate_program_v5,
)
from .registers import (
    CODE_WIDTH,
    DEFAULT_REGISTER_CAPACITY,
    WIDTH_BITS,
    WIDTH_CODE,
    Register,
    RegisterPool,
    RegisterPoolError,
    RegisterState,
    RegisterWidth,
)
# Vertrag kaizen.ki/1 für KI-Verbraucher (ki.py): Wörterbuch hinein, Wörterbuch heraus, nie eine Ausnahme
from .ki import ausfuehren as kiz_ausfuehren
from .ki import isa_beschreiben
from .ki import kompilieren as kiz_kompilieren
from .ki import pruefen as kiz_pruefen
from .ki import ziel as kiz_ziel
from .cuda_target import compile_bitcode_to_cuda, cuda_parameter

__all__ = [
    "kiz_kompilieren",
    "kiz_pruefen",
    "kiz_ausfuehren",
    "kiz_ziel",
    "isa_beschreiben",
    "compile_bitcode_to_cuda",
    "cuda_parameter",
    "INSTRUCTIONS",
    "INSTRUCTIONS_V2",
    "INSTRUCTIONS_V3",
    "INSTRUCTIONS_V4",
    "OPCODES",
    "OPCODES_V2",
    "OPCODES_V3",
    "OPCODES_V4",
    "OPERAND_BITS",
    "OPERAND_FIELDS_V3",
    "OPERAND_FIELDS_V4",
    "DEFAULT_MAX_STEPS",
    "DEFAULT_REGISTER_CAPACITY",
    "CODE_WIDTH",
    "WIDTH_BITS",
    "WIDTH_CODE",
    "KaizenDecodeError",
    "KaizenRuntimeError",
    "Register",
    "RegisterPool",
    "RegisterPoolError",
    "RegisterState",
    "RegisterWidth",
    "decode_program",
    "decode_program_v2",
    "decode_program_v3",
    "decode_program_v4",
    "encode_program",
    "encode_program_v2",
    "encode_program_v3",
    "encode_program_v4",
    "is_prefix_free",
    "split_operand",
    "split_operand_v3",
    "split_operand_v4",
    "run",
    "run_v2",
    "run_v3",
    "run_v4",
    # v0.5 + Bitcode
    "BITCODE_ISA_VERSION",
    "BITCODE_MAGIC",
    "Container",
    "PART_ISA",
    "SUFFIX",
    "TARGET_NOTES",
    "TARGETS",
    "compile_bitcode_to_arduino",
    "compile_bitcode_to_c",
    "compile_bitcode_to_html",
    "compile_bitcode_to_javascript",
    "container_info",
    "looks_like_container",
    "pack_container",
    "target_notes",
    "unpack_container",
    "bitcode_info",
    "compile_bitcode_to",
    "compile_bitcode_to_python",
    "disassemble_bitcode",
    "reassemble",
    "pack_bitcode",
    "run_bitcode",
    "run_python_target",
    "unpack_bitcode",
    "DEFAULT_MAX_CALL_DEPTH",
    "DEFAULT_MEMORY_CELLS",
    "INSTRUCTIONS_V5",
    "JUMP_INSTRUCTIONS_V5",
    "OPCODES_V5",
    "OPERAND_FIELDS_V5",
    "RunResultV5",
    "assemble_v5",
    "decode_program_v5",
    "encode_program_v5",
    "instruction_histogram",
    "kraft_sum",
    "program_bits_v5",
    "run_v5",
    "split_operand_v5",
    "validate_program_v5",
]


# Hostschnittstelle (`host.py`, Vertrag kaizen.host/1): bietet das Elternpaket einen Wirt an (im ZENITH-Kern
# `zenith.kaizen_wirt`), gilt dieser; sonst bleibt der Standardwirt, bis ein Wirt `host.registrieren` ruft. KAIZEN
# importiert dafür nichts aus dem Kern (Owner 23.11.2026 02:1x: „kaizen autark“).
from . import host as _host

_host.wirt_vom_elternpaket(__name__)
