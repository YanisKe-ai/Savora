/* ---------- Konservativer Namensabgleich fuer die Einkaufsliste (Singular/Plural) ---------- */
function isSimpleGermanPluralPair(a, b) {
  // Deckt genau die haeufigen Faelle ab (Tomate/Tomaten, Zwiebel/Zwiebeln) ohne
  // generisches Wortstamm-Raten, das faelschlich unterschiedliche Zutaten verschmelzen koennte.
  return a + 'n' === b || a + 'en' === b || b + 'n' === a || b + 'en' === a;
}

function ingredientNamesMatch(nameA, nameB) {
  const a = (nameA || '').trim().toLowerCase().replace(/\s+/g, ' ');
  const b = (nameB || '').trim().toLowerCase().replace(/\s+/g, ' ');
  if (!a || !b) return false;
  if (a === b) return true;
  return isSimpleGermanPluralPair(a, b);
}

/* Gemeinsame Namensgleichheit fuer Rezept-, Plan- und manuelle Eintraege. Zusaetzlich zum einfachen Singular/Plural-Abgleich
   gilt die konservative Identitaet aus ingredient-identity.js (ingNamesSame: nur «gleich»). */
function shoppingSameIngredient(nameA, nameB) { return ingredientNamesMatch(nameA, nameB) || (typeof ingNamesSame === 'function' && ingNamesSame(nameA, nameB)); }

/* Gemeinsamer Kern: nimmt eine Menge (exakt oder Bereich) in die Einkaufsliste auf. Bereiche werden mit
   beiden Grenzen gefuehrt und beim Zusammenfuehren Grenze fuer Grenze addiert.
   Zielzeilen: offen (nicht abgehakt, nicht «vorhanden») und nicht in ihrer Menge von Hand umgeschrieben (edited).
   Von Hand eingetragene Zeilen (manual) duerfen eine Menge dazubekommen, ihr Name und Bereich bleiben unangetastet.
   Mengenlose Angaben (Salz) verschmelzen nur mit mengenlosen Zeilen, ohne eine Summe zu erfinden. */
function shoppingFindMatch(name, unit) {
  const canonical = normalizeUnit(unit);
  return state.shopping.find(x => {
    if (x.checked || x.have || x.edited || !qtyIsNumeric(shopQty(x))) return false;   // geaenderte Zeilen werden nie ueberschrieben
    if (!shoppingSameIngredient(x.name, name)) return false;
    const xc = normalizeUnit(x.unit);
    if (canonical && xc) return unitDimension(canonical) === unitDimension(xc);
    if (!canonical && !xc) return (x.unit || '').trim().toLowerCase() === (unit || '').trim().toLowerCase();
    return false;
  }) || null;
}
// Mengenlose Zeile gleichen Namens (und gleicher Einheit, meist keine), in die eine weitere mengenlose Angabe einfliesst
function shoppingFindQtylessMatch(name, unit) {
  const u = (unit || '').trim().toLowerCase();
  return state.shopping.find(x => {
    if (x.checked || x.have || x.edited) return false;
    if (x.amount !== '' && x.amount != null) return false;
    return shoppingSameIngredient(x.name, name) && (x.unit || '').trim().toLowerCase() === u;
  }) || null;
}
// Menge in die Einheit des Zielartikels bringen (beide Grenzen); null = nicht umrechenbar
function shoppingConvertQty(q, fromUnit, toUnit) {
  const fc = normalizeUnit(fromUnit), tc = normalizeUnit(toUnit);
  if (!fc || !tc || fc === tc) return q;
  const lo = convertAmountExplicit(q.min, fc, tc), hi = convertAmountExplicit(q.max, fc, tc);
  return (lo === null || hi === null) ? null : { kind: lo === hi ? 'exact' : 'range', min: lo, max: hi };
}
function shoppingApplyQty(item, q) {
  const f = shopFieldsFromQty(q);
  item.amount = f.amount;
  if (f.amountMax !== undefined) item.amountMax = f.amountMax; else delete item.amountMax;
}

