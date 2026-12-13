// SPDX-License-Identifier: Apache-2.0
/* C701 (ADR-0830): gemeinsame Helfer der eigenen Weboberfläche des KAIZEN-Moduls -- nur, was die Werkstatt-Box
   braucht, ohne Abhängigkeit von einer Studio-Datei. Wortgetreu aus
   der Weboberfläche des Moduls Produktion (gemeinsam.js) übernommen (Teile-/Stand-/Ring-Helfer
   entfernt, die KAIZEN nicht braucht; fetchMitTokenNachbesserung aus dem Studio (app.js) ergänzt, da die
   Werkstatt ihren Token nicht vorab abfragt, sondern bei Bedarf nachbessert -- /v1/kaizen/werkstatt ist
   unconditioned tokenfrei, ein mitgeschicktes gültiges Token schaltet nur das Überschreiben gespeicherter
   Programme frei).
   Owner-Token nur nach den vier Kriterien (Owner 11.10. 21:0x): Ansehen und Ausführen sind tokenfrei; Speichern
   mit Überschreiben fragt das Token im eigenen Dialog ab. Keine Browser-Persistenz des Tokens. */
'use strict';
/* Kopf, in dem das Wirtsprogramm das Owner-Token erwartet (nur im Modus 'kern'; das eigene Programm kennt kein Token) */
const TOKEN_KOPF = 'X-Owner-Token';

const $ = (id) => document.getElementById(id);

function setText(id, wert) { const e = $(id); if (e) e.textContent = wert; }
// Heimatzeitzone (C116): jede Zeit des Kerns in Europe/Berlin
function localDateTime(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleDateString('de-DE', { timeZone: 'Europe/Berlin' }) + ' ' + d.toLocaleTimeString('de-DE', { timeZone: 'Europe/Berlin', hour12: false });
}

/* ---- Popups (ADR-0249-Muster): Ein-/Ausblenden ---- */
function zxModalShow(el) {
  if (!el) return;
  const pending = zxModalHide.offen && zxModalHide.offen.get(el);
  if (pending) pending(false);
  const versions = zxModalShow.folgen || (zxModalShow.folgen = new WeakMap());
  const version = (versions.get(el) || 0) + 1;
  versions.set(el, version);
  el.hidden = false;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (versions.get(el) === version && !el.hidden) el.classList.add('show');
  }));
}
function zxModalHide(el, done) {
  if (!el || el.hidden) { if (done) done(); return; }
  const versions = zxModalShow.folgen || (zxModalShow.folgen = new WeakMap());
  versions.set(el, (versions.get(el) || 0) + 1);
  const pending = zxModalHide.offen || (zxModalHide.offen = new WeakMap());
  const old = pending.get(el);
  if (old) old(false);
  el.classList.remove('show');
  let finished = false;
  let timer = null;
  const onEnd = (event) => { if (event.target === el) finish(true); };
  const finish = (hide = true) => {
    if (finished) return;
    finished = true;
    clearTimeout(timer);
    el.removeEventListener('transitionend', onEnd);
    pending.delete(el);
    if (hide) el.hidden = true;
    if (done) done();
  };
  pending.set(el, finish);
  el.addEventListener('transitionend', onEnd);
  timer = setTimeout(() => finish(true), 260);   // Rückfall ohne transitionend (reduced motion)
}

/* ---- Owner-Token: tokenfreie Pfade vom Kern (GET /v1/tokenfrei, Quelle TOKENFREI in corelink/server.py), keine
   eigene Liste. Dieselbe Antwort nennt Kernversion, Commit und Zeit -- die Kopfleiste liest sie von dort. ---- */
