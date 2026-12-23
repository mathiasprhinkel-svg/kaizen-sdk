# SPDX-License-Identifier: Apache-2.0
"""Die KAIZEN-IDE als eigenes Programm: `kaizen ide` startet das Webinterface auf dem eigenen Rechner (Owner 25.10.2026: „Genauso
kaizen, eigenes webinterface/ide dafür und raus aus dem Studio damit.“; 25.11.2026: „wo ist kaizen komplett modularisiert wo ist
das eigene webinterface“).

Nur Standardbibliothek, kein Wirt nötig: die Seite (`webinterface/`) und alle Endpunkte kommen aus diesem Paket. Gelauscht wird
ausschließlich auf 127.0.0.1; es gibt keine Anmeldung und kein Token. Geschützt ist der Dienst gegen fremde Webseiten: der
Host-Kopf muss der eigene sein (DNS-Rebinding), eine Änderung braucht JSON und darf nicht aus einem fremden Ursprung kommen.
Eine bestehende Datei wird nur mit ausdrücklicher Zustimmung der Anfrage überschrieben (`ueberschreiben: true`).

`Ide.antworten` rechnet die Antworten ohne Netz (so auch im Test); `Server` trägt sie über HTTP. Die Formen der Endpunkte
`/v1/kaizen/*` sind die des Wirtsprogramms, damit dieselbe Oberfläche an beiden läuft; was der Wirt liefern müsste (Bibliothek aus
den Funktionen des Wirts, Freigaben), steht mit Grund in der Antwort statt als Fehler.
"""
from __future__ import annotations

import contextvars
import importlib.util
import json
import mimetypes
import os
import re
import socket
import sys
import threading
import urllib.request
import uuid
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import __version__, host
from .werkstatt import UeberschreibenGesperrt

SCHEMA = "kaizen.ide/1"
PROGRAMM = "kaizen-ide"
ADRESSE = "127.0.0.1"
PORT = 8797
MAX_ANFRAGE = 1024 * 1024
UMGEBUNG_ABLAGE = "KAIZEN_ABLAGE"
WEB = Path(__file__).resolve().parent / "webinterface"
_JOBDATEI = re.compile(r"^[A-Za-z0-9_-]{1,80}\.[A-Za-z0-9]{1,5}$")
_WEBNAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.(?:html|css|js|svg|png)$")
#: Seiten der IDE: nur eigene Skripte und Stile, kein fremdes Netz, nicht einbettbar
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
#: aus KAIZEN erzeugte Seiten (Spiele, Websites): eingebettetes Skript in der Sandbox, eigener Ursprung, kein Netz
SEITE_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
             "img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def ablage_vorgabe() -> Path:
    """Ordner der IDE für gespeicherte Programme: `KAIZEN_ABLAGE`, sonst das Benutzerprofil."""
    if os.environ.get(UMGEBUNG_ABLAGE):
        return Path(os.environ[UMGEBUNG_ABLAGE])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "kaizen" / "ide"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "kaizen" / "ide"


@dataclass
class Antwort:
    status: int = 200
    koerper: bytes = b""
    typ: str = "application/json; charset=utf-8"
    csp: str = CSP
    kopf: dict[str, str] = field(default_factory=dict)

    @classmethod
    def json(cls, wert: Any, status: int = 200) -> Antwort:
        return cls(status, json.dumps(wert, ensure_ascii=False, default=str).encode("utf-8"))


class LaeuftSchon(RuntimeError):
    def __init__(self, job_id: str) -> None:
        super().__init__(f"läuft schon: {job_id}")
        self.job_id = job_id