/* ---------- Beitraege (item.sources): jede Zeile weiss, woraus sie besteht ----------
   Beitrag = { recipeId, title, amount, amountMax?, unit, ref?, ing?, manual? }.
   ref = Rezept-ID bzw. «Rezept@Datum:Eintrag-ID» (Wochenplan), ing = Zutatenname (klein); manual = von Hand eingetragen.
   Alte Zeilen ohne Beitraege werden beim ersten Zusammenfuehren aus ihrer eigenen Menge gebildet. */
function shoppingBaseSource(item) {
  const src = { recipeId: item.recipeId || null, title: '', amount: item.amount === undefined ? '' : item.amount, unit: item.unit || '' };
  if (item.amountMax) src.amountMax = item.amountMax;
  if (item.manual) src.manual = true;
  return src;
}
function shoppingEnsureSources(item) {
  if (!Array.isArray(item.sources) || !item.sources.length) item.sources = [shoppingBaseSource(item)];
  return item.sources;
}
function shoppingSourceQty(src) { return shopQty({ amount: src.amount, amountMax: src.amountMax, unit: src.unit }); }
// Differenz a - b (beide Grenzen einzeln), nie unter 0
function qtySubClamp(a, b) {
  if (!qtyIsNumeric(a) || !qtyIsNumeric(b)) return null;
  const min = Math.max(0, qtyRound(a.min - b.min)), max = Math.max(min, qtyRound(a.max - b.max));
  return { kind: min === max ? 'exact' : 'range', min, max };
}
// Summe aller Beitraege in der Einheit der Zeile; null = ein Beitrag laesst sich nicht umrechnen
function shoppingSumSources(item) {
  let total = null;
  for (const s of item.sources || []) {
    const sq = shoppingSourceQty(s);
    if (!qtyIsNumeric(sq)) continue;   // mengenlose Beitraege (Salz) zaehlen nicht mit
    const c = shoppingConvertQty(sq, s.unit, item.unit);
    if (!c) return null;
    total = total ? qtyAdd(total, c) : c;
  }
  return total;
}
/* Einen Beitrag aus einer zusammengefuehrten Zeile nehmen: die anderen bleiben, die Menge wird neu berechnet.
   Liefert false, wenn es der letzte Beitrag war (dann entfernt der Aufrufer die ganze Zeile). */
