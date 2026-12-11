# SPDX-License-Identifier: Apache-2.0
"""kaizen -- die Kommandozeile des KAIZEN-SDK (`kaizen --help`; Texte in `cli_texte.py`, eine Tabelle je Sprache).

Vorgabe Englisch, Deutsch über `--lang de` oder `KAIZEN_LANG=de` (Owner 23.11.2026 02:1x: „kaizen autark auch mit
englischem cli befehlssatz“). Befehle: asm, run, verify, disasm, target, build, toolchains, info, isa, tool und für Agenten
ai/ki, tools/werkzeuge, serve/dienst (die deutschen Namen bleiben als Alias); `ide` (Alias `web`) startet die Weboberfläche. Ausgaben sind deterministisch; Fehler kommen
als JSON mit "error" und Exit-Code 1.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .bitcode import (
    BITCODE_ISA_VERSION,
    TARGETS,
    bitcode_info,
    compile_bitcode_to,
    disassemble_bitcode,
    reassemble,
    run_bitcode,
    unpack_bitcode,
    pack_bitcode,
)
from .binaries import KaizenBuildError, available_targets, build_binary, toolchains
from .verifier import KaizenVerifyError, verify_bitcode
from .container import looks_like_container
from .interpreter import KaizenRuntimeError
from .isa import KaizenDecodeError
from .isa_v5 import OPCODES_V5, OPERAND_FIELDS_V5, kraft_sum
from . import cli_texte
from .meldungen_en import antwort_englisch, englisch
from .zieltext_en import englisch as zieltext_englisch

BITCODE_SUFFIX = ".kiz"


def _load_bitcode(path: str, sprache: str = "de") -> bytes:
    """Datei -> ISA-Teil. Entschieden wird am Inhalt, nicht an der Endung; was kein Container ist, wird mit einer
    Meldung abgewiesen."""
    data = Path(path).read_bytes()
    if not looks_like_container(data):
        raise KaizenDecodeError(cli_texte.text(sprache, "meldung.kein_container", pfad=path))
    return data


def _zielquelltext(ziel: str, bitcode: bytes, sprache: str) -> str:
    """Zielquelltext mit Kommentaren und Beschriftungen in der gewählten Sprache (Deutsch: bytegleich zum Übersetzer)."""
    quelltext = compile_bitcode_to(ziel, bitcode)
    return zieltext_englisch(ziel, quelltext) if sprache == "en" and isinstance(quelltext, str) else quelltext


def _result_json(res: Any) -> dict[str, Any]:
    return {"ok": True, "output": res.output, "result": res.result, "steps": res.steps, "halted": res.halted}


#: Aufbau des Containers in `kaizen isa`, je Sprache
_CONTAINER_TEXT = {
    "de": "byte0 = 0x4B, byte1 = Teil (0x49 ISA), byte2 = Version, byte3-6 = CRC32 des Nutzteils, danach Bitstrom: "
          "16 Bit Instruktionszahl, je Instruktion Präfixcode + Operandenfelder",
    "en": "byte0 = 0x4B, byte1 = part (0x49 ISA), byte2 = version, byte3-6 = CRC32 of the payload, then the bit stream: "
          "16 bits instruction count, per instruction prefix code + operand fields",
}


def isa_reference(sprache: str = "de") -> dict[str, Any]:
    return {
        "isa_version": BITCODE_ISA_VERSION,
        "kraft_sum": round(kraft_sum(OPCODES_V5), 4),
        "instructions": [
            {"name": name, "code": code, "bits": len(code), "operand_bits": list(OPERAND_FIELDS_V5.get(name, ()))}
            for name, code in OPCODES_V5.items()
        ],
        "container": _CONTAINER_TEXT[sprache],
        "file_suffix": BITCODE_SUFFIX,
        "parts": {"isa": "0x49"},
    }


def tool_call(request: dict[str, Any], *, sprache: str = "de") -> dict[str, Any]:
    """JSON-Werkzeugmodus für Agenten.

    Erwartet entweder eine Instruktionsfolge oder ein fertiges Programm:

        {"instructions": ["PUSHI:6", "PUSHI:7", "MUL", "OUT", "HALT"]}
        {"bitcode_hex": "4b4905..."}

    dazu optional ``inputs``, ``target``, ``disassemble``, ``max_steps``.
    Die Antwort ist immer JSON-fähig, nie eine Ausnahme. Ein Agent baut das Programm aus Instruktionen,
    statt Text zu schreiben, der erst übersetzt wird.
    """
    try:
        if "instructions" in request:
            roh = request["instructions"]
            if not isinstance(roh, list):
                return {"ok": False, "error": "'instructions' must be a list of strings"}
            bitcode = pack_bitcode([str(i) for i in roh])
        elif "bitcode_hex" in request:
            bitcode = bytes.fromhex(str(request["bitcode_hex"]))
        else:
            return {"ok": False,
                    "error": "request needs 'instructions' (list) or 'bitcode_hex'"}
        out: dict[str, Any] = {"ok": True, "bitcode_hex": bitcode.hex(), **bitcode_info(bitcode)}
        if request.get("disassemble"):
            out["plaintext"] = disassemble_bitcode(bitcode, sprache=sprache)
        target = request.get("target")
        if target and target != "vm":
            out["target"] = target
            out["target_source"] = _zielquelltext(str(target), bitcode, sprache)
        if request.get("run", True):
            res = run_bitcode(bitcode, inputs=[int(v) for v in request.get("inputs", [])],
                              max_steps=int(request.get("max_steps", 1_000_000)))
            out.update(_result_json(res))
        return out
    except (KaizenDecodeError, KaizenRuntimeError, ValueError) as error:
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}


def _je_sprache(wert: Any, sprache: str) -> Any:
    """Textwerte einer Ausgabe in der gewählten Sprache (die Sprachteile bilden sie deutsch, `meldungen_en` übersetzt)."""
    return antwort_englisch(wert) if sprache == "en" else wert


def _ki_befehl(args: argparse.Namespace, sprache: str = "de") -> int:
    """Die Agentenschnittstelle auf der Kommandozeile: immer JSON auf stdout, nie ein Traceback."""
    from . import agentenwerkzeuge

    for strom in (sys.stdin, sys.stdout):   # JSON ist UTF-8, auch wenn die Konsole etwas anderes voreinstellt
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(encoding="utf-8")
    if args.befehl == "serve":
        return agentenwerkzeuge.dienst(sprache=sprache)
    if args.befehl == "tools":
        print(json.dumps(_je_sprache(agentenwerkzeuge.FORMEN[args.form](), sprache), ensure_ascii=False, indent=2))
        return 0
    roh = args.anfrage if args.anfrage is not None else sys.stdin.read()
    try:
        anfrage = json.loads(roh or "{}")
    except ValueError as fehler:
        antwort = {"vertrag": agentenwerkzeuge.ki.VERTRAG, "ok": False,
                   "fehler": {"art": "ANFRAGE", "text": cli_texte.text(sprache, "meldung.kein_json", fehler=fehler)}}
    else:
        antwort = agentenwerkzeuge.aufrufen(args.werkzeug, anfrage, sprache=sprache)
    print(json.dumps(antwort, ensure_ascii=False))
    return 0 if antwort.get("ok") else 1


def _ide_befehl(args: argparse.Namespace, sprache: str) -> int:
    from . import ide

    modell = None
    if args.modell_url or args.modell:
        from .ide_modell import Modell

        modell = Modell(args.modell_url or "", args.modell or "")
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(encoding="utf-8")
    return ide.starten(ide.PORT if args.port is None else args.port, ablage=args.ablage, modell=modell, sprache=sprache,
                       browser=not args.ohne_browser)


def parser_bauen(sprache: str = "de") -> argparse.ArgumentParser:
    """Der Argumentparser der Kommandozeile in einer Sprache (`en`, `de`) -- eine Quelle für `kaizen --help` und die
    Befehlsreferenz je Sprache. Ohne Angabe Deutsch (die deutsche Befehlsreferenz und Website rufen ohne Sprache); die
    Kommandozeile selbst wählt mit `cli_texte.sprache_waehlen` (Vorgabe Englisch)."""
    if sprache not in cli_texte.SPRACHEN:
        raise ValueError(f"unknown language {sprache!r}; known: {', '.join(cli_texte.SPRACHEN)}")

    def t(schluessel: str) -> str:
        return cli_texte.text(sprache, schluessel)

    parser = argparse.ArgumentParser(prog="kaizen", description=t("beschreibung"),
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lang", choices=cli_texte.SPRACHEN, default=sprache, help=t("lang"))
    sub = parser.add_subparsers(dest="command", required=True)

    def befehl(kennung: str) -> argparse.ArgumentParser:
        name, aliase = cli_texte.befehlsname(kennung, sprache)
        p = sub.add_parser(name, aliases=aliase, help=t(kennung), description=t(kennung))
        p.set_defaults(befehl=kennung)
        return p

    p = befehl("run")
    p.add_argument("program", help=t("programm"))
    p.add_argument("--input", nargs="*", type=int, default=[], help=t("run.input"))
    p.add_argument("--json", action="store_true", help=t("run.json"))
    p.add_argument("--max-steps", type=int, default=1_000_000, help=t("run.max_steps"))

    p = befehl("disasm")
    p.add_argument("program", help=t("programm"))

    p = befehl("asm")
    p.add_argument("text", help=t("asm.text"))
    p.add_argument("-o", "--out", default=None, help=t("asm.out"))

    p = befehl("target")
    p.add_argument("program", help=t("programm"))
    p.add_argument("--to", required=True, choices=sorted(TARGETS), help=t("target.to"))
    p.add_argument("-o", "--out", default=None, help=t("target.out"))

    p = befehl("build")
    p.add_argument("program", help=t("programm"))
    p.add_argument("--for", dest="for_target", required=True, choices=["windows", "linux"], help=t("build.for"))
    p.add_argument("-o", "--out", default=None, help=t("build.out"))
    p.add_argument("--keep-c", default=None, help=t("build.keep_c"))

    befehl("toolchains")

    p = befehl("verify")
    p.add_argument("program", help=t("programm"))
    p.add_argument("--unroll", type=int, default=32, help=t("verify.unroll"))
    p.add_argument("--no-z3", dest="no_z3", action="store_true", help=t("verify.no_z3"))

    p = befehl("info")
    p.add_argument("program", help=t("programm"))

    p = befehl("isa")
    p.add_argument(*cli_texte.schalternamen("compact", sprache), dest="kompakt", action="store_true", help=t("isa.compact"))
    befehl("tool")

    p = befehl("ai")
    p.add_argument("werkzeug", metavar=t("metavar.werkzeug"), help=t("ai.tool"))
    p.add_argument("--json", dest="anfrage", metavar=t("metavar.anfrage"), default=None, help=t("ai.json"))

    p = befehl("tools")
    p.add_argument("--form", choices=["kaizen", "mcp", "anthropic", "openai"], default="kaizen", help=t("tools.form"))

    befehl("serve")

    p = befehl("ide")
    p.add_argument("--port", type=int, default=None, help=t("ide.port"))
    p.add_argument("--no-browser", dest="ohne_browser", action="store_true", help=t("ide.no_browser"))
    p.add_argument("--data", dest="ablage", default=None, help=t("ide.data"))
    p.add_argument("--model-url", dest="modell_url", default=None, help=t("ide.model_url"))
    p.add_argument("--model", dest="modell", default=None, help=t("ide.model"))
    # in der Aufrufzeile nur die Hauptnamen der gewählten Sprache (die Aliase zeigt die Beschreibung)
    sub.metavar = "{" + ",".join(a.dest for a in sub._choices_actions) + "}"   # noqa: SLF001
    return parser


def befehle(parser: argparse.ArgumentParser) -> list[tuple[str, list[str], argparse.ArgumentParser, str]]:
    """(Hauptname, Aliase, Unterparser, Zweck) je Befehl -- Aliase nicht als eigene Einträge (für Referenz und Website)."""
    sub = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))      # noqa: SLF001
    aus = []
    for pseudo in sub._choices_actions:                                                       # noqa: SLF001
        unter = sub.choices[pseudo.dest]
        aliase = [n for n, p in sub.choices.items() if p is unter and n != pseudo.dest]
        aus.append((pseudo.dest, aliase, unter, pseudo.help or ""))
    return aus


def main(argv: list[str] | None = None) -> int:
    sprache, argv = cli_texte.sprache_waehlen(sys.argv[1:] if argv is None else argv)
    args = parser_bauen(sprache).parse_args(argv)
    sprache = args.lang
    if args.befehl in ("ai", "tools", "serve"):
        return _ki_befehl(args, sprache)
    try:
        if args.befehl == "ide":
            return _ide_befehl(args, sprache)
        if args.befehl == "run":
            res = run_bitcode(_load_bitcode(args.program, sprache), inputs=args.input, max_steps=args.max_steps)
            if args.json:
                print(json.dumps(_result_json(res)))
            else:
                for value in res.output:
                    print(value)
        elif args.befehl == "disasm":
            print("\n".join(disassemble_bitcode(_load_bitcode(args.program, sprache), sprache=sprache)))
        elif args.befehl == "asm":
            lines = Path(args.text).read_text(encoding="utf-8").splitlines()
            bitcode = reassemble(lines)
            out = Path(args.out) if args.out else Path(args.text).with_suffix(BITCODE_SUFFIX)
            out.write_bytes(bitcode)
            print(json.dumps({"ok": True, "wrote": str(out), **bitcode_info(bitcode)}))
        elif args.befehl == "target":
            bitcode = _load_bitcode(args.program, sprache)
            if args.to == "vm":
                res = run_bitcode(bitcode)
                print(json.dumps(_result_json(res)))
            else:
                source = _zielquelltext(args.to, bitcode, sprache)
                if args.out:
                    Path(args.out).write_text(source, encoding="utf-8")
                    print(json.dumps({"ok": True, "wrote": args.out, "target": args.to}))
                else:
                    print(source)
        elif args.befehl == "build":
            bitcode = _load_bitcode(args.program, sprache)
            default = ".exe" if args.for_target == "windows" else ""
            out = Path(args.out) if args.out else Path(args.program).with_suffix(default)
            print(json.dumps(build_binary(bitcode, out, target=args.for_target,
                                          keep_c=args.keep_c, sprache=sprache)))
        elif args.befehl == "verify":
            report = verify_bitcode(_load_bitcode(args.program, sprache),
                                    unroll=args.unroll, use_z3=not args.no_z3)
            print(json.dumps(_je_sprache(report.as_dict(), sprache), indent=2, ensure_ascii=False))
            return 0 if report.ok else 2
        elif args.befehl == "toolchains":
            print(json.dumps(_je_sprache({"toolchains": toolchains(), "targets": available_targets()}, sprache), indent=2))
        elif args.befehl == "info":
            bitcode = _load_bitcode(args.program, sprache)
            print(json.dumps({**bitcode_info(bitcode), "instructions_text": unpack_bitcode(bitcode)}))
        elif args.befehl == "isa":
            if args.kompakt:
                from .isa_text import kompakt

                if hasattr(sys.stdout, "reconfigure"):
                    sys.stdout.reconfigure(encoding="utf-8")
                sys.stdout.write(kompakt(sprache))
            else:
                print(json.dumps(isa_reference(sprache), indent=2))
        elif args.befehl == "tool":
            request = json.loads(sys.stdin.read() or "{}")
            print(json.dumps(_je_sprache(tool_call(request, sprache=sprache), sprache)))
            return 0
        return 0
    except (KaizenDecodeError, KaizenRuntimeError, KaizenBuildError, KaizenVerifyError,
            ValueError, OSError) as error:
        meldung = englisch(str(error)) if sprache == "en" else str(error)
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {meldung}"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
