/* v0.96 Kochmodus «Rezeptkarte»
   Aufbau: kompakter Kopf (Schliessen, Rezeptname, Mehr) → «2 von 8» + Fortschritt → eine Rezeptkarte
   (Schritttitel, Anleitung, «Für diesen Schritt», Timer) → «Alle Zutaten» → «Danach: …» → feste Navigation.
   Farben nur aus den Savora-Tokens (hell und dunkel), keine eigene Farbwelt. Bestehende Logik bleibt:
   cookSteps, stepIngredientMatch, Timer (state.timers, startTimer, tickTimer), Haken (checkedSetFor),
   Kochfortschritt (saveCookProgress), Abschluss (cook-complete). Keine Vorlesefunktion. */

const COOK_SEGMENT_MAX = 12;
if (typeof ICONS === 'object') {   // Pfeile wie in der Vorlage (Weiter →, Zurück ←)
  if (!ICONS.arrowRight) ICONS.arrowRight = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`;
  if (!ICONS.arrowLeft) ICONS.arrowLeft = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 6l-6 6 6 6"/></svg>`;
}   // ab mehr Schritten: durchgehender Balken statt winziger Segmente

/* ---------- Helfer ---------- */
// Wie stepDisplayParts («Titel: Satz»), aber der Satz darf mit einer Zahl beginnen («Teig kneten: 5–7 Minuten kneten.»).
// Nur, wenn der Teil vor dem Doppelpunkt als Titel taugt (rcTitleCandidate) und danach ein ganzer Satz folgt.
function cookTitleFromText(text) {
  const t = String(text || '').trim();
  const ok = (x) => typeof rcTitleCandidate === 'function' && rcTitleCandidate(x);
  let m = /^([^:\n]{2,40}):\s+(\d[\s\S]*)$/.exec(t);
  if (m && ok(m[1].trim()) && m[2].trim().split(/\s+/).length >= 3) return { title: m[1].trim(), text: m[2].trim() };
  // v0.97: Titel ohne Satzzeichen vor dem Text («Butter einarbeiten Die Pfanne vom Herd nehmen.»):
  // 2 bis 5 Wörter, endet mit einer Grundform (…en/…ern/…eln), danach beginnt mit Grossbuchstaben ein neuer Satz.
  m = /^((?:[A-Za-zÄÖÜäöüß-]+\s+){1,4}?[a-zäöüß-]+(?:en|ern|eln))\s+((?:Den|Die|Das|Der|Dem|Des|Ein|Eine|Einen|Bei|Im|In|Mit|Nun|Dann|Jetzt|Zuerst|Danach|Anschliessend|Alles|Etwas|Zum|Zur|Auf|Unter)\s+\S[\s\S]*)$/.exec(t);
  if (m && ok(m[1]) && /[.!?]/.test(m[2])) return { title: m[1].trim(), text: m[2].trim() };
  // v0.97: erster kurzer Satz als Titel («Lauwarme Milch mit Hefe vermischen. Ei, …»): höchstens 5 Wörter, keine Zahlen,
  // endet mit einer Grundform, und danach folgt weiterer Text. Der Satz steht dann als Titel und nicht doppelt im Text.
  m = /^([A-ZÄÖÜ][^.!?:;\n\d]{2,60}?(?:en|ern|eln))\.\s+(\S[\s\S]*)$/.exec(t);
  if (m && m[1].trim().split(/\s+/).length <= 5 && m[1].trim().split(/\s+/).length >= 2 && ok(m[1].trim().replace(/,/g, ''))) return { title: m[1].trim(), text: m[2].trim() };
  return null;
}
// Schritttitel aus vorhandenen Daten (Abschnitt oder «Titel: Satz»), sonst «Schritt n». Nichts erfinden.
function cookStepTitle(step, n) { return step && step._section ? step._section : `Schritt ${n + 1}`; }

