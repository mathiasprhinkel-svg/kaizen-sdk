# SPDX-License-Identifier: Apache-2.0
"""Tests des SDK gegen das installierte Paket `kaizen` -- nur Standardbibliothek, keine weitere Abhängigkeit.

    python -m unittest discover -s tests
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import kaizen
from kaizen import agentenwerkzeuge, host, isa_text, ki
from kaizen.isa_v6 import all_instructions
from kaizen.zielmatrix import matrix

WURZEL = Path(__file__).resolve().parents[1]
PAKETPFAD = str(Path(kaizen.__file__).resolve().parents[1])


def _umgebung() -> dict[str, str]:
    return dict(os.environ, PYTHONPATH=PAKETPFAD, PYTHONUTF8="1")


def _dienst(nachrichten: list) -> list[dict]:
    zeilen = "".join((n if isinstance(n, str) else json.dumps(n)) + "\n" for n in nachrichten)
    r = subprocess.run([sys.executable, "-m", "kaizen", "dienst"], input=zeilen, capture_output=True, text=True, encoding="utf-8",
                       timeout=180, env=_umgebung(), check=False)
    if r.returncode != 0:
        raise AssertionError(r.stderr)
    return [json.loads(z) for z in r.stdout.splitlines() if z.strip()]


def _ruf(nummer: int, name: str, argumente: dict) -> dict:
    return {"jsonrpc": "2.0", "id": nummer, "method": "tools/call", "params": {"name": name, "arguments": argumente}}


class OhneAbhaengigkeit(unittest.TestCase):
    def test_nur_standardbibliothek_geladen_und_standardwirt(self):
        # alles, was nach dem Import des Pakets geladen ist, gehört zu KAIZEN, zur Standardbibliothek oder zum Testrahmen
        fremd = sorted({m.split(".")[0] for m in sys.modules} - set(sys.stdlib_module_names) - {"kaizen", "__main__"})
        self.assertFalse([m for m in fremd if not m.startswith(("_", "test_"))], fremd)
        self.assertEqual("standard", host.aktuell().kennung)
        self.assertEqual("kaizen", kaizen.__name__)
        paket = Path(kaizen.__file__).parent
        self.assertFalse((paket / "_bits.py").exists() or (paket / "errors.py").exists(), "keine Dateien fremder Herkunft")

    def test_jede_quelldatei_traegt_die_lizenzkennung(self):
        for datei in sorted(Path(kaizen.__file__).parent.glob("*.py")):
            self.assertIn("SPDX-License-Identifier: Apache-2.0", datei.read_text(encoding="utf-8").splitlines()[0], datei.name)


class Vertrag(unittest.TestCase):
    def test_ganzer_weg(self):
        k = ki.kompilieren({"text": "IN\nschleife:\nDUP OUT PUSHI:1 SUB DUP JNZ:@schleife\nHALT"})
        self.assertTrue(k["ok"], k)
        self.assertTrue(ki.pruefen({"bitcode_hex": k["bitcode_hex"]})["gueltig"])
        lauf = ki.ausfuehren({"bitcode_hex": k["bitcode_hex"], "testfaelle": [{"eingaben": [3], "erwartet": [3, 2, 1]}]})
        self.assertTrue(lauf["alle_bestanden"], lauf)
        for name in ("python", "c", "javascript", "arduino", "cuda"):
            ziel = ki.ziel({"bitcode_hex": k["bitcode_hex"], "ziel": name})
            self.assertTrue(ziel["ok"] and ziel["quelltext"].strip(), name)
        raum: dict = {}
        exec(ki.ziel({"bitcode_hex": k["bitcode_hex"], "ziel": "python"})["quelltext"], raum)
        self.assertEqual([3, 2, 1], raum["kaizen_program"]([3])["output"])

    def test_fehler_sind_daten(self):
        endlos = ki.kompilieren({"instruktionen": ["JMP:0", "HALT"]})["bitcode_hex"]
        self.assertEqual("BITCODE_UNGUELTIG", ki.ausfuehren({"bitcode_hex": "4b49ff"})["fehler"]["art"])
        self.assertEqual("BEFEHL_UNBEKANNT", ki.kompilieren({"instruktionen": ["FLIEGEN", "HALT"]})["fehler"]["art"])
        self.assertEqual("SCHRITTGRENZE", ki.ausfuehren({"bitcode_hex": endlos, "max_schritte": 500})["laeufe"][0]["fehler"]["art"])
        self.assertEqual("ZEITGRENZE", ki.ausfuehren({"bitcode_hex": endlos, "max_schritte": ki.SCHRITTE_HOECHSTENS,
                                                      "frist_s": 1.5})["fehler"]["art"])
        self.assertEqual("ZIEL_UNBEKANNT", ki.ziel({"bitcode_hex": endlos, "ziel": "cobol"})["fehler"]["art"])
        heap = ki.kompilieren({"instruktionen": ["PUSHI:8", "ALLOC", "OUT", "HALT"]})["bitcode_hex"]
        self.assertEqual("ZIEL_NICHT_DARSTELLBAR", ki.ziel({"bitcode_hex": heap, "ziel": "cuda"})["fehler"]["art"])

    def test_isa_und_zielmatrix(self):
        text = isa_text.kompakt()
        for name in all_instructions():
            self.assertTrue(f" {name}" in text or f"{name}=" in text, name)
        m = matrix()
        for ziel in ("python", "c", "javascript", "arduino"):
            self.assertEqual([], m["abdeckung"][ziel]["fehlt"], ziel)
        self.assertEqual(len(all_instructions()), m["befehle"])
        self.assertEqual(113, m["befehle"])

    def test_datenparallele_befehle(self):
        summe = ki.kompilieren({"text": "PUSHI:0 STORE:10 PUSHI:0 STORE:11\nweiter:\nLOAD:11 INCNT LT JZ:@fertig\n"
                                        "LOAD:11 INAT LOAD:10 ADD STORE:10 LOAD:11 PUSHI:1 ADD STORE:11 JMP:@weiter\n"
                                        "fertig:\nLOAD:10 OUT TID OUT HALT"})
        self.assertTrue(summe["ok"] and summe["erweitert"], summe)
        lauf = ki.ausfuehren({"bitcode_hex": summe["bitcode_hex"],
                              "testfaelle": [{"eingaben": [4, 8, 15, 16, 23, 42], "erwartet": [108, 0]},
                                             {"eingaben": [], "erwartet": [0, 0]}]})
        self.assertTrue(lauf["alle_bestanden"], lauf)
        hinter = ki.kompilieren({"instruktionen": ["INCNT", "INAT", "OUT", "HALT"]})["bitcode_hex"]
        self.assertEqual("LAUFZEIT", ki.ausfuehren({"bitcode_hex": hinter, "eingaben": [1]})["laeufe"][0]["fehler"]["art"])
        kernel = ki.ziel({"bitcode_hex": summe["bitcode_hex"], "ziel": "cuda"})["quelltext"]
        self.assertIn("(int64_t)tid", kernel)
        self.assertIn("feld[addr]", kernel)


class NativeVm(unittest.TestCase):
    """Die native VM liegt als gebaute Bibliothek im Paket (Windows-DLL und Linux-SO) und liefert dieselben Ausgaben wie die
    Python-VM."""

    def test_bibliotheken_liegen_im_paket(self):
        nativ = Path(kaizen.__file__).resolve().parent / "nativ"
        for name in ("kaizen_vm.dll", "libkaizen_vm.so"):
            self.assertTrue((nativ / name).is_file(), name)
        self.assertFalse(list(nativ.rglob("*.cpp")) or list(nativ.rglob("*.h")))

    def test_gleich_der_python_vm(self):
        from kaizen import vm_nativ
        pfad = vm_nativ.mitgeliefert()
        self.assertIsNotNone(pfad)
        vm = vm_nativ.NativeVm(pfad)
        k = ki.kompilieren({"text": "IN\nschleife:\nDUP OUT PUSHI:1 SUB DUP JNZ:@schleife\nHALT"})
        for eingabe in ([3], [1], [7]):
            soll = ki.ausfuehren({"bitcode_hex": k["bitcode_hex"], "eingaben": eingabe})["laeufe"][0]["ausgabe"]
            lauf = vm.ausfuehren(bytes.fromhex(k["bitcode_hex"]), eingabe)
            self.assertEqual(("OK", soll), (lauf.fehler, lauf.ausgaben), eingabe)
        endlos = ki.kompilieren({"instruktionen": ["JMP:0", "HALT"]})["bitcode_hex"]
        self.assertEqual("SCHRITTE", vm.ausfuehren(bytes.fromhex(endlos), max_schritte=500).fehler)
        self.assertEqual("CONTAINER", vm.ausfuehren(bytes.fromhex("4b49ff")).fehler)


class Dienst(unittest.TestCase):
    def test_rundlauf_positiv_und_negativ(self):
        antworten = _dienst([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            _ruf(3, "kiz_kompilieren", {"instruktionen": ["IN", "DUP", "MUL", "OUT", "HALT"]}),
            "kein json",
            _ruf(4, "kiz_ausfuehren", {"bitcode_hex": "00ff"}),
            _ruf(5, "gibt_es_nicht", {}),
        ])
        self.assertEqual("kaizen", antworten[0]["result"]["serverInfo"]["name"])
        self.assertEqual([w["name"] for w in agentenwerkzeuge.WERKZEUGE], [w["name"] for w in antworten[1]["result"]["tools"]])
        programm = antworten[2]["result"]["structuredContent"]
        self.assertTrue(programm["ok"])
        self.assertEqual(-32700, antworten[3]["error"]["code"])
        self.assertTrue(antworten[4]["result"]["isError"])
        self.assertEqual("BITCODE_UNGUELTIG", antworten[4]["result"]["structuredContent"]["fehler"]["art"])
        self.assertEqual(-32602, antworten[5]["error"]["code"])
        weiter = _dienst([_ruf(1, "kiz_ausfuehren", {"bitcode_hex": programm["bitcode_hex"],
                                                     "testfaelle": [{"eingaben": [9], "erwartet": [81]}]})])
        inhalt = weiter[0]["result"]["structuredContent"]
        self.assertTrue(inhalt["alle_bestanden"])
        self.assertIsNone(agentenwerkzeuge.ausgabe_pruefen("kiz_ausfuehren", inhalt))

    def test_werkzeugdateien_entsprechen_dem_paket(self):
        ordner = WURZEL / "werkzeuge"
        if not ordner.is_dir():
            self.skipTest("Ordner werkzeuge/ liegt nur im SDK-Baum")
        for name, form in agentenwerkzeuge.FORMEN.items():
            self.assertEqual(form(), json.loads((ordner / f"{name}.json").read_text(encoding="utf-8")), name)
        self.assertEqual(isa_text.kompakt(), (ordner / "isa-kompakt.txt").read_text(encoding="utf-8"))


class Beispiele(unittest.TestCase):
    def test_jedes_beispiel_laeuft(self):
        beispiele = sorted((WURZEL / "beispiele").glob("*.py"))
        self.assertGreaterEqual(len(beispiele), 3)
        for beispiel in beispiele:
            with self.subTest(beispiel=beispiel.name):
                r = subprocess.run([sys.executable, str(beispiel)], capture_output=True, text=True, encoding="utf-8", timeout=180,
                                   env=_umgebung(), check=False)
                self.assertEqual(0, r.returncode, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
