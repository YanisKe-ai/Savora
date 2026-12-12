"""Kochmodus-Ueberarbeitung (Helfer Zutaten): Schritt-Zutaten-Zuordnung konservativ und allgemein.
Spezifitaet (Zuckerarten), Gruppen, Zweckzutaten, optionale Zutaten, rueckblickende Erwaehnungen, Rest, Mengen an der Fundstelle."""
import asyncio, os, sys
os.environ.setdefault('SAVORA_TEST_PORT', '47010')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

TESTREZEPTE = os.path.join(TESTS, 'kochmodus_testrezepte.js')
# Zuordnung je Schritt: ["Name[Gruppe]", ...] (Name gekuerzt auf das erste Wort ohne Komma/Klammer)
MATCH_JS = """(id) => { const r = state.recipes.find(x => x.id === id);
  return r.steps.map((s, i) => { const m = stepIngredientMatch(r, r.steps[i]);
    return { amb: m.ambiguous, fixed: m.fixed, items: m.items.map(x => ({ n: String(x.name).split(/[,(]/)[0].trim(), g: x._group || '', rest: !!x._rest, unc: !!x._uncertain, at: x._at, len: x._len })) }; }); }"""
STEPS_JS = """() => Array.from(document.querySelectorAll('.step-list-v2 .step-item')).map(li => li.querySelector('.step-body p').textContent.replace(/\\s+/g, ' ').trim())"""
SYN = """(def) => { const r = emptyRecipe(); r.id = def.id; r.title = def.id; r.servings = def.servings || 4;
  r.ingredients = def.ing.map(a => ({ amount: a[0], unit: a[1], name: a[2] })); r.steps = def.steps.map(t => ({ text: t }));
  if (def.refs) r.steps[0].ingredientRefs = def.refs;
  return dbPut(r).then(() => loadRecipes()); }"""
def names(m): return [x['n'] + ('[' + x['g'] + ']' if x['g'] and x['g'] != 'Zutaten' else '') for x in m['items']]

async def show(page, rid):
    await page.evaluate("(rid) => { state.activeRecipeId = rid; state.view = 'detail'; state.detailTab = 'steps'; render(); }", rid)
    await page.wait_for_selector('.step-list-v2 .step-item')

