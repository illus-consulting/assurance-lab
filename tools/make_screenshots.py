#!/usr/bin/env python3
"""Maintainers only: regenerates docs/img from docs/captures (real command output) and from the running app and guide.

Needs Playwright with Chrome and Pillow, and the app's native runner (Go). Run from the lab root after `make setup`:
  LAB_RUNNER=native python3 tools/make_screenshots.py
"""
import asyncio
import html
import io
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

LAB = Path(__file__).resolve().parent.parent
CAP, IMG = LAB / "docs" / "captures", LAB / "docs" / "img"
CHROME = os.environ.get("CHROME", "/usr/bin/google-chrome")

TERM = """<!doctype html><meta charset=utf-8><style>
body{margin:0;background:#fff}
.w{display:inline-block;margin:12px;border-radius:10px;overflow:hidden;box-shadow:0 2px 10px #0003;background:#101820}
.bar{height:30px;background:#26313d;display:flex;align-items:center;padding-left:12px;gap:7px}
.bar i{width:11px;height:11px;border-radius:50%;background:#56616d}
pre{margin:0;padding:14px 18px 18px;color:#dfe6ee;font:13px/1.5 Menlo,'DejaVu Sans Mono',monospace;white-space:pre}
.p{color:#8fa3b8}.PASS{color:#5fd39a;font-weight:700}.FAIL{color:#ff7b72;font-weight:700}.SKIP{color:#8fa3b8}.hl{color:#ffd479}
</style><div class=w id=w><div class=bar><i></i><i></i><i></i></div><pre>@@</pre></div>"""


def term_html(command, text, width=150):
    lines = []
    for raw in text.rstrip("\n").splitlines():
        line = raw.rstrip()
        if len(line) > width:
            line = line[:width - 1] + "…"
        e = html.escape(line)
        for word in ("PASS", "FAIL", "SKIP"):
            e = e.replace("  %s  " % word, '  <span class="%s">%s</span>  ' % (word, word), 1).replace("  %s " % word, '  <span class="%s">%s</span> ' % (word, word), 1)
        if "Result:" in e or "Self-test" in e or "Forgejo check" in e or "remote rejected" in e:
            e = '<span class="hl">%s</span>' % e
        lines.append(e)
    return TERM.replace("@@", '<span class="p">$ %s</span>\n' % html.escape(command) + "\n".join(lines))


def gif(frames, path, seconds):
    images = [Image.open(io.BytesIO(f)).convert("RGB") for f in frames]
    w = 1000
    images = [im.resize((w, int(im.height * w / im.width)), Image.LANCZOS).quantize(colors=128, method=Image.MEDIANCUT) for im in images]
    images[0].save(path, save_all=True, append_images=images[1:], duration=[int(s * 1000) for s in seconds], loop=0, optimize=True)


def sh(*args, **kw):
    kw.setdefault("cwd", str(LAB))
    return subprocess.run(list(args), **kw)


