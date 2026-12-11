"""Real browser acceptance against the running Compose stack."""

import json
from pathlib import Path
from datetime import datetime, timedelta
from websockets.sync.client import connect
from playwright.sync_api import sync_playwright, expect

OUT = Path("artifacts")
OUT.mkdir(exist_ok=True)
TAP = """(() => {
 const Original = window.WebSocket;
 window.__frames = []; window.__latencies = [];
 window.WebSocket = class extends Original {
  constructor(...args) { super(...args); this.addEventListener('message', e => {
   const data=JSON.parse(e.data); if(!data.cranes)return;
   window.__latest=data;
   if(data.server_time) for(const c of data.cranes) {
    const m=c.position;
    if(m.status==='VALID'&&window.__sequences?.[c.id]!==m.sequence){
     (window.__sequences ||= {})[c.id]=m.sequence;
     requestAnimationFrame(()=>window.__latencies.push(Date.now()-Date.parse(m.measured_at)));
    }
   }
  }); }
 };
})();"""

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        viewport={"width": 1440, "height": 1080}, locale="ru-RU"
    )
    context.add_init_script(TAP)
    errors = []
    em = context.new_page()
    mon = context.new_page()
    for page in (em, mon):
        page.on("pageerror", lambda e: errors.append(str(e)))
    em.goto("http://localhost:5173")
    mon.goto("http://localhost:5174")
    for page in (em, mon):
        page.wait_for_load_state("networkidle")
    expect(em.get_by_text("Сервер подключён")).to_be_visible()
    em.get_by_role("button", name="Сбросить", exact=True).click()
    mon.wait_for_function("window.__latest?.cranes.every(c=>c.synchronized)")
    # Inspect actual rendered controls before exercising them.
    (OUT / "emulator-dom.txt").write_text(
        em.locator("main").inner_text(), encoding="utf-8"
    )
    # Holding an arrow during pause must not move the crane when another tab resumes.
    with connect("ws://localhost:8001/ws") as control:
        control.send(json.dumps({"action": "pause"}))
        em.wait_for_function("window.__latest?.paused")
        em.locator("h1").click()
        em.keyboard.down("ArrowRight")
        try:
            em.wait_for_timeout(300)
            control.send(json.dumps({"action": "pause"}))
            em.wait_for_function("window.__latest?.paused === false")
            em.wait_for_timeout(600)
            assert em.evaluate("window.__latest.cranes[0].cmd_y === 0 && window.__latest.cranes[0].y_m === 29")
        finally:
            em.keyboard.up("ArrowRight")
    assert em.get_by_role("combobox", name="Груз CRANE_01").count() == 0
    grab_buttons = em.get_by_role("button", name="Взять", exact=True)
    grab_buttons.nth(0).click()
    grab_buttons.nth(1).click()
    mon.wait_for_function(
        "window.__latest.cranes[0].mass_kg===500 && window.__latest.cranes[1].mass_kg===1000"
    )
    em.get_by_role("button", name="Отпустить", exact=True).nth(1).click()
    mon.wait_for_function("window.__latest.cranes[1].mass_kg===0")
    button = em.get_by_role("button", name="CRANE_01 Y+", exact=True)
    button.hover()
    em.mouse.down()
    em.wait_for_timeout(1200)
    em.mouse.up()
    em.wait_for_function(
        "window.__latest.cranes[0].cmd_y===0 && window.__latest.cranes[0].vy===0"
    )
    y = em.evaluate("window.__latest.cranes[0].y_m")
    assert y > 29.5, y
    mon.wait_for_function(
        "(y)=>Math.abs(window.__latest.cranes[0].position.values.y_m-y)<.02", arg=y
    )
    # Keyboard control and window blur both cancel commands.
    em.locator("h1").click()
    em.keyboard.press("2")
    em.keyboard.down("ArrowUp")
    em.wait_for_timeout(500)
    em.keyboard.up("ArrowUp")
    em.wait_for_function("window.__latest.cranes[1].cmd_x===0")
    button.hover()
    em.mouse.down()
    em.wait_for_timeout(300)
    em.evaluate("window.dispatchEvent(new Event('blur'))")
    em.mouse.up()
    em.wait_for_function("window.__latest.cranes[0].cmd_y===0")
    em.get_by_label("Сценарий", exact=True).select_option("position_off")
    em.get_by_role("button", name="Применить сценарий").click()
    mon.wait_for_function("window.__latest.cranes[0].position.status==='STALE'")
    expect(mon.get_by_text("Последнее известное положение", exact=True)).to_be_visible()
    mon.screenshot(path=str(OUT / "monitor-stale.png"), full_page=True)
    em.get_by_label("Сценарий", exact=True).select_option("ideal")
    em.get_by_role("button", name="Применить сценарий").click()
    mon.wait_for_function("window.__latest.cranes[0].synchronized")
    em.get_by_role("button", name="Сбросить", exact=True).click()
    em.wait_for_timeout(500)
    em.screenshot(path=str(OUT / "emulator-desktop.png"), full_page=True)
    mon.screenshot(path=str(OUT / "monitor-desktop.png"), full_page=True)
    mon.get_by_role("button", name="Replay", exact=True).click()
    mon.get_by_role("button", name="Загрузить", exact=True).click()
    expect(mon.get_by_role("slider", name="Позиция воспроизведения")).to_be_visible(
        timeout=15000
    )
    mon.get_by_role("button", name="▶ Играть", exact=True).click()
    mon.wait_for_timeout(500)
    mon.screenshot(path=str(OUT / "replay-desktop.png"), full_page=True)
    timeline = mon.get_by_role("slider", name="Позиция воспроизведения")
    timeline.press("End")
    restart = mon.get_by_role("button", name="↻ С начала", exact=True)
    expect(restart).to_be_enabled()
    restart.click()
    expect(mon.get_by_role("button", name="Ⅱ Пауза", exact=True)).to_be_visible()
    assert timeline.evaluate("(el) => Number(el.value) < Number(el.max)")
    # A prior seed may supply a map, but is not a measurement in this interval.
    future = datetime.now() + timedelta(days=2)
    mon.get_by_label("Начало", exact=True).fill(future.isoformat(timespec="seconds"))
    mon.get_by_label("Конец", exact=True).fill((future + timedelta(seconds=5)).isoformat(timespec="seconds"))
    mon.get_by_role("button", name="Загрузить", exact=True).click()
    expect(mon.get_by_text("За этот интервал измерений нет.", exact=False)).to_be_visible()
    mon.get_by_role("button", name="Live", exact=True).click()
    for page, name in [(em, "emulator"), (mon, "monitor")]:
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
        page.screenshot(path=str(OUT / f"{name}-mobile.png"), full_page=True)
    # Acceptance latency is measured in a visible Live monitor, without fault
    # scenarios or background-tab animation-frame throttling in this sample.
    mon.bring_to_front()
    mon.evaluate("window.__latencies = []")
    mon.wait_for_timeout(6000)
    samples = mon.evaluate("window.__latencies")
    samples = sorted(v for v in samples if v >= 0)
    p95 = samples[min(len(samples) - 1, int(len(samples) * 0.95))]
    assert p95 < 1000, p95
    assert not errors, errors
    report = {
        "result": "passed",
        "browser_latency_p95_ms": p95,
        "latency_samples": len(samples),
        "console_errors": errors,
        "screenshots": 6,
    }
    (OUT / "browser-report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report))
    browser.close()
