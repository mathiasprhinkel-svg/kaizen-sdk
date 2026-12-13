# SPDX-License-Identifier: Apache-2.0
"""Der ganze Weg in der Bibliothek: Bitcode erzeugen, prüfen, gegen Testfälle ausführen, erst dann das Ziel.

Aufruf: `python 01_bitcode_weg.py` (KAIZEN installiert oder der Paketordner im PYTHONPATH). Braucht nur die Standardbibliothek.
"""
from kaizen import ki

# 1 kompilieren: die Instruktionsfolge ist nur der Eingabeweg, das Programm ist der Bitcode
programm = ki.kompilieren({"text": """
    IN
    schleife:
    DUP OUT          ; aktuellen Wert ausgeben
    PUSHI:1 SUB
    DUP JNZ:@schleife
    HALT
"""})
assert programm["ok"], programm
bitcode = programm["bitcode_hex"]

# 2 prüfen: Container, Sprungziele, Stapeltiefe, Erreichbarkeit
bericht = ki.pruefen({"bitcode_hex": bitcode})
assert bericht["ok"] and bericht["gueltig"], bericht

# 3 ausführen: auf der VM gegen Testfälle, mit Schrittgrenze
lauf = ki.ausfuehren({"bitcode_hex": bitcode, "max_schritte": 10_000,
                      "testfaelle": [{"eingaben": [3], "erwartet": [3, 2, 1]}, {"eingaben": [1], "erwartet": [1]}]})
assert lauf["ok"] and lauf["alle_bestanden"], lauf

# 4 Ziel: erst hier entsteht lesbarer Quelltext -- und er rechnet dasselbe wie die VM
ziel = ki.ziel({"bitcode_hex": bitcode, "ziel": "python", "optionen": {"function_name": "herunterzaehlen"}})
assert ziel["ok"], ziel
raum: dict = {}
exec(compile(ziel["quelltext"], "<ziel>", "exec"), raum)
assert raum["herunterzaehlen"]([3])["output"] == [3, 2, 1]

for name in ("c", "javascript", "arduino"):
    assert ki.ziel({"bitcode_hex": bitcode, "ziel": name})["ok"], name

print(f"Bitcode {bitcode} ({programm['bytes']} Bytes, {programm['instruktionen']} Instruktionen)")
print(f"VM: {lauf['bestanden']} von {lauf['testfaelle']} Testfällen bestanden")
print(f"Ziel python: {len(ziel['quelltext'].splitlines())} Zeilen, SHA-256 {ziel['quelltext_sha256'][:16]}")
