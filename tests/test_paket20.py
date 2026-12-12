"""Paket 20: neues Logo, klar getrennte Kopfzeile, Kochbuch-PDF (Nummern, Inhaltsverzeichnis), Timer-Leiste zentriert."""
import asyncio, sys
import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)
async def main():
    async with async_playwright() as p:
        b, c = await open_ctx(p, 390, 844); page = await c.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page); await page.evaluate(open(SEED_PATH).read()); await page.wait_for_timeout(400)
        ev = page.evaluate
        # Handy-Startseite: kein sichtbarer Seitentitel, die Suche steht unter dem Schriftzug
        head = await ev("""() => { const t = document.querySelector('.topbar'); const i = document.querySelector('.top-wordmark'); const h = document.querySelector('.page-title, .home-head .search-field, .home-head .filter-bar'); const tr = t.getBoundingClientRect(), hr = h.getBoundingClientRect();
          return { icon: !!i, border: getComputedStyle(t).borderBottomWidth, gap: Math.round(hr.top - tr.bottom), wm: document.querySelector('.top-wordmark').getBoundingClientRect().width, pt: parseFloat(getComputedStyle(h).fontSize) }; }""")
        check('Kopfzeile: Logo, keine harte Linie, Abstand zum Seitentitel bzw. zur Suche (Handy)', head['icon'] and head['border'] == '0px' and head['gap'] >= 14, str(head))
        check('Wortmarke bleibt zurückhaltend (Handy bewusst vergrössert: 160 bis 176 px breit)', 160 <= head['wm'] <= 176, str(head))
        res = await ev("""async () => { const r = state.recipes.find(x => x.id === 'r_legacy_1'); const out = await buildSinglePdf(r.id, 'off'); return { size: out && out.blob.size, name: out && out.filename }; }""")
        check('Einzelrezept-PDF wird erzeugt', res['size'] and res['size'] > 5000, str(res))
        res = await ev("""async () => { const cb = await buildCookbookPdf('off'); return cb && cb.blob.size; }""")
        check('Kochbuch-PDF wird erzeugt', res and res > 5000, str(res))
        html = await ev("""() => { const r = state.recipes.find(x => x.id === 'r_legacy_1'); const m = pdfBuildModel(r, null); return pvStepUnits(m.steps).map(u => u.html).join(''); }""")
        check('PDF-Schritte haben nummerierte Einträge (1, 2 ...)', html.count('class="pv-step-no"') >= 2 and '>1<' in html)
        toc = await ev("""() => { const d = document.createElement('div'); d.innerHTML = '<section class="pv-page pv-tpl-a"><div class="pv-toc-row"><span class="pv-toc-name">Titel</span></div></section>'; document.body.appendChild(d); const v = getComputedStyle(d.querySelector('.pv-toc-name')).overflow; d.remove(); return v; }""")
        check('Inhaltsverzeichnis schneidet Titel nicht ab', toc == 'visible', toc)
        await ev("() => { state.activeRecipeId = state.recipes.find(x => x.id === 'r_legacy_1').id; state.view = 'cookmode'; state.cookStepIndex = 1; state.cookFinished = false; render(); }"); await page.wait_for_timeout(300)
        await ev("() => { const b = document.querySelector('.cv3-timer[data-state=\"idle\"] [data-action=\"toggle-timer\"]'); if (b) b.click(); }"); await page.wait_for_timeout(1200)
        pos = await ev("""() => { const it = document.querySelector('.cv3-timer[data-state=\"running\"]'); if (!it) return null; const r = it.getBoundingClientRect(); const go = it.querySelector('.cv3-timer-main').getBoundingClientRect(); const lf = it.querySelector('.cv3-timer-left').getBoundingClientRect(); if (lf.top < r.top || lf.bottom > r.bottom) return { dGo: 99, dPlus: 99 }; const pl = it.querySelector('.cv3-tbtn--plus').getBoundingClientRect(); const mid = r.top + r.height / 2; return { dGo: Math.abs((go.top + go.height / 2) - mid), dPlus: Math.abs((pl.top + pl.height / 2) - mid) }; }""")
        check('Timer-Zeile in der Karte: Zeit und "+1 Min." vertikal mittig', pos and pos['dGo'] < 1.5 and pos['dPlus'] < 1.5, str(pos))
        check('Keine Seitenfehler', not errs, str(errs[:3]))
        await b.close()
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
asyncio.run(main())
sys.exit(1 if FAIL else 0)
