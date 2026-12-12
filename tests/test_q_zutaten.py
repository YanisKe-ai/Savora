"""Qualitaetsupgrade (Helfer A Zutaten): A01-A06, B01, B02, B12 und negative Faelle.
Fixture: Zitronenpasta (Importtext aus dem Auftrag, hier eingebettet). Alles im isolierten Testprofil."""
import asyncio, os, sys
os.environ.setdefault('SAVORA_TEST_PORT', '56010')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

FIX = """QA Test – Zitronenpasta
Für 2 Personen
Vorbereitung: 10 Minuten
Kochzeit: 15 Minuten
Gesamtzeit: 25 Minuten

Zutaten:
250 g Spaghetti
1/2 Zitrone
1,5 EL Olivenöl
100 ml Rahm
2 Knoblauchzehen
Salz nach Geschmack
Optional: 30 g Parmesan

Zubereitung:
1. Spaghetti 10 Minuten kochen.
2. Knoblauch in Olivenöl 2 Minuten dünsten. Rahm und Zitronensaft dazugeben.
3. Pasta untermischen und mit Parmesan servieren.

Tipp: Etwas Kochwasser aufbewahren."""

ING_TEXT = """() => Array.from(document.querySelectorAll('.ing-list li')).map(li => li.textContent.replace(/\\s+/g, ' ').trim())"""
async def detail(page, rid, servings=None):
    await page.evaluate("([rid, n]) => { if (n) state.servingsOverride[rid] = n; else delete state.servingsOverride[rid]; state.activeRecipeId = rid; state.view = 'detail'; state.detailTab = 'ingredients'; render(); }", [rid, servings])
    await page.wait_for_selector('.ing-list li')
    return await page.evaluate(ING_TEXT)

