"""
Автотест життєвого циклу віджета (без Twitch).
Запуск:  python tests/test_lifecycle.py [--chrome /path/to/chrome]
Потрібно: pip install playwright && playwright install chromium
Подаємо події напряму у функції onBegin/onProgress/onLock/onEnd і перевіряємо
видимість картки, плавність анімацій та відсутність JS-помилок.
"""
import asyncio, sys, pathlib
from playwright.async_api import async_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
URL = (ROOT / "widget" / "index.html").as_uri()

def chrome_path():
    if "--chrome" in sys.argv:
        return sys.argv[sys.argv.index("--chrome") + 1]
    return None

async def main():
    fails = []
    def check(name, cond):
        print(("PASS " if cond else "FAIL ") + name)
        if not cond: fails.append(name)

    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=chrome_path())
        pg = await b.new_page(viewport={"width": 680, "height": 360})
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(URL + "?lock_hide=2&hide=1&speed=400")
        vis = lambda: pg.evaluate("document.getElementById('card').classList.contains('show')")

        # 1. begin -> visible
        await pg.evaluate("""onBegin({id:'t',title:'T',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:[{id:'a',title:'A',color:'blue'},{id:'b',title:'B',color:'pink'}]},true)""")
        check("видимий після begin", await vis())

        # 2. smooth tween: значення мають бути проміжними
        await pg.evaluate("onProgress({id:'t',outcomes:[{id:'a',users:1,channel_points:1000},{id:'b',users:1,channel_points:9000}]})")
        await pg.wait_for_timeout(1200)
        await pg.evaluate("onProgress({id:'t',outcomes:[{id:'a',users:5,channel_points:30000},{id:'b',users:2,channel_points:10000}]})")
        await pg.wait_for_timeout(100)  # анімація чисел ~0.4 с — беремо значення на її початку
        mid = await pg.evaluate("document.querySelector('[data-tw=\"c0\"]').textContent")
        check(f"плавний перехід відсотків (проміжне значення {mid})", 10 < int(mid) < 75)

        # 3. manual lock -> hides after lock_hide
        await pg.evaluate("onLock({id:'t',outcomes:[{id:'a',users:5,channel_points:30000},{id:'b',users:2,channel_points:10000}]})")
        await pg.wait_for_timeout(1000); check("ще видимий через 1с після lock", await vis())
        await pg.wait_for_timeout(1500); check("схований через 2.5с після lock", not await vis())

        # 4. end -> visible again, results rendered, then hides
        await pg.evaluate("""onEnd({id:'t',status:'resolved',winning_outcome_id:'a',outcomes:[
            {id:'a',top_predictors:[{user_name:'x',channel_points_used:100,channel_points_won:150}]},
            {id:'b',top_predictors:[{user_name:'y',channel_points_used:50,channel_points_won:0}]}]})""")
        await pg.wait_for_timeout(300)
        check("знову видимий після end", await vis())
        check("списки результатів показані", await pg.evaluate("document.getElementById('results').classList.contains('on')"))
        # картка по центру: списки над нею не мають вилазити за верх джерела 680×360 (offsetTop ігнорує transform)
        await pg.wait_for_timeout(300)  # дочекатися кінця анімації появи картки (.45 с)
        rtop = await pg.evaluate("document.getElementById('results').getBoundingClientRect().top")
        check(f"списки вміщаються над карткою (top={rtop})", rtop >= 0)
        await pg.wait_for_timeout(3000); check("схований після результатів", not await vis())

        # 5. timer reaches 0 without lock event -> hides
        await pg.evaluate("""onBegin({id:'u',title:'U',locks_at:new Date(Date.now()+1000).toISOString(),
            outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true)""")
        await pg.wait_for_timeout(3500); check("схований після 00:00 без події lock", not await vis())

        # 6. cancel
        await pg.evaluate("""onBegin({id:'c',title:'C',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true)""")
        await pg.evaluate("onEnd({id:'c',status:'canceled',winning_outcome_id:null,outcomes:[{id:'a'},{id:'b'}]})")
        await pg.wait_for_timeout(200)
        check("скасування показує банер", await pg.evaluate("document.getElementById('banner').classList.contains('on')"))

        # 7. велике джерело (повний екран) -> картка в центрі й розтягнута на всю ширину
        await pg.set_viewport_size({"width": 1920, "height": 1080})
        await pg.wait_for_timeout(600)
        x, y, w, h = await pg.evaluate("(r => [r.x, r.y, r.width, r.height])(card.getBoundingClientRect())")
        check(f"картка в центрі 1920×1080 ({x + w/2:.0f}, {y + h/2:.0f})", abs(x + w/2 - 960) <= 3 and abs(y + h/2 - 540) <= 3)
        # масштаб рахується від реальної висоти картки + місця під списки, тож ширина — «майже на весь екран», не точне число
        check(f"картка масштабована під джерело (ширина {w:.0f})", 1600 <= w <= 1920 * 640 / 660 + 1)
        # результати 3 варіантів на весь екран теж вміщаються
        await pg.evaluate("""onBegin({id:'m',title:'M',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:['a','b','c'].map(id=>({id,title:id}))},true)""")
        await pg.evaluate("""onEnd({id:'m',status:'resolved',winning_outcome_id:'a',outcomes:['a','b','c'].map(id=>({id,
            top_predictors:[{user_name:'n'+id,channel_points_used:100,channel_points_won:id==='a'?300:null}]}))})""")
        await pg.wait_for_timeout(600)
        rt = await pg.evaluate("document.getElementById('results').getBoundingClientRect().top")
        check(f"списки 3 варіантів вміщаються на 1920×1080 (top={rt:.0f})", rt >= 0)

        # 7б. text_size=150: заголовок крупніший, а списки 3 варіантів і далі вміщаються
        th = lambda: pg.evaluate("document.getElementById('title').getBoundingClientRect().height / card.getBoundingClientRect().width")
        h1 = await th()
        await pg.goto(URL + "#text_size=150"); await pg.reload()
        await pg.evaluate("""onBegin({id:'m',title:'M',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:['a','b','c'].map(id=>({id,title:id}))},true)""")
        await pg.evaluate("""onEnd({id:'m',status:'resolved',winning_outcome_id:'a',outcomes:['a','b','c'].map(id=>({id,
            top_predictors:[{user_name:'n'+id,channel_points_used:100,channel_points_won:id==='a'?300:null}]}))})""")
        await pg.wait_for_timeout(600)
        h2 = await th()
        check(f"text_size=150 збільшує текст відносно картки ({h2 / h1:.2f}×)", 1.4 < h2 / h1 < 1.6)
        rt = await pg.evaluate("document.getElementById('results').getBoundingClientRect().top")
        check(f"з text_size=150 списки вміщаються (top={rt:.0f})", rt >= 0)

        # 7в. позиція й розмір: x/y/size, картка зі списками лишається в кадрі
        await pg.goto(URL + "#x=25&y=60&size=50"); await pg.reload()
        await pg.evaluate("""onBegin({id:'p',title:'P',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true)""")
        await pg.wait_for_timeout(600)
        x, y, w, h = await pg.evaluate("(r => [r.x, r.y, r.width, r.height])(card.getBoundingClientRect())")
        check(f"x=25 y=60 size=50 ({x + w/2:.0f}, {y + h/2:.0f}, ширина {w:.0f})", abs(x + w/2 - 480) < 3 and abs(y + h/2 - 648) < 3 and abs(w - 1920 * .5 * 640 / 660) < 3)
        await pg.goto(URL + "#x=100&y=0"); await pg.reload()
        await pg.evaluate("""onBegin({id:'e',title:'E',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true)""")
        await pg.evaluate("""onEnd({id:'e',status:'resolved',winning_outcome_id:'a',outcomes:[{id:'a',top_predictors:[0,1,2,3,4,5].map(k=>({user_name:'w'+k,channel_points_used:100,channel_points_won:200}))},
            {id:'b',top_predictors:[{user_name:'l',channel_points_used:50,channel_points_won:null}]}]})""")
        await pg.wait_for_timeout(800)
        rr = await pg.evaluate("[document.getElementById('results').getBoundingClientRect().top, card.getBoundingClientRect().right, limited]")
        check(f"x=100 y=0: списки й картка в кадрі, limited ({[round(v) if isinstance(v, float) else v for v in rr]})", rr[0] >= 0 and rr[1] <= 1920.5 and rr[2] is True)

        # 7г. годинник Twitch: ПК відстає на 40 с — таймер ставок має йти за часом Twitch (message_timestamp EventSub)
        await pg.goto(URL); await pg.reload()
        tt = await pg.evaluate("""(() => {
            const twitch = Date.now() + 40000;                       // справжній час (Twitch) на 40 с попереду ПК
            syncClock(new Date(twitch).toISOString().replace("Z", "123456Z"));  // наносекунди, як у Twitch
            onBegin({id:'k',title:'K',locks_at:new Date(twitch + 60000).toISOString(),
                outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true);
            return [document.getElementById('timer').textContent, Math.round(clockOffset() / 1000)];
        })()""")
        check(f"таймер за годинником Twitch, а не ПК ({tt[0]}, поправка {tt[1]} с)", tt[0] in ("01:00", "00:59") and tt[1] == 40)

        # 7д. старіші дані не перезаписують новіші (EventSub і Helix можуть приходити не по черзі)
        r = await pg.evaluate("""(() => {
            onBegin({id:'g',title:'G',locks_at:new Date(Date.now()+60000).toISOString(),outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true);
            const ok1 = onProgress({id:'g',outcomes:[{id:'a',users:3,channel_points:5000},{id:'b',users:2,channel_points:3000}]});
            const ok2 = onProgress({id:'g',outcomes:[{id:'a',users:2,channel_points:4000},{id:'b',users:2,channel_points:3000}]});
            return [ok1, ok2, state.outcomes[0].channel_points];
        })()""")
        check(f"старіші ставки відкидаються ({r})", r == [True, False, 5000])

        # 7е. debug=1: журнал подій із затримкою «в дорозі»
        await pg.goto(URL + "#debug=1"); await pg.reload()
        txt = await pg.evaluate("dbg('EventSub progress', new Date(twitchNow() - 350).toISOString(), 0.4, 8000), document.getElementById('dbg').textContent")
        check(f"діагностика показує затримку ({txt.splitlines()[-1].strip()[:60]})", "в дорозі" in txt and "мс" in txt and await pg.is_visible("#dbg"))

        # 7є. anim: тривалість анімації оновлень
        async def pct_after(q, ms):
            await pg.goto(URL + q); await pg.reload()
            return await pg.evaluate(f"""(async () => {{
                onBegin({{id:'n',title:'N',locks_at:new Date(Date.now()+60000).toISOString(),outcomes:[{{id:'a',title:'A'}},{{id:'b',title:'B'}}]}},true);
                onProgress({{id:'n',outcomes:[{{id:'a',users:1,channel_points:1000}},{{id:'b',users:1,channel_points:9000}}]}});
                await new Promise(r => setTimeout(r, 2200));
                onProgress({{id:'n',outcomes:[{{id:'a',users:5,channel_points:31000}},{{id:'b',users:2,channel_points:9000}}]}});
                await new Promise(r => setTimeout(r, {ms}));
                return [+document.querySelector('[data-tw="c0"]').textContent, CFG.anim];
            }})()""")
        v0 = await pct_after("#anim=0", 50)
        check(f"anim=0 — одразу кінцеве значення ({v0})", v0 == [78, 0])
        v1 = await pct_after("#anim=1500", 300)
        check(f"anim=1500 — ще в дорозі через 0.3 с ({v1})", 10 < v1[0] < 70 and v1[1] == 1500)
        await pg.goto(URL + "#anim=abc"); await pg.reload()
        check("сміття в anim → 400", await pg.evaluate("CFG.anim") == 400)

        # 8. параметри з #fragment (токен не йде на сервер); без token віджет нікуди не стукає
        await pg.goto(URL + "#client_id=abc&rows=3"); await pg.reload()
        check("параметри читаються з #", await pg.evaluate("CFG.clientId === 'abc' && CFG.rows === 3"))
        check("гучність за замовчуванням 0.5", await pg.evaluate("CFG.volume") == 0.5)
        await pg.goto(URL + "#volume=abc"); await pg.reload()
        check("сміття в volume → за замовчуванням", await pg.evaluate("CFG.volume") == 0.5)
        await pg.goto(URL + "#volume=0"); await pg.reload()
        check("volume=0 — без звуку (аудіоконтекст не створюється)", await pg.evaluate("playStartSound(), audioCtx === null"))
        await pg.goto(URL + "#volume=0.3"); await pg.reload()
        check("м'який дзвіночок грає без помилок", await pg.evaluate("playStartSound(), audioCtx !== null"))
        await pg.goto(URL + "#theme=vice"); await pg.reload()  # зміна лише # не перезавантажує сторінку
        check("theme=vice вмикає тему", await pg.evaluate("document.body.classList.contains('vice')"))
        await pg.goto(URL + "#theme=hud"); await pg.reload()
        check("theme=hud вмикає тему", await pg.evaluate("document.body.classList.contains('hud')"))
        await pg.goto(URL + "#theme=slant"); await pg.reload()
        check("theme=slant = vice + нахил", await pg.evaluate("document.body.className === 'vice slant'"))
        await pg.goto(URL + "#theme=cs2"); await pg.reload()
        await pg.evaluate("""onBegin({id:'z',title:'Z',locks_at:new Date(Date.now()+5000).toISOString(),
            outcomes:[{id:'a',title:'A'},{id:'b',title:'B'}]},true)""")
        await pg.wait_for_timeout(400)
        check("theme=cs2: тема й червоний таймер в останні 10 с", await pg.evaluate(
            "document.body.classList.contains('cs2') && document.getElementById('timer').classList.contains('low')"))
        await pg.goto(URL + "#theme=cs2x"); await pg.reload()
        check("theme=cs2x = cs2 + іконки", await pg.evaluate("document.body.className === 'cs2 cs2x'"))
        # 4 варіанти в темі з більшими шрифтами: списки результатів не мають вилазити за верх (fit міряє реальну висоту)
        await pg.evaluate("""onBegin({id:'q',title:'Q',locks_at:new Date(Date.now()+60000).toISOString(),
            outcomes:[0,1,2,3].map(i=>({id:'o'+i,title:'T'+i}))},true)""")
        await pg.evaluate("""onEnd({id:'q',status:'resolved',winning_outcome_id:'o2',outcomes:[0,1,2,3].map(i=>({id:'o'+i,
            top_predictors:[0,1,2].map(k=>({user_name:'p'+i+k,channel_points_used:100,channel_points_won:i===2?300:null}))}))})""")
        await pg.wait_for_timeout(800)
        rt = await pg.evaluate("document.getElementById('results').getBoundingClientRect().top")
        check(f"cs2x, 4 варіанти: списки в кадрі (top={rt:.0f})", rt >= 0)
        cups = await pg.evaluate("[...document.querySelectorAll('.multi-row.winner .line span')].filter(e => getComputedStyle(e, '::after').content.includes('🏆')).length")
        check(f"кубок лише біля назви переможця ({cups})", cups == 1)
        await pg.goto(URL + "#theme=x%20y"); await pg.reload()
        check("невідома тема ігнорується", await pg.evaluate("document.body.className === ''"))

        check("немає JS-помилок " + str(errs), not errs)
        await b.close()
    sys.exit(1 if fails else 0)

asyncio.run(main())
