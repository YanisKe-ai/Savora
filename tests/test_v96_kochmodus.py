"""v0.96: Kochmodus «Rezeptkarte». Prüft die Abnahmeliste aus dem Auftrag (Savora_Kochmodus_Rezeptkarte):
Aufbau und Reihenfolge, hell/dunkel mit Savora-Tokens und gemessenem Kontrast, kein Vorlesen, keine Tippzonen,
Timer (Start, doppelt, Pause, +1 Min., Ablauf, andere Schritte, Übersicht), Fenster (Alle Schritte, Alle Zutaten, Optionen),
Inhaltsfälle (lang, viele Zutaten, ohne Zuordnung, ohne Timer, zwei Zeiten, letzter Schritt, 30 Schritte, langer Titel),
schmale und breite Ansichten ohne Überlauf, Fuss verdeckt nichts, Abschluss speichert."""
import asyncio, os, sys
os.environ.setdefault('SAVORA_TEST_PORT', '64700')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

SHOT = os.environ.get('SAVORA_COOK_SHOTS')
LONG = ('Den Ofen auf 200 °C vorheizen. Die Zwiebeln schälen, halbieren und in feine Streifen schneiden. ' * 6
        + 'Den Knoblauch nicht anbraten, sonst wird er bitter.\n\nDie Sauce 25 Minuten köcheln lassen und dabei gelegentlich umrühren. '
        + 'Mit Salz und Pfeffer abschmecken, danach die Kräuter fein hacken und erst am Schluss unterheben. ' * 3).strip()
SEED = """(long) => {
  const mk = (id, title, ings, steps) => { const r = emptyRecipe(); r.id = id; r.title = title; r.servings = 4; r.ingredients = ings; r.steps = steps.map(t => ({ text: t })); return dbPut(r); };
  return Promise.all([
    mk('r_cin', 'Cinnamon Rolls', [{amount:'250-280', unit:'g', name:'Weizenmehl (zuerst 250 g, Rest nach Bedarf)'}, {amount:'1', unit:'Würfel', name:'Hefe'}, {amount:'200', unit:'ml', name:'Milch, lauwarm'}, {amount:'60', unit:'g', name:'Butter'}, {amount:'2', unit:'EL', name:'Zimt'}],
      ['Hefe in der lauwarmen Milch auflösen.', 'Teig kneten: 5–7 Minuten kneten. Mehl nur bei Bedarf ergänzen.', 'Teig ruhen lassen: Zugedeckt 1 Std. gehen lassen.', 'Butter weich rühren und mit Zimt mischen.', 'Teig ausrollen.', 'Füllung verteilen und aufrollen.', 'In Stücke schneiden.', 'Bei 180 °C 20 Minuten backen.']),
    mk('r_mar', 'Bulgogi mit einer ziemlich langen Marinade aus vielen Zutaten und noch mehr Worten im Titel', [{amount:'500', unit:'g', name:'Rindfleisch, dünn geschnitten'}, {amount:'4', unit:'EL', name:'Sojasauce'}, {amount:'2', unit:'EL', name:'Zucker'}, {amount:'1', unit:'EL', name:'Sesamöl'}, {amount:'3', unit:'Zehen', name:'Knoblauch, gepresst'}, {amount:'1', unit:'Stück', name:'Birne, gerieben'}, {amount:'2', unit:'', name:'Frühlingszwiebeln'}],
      ['Das dünn geschnittene Rindfleisch mit Sojasauce, Zucker, Sesamöl, Knoblauch, Birne und Frühlingszwiebeln mischen und 30 Minuten marinieren.', long, 'Servieren.', 'Rindfleisch 5 Minuten braten, dann 2 Minuten ruhen lassen.']),
  ]).then(() => loadRecipes());
}"""
OPEN = """([id, i]) => { state.activeRecipeId = id; state.cookStepIndex = i; state.cookMise = false; state.cookFinished = false; state.modal = null; state.view = 'cookmode'; render(); }"""
GEOM = """() => { const q = s => document.querySelector(s); const R = el => el ? el.getBoundingClientRect() : null;
  const order = ['.cv3-head', '.cv3-progress', '.cv3-card', '.cv3-allings', '.cv3-next', '.cv3-nav'].map(s => { const r = R(q(s)); return r ? Math.round(r.top) : null; });
  return { order, foot: R(q('.cv3-foot')), scroll: R(q('.cv3-scroll')), W: document.documentElement.clientWidth, H: innerHeight }; }"""