// Absätze nur an echten Zeilenumbrüchen trennen; Text bleibt unverändert (keine eingefügten Mengen)
// Sätze trennen (ohne Abkürzungen wie «ca.», «z. B.», «Min.»), lange Texte in kurze Absätze gliedern.
// Sätze mit «Achtung:», «Vorsicht:», «Wichtig:» stehen als Hinweiszeile an ihrer Stelle (Reihenfolge bleibt).
const COOK_ABBR = /(?:\bca|\bz\.\s?B|\bevtl|\bbzw|\bggf|\binkl|\bMin|\bStd|\bSek|\bEL|\bTL|\bPkt|\bNr|\bu\.\s?a|\bd\.\s?h)\.$/i;
function cookSentences(par) {
  const out = []; let cur = '';
  String(par).split(/(?<=[.!?])\s+(?=[A-ZÄÖÜ„«"(])/).forEach(piece => {
    cur = cur ? cur + ' ' + piece : piece;
    if (!COOK_ABBR.test(cur.trim())) { out.push(cur.trim()); cur = ''; }
  });
  if (cur.trim()) out.push(cur.trim());
  return out;
}
const COOK_WARN = /^(Achtung|Vorsicht|Wichtig|Hinweis|Tipp)\s*[:!]/i;
function cookTextHtml(text) {
  const blocks = String(text || '').split(/\n\s*\n|\n/).map(s => s.trim()).filter(Boolean);
  const html = [];
  blocks.forEach(b => {
    const sents = cookSentences(b);
    let para = [];
    const flush = () => { if (para.length) html.push(`<p>${escapeHtml(para.join(' '))}</p>`); para = []; };
    sents.forEach(s => {
      if (COOK_WARN.test(s)) { flush(); html.push(`<p class="cv3-note">${ICONS.info || ''}<span>${escapeHtml(s)}</span></p>`); return; }
      para.push(s);
      // kurze Absätze: höchstens zwei Sätze bzw. rund 180 Zeichen, nur bei langen Texten
      if (b.length > 200 && (para.length >= 2 || para.join(' ').length > 180)) flush();
    });
    flush();
  });
  return html.join('');
}

// Zutat: Name und Zusatz trennen. Nur eindeutige Fälle: Klammer am Ende oder erster Teil vor einem Komma.
function cookIngParts(name) {
  const s = String(name || '').trim();
  let m = /^(.+?)\s*\(([^()]+)\)\s*$/.exec(s);
  if (m && m[1].trim()) return { main: m[1].trim(), note: m[2].trim() };
  m = /^([^,]{2,}),\s*(.+)$/.exec(s);
  if (m) return { main: m[1].trim(), note: m[2].trim() };
  return { main: s, note: '' };
}
function cookUpperFirst(s) { s = String(s || ''); return s ? s.charAt(0).toLocaleUpperCase('de-CH') + s.slice(1) : s; }

// In wie vielen Schritten kommt eine Zutat vor? (für «insgesamt», damit die Gesamtmenge nicht als Teilmenge erscheint)
// Zuordnung immer am ganzen Originaltext (auch wenn der Anfang als Titel angezeigt wird)
function cookMatch(r, s) {
  if (!s || s._sourceIndex === undefined) return { items: [], fixed: false, ambiguous: false };
  return stepIngredientMatch(r, Object.assign({}, s, { text: s._fullText || s.text }));
}
function cookIngStepCounts(r, steps) {
  const counts = new Map();
  steps.forEach(s => { cookMatch(r, s).items.forEach(i => { if (!i._rest) counts.set(i._index, (counts.get(i._index) || 0) + 1); }); });
  return counts;
}

function cookIngRowHtml(r, i, factor, checked, multi) {
  const parts = cookIngParts(i.name);
  const full = scaledAmountLine(i, factor);
  // «restliches Mehl»: nicht die ganze Menge als neue Zugabe zeigen, sondern Rest mit Gesamtmenge
  const amt = i._rest ? 'Rest nach Bedarf' : full;
  if (i._rest) multi = false;
  const on = checked.has(i._index);
  const label = `${i.name}${amt ? ', ' + amt : ''}${i._rest && full ? ', gesamt ' + full : ''}${multi ? ', Menge für alle Schritte' : ''}`;
  return `<li class="cv3-ing"><button type="button" class="cv3-ing-btn ${on ? 'is-checked' : ''}" data-action="toggle-ingredient-check" data-id="${escapeAttr(r.id)}" data-idx="${i._index}" role="checkbox" aria-checked="${on}" aria-label="${escapeAttr(label)}">
      <span class="cv3-box" aria-hidden="true">${ICONS.check}</span>
      <span class="cv3-ing-main"><span class="cv3-ing-name">${escapeHtml(parts.main)}</span></span>
      ${amt ? `<span class="cv3-ing-amt ${i._rest ? 'is-rest' : ''}">${escapeHtml(amt)}${multi ? '<span class="cv3-ing-total">insgesamt</span>' : ''}${i._rest && full ? `<span class="cv3-ing-total">gesamt ${escapeHtml(full)}</span>` : ''}</span>` : ''}
      ${parts.note ? `<span class="cv3-ing-note">${escapeHtml(cookUpperFirst(parts.note))}</span>` : ''}
    </button></li>`;
}

/* ---------- Timer: eine Quelle (state.timers) für Karte, Leiste, Übersicht und Timer-Anzeige ausserhalb ----------
   Zustände: bereit (kein Objekt), läuft, pausiert, abgelaufen. Restzeit immer aus endTime bzw. gespeicherter Pause. */
function cookTimerState(t) { return !t ? 'idle' : t.done ? 'done' : t.running ? 'running' : 'paused'; }
function cookDurationWords(sec) {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const parts = [];
  if (h) parts.push(h === 1 ? '1 Stunde' : `${h} Stunden`);
  if (m) parts.push(m === 1 ? '1 Minute' : `${m} Minuten`);
  if (s || !parts.length) parts.push(s === 1 ? '1 Sekunde' : `${s} Sekunden`);
  return parts.join(' ');
}
function cookMinLabel(sec) { const m = Math.round(sec / 60); return sec % 60 || sec < 60 ? cookDurationWords(sec) : (m >= 60 && m % 60 === 0 ? `${m / 60} Std.` : `${m} Min.`); }

// Tätigkeit zur Zeitangabe: Wörter nach der Dauer bis zum Satzzeichen («10 Minuten köcheln» → «Köcheln»)
function cookActionAfter(text, end) {
  // «1 Std. gehen lassen»: Punkt der Abkürzung überspringen
  const rest = String(text).slice(end).replace(/^\.(?=\s)/, '').split(/[.,;:!?(]/)[0].trim().split(/\s+/).filter(w => w && !/^(lang|etwa|ca\.?|sanft|bei|unter|im|in|auf|mit|zugedeckt|gelegentlich)$/i.test(w));
  const words = rest.filter(w => /^[a-zäöüß-]{3,}$/.test(w)).slice(0, 2);
  return words.length ? cookUpperFirst(words.join(' ')) : '';
}
// Zeitangaben eines Schritts fachlich deuten: Alternativen derselben Tätigkeit («Etwa 25 Minuten backen; je nach Form 20–30 Minuten»)
// werden EIN Timer mit wählbarer Dauer; getrennte Tätigkeiten («10 Minuten köcheln, danach 5 Minuten ruhen») bleiben zwei Timer.
function cookTimerSpecs(step, idx, title, titleIsReal, rid) {
  const text = String(step._fullText || step.text || '');
  const durs = typeof parseDurations === 'function' ? parseDurations(text).filter(d => d.seconds > 0).sort((a, b) => a.index - b.index) : [];
  // Satzgrenzen zählen, Abkürzungen («ca.», «Min.», «z. B.», «Std.») sind kein Satzende (gleiche Länge, damit Positionen stimmen)
  const plain = text.replace(/\b(ca|z\.\s?B|bzw|evtl|ggf|min|std|sek|el|tl)\./gi, (m) => m.slice(0, -1) + ' ');
  const sentenceOf = (i) => (plain.slice(0, i).match(/[.!?](\s|$)/g) || []).length;
  const specs = [];
  durs.forEach((d, n) => {
    const prev = specs[specs.length - 1];
    const between = prev ? text.slice(prev._end, d.index) : '';
    const near = text.slice(Math.max(0, d.index - 24), d.index);
    const alt = prev && sentenceOf(d.index) === sentenceOf(prev._start) && /(je nach|oder|bzw|bis zu|alternativ|richtwert|insgesamt|\()/i.test(between + ' ' + near) && !/(danach|dann|anschliessend|parallel|gleichzeitig|zuvor)/i.test(between);
    if (alt) { prev.min = Math.min(prev.min, d.minSeconds || d.seconds); prev.max = Math.max(prev.max, d.maxSeconds || d.seconds); prev.hint = d.raw; prev._end = d.index + d.length; return; }
    specs.push({ key: 'seg' + n, seconds: d.seconds, min: d.minSeconds || d.seconds, max: d.maxSeconds || d.seconds, hint: (d.minSeconds && d.maxSeconds && d.minSeconds !== d.maxSeconds) ? d.raw : '', _start: d.index, _end: d.index + d.length, action: cookActionAfter(text, d.index + d.length) });
  });
  return specs.map((sp, n) => {
    const id = `${rid || state.activeRecipeId}-${idx}-${sp.key}`;
    // Name nach der Tätigkeit («Ruhen lassen», «Backen»); Schritttitel nur, wenn keine Tätigkeit erkennbar ist
    const name = sp.action || (specs.length > 1 ? `${title} (${n + 1})` : title);
    const choices = sp.min !== sp.max ? Array.from(new Set([sp.min, sp.seconds, sp.max])).sort((a, b) => a - b) : [];
    return { id, seconds: sp.seconds, name, hint: sp.hint, choices };
  });
}
function cookChosenSeconds(spec) {
  const c = state.cookTimerChoice && state.cookTimerChoice[spec.id];
  return c && spec.choices.includes(c) ? c : spec.seconds;
}
function cookTimerRowHtml(id, seconds, name, spec) {
  const t = state.timers[id];
  const st = cookTimerState(t);
  const nm = escapeHtml(name);
  const clock = `<span class="cv3-timer-icon" aria-hidden="true">${ICONS.clock}</span>`;
  const btn = (action, label, aria, cls, attr) => `<button type="button" class="cv3-tbtn ${cls || ''}" data-action="${action}" ${attr || `data-timer-id="${escapeAttr(id)}"`} aria-label="${escapeAttr(aria)}">${label}</button>`;
  const cancel = btn('cook-timer-cancel', ICONS.x, `Timer ${name} abbrechen`, 'cv3-tbtn--icon');
  let main, actions, extra = '';
  if (st === 'idle') {
    main = `<span class="cv3-timer-dur">${escapeHtml(cookDurationWords(seconds))}</span>${spec && spec.hint ? `<span class="cv3-timer-name">Richtwert ${escapeHtml(spec.hint.replace(/Minuten?/i, 'Min.'))}</span>` : ''}`;
    actions = btn('toggle-timer', 'Starten', `Timer ${name}, ${cookDurationWords(seconds)}, starten`, '', `data-timer-id="${escapeAttr(id)}" data-seconds="${seconds}"`);
    if (spec && spec.choices.length > 1) extra = `<div class="cv3-timer-choices" role="group" aria-label="Dauer wählen">${spec.choices.map(c => `<button type="button" class="cv3-chip ${c === seconds ? 'is-on' : ''}" data-action="cook-timer-choose" data-timer-id="${escapeAttr(id)}" data-seconds="${c}" aria-pressed="${c === seconds}">${escapeHtml(cookMinLabel(c))}</button>`).join('')}</div>`;
  } else if (st === 'done') {
    main = `<span class="cv3-timer-name">${nm}</span><span class="cv3-timer-done">Zeit abgelaufen</span>`;
    actions = btn('timer-plus', '+1 Min.', 'Eine Minute dazugeben', 'cv3-tbtn--plus', `data-timer="${escapeAttr(id)}"`) + btn('cook-timer-ack', 'OK', `Timer ${name} beenden`, 'cv3-tbtn--ok');
  } else {
    main = `<span class="cv3-timer-name">${st === 'paused' ? '<span class="cv3-timer-paused">Pausiert</span>' : nm}</span><b class="cv3-timer-left" data-timer-label="${escapeAttr(id)}">${fmtClock(t.remaining)}</b>`;
    actions = (st === 'running' ? btn('cook-timer-pause', 'Pause', `Timer ${name} pausieren`) : btn('cook-timer-resume', 'Fortsetzen', `Timer ${name} fortsetzen`))
      + btn('timer-plus', '+1 Min.', 'Eine Minute dazugeben', 'cv3-tbtn--plus', `data-timer="${escapeAttr(id)}"`) + cancel;
  }
  return `<div class="cv3-timer" data-cook-timer="${escapeAttr(id)}" data-seconds="${seconds}" data-name="${escapeAttr(name)}" data-state="${st}"><div class="cv3-timer-row">${clock}<span class="cv3-timer-main">${main}</span><span class="cv3-timer-actions">${actions}</span></div>${extra}</div>`;
}
function cookStepTimersHtml(step, idx, title, titleIsReal) {
  const specs = cookTimerSpecs(step, idx, title, titleIsReal);
  state.cookTimerSpecs = {};   // für die Zeilen-Aktualisierung ohne Neuzeichnen
  specs.forEach(sp => { state.cookTimerSpecs[sp.id] = sp; });
  if (!specs.length) return '';
  return `<div class="cv3-timers">${specs.map(sp => cookTimerRowHtml(sp.id, cookChosenSeconds(sp), sp.name, sp)).join('')}</div>`;
}
// Zustandswechsel (Start, Pause, Ablauf) ohne ganzes Neuzeichnen: nur die Zeile ersetzen
function cookRefreshTimerRows(id) {
  let replaced = false;
  document.querySelectorAll(`.cv3-timer[data-cook-timer="${cssAttr(id)}"]`).forEach(row => {
    const now = cookTimerState(state.timers[id]);
    if (row.dataset.state === now) return;
    const hadFocus = row.contains(document.activeElement);
    const spec = row.closest('.cv3-card') && state.cookTimerSpecs ? state.cookTimerSpecs[id] : null;
    const tmp = document.createElement('div');
    tmp.innerHTML = cookTimerRowHtml(id, spec && now === 'idle' ? cookChosenSeconds(spec) : (parseInt(row.dataset.seconds, 10) || 0), row.dataset.name || '', spec);
    const fresh = tmp.firstElementChild;
    row.replaceWith(fresh); replaced = true;
    fresh.querySelectorAll('[data-action]').forEach(b => b.addEventListener('click', onAction));
    if (hadFocus) { const b = fresh.querySelector('button'); if (b) try { b.focus({ preventScroll: true }); } catch (e) {} }
  });
  if (replaced && typeof cookObserveTimers === 'function') cookObserveTimers();   // nur bei Zustandswechsel, nicht jede Sekunde
}
function cookTimerPause(id) {
  const t = state.timers[id];
  if (!t || !t.running) return;
  if (t.endTime <= Date.now()) { tickTimer(id); return; }   // eigentlich schon abgelaufen (gedrosselter Hintergrund): Ablauf statt Pause
  t.remaining = Math.max(0, Math.round((t.endTime - Date.now()) / 1000));
  t.running = false;
  if (t.intervalId) clearInterval(t.intervalId);
  t.intervalId = null;
  SavoraNative.cancelTimer(id);   // pausiert: keine Mitteilung bei gesperrtem Telefon
  SavoraNative.haptic('light');
  updateTimerChipDOM(id);
  refreshCookTimerBar();
  setTimeout(saveCookProgress, 0);
}
// Abbrechen: genau diesen Timer beenden, mit «Rückgängig» (Schutz vor Versehen, ohne Rückfrage)
function cookTimerCancel(id) {
  const t = state.timers[id];
  if (!t) return;
  const snap = Object.assign({}, t, { intervalId: null });
  if (t.running && t.endTime) snap.remaining = Math.max(0, Math.round((t.endTime - Date.now()) / 1000));
  if (t.intervalId) clearInterval(t.intervalId);
  delete state.timers[id];
  SavoraNative.cancelTimer(id);
  if (typeof _cookAlarm !== 'undefined' && _cookAlarm && _cookAlarm.ids && _cookAlarm.ids.has(id)) { _cookAlarm.ids.delete(id); if (!_cookAlarm.ids.size) cookAlarmStop(); }
  cookRefreshTimerRows(id); refreshCookTimerBar(); setTimeout(saveCookProgress, 0);
  const name = cookTimerName(id, snap);
  if (typeof showUndoToast === 'function') showUndoToast(`Timer «${name}» beendet`, () => {
    if (state.timers[id]) return;
    const wasRunning = snap.running && snap.endTime > Date.now();
    state.timers[id] = Object.assign(snap, { running: false, done: !wasRunning && snap.running ? true : snap.done });
    if (wasRunning) { snap.remaining = Math.max(1, Math.round((snap.endTime - Date.now()) / 1000)); startTimer(id, snap.total); }
    cookRefreshTimerRows(id); refreshCookTimerBar(); setTimeout(saveCookProgress, 0);
  }, () => {});
}
// Zurücksetzen: zurück auf die ursprüngliche Dauer, pausiert (startet nicht von selbst)
function cookTimerReset(id) {
  const t = state.timers[id];
  if (!t) return;
  if (t.intervalId) clearInterval(t.intervalId);
  SavoraNative.cancelTimer(id);
  Object.assign(t, { running: false, done: false, intervalId: null, ack: false, remaining: t.base || t.total, total: t.base || t.total, endTime: null });
  if (typeof _cookAlarm !== 'undefined' && _cookAlarm && _cookAlarm.ids && _cookAlarm.ids.has(id)) { _cookAlarm.ids.delete(id); if (!_cookAlarm.ids.size) cookAlarmStop(); }
  updateTimerChipDOM(id); refreshCookTimerBar(); setTimeout(saveCookProgress, 0);
}

/* ---------- Alle Timer (alle Rezepte) und feste Leiste über der Navigation ---------- */
function cookTimerMeta(id, t) {
  if (t && t.meta && t.meta.recipeId) return t.meta;
  let best = null;   // ältere Timer ohne Metadaten: Rezept über das längste passende ID-Präfix
  (state.recipes || []).forEach(r => { if (String(id).indexOf(r.id + '-') === 0 && (!best || r.id.length > best.id.length)) best = r; });
  if (!best) return null;
  const m = /^(\d+)-/.exec(String(id).slice(best.id.length + 1));
  return { recipeId: best.id, stepIdx: m ? parseInt(m[1], 10) : 0, label: best.title || '' };
}
function cookTimerName(id, t) {
  t = t || state.timers[id];
  if (t && t.name) return t.name;
  const meta = cookTimerMeta(id, t);
  const r = meta && state.recipes.find(x => x.id === meta.recipeId);
  if (r) {
    const steps = cookSteps(r); const s = steps[meta.stepIdx];
    if (s) {
      const sp = cookTimerSpecs(s, meta.stepIdx, cookStepTitle(s, meta.stepIdx), !!s._section, r.id).find(x => x.id === id);
      if (sp) return sp.name;
      return cookStepTitle(s, meta.stepIdx);
    }
  }
  return 'Timer';
}
function cookAllTimers() {
  const rank = e => e.st === 'done' && !e.t.ack ? 0 : e.st === 'running' ? 1 : e.st === 'paused' ? 2 : 3;
  return Object.keys(state.timers || {}).map(id => {
    const t = state.timers[id]; if (!t) return null;
    const meta = cookTimerMeta(id, t); if (!meta || !(state.recipes || []).some(r => r.id === meta.recipeId)) return null;
    const st = cookTimerState(t);
    if (st === 'done' && t.ack) return null;
    const remaining = t.running && t.endTime ? Math.max(0, Math.round((t.endTime - Date.now()) / 1000)) : (t.remaining || 0);
    return { id, t, meta, st, remaining, name: cookTimerName(id, t) };
  }).filter(Boolean).sort((a, b) => rank(a) - rank(b) || a.remaining - b.remaining);
}
// Sichtbarkeit der Timerzeilen in der Karte: nur sichtbare Timer fehlen in der Leiste (keine zwei gleichen Countdowns)
let cookVisibleTimerIds = new Set(), _cookIO = null;
function cookObserveTimers() {
  const scroll = document.querySelector('.cv3 .cv3-scroll');
  if (_cookIO) { _cookIO.disconnect(); _cookIO = null; }
  cookVisibleTimerIds = new Set();
  if (!scroll || !('IntersectionObserver' in window)) return;
  const rows = scroll.querySelectorAll('.cv3-card .cv3-timer[data-cook-timer]');
  rows.forEach(row => { const b = row.getBoundingClientRect(), s = scroll.getBoundingClientRect(); if (b.top >= s.top && b.bottom <= s.bottom) cookVisibleTimerIds.add(row.dataset.cookTimer); });
  _cookIO = new IntersectionObserver((entries) => {
    let changed = false;
    entries.forEach(en => { const id = en.target.dataset.cookTimer; const vis = en.intersectionRatio > 0.6; if (vis !== cookVisibleTimerIds.has(id)) { changed = true; if (vis) cookVisibleTimerIds.add(id); else cookVisibleTimerIds.delete(id); } });
    if (changed) refreshCookTimerBar();
  }, { root: scroll, threshold: [0, 0.6, 1] });
  rows.forEach(row => _cookIO.observe(row));
}
function cookTimerBarHtml(r, idx) {
  const all = cookAllTimers();
  const hidden = all.filter(e => !cookVisibleTimerIds.has(e.id));
  if (!hidden.length) return '';
  const top = hidden[0];
  const other = top.meta.recipeId !== state.activeRecipeId;
  const rTitle = other ? ((state.recipes.find(x => x.id === top.meta.recipeId) || {}).title || '') : '';
  const label = `${top.name}${rTitle ? ' · ' + rTitle : ''}`;
  const status = top.st === 'done' ? 'Zeit abgelaufen' : top.st === 'paused' ? 'pausiert' : 'läuft';
  const main = `<button type="button" class="cv3-otimer ${top.st === 'done' ? 'is-done' : ''}" data-action="cook-timer-goto" data-timer-id="${escapeAttr(top.id)}" aria-label="${escapeAttr(`Timer ${label}, ${status}${top.st !== 'done' ? ', noch ' + fmtClock(top.remaining) : ''}. Zum Timer`)}">
      <span class="cv3-timer-icon" aria-hidden="true">${ICONS.clock}</span><span class="cv3-otimer-name">${escapeHtml(label)}</span>
      ${top.st === 'done' ? '<span class="cv3-timer-done">Zeit abgelaufen</span>' : `<b class="cv3-timer-left ${top.st === 'paused' ? 'is-paused' : ''}" data-timer-label="${escapeAttr(top.id)}">${fmtClock(top.remaining)}</b>`}</button>`;
  const more = all.length > 1 ? `<button type="button" class="cv3-otimer-more" data-action="cook-sheet" data-sheet="timers" aria-haspopup="dialog" aria-label="Alle ${all.length} Timer anzeigen">Timer (${all.length})</button>` : '';
  return main + more;
}

/* ---------- Fortschritt ---------- */
function cookProgressHtml(idx, total) {
  const label = `Schritt ${idx + 1} von ${total}`;
  if (total > COOK_SEGMENT_MAX) {
    return `<div class="cv3-bar cv3-bar--line" role="progressbar" aria-label="Fortschritt" aria-valuemin="1" aria-valuemax="${total}" aria-valuenow="${idx + 1}" aria-valuetext="${label}"><span style="width:${Math.round(((idx + 1) / total) * 100)}%"></span></div>`;
  }
  return `<div class="cv3-bar" role="progressbar" aria-label="Fortschritt" aria-valuemin="1" aria-valuemax="${total}" aria-valuenow="${idx + 1}" aria-valuetext="${label}">${Array.from({ length: total }, (_, n) => `<span class="${n < idx ? 'is-done' : n === idx ? 'is-current' : ''}"></span>`).join('')}</div>`;
}

/* ---------- Fenster (Sheets): Alle Schritte, Alle Zutaten, Timer, Mehr ---------- */
function cookSheetHtml(r, steps, idx) {
  const html = cookSheetInner(r, steps, idx);
  if (!html) return '';
  // Fenster liegen über dem Kochmodus (gleiche Grundebene wie Modale): wie «Zutaten anpassen» eine Ebene höher.
  // v0.97: fester Kopf mit sichtbarem «Schliessen» (nicht nur Wischen oder Tippen daneben)
  return html.replace('class="modal-backdrop"', 'class="modal-backdrop modal-backdrop--top cv3-sheet"')
    .replace(/<h2 class="modal-title" id="([^"]+)">([\s\S]*?)<\/h2>/, (m0, hid, title) => `<div class="cv3-sheet-head"><h2 class="modal-title" id="${hid}">${title}</h2><button type="button" class="cv3-icon cv3-sheet-close" data-action="close-modal" aria-label="Schliessen">${ICONS.x}</button></div>`);
}
function cookSheetInner(r, steps, idx) {
  const m = state.modal;
  if (!m || m.type !== 'cook-sheet') return '';
  const checked = checkedSetFor(r.id);
  const factor = servingsFactor(r, currentServings(r));
  if (m.sheet === 'steps') {
    return sheet('cookStepsTitle', 'Alle Schritte', `<ol class="cv3-steplist">${steps.map((s, n) => `<li>
        <button type="button" class="cv3-steplist-btn ${n === idx ? 'is-current' : ''}" data-action="cook-sheet-goto" data-idx="${n}" ${n === idx ? 'aria-current="step"' : ''}>
          <span class="cv3-steplist-no" aria-hidden="true">${n + 1}</span>
          <span class="cv3-steplist-text"><span class="cv3-steplist-title">${escapeHtml(cookStepTitle(s, n))}${n === idx ? ' <span class="cv3-steplist-now">Aktuell</span>' : ''}</span><span class="cv3-steplist-sub">${escapeHtml(String(s.text || ''))}</span></span>
        </button></li>`).join('')}</ol>`);
  }
  if (m.sheet === 'ings') {
    const step = steps[idx];
    const here = new Set(cookMatch(r, step).items.map(i => i._index));
    const groups = getIngredientGroups(r);
    const titles = hasNamedGroups(r);
    const body = groups.map(g => `${titles && g.title ? `<h3 class="cv3-sheet-group">${escapeHtml(g.title)}</h3>` : ''}<ul class="cv3-ings">${g.ingredients.filter(i => String(i.name || '').trim()).map(i => {
      const row = cookIngRowHtml(r, i, factor, checked, false);
      return here.has(i._index) ? row.replace('class="cv3-ing"', 'class="cv3-ing is-here"').replace('<span class="cv3-ing-name">', '<span class="cv3-ing-here">In diesem Schritt</span><span class="cv3-ing-name">') : row;
    }).join('')}</ul>`).join('');
    return sheet('cookIngsTitle', 'Alle Zutaten', body || '<p class="hint-line">Für dieses Rezept sind keine Zutaten erfasst.</p>');
  }
  if (m.sheet === 'timers') {
    const items = cookAllTimers();
    const err = m.error ? `<p class="cv3-form-err" role="alert">${escapeHtml(m.error)}</p>` : '';
    const rows = items.map(e => {
      const rr = state.recipes.find(x => x.id === e.meta.recipeId);
      const where = e.meta.recipeId !== r.id ? `${rr ? rr.title : 'Rezept'}, Schritt ${e.meta.stepIdx + 1}` : `Schritt ${e.meta.stepIdx + 1}`;
      return `<div class="cv3-timer-sheetrow">${cookTimerRowHtml(e.id, e.t.total || 0, e.name)}
        <div class="cv3-timer-links"><button type="button" class="text-btn cv3-gostep" data-action="cook-timer-goto" data-timer-id="${escapeAttr(e.id)}">Zu ${escapeHtml(where)}</button>${e.st !== 'done' ? `<button type="button" class="text-btn cv3-gostep" data-action="cook-timer-reset" data-timer-id="${escapeAttr(e.id)}">Zurücksetzen</button>` : ''}</div></div>`;
    }).join('');
    return sheet('cookTimersTitle', 'Timer', `${items.length ? `<div class="cv3-timers cv3-timers--sheet">${rows}</div>` : '<p class="hint-line">Kein Timer läuft.</p>'}
      <form class="cv3-newtimer" data-cook-newtimer novalidate>
        <h3 class="cv3-menu-label">Eigener Timer</h3>
        <div class="cv3-newtimer-row">
          <label class="cv3-field"><span>Name</span><input type="text" id="cookNewTimerName" maxlength="40" placeholder="z.B. Sauce" autocomplete="off"></label>
          <label class="cv3-field cv3-field--min"><span>Minuten</span><input type="number" id="cookNewTimerMin" min="1" max="600" step="1" inputmode="numeric" required></label>
        </div>
        ${err}
        <button type="button" class="cv3-btn cv3-btn--primary cv3-btn--small" data-action="cook-timer-new">Timer starten</button>
      </form>`);
  }
  if (m.sheet === 'menu') {
    const step = steps[idx];
    const scale = state.cookScale || 0;
    const wl = state.wakeLock ? 'Bildschirm bleibt beim Kochen an.' : (state.wakeLockUnsupported ? 'Dein Gerät kann den Bildschirm hier nicht anlassen.' : '');
    const links = typeof cookLinkTargets === 'function' ? cookLinkTargets(r.id) : [];
    return sheet('cookMenuTitle', 'Optionen', `<div class="cv3-menu">
        <fieldset class="cv3-scale"><legend class="cv3-menu-label">Schriftgrösse</legend><div class="cv3-seg">${['Normal', 'Gross', 'Sehr gross'].map((l, n) => `<button type="button" class="cv3-seg-btn ${n === scale ? 'is-on' : ''}" data-action="cook-font-set" data-scale="${n}" aria-pressed="${n === scale}">${l}</button>`).join('')}</div></fieldset>
        <div class="menu-list">
          ${step && step._sourceIndex !== undefined ? `<button type="button" class="menu-item" data-action="cook-edit-step-ings" data-idx="${step._sourceIndex}">${ICONS.edit}<span>Zutaten für diesen Schritt anpassen</span></button>` : ''}
          ${links && links.length && typeof cookLinksButtonHtml === 'function' ? `<button type="button" class="menu-item" data-action="cook-links" data-id="${escapeAttr(r.id)}">${ICONS.link}<span>Passt dazu (${links.length})</span></button>` : ''}
          ${typeof cookVoiceSupported === 'function' && cookVoiceSupported() ? `<button type="button" class="menu-item" data-action="cook-voice-control" aria-pressed="${!!state.cookVoiceControl}">${ICONS.mic || ''}<span>Sprachsteuerung ${state.cookVoiceControl ? 'aus' : 'ein'}<span class="menu-item-hint">«weiter», «zurück», «Timer»</span></span></button>` : ''}
        </div>
        ${wl ? `<p class="cv3-menu-note">${escapeHtml(wl)}</p>` : ''}
      </div>`);
  }
  return '';
}

/* ---------- Abschluss und Vorbereitung (gleiche Karte, gleiche Farben) ---------- */
function cookShellHtml(r, inner, nav, extraCls) {
  return `<div class="cookmode-overlay cv3 ${extraCls || ''} cook-scale-${state.cookScale || 0}" role="main" aria-label="Kochmodus">
    <div class="cv3-head">
      <button type="button" class="cv3-icon" data-action="exit-cook" aria-label="Kochmodus schliessen">${ICONS.x}</button>
      <h1 class="cv3-title">${escapeHtml(r.title || 'Rezept')}</h1>
      <span class="cv3-icon-spacer" aria-hidden="true"></span>
    </div>
    <div class="cookmode-body cv3-scroll">${inner}</div>
    <div class="cv3-foot"><div class="cv3-nav">${nav}</div></div>
  </div>`;
}
function cookFinishHtml(r) {
  return cookShellHtml(r, `<section class="cv3-card cv3-finish">
      <h2 class="cv3-step-title">Guten Appetit.</h2>
      <p class="cv3-finish-line">${escapeHtml(r.title || 'Rezept')} ist fertig.</p>
      ${r.lastCookedAt ? `<p class="cv3-finish-last">Zuletzt gekocht am ${escapeHtml(new Date(r.lastCookedAt).toLocaleDateString('de-CH', { day: 'numeric', month: 'long', year: 'numeric' }))}</p>` : ''}
      <div class="field cook-note-field"><label for="cookRunNote">Notiz zu diesem Kochdurchgang (optional)</label>
        <textarea id="cookRunNote" rows="3" placeholder="z.B. 15 Minuten länger backen"></textarea></div>
    </section>`,
    `<button type="button" class="cv3-btn cv3-btn--ghost cv3-btn--wide" data-action="exit-cook">Später</button>
     <button type="button" class="cv3-btn cv3-btn--primary" data-action="cook-complete" data-id="${escapeAttr(r.id)}">Als gekocht speichern</button>`, 'cv3--finish');
}
function cookMiseHtml(r) {
  const set = (state.cookMiseChecked && state.cookMiseChecked[r.id]) || new Set();
  const factor = servingsFactor(r, currentServings(r));
  const ings = realIngredients(r);
  const rows = ings.map(i => {
    const idx = r.ingredients.indexOf(i);
    const parts = cookIngParts(i.name);
    const amt = scaledAmountLine(i, factor);
    const on = set.has(idx);
    return `<li class="cv3-ing"><button type="button" class="cv3-ing-btn ${on ? 'is-checked' : ''}" data-action="cook-mise-toggle" data-idx="${idx}" role="checkbox" aria-checked="${on}" aria-label="${escapeAttr(i.name + (amt ? ', ' + amt : ''))}">
        <span class="cv3-box" aria-hidden="true">${ICONS.check}</span>
        <span class="cv3-ing-main"><span class="cv3-ing-name">${escapeHtml(parts.main)}</span></span>
        ${amt ? `<span class="cv3-ing-amt">${escapeHtml(amt)}</span>` : ''}
        ${parts.note ? `<span class="cv3-ing-note">${escapeHtml(cookUpperFirst(parts.note))}</span>` : ''}</button></li>`;
  }).join('');
  return cookShellHtml(r, `<section class="cv3-card cv3-mise">
      <h2 class="cv3-step-title">Alles bereit?</h2>
      <p class="cv3-mise-hint">Lege die Zutaten bereit und hake sie ab. <span id="cookMiseCount">${set.size} von ${ings.length} bereit</span></p>
      <ul class="cv3-ings">${rows}</ul>
    </section>`,
    `<button type="button" class="cv3-btn cv3-btn--ghost cv3-btn--wide" data-action="cook-mise-done">Überspringen</button>
     <button type="button" class="cv3-btn cv3-btn--primary" data-action="cook-mise-done">Los geht's ${ICONS.arrowRight}</button>`, 'cv3--mise');
}

/* ---------- Hauptansicht ---------- */
function cookCardView() {
  const r = state.recipes.find(x => x.id === state.activeRecipeId);
  if (!r) { state.view = 'home'; return homeView(); }
  if (state.cookFinished) return cookFinishHtml(r);
  const steps = cookSteps(r);
  const total = Math.max(steps.length, 1);
  const idx = Math.min(state.cookStepIndex, total - 1);
  if (state.cookMise && idx !== 0) state.cookMise = false;   // Sprung zu einem anderen Schritt beendet die Vorbereitung
  if (state.cookMise && idx === 0) return cookMiseHtml(r);
  const step = steps[idx] || { text: 'Für dieses Rezept sind noch keine Schritte erfasst.' };
  const isLast = idx >= total - 1;
  const title = steps.length ? cookStepTitle(step, idx) : 'Keine Schritte';
  const checked = checkedSetFor(r.id);
  const factor = servingsFactor(r, currentServings(r));
  const match = cookMatch(r, step);
  const counts = match.items.length ? cookIngStepCounts(r, steps) : new Map();
  const ingRows = match.items.map(i => cookIngRowHtml(r, i, factor, checked, (counts.get(i._index) || 0) > 1)).join('');
  const sugg = match.items.length && !match.fixed ? `<span class="cv3-sugg">${match.ambiguous ? 'Vorschlag, nicht eindeutig' : 'Vorgeschlagen'}</span>` : '';
  // unsichere Zuordnung (z. B. «Zucker» bei mehreren Zuckerarten): keine erfundene Zutat, dezenter Weg zur Korrektur
  const unsure = !match.fixed && match.ambiguous && step._sourceIndex !== undefined ? `<p class="cv3-unsure">Zuordnung unsicher. <button type="button" class="cv3-link cv3-link--inline" data-action="cook-edit-step-ings" data-idx="${step._sourceIndex}">Zutaten anpassen</button></p>` : '';
  const timers = steps.length ? cookStepTimersHtml(step, idx, title, !!step._section) : '';
  const next = !isLast && steps[idx + 1] ? cookStepTitle(steps[idx + 1], idx + 1) : '';
  const other = cookTimerBarHtml(r, idx);
  const refModal = state.modal && state.modal.type === 'step-ings' ? stepIngredientsModal(r, state.modal.stepIndex) : '';
  const linkModal = typeof cookLinkModalHtml === 'function' ? cookLinkModalHtml(r) : '';   // v84: «Passt dazu» als Vorschau
  return `${refModal}${linkModal}${cookSheetHtml(r, steps, idx)}<div class="cookmode-overlay cv3 cook-scale-${state.cookScale || 0}" role="main" aria-label="Kochmodus">
    <div class="cv3-head">
      <button type="button" class="cv3-icon" data-action="exit-cook" aria-label="Kochmodus schliessen">${ICONS.x}</button>
      <h1 class="cv3-title">${escapeHtml(r.title || 'Rezept')}</h1>
      <button type="button" class="cv3-icon" data-action="cook-sheet" data-sheet="menu" aria-haspopup="dialog" aria-label="Optionen: Schriftgrösse und mehr">${ICONS.moreH}</button>
    </div>
    <div class="cv3-progress">
      <div class="cv3-progress-row"><span class="cv3-count"><span aria-hidden="true">${idx + 1} von ${total}</span><span class="sr-only cookmode-progress" aria-live="polite">Schritt ${idx + 1} von ${total}: ${escapeHtml(title)}</span></span>
        <button type="button" class="cv3-link" data-action="cook-sheet" data-sheet="steps" aria-haspopup="dialog">Alle Schritte</button></div>
      ${cookProgressHtml(idx, total)}
    </div>
    <div class="cookmode-body cv3-scroll">
      <article class="cv3-card" aria-labelledby="cv3StepTitle">
        <h2 class="cv3-step-title" id="cv3StepTitle">${escapeHtml(title)}</h2>
        <div class="cv3-text">${cookTextHtml(step.text)}</div>
        ${timers ? `<div class="cv3-section--timer">${timers}</div>` : ''}
        ${ingRows ? `<div class="cv3-section"><h3 class="cv3-label">Für diesen Schritt${sugg}</h3><ul class="cv3-ings">${ingRows}</ul></div>` : ''}
        ${unsure}
      </article>
      <button type="button" class="cv3-link cv3-allings" data-action="cook-sheet" data-sheet="ings" aria-haspopup="dialog">Alle Zutaten</button>
      ${next ? `<button type="button" class="cv3-next" data-action="cook-next" aria-label="${escapeAttr(`Weiter zu Schritt ${idx + 2}: ${next}`)}"><span>Danach: ${escapeHtml(next)}</span><span class="cv3-chev" aria-hidden="true">${ICONS.chevronRight}</span></button>` : ''}
    </div>
    <div class="cv3-foot">
      <div class="cook-timerbar cv3-otimers" id="cookTimerBar" ${other ? '' : 'hidden'}>${other}</div>
      <nav class="cv3-nav" aria-label="Schritte">
        <button type="button" class="cv3-btn cv3-btn--ghost cv3-btn--back" data-action="cook-prev" ${idx === 0 ? 'disabled' : ''} aria-label="Vorheriger Schritt">${ICONS.arrowLeft}</button>
        <button type="button" class="cv3-btn cv3-btn--primary" data-action="${isLast ? 'cook-finish' : 'cook-next'}">${isLast ? `Fertig ${ICONS.check}` : `Weiter ${ICONS.arrowRight}`}</button>
      </nav>
    </div>
  </div>`;
}

/* ---------- v0.97: alle Timer (alle Rezepte) überstehen Neuladen ----------
   Zusätzlich zum Kochfortschritt (nur aktuelles Rezept) liegt ein schlanker Stand aller Timer im Browser.
   Gespeichert werden nur Zeiten und Namen, keine Rezeptdaten. Älterer Stand wird nicht gelöscht, nur ergänzt. */
const COOK_TIMERS_KEY = 'savora-cook-timers';
function cookSaveAllTimers() {
  const all = {};
  Object.entries(state.timers || {}).forEach(([id, t]) => {
    if (!t || (t.done && t.ack)) return;
    const remaining = t.running && t.endTime ? Math.max(0, Math.round((t.endTime - Date.now()) / 1000)) : (t.remaining || 0);
    all[id] = { total: t.total, remaining, endTime: t.running ? t.endTime : null, running: !!t.running, done: !!t.done, name: t.name || null, base: t.base || t.total, meta: t.meta || null };
  });
  try { localStorage.setItem(COOK_TIMERS_KEY, JSON.stringify({ savedAt: Date.now(), timers: all })); } catch (e) {}
}
function cookRestoreAllTimers() {
  let data = null;
  try { data = JSON.parse(localStorage.getItem(COOK_TIMERS_KEY) || 'null'); } catch (e) { data = null; }
  if (!data || !data.timers) return;
  Object.entries(data.timers).forEach(([id, s]) => {
    if (!s || state.timers[id]) return;   // schon vorhanden (z. B. aus dem Kochfortschritt): nichts doppelt
    const base = { total: s.total, base: s.base || s.total, name: s.name || undefined, meta: s.meta || undefined, intervalId: null };
    if (s.running && s.endTime) {
      const left = Math.round((s.endTime - Date.now()) / 1000);
      if (left > 0) { state.timers[id] = Object.assign(base, { remaining: left, running: false, done: false }); startTimer(id, s.total); }
      else state.timers[id] = Object.assign(base, { remaining: 0, running: false, done: true, ack: false });   // abgelaufen, während Savora zu war
    } else state.timers[id] = Object.assign(base, { remaining: s.remaining, running: false, done: !!s.done, ack: false });
  });
  if (typeof refreshCookTimerBar === 'function') refreshCookTimerBar();
}
/* v0.97: Schritt und Häkchen je Rezept (der Kochfortschritt hat nur einen Platz; beim Wechsel über die Timerleiste geht so nichts verloren) */
const COOK_POS_KEY = 'savora-cook-positions';
function cookPositions() { try { return JSON.parse(localStorage.getItem(COOK_POS_KEY) || '{}') || {}; } catch (e) { return {}; } }
function cookSavePosition() {
  const rid = state.activeRecipeId; if (!rid || state.view !== 'cookmode' || state.cookFinished) return;
  const all = cookPositions();
  all[rid] = { step: state.cookStepIndex || 0, checked: Array.from((state.checkedIngredients && state.checkedIngredients[rid]) || []), savedAt: Date.now() };
  Object.keys(all).forEach(k => { if (Date.now() - (all[k].savedAt || 0) > 14 * 86400000) delete all[k]; });   // alte Einträge nach 14 Tagen weg
  try { localStorage.setItem(COOK_POS_KEY, JSON.stringify(all)); } catch (e) {}
}
function cookForgetPosition(rid) { const all = cookPositions(); if (all[rid]) { delete all[rid]; try { localStorage.setItem(COOK_POS_KEY, JSON.stringify(all)); } catch (e) {} } }
if (typeof saveCookProgress === 'function' && !saveCookProgress.__allTimers) {   // jeder gesicherte Kochfortschritt sichert auch alle Timer und die Position
  const _saveCookProgress = saveCookProgress;
  saveCookProgress = function () { const res = _saveCookProgress.apply(this, arguments); cookSaveAllTimers(); cookSavePosition(); return res; };
  saveCookProgress.__allTimers = true;
}
window.addEventListener('load', () => { try { cookRestoreAllTimers(); } catch (e) {} });
