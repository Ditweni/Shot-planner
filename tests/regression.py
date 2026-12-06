# Shot planner regression test. Run from the repo folder:
#   python3 -m http.server 8766 &   then   python3 tests/regression.py
# It copies index.html to _t.html with a test hook, drives every feature, and prints PASS/FAIL lines.
import asyncio, json, os, re, sys, time, wave, struct, math, random, base64
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
h = open(os.path.join(ROOT, 'index.html')).read(); i = h.rindex('}\n</script>')
open(os.path.join(ROOT, '_t.html'), 'w').write(h[:i] + 'window.__e=s=>eval(s);' + h[i:])
WAV = '/tmp/sp_test.wav'
if not os.path.exists(WAV):
    sr = 22050; d = []
    for L, on in [(0.5,0),(1.8,1),(0.6,0),(2.4,1),(0.5,0),(1.2,1),(0.7,0),(2.0,1),(0.6,0)]:
        for k in range(int(L*sr)):
            t = k/sr; v = (0.5*math.sin(2*math.pi*180*t)*(0.6+0.4*math.sin(2*math.pi*4*t)) if on else 0)+random.uniform(-.01,.01); d.append(int(v*32000))
    w = wave.open(WAV,'w'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(b''.join(struct.pack('<h',x) for x in d)); w.close()
URL = 'http://localhost:8766/_t.html'
results = []
def check(name, ok, info=''):
    results.append((name, bool(ok))); print(('PASS ' if ok else 'FAIL ') + name + ('' if ok else '  -> ' + str(info)[:300]))

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={'width': 1400, 'height': 950}, accept_downloads=True)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        ev = lambda c: pg.evaluate("c=>__e(c)", c)
        nums = lambda: ev("JSON.stringify(visible().map(v=>v.n))")
        async def page(n): await pg.click(f"text={['1. Script','2. Shot list','3. Board'][n-1]}"); await pg.wait_for_timeout(250)
        await pg.goto(URL); await pg.wait_for_timeout(1200)

        # --- fresh start
        check('fresh device starts blank', await ev("S.name==='Untitled project'&&S.shots.length===0"))

        # --- script writing
        await ev("S.text.music=['Phone swiping into igbo music','Close up surprised face','Low angle wide shot dancing'].join('\\n');S.doc.music=null;renderEditor();refreshShots();1")
        check('lines become shots', await ev("S.shots.length===3"))
        check('size/angle detected from text', await ev("S.shots[1].size==='C'&&S.shots[2].angle==='L'"), await ev("JSON.stringify(S.shots.map(s=>[s.size,s.angle]))"))
        ed = pg.locator('#ed .row .ed').nth(2); await ed.click(); await pg.keyboard.press('End'); await pg.keyboard.press('Enter'); await pg.keyboard.type('Bopping head')
        await page(2)
        check('Enter adds a new line/shot', await ev("S.shots.length===4"))
        await page(1)
        row = pg.locator('#ed .row').nth(3); await row.hover(); await row.locator('.gx').click(); await page(2)
        check('delete line removes shot', await ev("S.shots.length===3"))
        await page(1)
        ed = pg.locator('#ed .row .ed').nth(0); await ed.click(); await pg.keyboard.press('Control+a'); await pg.keyboard.press('Control+b'); await pg.mouse.click(1300, 900)
        check('bold formatting kept in doc', await ev("/<b>|<strong>|font-weight/.test(S.doc.music[0].html)"), await ev("S.doc.music[0].html"))

        # --- undo / redo
        await ev("S.shots[0].t='Undo me';relines();1"); await pg.wait_for_timeout(600)
        await ev("undo();1"); await pg.wait_for_timeout(200)
        check('undo restores previous text', await ev("S.shots[0].t!=='Undo me'"))
        await ev("redo();1"); await pg.wait_for_timeout(200)
        check('redo re-applies', await ev("S.shots[0].t==='Undo me'"))

        # --- shot list tagging + locations
        await page(2)
        await pg.locator('#lines .ln').nth(0).locator('.tg').click()
        await pg.locator('#lines .ln').nth(0).locator('.pick .ch', has_text='Medium').first.click()
        check('tag size from Tag menu', await ev("S.shots[0].size==='M'"))
        await pg.click('#supBtn'); await pg.wait_for_timeout(200)
        n0 = await ev("S.locs.length"); await pg.click('#addLoc'); await pg.keyboard.type('Aunties kitchen'); await pg.keyboard.press('Enter'); await pg.wait_for_timeout(200)
        check('add location', await ev(f"S.locs.length==={n0}+1"), await ev("JSON.stringify(S.locs)"))
        await ev("S.shots[0].loc=S.locs[S.locs.length-1].id;S.shots[1].loc=S.shots[0].loc;relines();1")
        t = pg.locator('#lines .ln').nth(2).locator('textarea'); await t.click(); await pg.keyboard.press('End'); await pg.keyboard.press('Enter'); await pg.wait_for_timeout(150)
        check('Enter in shot list adds extra shot', await ev("S.shots.length===4&&!S.shots[3].src"))

        # --- beat: load, slice, markers
        await pg.set_input_files('#af', WAV); await pg.wait_for_timeout(1200)
        check('beat loads', await ev("!!BUF&&S.dur>9"))
        await ev("S.marks=[];offset=0;tap();offset=2;tap();offset=4;tap();offset=6;tap();1")
        check('slicing places marks', await ev("S.marks.length===4"), await ev("JSON.stringify(S.marks)"))
        check('markers drawn', await pg.locator('#tl .mk:not(.in)').count() == 4)
        mk = pg.locator('#tl .mk').nth(2); bb = await mk.bounding_box(); await pg.mouse.click(bb['x']+bb['width']/2, bb['y']+20)
        check('click marker moves playhead', await ev("Math.abs(offset-TL().items[2].vs)<0.05&&S.marks[2]===4"))
        bb = await pg.locator('#tl .mk').nth(1).bounding_box(); await pg.mouse.move(bb['x']+8, bb['y']+20); await pg.mouse.down(); await pg.mouse.move(bb['x']+60, bb['y']+20, steps=4); await pg.mouse.up()
        check('drag marker changes cut', await ev("S.marks[1]>2.1"), await ev("JSON.stringify(S.marks)"))
        await ev("selM=new Set([3]);deleteMarks();1")
        check('delete marker', await ev("S.marks.length===3"))
        await ev("insertShotAfter(S.shots.length-1);const L=S.shots[S.shots.length-1];L.t='Silent';L.nm=2;refreshShots();1")
        check('no-music shot adds silence', await ev("TL().items.some(x=>x.kind==='nm')"))
        await ev("S.shots[S.shots.length-1].nm=null;refreshShots();1")
        before = await nums()

        # --- hold / continuation / numbering
        await ev("setHold(0,true);relines();1")
        after = json.loads(await nums())
        check('hold makes 1 ct-A, numbers after stay', after[1] == '1 ct-A' and after[2:] == json.loads(before)[2:], after)
        await ev("setHold(0,false);relines();1")
        check('unhold restores numbers', await nums() == before, await nums())

        # --- lock numbers
        await pg.click('.lockB:visible'); await ev("insertShotAfter(0);1")
        ln = json.loads(await nums())
        check('locked numbers give letters', ln[:3] == ['1','1A','2'], ln)
        await pg.click('.lockB:visible')
        ln = json.loads(await nums())
        check('unlock renumbers', ln == [str(k+1) for k in range(len(ln))], ln)
        await ev("deleteShot(1);1")

        # --- board
        await page(3)
        check('board cards render', await pg.locator('#board .cd').count() == await ev("S.shots.length"))
        await pg.click('#vPh'); await pg.wait_for_timeout(200)
        check('photo mode shows drop area', await pg.locator('#board .cd .ph0').count() > 0)
        img = 'data:image/png;base64,' + base64.b64encode(open(os.path.join(ROOT, 'icon-192.png'),'rb').read()).decode()
        await pg.evaluate("([c,i])=>__e(c.replace('IMG',i))", ["S.shots[0].img='IMG';renderBoard();1", img])
        check('photo shows on card', await pg.locator('#board .cd').nth(0).locator('img').count() == 1)
        await pg.click('#v3d')
        card = pg.locator('#board .cd').nth(0); await card.click(button='right'); await pg.wait_for_timeout(150)
        check('right-click menu opens', await pg.locator('.cmenu').count() == 1)
        await pg.click('.cmenu >> text=Copy shot'); 
        card = pg.locator('#board .cd').nth(2); await card.click(button='right'); await pg.click('.cmenu >> text=Shot type (size, angle, subject)')
        check('paste shot type', await ev("S.shots[2].size===S.shots[0].size"))
        n = await ev("S.shots.length"); await pg.locator('#board .cd').nth(0).hover(); await pg.locator('#board .cd').nth(0).locator('.addb').click()
        check('+ adds a shot after card', await ev(f"S.shots.length==={n}+1"))
        await pg.click('#oShoot'); await pg.wait_for_timeout(200)
        check('shoot order groups by location', await pg.locator('#board .lgp').count() >= 1)
        await pg.click('#oStory')
        z = await ev("S.bz||1"); await pg.click('#zOut')
        check('zoom out', await ev(f"S.bz<{z}"))
        await pg.click('#zPct')
        await pg.click('#pdfB')
        async with pg.expect_download() as di: await pg.click('.pmenu >> text=Export PDF')
        d = await di.value; pth = '/tmp/sp_test.pdf'; await d.save_as(pth)
        check('PDF exports', open(pth,'rb').read(5) == b'%PDF-')
        await pg.mouse.click(5, 900)

        # --- voiceover mode
        await page(1); await pg.click('#mVo'); await pg.wait_for_timeout(200)
        await ev("S.text.vo='Welcome to Lagos. Every morning starts with traffic. But the energy is unmatched. This is home.';S.doc.vo=null;renderEditor();refreshShots();1")
        check('VO estimate timing without recording', await ev("TL()&&TL().est===true&&TL().total>3"))
        await page(2); await pg.set_input_files('#af', WAV); await pg.wait_for_timeout(1200)
        await ev("autoCut();1")
        check('auto-cut finds line starts', await ev("S.marks.length===4"), await ev("JSON.stringify(S.marks)"))
        await ev("offset=TL().items[1].vs+0.9;tapVO();1")
        check('M inside a line adds B-roll', await ev("S.shots.length===5&&!S.shots[2].vo"), await ev("JSON.stringify(S.shots.map(s=>s.vo||s.t))"))
        check('split marker drawn', await pg.locator('#tl .mk.in').count() == 1)
        await pg.click('text=1. Script'); await pg.click('#mMu'); await pg.wait_for_timeout(200)
        check('mode switch keeps music beat', await ev("S.mode==='music'&&!!BUF&&S.marks.length>=3"))

        # --- projects + persistence
        await pg.wait_for_timeout(1800); await pg.reload(); await pg.wait_for_timeout(1500)
        check('reload keeps project and beat', await ev("S.shots.length>=4&&!!BUF"))
        await pg.click('#projB')
        async with pg.expect_download() as di: await pg.click('.pmenu >> text=Export a backup file')
        bk = '/tmp/sp_backup.json'; await (await di.value).save_as(bk)
        check('backup export', json.load(open(bk))['app'] == 'ditweni-shotplanner')
        await pg.click('#projB'); await pg.click('.pmenu >> text=New project'); await pg.wait_for_timeout(1500)
        check('new project is blank', await ev("S.shots.length===0&&PLIST.length===2"), await ev("JSON.stringify([S.shots.length,PLIST.length,S.name])"))
        await pg.click('#projB'); await pg.set_input_files('#impF', bk); await pg.wait_for_timeout(1800)
        check('import backup', await ev("S.shots.length>=4&&PLIST.length===3&&!!BUF"), await ev("JSON.stringify([S.shots.length,PLIST.length,!!BUF,S.name])"))
        await pg.click('#projB'); await pg.click('.pmenu >> text=Delete this project'); await pg.click('.pmenu >> text=Click again'); await pg.wait_for_timeout(1500)
        check('delete project', await ev("PLIST.length===2"))

        check('no page errors', not errs, errs)
        await b.close()
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results)-len(bad)}/{len(results)} passed" + (": failed " + ', '.join(bad) if bad else ''))
    os.remove(os.path.join(ROOT, '_t.html'))
asyncio.run(main())
