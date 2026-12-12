/* Gemeinsame, konservative Zutatenidentitaet (Vorratsabgleich, Einkaufs-Zusammenfuehrung, spaeter Naehrwerte).
   Eine Stelle, wenige Regeln, keine zweite Synonymliste: Basis ist normalizeIngredientPhrase (ingredient-normalizer.js,
   inkl. Schweizer Synonyme). Hier kommen nur drei Dinge dazu: Mengenwoerter aus dem Namen nehmen («Salz nach Geschmack»),
   Knoblauchzehe(n) = Knoblauch, Plural/Singular.

   ingIdentityKey(name)  -> Schluessel (Kleinschrift), '' wenn nichts uebrig bleibt. Reihenfolge der Woerter bleibt (stabile Vorrats-IDs)
   ingKeyRelation(ka, kb)-> wie ingRelation, aber fuer fertige Schluessel (Woerter werden zum Vergleichen sortiert, Zustand roh/gekocht ignoriert)
   ingRelation(a, b)     -> 'gleich' | 'verwandt' | 'verschieden'
       gleich       dieselbe Zutat (Schluessel gleich, oder einfacher Plural: Zwiebel/Zwiebeln, Ei/Eier, Knoblauch/Knoblauchzehen)
       verwandt     eine ist Teil/Ableitung der anderen (Zitrone/Zitronensaft, Rahm/Vollrahm, Butter/Buttermilch).
                    NICHT gleich: wer «verwandt» als «gleich» behandelt, rechnet falsch. Anzeigen und Hinweise ja, Mengen nie gleichsetzen.
       verschieden  alles andere, ausdruecklich auch Rahm gegen pflanzlichen Ersatz (Rahmersatz, Hafer-Cuisine, vegane Sahne)
   ingNamesSame(a, b)    -> true nur bei 'gleich' (Adapter fuer Vorrat und Einkauf)
   ingLegacyOptional(i)  -> repariert zur Laufzeit «Optional: 30 g Parmesan» (Menge im Namen) als Kopie, schreibt nichts zurueck

   Mengen: «gleich» heisst NICHT umrechenbar. Zehe <-> Gramm, g <-> ml und Frucht <-> Saft werden hier nie umgerechnet
   (siehe units.js, unitDimension). */

// Mengen- und Zusatzwoerter, die nicht zur Identitaet gehoeren
const ING_ID_QUALITY_RE = /\b(?:nach (?:geschmack|belieben|bedarf)|bei bedarf|etwas|ein wenig|ein bisschen|eine? prise|ein paar|einige|zum (?:bestreuen|servieren|garnieren|anbraten|braten|bestreichen|anrichten)|optional|ca|circa)\b/g;
// Ersatzprodukte: nie gleich dem Original
const ING_ID_SUBSTITUTE_RE = /ersatz|pflanzlich|vegan|alternative|\b(?:hafer|soja|mandel|kokos|reis|cashew)\w*\s*(?:cuisine|drink|rahm|sahne|milch|creme|crème)|cuisine/;

const ING_ID_QTY_RE = /^\s*(?!0\d)\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?\s*(?:kg|g|gr|mg|l|dl|cl|ml|el|tl|stk|stück|prise|prisen|zehen?|bund)?\s+(?=\p{L})/iu;   // Menge, die versehentlich im Namen steht
function ingStripQty(t) { return t.replace(ING_ID_QTY_RE, ''); }
function ingIdentityKey(name) {
  let raw = String(name == null ? '' : name).trim();
  if (!raw) return '';
  raw = ingStripQty(raw);
  let c = '';
  try { c = normalizeIngredientPhrase(raw).canonicalIngredient || ''; } catch (e) { c = ''; }
  c = (c || raw).toLowerCase().replace(ING_ID_QUALITY_RE, ' ').replace(/[(),;:]/g, ' ').replace(/\s+/g, ' ').trim();
  c = ingStripQty(c);
  c = c.replace(/\bknoblauch(?:zehen?|knollen?)\b/g, 'knoblauch');
  if (!c) return '';
  return c;
}

