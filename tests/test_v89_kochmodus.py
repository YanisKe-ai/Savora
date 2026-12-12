"""v89 D Kochmodus: Mise en place, grosser Timer-Knopf, Timer-Ende mit wiederholtem Ton und Tomatenleiste,
Kopf «2 von 3» (v0.96: App-Schrift, hell/dunkel nach App), freihändig (Sprachbefehle im Optionen-Fenster; Tippzonen und Vorlesen bewusst entfernt), Zutatenzeilen, App-Akzent,
Schlussbild und Kochverlauf (cookLog, «Zuletzt gekocht am …»)."""
import asyncio, sys
import os as _os; sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from common import *
FAIL = []
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHL ') + name, info)
    if not cond: FAIL.append(name)

RID = 'r_legacy_1'
TID = RID + '-1-seg0'   # Timer im zweiten Schritt («10 Minuten»)

async def main():
    async with async_playwright() as p:
        b, c = await open_ctx(p, 375, 667)
        page = await c.new_page(); errs = []
        page.on('pageerror', lambda e: errs.append(str(e)))
        await goto(page); await page.evaluate(open(SEED_PATH).read()); await page.wait_for_timeout(400)
        ev = page.evaluate
        # Ton und Vibration zaehlen (kein echter Lautsprecher im Testbrowser)
        await ev("""() => { window.__beeps = 0; window.__vib = []; const O = window.AudioContext;
          window.AudioContext = function () { const ctx = new O(); const co = ctx.createOscillator.bind(ctx); ctx.createOscillator = () => { window.__beeps++; return co(); }; return ctx; };
          navigator.vibrate = (p) => { window.__vib.push(p); return true; }; }""")

        # 1 Mise en place vor Schritt 1
        await show(page, f"() => {{ localStorage.removeItem('savora-cook-progress'); state.activeRecipeId = '{RID}'; state.view = 'detail'; render(); }}", '.detail-main')
        await page.click('[data-action="start-cook"]')
        await page.wait_for_selector('.cv3--mise')
        n_ing = await ev(f"realIngredients(state.recipes.find(r => r.id === '{RID}')).length")
        tiles = await ev("document.querySelectorAll('.cv3--mise .cv3-ing-btn').length")
        check('Mise en place: eine Zeile je Zutat', tiles == n_ing and tiles > 0, f'{tiles}/{n_ing}')
        th = await ev("Math.min(...Array.from(document.querySelectorAll('.cv3--mise .cv3-ing-btn')).map(t => t.getBoundingClientRect().height))")
        check('Mise en place: Zutatenzeilen gross genug (mind. 44 px)', th >= 44, str(th))
        await page.click('.cv3--mise .cv3-ing-btn')
        mise = await ev(f"() => ({{ on: document.querySelector('.cv3--mise .cv3-ing-btn').getAttribute('aria-checked'), cnt: document.getElementById('cookMiseCount').textContent, used: checkedSetFor('{RID}').size }})")
        check('Mise en place: Abhaken zählt mit, Schritt-Haken bleiben unberührt', mise['on'] == 'true' and mise['cnt'].startswith('1 von') and mise['used'] == 0, str(mise))
        await page.click('.cv3--mise .cv3-nav .cv3-btn--primary')   # «Los geht's»
        await page.wait_for_selector('.cv3-card:not(.cv3-mise)')
        head = await ev("() => ({ sr: document.querySelector('.cookmode-progress').textContent, big: document.querySelector('.cv3-count [aria-hidden]').textContent, font: getComputedStyle(document.querySelector('.cv3-count')).fontFamily, bar: document.querySelector('.cookmode-overlay.cv3 .cv3-bar').getBoundingClientRect().height })")
        check('Kopf: «1 von 3» in App-Schrift (nicht Lilita), Text für Screenreader bleibt', head['sr'].startswith('Schritt 1 von 3') and head['big'] == '1 von 3' and 'Lilita' not in head['font'], str(head))
        check('Fortschrittsbalken 4 bis 8 px', 4 <= head['bar'] <= 8, str(head['bar']))
        skip = await ev("() => { state.view = 'detail'; render(); return 1; }")
        await page.click('[data-action="start-cook"]'); await page.wait_for_selector('.cookmode-overlay.cv3')
        check('Mit gespeichertem Fortschritt keine Vorbereitung', await ev("!document.querySelector('.cv3--mise')"))

        # 2 Akzent aus der App, kein Vorlesen mehr
        acc = await ev("() => { const p = document.createElement('i'); p.style.color = 'var(--accent)'; document.body.appendChild(p); const c = getComputedStyle(p).color; p.remove(); return [getComputedStyle(document.querySelector('.cv3-nav .cv3-btn--primary')).backgroundColor, c]; }")
        check('Akzent im Kochmodus = App-Akzent (Savora-Token)', acc[0] == acc[1], str(acc))
        rd = await ev("() => ({ btn: !!document.querySelector('[data-action=\"toggle-voice\"]'), txt: /Vorlesen/.test(document.body.innerText), st: state.voiceEnabled === true })")
        check('Vorlesen bewusst entfernt: kein Knopf, kein Text, kein Zustand', not rd['btn'] and not rd['txt'] and not rd['st'], str(rd))

        # 3 Timer: eigene Timerzeile in der Karte, grosse Tippfläche, kein Chip im Text
        await page.click('[data-action="cook-next"]'); await page.wait_for_selector('.cv3-timer')
        chip = await ev("() => ({ chips: document.querySelectorAll('.timer-chip').length, txt: document.querySelector('.cv3-text').querySelectorAll('button').length })")
        check('Kein Timer-Chip im Schritttext (Timer in eigener Zeile)', chip['chips'] == 0 and chip['txt'] == 0, str(chip))
        big = await ev("() => { const b = document.querySelector('.cv3-timer [data-action=\"toggle-timer\"]'); const row = document.querySelector('.cv3-timer'); return { t: row.textContent.replace(/\\s+/g, ' ').trim(), h: b.getBoundingClientRect().height, st: row.dataset.state }; }")
        check('Timerzeile «10 Minuten» mit Knopf «Starten», mind. 44 px', '10 Minuten' in big['t'] and 'Starten' in big['t'] and big['h'] >= 44 and big['st'] == 'idle', str(big))
        await page.click('.cv3-timer [data-action="toggle-timer"]')
        await page.wait_for_function(f"() => state.timers['{TID}'] && state.timers['{TID}'].running && document.querySelector('.cv3-timer').dataset.state === 'running'")
        run = await ev("() => ({ t: document.querySelector('.cv3-timer').textContent.replace(/\\s+/g, ' ').trim(), left: !!document.querySelector('.cv3-timer [data-timer-label]') })")
        check('Timer läuft: Restzeit und «Pause» in der Zeile', 'Pause' in run['t'] and run['left'], str(run))
        await page.click('[data-action="cook-timer-pause"]')
        await page.wait_for_function("() => document.querySelector('.cv3-timer').dataset.state === 'paused'")
        await page.click('[data-action="cook-timer-resume"]')
        await page.wait_for_function(f"() => document.querySelector('.cv3-timer').dataset.state === 'running' && state.timers['{TID}'].running")
        check('Pause und Weiter wechseln den Zustand', True)

        # 4 Zutatenzeilen: Menge fett, Menge nicht im Schritttext
        ing = await ev("() => { const a = document.querySelector('.cv3-ing-amt'), n = document.querySelector('.cv3-ing-name'); return a && n ? { aw: +getComputedStyle(a).fontWeight, as: parseFloat(getComputedStyle(a).fontSize), ns: parseFloat(getComputedStyle(n).fontSize), at: a.textContent.trim() } : null; }")
        check('Zutatenzeile: Menge fett (mind. 700) und gut lesbar (mind. 14 px)', ing and ing['aw'] >= 700 and ing['as'] >= 14 and ing['at'], str(ing))
        same = await ev(f"() => {{ const st = cookSteps(state.recipes.find(r => r.id === '{RID}'))[1].text.trim(); return Array.from(document.querySelectorAll('.cv3-text p')).map(p => p.textContent).join('\\n') === st; }}")
        check('Schritttext unverändert (keine eingefügten Mengen)', same)

        # 5 Feste Navigation verdeckt nichts: bis ganz unten scrollen; Leiste zeigt nur Timer anderer Schritte
        cov = await ev("""() => { const body = document.querySelector('.cookmode-body'); body.scrollTop = body.scrollHeight; const bar = document.getElementById('cookTimerBar'); const foot = document.querySelector('.cv3-foot');
          const items = Array.from(body.querySelectorAll('.cv3-ing-btn, .cv3-allings, .cv3-next')); const last = items[items.length - 1];
          return { hidden: bar.hidden, lastBottom: last.getBoundingClientRect().bottom, footTop: foot.getBoundingClientRect().top, bodyBottom: body.getBoundingClientRect().bottom }; }""")
        check('Timerleiste leer (Timer im eigenen Schritt) und feste Navigation verdeckt nichts', cov['hidden'] and cov['lastBottom'] <= cov['footTop'] - 4 and cov['lastBottom'] <= cov['bodyBottom'] - 4, str(cov))
        await ev("document.querySelector('.cookmode-body').scrollTop = 0")

        # 6 Timer-Ende: Tomatenleiste, Ton wiederholt bis «Fertig», hoechstens 2 Minuten
        await ev(f"() => {{ const t = state.timers['{TID}']; t.endTime = Date.now() - 1; tickTimer('{TID}'); }}")
        await page.wait_for_selector('#cookAlarm')
        al = await ev("() => { const a = document.getElementById('cookAlarm'); const r = a.getBoundingClientRect(); const ok = a.querySelector('.cook-alarm-ok'); return { w: r.width, vw: innerWidth, bg: getComputedStyle(a).backgroundColor, ok: ok.textContent, okh: ok.getBoundingClientRect().height, focus: document.activeElement === ok, txt: a.textContent }; }")
        check('Timer-Ende: bildschirmbreite Tomatenleiste mit grossem «Fertig»', al['w'] == al['vw'] and al['bg'] == 'rgb(200, 64, 44)' and al['ok'] == 'Fertig' and al['okh'] >= 56 and al['focus'] and 'Schritt 2' in al['txt'], str({k: v for k, v in al.items() if k != 'txt'}))
        b0 = await ev("window.__beeps")
        await page.wait_for_function(f"window.__beeps > {b0}", timeout=5000)
        check('Ton wiederholt sich, Vibration ausgelöst', await ev("window.__beeps") > b0 and len(await ev("window.__vib")) >= 2)
        await ev("() => { _cookAlarm.started = Date.now() - 130000; }")
        await page.wait_for_function("() => _cookAlarm && _cookAlarm.iv === null", timeout=5000)
        b1 = await ev("window.__beeps"); await page.wait_for_timeout(2300)
        check('Nach 2 Minuten kein Ton mehr, Leiste bleibt bis zur Bestätigung', await ev("window.__beeps") == b1 and await ev("!!document.getElementById('cookAlarm')"))
        done = await ev("() => { const r = document.querySelector('.cv3-timer'); return { st: r.dataset.state, t: r.textContent.replace(/\\s+/g, ' ').trim() }; }")
        check('Timerzeile zeigt «Zeit abgelaufen» mit OK', done['st'] == 'done' and 'Zeit abgelaufen' in done['t'] and 'OK' in done['t'], str(done))
        await page.click('.cook-alarm-ok')
        check('«Fertig» beendet Ton und Leiste', await ev("!document.getElementById('cookAlarm') && _cookAlarm === null"))
        check('«Fertig» in der Leiste löscht den abgelaufenen Timer (Zeile wieder bereit)', await ev("document.querySelector('.cv3-timer').dataset.state") == 'idle')
        # OK in der Timerzeile: neuer Timer läuft ab, Zeile bestätigt ihn selbst
        await ev(f"() => {{ startTimer('{TID}', 600); const t = state.timers['{TID}']; t.endTime = Date.now() - 1; tickTimer('{TID}'); }}")
        await page.wait_for_selector('.cv3-timer[data-state="done"]')
        await page.click('[data-action="cook-timer-ack"]')
        check('OK in der Timerzeile beendet den abgelaufenen Timer (Zeile wieder bereit)', await ev("document.querySelector('.cv3-timer').dataset.state") == 'idle')
        await ev("() => cookAlarmStop()")

        # 7 Freihändig: Tippzonen sind bewusst entfernt; Tippen auf Karte oder Zutat wechselt den Schritt nicht
        async def tap(side):
            box = await ev("() => { const r = document.querySelector('.cv3-card').getBoundingClientRect(); return [r.left, r.right, r.top]; }")
            x = box[1] - 12 if side == 'r' else box[0] + 12
            await page.mouse.click(x, box[2] + 4); await page.wait_for_timeout(250)
        s0 = await ev("state.cookStepIndex"); await tap('r'); s1 = await ev("state.cookStepIndex"); await tap('l'); s2 = await ev("state.cookStepIndex")
        check('Antippen der Karte rechts/links wechselt den Schritt nicht', (s0, s1, s2) == (1, 1, 1), str((s0, s1, s2)))
        await page.click('.cv3-ing-btn'); check('Tippen auf eine Zutat wechselt keinen Schritt', await ev("state.cookStepIndex") == 1)
        await ev("cookVoiceHandle('weiter')"); v1 = await ev("state.cookStepIndex")
        await ev("cookVoiceHandle('zurück')"); v2 = await ev("state.cookStepIndex")
        await ev("cookVoiceHandle('wir rühren jetzt weiter und dann')"); v3 = await ev("state.cookStepIndex")
        check('Sprachbefehle «weiter»/«zurück», ganze Sätze werden ignoriert', (v1, v2, v3) == (2, 1, 1), str((v1, v2, v3)))
        await ev("() => { window.webkitSpeechRecognition = function () { this.start = () => { window.__recStarted = true; }; this.abort = () => {}; }; render(); }")
        await page.click('[data-action="cook-sheet"][data-sheet="menu"]'); await page.wait_for_selector('[data-action="cook-voice-control"]')
        await page.click('[data-action="cook-voice-control"]')
        check('Sprachsteuerung im Optionen-Fenster zuschaltbar (nur wenn verfügbar)', await ev("state.cookVoiceControl === true && window.__recStarted === true"))
        await ev("() => { state.cookVoiceControl = false; cookVoiceStop(); closeModal(); }"); await page.wait_for_function("() => !state.modal")

        # 8 Schlussbild und Kochverlauf
        await ev("() => { state.cookStepIndex = 2; render(); }")
        await page.click('[data-action="cook-finish"]'); await page.wait_for_selector('.cv3--finish')
        fin = await ev("() => { const h = document.querySelector('.cv3--finish h2'); return { t: h.textContent, f: getComputedStyle(h).fontFamily }; }")
        check('Schlussbild «Guten Appetit.» (App-Schrift)', fin['t'] == 'Guten Appetit.' and 'Lilita' not in fin['f'], str(fin))
        before = await ev(f"(state.recipes.find(r => r.id === '{RID}').cookLog || []).length")
        await page.click('[data-action="cook-complete"]'); await page.wait_for_selector('.detail-main')
        rec = await ev(f"dbGetAll().then(l => l.find(r => r.id === '{RID}'))")
        log = rec.get('cookLog') or []
        check('Gekocht ohne Notiz: Eintrag im Verlauf (date, cooked), lastCookedAt gesetzt', len(log) == before + 1 and log[-1].get('cooked') is True and log[-1].get('text') == '' and log[-1].get('date') == rec.get('lastCookedAt'), str(log[-1:]))
        det = await ev("() => { state.detailTab = 'steps'; render(); const l = document.querySelector('.cook-last-line'); return { line: l && l.textContent, notesTab: Array.from(document.querySelectorAll('.tab-v2')).some(t => t.textContent.trim() === 'Notizen') }; }")
        check('Rezeptdetail: dezent «Zuletzt gekocht am …»', bool(det['line']) and det['line'].startswith('Zuletzt gekocht am'), str(det))
        nt = await ev(f"""() => {{ const r = state.recipes.find(x => x.id === '{RID}'); r.notes = ''; r.cookLog = (r.cookLog || []).filter(n => !String(n.text || '').trim()); render();
          return {{ n: r.cookLog.length, tab: Array.from(document.querySelectorAll('.tab-v2')).some(t => t.textContent.trim() === 'Notizen') }}; }}""")
        check('Kochverlauf ohne Notiz erzeugt keinen leeren Notizen-Reiter', nt['n'] >= 1 and not nt['tab'], str(nt))
        check('Keine Seitenfehler', not errs, str(errs[:3]))
        await b.close()
    print('\nFEHLGESCHLAGEN:', FAIL or 'keine')
asyncio.run(main())
sys.exit(1 if FAIL else 0)