async def main():
    async with async_playwright() as p:
        b, ctx = await open_ctx(p, 390, 844)
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page); await page.evaluate(open(SEED_PATH).read())
        await page.evaluate(open(TESTREZEPTE).read())

        # ---- Testfall A: Cinnamon Rolls
        m = await page.evaluate(MATCH_JS, 't_cin')
        n = [names(x) for x in m]
        check('Cinnamon 1: Teigzutaten, nur Teig-Zucker/-Salz/-Butter', n[0] == ['Milch[Teig]', 'Instant-Trockenhefe[Teig]', 'Ei[Teig]', 'Butter[Teig]', 'Zucker[Teig]', 'Salz[Teig]', 'Weizenmehl[Teig]'], n[0])
        check('Cinnamon 1: nichts mehrdeutig', not m[0]['amb'])
        check('Cinnamon 2: Weizenmehl als Rest', n[1] == ['Weizenmehl[Teig]'] and m[1]['items'][0]['rest'], m[1])
        check('Cinnamon 3: keine Zutaten', n[2] == [], n[2])
        check('Cinnamon 4: Fuellung (Butter, brauner Zucker, Zimt, optionales Salz) + Mehl zum Ausrollen',
              n[3] == ['Butter[Füllung]', 'brauner Zucker[Füllung]', 'Zimt[Füllung]', 'Salz[Füllung]', 'etwas Mehl zum Ausrollen[Zusätzlich]'], n[3])
        check('Cinnamon 5: gefettete Form -> Butter zum Einfetten', n[4] == ['etwas Butter zum Einfetten[Zusätzlich]'], n[4])
        check('Cinnamon 6: nichts', n[5] == [], n[5])
        check('Cinnamon 7: nur Vollrahm', n[6] == ['Vollrahm[Übergiessen]'], n[6])
        check('Cinnamon 8: Glasur (Frischkaese, Butter, Puderzucker, Vanille), kein anderer Zucker', n[7] == ['Frischkäse[Glasur]', 'Butter[Glasur]', 'Puderzucker[Glasur]', 'Vanilleextrakt[Glasur]'], n[7])
        # ---- Testfall B: Karamellsauce
        m = await page.evaluate(MATCH_JS, 't_kar')
        n = [names(x) for x in m]
        check('Karamell 1: nur weisser Zucker', n[0] == ['weisser Zucker'] and not m[0]['amb'], (n[0], m[0]['amb']))
        check('Karamell 2: Butter', n[1] == ['Butter'], n[1])
        check('Karamell 3: Vollmilch und Vollrahm', n[2] == ['Vollmilch', 'Vollrahm'], n[2])
        check('Karamell 4: nur brauner Zucker, keine Milch (rueckblickend)', n[3] == ['brauner Zucker'], n[3])
        check('Karamell 5: Salz', n[4] == ['Salz'], n[4])
        # ---- Testfall C: keine Verschlechterung
        m = await page.evaluate(MATCH_JS, 't_pas')
        n = [names(x) for x in m]
        check('Zitronenpasta: Spaghetti / Knoblauch, Olivenoel, Rahm / Parmesan', n == [['Spaghetti'], ['Knoblauch', 'Olivenöl', 'Rahm'], ['Parmesan']], n)

        # ---- Rezeptansicht: Mengen an der richtigen Stelle
        await show(page, 't_cin')
        s = await page.evaluate(STEPS_JS)
        check('Ansicht Cinnamon 4: braunen Zucker 100 g, kein Salz/Zucker aus dem Teig', 'braunen Zucker 100 g' in s[3] and '50 g' not in s[3] and 'Salz ½' not in s[3], s[3])
        check('Ansicht Cinnamon 8: Puderzucker 120 g', 'Puderzucker 120 g' in s[7] and '50 g' not in s[7], s[7])
        check('Ansicht Cinnamon 1: Mengen der Teigzutaten', 'Milch 120 ml' in s[0] and 'Zucker 50 g' in s[0] and 'Salz ½ TL' in s[0], s[0])
        check('Ansicht Cinnamon 2: keine Menge nach "Restliches Mehl"', 'Mehl 2' not in s[1] and s[1].startswith('5–7 Minuten kneten. Restliches Mehl nur'), s[1])
        await page.evaluate("() => { state.servingsOverride['t_cin'] = 12; render(); }")
        s2 = await page.evaluate(STEPS_JS)
        check('Ansicht Cinnamon, Portionen verdoppelt', 'braunen Zucker 200 g' in s2[3] and 'Puderzucker 240 g' in s2[7] and 'Milch 240 ml' in s2[0], (s2[3], s2[7]))
        await page.evaluate("() => { state.servingsOverride['t_cin'] = 6; render(); }")
        s3 = await page.evaluate(STEPS_JS)
        check('Ansicht Cinnamon, zurueck: keine Drift', s3 == s, '')
        await show(page, 't_kar')
        s = await page.evaluate(STEPS_JS)
        check('Ansicht Karamell: Weissen Zucker 70 g / Braunen Zucker 130 g', 'Weissen Zucker 70 g' in s[0] and 'Braunen Zucker 130 g' in s[3] and '70 g' not in s[3], (s[0][:40], s[3][:50]))
        check('Ansicht Karamell 4: keine Menge nach "Milch"', 'Milch 60' not in s[3] and 'Milch ' + '60' not in s[3], s[3])
        await page.evaluate("() => { state.servingsOverride['t_kar'] = 8; render(); }")
        s2 = await page.evaluate(STEPS_JS)
        check('Ansicht Karamell, Portionen verdoppelt', 'Weissen Zucker 140 g' in s2[0] and 'Braunen Zucker 260 g' in s2[3], (s2[0][:40], s2[3][:50]))

        # ---- Synthetische Faelle
        await page.evaluate(SYN, {'id': 't_syn1', 'ing': [['70', 'g', 'weisser Zucker'], ['130', 'g', 'brauner Zucker'], ['60', 'g', 'Butter']],
            'steps': ['Zucker mit der Butter verrühren.', 'Den weissen Zucker und die Butter verrühren.', 'Braunen Zucker unterrühren.']})
        m = await page.evaluate(MATCH_JS, 't_syn1'); n = [names(x) for x in m]
        check('synthetisch: blosses «Zucker» bei nur qualifizierten Sorten: keine Zuordnung, mehrdeutig', n[0] == ['Butter'] and m[0]['amb'], (n[0], m[0]['amb']))
        check('synthetisch: «weissen Zucker» / «Braunen Zucker» eindeutig', n[1] == ['weisser Zucker', 'Butter'] and not m[1]['amb'] and n[2] == ['brauner Zucker'], (n[1], n[2]))
        await page.evaluate(SYN, {'id': 't_syn2', 'ing': [['70', 'g', 'weisser Zucker']], 'steps': ['Den Zucker schmelzen.']})
        m = await page.evaluate(MATCH_JS, 't_syn2'); check('synthetisch: einzige Zuckerart wird bei «Zucker» zugeordnet', names(m[0]) == ['weisser Zucker'], names(m[0]))
        await page.evaluate(SYN, {'id': 't_syn3', 'ing': [['50', 'g', 'Zucker'], ['100', 'g', 'brauner Zucker'], ['120', 'g', 'Puderzucker']],
            'steps': ['Zucker einrühren.', 'Puderzucker sieben.', 'Mit braunem Zucker bestreuen.']})
        m = await page.evaluate(MATCH_JS, 't_syn3'); n = [names(x) for x in m]
        check('synthetisch: unqualifiziertes «Zucker» gewinnt vor brauner/Puder', n[0] == ['Zucker'] and n[1] == ['Puderzucker'] and n[2] == ['brauner Zucker'], n)
        # feste Zuordnung bleibt unveraendert (auch gegen den Text)
        await page.evaluate(SYN, {'id': 't_syn4', 'ing': [['50', 'g', 'Zucker'], ['100', 'g', 'brauner Zucker']], 'refs': ['idx:1'], 'steps': ['Zucker einrühren.']})
        m = await page.evaluate(MATCH_JS, 't_syn4')
        check('feste Zuordnung hat Vorrang und bleibt', m[0]['fixed'] and names(m[0]) == ['brauner Zucker'], m[0])
        # Zweckzutat
        await page.evaluate(SYN, {'id': 't_syn5', 'ing': [['250', 'g', 'Mehl'], ['', '', 'etwas Mehl zum Ausrollen'], ['', '', 'Butter zum Einfetten']],
            'steps': ['Das Mehl mit Wasser mischen.', 'Teig auf bemehlter Fläche ausrollen.', 'Eine gefettete Form füllen.', 'Mehl nochmals nachgeben.']})
        m = await page.evaluate(MATCH_JS, 't_syn5'); n = [names(x) for x in m]
        check('Zweckzutat: blosses «Mehl» meint die Hauptzutat', n[0] == ['Mehl'] and n[3] == ['Mehl'], (n[0], n[3]))
        check('Zweckzutat nur mit Zweck im Schritt', n[1] == ['etwas Mehl zum Ausrollen'] and n[2] == ['Butter zum Einfetten'], (n[1], n[2]))
        # einzige Zweckzutat wird wie bisher ueber ihr Wort gefunden
        await page.evaluate(SYN, {'id': 't_syn6', 'ing': [['2', 'EL', 'Öl zum Braten']], 'steps': ['Das Öl erhitzen.']})
        m = await page.evaluate(MATCH_JS, 't_syn6'); check('einzige Zweckzutat wird gefunden', names(m[0]) == ['Öl zum Braten'], names(m[0]))
        # optionale Zutat nur mit Rueckhalt
        await page.evaluate(SYN, {'id': 't_syn7', 'ing': [['1', 'Prise', 'Salz (optional)'], ['1', '', 'Ei']], 'steps': ['Das Ei verquirlen und optional Salz zugeben.', 'Mit Salz würzen.']})
        m = await page.evaluate(MATCH_JS, 't_syn7'); n = [names(x) for x in m]
        check('optionales Salz mit «optional» im Schritt', n[0] == ['Salz', 'Ei'] or n[0] == ['Salz (optional)', 'Ei'], n[0])
        # rueckblickende Erwaehnung nur bei frueherer Zuordnung
        await page.evaluate(SYN, {'id': 't_syn8', 'ing': [['100', 'ml', 'Milch'], ['50', 'g', 'Butter']], 'steps': ['Butter schmelzen.', 'Sollten sich beim Hinzufügen der Butter Klumpen gebildet haben, rühren.', 'Wenn die Sauce dick geworden ist, Milch zugeben.']})
        m = await page.evaluate(MATCH_JS, 't_syn8'); n = [names(x) for x in m]
        check('rueckblickend: Butter in Schritt 2 erzeugt kein item', n[1] == [], n[1])
        check('Bedingungssatz mit noch nie genannter Milch: weiterhin item', n[2] == ['Milch'], n[2])
        # Rest + Position
        await page.evaluate(SYN, {'id': 't_syn9', 'ing': [['300', 'g', 'Mehl']], 'steps': ['Mehl einrühren, dann das übrige Mehl nach Bedarf.', 'Restliches Mehl ergänzen.']})
        m = await page.evaluate(MATCH_JS, 't_syn9')
        check('Rest: «übrige/Restliches Mehl»', m[1]['items'][0]['rest'] and not m[0]['items'][0]['rest'] and m[0]['items'][0]['at'] == 0 and m[0]['items'][0]['len'] == 4, m)

        # Mengen nur an der zugeordneten Erwaehnung (synthetische Ansicht)
        await page.evaluate(SYN, {'id': 't_syn10', 'ing': [['50', 'g', 'Zucker'], ['120', 'g', 'Puderzucker']], 'steps': ['Zucker mit Puderzucker mischen, den Zucker nicht schmelzen.']})
        await show(page, 't_syn10'); s = await page.evaluate(STEPS_JS)
        check('Menge genau an der ersten Erwaehnung, nicht doppelt', s[0] == 'Zucker 50 g mit Puderzucker 120 g mischen, den Zucker nicht schmelzen.', s)

        # Originaldaten unveraendert
        same = await page.evaluate("() => { const r = state.recipes.find(x => x.id === 't_kar'); return r.steps[3].text.includes('Sollten sich beim Hinzufügen der Milch') && !('ingredientRefs' in r.steps[3]); }")
        check('Originaltext und Rezeptdaten unveraendert', same)
        check('keine JS-Fehler', not errs, errs)
        await b.close()
asyncio.run(main())
print('\nFEHLER:', FAIL if FAIL else 'keine'); sys.exit(1 if FAIL else 0)