async def main():
    IMG.mkdir(parents=True, exist_ok=True)
    terms = [("setup", "make selftest", "selftest.txt"), ("gate-pass", "make gate REPO=trips", "gate-trips.txt"),
             ("push-e1", "git push origin ex1", "push-ex1.txt"), ("push-e3", "git push origin ex3", "push-ex3.txt"),
             ("push-e7-secure", "git push origin ex7-secure", "push-ex7-secure.txt"), ("push-e15", "git push origin ex15", "push-ex15.txt"),
             ("push-e16", "git push origin ex16", "push-ex16.txt"), ("push-e17", "git push origin ex17", "push-ex17.txt"), ("app-check", "make app-check", "app-check.txt"),
             ("app-check-e4", "make app-check", "app-check-ex4.txt"), ("forge-check", "make forge-check", "forge-check.txt")]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--no-sandbox", "--no-proxy-server"])
        pg = await b.new_page(viewport={"width": 1500, "height": 900}, device_scale_factor=2)
        for name, command, source in terms:
            await pg.set_content(term_html(command, (CAP / source).read_text()))
            await (await pg.query_selector("#w")).screenshot(path=str(IMG / ("term-%s.png" % name)))
        await pg.close()

        # ---- the guide, served live with the captured gate results ----
        for repo in ("trips", "prediction"):
            d = LAB / ".lab" / "last" / repo
            d.mkdir(parents=True, exist_ok=True)
            shutil.copy(str(CAP / ("results-%s.json" % repo)), str(d / "results.json"))
        server = subprocess.Popen([sys.executable, "gate/guide.py"], cwd=str(LAB), stdout=subprocess.DEVNULL)
        time.sleep(1.5)
        pg = await b.new_page(viewport={"width": 1440, "height": 860})
        await pg.goto("http://localhost:8090/")
        await pg.evaluate("localStorage.clear()")
        await pg.reload()
        await pg.click("nav button:has-text('Before you start')")
        await pg.screenshot(path=str(IMG / "guide-start.png"))
        await pg.click("nav button:has-text('Follow one column')")
        await pg.evaluate("document.querySelector('main .card').scrollIntoView()")
        await pg.screenshot(path=str(IMG / "guide-column.png"))
        frames = []
        await pg.click("nav button:has-text('E1 ')")
        await pg.wait_for_timeout(300)
        await pg.evaluate("document.querySelector('.opts').scrollIntoView({block:'center'})")
        frames.append(await pg.screenshot())
        await pg.click("label:has-text('Unit tests')")
        await pg.click("label:has-text('CALM')")
        frames.append(await pg.screenshot())
        await pg.click("text=Check my prediction")
        frames.append(await pg.screenshot())
        await pg.click("main >> text=Show the explanation")
        await pg.focus("svg .edge.added")
        await pg.keyboard.press("Enter")
        await pg.wait_for_timeout(300)
        frames.append(await pg.screenshot())
        await pg.evaluate("document.getElementById('main').scrollTop = 0")
        await pg.screenshot(path=str(IMG / "guide-e1.png"))
        gif(frames, IMG / "guide-predict.gif", [2, 2, 3, 5])
        await pg.close()
        server.terminate()

        # ---- the app ----
        async def app(branch, shots):
            sh("git", "checkout", "-q", branch, cwd=str(LAB / "work" / "sharing"))
            sh(sys.executable, "gate/app.py", "down", stdout=subprocess.DEVNULL)
            sh(sys.executable, "gate/app.py", "up", stdout=subprocess.DEVNULL)
            ctx = await b.new_context(viewport={"width": 1280, "height": 800})
            pg = await ctx.new_page()
            await pg.goto("http://localhost:8080/")
            await pg.wait_for_selector("text=Choose a demo driver")
            frames = [await pg.screenshot()]
            if shots:
                await pg.screenshot(path=str(IMG / "app-signin.png"))
            await pg.click("text=Sign in as Driver One")
            await pg.wait_for_selector("text=No trips yet")
            frames.append(await pg.screenshot())
            await pg.click("#highway")
            await pg.wait_for_selector("text=highway", timeout=20000)
            await pg.wait_for_selector("#trips td:has-text('7.34 km')", timeout=20000)
            await pg.wait_for_timeout(500)
            frames.append(await pg.screenshot())
            await pg.click("#again")
            await pg.wait_for_selector("text=each point counts once")
            await pg.wait_for_timeout(3000)
            frames.append(await pg.screenshot())
            await pg.click("#share")
            await pg.wait_for_selector("#link a")
            frames.append(await pg.screenshot())
            if shots:
                await pg.screenshot(path=str(IMG / "app-main.png"))
                gif(frames, IMG / "app-drive.gif", [2, 2, 3, 4, 4])
            link = await pg.get_attribute("#link a", "href")
            mech = await ctx.new_page()
            await mech.set_viewport_size({"width": 760, "height": 620})
            await mech.goto(link)
            await mech.screenshot(path=str(IMG / ("mechanic-%s.png" % ("main" if branch == "main" else "e4"))))
            await ctx.close()

        try:
            await app("main", True)
            await app("ex4", False)
        finally:
            sh("git", "checkout", "-q", "main", cwd=str(LAB / "work" / "sharing"))
            sh(sys.executable, "gate/app.py", "down", stdout=subprocess.DEVNULL)
        await b.close()
    for f in sorted(IMG.iterdir()):
        print("%-28s %7.0f kB" % (f.name, f.stat().st_size / 1024))


if __name__ == "__main__":
    asyncio.run(main())
