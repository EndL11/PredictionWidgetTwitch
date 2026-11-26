"""
Автотест сторінки налаштувань StreamerTools (setup/): вкладки, генерація посилання таймера, OAuth state.
Запуск:  python tests/test_setup.py [--chrome /path/to/chrome]
"""
import asyncio, sys, pathlib
from playwright.async_api import async_playwright

URL = (pathlib.Path(__file__).resolve().parent.parent / "setup" / "index.html").as_uri()
exe = sys.argv[sys.argv.index("--chrome") + 1] if "--chrome" in sys.argv else None

async def main():
    fails = []
    def check(name, cond):
        print(("PASS " if cond else "FAIL ") + name)
        if not cond: fails.append(name)

    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=exe)
        pg = await b.new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        on = lambda tab: pg.evaluate(f"document.getElementById('tab-{tab}').classList.contains('on')")

        # 1. вкладки
        await pg.goto(URL)
        check("за замовчуванням — огляд", await on("overview"))
        await pg.click("nav a[data-tab=timer]"); await pg.wait_for_timeout(100)  # hashchange асинхронний
        check("клік відкриває вкладку таймера", await on("timer") and not await on("overview"))
        await pg.goto(URL + "#predictions"); await pg.reload()
        check("#predictions відкриває прогнози", await on("predictions"))
        check("стиль прогнозів за замовчуванням — GTA 6", await pg.evaluate("document.getElementById('theme').value") == "vice")
        await pg.fill("#vol", "30"); await pg.dispatch_event("#vol", "input")
        check("повзунок гучності показує значення", await pg.evaluate("document.getElementById('vol-v').textContent") == "30")
        await pg.click("#vol-test")  # «Прослухати» не має кидати помилок
        await pg.wait_for_timeout(200)

        # 2. посилання таймера з керуванням з чату
        await pg.goto(URL + "#timer"); await pg.reload()
        await pg.fill("#t-channel", "@Some_Streamer")
        await pg.click("#t-make")
        out = await pg.evaluate("document.getElementById('t-out').textContent")
        check(f"посилання таймера ({out.split('/')[-1]})", out.endswith("#channel=some_streamer&theme=vice") and "/timer/" in out)
        await pg.fill("#t-tsize", "150"); await pg.fill("#t-csize", "80")
        await pg.click("#t-make")
        out = await pg.evaluate("document.getElementById('t-out').textContent")
        check("розміри напису й цифр у посиланні", "title_size=150" in out and "clock_size=80" in out)
        await pg.fill("#t-tsize", "100"); await pg.fill("#t-csize", "100")
        await pg.select_option("#t-days", "custom")
        await pg.click("#t-make")
        check("свій текст днів обовʼязковий", await pg.evaluate("document.getElementById('t-msg').className") == "err")
        await pg.fill("#t-dtext", "доба,доби,діб"); await pg.click("#t-make")
        out = await pg.evaluate("document.getElementById('t-out').textContent")
        check("days=custom і days_text у посиланні", "days=custom" in out and "days_text=" in out)
        await pg.select_option("#t-days", "full")
        await pg.fill("#t-channel", "bad name!")
        await pg.click("#t-make")
        check("невалідний логін — помилка", await pg.evaluate("document.getElementById('t-msg').className") == "err")
        await pg.select_option("#t-mode", "start"); await pg.select_option("#t-theme", "sa")
        await pg.click("#t-make")
        out = await pg.evaluate("document.getElementById('t-out').textContent")
        check("режим від часу старту", "#start=" in out and "theme=sa" in out and "channel" not in out)

        # 2б. прев'ю: завантажується, повзунок рухає таймер, перетягування напису повертає значення в повзунки
        await pg.goto(URL + "#timer"); await pg.reload(); await pg.wait_for_timeout(1500)
        fr = pg.frame_locator("#t-frame")
        await pg.locator("#t-pv").scroll_into_view_if_needed()
        check("прев'ю показує таймер у режимі preview", await fr.locator("body.preview #clock").count() == 1)
        await pg.fill("#t-size", "40"); await pg.dispatch_event("#t-size", "input"); await pg.wait_for_timeout(200)
        await pg.fill("#t-x", "20"); await pg.dispatch_event("#t-x", "input"); await pg.wait_for_timeout(300)
        check("повзунок x рухає блок у прев'ю", await fr.locator("#pos").evaluate("e => e.style.left") == "20%")
        lab = await fr.locator("#label").bounding_box()
        await pg.mouse.move(lab["x"] + lab["width"] / 2, lab["y"] + lab["height"] / 2); await pg.mouse.down()
        await pg.mouse.move(lab["x"] + lab["width"] / 2 + 30, lab["y"] + lab["height"] / 2 + 15, steps=4); await pg.mouse.up()
        await pg.wait_for_timeout(200)
        check("перетягування напису оновлює повзунки", await pg.input_value("#t-tx") != "0" and await pg.input_value("#t-ty") != "0")
        await pg.fill("#t-channel", "abc"); await pg.click("#t-make")
        out = await pg.evaluate("document.getElementById('t-out').textContent")
        check(f"розташування в посиланні ({out.split('#')[1]})", "x=20" in out and "size=40" in out and "title_x=" in out and "preview" not in out and "start" not in out)

        # 2в. прев'ю прогнозу: стан ставок, повзунок розміру, перетягування, результати, зміна стилю перезавантажує прев'ю
        await pg.goto(URL + "#predictions"); await pg.reload(); await pg.wait_for_timeout(1500)
        await pg.locator("#p-pv").scroll_into_view_if_needed()
        pf = pg.frame_locator("#p-frame")
        check("прев'ю прогнозу показує картку", await pf.locator("body.preview #card.show").count() == 1)
        await pg.fill("#p-size", "50"); await pg.dispatch_event("#p-size", "input"); await pg.wait_for_timeout(300)
        cw = (await pf.locator("#card").bounding_box())["width"]
        await pg.fill("#p-size", "100"); await pg.dispatch_event("#p-size", "input"); await pg.wait_for_timeout(300)
        check("повзунок розміру міняє картку", (await pf.locator("#card").bounding_box())["width"] > cw * 1.5)
        cb = await pf.locator("#card").bounding_box()
        await pg.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2); await pg.mouse.down()
        await pg.mouse.move(cb["x"] + cb["width"] / 2, cb["y"] + cb["height"] / 2 + 30, steps=4); await pg.mouse.up()
        await pg.wait_for_timeout(200)
        check("перетягування картки оновлює повзунок y", await pg.input_value("#p-y") != "50")
        before = await pf.locator("[data-tw=p0]").text_content() + await pf.locator("[data-tw=p1]").text_content()
        await pg.click("#p-bet"); await pg.wait_for_timeout(700)
        check("«+ Нова ставка» оновлює прев'ю", before != await pf.locator("[data-tw=p0]").text_content() + await pf.locator("[data-tw=p1]").text_content())
        await pg.fill("#anim", "900"); await pg.dispatch_event("#anim", "input")
        check("тривалість анімації йде в прев'ю", "anim=900" in await pg.evaluate("pHash()"))
        await pg.click("#p-results"); await pg.wait_for_timeout(600)
        check("кнопка «Результати» показує списки", await pf.locator("#results.on .prow").count() > 0)
        await pg.select_option("#theme", "cs2x"); await pg.wait_for_timeout(1500)
        check("зміна стилю перезавантажує прев'ю й зберігає стан", await pf.locator("body.cs2x #results.on").count() == 1)
        check("розташування йде в прев'ю", "y=" in await pg.evaluate("pHash()"))

        # 3. повернення з Twitch: підроблений state відхиляється, хеш прибирається
        await pg.goto(URL + "#access_token=fake&state=evil"); await pg.reload()
        check("чужий state відхилено", await pg.evaluate("document.getElementById('redir').value") == ""
              and await pg.evaluate("location.hash") == "#predictions" and await on("predictions"))

        check("немає JS-помилок " + str(errs), not errs)
        await b.close()
    sys.exit(1 if fails else 0)

asyncio.run(main())