async function shoppingRemoveSource(item, index) {
  const src = item.sources && item.sources[index];
  if (!src) return false;
  if (item.sources.length <= 1) return false;
  const before = shopQty(item);
  item.sources.splice(index, 1);
  const hadQty = qtyIsNumeric(shoppingSourceQty(src));
  if (hadQty) {
    let next = null;
    if (!item.edited) next = shoppingSumSources(item);   // frisch aus den uebrigen Beitraegen
    if (!next) {   // von Hand geaendert (oder nicht umrechenbar): den entfernten Anteil abziehen
      const c = shoppingConvertQty(shoppingSourceQty(src), src.unit, item.unit);
      next = c ? qtySubClamp(before, c) : null;
    }
    if (next) shoppingApplyQty(item, next);
    else { item.amount = ''; delete item.amountMax; }
  }
  await dbPutShopping(item);
  return true;
}
// Beitrag aus demselben Rezept bzw. Plan-Eintrag (ref) und derselben Zutat suchen (offene Zeilen); touched = schon behandelte Beitraege dieses Durchlaufs
function shoppingFindSourceByRef(ref, name, touched) {
  const key = String(name || '').trim().toLowerCase();
  for (const item of state.shopping) {
    if (item.checked) continue;
    const src = (item.sources || []).find(s => s && s.ref === ref && s.ing === key && !(touched && touched.has(s)));
    if (src) return { item, source: src };
  }
  return null;
}
// Gleiche Quelle, aber andere Menge (z.B. Portionen im Plan geaendert)?
function shoppingSourceChanged(hit, q, unit) {
  const old = shoppingSourceQty(hit.source), nw = q;
  if (!qtyIsNumeric(old) || !qtyIsNumeric(nw)) return false;
  const conv = shoppingConvertQty(nw, unit, hit.source.unit);
  return !conv || qtyRound(conv.min) !== qtyRound(old.min) || qtyRound(conv.max) !== qtyRound(old.max);
}
// Beitrag an Ort und Stelle ersetzen: Zeilensumme = alt - bisheriger Beitrag + neuer Beitrag. false = nicht umrechenbar (dann normal hinzufuegen)
async function shoppingUpdateSource(item, oldSrc, newSrc, newQ) {
  if (!newQ) return true;
  const newConv = shoppingConvertQty(newQ, newSrc.unit, item.unit);
  if (!newConv) return false;
  let total = shopQty(item);
  const oldQ = shoppingSourceQty(oldSrc);
  if (qtyIsNumeric(oldQ)) {
    const oldConv = shoppingConvertQty(oldQ, oldSrc.unit, item.unit);
    if (!oldConv) return false;
    total = qtySubClamp(total, oldConv);
  }
  total = qtyIsNumeric(total) ? qtyAdd(total, newConv) : newConv;
  if (!total) return false;
  shoppingApplyQty(item, total);
  oldSrc.amount = newSrc.amount; oldSrc.unit = newSrc.unit;
  if (newSrc.amountMax) oldSrc.amountMax = newSrc.amountMax; else delete oldSrc.amountMax;
  await dbPutShopping(item);
  return true;
}
/* Bereich einer Zutat, den der Nutzer von Hand gewaehlt hat (sectionUser): bei spaeterer gleicher Zutat wiederverwenden.
   Es gibt keinen eigenen Speicher dafuer; gemerkt wird, solange eine Zeile mit dieser Wahl auf der Liste steht. */
function shoppingRememberedSection(name) {
  const hit = state.shopping.find(x => x.section && x.sectionUser && shoppingSameIngredient(x.name, name));
  return hit ? hit.section : '';
}
/* Eigene Eingabe (Name, Menge, Einheit): fliesst in eine passende offene Zeile (gleiche Regeln wie Rezept und Plan),
   sonst neue Zeile. Liefert { item, merged }. */
async function addManualShoppingItem(parsed) {
  const q = shopQty({ amount: parsed.amount, amountMax: parsed.amountMax, unit: parsed.unit });
  const numeric = qtyIsNumeric(q);
  const qtyless = !numeric && (parsed.amount === '' || parsed.amount == null);
  const source = { recipeId: null, title: '', amount: numeric ? q.min : '', unit: parsed.unit || '', manual: true };
  if (numeric && q.max > q.min) source.amountMax = q.max;
  const match = numeric ? shoppingFindMatch(parsed.name, parsed.unit) : (qtyless ? shoppingFindQtylessMatch(parsed.name, parsed.unit) : null);
  if (match) {
    const conv = numeric ? shoppingConvertQty(q, parsed.unit, match.unit) : q;
    if (conv !== null) {
      shoppingEnsureSources(match);
      if (numeric) shoppingApplyQty(match, qtyAdd(shopQty(match), conv));
      match.sources.push(source);
      await dbPutShopping(match);
      return { item: match, merged: true };
    }
  }
  const item = { id: uid(), name: parsed.name, amount: parsed.amount, ...(parsed.amountMax !== undefined ? { amountMax: parsed.amountMax } : {}), unit: parsed.unit, checked: false, recipeId: null, createdAt: Date.now(), sources: [source], manual: true };
  const sec = shoppingRememberedSection(parsed.name);
  if (sec) { item.section = sec; item.sectionUser = true; }
  await dbPutShopping(item);
  state.shopping.push(item);
  return { item, merged: false };
}

async function addRecipeIngredientsToShopping(r, servings) {
  // Gleicher Weg wie die Auswahl im Einkauf-Fenster: gleiche Zusammenfuehrung, Beitraege (sources) bleiben erhalten
  await addSelectionToShopping(shoppingSelectionFor(r, servings));
}