async def main():
    async with async_playwright() as p:
        b, ctx = await open_ctx(p, 390, 844)
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page); await page.evaluate(open(SEED_PATH).read())

        # ---- A01: Import, Speichern, neu Oeffnen
        r = await page.evaluate("""async (t) => { const d = parseFreeTextRecipe(t); d.id = 'q_zp'; await dbPut(d); await loadRecipes();
          const x = state.recipes.find(i => i.id === 'q_zp'); const raw = await dbGetAll();
          return { ing: x.ingredients.map(i => [i.amount, i.unit, i.name]), steps: x.steps.map(s => s.text), notes: x.notes, title: x.title, serv: x.servings, t: x.timeMinutes, prep: x.prepMinutes, cook: x.cookMinutes, raw: (x._import || {}).raw === t,
                   saved: raw.find(i => i.id === 'q_zp').ingredients.map(i => i.name) }; }""", FIX)
        check('A01: 7 Zutaten', len(r['ing']) == 7, r['ing'])
        check('A01: 3 Schritte, Tipp getrennt', len(r['steps']) == 3 and 'Kochwasser' in (r['notes'] or '') and not any('Kochwasser' in s for s in r['steps']), (r['steps'], r['notes']))
        check('A01: Zeiten 10/15/25, 2 Personen', (r['prep'], r['cook'], r['t'], r['serv']) == (10, 15, 25, 2), (r['prep'], r['cook'], r['t'], r['serv']))
        check('A01: Originaltext im Entwurf erhalten', r['raw'])
        # ---- B01/A02: Parmesan
        par = [i for i in r['ing'] if i[2].startswith('Parmesan')]
        check('A02: Parmesan = 30 g, Name Parmesan (optional)', par == [['30', 'g', 'Parmesan (optional)']], par)
        opt = await page.evaluate("() => normalizeIngredientPhrase('Parmesan (optional)').optional")
        check('A02: optional abgeleitet', opt is True)
        for line in ['Optional: 30 g Parmesan', 'optional 30 g Parmesan', 'Optional - 30 g Parmesan', '30 g Parmesan (optional)']:
            p1 = await page.evaluate("(l) => parseIngredientLine(l)", line)
            check('B01 Zeile «%s»' % line, (p1['amount'], p1['unit'], p1['name']) == ('30', 'g', 'Parmesan (optional)'), p1)
        sc = await page.evaluate("""() => { const i = { amount: '30', unit: 'g', name: 'Parmesan (optional)' };
          return [scaledAmountLine(i, 1), scaledAmountLine(i, 1.5), scaledAmountLine(i, 1.5 * (2 / 3)), scaledAmountLine(i, 1)]; }""")
        check('A02: 2 -> 3 -> 2 Portionen 30 -> 45 -> 30 g, keine Drift', sc == ['30 g', '45 g', '30 g', '30 g'], sc)
        # ---- A03: Ansicht bei 3 Portionen
        t2 = await detail(page, 'q_zp')
        t3 = await detail(page, 'q_zp', 3)
        txt3 = ' | '.join(t3)
        check('A03: 375 g Spaghetti', '375 g Spaghetti' in txt3, t3)
        check('A03: ¾ Zitrone', '¾ Zitrone' in txt3, t3)
        check('A03: 2 ¼ EL Olivenöl (Leerzeichen wie bisher)', '2 ¼ EL Olivenöl' in txt3, t3)
        check('A03: 150 ml Rahm', '150 ml Rahm' in txt3, t3)
        check('A03: 3 Knoblauchzehen', '3 Knoblauchzehen' in txt3, t3)
        salz = [x for x in t3 if x.startswith('Salz')]
        check('A03: Salz ohne erfundene Menge', salz == ['Salz nach Geschmack'] and not any(w in txt3 for w in ['NaN', 'undefined', 'Infinity']), salz)
        check('A02 Ansicht: Parmesan 45 g (optional)', any(x.startswith('45 g Parmesan') for x in t3), t3)
        t2b = await detail(page, 'q_zp', 2)
        check('A02 Ansicht: zurueck auf 2 identisch, Parmesan 30 g', t2b == t2 and any(x.startswith('30 g Parmesan') for x in t2b), t2b)
        # ---- A04: Bereiche, nach Geschmack
        a4 = await page.evaluate("""() => { const f = (a, u, n) => scaledAmountLine({ amount: a, unit: u, name: 'x' }, n); const p = parseIngredientLine('250–280 g Mehl');
          return { p, r1: f('250-280', 'g', 1), r15: f('250-280', 'g', 1.5), none: f('', '', 2), none1: f('', '', 0.5), frac: f('1/2', '', 1.5), dec: f('1.5', 'EL', 1.5), komma: parseIngredientLine('1,5 EL Olivenöl'), salz: parseIngredientLine('Salz nach Geschmack'), pf: parseIngredientLine('etwas Pfeffer') }; }""")
        check('A04: 250–280 g bleibt Bereich', a4['p']['amount'] == '250-280' and a4['p']['unit'] == 'g', a4['p'])
        check('A04: Bereich skaliert beide Grenzen (375–420 g), Original 250–280', a4['r1'] == '250–280 g' and a4['r15'] == '375–420 g', (a4['r1'], a4['r15']))
        check('A04: ohne Menge bleibt leer (kein 0/NaN)', a4['none'] == '' and a4['none1'] == '', (a4['none'], a4['none1']))
        check('A04: Bruch und Dezimalkomma wie bisher', a4['frac'] == '¾' and a4['dec'] == '2 ¼ EL' and a4['komma']['amount'] == '1.5', (a4['frac'], a4['dec'], a4['komma']))
        check('A04: «nach Geschmack» / «etwas» bleiben im Namen', a4['salz']['amount'] == '' and a4['salz']['name'] == 'Salz nach Geschmack' and a4['pf']['amount'] == '', (a4['salz'], a4['pf']))
        # ---- negative Parser-Faelle
        neg = await page.evaluate("""() => ['Optional: Parmesan', 'Optionale Kräuter', 'Optional: etwas Pfeffer', '7-Kräuter-Mix', 'Optional 2 Eier', 'Optional: 1/2 TL Chili'].map(l => parseIngredientLine(l))""")
        check('Neg: ohne Menge bleibt unveraendert', [neg[0]['amount'], neg[0]['name']] == ['', 'Optional: Parmesan'] and neg[1]['name'] == 'Optionale Kräuter' and neg[2]['name'] == 'Optional: etwas Pfeffer', neg[:3])
        check('Neg: Zahl im Namen (7-Kräuter-Mix) unberuehrt', neg[3]['amount'] == '' and neg[3]['name'] == '7-Kräuter-Mix', neg[3])
        check('B01: «Optional 2 Eier», «Optional: 1/2 TL Chili»', (neg[4]['amount'], neg[4]['name']) == ('2', 'Eier (optional)') and (neg[5]['amount'], neg[5]['unit'], neg[5]['name']) == ('1/2', 'TL', 'Chili (optional)'), (neg[4], neg[5]))
        # ---- B01: alt gespeicherte fehlerhafte Zeile, nur Laufzeit
        leg = await page.evaluate("""async () => { const r = emptyRecipe(); r.id = 'q_leg'; r.title = 'Alt'; r.servings = 2; r.ingredients = [{ amount: '', unit: '', name: 'Optional: 30 g Parmesan' }, { amount: '', unit: '', name: 'Optional: Basilikum' }, { amount: '5', unit: 'g', name: 'Optional: Salz' }]; r.steps = [{ text: 'x' }];
          await dbPut(r); await loadRecipes(); const mem = state.recipes.find(i => i.id === 'q_leg').ingredients; const db = (await dbGetAll()).find(i => i.id === 'q_leg').ingredients;
          return { mem: mem.map(i => [i.amount, i.unit, i.name]), db: db.map(i => [i.amount, i.unit, i.name]), orig: mem[0]._orig }; }""")
        check('B01 alt: Laufzeit liest 30 g Parmesan (optional)', leg['mem'][0] == ['30', 'g', 'Parmesan (optional)'], leg['mem'])
        check('B01 alt: Datenbank unveraendert, Original erhalten', leg['db'][0] == ['', '', 'Optional: 30 g Parmesan'] and leg['orig'] == 'Optional: 30 g Parmesan', leg['db'])
        check('B01 alt: ohne Menge / mit Menge im Feld unveraendert', leg['mem'][1] == ['', '', 'Optional: Basilikum'] and leg['mem'][2] == ['5', 'g', 'Optional: Salz'], leg['mem'])
        tl = await detail(page, 'q_leg', 3)
        check('B01 alt: Ansicht 3 Portionen = 45 g', any(x.startswith('45 g Parmesan') for x in tl), tl)

        # ---- A05/A06: Identitaet
        rel = await page.evaluate("""() => { const R = ingRelation; return {
          kz: R('Knoblauch', 'Knoblauchzehen'), kz2: R('Knoblauchzehe', 'Knoblauch'), zz: R('Zitrone', 'Zitronensaft'), zz2: R('Zitrone', 'Zitrone, Saft'),
          rv: R('Rahm', 'Vollrahm'), rs: R('Rahm', 'Sahne'), re: R('Rahm', 'Pflanzlicher Rahmersatz'), rh: R('Rahm', 'Hafer Cuisine'), rv2: R('Rahm', 'vegane Sahne'),
          pg: R('Spaghetti', 'Spaghetti, gekocht'), pt: R('trockene Spaghetti', 'gekochte Spaghetti'), pp: R('Spaghetti', 'Spaghetti'),
          zw: R('Zwiebel', 'Zwiebeln'), ei: R('Ei', 'Eier'), bm: R('Butter', 'Buttermilch'), mr: R('Mehl', 'Reis'), sz: R('Salz', 'Salz nach Geschmack'), kn: R('Knoblauch', 'Knoblauchpulver'), leer: R('', 'Salz'),
          key: ingIdentityKey('Salz nach Geschmack'), key2: ingIdentityKey('Optional: 30 g Parmesan'), same: ingNamesSame('Zitrone', 'Zitronensaft') }; }""")
        check('A05: Knoblauch = Knoblauchzehen (gleich)', rel['kz'] == 'gleich' and rel['kz2'] == 'gleich', (rel['kz'], rel['kz2']))
        check('A06: Zitrone / Zitronensaft verwandt, nicht gleich', rel['zz'] == 'verwandt' and rel['zz2'] == 'verwandt' and rel['same'] is False, (rel['zz'], rel['zz2']))
        check('A06: Rahm = Sahne, Rahm ~ Vollrahm (verwandt)', rel['rs'] == 'gleich' and rel['rv'] == 'verwandt', (rel['rs'], rel['rv']))
        check('A06: Rahm gegen pflanzlichen Ersatz verschieden', rel['re'] == 'verschieden' and rel['rh'] == 'verschieden' and rel['rv2'] == 'verschieden', (rel['re'], rel['rh'], rel['rv2']))
        check('A06: trockene/gekochte Pasta nur verwandt', rel['pg'] == 'verwandt' and rel['pt'] == 'verwandt' and rel['pp'] == 'gleich', (rel['pg'], rel['pt'], rel['pp']))
        check('Identitaet: Plural gleich, Butter/Buttermilch und Mehl/Reis nicht gleich', rel['zw'] == 'gleich' and rel['ei'] == 'gleich' and rel['bm'] == 'verwandt' and rel['mr'] == 'verschieden' and rel['kn'] == 'verwandt' and rel['leer'] == 'verschieden', rel)
        check('Identitaet: Mengenwoerter/Mengen fallen aus dem Schluessel', rel['sz'] == 'gleich' and rel['key'] == 'salz' and rel['key2'] == 'parmesan', (rel['key'], rel['key2']))
        conv = await page.evaluate("""() => ({ zg: convertAmountExplicit(2, 'zehe', 'g'), gml: convertAmountExplicit(100, 'g', 'ml'), zehen: normalizeUnit('Zehen') })""")
        check('A05: keine Umrechnung Zehe -> g und g -> ml', conv['zg'] is None and conv['gml'] is None, conv)

        # ---- B02: Vorratsabgleich
        pm = await page.evaluate("""async () => { await pantryLoad(true);
          const rz = state.recipes.find(i => i.id === 'q_zp');
          const run = async (names) => { for (const it of pantryVisible().filter(x => !x.always)) await pantryRemove(it.id); await pantryAdd(names); const m = pantryMatches({ recipes: [rz] })[0]; return m ? { total: m.total, have: m.have, missing: m.missing } : null; };
          return { all: await run('Spaghetti, Zitrone, Rahm, Knoblauch'), noKn: await run('Spaghetti, Zitrone, Rahm'), saft: await run('Spaghetti, Zitronensaft, Rahm, Knoblauch'),
                   voll: await run('Spaghetti, Zitrone, Vollrahm, Knoblauch'), hafer: await run('Spaghetti, Zitrone, Hafer Cuisine, Knoblauch'), zehen: await run('Spaghetti, Zitrone, Rahm, Knoblauchzehen'), nurSalz: await run('Zitrone'),
                   dup: await pantryAdd('Knoblauch, Knoblauchzehen, Zwiebel, Zwiebeln') }; }""")
        check('B02: Spaghetti, Zitrone, Rahm, Knoblauch -> 6 von 6 (Parmesan optional, Salz/Öl immer da)', pm['all'] == {'total': 6, 'have': 6, 'missing': []}, pm['all'])
        check('B02: ohne Knoblauch fehlt genau Knoblauchzehen', pm['noKn'] and pm['noKn']['missing'] == ['Knoblauchzehen'] and pm['noKn']['have'] == 5, pm['noKn'])
        check('A06 Vorrat: Zitronensaft deckt Zitrone nicht ab', pm['saft'] and pm['saft']['missing'] == ['1/2 Zitrone'.split(' ', 1)[1]], pm['saft'])
        check('A06 Vorrat: Vollrahm deckt Rahm nicht, Hafer Cuisine auch nicht', pm['voll'] and pm['voll']['missing'] == ['Rahm'] and pm['hafer'] and pm['hafer']['missing'] == ['Rahm'], (pm['voll'], pm['hafer']))
        check('B02: Knoblauchzehen im Vorrat deckt Knoblauchzehen', pm['zehen'] and pm['zehen']['have'] == 6, pm['zehen'])
        check('B02: Salz nach Geschmack zaehlt nicht fehlend (Immer da)', all('Salz' not in m for m in [pm['noKn']['missing'], pm['saft']['missing']]))
        check('B02: Knoblauch/Knoblauchzehen und Zwiebel/Zwiebeln nicht doppelt im Vorrat', pm['dup'] == 2, pm['dup'])
        # Salz aus «Immer da» entfernt -> Salz fehlt wieder (ehrlich)
        ns = await page.evaluate("""async () => { const rz = state.recipes.find(i => i.id === 'q_zp'); const s = pantryVisible().find(x => x.always && x.canonical === 'salz'); await pantryRemove(s.id);
          const m = pantryMatches({ recipes: [rz], items: pantryVisible().concat([{ name: 'Spaghetti', canonical: 'spaghetti' }]) })[0]; return m ? m.missing : null; }""")
        check('B02: Salz aus dem Vorrat entfernt -> Salz nach Geschmack fehlt wieder', ns is not None and 'Salz nach Geschmack' in ns, ns)

        # ---- B12: Singular/Plural
        pl = await page.evaluate("""async () => { await pantryLoad(true); for (const it of pantryVisible().filter(x => !x.always)) await pantryRemove(it.id); await pantryAdd('Spaghetti');
          const out = {}; const head = () => { state.view = 'pantry'; render(); const h = document.querySelector('.pantry-h--cat'); const c = document.querySelector('.pantry-card-count'); return [h ? h.textContent.replace(/\\s+/g, ' ').trim() : '', c ? c.textContent.trim() : '']; };
          const keep = state.recipes; state.recipes = keep.filter(r => r.id === 'q_zp'); out.eins = head();
          const r2 = JSON.parse(JSON.stringify(keep.find(r => r.id === 'q_zp'))); r2.id = 'q_zp2'; r2.title = 'Zweite'; state.recipes = keep.filter(r => r.id === 'q_zp').concat([r2]); out.zwei = head();
          state.recipes = []; out.null = head(); state.recipes = keep; return out; }""")
        check('B12: 1 Rezept (nicht «1 Rezepte»)', 'Rezepte' not in pl['eins'][0] and '1 Rezept' in pl['eins'][0], pl['eins'])
        check('B12: 2 Rezepte', '2 Rezepte' in pl['zwei'][0], pl['zwei'])
        check('B12: 0 -> keine Zahl, keine Mehrzahl-Pannen', '0 Rezept' not in pl['null'][0], pl['null'])

        check('keine Seitenfehler', not errs, errs)
        await b.close()
    print('\nFEHLER:', FAIL) if FAIL else print('\nALLES OK')
    sys.exit(1 if FAIL else 0)
asyncio.run(main())