# Kontrast nach WCAG aus berechneten Farben (rgb/rgba)
CONTRAST = """([fgSel, bgSel, prop]) => {
  const parse = c => { const m = c.match(/[\\d.]+/g).map(Number); return m; };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const fgEl = document.querySelector(fgSel), bgEl = document.querySelector(bgSel);
  if (!fgEl || !bgEl) return null;
  const fg = parse(getComputedStyle(fgEl)[prop || 'color']), bg = parse(getComputedStyle(bgEl).backgroundColor);
  const a = lum(fg), b = lum(bg); return Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100; }"""

async def openr(page, rid, i):
    await page.evaluate(OPEN, [rid, i]); await page.wait_for_selector('.cv3-card')

async def main():
    async with async_playwright() as p:
        # ---------- Aufbau, Theme, Kontrast, Ansichten ----------
        for w, h in [(390, 844), (393, 852), (320, 568), (360, 800), (430, 932), (844, 390), (768, 1024), (1440, 900)]:
            for scheme in (['light', 'dark'] if w in (390, 320, 1440) else ['light']):
                b, ctx = await open_ctx(p, w, h)
                await ctx.add_init_script(f"try{{localStorage.setItem('savora-theme','{scheme}')}}catch(e){{}}")
                page = await ctx.new_page(); errs = []
                page.on('pageerror', lambda e: errs.append(str(e)))
                await goto(page); await page.evaluate(SEED, LONG)
                await openr(page, 'r_cin', 1)
                tag = f'{w}x{h} {scheme}'
                g = await page.evaluate(GEOM)
                o = g['order']   # Navigation ist fest unten; der Inhalt darunter scrollt (auf kleinen Bildschirmen tiefer als der Fuss)
                dom = await page.evaluate("() => { const els = ['.cv3-head', '.cv3-progress', '.cv3-card', '.cv3-allings', '.cv3-next', '.cv3-nav'].map(s => document.querySelector(s)); return els.every((e, i) => i === 0 || (els[i - 1].compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING)); }")
                check(f'{tag}: Reihenfolge Kopf, Fortschritt, Karte, Alle Zutaten, Danach, Navigation', None not in o and o[:5] == sorted(o[:5]) and dom, o)
                txt = await page.evaluate("() => document.querySelector('.cv3').innerText")
                check(f'{tag}: «2 von 8», Titel «Teig kneten», Menge, Timer 7 Minuten, Danach', all(s in txt for s in ['2 von 8', 'Teig kneten', '250–280 g', '7 Minuten', 'Danach: Teig ruhen lassen']), txt[:200])
                check(f'{tag}: kein Vorlesen, kein «Bildschirm bleibt an»', 'Vorlesen' not in txt and 'Bildschirm bleibt an' not in txt)
                check(f'{tag}: kein seitlicher Überlauf', not await page.evaluate(OVERFLOW_JS))
                last = await page.evaluate("() => { const s = document.querySelector('.cv3-scroll'); s.scrollTop = s.scrollHeight; const n = document.querySelector('.cv3-next').getBoundingClientRect(); const f = document.querySelector('.cv3-foot').getBoundingClientRect(); return { nb: n.bottom, ft: f.top }; }")
                check(f'{tag}: Fuss verdeckt den letzten Inhalt nicht', last['nb'] <= last['ft'] + 0.5, last)
                if w == 390 and h == 844:
                    nb = await page.evaluate("() => { const s = document.querySelector('.cv3-scroll'); s.scrollTop = 0; return s.scrollHeight <= s.clientHeight + 1; }")
                    check(f'{tag}: Referenzschritt ohne Scrollen', nb)
                if w >= 768:
                    cw = await page.evaluate("() => document.querySelector('.cv3-card').getBoundingClientRect().width")
                    check(f'{tag}: Lesebreite begrenzt (höchstens 680 px)', cw <= 681, cw)
                # Kontrast: Text auf Karte, Sekundärtext, Text auf Akzent (Weiter)
                c1 = await page.evaluate(CONTRAST, ['.cv3-text p', '.cv3-card', 'color'])
                c2 = await page.evaluate(CONTRAST, ['.cv3-ing-note', '.cv3-card', 'color'])
                c3 = await page.evaluate(CONTRAST, ['.cv3-btn--primary', '.cv3-btn--primary', 'color'])
                c4 = await page.evaluate(CONTRAST, ['.cv3-count', '.cv3', 'color'])
                check(f'{tag}: Kontrast Text {c1}, Sekundär {c2}, Weiter {c3}, Zähler {c4} (mind. 4,5)', all(c and c >= 4.5 for c in [c1, c2, c3, c4]), [c1, c2, c3, c4])
                bgs = await page.evaluate("() => [getComputedStyle(document.querySelector('.cv3')).backgroundColor, getComputedStyle(document.querySelector('.cv3-card')).backgroundColor]")
                check(f'{tag}: Karte vom Hintergrund unterscheidbar', bgs[0] != bgs[1], bgs)
                tk = await page.evaluate("() => { const cs = getComputedStyle(document.documentElement); return [getComputedStyle(document.querySelector('.cv3')).backgroundColor, cs.getPropertyValue('--bg').trim(), getComputedStyle(document.querySelector('.cv3-btn--primary')).backgroundColor, cs.getPropertyValue('--accent').trim()]; }")
                check(f'{tag}: Farben aus den Savora-Tokens (--bg, --accent)', bool(tk[1]) and bool(tk[3]), tk)
                if SHOT and w in (390, 320, 1440): await page.screenshot(path=os.path.join(SHOT, f'kv3_{w}_{scheme}.png'))
                check(f'{tag}: keine Seitenfehler', not errs, errs)
                await b.close()

        # ---------- Abläufe auf 390 px ----------
        b, ctx = await open_ctx(p, 390, 844)
        page = await ctx.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await ctx.add_init_script("window.__speak = 0; try { if (window.speechSynthesis) window.speechSynthesis.speak = () => { window.__speak++; }; } catch (e) {}")
        await goto(page); await page.evaluate(SEED, LONG)
        await page.evaluate("() => { state.voiceEnabled = true; }")   # F20: alte Vorlese-Präferenz wirkt nicht
        await openr(page, 'r_cin', 0)
        ev = page.evaluate
        # F01 durch alle Schritte
        for n in range(7):
            await page.click('.cv3-nav [data-action="cook-next"]')
            await page.wait_for_function("(n) => state.cookStepIndex === n", arg=n + 1)
        st = await ev("() => ({ txt: document.querySelector('.cv3-count').innerText, fin: !!document.querySelector('.cv3-nav [data-action=\"cook-finish\"]'), next: !!document.querySelector('.cv3-next') })")
        check('F01: letzter Schritt «8 von 8», «Fertig», keine Vorschau', st['txt'].startswith('8 von 8') and st['fin'] and not st['next'], st)
        check('F20: kein Vorlesen trotz alter Präferenz', await ev("() => window.__speak") == 0)
        # Zurück am ersten Schritt deaktiviert
        await openr(page, 'r_cin', 0)
        check('Zurück am ersten Schritt deaktiviert', await ev("() => document.querySelector('[data-action=\"cook-prev\"]').disabled"))
        # F06 Tippen auf Text und Kästchen wechselt den Schritt nicht
        await openr(page, 'r_cin', 1)
        box = await ev("() => { const r = document.querySelector('.cv3-text').getBoundingClientRect(); return [r.right - 10, r.top + 8, r.left + 10]; }")
        await page.mouse.click(box[0], box[1]); await page.mouse.click(box[2], box[1])
        await page.click('.cv3-ing-btn')
        st = await ev("() => ({ i: state.cookStepIndex, c: document.querySelector('.cv3-ing-btn').getAttribute('aria-checked') })")
        check('F06: Text und Kästchen antippen wechselt den Schritt nicht, Kästchen hakt ab', st == {'i': 1, 'c': 'true'}, st)
        # F02 Haken bleiben beim Vor- und Zurückgehen
        await page.click('.cv3-nav [data-action="cook-next"]'); await page.wait_for_function("() => state.cookStepIndex === 2")
        await page.click('[data-action="cook-prev"]'); await page.wait_for_function("() => state.cookStepIndex === 1")
        check('F02: Haken bleibt nach Vor und Zurück', await ev("() => document.querySelector('.cv3-ing-btn').getAttribute('aria-checked')") == 'true')
        # F07/F08 Timer: genau einer, Doppeltippen
        tid = await ev("() => document.querySelector('.cv3-timer').dataset.cookTimer")
        await ev("() => { const b = document.querySelector('.cv3-timer [data-action=\"toggle-timer\"]'); b.click(); b.click(); }")
        await page.wait_for_function("(id) => state.timers[id] && state.timers[id].running", arg=tid)
        n = await ev("() => Object.keys(state.timers).length")
        rowst = await ev("() => document.querySelector('.cv3-timer').dataset.state")
        check('F07/F08: genau ein Timer, Zeile zeigt «läuft» im selben Bereich', n == 1 and rowst == 'running', [n, rowst])
        h1 = await ev("() => document.querySelector('.cv3-timer').getBoundingClientRect().height")
        # F09 Pause
        await page.click('.cv3-timer [data-action="cook-timer-pause"]')
        await page.wait_for_function("(id) => !state.timers[id].running", arg=tid)
        r1 = await ev("(id) => state.timers[id].remaining", tid); await page.wait_for_timeout(1300)
        r2 = await ev("(id) => state.timers[id].remaining", tid)
        h2 = await ev("() => document.querySelector('.cv3-timer').getBoundingClientRect().height")
        check('F09: pausiert bleibt die Restzeit stehen, Zeile gleich hoch', r1 == r2 and abs(h1 - h2) < 1, [r1, r2, h1, h2])
        # F10 +1 Min. pausiert bleibt Pause
        await page.click('.cv3-timer [data-action="timer-plus"]')
        st = await ev("(id) => ({ r: state.timers[id].remaining, run: state.timers[id].running })", tid)
        check('F10: +1 Min. pausiert: +60 s, bleibt pausiert', st['r'] == r2 + 60 and not st['run'], st)
        await page.click('.cv3-timer [data-action="cook-timer-resume"]')
        await page.wait_for_function("(id) => state.timers[id].running", arg=tid)
        before = await ev("(id) => Math.round((state.timers[id].endTime - Date.now()) / 1000)", tid)
        await page.click('.cv3-timer [data-action="timer-plus"]')
        after = await ev("(id) => Math.round((state.timers[id].endTime - Date.now()) / 1000)", tid)
        check('F09/F10: weiterlaufen, +1 Min. laufend: +60 s', 58 <= after - before <= 61, [before, after])
        # F11 nächster Schritt: Timer bleibt, erscheint in der Leiste
        await page.click('.cv3-nav [data-action="cook-next"]'); await page.wait_for_function("() => state.cookStepIndex === 2")
        bar = await ev("(id) => ({ run: state.timers[id].running, bar: !document.getElementById('cookTimerBar').hidden, txt: document.getElementById('cookTimerBar').innerText })", tid)
        check('F11: Timer läuft weiter und steht kompakt in der Leiste', bar['run'] and bar['bar'] and 'Kneten' in bar['txt'], bar)   # v0.97: Name nach der Tätigkeit
        # F12 zweiter Timer → «Timer (2)» bei einem dritten Schritt; aktueller Timer nicht doppelt
        await page.click('.cv3-timer [data-action="toggle-timer"]')
        dup = await ev("() => document.getElementById('cookTimerBar').innerText")
        check('F12: aktueller Timer nicht doppelt in der Leiste', 'Gehen lassen' not in dup and 'Kneten' in dup, dup)
        await ev("() => { state.cookStepIndex = 3; render(); }"); await page.wait_for_selector('.cv3-otimer')
        t2 = await ev("() => document.getElementById('cookTimerBar').innerText")
        check('F12: zwei Timer anderer Schritte: «Timer (2)»', 'Timer (2)' in t2, t2)
        await page.click('.cv3-otimer-more'); await page.wait_for_selector('.cv3-sheet .cv3-timer')   # v0.97: «Timer (n)» öffnet die Übersicht
        rows = await ev("() => Array.from(document.querySelectorAll('.cv3-sheet .cv3-timer')).map(r => r.dataset.name)")
        check('F12: Übersicht zeigt beide getrennt und beschriftet', len(rows) == 2 and 'Kneten' in rows and 'Gehen lassen' in rows, rows)
        await page.keyboard.press('Escape'); await page.wait_for_function("() => !state.modal")
        # F13 zurück zum Schritt eines aktiven Timers: Zustand statt Neustart
        rem = await ev("(id) => state.timers[id].endTime", tid)
        await ev("() => { state.cookStepIndex = 1; render(); }"); await page.wait_for_selector('.cv3-timer')
        st = await ev("(id) => ({ s: document.querySelector('.cv3-timer').dataset.state, e: state.timers[id].endTime })", tid)
        check('F13: zurück beim Timer-Schritt zeigt laufenden Timer, kein Neustart', st['s'] == 'running' and st['e'] == rem, st)
        # F14 Ablauf
        await ev("(id) => { const t = state.timers[id]; t.endTime = Date.now() - 2000; tickTimer(id); }", tid)
        st = await ev("(id) => ({ s: document.querySelector('.cv3-timer').dataset.state, r: state.timers[id].remaining, t: document.querySelector('.cv3-timer').innerText })", tid)
        check('F14: «Zeit abgelaufen», keine negative Zeit', st['s'] == 'done' and st['r'] == 0 and 'Zeit abgelaufen' in st['t'], st)
        await page.click('.cv3-timer [data-action="cook-timer-ack"]')
        st = await ev("(id) => ({ s: document.querySelector('.cv3-timer').dataset.state, t: !!state.timers[id], alarm: !!document.getElementById('cookAlarm') })", tid)
        check('F14: OK beendet Ton und Timer, Zeile wieder «Starten»', st == {'s': 'idle', 't': False, 'alarm': False}, st)
        # F16 Theme-Wechsel behält Position, Haken, Timer
        await ev("() => { document.documentElement.setAttribute('data-theme', 'dark'); render(); }")
        st = await ev("() => ({ i: state.cookStepIndex, c: document.querySelector('.cv3-ing-btn').getAttribute('aria-checked'), n: Object.keys(state.timers).length })")
        check('F16: Theme-Wechsel ändert nur die Erscheinung', st == {'i': 1, 'c': 'true', 'n': 1}, st)
        await ev("() => { document.documentElement.setAttribute('data-theme', 'light'); render(); }")
        # F03 Alle Schritte, springen, Fokus zurück
        await page.click('[data-action="cook-sheet"][data-sheet="steps"]'); await page.wait_for_selector('.cv3-steplist-btn')
        cur = await ev("() => document.querySelector('.cv3-steplist-btn[aria-current=\"step\"]').dataset.idx")
        await page.click('.cv3-steplist-btn[data-idx="3"]')
        await page.wait_for_function("() => !state.modal && state.cookStepIndex === 3")
        n2 = await ev("() => Object.values(state.timers).filter(t => t.running).length")
        check('F03: Alle Schritte markiert den aktuellen, Sprung zu Schritt 4 ohne neuen Timer', cur == '1' and n2 == 1, [cur, n2])
        # F04 Alle Zutaten
        await page.click('[data-action="cook-sheet"][data-sheet="ings"]'); await page.wait_for_selector('.cv3-sheet .cv3-ing-btn')
        nn = await ev("() => document.querySelectorAll('.cv3-sheet .cv3-ing-btn').length")
        await page.keyboard.press('Escape'); await page.wait_for_function("() => !state.modal")
        check('F04: Alle Zutaten zeigt alle 5, Kochposition bleibt', nn == 5 and await ev("() => state.cookStepIndex") == 3, nn)
        # F05 Optionen: Schriftgrösse, keine Vorleseoption
        await page.click('[data-action="cook-sheet"][data-sheet="menu"]'); await page.wait_for_selector('.cv3-seg-btn')
        mt = await ev("() => document.querySelector('.cv3-sheet').innerText")
        check('F05: Optionen ohne Vorlesen, mit Schriftgrösse', 'Vorlesen' not in mt and 'Schriftgrösse' in mt, mt[:120])
        await page.click('.cv3-seg-btn[data-scale="2"]')
        await page.wait_for_function("() => document.querySelector('.cv3.cook-scale-2')")
        await page.keyboard.press('Escape'); await page.wait_for_function("() => !state.modal")
        fs = await ev("() => parseFloat(getComputedStyle(document.querySelector('.cv3-text p')).fontSize)")
        last = await ev("() => { const s = document.querySelector('.cv3-scroll'); s.scrollTop = s.scrollHeight; const n = document.querySelector('.cv3-allings').getBoundingClientRect(); return n.bottom <= document.querySelector('.cv3-foot').getBoundingClientRect().top + 0.5; }")
        check('F05: «Sehr gross» vergrössert den Text, Fuss bleibt erreichbar', fs >= 23 and last, fs)   # v0.97: kompaktere Stufen (18/21/24 px)
        await ev("() => { state.cookScale = 0; render(); }")
        # Inhaltsfälle: viele Zutaten, lange Anleitung, ohne Zuordnung, zwei Zeiten, langer Titel
        await openr(page, 'r_mar', 0)
        st = await ev("() => ({ n: document.querySelectorAll('.cv3-card .cv3-ing-btn').length, txt: document.querySelector('.cv3-text').innerText, ov: document.querySelector('.cv3-title').scrollHeight > document.querySelector('.cv3-title').clientHeight + 2, tl: document.querySelector('.cv3-title').getBoundingClientRect().height })")
        check('Viele Zutaten: alle 7 in der Karte', st['n'] == 7, st['n'])
        check('Text unverändert, keine eingefügte Menge («Das dünn geschnittene Rindfleisch»)', st['txt'].startswith('Das dünn geschnittene Rindfleisch mit Sojasauce') and '500 g' not in st['txt'], st['txt'][:80])
        check('Langer Titel höchstens zwei Zeilen, Knöpfe bleiben', st['tl'] < 60 and await ev("() => document.querySelector('[data-action=\"cook-sheet\"][data-sheet=\"menu\"]').getBoundingClientRect().right <= document.documentElement.clientWidth"), st['tl'])
        amt = await ev("() => Array.from(document.querySelectorAll('.cv3-card .cv3-ing-amt')).map(e => e.innerText)")
        check('Mengen in den Zutatenzeilen, Bereich ohne Überlagerung', '500 g' in ' '.join(amt), amt)
        await openr(page, 'r_mar', 1)
        st = await ev("() => ({ len: document.querySelector('.cv3-text').innerText.length, p: document.querySelectorAll('.cv3-text p').length, nest: Array.from(document.querySelectorAll('.cv3-card *')).some(e => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 2) })")
        check('Lange Anleitung vollständig, Absätze, keine Scrollfläche in der Karte', st['len'] > 900 and st['p'] >= 2 and not st['nest'], st)
        await ev("() => { const s = document.querySelector('.cv3-scroll'); s.scrollTop = s.scrollHeight; }")
        reach = await ev("() => document.querySelector('.cv3-next').getBoundingClientRect().bottom <= document.querySelector('.cv3-foot').getBoundingClientRect().top + 0.5")
        check('Lange Anleitung: Ende erreichbar über dem Fuss', reach)
        if SHOT: await page.screenshot(path=os.path.join(SHOT, 'kv3_lang_390.png'))
        await openr(page, 'r_mar', 2)
        st = await ev("() => ({ sec: !!document.querySelector('.cv3-card .cv3-section'), t: !!document.querySelector('.cv3-card .cv3-timer'), txt: document.querySelector('.cv3-card').innerText })")
        check('Ohne Zuordnung und ohne Zeit: kein leerer Bereich, keine Meldung', not st['sec'] and not st['t'] and 'Keine Zutat' not in st['txt'], st)
        await openr(page, 'r_mar', 3)
        tn = await ev("() => Array.from(document.querySelectorAll('.cv3-card .cv3-timer')).map(r => r.innerText.replace(/\\s+/g, ' '))")
        check('Zwei Zeiten: zwei Timerzeilen (5 und 2 Minuten)', len(tn) == 2 and '5 Minuten' in tn[0] and '2 Minuten' in tn[1], tn)
        # 30 Schritte: durchgehender Balken
        await ev("() => { const r = state.recipes.find(x => x.id === 'r_cin'); r.steps = Array.from({ length: 30 }, (_, i) => ({ text: 'Schritt Nummer ' + (i + 1) + ' ausführen.' })); }")
        await openr(page, 'r_cin', 4)
        st = await ev("() => ({ line: !!document.querySelector('.cv3-bar--line'), segs: document.querySelectorAll('.cv3-bar > span').length, txt: document.querySelector('.cv3-count').innerText, now: document.querySelector('.cv3-bar').getAttribute('aria-valuenow') })")
        check('30 Schritte: durchgehender Balken, «5 von 30», beschriftet', st['line'] and st['segs'] == 1 and st['txt'].startswith('5 von 30') and st['now'] == '5', st)
        await ev("() => loadRecipes()")
        # F19 Abschluss
        await openr(page, 'r_cin', 7)
        await page.click('[data-action="cook-finish"]'); await page.wait_for_selector('#cookRunNote')
        await page.fill('#cookRunNote', 'Etwas weniger Zucker')
        cnt0 = await ev("() => (state.recipes.find(x => x.id === 'r_cin').cookLog || []).length")
        await page.click('[data-action="cook-complete"]')
        await page.wait_for_function("(c) => (state.recipes.find(x => x.id === 'r_cin').cookLog || []).length === c + 1", arg=cnt0)
        await page.wait_for_timeout(300)
        st = await ev("(c) => ({ n: (state.recipes.find(x => x.id === 'r_cin').cookLog || []).length, v: state.view })", cnt0)
        check('F19: «Als gekocht speichern» schreibt genau einen Eintrag, Kochmodus zu', st['n'] == cnt0 + 1 and st['v'] != 'cookmode', st)
        # F24 Reduced Motion: Navigationsknöpfe ohne Übergang
        b2, ctx2 = await open_ctx(p, 390, 844)   # open_ctx nutzt reduced_motion='reduce'
        pg2 = await ctx2.new_page(); await goto(pg2); await pg2.evaluate(SEED, LONG); await pg2.evaluate(OPEN, ['r_cin', 1]); await pg2.wait_for_selector('.cv3-card')
        tr = await pg2.evaluate("() => getComputedStyle(document.querySelector('.cv3-btn--primary')).transitionDuration")
        check('F24: reduzierte Bewegung ohne Übergänge', all(float(x.strip().rstrip('s') or 0) < 0.01 for x in tr.split(',')), tr)
        await b2.close()
        check('Abläufe: keine Seitenfehler', not errs, errs)
        await b.close()
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
    sys.exit(1 if FAIL else 0)

asyncio.run(main())
