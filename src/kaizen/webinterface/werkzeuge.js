// SPDX-License-Identifier: Apache-2.0
/* C750 Teil 2 (29.10.2026; Ort nach C701: KAIZEN-Webinterface, nicht Studio): der Bereich WERKZEUGE.
   Liest GET /v1/kiz/werkzeuge (Kandidaten und eigene mit Herkunft, Prüfstand, Datum). Ob „freigeben“ angeboten wird,
   entscheidet der Kern (`freigabe_angebot`) -- die Seite entscheidet nichts, wie beim Knopf „Slot belegen“ (C762).
   Freigabe: Nachfrage, dann Owner-Token (Feld oben oder Dialog), POST /v1/kiz/werkzeuge/freigeben; das Ergebnis oder
   der Grund der Ablehnung bleibt in der Box stehen. Alle Werte des Kerns nur als textContent. */
'use strict';

function kizWzFrage(titel, text) {
  const modal = $('zx-frage');
  if (!modal) return Promise.resolve(false);
  setText('zx-frage-titel', titel);
  setText('zx-frage-text', text);
  return new Promise((resolve) => {
    const ende = (ja) => {
      $('zx-frage-ja').removeEventListener('click', jaKlick);
      $('zx-frage-nein').removeEventListener('click', neinKlick);
      document.removeEventListener('keydown', taste);
      kizWzFrage.offen = null;
      zxModalHide(modal, () => resolve(ja));
    };
    const jaKlick = () => ende(true);
    const neinKlick = () => ende(false);
    const taste = (e) => { if (e.key === 'Escape') ende(false); };
    kizWzFrage.offen = ende;
    $('zx-frage-ja').addEventListener('click', jaKlick);
    $('zx-frage-nein').addEventListener('click', neinKlick);
    document.addEventListener('keydown', taste);
    zxModalShow(modal);
    $('zx-frage-ja').focus();
  });
}

function kizWzPruefstandText(w) {
  const p = w.pruefstand || {};
  const stuecke = [];
  if (p.verify_ok) {
    // der Hinweis des Prüfers selbst (etwa 'keine Division im Programm' oder 'bis Schranke 8 … abgeschnitten'),
    // sonst die erreichte Schranke -- nie mehr behaupten, als der Prüfer gesagt hat
    const hinweis = (p.hinweise || [])[0];
    stuecke.push(hinweis ? `Z3: ${hinweis}` : p.schranke != null ? `Z3: bis Schranke ${p.schranke}` : 'Z3: bestanden');
  } else {
    stuecke.push('Z3: nicht bestanden');
  }
  stuecke.push(`${p.testfaelle || 0} ${p.testfaelle === 1 ? 'Testfall' : 'Testfälle'} je zweimal`);
  if (p.verify_s != null) stuecke.push(`Prüfung ${String(p.verify_s).replace('.', ',')} s`);
  if (p.kernstand) stuecke.push(`Kern ${p.kernstand}`);
  return stuecke.join(' · ');
}

function kizWzHerkunftText(w) {
  const h = w.herkunft || {};
  const wer = [h.autor, h.modell].filter(Boolean).join(' / ');
  return `Herkunft: ${wer || 'nicht genannt'}${h.lauf ? ` · ${h.lauf}` : ''}${h.hinweis ? ` · ${h.hinweis}` : ''}`;
}