class Laeufe:
    """Hintergrundläufe (EXE-Bau): je Schlüssel nur einer; die Form ist die, die `werkstatt.exe_job_starten` erwartet."""

    HOECHSTENS = 32

    def __init__(self) -> None:
        self._sperre = threading.Lock()
        self._laeufe: dict[str, dict[str, Any]] = {}

    def start_operation(self, art: str, schluessel: str, vorbereiten: Callable[[], Any], rechnen: Callable[[Any], Any]) -> dict[str, Any]:
        with self._sperre:
            for lauf in self._laeufe.values():
                if lauf["state"] == "RUNNING" and (lauf["art"], lauf["schluessel"]) == (art, schluessel):
                    raise LaeuftSchon(lauf["job_id"])
            for alt in [k for k, v in self._laeufe.items() if v["state"] != "RUNNING"][:max(0, len(self._laeufe) - self.HOECHSTENS)]:
                del self._laeufe[alt]
            lauf = {"job_id": uuid.uuid4().hex, "art": art, "schluessel": schluessel, "state": "RUNNING",
                    "started_utc": host.jetzt().isoformat(timespec="seconds"), "result": None, "error": None}
            self._laeufe[lauf["job_id"]] = lauf
        plan = vorbereiten()

        def arbeiten() -> None:
            try:
                lauf["result"] = rechnen(plan)
                lauf["state"] = "DONE"
            except Exception as fehler:  # noqa: BLE001 -- der Grund steht in der Antwort bzw. im Lauf
                lauf["error"] = f"{type(fehler).__name__}: {fehler}"
                lauf["state"] = "FAILED"
            lauf["ended_utc"] = host.jetzt().isoformat(timespec="seconds")

        threading.Thread(target=arbeiten, name=f"KAIZEN-IDE {art} {schluessel}", daemon=True).start()
        return {"job_id": lauf["job_id"]}

    def get(self, job_id: str) -> dict[str, Any]:
        with self._sperre:
            if job_id not in self._laeufe:
                raise ValueError("diesen Lauf gibt es nicht")
            return dict(self._laeufe[job_id])


def _zahl(query: dict[str, list[str]], name: str) -> str:
    return (query.get(name) or [""])[0]


