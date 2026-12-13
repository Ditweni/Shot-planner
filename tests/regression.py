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
        check('Enter in shot list adds a New shot line', await ev("S.shots.length===4&&S.shots[3].src===EMPTY&&S.doc.music.some(b=>b.id===S.shots[3].bid&&b.es&&!lineOf(b))"), await ev("JSON.stringify(S.shots.map(s=>[s.src,s.bid]))"))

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

        # --- v8: lines tied to shots by a hidden ID
        await page(1)
        await ev("S.shots=[];S.store.music=S.shots;S.marks=[];S.text.music=['VHS of me working','Performance holding the mic','Playing the bass on the Akai'].join('\\n');S.doc.music=null;renderEditor();refreshShots();1")
        guts = lambda: ev("JSON.stringify([...document.querySelectorAll('#ed .row:not(.ghost) .gut')].map(g=>g.textContent))")
        ed = pg.locator('#ed .row .ed').nth(2); await ed.click(); await pg.keyboard.press('End'); await pg.keyboard.press('Enter'); await pg.keyboard.type('Dancing'); await pg.wait_for_timeout(450)
        check('Enter numbers the new line while typing', await ev("S.shots.length===4") and json.loads(await guts())[3] == '4', await guts())
        await pg.keyboard.press('Enter'); await pg.keyboard.type('VHS of me working'); await pg.wait_for_timeout(450)
        g = json.loads(await guts())
        check('pasted copy of a line gets its own number', g[0] == '1' and g[4] == '5' and not any('–' in x for x in g), g)
        check('copied line has its own shot', await ev("S.shots.length===5&&new Set(S.shots.map(s=>s.bid)).size===5"))
        await ev("S.act=4;paintActive();1")
        check('red playback line stays on the right line', await ev("document.querySelector('#ed .row.play')&&+document.querySelector('#ed .row.play').dataset.id===S.shots[4].bid"))
        await ev("S.act=null;paintActive();1")
        # undo with Ctrl/Cmd+Z while typing
        await pg.mouse.click(5, 900); await pg.wait_for_timeout(1200)
        ed = pg.locator('#ed .row .ed').nth(0); await ed.click(); await pg.keyboard.press('End'); await pg.keyboard.type(' extra words'); await pg.wait_for_timeout(1300)
        await pg.keyboard.press('Control+z'); await pg.wait_for_timeout(300)
        check('Cmd+Z while typing undoes in the app', await ev("lineOf(blocks()[0])==='VHS of me working'"), await ev("lineOf(blocks()[0])"))
        await pg.keyboard.press('Control+Shift+z'); await pg.wait_for_timeout(300)
        check('Shift+Cmd+Z redoes', await ev("lineOf(blocks()[0])==='VHS of me working extra words'"), await ev("lineOf(blocks()[0])"))
        await pg.mouse.click(5, 900); await pg.wait_for_timeout(1200)
        await ev("S.shots[1].size='C';1"); await pg.wait_for_timeout(1300)
        await pg.click('#undoB'); await pg.wait_for_timeout(300)
        check('Undo button undoes a tag', await ev("!S.shots[1].size"), await ev("S.shots[1].size"))
        # Option-drag copies a line with everything
        await ev("S.shots[1].size='C';S.shots[1].angle='L';S.shots[1].loc=S.locs[0].id;S.shots[1].img='data:image/png;base64,iVBORw0KGgo=';renderEditor();1")
        await ev("""(()=>{const rows=[...document.querySelectorAll('#ed .row:not(.ghost)')];const src=rows[1],tg=rows[3];const dt=new DataTransfer();src.querySelector('.grip').dispatchEvent(new DragEvent('dragstart',{bubbles:true,altKey:true,dataTransfer:dt}));const r=tg.getBoundingClientRect();tg.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,altKey:true,clientY:r.bottom-2,dataTransfer:dt}));tg.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,altKey:true,clientY:r.bottom-2,dataTransfer:dt}));return 1})()""")
        await pg.wait_for_timeout(300)
        check('Option-drag copies the line with all tags', await ev("S.shots.length===6&&S.shots[4].src==='Performance holding the mic'&&S.shots[4].size==='C'&&S.shots[4].angle==='L'&&S.shots[4].loc===S.locs[0].id&&!!S.shots[4].img&&S.shots[4].bid!==S.shots[1].bid&&S.shots[1].size==='C'"), await ev("JSON.stringify(S.shots.map(s=>[s.src,s.size,s.bid]))"))
        # adding shots elsewhere makes real empty shot lines
        await ev("insertShotAfter(0);1"); await pg.wait_for_timeout(300)
        check('shot added from the Board is an empty shot line', await ev("S.shots[1].src===EMPTY&&lineOf(blocks()[1])===''&&blocks()[1].es&&document.querySelector('#ed .row[data-id=\"'+blocks()[1].id+'\"] .ed').dataset.ph==='Empty shot'&&document.querySelectorAll('#ed .row.ghost').length===0"), await ev("JSON.stringify(blocks().map(lineOf))"))
        await ev("S.shots.push(mk('',null,null,''));refreshShots();1"); await pg.wait_for_timeout(300)
        check('shot added from a cut in the track is an empty shot line', await ev("blocks()[blocks().length-1].es&&lineOf(blocks()[blocks().length-1])===''&&S.shots.every(s=>s.src)&&document.querySelectorAll('#ed .row.ghost').length===0"), await ev("JSON.stringify(blocks().map(lineOf))"))
        # Shot list: add before shot 1
        await page(2); n0 = await ev("S.shots.length")
        await pg.locator('#lines .linb').first.click(); await pg.wait_for_timeout(300)
        check('Shot list adds a shot before shot 1', await ev(f"S.shots.length==={n0}+1&&S.shots[0].src===EMPTY&&lineOf(blocks()[0])===''"), await ev("JSON.stringify(blocks().map(lineOf))"))
        await pg.keyboard.type('Drone over the city'); await pg.mouse.click(5, 900); await pg.wait_for_timeout(300)
        check('typing an empty shot description fills its script line', await ev("lineOf(blocks()[0])==='Drone over the city'"), await ev("lineOf(blocks()[0])"))
        check('Subject row is gone', await ev("![...document.querySelectorAll('.ph')].some(x=>x.textContent==='Subject')"))
        # typing straight into an empty shot line: no text to delete first
        await page(1); n0 = await ev("S.shots.length")
        await ev("insertShotAfter(0);1"); await pg.wait_for_timeout(300)
        await pg.locator('#ed .row:not(.ghost) .ed').nth(1).click(); await pg.keyboard.type('Wide of the studio'); await pg.wait_for_timeout(400)
        check('typing into an empty shot line keeps the same shot', await ev(f"S.shots.length==={n0}+1&&lineOf(blocks()[1])==='Wide of the studio'&&S.shots[1].src==='Wide of the studio'&&S.shots[1].t==='Wide of the studio'"), await ev("JSON.stringify([S.shots.length,blocks().map(lineOf),S.shots[1].t])"))
        await pg.mouse.click(5, 900); await pg.wait_for_timeout(200)
        # Board: location and setup
        await page(3)
        await pg.locator('#board .cd .where').first.click(); await pg.wait_for_timeout(200)
        await pg.locator('#board .wpk .ch.lc').first.click(); await pg.wait_for_timeout(200)
        check('Board sets location', await ev("S.shots[0].loc===S.locs[0].id"), await ev("S.shots[0].loc"))
        await pg.locator('#board .wpk .ch.add', has_text='+ setup').first.click(); await pg.keyboard.type('Tripod, 35mm'); await pg.keyboard.press('Enter'); await pg.wait_for_timeout(200)
        check('Board adds a setup', await ev("!!S.shots[0].setup&&S.setups.some(x=>x.l===S.shots[0].setup&&x.d==='Tripod, 35mm')"), await ev("JSON.stringify(S.setups)"))
        # Board: Cmd+C / Cmd+V on a card
        await ev("S.wherePick=null;renderBoard();1")
        await pg.locator('#board .cd .chd').nth(2).click(); n0 = await ev("S.shots.length"); sid = await ev("selSid")
        await ev("window._dt=new DataTransfer();document.dispatchEvent(new ClipboardEvent('copy',{clipboardData:_dt,bubbles:true,cancelable:true}));document.dispatchEvent(new ClipboardEvent('paste',{clipboardData:_dt,bubbles:true,cancelable:true}));1"); await pg.wait_for_timeout(300)
        check('Cmd+C / Cmd+V copies a Board card', await ev(f"S.shots.length==={n0}+1&&S.shots[3].t===S.shots[2].t&&S.shots[3].size===S.shots[2].size&&S.shots[3].bid!==S.shots[2].bid&&selSid===S.shots[3].id"), await ev("JSON.stringify(S.shots.map(s=>[s.t,s.size]))"))
        n0 = await ev("S.shots.length"); await ev("deleteShot(3);1"); await pg.wait_for_timeout(200)
        check('deleting a shot also deletes its line', await ev(f"S.shots.length==={n0}-1&&blocks().filter(b=>partsOf(b).length).length===S.shots.length"))
        # older projects (matched by words) convert on open
        await page(1)
        await ev("S.doc.music=[{id:901,html:'VHS',h:false},{id:902,html:'Mic',h:false},{id:903,html:'VHS',h:false}];const a=mk('VHS','C');a.src='VHS';const b=mk('Mic');b.src='Mic';const c=mk('Drone at night');S.shots=[a,b,c];S.store.music=S.shots;S.marks=[];refreshShots();renderEditor();1"); await pg.wait_for_timeout(300)
        check('old project: duplicate lines get separate shots, tags kept', await ev("S.shots.length===4&&S.shots[0].bid===901&&S.shots[0].size==='C'&&S.shots[3].bid===903&&!S.shots[3].size"), await ev("JSON.stringify(S.shots.map(s=>[s.src,s.bid,s.size]))"))
        check('old project: extra shot becomes a script line', await ev("JSON.stringify(blocks().map(lineOf))===JSON.stringify(['VHS','Mic','Drone at night','VHS'])"), await ev("JSON.stringify(blocks().map(lineOf))"))
        check('old project: numbers 1-4 in the script', json.loads(await guts()) == ['1','2','3','4'], await guts())
        await ev("S.text.music=['Phone swiping into igbo music','Close up surprised face','Low angle wide shot dancing','Bopping head'].join('\\n');S.doc.music=null;S.shots=[];S.store.music=S.shots;S.marks=[];renderEditor();refreshShots();1")

        # --- timings: adding shots never shifts the other shots; Shift-drag moves every line after
        await page(2)
        BM = "JSON.stringify(Object.fromEntries(TL().items.filter(x=>x.kind==='mu').map(x=>[S.shots[x.i].id,[x.bs,x.be]])))"
        reset = "S.text.music=['A','B','C','D'].join('\\n');S.doc.music=null;S.shots=[];S.store.music=S.shots;S.marks=[0.5,2.9,5.9,8.0];refreshShots();1"
        async def keeps(name, act, split_idx):
            await ev(reset); await pg.wait_for_timeout(200); a = json.loads(await ev(BM)); ids = await ev("JSON.stringify(S.shots.map(s=>s.id))"); ids = json.loads(ids)
            await ev(act); await pg.wait_for_timeout(300); z = json.loads(await ev(BM))
            bad = [k for k in a if k not in z or (z[k] != a[k] and not (split_idx is not None and k == str(ids[split_idx]) and z[k][0] == a[k][0]))]
            check(name, not bad, json.dumps([a, z]))
        await ev(reset); await pg.wait_for_timeout(200)
        await keeps('adding before shot 1 keeps every timing', "document.querySelector('#lines .linb').click();1", None)
        check('shot added before shot 1 starts as No music', await ev("S.shots[0].nm===2&&S.shots[0].src===EMPTY"))
        await keeps('adding between shots only splits the shot above', "insertShotAfter(1);1", 1)
        await keeps('pasting a shot only splits the shot above', "S.clip=JSON.parse(JSON.stringify(S.shots[0]));insertShotAfter(1,S.clip);1", 1)
        await keeps('Option-drag copy only splits the shot above', "copyLine(S.shots[1].bid,{id:S.shots[2].bid,below:true});1", 2)
        await keeps('new script line only splits the shot above', "blocks().splice(2,0,{id:++bid,html:'New',h:false});refreshShots();1", 1)
        await ev(reset); await pg.wait_for_timeout(300)
        m0 = json.loads(await ev("JSON.stringify(S.marks)"))
        box = await pg.locator('#tl .mk[data-k="1"]').bounding_box(); x = box['x']+box['width']/2; y = box['y']+box['height']/2
        await pg.mouse.move(x, y); await pg.mouse.down(); await pg.keyboard.down('Shift')
        for k in range(1, 9): await pg.mouse.move(x+5*k, y)
        await pg.mouse.up(); await pg.keyboard.up('Shift'); await pg.wait_for_timeout(300)
        m1 = json.loads(await ev("JSON.stringify(S.marks)")); d = [round(m1[i]-m0[i],2) for i in range(4)]
        check('Shift-drag moves every line after it', d[0] == 0 and d[1] > 0.2 and d[1] == d[2] == d[3], [m0, m1])
        await ev(reset); await pg.wait_for_timeout(300)
        await pg.click('#ctl .ripB'); check('Move all after switch turns on', await ev("S.rip===true&&document.querySelector('#ctl .ripB').classList.contains('on')"))
        box = await pg.locator('#tl .mk[data-k="2"]').bounding_box(); x = box['x']+box['width']/2; y = box['y']+box['height']/2
        await pg.mouse.move(x, y); await pg.mouse.down()
        for k in range(1, 9): await pg.mouse.move(x-5*k, y)
        await pg.mouse.up(); await pg.wait_for_timeout(300)
        m2 = json.loads(await ev("JSON.stringify(S.marks)")); d = [round(m2[i]-m0[i],2) for i in range(4)]
        check('switch on: dragging moves every line after it', d[0] == 0 and d[1] == 0 and d[2] < -0.2 and d[2] == d[3], [m0, m2])
        await pg.click('#ctl .ripB'); await ev(reset); await pg.wait_for_timeout(300)
        box = await pg.locator('#tl .mk[data-k="1"]').bounding_box(); x = box['x']+box['width']/2; y = box['y']+box['height']/2
        await pg.mouse.move(x, y); await pg.mouse.down()
        for k in range(1, 9): await pg.mouse.move(x+5*k, y)
        await pg.mouse.up(); await pg.wait_for_timeout(300)
        m3 = json.loads(await ev("JSON.stringify(S.marks)")); d = [round(m3[i]-m0[i],2) for i in range(4)]
        check('plain drag still moves one line', d[1] > 0.2 and d[0] == d[2] == d[3] == 0, [m0, m3])
        await ev(reset); await pg.wait_for_timeout(300)
        box = await pg.locator('#tl .mk[data-k="1"]').bounding_box(); x = box['x']+box['width']/2; y = box['y']+box['height']/2
        await pg.mouse.move(x, y); await pg.mouse.down(); await pg.keyboard.down('Shift')
        for k in range(1, 30): await pg.mouse.move(x+40*k, y)
        await pg.mouse.up(); await pg.keyboard.up('Shift'); await pg.wait_for_timeout(300)
        m4 = json.loads(await ev("JSON.stringify(S.marks)")); d = [round(m4[i]-m0[i],2) for i in range(4)]
        check('Shift-drag stops together at the end of the track', await ev("Math.abs(S.marks[3]-(S.dur-0.1))<0.06") and d[0] == 0 and d[1] == d[2] == d[3] > 0, [m0, m4])
        await ev("S.text.music=['Phone swiping into igbo music','Close up surprised face','Low angle wide shot dancing','Bopping head'].join('\\n');S.doc.music=null;S.shots=[];S.store.music=S.shots;S.marks=[];refreshShots();1")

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