function kizWzZeile(w) {
  const li = document.createElement('li');
  li.className = 'kiz-wz-zeile';
  li.dataset.sha256 = w.sha256 || '';
  const kopf = document.createElement('div');
  kopf.className = 'kiz-wz-kopf';
  const led = document.createElement('span');
  led.className = `led-dot ${w.stand === 'eigen' ? 'kiz-wz-eigen' : 'kiz-wz-kandidat'}`;
  led.setAttribute('aria-hidden', 'true');
  const name = document.createElement('b');
  name.className = 'kiz-wz-name';
  name.textContent = w.name || '—';
  const stufe = document.createElement('span');
  stufe.className = 'kiz-wz-stufe';
  stufe.textContent = w.stand === 'eigen' ? 'EIGEN' : 'KANDIDAT';
  const sha = document.createElement('span');
  sha.className = 'note';
  sha.title = w.sha256 || '';
  sha.textContent = String(w.sha256 || '').slice(0, 12);
  kopf.append(led, name, stufe, sha);
  const zweck = document.createElement('div');
  zweck.className = 'note';
  zweck.textContent = w.zweck || '';
  const herkunft = document.createElement('div');
  herkunft.className = 'note';
  herkunft.textContent = kizWzHerkunftText(w);
  const pruef = document.createElement('div');
  pruef.className = 'note';
  pruef.textContent = kizWzPruefstandText(w);
  const zeit = document.createElement('div');
  zeit.className = 'note';
  const p = w.pruefstand || {};
  const freigabe = p.freigabe || null;
  zeit.textContent = `gebaut ${p.zeit ? localDateTime(p.zeit) : '—'}`
    + (freigabe ? ` · freigegeben ${freigabe.zeit ? localDateTime(freigabe.zeit) : ''}` : '');
  li.append(kopf, zweck, herkunft, pruef, zeit);
  const angebot = w.freigabe_angebot;
  if (w.stand !== 'eigen' && angebot) {
    const aktion = document.createElement('div');
    aktion.className = 'kiz-wz-aktion';
    if (angebot.freigebbar) {
      const knopf = document.createElement('button');
      knopf.type = 'button';
      knopf.className = 'kiz-wz-freigeben';
      knopf.textContent = 'freigeben';
      knopf.dataset.owner = '1';
      knopf.dataset.kennung = `kiz-wz-freigeben-${w.sha256}`;
      knopf.title = `${w.name} wird eigenes Werkzeug (Fähigkeit kiz.${w.name} im Ledger) -- Owner-Token, mit Nachfrage`;
      knopf.addEventListener('click', () => kizWzFreigeben(w));
      aktion.append(knopf);
    } else {
      const grund = document.createElement('span');
      grund.className = 'kiz-wz-grund';
      grund.textContent = `nicht freigebbar: ${angebot.grund || 'ohne Grund'}`;
      aktion.append(grund);
    }
    li.append(aktion);
  }
  return li;
}

function kizWzZeigen(d, jetzt) {
  const ziel = $('kiz-wz-liste');
  if (!ziel) return;
  const eigen = (d && d.eigen) || [];
  const kandidaten = (d && d.kandidaten) || [];
  const alle = [...eigen, ...kandidaten];
  if (alle.length) {
    ziel.replaceChildren(...alle.map(kizWzZeile));
  } else {
    const leer = document.createElement('li');
    leer.className = 'note';
    leer.textContent = 'Noch kein KIZ-Werkzeug. Es entsteht, wenn in einem Auftrag eines fehlt.';
    ziel.replaceChildren(leer);
  }
  setText('kiz-wz-summe', `${kandidaten.length} ${kandidaten.length === 1 ? 'Kandidat' : 'Kandidaten'}, ${eigen.length} eigen`);
  kizWzBedarfZeigen(d || {});
  setText('kiz-wz-stand', `Stand ${localDateTime(new Date(typeof jetzt === 'number' ? jetzt : Date.now()).toISOString())} · Quelle GET /v1/kiz/werkzeuge`);
  ownerLedsAnbringen(document);
  blaetternNeu(ziel);
  blaetternNeu($('kiz-wz-bedarf'));
}

/* C750 Teil 3: Bedarfserkennung -- je offener Vorschlag Zeit, Regel, Zweck bzw. Art, Begründung und Belege; die Zähler
   erkannt / gebaut / wiederverwendet getrennt. Kein Knopf: gebaut wird im Auftrag (ADR-0859), als Kandidat. */