class Ide:
    """Die Antworten der IDE, ohne Netz. `wurzel` ist der Ablageordner; gespeichert wird nur darunter."""

    def __init__(self, wurzel: str | Path | None = None, *, modell: Any = None, sprache: str = "de") -> None:
        self.wurzel = Path(wurzel) if wurzel else ablage_vorgabe()
        self.modell = modell
        self.sprache = sprache
        self.laeufe = Laeufe()
        self.beenden: Callable[[], None] | None = None
        self.seit = host.jetzt().isoformat(timespec="seconds")
        self._matrix: str | None = None
        self._sperre = threading.Lock()

    @property
    def werkstatt(self) -> Path:
        return self.wurzel / "werkstatt"

    # ------------------------------------------------------------------ Verteiler
    def antworten(self, methode: str, pfad: str, query: dict[str, list[str]] | None = None, koerper: Any = None) -> Antwort:
        query = query or {}
        weg = (_GET if methode in ("GET", "HEAD") else _POST).get(pfad)
        if weg is None:
            if methode in ("GET", "HEAD"):
                return self._datei_der_seite(pfad)
            return Antwort.json({"error": "not_found", "message": "diesen Weg gibt es nicht"}, HTTPStatus.NOT_FOUND)
        try:
            if methode not in ("GET", "HEAD"):
                if not isinstance(koerper, dict):
                    raise ValueError("die Anfrage muss ein JSON-Objekt sein")
                return contextvars.copy_context().run(weg, self, koerper)
            return weg(self, query)
        except UeberschreibenGesperrt as fehler:
            return Antwort.json({"error": "bestaetigung", "bestaetigung": True, "message": self._klartext(fehler)}, HTTPStatus.CONFLICT)
        except (ValueError, KeyError) as fehler:
            return Antwort.json({"error": type(fehler).__name__, "message": self._klartext(fehler)}, HTTPStatus.BAD_REQUEST)
        except Exception as fehler:  # noqa: BLE001 -- der Grund steht in der Antwort bzw. im Lauf
            return Antwort.json({"error": type(fehler).__name__, "message": self._klartext(fehler)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    @staticmethod
    def _klartext(fehler: BaseException) -> str:
        text = str(fehler.args[0]) if isinstance(fehler, KeyError) and fehler.args else str(fehler)
        return text.replace("nur mit Owner-Token", "nur mit Bestätigung")

    def _datei_der_seite(self, pfad: str) -> Antwort:
        name = pfad.lstrip("/") or "index.html"
        datei = WEB / name
        if not _WEBNAME.match(name) or not datei.is_file() or datei.is_symlink():
            return Antwort.json({"error": "not_found", "message": "diese Datei gibt es nicht"}, HTTPStatus.NOT_FOUND)
        typ = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8",
               "svg": "image/svg+xml"}.get(name.rsplit(".", 1)[1]) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        return Antwort(200, datei.read_bytes(), typ)

    # ------------------------------------------------------------------ lesen
    def stand(self, _query: dict[str, list[str]]) -> Antwort:
        from .ide_modell import GRUND_AUS
        from .werkstatt import HILFE, ZIELE

        wirt = host.aktuell()
        enthalten = importlib.util.find_spec(".wirt_bibliothek", __package__) is not None
        bibliothek = {"angeschlossen": enthalten and wirt.dienst("quellpfade") is not None, "enthalten": enthalten,
                      "grund": "die Bibliothek aus den Funktionen des Wirts liest dessen Quelltext; ohne den Dienst quellpfade entfällt sie"}
        return Antwort.json({
            "schema": SCHEMA, "programm": PROGRAMM, "version": __version__, "wirt": wirt.kennung, "token": False,
            "zeit": host.jetzt().isoformat(timespec="seconds"), "seit": self.seit, "ablage": str(self.wurzel),
            "python": sys.version.split()[0], "ziele": list(ZIELE), "befehle": list(HILFE),
            "beenden": self.beenden is not None,
            "anschluesse": {"modell": self.modell.stand() if self.modell else {"angeschlossen": False, "grund": GRUND_AUS},
                            "wirt_bibliothek": bibliothek}})

    def beispiele(self, _query: dict[str, list[str]]) -> Antwort:
        from .werkstatt import beispiele_liste

        zustand: dict[str, Any] = {}
        return Antwort.json({"beispiele": beispiele_liste(self.werkstatt, zustand=zustand, altbestand=True), **zustand})

    def wirt_bibliothek(self, _query: dict[str, list[str]]) -> Antwort:
        try:
            from .wirt_bibliothek import laden, stand_und_bauen, zahlen
        except ImportError:                            # das eigenständige Paket führt die Bibliothek des Wirts nicht
            return Antwort.json({"schema": SCHEMA, "vorhanden": False, "zustand": "NICHT_ENTHALTEN",
                                 "grund": "Diese Installation enthält keine Bibliothek aus den Funktionen eines Wirts."})

        ordner = self.wurzel / "wirt-bibliothek"
        if host.aktuell().dienst("quellpfade") is not None:
            return Antwort.json(stand_und_bauen(ordner))
        grund = ("Diese Bibliothek entsteht aus dem Quelltext des Wirts. Ohne dessen Dienst quellpfade wird sie nicht gebaut; Beispiele und eigene "
                 "Programme bleiben davon unberührt.")
        daten = laden(ordner)                          # ein schon gebauter Index wird gelesen, nie neu gebaut
        if daten is None:
            return Antwort.json({"schema": SCHEMA, "vorhanden": False, "zustand": "HOSTDIENST_FEHLT", "grund": grund})
        return Antwort.json({**zahlen(daten), "zustand": "ALTSTAND", "grund": grund, "veraltet": False, "baut": False})

    def zielformat(self, query: dict[str, list[str]]) -> Antwort:
        from .binaries import BUILD_TIMEOUT_S
        from .werkstatt import exe_fehlt, exe_job_starten, zielformat

        name, format_name = _zahl(query, "beispiel"), _zahl(query, "format")
        if exe_fehlt(name, format_name, self.werkstatt):
            try:
                job, neu = exe_job_starten(self.laeufe, name, self.werkstatt)["job_id"], True
            except LaeuftSchon as schon:
                job, neu = schon.job_id, False
            return Antwort.json({"schema": "kaizen.exe-lauf/1", "laeuft": True, "beispiel": name, "format": format_name,
                                 "job_id": job, "neu": neu, "gestartet": self.laeufe.get(job)["started_utc"],
                                 "zeitgrenze_s": BUILD_TIMEOUT_S, "stand_url": "/v1/kaizen/lauf?id=" + job,
                                 "hinweis": "Die EXE wird im Hintergrund gebaut."}, HTTPStatus.ACCEPTED)
        return Antwort.json(zielformat(name, format_name, self.werkstatt))

    def lauf(self, query: dict[str, list[str]]) -> Antwort:
        return Antwort.json(self.laeufe.get(_zahl(query, "id")))

    def ziele(self, query: dict[str, list[str]]) -> Antwort:
        from . import programmierjob as pj

        anfrage = {k: _zahl(query, a) for k, a in (("bitcode_hex", "bitcode"), ("beispiel", "beispiel"), ("instructions", "instructions"))}
        anfrage = {k: v for k, v in anfrage.items() if v}
        if sum(len(v) for v in anfrage.values()) > 200_000:
            raise ValueError("Eingabe zu groß")
        bitcode = pj.bitcode_aus(anfrage)
        return Antwort.json({**pj.ziele(bitcode), "befehlssaetze": pj.befehlssaetze(bitcode)})

    def seite(self, query: dict[str, list[str]]) -> Antwort:
        from .werkstatt import seite

        bitcode = _zahl(query, "bitcode") or None
        if bitcode and len(bitcode) > 200_000:
            raise ValueError("Bitcode zu groß für eine Seite")
        html = seite(beispiel=_zahl(query, "beispiel") or None, bitcode_hex=bitcode, ziel=_zahl(query, "ziel") or None)
        csp = SEITE_CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'") if _zahl(query, "einbetten") == "1" else SEITE_CSP
        return Antwort(200, html.encode("utf-8"), "text/html; charset=utf-8", csp)

    def datei(self, query: dict[str, list[str]]) -> Antwort:
        from .werkstatt import datei

        pfad = datei(_zahl(query, "name"), self.werkstatt)
        return Antwort(200, pfad.read_bytes(), "application/octet-stream",
                       kopf={"Content-Disposition": f'attachment; filename="{pfad.name}"'})

    def jobdatei(self, query: dict[str, list[str]]) -> Antwort:
        """Eine Datei, die der Programmierjob erzeugt hat -- nur einfache Namen, nur aus seinem Ordner, als Anhang."""
        name = _zahl(query, "name")
        pfad = self.wurzel / "programmierjob" / name
        if not _JOBDATEI.match(name) or not pfad.is_file():
            raise ValueError(f"{name} gibt es nicht")
        return Antwort(200, pfad.read_bytes(), "application/octet-stream",
                       kopf={"Content-Disposition": f'attachment; filename="{name}"'})

    def ablage(self, _query: dict[str, list[str]]) -> Antwort:
        """Die gespeicherten Programme: Name, Größe, Zeit, Befehle."""
        from datetime import datetime

        from .bitcode import as_isa, unpack_bitcode

        aus = []
        for pfad in sorted(self.werkstatt.glob("*.kiz")) if self.werkstatt.is_dir() else ():
            eintrag: dict[str, Any] = {"name": pfad.stem, "bytes": pfad.stat().st_size,
                                       "zeit": datetime.fromtimestamp(pfad.stat().st_mtime).astimezone().isoformat(timespec="seconds")}
            try:
                programm = unpack_bitcode(as_isa(pfad.read_bytes()))
                eintrag.update(befehle=len(programm), programm=programm)
            except ValueError as fehler:
                eintrag["fehler"] = str(fehler)
            aus.append(eintrag)
        return Antwort.json({"schema": SCHEMA, "ordner": str(self.werkstatt), "programme": aus})

    def isa(self, query: dict[str, list[str]]) -> Antwort:
        from . import isa_text

        if _zahl(query, "form") == "tabelle":
            return Antwort.json(isa_text.tabelle(self.sprache))
        return Antwort(200, isa_text.kompakt(self.sprache).encode("utf-8"), "text/plain; charset=utf-8")

    def zielmatrix(self, _query: dict[str, list[str]]) -> Antwort:
        from . import zielmatrix

        with self._sperre:
            if self._matrix is None:
                self._matrix = zielmatrix.als_markdown()
        return Antwort(200, self._matrix.encode("utf-8"), "text/plain; charset=utf-8")

    def hilfe(self, _query: dict[str, list[str]]) -> Antwort:
        """Die Hilfe der IDE: Werkstattbefehle, Kommandozeile und Agentenwerkzeuge -- aus den Quellen, nicht von Hand."""
        from . import agentenwerkzeuge, cli
        from .werkstatt import HILFE

        parser = cli.parser_bauen(self.sprache)
        kommandos = [{"name": n, "aliase": a, "zweck": z} for n, a, _p, z in cli.befehle(parser)]
        werkzeuge = [{"name": w["name"], "zweck": w["beschreibung"]} for w in agentenwerkzeuge.beschreibung()["werkzeuge"]]
        # 'knoten' braucht einen Wirt mit Mesh; ohne ihn steht der Befehl nicht in der Hilfe
        befehle = [z for z in HILFE if host.aktuell().dienst("knoten_kiz") is not None or not z.startswith("knoten")]
        return Antwort.json({"schema": SCHEMA, "werkstatt": befehle, "kommandozeile": kommandos, "werkzeuge": werkzeuge,
                             "version": __version__})

    def werkzeuge(self, _query: dict[str, list[str]]) -> Antwort:
        from . import werkzeuge as wz

        liste = wz.liste(self.wurzel)
        for kandidat in liste["kandidaten"]:                      # Freigaben gehören dem Wirt (Governance), nicht der IDE
            kandidat["freigabe_angebot"] = {"freigebbar": False, "grund": "Freigaben gibt nur der Wirt (Governance)"}
        return Antwort.json({"schema": "kaizen.kiz-werkzeuge.liste/1", **liste})

    def hervorhebung_sprachen(self, _query: dict[str, list[str]]) -> Antwort:
        from .ide_text import sprachen

        return Antwort.json(sprachen())

    # ------------------------------------------------------------------ rechnen und ablegen
    def werkstatt_auftrag(self, k: dict[str, Any]) -> Antwort:
        from . import werkstatt as ws

        ws.UEBERSCHREIBEN.set(k.get("ueberschreiben") is True)
        if "auftrag" in k:
            programm = k.get("programm") or []
            if not isinstance(programm, list):
                raise ValueError("'programm' muss eine Liste sein")
            ergebnis = ws.auftrag(str(k.get("auftrag", ""))[:4000], [str(i) for i in programm][:4096], ablage=self.werkstatt)
        else:
            ergebnis = ws.bearbeiten(k, ablage=self.werkstatt)
        if ergebnis.get("programm"):
            try:
                from .aufschluesselung import aufschluesseln

                ergebnis["aufschluesselung"] = aufschluesseln([str(i) for i in ergebnis["programm"]])
            except Exception:  # noqa: BLE001 -- der Grund steht in der Antwort bzw. im Lauf
                ergebnis["aufschluesselung"] = None
        return Antwort.json(ergebnis)

    def job(self, k: dict[str, Any]) -> Antwort:
        """Programmierjob: Auftrag in Worten mit Testfällen (oder fertige Folge) -> Bitcode, VM-Prüfung, Ziel."""
        from . import programmierjob as pj
        from . import werkstatt as ws

        ws.UEBERSCHREIBEN.set(k.get("ueberschreiben") is True)
        k = {n: w for n, w in k.items() if n not in ("ueberschreiben", "mit_modell")} | (
            {"testfaelle": pj.testfaelle_aus_text(k["testfaelle"])} if isinstance(k.get("testfaelle"), str) else {})
        in_worten = bool({"zweck", "vorschlag", "herkunft"} & set(k))
        if in_worten:
            k.setdefault("herkunft", {"autor": "KAIZEN-IDE"})
        rechnen = pj.agent73_job if in_worten else pj.job
        ablage = self.wurzel / "programmierjob"
        ergebnis = rechnen(k, ablage=ablage, root=self.wurzel)
        from .ide_modell import GRUND_AUS, ModellFehler

        if in_worten:
            if self.modell is None:
                ergebnis["anschluss"] = {"angeschlossen": False, "grund": GRUND_AUS}
            elif ergebnis.get("urteil") == "KEIN_KIZ_WEG":
                try:
                    folge = self.modell.vorschlag(str(k.get("zweck") or ""), k.get("testfaelle") or [],
                                                  grund=str(ergebnis.get("entwurf_grund") or ""))
                    ergebnis = rechnen({**k, "vorschlag": folge, "herkunft": {"autor": "modell", "modell": self.modell.name}},
                                       ablage=ablage, root=self.wurzel)
                    ergebnis["anschluss"] = self.modell.stand()
                except ModellFehler as fehler:
                    ergebnis["anschluss"] = {"angeschlossen": True, "fehler": str(fehler)}
            else:
                ergebnis["anschluss"] = {**self.modell.stand(), "hinweis": "nicht gefragt: der eigene Entwurf trug"}
        return Antwort.json(ergebnis)

    def pruefen(self, k: dict[str, Any]) -> Antwort:
        from .verifier import verify_bitcode
        from .werkstatt import erweitert, packen

        programm = k.get("programm")
        if not isinstance(programm, list) or not programm:
            raise ValueError("'programm' muss eine nicht leere Liste von Instruktionen sein")
        bitcode = packen([str(i) for i in programm][:4096])
        if erweitert(bitcode):
            return Antwort.json({"ok": None, "grund": "der Prüfer beweist Grundbefehle; dieses Programm benutzt erweiterte Befehle"})
        return Antwort.json(verify_bitcode(bitcode, unroll=min(int(k.get("unroll") or 32), 256), use_z3=k.get("z3") is not False).as_dict())

    def exe_abbrechen(self, k: dict[str, Any]) -> Antwort:
        from .werkstatt import exe_abbrechen

        name = str(k.get("beispiel", "")).strip()
        return Antwort.json({"beispiel": name, "abgebrochen": exe_abbrechen(name)})

    def hervorhebung(self, k: dict[str, Any]) -> Antwort:
        from .ide_text import hervorheben

        return Antwort.json(hervorheben(str(k.get("text", "")), k.get("sprache")))

    def programm_beenden(self, _k: dict[str, Any]) -> Antwort:
        if self.beenden is None:
            raise ValueError("diese IDE lässt sich nicht von der Seite aus beenden")
        threading.Timer(0.3, self.beenden).start()
        return Antwort.json({"beendet": True, "programm": PROGRAMM})


_GET: dict[str, Callable[[Ide, dict[str, list[str]]], Antwort]] = {
    "/v1/kaizen/stand": Ide.stand, "/v1/kaizen/beispiele": Ide.beispiele, "/v1/kaizen/wirt-bibliothek": Ide.wirt_bibliothek,
    "/v1/kaizen/zielformat": Ide.zielformat, "/v1/kaizen/lauf": Ide.lauf, "/v1/kaizen/ziele": Ide.ziele, "/v1/kaizen/seite": Ide.seite,
    "/v1/kaizen/datei": Ide.datei, "/v1/kaizen/ablage": Ide.ablage, "/v1/kaizen/jobdatei": Ide.jobdatei, "/v1/kaizen/isa": Ide.isa, "/v1/kaizen/zielmatrix": Ide.zielmatrix,
    "/v1/kaizen/hilfe": Ide.hilfe, "/v1/kiz/werkzeuge": Ide.werkzeuge, "/v1/text/hervorhebung": Ide.hervorhebung_sprachen,
}
_POST: dict[str, Callable[[Ide, dict[str, Any]], Antwort]] = {
    "/v1/kaizen/werkstatt": Ide.werkstatt_auftrag, "/v1/kaizen/job": Ide.job, "/v1/kaizen/pruefen": Ide.pruefen,
    "/v1/kaizen/exe-abbrechen": Ide.exe_abbrechen, "/v1/text/hervorhebung": Ide.hervorhebung, "/v1/kaizen/beenden": Ide.programm_beenden,
}


def endpunkte() -> dict[str, list[str]]:
    """Die Endpunkte der IDE (für Doku und Vertragstest)."""
    return {"GET": sorted(_GET), "POST": sorted(_POST)}


# ---------------------------------------------------------------------- HTTP
class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"          # unter Windows hieße das: zwei Programme auf demselben Port

    def __init__(self, ide: Ide, port: int = PORT) -> None:
        self.ide = ide
        super().__init__((ADRESSE, port), _Anfrage)
        ide.beenden = self.anhalten

    @property
    def url(self) -> str:
        return f"http://{ADRESSE}:{self.server_address[1]}/"

    def anhalten(self) -> None:
        threading.Thread(target=self.shutdown, name="KAIZEN-IDE beenden", daemon=True).start()

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Ein abgebrochener Abruf des Browsers ist kein Fehler des Programms."""
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


class _Anfrage(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"
    server_version = "KAIZEN-IDE"
    sys_version = ""
    timeout = 120

    def log_message(self, format: str, *args: Any) -> None:
        """Keine Zugriffszeilen: die IDE hat einen Nutzer, ihre Meldungen stehen in der Seite."""

    def _senden(self, a: Antwort) -> None:
        self.send_response(int(a.status))
        for name, wert in {"Content-Type": a.typ, "Content-Length": str(len(a.koerper)), "Content-Security-Policy": a.csp,
                           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                           "Cross-Origin-Resource-Policy": "same-origin", **a.kopf}.items():
            self.send_header(name, wert)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(a.koerper)

    def _abweisen(self, grund: str, status: int = HTTPStatus.FORBIDDEN) -> None:
        self.close_connection = True
        self._koerper_verwerfen()
        self._senden(Antwort.json({"error": "abgewiesen", "message": grund}, status))

    def _koerper_verwerfen(self) -> None:
        """Den ungelesenen Körper einer abgewiesenen Anfrage bis zur Grenze lesen: schließt der Server vorher, bricht Windows die
        Verbindung ab (WinError 10053) und der Client sieht die Antwort nicht. Höchstens 2 s Warten auf einen Rest, der nie kommt."""
        try:
            rest = min(int(self.headers.get("Content-Length") or 0), MAX_ANFRAGE)
            self.connection.settimeout(2)
            while rest > 0 and (stueck := self.rfile.read1(min(65536, rest))):
                rest -= len(stueck)
        except (OSError, ValueError):
            pass

    def _eigener_absender(self) -> str | None:
        """None, wenn die Anfrage von der eigenen Seite oder einem lokalen Programm kommt, sonst der Grund."""
        port = self.server.server_address[1]
        erlaubt = {f"{ADRESSE}:{port}", f"localhost:{port}"}
        if (self.headers.get("Host") or "").lower() not in erlaubt:
            return "fremder Host-Kopf"
        ursprung = self.headers.get("Origin")
        if ursprung is not None and ursprung.lower() not in {f"http://{h}" for h in erlaubt}:
            return "fremder Ursprung"
        if self.command not in ("GET", "HEAD") and (self.headers.get("Sec-Fetch-Site") or "none").lower() not in ("none", "same-origin"):
            return "Anfrage von einer fremden Seite"
        return None

    def _bearbeiten(self) -> None:
        grund = self._eigener_absender()
        if grund:
            return self._abweisen(grund)
        ziel = urlsplit(self.path)
        koerper: Any = None
        if self.command == "POST":
            if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
                return self._abweisen("Content-Type muss application/json sein", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            try:
                laenge = int(self.headers.get("Content-Length") or "")
            except ValueError:
                return self._abweisen("Content-Length fehlt", HTTPStatus.LENGTH_REQUIRED)
            if not 0 <= laenge <= MAX_ANFRAGE:
                return self._abweisen("Anfrage zu groß", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            try:
                koerper = json.loads(self.rfile.read(laenge).decode("utf-8") or "{}")
            except ValueError:
                return self._abweisen("kein gültiges JSON", HTTPStatus.BAD_REQUEST)
        self._senden(self.server.ide.antworten(self.command, ziel.path, parse_qs(ziel.query), koerper))
        return None

    do_GET = do_HEAD = do_POST = _bearbeiten


def laufende_ide(port: int = PORT, frist: float = 2.0) -> dict[str, Any] | None:
    """Der Stand einer schon laufenden KAIZEN-IDE auf diesem Port, sonst None (nichts da oder etwas anderes)."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                f"http://{ADRESSE}:{port}/v1/kaizen/stand", timeout=frist) as antwort:
            stand = json.loads(antwort.read(MAX_ANFRAGE).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return stand if isinstance(stand, dict) and stand.get("programm") == PROGRAMM else None


def _port_frei(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        return s.connect_ex((ADRESSE, port)) != 0


def starten(port: int = PORT, *, ablage: str | Path | None = None, modell: Any = None, sprache: str = "en", browser: bool = True,
            melden: Callable[[str], None] | None = None) -> int:
    """Die IDE starten und bis zum Beenden laufen; Exit-Code. Läuft sie schon, öffnet der Aufruf nur die Seite."""
    from .cli_texte import text

    sagen = melden or (lambda zeile: print(zeile, flush=True) if sys.stdout is not None else None)
    if port and not _port_frei(port):
        da = laufende_ide(port)
        if da is None:
            sagen(text(sprache, "ide.belegt", port=port))
            return 1
        url = f"http://{ADRESSE}:{port}/"
        sagen(text(sprache, "ide.laeuft_schon", url=url, version=da.get("version")))
        if browser:
            webbrowser.open(url)
        return 0
    ide = Ide(ablage, modell=modell, sprache=sprache)
    try:
        server = Server(ide, port)
    except OSError as fehler:
        sagen(text(sprache, "ide.start_fehler", port=port, fehler=fehler))
        return 1
    sagen(text(sprache, "ide.gestartet", url=server.url, ablage=ide.wurzel))
    if browser:
        webbrowser.open(server.url)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    sagen(text(sprache, "ide.beendet"))
    return 0


__all__ = [
    "ADRESSE",
    "CSP",
    "PORT",
    "PROGRAMM",
    "SCHEMA",
    "SEITE_CSP",
    "Antwort",
    "Ide",
    "Laeufe",
    "LaeuftSchon",
    "Server",
    "ablage_vorgabe",
    "endpunkte",
    "laufende_ide",
    "starten",
]
