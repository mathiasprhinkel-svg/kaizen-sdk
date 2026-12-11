# SPDX-License-Identifier: Apache-2.0
"""Rahmen für KAIZEN-Programme im Browser: Webseite und Rasterspiel (ADR-0424).

Owner 2026-09-25: 'paar beispiel programme in kiz zb idealerweise eine kleine
website, in javascript game, noch ein snake'.

Das Ziel `html` führt ein Programm einmal aus und zeigt seine Zahlen. Die
beiden Rahmen hier machen aus den Ausgaben etwas Sichtbares -- das Programm
bleibt dabei unverändert KAIZEN, übersetzt nach JavaScript (BigInt, exakt wie
die VM):

* `webseite` -- die Ausgaben sind die Zeichen einer HTML-Seite (je Wert ein
  Unicode-Zeichen). Die Seite erscheint in einem Sandbox-Rahmen ohne Skripte:
  was ein Programm ausgibt, kann nichts ausführen.
* `spiel` -- das Programm ist die Spiellogik und läuft je Takt einmal. Der
  Rahmen liest die Tastatur, zeichnet das Raster und reicht den Zustand in den
  nächsten Takt weiter. Das Protokoll steht in `zenith.kaizen.beispiele`.

Beide Seiten sind eigenständige Dateien ohne CDN und ohne Netz.
"""
from __future__ import annotations


