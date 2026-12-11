// SPDX-License-Identifier: Apache-2.0
'use strict';
/* Die KIZ-Werkstatt der KAIZEN-IDE: Auftragschat, Programmansicht und Konsole (C701, ADR-0830). Gerechnet wird im Programm
   (POST /v1/kaizen/werkstatt); diese Seite hält nur das aktuelle Programm und den Verlauf. */
let kizProgramm = [];
function kizZeile(art, text) {
  const verlauf = $('kiz-verlauf');
  if (!verlauf) return;
  const zeile = document.createElement('div');
  zeile.className = 'kiz-' + art;
  zeile.textContent = text;
  verlauf.append(zeile);
  while (verlauf.childElementCount > 400) verlauf.firstElementChild.remove();
  verlauf.scrollTop = verlauf.scrollHeight;
}
async function kizSenden() {
  const feld = $('kiz-auftrag');
  const text = (feld && feld.value || '').trim();
  if (!text) return;
  if ((kizAnfrage.anzahl || 0) >= 16) {
    kizZeile('fehler', 'Werkstatt-Warteschlange voll; Eingabe bleibt erhalten.');
    return;
  }
  feld.value = '';
  const res = await kizAnfrage(text);
  if (res && res.details && res.details.lauf && (res.details.lauf.output || []).length) kizKonsoleLauf(res, text);
}
/* Eine Zeile an die Werkstatt schicken: Verlauf, Programm, Tabellen -- gibt die Antwort des Kerns zurück. */
function kizAnfrage(text) {
  if ((kizAnfrage.anzahl || 0) >= 16) {
    kizZeile('fehler', 'Werkstatt-Warteschlange voll; Auftrag erneut senden.');
    return Promise.resolve(null);
  }
  kizAnfrage.anzahl = (kizAnfrage.anzahl || 0) + 1;
  const next = (kizAnfrage.kette || Promise.resolve()).then(() => kizAnfrageAusfuehren(text));
  kizAnfrage.kette = next.catch(() => null);
  return next.finally(() => { kizAnfrage.anzahl -= 1; });
}
async function kizAnfrageAusfuehren(text) {
  kizZeile('auftrag', '› ' + text);
  try {
    const senden = (mehr) => fetchMitTokenNachbesserung('/v1/kaizen/werkstatt', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ auftrag: text, programm: kizProgramm, ...mehr }),
    }, 'KAIZEN-Werkstatt');
    let r = await senden({});
    let res = await r.json().catch(() => ({}));
    if (r.status === 409 && res.bestaetigung) {            // eigenes Programm: Überschreiben nur nach Nachfrage
      if (!await kizWzFrage('Überschreiben?', res.message)) { kizZeile('antwort', 'Nicht überschrieben.'); return null; }
      r = await senden({ ueberschreiben: true });
      res = await r.json().catch(() => ({}));
    }
    if (!r.ok) { kizZeile('fehler', r.status === 403 ? 'Owner-Token falsch oder nötig (403).' : `Fehler ${r.status}: ${res.message || res.error || ''}`); return null; }
    kizProgramm = res.programm || [];
    for (const z of res.antwort || []) kizZeile('antwort', z);
    const verlauf = $('kiz-verlauf');
    for (const l of res.links || []) {
      const ziel = String(l.href || '');
      if (!verlauf || !(ziel.startsWith('/v1/kaizen/seite?') || ziel.startsWith('/v1/kaizen/datei?'))) continue;
      const a = document.createElement('a');
      a.className = 'kiz-link';
      a.href = ziel;
      if (l.download) a.download = '';   // ADR-0425: EXE/.kiz als Datei
      else { a.target = '_blank'; a.rel = 'noopener'; }
      a.textContent = l.text || 'öffnen';
      const zeile = document.createElement('div');
      zeile.append(a);
      verlauf.append(zeile);
      verlauf.scrollTop = verlauf.scrollHeight;
    }
    const anzeige = $('kiz-programm');
    if (anzeige) anzeige.textContent = 'Programm: ' + (kizProgramm.join(' ') || '—');
    kizAufschluesselungZeigen(res.aufschluesselung || null);
    return res;
  } catch (err) {
    kizZeile('fehler', `keine Antwort (${err && err.message ? err.message : err})`);
    return null;
  }
}
function kizKonsoleOeffnen(titel) {
  const box = $('kiz-konsole');
  if (!box) return;
  $('kiz-konsole-titel').textContent = 'KAIZEN-KONSOLE' + (titel ? ' · ' + titel : '');
  $('kiz-konsole-ausgabe').textContent = '';
  zxModalShow(box);
  const feld = $('kiz-konsole-eingabe');
  if (feld) feld.focus();
}
function kizKonsoleSchreiben(text, klasse) {
  const pre = $('kiz-konsole-ausgabe');
  if (!pre) return;
  const zeile = document.createElement('span');
  if (klasse) zeile.className = klasse;
  zeile.textContent = text + '\n';
  pre.append(zeile);
  pre.scrollTop = pre.scrollHeight;
}
function kizKonsoleLauf(res, befehl) {
  const box = $('kiz-konsole');
  if (box && box.hidden) kizKonsoleOeffnen('');
  kizKonsoleSchreiben('$ ' + befehl, 'kiz-konsole-befehl');
  const lauf = res && res.details && res.details.lauf;
  if (!lauf) { for (const z of (res && res.antwort) || []) kizKonsoleSchreiben(z); return; }
  if (!lauf.ok) {
    kizKonsoleSchreiben(`Laufzeitfehler ${lauf.code || ''}: ${lauf.fehler || ''}`, 'kiz-fehler');
    if (lauf.abhilfe) kizKonsoleSchreiben('Was tun: ' + lauf.abhilfe, 'kiz-fehler');
    return;
  }
  const ausgabe = lauf.output || [];
  const druckbar = ausgabe.length > 1 && ausgabe.every((c) => Number.isInteger(c)
    && c <= 0x10ffff && !(c >= 0xd800 && c <= 0xdfff) && (c === 9 || c === 10 || c === 13 || c >= 32));
  kizKonsoleSchreiben(druckbar ? ausgabe.map((c) => String.fromCodePoint(c)).join('') : ausgabe.join(' '));
  kizKonsoleSchreiben(`-- Ergebnis ${lauf.result}, ${lauf.steps} Schritte${lauf.halted ? '' : ', ohne HALT beendet'}`,
    'kiz-konsole-fuss');
}
async function kizKonsoleAusfuehren() {
  const feld = $('kiz-konsole-eingabe');
  const zahlen = (feld && feld.value || '').trim();
  if (!kizProgramm.length) { kizKonsoleSchreiben('Noch kein Programm geladen.', 'kiz-fehler'); return; }
  const befehl = 'ausführen' + (zahlen ? ' ' + zahlen : '');
  const res = await kizAnfrage(befehl);
  if (res) kizKonsoleLauf(res, befehl);
}
if ($('kiz-konsole-los')) $('kiz-konsole-los').addEventListener('click', kizKonsoleAusfuehren);
if ($('kiz-konsole-eingabe')) {
  $('kiz-konsole-eingabe').addEventListener('keydown', (e) => { if (e.key === 'Enter') kizKonsoleAusfuehren(); });
}
if ($('kiz-konsole-schliessen')) $('kiz-konsole-schliessen').addEventListener('click', () => { zxModalHide($('kiz-konsole')); });
if ($('kiz-konsole')) {
  $('kiz-konsole').addEventListener('click', (e) => { if (e.target === $('kiz-konsole')) zxModalHide($('kiz-konsole')); });
}
function kizAufschluesselungZeigen(a) {
  const tabelle = $('kiz-tabelle');
  const binaer = $('kiz-binaer');
  const legende = $('kiz-binaer-legende');
  if (!tabelle || !binaer) return;
  if (!a) {
    tabelle.replaceChildren();
    binaer.replaceChildren();
    if (legende) legende.replaceChildren();
    if ($('kiz-klartext-note')) $('kiz-klartext-note').textContent = '';
    return;
  }
  const kopf = document.createElement('tr');
  for (const t of ['NR', 'BEFEHL', 'OPERAND', 'WAS ER TUT', 'BITS (OPCODE · OPERAND)', 'AB BIT', 'BYTE IN .KIZ']) {
    const th = document.createElement('th');
    th.textContent = t;
    kopf.append(th);
  }
  const zeilen = (a.zeilen || []).map((z) => {
    const tr = document.createElement('tr');
    tr.className = 'kiz-zeile';
    const bits = [z.opcode_bits, ...(z.operand_bits || [])].join(' · ');
    for (const [wert, klasse] of [[z.nr, ''], [z.befehl, 'kiz-befehl'], [(z.operanden || []).join(' : '), ''],
      [z.bedeutung, ''], [bits, 'kiz-bits'], [z.bit_ab, ''], [z.byte_in_datei, '']]) {
      const td = document.createElement('td');
      td.textContent = String(wert);
      if (klasse) td.className = klasse;
      tr.append(td);
    }
    return tr;
  });
  tabelle.replaceChildren(kopf, ...zeilen);
  if ($('kiz-klartext-note')) {
    $('kiz-klartext-note').textContent = `${a.befehle} Befehle · ${a.bits} Bit Bitstrom · ${a.padding_bits} Bit Auffüllung`;
  }
  // Hexdump: 16 Byte je Zeile, jeder Abschnitt in eigener Farbe
  const hex = String(a.kiz_hex || '');
  const abschnitt = (i) => (a.abschnitte || []).findIndex((s) => i >= s.von && i <= s.bis);
  const teile = [];
  for (let zeile = 0; zeile * 16 < hex.length / 2; zeile++) {
    const reihe = document.createElement('div');
    reihe.className = 'kiz-binzeile';
    const adresse = document.createElement('span');
    adresse.className = 'kiz-adresse';
    adresse.textContent = (zeile * 16).toString(16).padStart(4, '0') + '  ';
    reihe.append(adresse);
    for (let i = zeile * 16; i < Math.min(zeile * 16 + 16, hex.length / 2); i++) {
      const b = document.createElement('span');
      b.className = 'kiz-ab-' + abschnitt(i);
      b.textContent = hex.slice(2 * i, 2 * i + 2) + ' ';
      reihe.append(b);
    }
    teile.push(reihe);
  }
  binaer.replaceChildren(...teile);
  if ($('kiz-binaer-note')) $('kiz-binaer-note').textContent = `${a.kiz_bytes} Byte -- so steht es in der Datei`;
  if (legende) {
    legende.replaceChildren(...(a.abschnitte || []).map((s, i) => {
      const e = document.createElement('span');
      e.className = 'kiz-ab-' + i;
      e.textContent = `■ ${s.name} (${s.von === s.bis ? s.von : s.von + '–' + s.bis})`;
      return e;
    }));
  }
  blaetternNeu($('kiz-klartext-box'));
  blaetternNeu(binaer);
}
if ($('kiz-senden')) $('kiz-senden').addEventListener('click', kizSenden);
if ($('kiz-auftrag')) {
  $('kiz-auftrag').addEventListener('keydown', (ev) => { if (ev.key === 'Enter') kizSenden(); });
}