// Einfacher Plural eines einzelnen Wortes (Zwiebel/Zwiebeln, Tomate/Tomaten, Ei/Eier); bewusst klein
function ingIdPluralPair(a, b) {
  if (a === b) return true;
  if (a.length < 2 || b.length < 2) return false;
  const nen = a.length >= 3 && b.length >= 3;   // «Ei» und «Ein» nicht gleichsetzen; «Ei»/«Eier» bleibt
  return (nen && (a + 'n' === b || a + 'en' === b || b + 'n' === a || b + 'en' === a)) || a + 'er' === b || b + 'er' === a;
}

function ingStates(name) {
  try { return (normalizeIngredientPhrase(name).nutritionRelevantStates || []).slice().sort().join('|'); } catch (e) { return ''; }
}
/* Namensebene: wie ingKeyRelation, plus Zustand. «Spaghetti, gekocht» und «trockene Spaghetti» sind dieselbe Zutat in anderem Zustand
   (Naehrwerte und Mengen unterscheiden sich) und gelten deshalb nur als 'verwandt'. */
function ingRelation(a, b) {
  const r = ingKeyRelation(ingIdentityKey(a), ingIdentityKey(b));
  if (r === 'gleich' && ingStates(a) !== ingStates(b)) return 'verwandt';
  return r;
}
function ingKeyRelation(ka, kb) {
  ka = String(ka || '').split(' ').filter(Boolean).sort().join(' ');
  kb = String(kb || '').split(' ').filter(Boolean).sort().join(' ');
  if (!ka || !kb) return 'verschieden';
  const sa = ING_ID_SUBSTITUTE_RE.test(ka), sb = ING_ID_SUBSTITUTE_RE.test(kb);
  if (sa !== sb) return 'verschieden';   // Original gegen Ersatzprodukt
  if (ka === kb) return 'gleich';
  const wa = ka.split(' '), wb = kb.split(' ');
  if (wa.length === wb.length && wa.every((w, i) => ingIdPluralPair(w, wb[i]))) return 'gleich';
  // verwandt: ein Wort der einen Zutat ist Wortanfang oder Wortende eines laengeren Wortes der anderen (zitron|saft, voll|rahm)
  const stem = (w) => w.replace(/(?:en|n|e)$/, '');
  const related = (xs, ys) => xs.some(x => { const s = stem(x); return s.length >= 4 && ys.some(y => y !== x && y.length > s.length && (y.startsWith(s) || y.endsWith(x))); });
  const subset = (xs, ys) => xs.length < ys.length && xs.every(x => ys.includes(x));   // «saurer rahm» ist eine Art «rahm»
  if (subset(wa, wb) || subset(wb, wa) || related(wa, wb) || related(wb, wa)) return 'verwandt';
  return 'verschieden';
}
function ingNamesSame(a, b) { return ingRelation(a, b) === 'gleich'; }

/* Bereits gespeicherte Zeile «Optional: 30 g Parmesan» (Menge steckt im Namen, Menge/Einheit leer): als Kopie lesen.
   Gibt null zurueck, wenn nichts zu reparieren ist. Die Kopie behaelt den Originaltext (_orig, nicht aufzaehlbar). */
const ING_LEGACY_OPTIONAL_RE = /^\s*(?:optional(?:e[rsn]?)?|wer mag)\s*(?::|–|—|-)?\s+(.+)$/i;
function ingLegacyOptional(ing) {
  if (!ing || typeof ing.name !== 'string') return null;
  if (String(ing.amount == null ? '' : ing.amount).trim() || String(ing.unit || '').trim()) return null;
  const m = ING_LEGACY_OPTIONAL_RE.exec(ing.name);
  if (!m || typeof qtyParseLine !== 'function') return null;
  const p = qtyParseLine(m[1]);
  if (!p || !String(p.amount || '').trim() || !String(p.name || '').trim()) return null;
  const copy = { ...ing, amount: p.amount, unit: p.unit || '', name: /\boptional\b/i.test(p.name) ? p.name : p.name + ' (optional)' };
  Object.defineProperty(copy, '_orig', { value: ing.name, enumerable: false });
  return copy;
}
/* Wendet ingLegacyOptional auf alle Zutaten eines Rezepts an (im Speicher; DB bleibt unveraendert). Gibt dasselbe Rezept zurueck. */
function ingRepairLegacyOptional(recipe) {
  if (!recipe || !Array.isArray(recipe.ingredients)) return recipe;
  recipe.ingredients = recipe.ingredients.map(i => ingLegacyOptional(i) || i);
  return recipe;
}
