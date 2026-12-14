"""Render the README images (hero.png, icon.png) from HTML.

Every number drawn here is copied from examples/demo_fastapi/optimization_log.md.
Rebuild: pip install playwright && python docs/assets/render.py
"""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

OUT = Path(__file__).parent

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
:root{--paper:#f7f6f2;--ink:#0f0f0e;--muted:#5c5a54;--line:#d9d6ce;--green:#22c55e;
      --dgreen:#166534;--red:#b91c1c}
body{background:var(--paper);color:var(--ink);font-family:Inter,sans-serif}
.mono{font-family:'IBM Plex Mono',monospace}
"""

FONTS = (
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@500;700;800;900'
    '&family=IBM+Plex+Mono:wght@400;500;600;700&display=block" rel="stylesheet">'
)

HERO = """
<style>
body{width:1280px;height:640px;padding:48px 60px 40px;display:flex;flex-direction:column}
.top{display:flex;justify-content:space-between;font-size:22px;color:var(--muted)}
.top b{color:var(--ink);font-weight:600}
.grid{flex:1;display:grid;grid-template-columns:1fr 1.08fr;gap:40px;align-items:center}
.big{font-size:124px;font-weight:900;letter-spacing:-6px;line-height:.9}
.cap{font-size:24px;color:var(--muted);margin-top:14px}
.bars{margin-top:34px;display:flex;flex-direction:column;gap:14px}
.bar{display:flex;align-items:center;gap:16px;font-size:22px}
.bar .k{width:84px;color:var(--muted)}
.bar .v{font-family:Inter;font-weight:800;font-size:28px}
.term{background:#fbfaf7;border:2px solid var(--line);border-radius:12px;padding:26px 28px;
      font-size:17px;line-height:1.65;white-space:pre;overflow:hidden}
.dim{color:var(--muted)} .ok{color:var(--dgreen);font-weight:600} .bad{color:var(--red);font-weight:600}
.foot{border-top:3px solid var(--ink);padding-top:16px;display:flex;justify-content:space-between;
      font-size:20px}
.foot span:last-child{color:var(--muted)}
</style>
<div class="top mono"><b>db-route-optimizer</b><span>// prove it or it didn't happen</span></div>
<div class="grid">
  <div>
    <div class="big">221 &rarr; 3</div>
    <div class="cap mono">queries for one screen, same JSON</div>
    <div class="bars mono">
      <div class="bar"><span class="k">before</span>
        <span style="height:40px;width:420px;background:var(--red)"></span><span class="v">221</span></div>
      <div class="bar"><span class="k">after</span>
        <span style="height:40px;width:6px;background:var(--green)"></span><span class="v">3</span></div>
    </div>
  </div>
  <div class="term mono"><span class="dim">$ make reproduce   # postgres 16, run 2</span>
<span class="dim">scenario              med_b  med_a    Nx  eq</span>
dashboard_3x_nplus1   71.49  10.88  <span class="ok">6.57  True</span>
<span class="dim">                      queries:</span> <span class="ok">221 -&gt; 3</span>

<span class="dim">$ dbro-querycount</span>
<span class="bad">guard caught it -&gt; expected &lt;= 5</span>
<span class="bad">queries, got 51.</span> <span class="dim">likely N+1:</span>
<span class="dim">50x SELECT ... WHERE posts.user_id = ?</span></div>
</div>
<div class="foot mono"><span>count &rarr; change one thing &rarr; measure &rarr; log</span>
<span>Postgres 16 &middot; n=30 &middot; examples/demo_fastapi</span></div>
"""

ICON = """
<style>
body{width:512px;height:512px;display:flex;flex-direction:column;justify-content:center;
     align-items:center;gap:10px}
.n{font-size:200px;font-weight:900;letter-spacing:-10px;line-height:.9}
.n span{color:var(--red)}
.u{height:14px;width:300px;background:var(--green)}
</style>
<div class="n">N<span>+1</span></div><div class="u"></div>
"""


async def render(page, html: str, size: tuple[int, int], name: str, scale: int) -> None:
    await page.set_viewport_size({"width": size[0], "height": size[1]})
    await page.set_content(f"<!doctype html><meta charset=utf-8>{FONTS}<style>{CSS}</style>{html}")
    await page.wait_for_load_state("networkidle")
    await page.evaluate("document.fonts.ready")
    overflow = await page.evaluate(
        "document.body.scrollHeight > innerHeight || document.body.scrollWidth > innerWidth"
    )
    if overflow:
        raise SystemExit(f"{name}: content overflows the canvas")
    await page.screenshot(path=str(OUT / name))
    print("wrote", OUT / name, f"({size[0] * scale}x{size[1] * scale})")


async def main() -> None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome")
        hero = await browser.new_page(device_scale_factor=2)
        await render(hero, HERO, (1280, 640), "hero.png", 2)
        icon = await browser.new_page(device_scale_factor=2)
        await render(icon, ICON, (512, 512), "icon.png", 2)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