async function tokenfreiListeLaden() {
  try {
    const r = await fetch('/v1/tokenfrei', { cache: 'no-store' });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const j = await r.json();
    if (j && /\.tokenfrei\/1$/.test(String(j.schema)) && j.pfade && typeof j.pfade === 'object') istTokenfrei.liste = j.pfade;
    const version = String((j && j.version) || '').trim();
    setText('pw-kern', `Kern ${/^\d+\.\d+\.\d+/.test(version) ? 'v' + version : '(Version nicht gemeldet)'}`
      + `${j && j.commit ? ' · ' + j.commit : ''} · Stand ${j && j.zeit ? localDateTime(j.zeit) : '—'}`);
  } catch (e) {
    setText('pw-kern', `Kern nicht erreichbar: ${e && e.message ? e.message : e}`);
  }
}
function istTokenfrei(pfad, aktion) {
  const liste = istTokenfrei.liste;
  if (!liste || !Object.prototype.hasOwnProperty.call(liste, pfad)) return false;
  const erlaubt = liste[pfad];
  return erlaubt === null || (aktion !== undefined && Array.isArray(erlaubt) && erlaubt.includes(aktion));
}
function ownerTokenWert() {
  const feld = $('gov-token');
  return ((feld && feld.value) || '').trim();
}
function ownerZustand() { return ownerZustand.z || (ownerZustand.z = { zustand: 'aus', gen: 0, grund: '' }); }
function ownerLedSetzen(zustand, grund) {
  const z = ownerZustand();
  z.zustand = zustand;
  z.grund = grund || '';
  document.body.dataset.ownerZustand = zustand;
  const text = zustand === 'an' ? 'Owner-Token vom Kern bestätigt'
    : zustand === 'ungueltig' ? `Owner-Token abgelehnt: ${z.grund || 'ungültig'}` : (z.grund || 'Owner-Token nicht eingetragen');
  document.querySelectorAll('.led-owner').forEach((led) => { led.title = text; led.setAttribute('aria-label', text); });
  return zustand;
}
async function ownerTokenPruefen() {
  const token = ownerTokenWert();
  const z = ownerZustand();
  const gen = ++z.gen;
  if (!token) return ownerLedSetzen('aus', '');
  try {
    const r = await fetch('/v1/governance/token/pruefen', { method: 'POST', headers: { [TOKEN_KOPF]: token } });
    if (gen !== z.gen) return z.zustand;
    if (r.status === 429) return ownerLedSetzen('aus', 'Prüfung zurückgestellt (Selbstschutz des Kerns), gleich noch einmal eintragen');
    const d = await r.json();
    return ownerLedSetzen(d.gueltig ? 'an' : 'ungueltig', d.gueltig ? '' : (d.grund || 'Token abgelehnt'));
  } catch (err) {
    if (gen !== z.gen) return z.zustand;
    return ownerLedSetzen('aus', 'Kern nicht erreichbar -- das Token ist nicht geprüft');
  }
}
function ownerTokenAbfragen(aktion, grund) {
  const modal = $('zx-token');
  if (!modal) return Promise.resolve(ownerTokenWert() || null);
  const eingabe = $('zx-token-eingabe');
  $('zx-token-text').textContent = `Owner-Token nötig für: ${aktion}`;
  $('zx-token-grund').textContent = grund || (ownerZustand().zustand === 'ungueltig' ? ownerZustand().grund : '');
  eingabe.value = '';
  return new Promise((resolve) => {
    if (ownerTokenAbfragen.offen) ownerTokenAbfragen.offen(null);
    ownerTokenAbfragen.offen = resolve;
    zxModalShow(modal);
    eingabe.focus();
  });
}
function ownerAbfrageAbschluss(token) {
  const resolve = ownerTokenAbfragen.offen;
  ownerTokenAbfragen.offen = null;
  if ($('zx-token-eingabe')) $('zx-token-eingabe').value = '';
  zxModalHide($('zx-token'), () => { if (resolve) resolve(token); });
}
async function ownerAbfrageBestaetigen() {
  if (!ownerTokenAbfragen.offen) return;
  const wert = (($('zx-token-eingabe') && $('zx-token-eingabe').value) || '').trim();
  const grund = $('zx-token-grund');
  if (!wert) { grund.textContent = 'Bitte das Owner-Token eintragen.'; return; }
  $('gov-token').value = wert;
  grund.textContent = 'wird geprüft …';
  const zustand = await ownerTokenPruefen();
  if (zustand === 'an') { ownerAbfrageAbschluss(wert); return; }
  grund.textContent = ownerZustand().grund || 'Token nicht bestätigt';
  if ($('zx-token-eingabe')) { $('zx-token-eingabe').value = ''; $('zx-token-eingabe').focus(); }
}
/* Dieselbe Nachbesserung wie im Studio (app.js): ein 403 mit 'token' im Grund fragt das Token im Dialog ab
   und wiederholt den Aufruf -- ein bereits eingetragenes Token wird unconditioned mitgeschickt (die Werkstatt
   selbst entscheidet serverseitig, ob es etwas freischaltet). */