/* ---------- Einkaufsliste: Kategorisierung nach Supermarkt-Bereich ---------- */
const CATEGORY_ORDER = ['Obst & Gemüse', 'Fleisch & Fisch', 'Milchprodukte & Eier', 'Getreide & Backwaren', 'Konserven & Trockenware', 'Gewürze & Öle', 'Tiefkühl', 'Getränke', 'Sonstiges'];

const CATEGORY_KEYWORDS = {
  'Obst & Gemüse': ['zwiebel', 'knoblauch', 'tomate', 'kartoffel', 'karotte', 'rüebli', 'paprika', 'salat', 'gurke', 'apfel', 'banane', 'zitrone', 'limette', 'spinat', 'pilz', 'champignon', 'avocado', 'sellerie', 'lauch', 'brokkoli', 'ingwer', 'chili', 'petersilie', 'basilikum', 'koriander', 'kräuter', 'beere', 'orange', 'birne', 'kürbis', 'zucchini', 'aubergine', 'peperoni'],
  'Fleisch & Fisch': ['huhn', 'poulet', 'rind', 'schwein', 'hackfleisch', 'faschiert', 'lachs', 'fisch', 'speck', 'bacon', 'wurst', 'pute', 'garnelen', 'crevetten', 'thunfisch'],
  'Milchprodukte & Eier': ['milch', 'butter', 'käse', 'joghurt', 'sahne', 'rahm', 'quark', 'ei', 'eier', 'frischkäse', 'mozzarella', 'parmesan', 'feta', 'crème fraîche'],
  'Getreide & Backwaren': ['mehl', 'reis', 'nudel', 'pasta', 'spaghetti', 'brot', 'haferflocken', 'couscous', 'quinoa', 'backpulver', 'hefe', 'zucker', 'toast', 'brötchen'],
  'Konserven & Trockenware': ['kichererbsen', 'linsen', 'bohnen', 'kokosmilch', 'tomatenmark', 'passata', 'brühe', 'bouillon', 'dose', 'nüsse', 'mandeln'],
  'Gewürze & Öle': ['salz', 'pfeffer', 'öl', 'olivenöl', 'essig', 'curry', 'paprikapulver', 'zimt', 'muskat', 'senf', 'sojasauce', 'honig', 'gewürz'],
  'Tiefkühl': ['tiefkühl', 'tiefgekühlt', 'tk-'],
  'Getränke': ['wasser', 'wein', 'saft', 'bier', 'limonade'],
};

function categorizeIngredient(name) {
  const s = (name || '').toLowerCase();
  for (const cat of CATEGORY_ORDER) {
    const keywords = CATEGORY_KEYWORDS[cat];
    if (keywords && keywords.some(k => s.includes(k))) return cat;
  }
  return 'Sonstiges';
}

/* ---------- Paket 37: Sicherung und Wiederherstellung der Einkaufsliste (fuer «Rueckgaengig») ---------- */
function shoppingSnapshot() { return JSON.parse(JSON.stringify(state.shopping)); }
// Stellt die Liste exakt wieder her: fehlende Zeilen zurueckschreiben, neu entstandene entfernen, geaenderte ersetzen.
async function shoppingRestore(snapshot) {
  const keep = new Set(snapshot.map(i => i.id));
  for (const cur of state.shopping.slice()) if (!keep.has(cur.id)) await dbDeleteShopping(cur.id);
  for (const item of snapshot) await dbPutShopping(item);
  await loadShopping();
}
// Bereits uebernommen? Quelle = Rezept (+ Wochenplan-Eintrag) und Zutatenname; abgehakte Zeilen zaehlen nicht mehr (schon gekauft).
function shoppingSourceKey(ref, name) { return String(ref || '') + '|' + String(name || '').trim().toLowerCase(); }
function shoppingSourceKeys() {
  const keys = new Set();
  state.shopping.forEach(i => { if (i.checked) return; (i.sources || []).forEach(s => { if (s && s.ref) keys.add(shoppingSourceKey(s.ref, s.ing)); }); });
  return keys;
}
