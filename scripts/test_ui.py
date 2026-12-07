"""Browser regression tests for 6MFluent. All learner data is synthetic and isolated."""
import json
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE = os.environ.get("FLUENT_TEST_URL", "http://127.0.0.1:8765/")
ENGINE = sys.argv[1] if len(sys.argv)>1 else "chromium"
REPORT = Path("ui-report") / ENGINE
REPORT.mkdir(parents=True, exist_ok=True)
results = []
errors = []

def record(name, fn):
    try:
        fn()
        results.append({"check": name, "status": "pass"})
        print("PASS", name, flush=True)
    except Exception as exc:
        results.append({"check": name, "status": "fail", "detail": str(exc)})
        print("FAIL", name, str(exc), flush=True)

def open_day(page, day):
    page.evaluate("(d)=>location.hash='day-'+d",day)
    expect(page.locator(".lesson-title small")).to_contain_text(f"DAY {day:03d}")

def no_overflow(page):
    dims = page.evaluate("({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth})")
    assert dims["scroll"] <= dims["width"]+2, dims

with sync_playwright() as p:
    browser = getattr(p,ENGINE).launch(headless=True)
    ctx = browser.new_context(viewport={"width":1440,"height":900}, reduced_motion="reduce")
    page = ctx.new_page()
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(BASE+"#roadmap",wait_until="domcontentloaded")
    expect(page.locator(".stats")).to_contain_text("180/180")
    def roadmap():
        for i in range(6):
            page.locator(f".month[data-month='{i}']").click()
            expect(page.locator(".days .day")).to_have_count(30)
            expect(page.locator(".days .review")).to_have_count(4)
            expect(page.locator(".days .assess")).to_have_count(1)
        page.locator("#lessonfilter").select_option("pending")
        expect(page.locator(".days .day:visible")).to_have_count(0)
        page.locator("#lessonfilter").select_option("all")
        page.locator("#lessonsearch").fill("DAY 180")
        expect(page.locator(".days .day:visible")).to_have_count(1)
        page.locator("#lessonsearch").fill("")
    record("Six roadmap tabs, review colors and search/filter",roadmap)
    def all_days():
        for day in range(1,181):
            open_day(page,day)
            assert page.locator(".structure-card").count()>=5, day
            assert page.locator(".listen-question").count()>=5, day
            assert page.locator(".vocab .word").count()>=10, day
            assert page.locator(".translation-item").count()>=15, day
            expect(page.locator("#connected-writing")).to_be_visible()
            if day>=169:
                assert page.locator("[data-hint]:enabled").count()==0,day
        expect(page.locator("#bottomnav [data-bottom='181']")).to_be_disabled()
    if ENGINE=="chromium":
        record("Render all 180 lesson routes and validate lesson controls",all_days)
    def interaction():
        open_day(page,1)
        expect(page.locator("#bottomnav [data-bottom='0']").first).to_be_disabled()
        first=page.locator("#sentence-0")
        expect(first.locator("[data-reveal]")).to_be_disabled()
        first.locator("textarea").fill("I am a financial analyst.")
        first.locator("[data-reveal]").click()
        expect(first.locator("[data-feedback]")).to_be_visible()
        first.locator("[data-ratingvalue='1']").click()
        page.locator("[data-listen='0']").fill("A financial analyst.")
        page.locator("#connected-writing").fill("My test paragraph.")
        page.locator("#paragraph-check").click()
        expect(page.locator("#paragraph-feedback")).to_be_visible()
        page.locator("[data-word='0']").click()
        page.locator("#speed").select_option("0.85")
        page.locator("#objectives .section-nav input").check()
        page.reload(wait_until="domcontentloaded")
        expect(first.locator("textarea")).to_have_value("I am a financial analyst.")
        expect(first).to_have_attribute("data-rating","1")
        expect(page.locator("[data-listen='0']")).to_have_value("A financial analyst.")
        expect(page.locator("#connected-writing")).to_have_value("My test paragraph.")
        expect(page.locator("#speed")).to_have_value("0.85")
        expect(page.locator("[data-word='0']")).to_contain_text("Saved")
        expect(page.locator("#objectives .section-nav input")).to_be_checked()
        page.locator("#review").click()
        expect(page.locator(".notebook-title")).to_be_visible()
        expect(page.locator("[data-retry='1-0']")).to_be_visible()
        expect(page.locator("[data-remove='1-0']")).to_be_visible()
        page.locator("[data-retry='1-0']").click()
        expect(first.locator("textarea")).to_have_value("I am a financial analyst.")
        page.locator("#bottomnav [data-bottom='2']").click()
        expect(page.locator(".lesson-title small")).to_contain_text("DAY 002")
        expect(page.locator("#speed")).to_have_value("0.85")
        page.locator("#speed").select_option("0.75")
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#speed")).to_have_value("0.75")
    record("Translation, listening, vocabulary, notebook and speed persistence",interaction)
    def completion():
        open_day(page,2)
        expect(page.locator("#complete")).to_be_disabled()
        page.evaluate("""()=>document.querySelectorAll('.translation-item').forEach(el=>{
            const t=el.querySelector('textarea');t.value='Synthetic test';
            t.dispatchEvent(new Event('input',{bubbles:true}));
            el.querySelector('[data-reveal]').click();
            el.querySelector('[data-ratingvalue="2"]').click();
        })""")
        expect(page.locator("#complete")).to_be_enabled()
        page.locator("#complete").click()
        expect(page.locator("#complete")).to_contain_text("Completed")
        page.locator("#road").click()
        expect(page.locator(".days [data-day='2']")).to_contain_text("Completed")
        page.locator("#lessonfilter").select_option("done")
        expect(page.locator(".days .day:visible")).to_have_count(1)
    record("Completion and roadmap synchronization",completion)
    def assessment():
        for day in [30,60,90,120,150,180]:
            open_day(page,day)
            expect(page.locator("#speaking-start")).to_be_visible()
            expect(page.locator("#assessment-total")).to_be_visible()
        page.locator("[data-c1score='0']").fill("30")
        page.locator("[data-c1score='0']").dispatch_event("change")
        expect(page.locator("[data-c1score='0']")).to_have_value("25")
        expect(page.locator("#c1-total")).to_contain_text("25/100")
        page.locator("#c1-reflection").fill("Test reflection")
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#c1-reflection")).to_have_value("Test reflection")
        expect(page.locator("#c1-total")).to_contain_text("25/100")
        page.locator("#speaking-start").click()
        page.wait_for_timeout(1100)
        expect(page.locator("#speaking-clock")).not_to_have_text("00:00")
        page.locator("#speaking-reset").click()
        expect(page.locator("#speaking-clock")).to_have_text("00:00")
    record("Monthly and final assessment, score limits, speaking timer",assessment)
    def audio():
        for day in [1,150,180]:
            open_day(page,day)
            page.locator("#speed").select_option("1.25")
            page.locator("#play").click()
            expect(page.locator("#audio-player")).to_be_visible(timeout=15000)
            page.wait_for_function("()=>{const a=document.querySelector('#audio-player');return a.readyState>=1 && a.duration>0}",timeout=20000)
            assert page.locator("#audio-player").evaluate("a=>a.playbackRate")==1.25
            assert page.locator("#audio-player").evaluate("a=>a.src.includes('/audio/') && a.src.endsWith('.mp3')")
            page.locator("#stop").click()
            assert page.locator("#audio-player").evaluate("a=>a.paused")
    record("Actual MP3 metadata, playback source, speed and stop",audio)
    def responsive():
        for width,height in [(320,568),(375,667),(390,844),(430,932),(768,1024),(1440,900)]:
            page.set_viewport_size({"width":width,"height":height})
            page.locator("#road").click()
            expect(page.locator(".days")).to_be_visible()
            no_overflow(page)
            if width in [390,1440]:
                page.screenshot(path=str(REPORT/f"roadmap-{width}.png"))
            for day in [1,90,180]:
                open_day(page,day)
                no_overflow(page)
                page.locator(".section-tabs [data-jump='3']").click()
                page.wait_for_timeout(550)
                bounds=page.evaluate("""()=>({top:document.querySelector('#translation').getBoundingClientRect().top,
                    header:document.querySelector('header').getBoundingClientRect().bottom})""")
                assert bounds["top"] >= bounds["header"]-3,(width,day,bounds)
                if day==180 and width in [390,1440]:
                    page.screenshot(path=str(REPORT/f"lesson-{width}.png"))
            page.locator("#theme").click()
            assert page.locator("body").evaluate("b=>b.classList.contains('dark')")
            no_overflow(page)
            page.locator("#theme").click()
    record("Six viewport widths, no horizontal overflow, section scroll and dark mode",responsive)
    record("No uncaught JavaScript errors", lambda: (_ for _ in ()).throw(AssertionError(errors)) if errors else None)
    ctx.close()
    browser.close()
(REPORT/"report.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
if any(x["status"]=="fail" for x in results):
    sys.exit(1)