def _titel(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def compile_bitcode_to_webseite(bitcode: bytes, *, title: str = "KAIZEN-Webseite") -> str:
    from .targets import compile_bitcode_to_javascript

    js = compile_bitcode_to_javascript(bitcode, export=False)
    return f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<title>{_titel(title)}</title>
<style>
  html, body {{ margin: 0; height: 100%; background: #05070d; color: #dfe8ff; font-family: system-ui, sans-serif; }}
  .kopf {{ padding: .5rem 1rem; font-size: .85rem; opacity: .75; border-bottom: 1px solid #1d2c44; }}
  iframe {{ border: 0; width: 100%; height: calc(100% - 2.4rem); background: #fff; }}
</style>
<div class="kopf" id="kopf">Diese Seite schreibt ein KAIZEN-Programm: jede Ausgabe ist ein Zeichen.</div>
<iframe id="seite" sandbox title="{_titel(title)}"></iframe>
<script>
{js}
try {{
  const res = kaizenProgram([]);
  document.getElementById('seite').srcdoc = res.output.map((c) => String.fromCodePoint(Number(c))).join('');
  document.getElementById('kopf').textContent += ' ' + res.output.length + ' Zeichen, ' + res.steps + ' Schritte.';
}} catch (error) {{
  document.getElementById('kopf').textContent = 'Fehler: ' + error.message;
}}
</script>
</html>
"""


def compile_bitcode_to_spiel(bitcode: bytes, *, title: str = "KAIZEN-Spiel", takt_ms: int = 150,
                             zelle: int = 24) -> str:
    from .targets import compile_bitcode_to_javascript

    js = compile_bitcode_to_javascript(bitcode, export=False)
    takt_ms = max(30, min(2000, int(takt_ms)))
    zelle = max(6, min(64, int(zelle)))
    return f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<title>{_titel(title)}</title>
<style>
  body {{ margin: 0; min-height: 100vh; background: #05070d; color: #dfe8ff; font-family: ui-monospace, Consolas, monospace;
         display: flex; flex-direction: column; align-items: center; padding: 1.2rem; box-sizing: border-box; }}
  h1 {{ font-size: 1.1rem; letter-spacing: .12em; color: #ff4fb8; margin: .2rem 0; }}
  .hinweis {{ opacity: .65; font-size: .8rem; margin: .2rem 0 .6rem; text-align: center; }}
  canvas {{ image-rendering: pixelated; border: 1px solid #1d2c44; background: #0b1120; }}
  #stand {{ margin-top: .5rem; font-size: .85rem; }}
</style>
<h1>{_titel(title)}</h1>
<p class="hinweis">Die Spiellogik ist ein KAIZEN-Programm und läuft je Takt einmal.<br>
Pfeiltasten oder WASD · Leertaste: Aktion / neu · P: Pause</p>
<canvas id="feld" width="{zelle}" height="{zelle}"></canvas>
<p id="stand">Punkte 0</p>
<script>
{js}
const FARBEN = ['#0b1120', '#9dff7a', '#3ecf5a', '#ff4f5e', '#ff9f1c', '#3fd4ff', '#c77dff', '#f5d547'];
const TASTEN = {{ ArrowUp: 1, w: 1, W: 1, ArrowRight: 2, d: 2, D: 2, ArrowDown: 3, s: 3, S: 3,
                 ArrowLeft: 4, a: 4, A: 4, ' ': 5 }};
const G = {zelle};
const feld = document.getElementById('feld'), ctx = feld.getContext('2d'), stand = document.getElementById('stand');
let zustand = [], taste = 0, takt = 0, pause = false;
document.addEventListener('keydown', (e) => {{
  if (e.key === 'p' || e.key === 'P') {{ pause = !pause; return; }}
  const t = TASTEN[e.key];
  if (t) {{ taste = t; e.preventDefault(); }}
}});
function schritt() {{
  if (pause) {{ stand.textContent = 'Pause -- P setzt fort'; return; }}
  let res;
  try {{
    res = kaizenProgram([BigInt(taste), BigInt(takt), BigInt(Math.floor(Math.random() * 2147483647)),
                         BigInt(zustand.length), ...zustand]);
  }} catch (error) {{
    stand.textContent = 'Fehler: ' + error.message;
    clearInterval(uhr);
    return;
  }}
  taste = 0;
  takt += 1;
  const o = res.output;
  let i = 0;
  const b = Number(o[i++]), h = Number(o[i++]);
  if (feld.width !== b * G || feld.height !== h * G) {{ feld.width = b * G; feld.height = h * G; }}
  for (let y = 0; y < h; y++) {{
    for (let x = 0; x < b; x++) {{
      ctx.fillStyle = FARBEN[Number(o[i++]) & 7];
      ctx.fillRect(x * G, y * G, G - 1, G - 1);
    }}
  }}
  const punkte = o[i++], status = o[i++], n = Number(o[i++]);
  zustand = o.slice(i, i + n);
  stand.textContent = 'Punkte ' + punkte + (status === 1n ? ' -- vorbei, Leertaste startet neu' : '')
    + ' · Takt ' + takt + ' · ' + res.steps + ' KAIZEN-Schritte';
}}
const uhr = setInterval(schritt, {takt_ms});
schritt();
</script>
</html>
"""


# -- Konsole (ADR-0425, Owner 2026-09-25: 'im VCA ein kiz das in natives exe tictactoeinfinite') -------
# Protokoll: Eingaben je Runde eingabe, runde, zufall, n, zustand[n]; Ausgaben zeichen…, -1, status
# (0 weiter, 1 Ende), n, zustand[n]. Der Rahmen zeigt die Zeichen, liest die nächste Zahl und reicht den
# Zustand in die nächste Runde weiter -- im Browser (`konsole`) oder als native EXE (`konsole_c`).

def compile_bitcode_to_konsole(bitcode: bytes, *, title: str = "KAIZEN-Konsole") -> str:
    from .targets import compile_bitcode_to_javascript

    js = compile_bitcode_to_javascript(bitcode, export=False)
    return f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<title>{_titel(title)}</title>
<style>
  body {{ margin: 0; min-height: 100vh; background: #05070d; color: #dfe8ff; font-family: ui-monospace, Consolas, monospace;
         display: flex; flex-direction: column; align-items: center; padding: 1.2rem; box-sizing: border-box; }}
  h1 {{ font-size: 1.1rem; letter-spacing: .12em; color: #ff4fb8; margin: .2rem 0 .8rem; }}
  pre {{ width: min(46rem, 100%); min-height: 24rem; max-height: 70vh; overflow-y: auto; margin: 0; padding: .8rem;
        background: #0b1120; border: 1px solid #1d2c44; white-space: pre-wrap; }}
  form {{ width: min(46rem, 100%); display: flex; gap: .5rem; margin-top: .5rem; }}
  input {{ flex: 1; font: inherit; padding: .4rem .6rem; background: #0b1120; color: #dfe8ff; border: 1px solid #1d2c44; }}
  button {{ font: inherit; padding: .4rem 1rem; background: transparent; color: #ff4fb8; border: 1px solid #ff4fb8; }}
</style>
<h1>{_titel(title)}</h1>
<pre id="ausgabe"></pre>
<form id="form"><input id="eingabe" autocomplete="off" autofocus inputmode="numeric"><button>Eingabe</button></form>
<script>
{js}
const ausgabe = document.getElementById('ausgabe'), feld = document.getElementById('eingabe');
let zustand = [], runde = 0, ende = false;
function lauf(eingabe) {{
  let res;
  try {{
    res = kaizenProgram([BigInt(eingabe), BigInt(runde), BigInt(Math.floor(Math.random() * 2147483647)),
                         BigInt(zustand.length), ...zustand]);
  }} catch (error) {{
    ausgabe.textContent += '\\nFehler: ' + error.message;
    ende = true;
    return;
  }}
  const o = res.output;
  const k = o.findIndex((c) => c < 0n);
  if (k < 0) {{ ausgabe.textContent += '\\nFehler: Ausgabe ohne Rundenende'; ende = true; return; }}
  ausgabe.textContent += o.slice(0, k).map((c) => String.fromCodePoint(Number(c))).join('');
  const n = Number(o[k + 2]);
  zustand = o.slice(k + 3, k + 3 + n);
  ende = o[k + 1] !== 0n;
  runde += 1;
  ausgabe.scrollTop = ausgabe.scrollHeight;
  if (ende) {{ feld.disabled = true; ausgabe.textContent += '\\n(Ende)'; }}
}}
document.getElementById('form').addEventListener('submit', (ev) => {{
  ev.preventDefault();
  if (ende) return;
  const text = feld.value.trim();
  ausgabe.textContent += text + '\\n';
  feld.value = '';
  lauf(/^-?\\d+$/.test(text) ? text : '0');
}});
lauf('0');
</script>
</html>
"""


def compile_bitcode_to_konsole_c(bitcode: bytes, *, max_steps: int = 100_000_000) -> str:
    """Bitcode -> C99 mit einer Konsolen-Schleife als `main` -- daraus baut `binaries.build_binary`
    eine native EXE. Unter Windows stellt sie die Konsole auf UTF-8 (Umlaute); am Ende wartet sie auf
    Enter, damit ein Doppelklick-Fenster nicht sofort verschwindet."""
    from .targets import compile_bitcode_to_c

    c = compile_bitcode_to_c(bitcode, with_main=False)
    return c + f"""
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif
#include <time.h>

static void kz_zeichen(int64_t c) {{
    if (c < 0x80) {{ putchar((int)c); }}
    else if (c < 0x800) {{ putchar(0xC0 | (int)(c >> 6)); putchar(0x80 | (int)(c & 0x3F)); }}
    else if (c < 0x10000) {{ putchar(0xE0 | (int)(c >> 12)); putchar(0x80 | (int)((c >> 6) & 0x3F));
                             putchar(0x80 | (int)(c & 0x3F)); }}
    else {{ putchar(0xF0 | (int)(c >> 18)); putchar(0x80 | (int)((c >> 12) & 0x3F));
           putchar(0x80 | (int)((c >> 6) & 0x3F)); putchar(0x80 | (int)(c & 0x3F)); }}
}}

static void kz_warten(void) {{
    char rest[8];
    printf("\\n(Enter schliesst das Fenster)");
    fflush(stdout);
    if (fgets(rest, sizeof rest, stdin) == NULL) return;
}}

int main(void) {{
    static kz_state s;
    static int64_t eingaben[4 + KZ_STACK];
    static int64_t zustand[KZ_STACK];
    int64_t n = 0, runde = 0, eingabe = 0;
    char zeile[256];
    int i, k;
#ifdef _WIN32
    SetConsoleOutputCP(65001);
    SetConsoleCP(65001);
#endif
    srand((unsigned)time(NULL));
    for (;;) {{
        memset(&s, 0, sizeof(s));
        s.max_steps = {int(max_steps)}L;
        eingaben[0] = eingabe;
        eingaben[1] = runde;
        eingaben[2] = ((int64_t)rand() << 15) ^ (int64_t)rand();
        eingaben[3] = n;
        for (i = 0; i < n; i++) eingaben[4 + i] = zustand[i];
        s.inputs = eingaben;
        s.inputc = (int)(4 + n);
        kaizen_program_run(&s);
        if (s.error) {{ fprintf(stderr, "\\nkaizen: %s\\n", s.error); kz_warten(); return 1; }}
        for (i = 0; i < s.outc && s.out[i] >= 0; i++) kz_zeichen(s.out[i]);
        if (i + 2 >= s.outc) {{ fprintf(stderr, "\\nkaizen: Ausgabe ohne Rundenende\\n"); kz_warten(); return 1; }}
        n = s.out[i + 2];
        if (n < 0 || n > KZ_STACK || i + 3 + n > s.outc) {{
            fprintf(stderr, "\\nkaizen: Zustand passt nicht\\n"); kz_warten(); return 1;
        }}
        for (k = 0; k < n; k++) zustand[k] = s.out[i + 3 + k];
        fflush(stdout);
        if (s.out[i + 1] != 0) {{ kz_warten(); return 0; }}
        if (fgets(zeile, sizeof zeile, stdin) == NULL) return 0;
        eingabe = (int64_t)strtoll(zeile, NULL, 10);
        runde++;
    }}
}}
"""



def compile_bitcode_to_einzellauf_c(bitcode: bytes, *, max_steps: int = 50_000_000, ausgabe: str = "auto") -> str:
    """C175 (Owner 2026-09-28: 'bei den vca zielformaten fehlt mir exe binary'): ein Lauf mit den Zahlen der
    Kommandozeile als `main` -- dieselbe Ausgaberegel wie das Python-Skript: sind alle Ausgaben Zeichen, Text (UTF-8),
    sonst je Zeile eine Zahl. Vorher druckte die EXE auch Textprogramme als Zahlen ('49, 10, 50 …' statt '1, 2, Fizz').
    `ausgabe` wie `compile_bitcode_to_python_skript`."""
    from .targets import compile_bitcode_to_c

    bedingung = _AUSGABE_C[_ausgabeart(ausgabe)]

    c = compile_bitcode_to_c(bitcode, with_main=False)
    return c + f"""
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

static void kz_zeichen(int64_t c) {{
    if (c < 0x80) {{ putchar((int)c); }}
    else if (c < 0x800) {{ putchar(0xC0 | (int)(c >> 6)); putchar(0x80 | (int)(c & 0x3F)); }}
    else if (c < 0x10000) {{ putchar(0xE0 | (int)(c >> 12)); putchar(0x80 | (int)((c >> 6) & 0x3F));
                             putchar(0x80 | (int)(c & 0x3F)); }}
    else {{ putchar(0xF0 | (int)(c >> 18)); putchar(0x80 | (int)((c >> 12) & 0x3F));
           putchar(0x80 | (int)((c >> 6) & 0x3F)); putchar(0x80 | (int)(c & 0x3F)); }}
}}

int main(int argc, char **argv) {{
    static kz_state s;
    static int64_t eingaben[KZ_STACK];
    int i, text = 1;
#ifdef _WIN32
    SetConsoleOutputCP(65001);
#endif
    memset(&s, 0, sizeof(s));
    s.max_steps = {int(max_steps)}L;
    for (i = 1; i < argc && i - 1 < KZ_STACK; i++) eingaben[i - 1] = (int64_t)strtoll(argv[i], NULL, 10);
    s.inputs = eingaben;
    s.inputc = argc - 1 < KZ_STACK ? argc - 1 : KZ_STACK;
    kaizen_program_run(&s);
    if (s.error) {{ fprintf(stderr, "kaizen: %s\\n", s.error); return 1; }}
    for (i = 0; i < s.outc; i++) {{
        int64_t c = s.out[i];
        if (!(c == 9 || c == 10 || c == 13 || (c >= 32 && c <= 0x10FFFF))) {{ text = 0; break; }}
    }}
    /* eine einzelne Ausgabe ist immer eine Zahl (werkstatt._als_text, 01.11.2026: 42 druckte '*') */
    if ({bedingung}) {{ for (i = 0; i < s.outc; i++) kz_zeichen(s.out[i]); }}
    else {{ for (i = 0; i < s.outc; i++) printf("%lld\\n", (long long)s.out[i]); }}
    return 0;
}}
"""


#: Ausgabeart der Skript- und EXE-Ziele (C780, 01.11.2026): 'auto' rät wie bisher (ab zwei Ausgaben, alle Zeichen: Text),
#: 'zahlen' druckt immer eine Zahl je Zeile, 'text' druckt Zeichen, sobald alle Ausgaben Zeichen sind. Der Entwurf des Kerns
#: weiß, was er erzeugt: eine Folge 50 51 52 kam unter 'auto' als '234' heraus
AUSGABEARTEN = ("auto", "zahlen", "text")
_AUSGABE_PY = {"auto": "len(ausgabe) >= 2 and all(", "zahlen": None, "text": "all("}
_AUSGABE_C = {"auto": "s.outc > 1 && text", "zahlen": "0", "text": "text"}


def _ausgabeart(ausgabe: str) -> str:
    if ausgabe not in AUSGABEARTEN:
        raise ValueError(f"Ausgabeart {ausgabe!r} unbekannt; bekannt: {', '.join(AUSGABEARTEN)}")
    return ausgabe


def compile_bitcode_to_python_skript(bitcode: bytes, *, ausgabe: str = "auto") -> str:
    """ADR-0425 (Owner 2026-09-25: 'ein python labyrinth'): das Python-Ziel als Skript -- die
    Funktion aus `compile_bitcode_to_python` plus ein Aufruf mit den Zahlen der Kommandozeile.
    Sind alle Ausgaben Zeichen, druckt es Text, sonst je Zeile eine Zahl (`ausgabe`: auto, zahlen, text)."""
    from .bitcode import compile_bitcode_to_python

    bedingung = _AUSGABE_PY[_ausgabeart(ausgabe)]
    if bedingung is None:
        druck = """    print("\\n".join(str(c) for c in ausgabe))
"""
    else:
        druck = f"""    if {bedingung}isinstance(c, int) and (c in (9, 10, 13) or 32 <= c <= 0x10FFFF) for c in ausgabe):
        print("".join(chr(c) for c in ausgabe), end="")
    else:
        print("\\n".join(str(c) for c in ausgabe))
"""

    return ('#!/usr/bin/env python3\n"""Erzeugt aus einem KAIZEN-Programm (.kiz). Aufruf: python <datei>.py [Zahlen ...]"""\n'
            + compile_bitcode_to_python(bitcode) + """

if __name__ == "__main__":
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    ergebnis = kaizen_program([int(a) for a in sys.argv[1:]], max_steps=50_000_000)
    ausgabe = ergebnis["output"] if isinstance(ergebnis, dict) else ergebnis[0]
""" + druck)


# -- Leinwand (ADR-0443, Owner 2026-09-26: 'Arkanoid Style aber im neuen Format', 'Tower defense') -------
# Protokoll je Bild: Eingaben taste, maus_x, maus_y, klick, takt, zufall, n, zustand[n]; Ausgaben Zeichenbefehle
# (Code und Werte, Tabelle `struktur.ZEICHNEN`), 0, punkte, status (0 läuft, 1 vorbei), n, zustand[n].
# Farben 0xRRGGBB; ein Byte darüber ist die Durchsichtigkeit (0 deckend, 255 unsichtbar). Winkel in Zehntelgrad.

def compile_bitcode_to_leinwand(bitcode: bytes, *, title: str = "KAIZEN-Leinwand", takt_ms: int = 33,
                                max_steps: int = 4_000_000) -> str:
    from .targets import compile_bitcode_to_javascript

    js = compile_bitcode_to_javascript(bitcode, export=False)
    takt_ms = max(15, min(1000, int(takt_ms)))
    return f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_titel(title)}</title>
<style>
  body {{ margin: 0; min-height: 100vh; background: #05070d; color: #dfe8ff; font-family: ui-monospace, Consolas, monospace;
         display: flex; flex-direction: column; align-items: center; padding: 1rem; box-sizing: border-box; }}
  h1 {{ font-size: 1.1rem; letter-spacing: .12em; color: #ff4fb8; margin: .2rem 0; }}
  .hinweis {{ opacity: .65; font-size: .8rem; margin: .2rem 0 .6rem; text-align: center; }}
  canvas {{ max-width: 100%; height: auto; border: 1px solid #1d2c44; background: #0b1120; touch-action: none;
           cursor: crosshair; }}
  #stand {{ margin-top: .5rem; font-size: .85rem; min-height: 1.2em; text-align: center; }}
</style>
<h1>{_titel(title)}</h1>
<p class="hinweis">Die Spiellogik ist ein KAIZEN-Programm und rechnet jedes Bild neu.<br>
Maus/Finger, Pfeiltasten oder WASD · Leertaste: Start / Aktion · P: Pause</p>
<canvas id="feld" width="640" height="480"></canvas>
<p id="stand"></p>
<script>
{js}
const feld = document.getElementById('feld'), ctx = feld.getContext('2d'), stand = document.getElementById('stand');
const TASTEN = {{ ArrowUp: 1, w: 1, W: 1, ArrowRight: 2, d: 2, D: 2, ArrowDown: 3, s: 3, S: 3,
                 ArrowLeft: 4, a: 4, A: 4, ' ': 5, Enter: 6 }};
let zustand = [], takt = 0, pause = false, vorbei = false, klick = 0, mx = 0, my = 0, einmal = 0;
const gehalten = [];
document.addEventListener('keydown', (e) => {{
  if (e.key === 'p' || e.key === 'P') {{ pause = !pause; return; }}
  const t = TASTEN[e.key];
  if (!t) return;
  e.preventDefault();
  if (t >= 5) einmal = t; else if (!gehalten.includes(t)) gehalten.push(t);
}});
document.addEventListener('keyup', (e) => {{
  const t = TASTEN[e.key], i = gehalten.indexOf(t);
  if (i >= 0) gehalten.splice(i, 1);
}});
function lage(e) {{
  const r = feld.getBoundingClientRect(), p = e.touches ? e.touches[0] : e;
  if (!p) return;
  mx = Math.round((p.clientX - r.left) * feld.width / r.width);
  my = Math.round((p.clientY - r.top) * feld.height / r.height);
}}
feld.addEventListener('mousemove', lage);
feld.addEventListener('mousedown', (e) => {{ lage(e); klick = e.button === 2 ? 2 : 1; }});
feld.addEventListener('contextmenu', (e) => e.preventDefault());
feld.addEventListener('touchstart', (e) => {{ lage(e); klick = 1; e.preventDefault(); }}, {{ passive: false }});
feld.addEventListener('touchmove', (e) => {{ lage(e); e.preventDefault(); }}, {{ passive: false }});
function farbe(f) {{
  const n = Number(f), t = Math.floor(n / 16777216) & 255, rgb = n % 16777216;
  const hex = '#' + rgb.toString(16).padStart(6, '0');
  return t ? hex + (255 - t).toString(16).padStart(2, '0') : hex;
}}
function glanz(f) {{ ctx.shadowColor = farbe(f); ctx.shadowBlur = 10; }}
function zeichnen(o) {{
  let i = 0;
  ctx.shadowBlur = 0;
  while (i < o.length && o[i] !== 0n) {{
    const c = Number(o[i++]);
    const w = (k) => Number(o[i + k]);
    if (c === 1) {{
      if (feld.width !== w(0) || feld.height !== w(1)) {{ feld.width = w(0); feld.height = w(1); }}
      ctx.fillStyle = farbe(o[i + 2]); ctx.fillRect(0, 0, feld.width, feld.height); i += 3;
    }} else if (c === 2) {{
      ctx.fillStyle = farbe(o[i + 4]); ctx.fillRect(w(0), w(1), w(2), w(3)); i += 5;
    }} else if (c === 3) {{
      glanz(o[i + 3]); ctx.fillStyle = farbe(o[i + 3]); ctx.beginPath(); ctx.arc(w(0), w(1), Math.max(0, w(2)), 0, 7);
      ctx.fill(); ctx.shadowBlur = 0; i += 4;
    }} else if (c === 4) {{
      glanz(o[i + 4]); ctx.strokeStyle = farbe(o[i + 4]); ctx.lineWidth = w(3); ctx.beginPath();
      ctx.arc(w(0), w(1), Math.max(0, w(2)), 0, 7); ctx.stroke(); ctx.shadowBlur = 0; i += 5;
    }} else if (c === 5) {{
      glanz(o[i + 5]); ctx.strokeStyle = farbe(o[i + 5]); ctx.lineWidth = w(4); ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(w(0), w(1)); ctx.lineTo(w(2), w(3)); ctx.stroke(); ctx.shadowBlur = 0; i += 6;
    }} else if (c === 6) {{
      const a = w(4) * Math.PI / 1800, b = w(5) * Math.PI / 1800;
      glanz(o[i + 6]); ctx.fillStyle = farbe(o[i + 6]); ctx.beginPath();
      ctx.arc(w(0), w(1), w(3), a, b); ctx.arc(w(0), w(1), Math.max(0, w(2)), b, a, true); ctx.closePath();
      ctx.fill(); ctx.shadowBlur = 0; i += 7;
    }} else if (c === 7) {{
      const n = w(4), text = o.slice(i + 5, i + 5 + n).map((z) => String.fromCodePoint(Number(z))).join('');
      ctx.fillStyle = farbe(o[i + 3]); ctx.font = 'bold ' + w(2) + 'px ui-monospace, Consolas, monospace';
      ctx.textBaseline = 'top'; ctx.fillText(text, w(0), w(1)); i += 5 + n;
    }} else if (c === 8) {{
      ctx.fillStyle = farbe(o[i + 3]); ctx.font = 'bold ' + w(2) + 'px ui-monospace, Consolas, monospace';
      ctx.textBaseline = 'top'; ctx.fillText(String(o[i + 4]), w(0), w(1)); i += 5;
    }} else {{
      throw new Error('unbekannter Zeichenbefehl ' + c);
    }}
  }}
  return i;
}}
let uhr = null;
function bild() {{
  if (pause) {{ stand.textContent = 'Pause -- P setzt fort'; return; }}
  const taste = einmal || gehalten[gehalten.length - 1] || 0;
  if (vorbei && taste === 5) {{ zustand = []; vorbei = false; takt = 0; }}
  if (vorbei) return;
  const t0 = performance.now();
  let res, i;
  try {{
    res = kaizenProgram([BigInt(taste), BigInt(mx), BigInt(my), BigInt(klick), BigInt(takt),
                         BigInt(Math.floor(Math.random() * 2147483647)), BigInt(zustand.length), ...zustand],
                        {int(max_steps)});
    i = zeichnen(res.output);
  }} catch (error) {{
    stand.textContent = 'Fehler: ' + error.message;
    clearInterval(uhr);
    return;
  }}
  einmal = 0; klick = 0; takt += 1;
  const o = res.output, punkte = o[i + 1], status = o[i + 2], n = Number(o[i + 3]);
  zustand = o.slice(i + 4, i + 4 + n);
  vorbei = status === 1n;
  stand.textContent = 'Punkte ' + punkte + (vorbei ? ' -- vorbei, Leertaste startet neu' : '')
    + ' · ' + res.steps + ' KAIZEN-Schritte · ' + (performance.now() - t0).toFixed(1) + ' ms';
}}
uhr = setInterval(bild, {takt_ms});
bild();
</script>
</html>
"""


# -- Dialog (ADR-0443, Owner 2026-09-26: 'Ein Eingabeformular das multitarget fähig ist') --------------------
# Wie die Konsole, aber die Eingabe ist eine Textzeile: Eingaben runde, zufall, länge, zeichen[länge], n,
# zustand[n]; Ausgaben zeichen…, -1, status (0 weiter, 1 Ende), n, zustand[n]. Dasselbe Programm läuft im
# Browser (`dialog`), als native EXE (`dialog_c`) und als Python-Skript (`dialog_python`).

def compile_bitcode_to_dialog(bitcode: bytes, *, title: str = "KAIZEN-Dialog") -> str:
    from .targets import compile_bitcode_to_javascript

    js = compile_bitcode_to_javascript(bitcode, export=False)
    return f"""<!doctype html>
<html lang="de">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_titel(title)}</title>
<style>
  body {{ margin: 0; min-height: 100vh; background: #05070d; color: #dfe8ff; font-family: ui-monospace, Consolas, monospace;
         display: flex; flex-direction: column; align-items: center; padding: 1.2rem; box-sizing: border-box; }}
  h1 {{ font-size: 1.1rem; letter-spacing: .12em; color: #ff4fb8; margin: .2rem 0 .8rem; }}
  pre {{ width: min(46rem, 100%); min-height: 24rem; max-height: 70vh; overflow-y: auto; margin: 0; padding: .8rem;
        background: #0b1120; border: 1px solid #1d2c44; white-space: pre-wrap; box-sizing: border-box; }}
  form {{ width: min(46rem, 100%); display: flex; gap: .5rem; margin-top: .5rem; }}
  input {{ flex: 1; min-width: 0; font: inherit; padding: .4rem .6rem; background: #0b1120; color: #dfe8ff;
          border: 1px solid #1d2c44; }}
  button {{ font: inherit; padding: .4rem 1rem; background: transparent; color: #ff4fb8; border: 1px solid #ff4fb8; }}
  .hinweis {{ opacity: .6; font-size: .78rem; margin-top: .5rem; }}
</style>
<h1>{_titel(title)}</h1>
<pre id="ausgabe"></pre>
<form id="form"><input id="eingabe" autocomplete="off" autofocus aria-label="Eingabe"><button>Senden</button></form>
<p class="hinweis">Dasselbe KAIZEN-Programm läuft auch als native EXE und als Python-Skript.</p>
<script>
{js}
const ausgabe = document.getElementById('ausgabe'), feld = document.getElementById('eingabe');
let zustand = [], runde = 0, ende = false;
function lauf(text) {{
  const zeichen = Array.from(text).map((c) => BigInt(c.codePointAt(0))).slice(0, 1024);
  let res;
  try {{
    res = kaizenProgram([BigInt(runde), BigInt(Math.floor(Math.random() * 2147483647)), BigInt(zeichen.length),
                         ...zeichen, BigInt(zustand.length), ...zustand], 20000000);
  }} catch (error) {{
    ausgabe.textContent += '\\nFehler: ' + error.message;
    ende = true;
    return;
  }}
  const o = res.output, k = o.findIndex((c) => c < 0n);
  if (k < 0) {{ ausgabe.textContent += '\\nFehler: Ausgabe ohne Rundenende'; ende = true; return; }}
  ausgabe.textContent += o.slice(0, k).map((c) => String.fromCodePoint(Number(c))).join('');
  const n = Number(o[k + 2]);
  zustand = o.slice(k + 3, k + 3 + n);
  ende = o[k + 1] !== 0n;
  runde += 1;
  ausgabe.scrollTop = ausgabe.scrollHeight;
  if (ende) {{ feld.disabled = true; ausgabe.textContent += '\\n(Ende)'; }}
}}
document.getElementById('form').addEventListener('submit', (ev) => {{
  ev.preventDefault();
  if (ende) return;
  const text = feld.value;
  ausgabe.textContent += text + '\\n';
  feld.value = '';
  lauf(text);
}});
lauf('');
</script>
</html>
"""


def compile_bitcode_to_dialog_c(bitcode: bytes, *, max_steps: int = 100_000_000) -> str:
    """Der Dialog als C99 mit `main` -- eine Zeile lesen, als UTF-8 in Zeichen zerlegen, das Programm rechnen
    lassen, Text zeigen; daraus baut `binaries.build_binary(rahmen='dialog')` eine native EXE."""
    from .targets import compile_bitcode_to_c

    c = compile_bitcode_to_c(bitcode, with_main=False)
    return c + f"""
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif
#include <time.h>

#define KZ_ZEILE 1024

static void kz_zeichen(int64_t c) {{
    if (c < 0x80) {{ putchar((int)c); }}
    else if (c < 0x800) {{ putchar(0xC0 | (int)(c >> 6)); putchar(0x80 | (int)(c & 0x3F)); }}
    else if (c < 0x10000) {{ putchar(0xE0 | (int)(c >> 12)); putchar(0x80 | (int)((c >> 6) & 0x3F));
                             putchar(0x80 | (int)(c & 0x3F)); }}
    else {{ putchar(0xF0 | (int)(c >> 18)); putchar(0x80 | (int)((c >> 12) & 0x3F));
           putchar(0x80 | (int)((c >> 6) & 0x3F)); putchar(0x80 | (int)(c & 0x3F)); }}
}}

/* UTF-8 -> Zeichen; ungültige Bytes werden als Ersatzzeichen U+FFFD gelesen */
static int kz_utf8(const unsigned char *t, int64_t *aus, int max) {{
    int n = 0;
    while (*t && *t != '\\n' && *t != '\\r' && n < max) {{
        int64_t c; int mehr;
        if (*t < 0x80) {{ c = *t; mehr = 0; }}
        else if ((*t & 0xE0) == 0xC0) {{ c = *t & 0x1F; mehr = 1; }}
        else if ((*t & 0xF0) == 0xE0) {{ c = *t & 0x0F; mehr = 2; }}
        else if ((*t & 0xF8) == 0xF0) {{ c = *t & 0x07; mehr = 3; }}
        else {{ c = 0xFFFD; mehr = 0; }}
        t++;
        while (mehr-- > 0) {{
            if ((*t & 0xC0) != 0x80) {{ c = 0xFFFD; break; }}
            c = (c << 6) | (*t & 0x3F); t++;
        }}
        aus[n++] = c;
    }}
    return n;
}}

static void kz_warten(void) {{
    char rest[8];
    printf("\\n(Enter schliesst das Fenster)");
    fflush(stdout);
    if (fgets(rest, sizeof rest, stdin) == NULL) return;
}}

int main(void) {{
    static kz_state s;
    static int64_t eingaben[4 + KZ_ZEILE + KZ_STACK];
    static int64_t zustand[KZ_STACK];
    static int64_t zeichen[KZ_ZEILE];
    static char zeile[4 * KZ_ZEILE + 4];
    int64_t n = 0, runde = 0;
    int i, k, laenge = 0;
#ifdef _WIN32
    SetConsoleOutputCP(65001);
    SetConsoleCP(65001);
#endif
    srand((unsigned)time(NULL));
    for (;;) {{
        memset(&s, 0, sizeof(s));
        s.max_steps = {int(max_steps)}L;
        eingaben[0] = runde;
        eingaben[1] = ((int64_t)rand() << 15) ^ (int64_t)rand();
        eingaben[2] = laenge;
        for (i = 0; i < laenge; i++) eingaben[3 + i] = zeichen[i];
        eingaben[3 + laenge] = n;
        for (i = 0; i < n; i++) eingaben[4 + laenge + i] = zustand[i];
        s.inputs = eingaben;
        s.inputc = (int)(4 + laenge + n);
        kaizen_program_run(&s);
        if (s.error) {{ fprintf(stderr, "\\nkaizen: %s\\n", s.error); kz_warten(); return 1; }}
        for (i = 0; i < s.outc && s.out[i] >= 0; i++) kz_zeichen(s.out[i]);
        if (i + 2 >= s.outc) {{ fprintf(stderr, "\\nkaizen: Ausgabe ohne Rundenende\\n"); kz_warten(); return 1; }}
        n = s.out[i + 2];
        if (n < 0 || n > KZ_STACK || i + 3 + n > s.outc) {{
            fprintf(stderr, "\\nkaizen: Zustand passt nicht\\n"); kz_warten(); return 1;
        }}
        for (k = 0; k < n; k++) zustand[k] = s.out[i + 3 + k];
        fflush(stdout);
        if (s.out[i + 1] != 0) {{ kz_warten(); return 0; }}
        if (fgets(zeile, sizeof zeile, stdin) == NULL) return 0;
        laenge = kz_utf8((const unsigned char *)zeile, zeichen, KZ_ZEILE);
        runde++;
    }}
}}
"""


def compile_bitcode_to_dialog_python(bitcode: bytes) -> str:
    """Der Dialog als Python-Skript: `python formular.py` -- dieselbe Rundenschleife wie Browser und EXE."""
    from .bitcode import compile_bitcode_to_python

    return ('#!/usr/bin/env python3\n"""Erzeugt aus einem KAIZEN-Programm (.kiz): Dialog im Terminal. Aufruf: '
            'python <datei>.py"""\n' + compile_bitcode_to_python(bitcode) + '''


def _ausgabe(ergebnis):
    return ergebnis["output"] if isinstance(ergebnis, dict) else ergebnis[0]


if __name__ == "__main__":
    import random
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    zustand, runde, zeile = [], 0, ""
    while True:
        zeichen = [ord(c) for c in zeile[:1024]]
        o = _ausgabe(kaizen_program([runde, random.randrange(2147483647), len(zeichen), *zeichen, len(zustand),
                                     *zustand], max_steps=100_000_000))
        k = next(i for i, c in enumerate(o) if c < 0)
        print("".join(chr(c) for c in o[:k]), end="", flush=True)
        zustand = o[k + 3:k + 3 + o[k + 2]]
        if o[k + 1] != 0:
            break
        try:
            zeile = input()
        except EOFError:
            break
        runde += 1
''')


def _strukturstrom(bitcode: bytes, eingaben: tuple[int, ...] = ()) -> list[int]:
    """Der Strukturstrom des Programms auf der VM (C794, `zenith.kaizen.seitenstruktur`): `seite` ohne Eingaben, `seite_js`
    mit dem Start (Aktion 0, Zustand 0)."""
    from .werkstatt import MAX_SCHRITTE, ausfuehren

    return [int(w) for w in ausfuehren(bitcode, inputs=list(eingaben), max_steps=MAX_SCHRITTE).output]


def compile_bitcode_to_seite(bitcode: bytes, *, title: str | None = None) -> str:
    """Ziel `seite` (C794): das Programm gibt einen Strukturstrom aus, der Konverter macht daraus statisches HTML. Den Titel
    trägt der Strom selbst; `title` ist nur für die gleiche Signatur wie die übrigen Rahmen da."""
    from .seitenstruktur import html

    return html(_strukturstrom(bitcode))


def compile_bitcode_to_seite_js(bitcode: bytes, *, title: str | None = None) -> str:
    """Ziel `seite_js` (C794): die Seite führt das Programm im Browser aus und baut ihre Struktur aus seinem Strom; Knöpfe
    rufen es mit ihrer Aktionsnummer als Eingabe auf. Der Strom ohne Eingaben wird beim Bau auf der VM geprüft."""
    from .seitenstruktur import START, html_js
    from .targets import compile_bitcode_to_javascript

    return html_js(_strukturstrom(bitcode, START), compile_bitcode_to_javascript(bitcode, export=False))


__all__ = ["compile_bitcode_to_dialog", "compile_bitcode_to_dialog_c", "compile_bitcode_to_dialog_python",
           "compile_bitcode_to_konsole", "compile_bitcode_to_konsole_c", "compile_bitcode_to_leinwand",
           "compile_bitcode_to_python_skript", "compile_bitcode_to_seite", "compile_bitcode_to_seite_js",
           "compile_bitcode_to_spiel", "compile_bitcode_to_webseite"]