function kizWzBedarfZeile(v) {
  const li = document.createElement('li');
  li.className = 'kiz-wz-zeile';
  li.dataset.id = v.id || '';
  const kopf = document.createElement('div');
  kopf.className = 'kiz-wz-kopf';
  const regel = document.createElement('span');
  regel.className = 'kiz-wz-stufe';
  regel.textContent = v.regel === 'HILFREICH' ? 'HILFREICH' : 'FEHLT';
  const was = document.createElement('b');
  was.className = 'kiz-wz-name';
  was.textContent = v.regel === 'HILFREICH' ? (v.art || '—') : (v.zweck || '—');
  const zeit = document.createElement('span');
  zeit.className = 'note';
  zeit.textContent = v.zeit ? localDateTime(v.zeit) : '—';
  kopf.append(regel, was, zeit);
  const grund = document.createElement('div');
  grund.className = 'note';
  grund.textContent = v.begruendung || '';
  const beleg = document.createElement('div');
  beleg.className = 'note';
  beleg.textContent = v.regel === 'HILFREICH'
    ? `Belegstellen: ${(v.belegstellen || []).map((b) => b.beleg || '—').join(', ') || '—'}${v.zweck && v.zweck !== v.art ? ` · Zweck: ${v.zweck}` : ''}`
    : `${(v.testfaelle || []).length} ${(v.testfaelle || []).length === 1 ? 'Testfall' : 'Testfälle'} aus dem Auftrag · Vorschlag: ${v.vorschlag || 'bauen'}`;
  li.append(kopf, grund, beleg);
  return li;
}
function kizWzBedarfZeigen(d) {
  const ziel = $('kiz-wz-bedarf');
  if (!ziel) return;
  const offen = Array.isArray(d.bedarf) ? d.bedarf : [];
  const z = d.bedarf_zaehler || {};
  if (offen.length) {
    ziel.replaceChildren(...offen.map(kizWzBedarfZeile));
  } else {
    const leer = document.createElement('li');
    leer.className = 'note';
    leer.textContent = 'Kein offener Bedarf.';
    ziel.replaceChildren(leer);
  }
  setText('kiz-wz-bedarf-summe', `${offen.length} offen · erkannt ${z.erkannt || 0}, gebaut ${z.gebaut || 0}, wiederverwendet ${z.wiederverwendet || 0}`);
}

async function kizWzLaden() {
  try {
    const r = await fetch('/v1/kiz/werkzeuge', { cache: 'no-store' });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    kizWzZeigen(await r.json());
  } catch (err) {
    setText('kiz-wz-stand', `nicht geladen (${err && err.message ? err.message : err}) — die Liste zeigt den letzten Stand`);
  }
}

function kizWzErgebnis(text, abgelehnt) {
  const ziel = $('kiz-wz-ergebnis');
  if (!ziel) return;
  ziel.textContent = text;
  ziel.classList.toggle('abgelehnt', !!abgelehnt);
  ziel.hidden = false;
}

async function kizWzFreigeben(w) {
  const frage = `${w.name} (${String(w.sha256 || '').slice(0, 12)}) wird eigenes Werkzeug: Fähigkeit kiz.${w.name} im Ledger, `
    + 'Ergebnisse ohne die Kennzeichnung „ungeprüftes Eigenwerkzeug“.\n\n'
    + `${kizWzHerkunftText(w)}\n${kizWzPruefstandText(w)}\n\n`
    + 'Der Kern prüft davor SHA-256, Verifier und alle Testfälle noch einmal.';
  if (!await kizWzFrage(`${w.name} freigeben?`, frage)) {
    kizWzErgebnis(`${w.name}: Freigabe abgebrochen — nichts geändert.`, false);
    return;
  }
  const token = ownerTokenWert() || await ownerTokenAbfragen(`KIZ-Werkzeug ${w.name} freigeben`, '');
  if (!token) { kizWzErgebnis(`${w.name}: ohne Owner-Token keine Freigabe — nichts geändert.`, true); return; }
  try {
    const r = await fetch('/v1/kiz/werkzeuge/freigeben', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Zenith-Owner-Token': token },
      body: JSON.stringify({ sha256: w.sha256 }),
    });
    const d = await r.json().catch(() => ({}));
    if (r.ok && d.verdict === 'PASS') {
      kizWzErgebnis(`${d.name} freigegeben ${localDateTime(new Date().toISOString())}: Fähigkeit ${d.faehigkeit}.`, false);
    } else {
      kizWzErgebnis(`${w.name}: abgelehnt (${r.status}) — ${d.reason || d.message || d.error || 'ohne Grund'}. Nichts geändert.`, true);
    }
  } catch (err) {
    kizWzErgebnis(`${w.name}: Kern nicht erreichbar (${err && err.message ? err.message : err}).`, true);
  }
  kizWzLaden();
}

function kizWzInit() {
  if (!$('kiz-wz-liste')) return;
  kizWzLaden();
  setInterval(kizWzLaden, 30000);
}
if (document.readyState === 'complete') kizWzInit(); else document.addEventListener('DOMContentLoaded', kizWzInit);