async function fetchMitTokenNachbesserung(url, optionen, aktionstext) {
  const einmal = (token) => fetch(url, { ...optionen, headers: { ...(optionen.headers || {}), ...(token ? { [TOKEN_KOPF]: token } : {}) } });
  let r = await einmal(ownerTokenWert());
  if (r.status === 403) {
    let grund = '';
    try { const e = await r.clone().json(); grund = String((e && (e.reason || e.message || e.error)) || ''); } catch (e2) { /* keine JSON-Antwort */ }
    if (/token/i.test(grund)) {
      const neu = await ownerTokenAbfragen(aktionstext, grund);
      if (neu) r = await einmal(neu);
    }
  }
  return r;
}
// Regel C394 (Owner 04.10. 17:02): höchstens eine blaue Owner-LED je Box, im Boxtitel; gesetzt aus data-owner, nie fest im HTML
function ownerLedsAnbringen(wurzel) {
  (wurzel || document).querySelectorAll('.panel').forEach((box) => {
    if (!box.querySelector('[data-owner]')) return;
    const titel = box.querySelector(':scope > h2');
    if (!titel || titel.querySelector(':scope > .led-owner')) return;
    const led = document.createElement('span');
    led.className = 'led-dot led-owner';
    led.setAttribute('role', 'img');
    const note = titel.querySelector(':scope > .note');
    titel.insertBefore(led, note || null);
  });
  ownerLedSetzen(ownerZustand().zustand, ownerZustand().grund);
}

/* Modus: antwortet GET /v1/kaizen/stand mit 'kaizen-ide', ist das hier das eigene Programm (kein Token, kein Wirt); sonst liefert das
   Wirtsprogramm die Seite. Elemente mit data-nur erscheinen nur im passenden Modus. */
function modusErmitteln() {
  if (modusErmitteln.zusage) return modusErmitteln.zusage;
  modusErmitteln.zusage = (async () => {
    let stand = null;
    try {
      const r = await fetch('/v1/kaizen/stand', { cache: 'no-store' });
      const d = r.ok ? await r.json() : null;
      if (d && d.programm === 'kaizen-ide') stand = d;
    } catch (e) { stand = null; }
    document.body.dataset.modus = stand ? 'programm' : 'kern';
    document.querySelectorAll('[data-nur]').forEach((el) => { el.hidden = el.dataset.nur !== document.body.dataset.modus; });
    return stand;
  })();
  return modusErmitteln.zusage;
}
async function programmStandZeigen() {
  if (document.body.dataset.beendet) return;
  try {
    const r = await fetch('/v1/kaizen/stand', { cache: 'no-store' });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    setText('pw-kern', `${d.version} · läuft seit ${localDateTime(d.seit)} · Stand ${localDateTime(d.zeit)}`);
    const el = $('pw-kern');
    if (el) el.title = `Ablage: ${d.ablage}`;
  } catch (e) { setText('pw-kern', `KAIZEN-IDE antwortet nicht: ${e && e.message ? e.message : e}`); }
}

function gemeinsamInit() {
  modusErmitteln().then((stand) => {
    const probe = stand ? programmStandZeigen : tokenfreiListeLaden;
    probe();
    setInterval(probe, 60000);
  });
  ownerLedsAnbringen(document);
  const feld = $('gov-token');
  if (feld) {
    feld.addEventListener('input', () => {
      clearTimeout(gemeinsamInit.zeitgeber);
      ownerLedSetzen('aus', feld.value.trim() ? 'wird geprüft …' : '');
      gemeinsamInit.zeitgeber = setTimeout(ownerTokenPruefen, 600);
    });
  }
  if ($('zx-token-ok')) $('zx-token-ok').addEventListener('click', ownerAbfrageBestaetigen);
  if ($('zx-token-cancel')) $('zx-token-cancel').addEventListener('click', () => ownerAbfrageAbschluss(null));
  if ($('zx-token')) $('zx-token').addEventListener('click', (e) => { if (e.target === $('zx-token')) ownerAbfrageAbschluss(null); });
  if ($('zx-token-eingabe')) $('zx-token-eingabe').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); ownerAbfrageBestaetigen(); } });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if ($('zx-token') && !$('zx-token').hidden) { ownerAbfrageAbschluss(null); return; }
    if ($('kiz-konsole') && !$('kiz-konsole').hidden) { zxModalHide($('kiz-konsole')); }
  });
  document.querySelectorAll('form').forEach((f) => f.addEventListener('submit', (e) => e.preventDefault()));
}
if (document.readyState === 'complete') gemeinsamInit(); else document.addEventListener('DOMContentLoaded', gemeinsamInit);
